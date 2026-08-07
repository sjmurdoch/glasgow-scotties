"""Test fixtures: a local server for the site, and a browser with the
outside world stubbed out.

The published page talks to three external services (OSRM for routing,
Nominatim for search, and a tile server for the map background). Tests
intercept all three so they run offline and deterministically -- OSRM is
answered from the same precomputed matrix the site ships, which keeps the
stub honest without pretending to be a real router.
"""

from __future__ import annotations

import base64
import functools
import http.server
import json
import math
import threading
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "docs"

# A 1x1 transparent PNG, served in place of map tiles. Aborting the requests
# instead would fill the console with load failures and drown out real errors.
BLANK_TILE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)

# Nominatim's answer for the one query the tests make.
GEOCODER_RESULT = [
    {"lat": "55.8642", "lon": "-4.2518", "display_name": "Glasgow, Scotland, United Kingdom"}
]


@pytest.fixture(scope="session")
def trail_data() -> dict:
    return json.loads((SITE_DIR / "data" / "trail.json").read_text())


@pytest.fixture(scope="session")
def server() -> str:
    """Serve docs/ on a background thread, yielding its base URL."""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE_DIR))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch()
        try:
            yield instance
        finally:
            instance.close()


def _haversine(a: tuple[float, float], b: tuple[float, float]) -> float:
    radius = 6371000.0
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlat = lat2 - lat1
    dlon = math.radians(b[1] - a[1])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(h))


def _stub_osrm(route, trail_data: dict) -> None:
    """Answer OSRM table and route calls from the shipped matrix."""
    url = route.request.url
    stops = trail_data["stops"]
    matrix = trail_data["matrix"]

    path = url.split("?")[0]
    coord_text = path.rsplit("/", 1)[-1]
    coords = [tuple(float(v) for v in pair.split(",")) for pair in coord_text.split(";")]
    # OSRM takes lon,lat; the rest of this file works in lat,lon.
    points = [(lat, lon) for lon, lat in coords]

    def nearest_stop(point: tuple[float, float]) -> int | None:
        best, best_distance = None, 60.0
        for index, stop in enumerate(stops):
            distance = _haversine(point, (stop["lat"], stop["lon"]))
            if distance < best_distance:
                best, best_distance = index, distance
        return best

    indices = [nearest_stop(point) for point in points]

    def distance_between(i: int, j: int) -> float:
        if indices[i] is not None and indices[j] is not None:
            return float(matrix[indices[i]][indices[j]])
        return _haversine(points[i], points[j]) * 1.45

    if "/table/" in path:
        body = {
            "code": "Ok",
            "distances": [
                [distance_between(i, j) for j in range(len(points))] for i in range(len(points))
            ],
        }
    else:
        legs = [distance_between(i, i + 1) for i in range(len(points) - 1)]
        body = {
            "code": "Ok",
            "routes": [
                {
                    "distance": sum(legs),
                    # Real OSRM breaks a route down per hop, and the itinerary
                    # reports those rather than the planned matrix costs.
                    "legs": [{"distance": leg} for leg in legs],
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[lon, lat] for lat, lon in points],
                    },
                }
            ],
        }

    route.fulfill(status=200, content_type="application/json", body=json.dumps(body))


@pytest.fixture
def page(browser, server, trail_data):
    """A page with external services stubbed and the app loaded."""
    context = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = context.new_page()

    page.route(
        "**/tile.openstreetmap.org/**",
        lambda route: route.fulfill(status=200, content_type="image/png", body=BLANK_TILE),
    )
    page.route(
        "**/nominatim.openstreetmap.org/**",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(GEOCODER_RESULT)
        ),
    )
    page.route("**/router.project-osrm.org/**", lambda route: _stub_osrm(route, trail_data))

    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console",
        lambda message: errors.append(message.text) if message.type == "error" else None,
    )
    page.console_errors = errors

    page.goto(f"{server}/index.html")
    page.wait_for_selector("body[data-ready='true']")
    try:
        yield page
    finally:
        context.close()


@pytest.fixture
def offline_page(browser, server, trail_data):
    """A page where the routing service cannot be reached."""
    context = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = context.new_page()
    page.route(
        "**/tile.openstreetmap.org/**",
        lambda route: route.fulfill(status=200, content_type="image/png", body=BLANK_TILE),
    )
    page.route("**/router.project-osrm.org/**", lambda route: route.abort())
    page.goto(f"{server}/index.html")
    page.wait_for_selector("body[data-ready='true']")
    try:
        yield page
    finally:
        context.close()
