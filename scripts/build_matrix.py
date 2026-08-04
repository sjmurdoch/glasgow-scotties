#!/usr/bin/env python3
"""Group sculptures into stops and precompute walking distances between them.

Two things make this worth doing offline rather than in the browser.

First, the 91 sculptures stand at only ~50 distinct spots: each city library
hosts a group of four or five "wee Scotties", and Buchanan Galleries has
seven. Collapsing them into stops shrinks the routing problem and reflects
how the trail is actually walked -- reach the Mitchell Library and you have
collected five at once.

Second, straight-line distance badly understates a walk through Glasgow: the
Clyde, the M8, and the rail corridors all force detours, by a median factor
of about 1.4 and occasionally far more. So we ask OSRM for real walking
distances once, here, and ship the matrix as a static file. The published
site then needs no routing service to plan between stops -- only the leg
from the user's own start point is looked up live.

Distances are metres. The matrix is not symmetric: the foot profile still
respects some one-way restrictions.

Reads <data_dir>/scotties.json and writes <data_dir>/trail.json.
"""

from __future__ import annotations

import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as config_module  # noqa: E402


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres, used to sanity-check OSRM output."""
    radius = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(h))


# Every sculpture on the trail is open to the public, but most of them stand
# somewhere with opening hours rather than on the street: the city libraries
# alone hold 46 of the 91. A route that is perfect on distance is still no use
# at 9pm on a Sunday, so stops are tagged by whether getting to them depends
# on the time of day, and the planner passes that on.
#
# Matched on the location name the trail itself publishes. Anything
# unrecognised is treated as street, which errs towards not nagging.
VENUE_PATTERNS = (
    "library",
    "museum",
    "gallery",
    "galleries",
    "shopping centre",
    "science centre",
    "distillery",
    "piping centre",
    "house for an art lover",
    "social hub",
    "hall",
    "bus station",
    "glasgow central",
    # Both of these are open to visitors, but they are staffed sites rather
    # than public thoroughfares, so they belong with the timed venues.
    "barclays",
    "rbs ",
)


def classify_access(name: str) -> str:
    """Whether reaching a stop depends on the time of day."""
    lowered = name.lower()
    return "venue" if any(pattern in lowered for pattern in VENUE_PATTERNS) else "street"


def group_into_stops(scotties: list[dict]) -> list[dict]:
    """Collapse sculptures sharing an exact coordinate into a single stop.

    Grouping on the coordinate rather than the location name avoids inventing
    a proximity threshold, and keeps genuinely separate spots separate even
    when they share a name.
    """
    stops: list[dict] = []
    index: dict[tuple[float, float], int] = {}

    for scottie in scotties:
        key = (scottie["lat"], scottie["lon"])
        if key not in index:
            index[key] = len(stops)
            stops.append(
                {
                    "id": len(stops),
                    "name": scottie["location"],
                    "lat": scottie["lat"],
                    "lon": scottie["lon"],
                    "scotties": [],
                }
            )
        stop = stops[index[key]]
        stop["scotties"].append(scottie["id"])
        scottie["stop"] = stop["id"]

    for stop in stops:
        stop["count"] = len(stop["scotties"])
        stop["access"] = classify_access(stop["name"])
    return stops


def chunk_ranges(total: int, size: int) -> list[range]:
    return [range(start, min(start + size, total)) for start in range(0, total, size)]


def table_request(
    session: requests.Session, cfg, stops: list[dict], sources: range, destinations: range
) -> list[list[float | None]]:
    """One OSRM table call for a block of sources against a block of destinations."""
    indices = sorted(set(sources) | set(destinations))
    position = {original: offset for offset, original in enumerate(indices)}
    coords = ";".join(f"{stops[i]['lon']},{stops[i]['lat']}" for i in indices)

    url = f"{cfg.osrm_base_url}/table/v1/{cfg.osrm_profile}/{coords}"
    params = {
        "annotations": "distance",
        "sources": ";".join(str(position[i]) for i in sources),
        "destinations": ";".join(str(position[i]) for i in destinations),
    }

    response = session.get(url, params=params, timeout=cfg.source_timeout_seconds)
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != "Ok":
        raise RuntimeError(f"OSRM error: {payload.get('code')} {payload.get('message', '')}")
    return payload["distances"]


def build_matrix(session: requests.Session, cfg, stops: list[dict]) -> list[list[int]]:
    count = len(stops)
    # Sources and destinations share one coordinate list in each request.
    block = count if count <= cfg.osrm_max_table_size else max(1, cfg.osrm_max_table_size // 2)

    matrix = [[0] * count for _ in range(count)]
    source_blocks = chunk_ranges(count, block)
    destination_blocks = chunk_ranges(count, block)
    total_requests = len(source_blocks) * len(destination_blocks)
    done = 0
    fallbacks = 0

    for sources in source_blocks:
        for destinations in destination_blocks:
            distances = table_request(session, cfg, stops, sources, destinations)
            for row_offset, source in enumerate(sources):
                for col_offset, destination in enumerate(destinations):
                    value = distances[row_offset][col_offset]
                    if value is None:
                        # Unroutable pair: fall back to a detour-adjusted straight line.
                        fallbacks += 1
                        value = 1.4 * haversine(
                            stops[source]["lat"],
                            stops[source]["lon"],
                            stops[destination]["lat"],
                            stops[destination]["lon"],
                        )
                    matrix[source][destination] = round(value)
            done += 1
            print(f"  table request {done}/{total_requests} complete")
            if done < total_requests:
                time.sleep(cfg.osrm_rate_limit_seconds)

    if fallbacks:
        print(f"  warning: {fallbacks} unroutable pair(s) estimated from straight-line distance")
    return matrix


def report_quality(stops: list[dict], matrix: list[list[int]]) -> None:
    ratios = []
    zero_pairs = 0
    for i, origin in enumerate(stops):
        for j, destination in enumerate(stops):
            if i == j:
                continue
            straight = haversine(
                origin["lat"], origin["lon"], destination["lat"], destination["lon"]
            )
            if matrix[i][j] == 0:
                zero_pairs += 1
            if straight > 200:
                ratios.append(matrix[i][j] / straight)
    ratios.sort()
    print(
        f"Detour factor vs straight line: median {ratios[len(ratios) // 2]:.2f}, "
        f"max {max(ratios):.2f}"
    )
    if zero_pairs:
        print(f"  note: {zero_pairs} distinct stop pair(s) snapped to the same point")


def main(argv: list[str] | None = None) -> int:
    parser = config_module.build_parser(__doc__.splitlines()[0])
    args = parser.parse_args(argv)
    cfg = config_module.load(args)

    scotties_path = cfg.data_dir / "scotties.json"
    if not scotties_path.exists():
        raise SystemExit(f"{scotties_path} not found -- run fetch_scotties.py first")
    scotties = json.loads(scotties_path.read_text())["scotties"]

    stops = group_into_stops(scotties)
    grouped = sum(1 for stop in stops if stop["count"] > 1)
    print(
        f"{len(scotties)} sculptures at {len(stops)} stops "
        f"({grouped} stops hold more than one)"
    )
    for access, label in (("street", "on the street"), ("venue", "at a venue with opening hours")):
        matching = [stop for stop in stops if stop["access"] == access]
        print(
            f"  {len(matching):2d} stops, {sum(s['count'] for s in matching):2d} "
            f"sculptures: {label}"
        )
    print(f"Building {len(stops)}x{len(stops)} walking matrix via {cfg.osrm_base_url}")

    session = requests.Session()
    session.headers["User-Agent"] = "glasgow-scotties/0.1 (trail route planner)"

    matrix = build_matrix(session, cfg, stops)
    report_quality(stops, matrix)

    out_path = cfg.data_dir / "trail.json"
    payload = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profile": cfg.osrm_profile,
        "router": cfg.osrm_base_url,
        "units": "metres",
        "scotties": scotties,
        "stops": stops,
        "matrix": matrix,
    }
    out_path.write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n")
    print(f"Wrote {out_path} ({out_path.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
