#!/usr/bin/env python3
"""Extract Scottie sculpture locations from scottiesinthecity.co.uk.

The art trail map is a WP Go Maps embed, which serves its markers from a
public REST endpoint. Each marker carries a latitude, longitude, a short
location description, and a link to the sculpture's page.

Marker titles are not always the sculpture's name: some carry the name of
the sponsoring studio or school instead (the "Studio Paperpattern" marker
is really McDoodle). The trail listing page is authoritative for names, so
we join the two on the sculpture slug and prefer the listing's title.

Writes <data_dir>/scotties.json.
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config as config_module  # noqa: E402

SCULPTURE_URL = re.compile(
    r"https://scottiesinthecity\.co\.uk/sculpture/([a-z0-9-]+)/?"
)
LISTING_ANCHOR = re.compile(
    r'<a[^>]+href="https://scottiesinthecity\.co\.uk/sculpture/([a-z0-9-]+)/?"[^>]*>(.*?)</a>',
    re.S,
)


def strip_html(fragment: str) -> str:
    """Plain text from a small HTML fragment.

    Unescape first, then strip. The other order lets an entity-encoded tag
    through the filter and then builds it: `&lt;img src=x onerror=...&gt;` has
    no angle brackets for the regex to match, and `html.unescape` afterwards
    turns it into exactly the tag the regex was there to remove. These are WP Go
    Maps marker descriptions -- HTML popup bodies from a site we do not control
    -- so the sanitiser must not be able to manufacture markup.
    """
    return re.sub(r"<[^>]+>", "", html.unescape(fragment)).strip()


def slug_of(url: str) -> str | None:
    match = SCULPTURE_URL.search(url or "")
    return match.group(1) if match else None


def fetch_listing_titles(session: requests.Session, cfg) -> dict[str, str]:
    """Map sculpture slug to its display name, from the trail listing page."""
    response = session.get(cfg.source_trail_url, timeout=cfg.source_timeout_seconds)
    response.raise_for_status()

    titles: dict[str, str] = {}
    for slug, inner in LISTING_ANCHOR.findall(response.text):
        name = strip_html(inner)
        if name and slug not in titles:
            titles[slug] = name
    return titles


def resolve_slug(session: requests.Session, url: str, cfg) -> str | None:
    """Follow redirects to find a sculpture's canonical slug."""
    try:
        response = session.head(
            url, allow_redirects=True, timeout=cfg.source_timeout_seconds
        )
        return slug_of(response.url)
    except requests.RequestException:
        return None


def fetch_markers(session: requests.Session, cfg) -> list[dict]:
    response = session.get(cfg.source_markers_url, timeout=cfg.source_timeout_seconds)
    response.raise_for_status()
    return response.json()


def build_records(session: requests.Session, cfg) -> tuple[list[dict], list[str]]:
    listing_titles = fetch_listing_titles(session, cfg)
    markers = fetch_markers(session, cfg)
    print(f"Fetched {len(markers)} markers and {len(listing_titles)} listing entries")

    records: list[dict] = []
    for marker in markers:
        if str(marker.get("approved", "1")) != "1":
            continue

        url = marker.get("link", "")
        slug = slug_of(url)
        if slug and slug not in listing_titles:
            # A marker pointing at a redirecting URL, e.g. a studio name.
            resolved = resolve_slug(session, url, cfg)
            if resolved:
                print(f"  resolved {slug!r} -> {resolved!r}")
                slug = resolved

        name = listing_titles.get(slug or "", strip_html(marker.get("title", "")))
        records.append(
            {
                "id": slug or f"marker-{marker.get('id')}",
                "name": name,
                "location": strip_html(marker.get("description", "")),
                "lat": round(float(marker["lat"]), 6),
                "lon": round(float(marker["lng"]), 6),
                "url": f"https://scottiesinthecity.co.uk/sculpture/{slug}/" if slug else url,
            }
        )

    records.sort(key=lambda record: record["name"].lower())

    mapped = {record["id"] for record in records}
    missing = sorted(set(listing_titles) - mapped)
    return records, missing


def main(argv: list[str] | None = None) -> int:
    parser = config_module.build_parser(__doc__.splitlines()[0])
    args = parser.parse_args(argv)
    cfg = config_module.load(args)

    session = requests.Session()
    session.headers["User-Agent"] = "glasgow-scotties/0.1 (trail route planner)"

    records, missing = build_records(session, cfg)

    if missing:
        print(f"\n{len(missing)} sculpture(s) on the trail page have no map marker:")
        for slug in missing:
            print(f"  - {slug}")

    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    out_path = cfg.data_dir / "scotties.json"
    payload = {
        "source": cfg.source_markers_url,
        "count": len(records),
        "scotties": records,
    }
    out_path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    print(f"\nWrote {len(records)} sculptures to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
