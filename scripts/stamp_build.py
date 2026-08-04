#!/usr/bin/env python3
"""Stamp the published page with the commit it was built from.

The deploy workflow runs this against its throwaway checkout just before the
site is uploaded, so the footer of the live page names the exact commit. The
result is never committed back: a page served from a working copy keeps its
placeholder and says so.

Settings come from the command line, falling back to the variables GitHub
Actions already sets, so the workflow step needs no arguments:

    GITHUB_SHA         the commit being deployed
    GITHUB_REPOSITORY  owner/name, used to build the commit link
    GITHUB_SERVER_URL  https://github.com by default
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PAGE = REPO_ROOT / "docs" / "index.html"

# The span the build details are written into. Matched non-greedily so
# re-stamping an already-stamped page replaces rather than nests.
PLACEHOLDER = re.compile(
    r'(<span id="build-version">)(.*?)(</span>)',
    re.DOTALL,
)


def build_markup(commit: str, repo: str, server: str, built_at: str) -> str:
    """The footer fragment naming the commit, linked to it where possible."""
    short = html.escape(commit[:7])
    when = html.escape(built_at)
    if repo:
        url = html.escape(f"{server.rstrip('/')}/{repo}/commit/{commit}")
        return f'<a href="{url}" rel="noopener"><code>{short}</code></a>, deployed {when}'
    return f"<code>{short}</code>, deployed {when}"


def stamp(page: Path, commit: str, repo: str, server: str, built_at: str) -> str:
    original = page.read_text()
    if not PLACEHOLDER.search(original):
        raise SystemExit(
            f'{page} has no <span id="build-version"> to stamp -- the footer '
            "placeholder may have been renamed or removed"
        )

    markup = build_markup(commit, repo, server, built_at)
    updated = PLACEHOLDER.sub(lambda m: m.group(1) + markup + m.group(3), original, count=1)
    page.write_text(updated)
    return markup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--page",
        type=Path,
        default=DEFAULT_PAGE,
        help="HTML file to stamp (default: docs/index.html)",
    )
    parser.add_argument(
        "--commit",
        default=os.environ.get("GITHUB_SHA", ""),
        help="Commit SHA being deployed [env: GITHUB_SHA]",
    )
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITHUB_REPOSITORY", ""),
        help="owner/name, used to link the commit [env: GITHUB_REPOSITORY]",
    )
    parser.add_argument(
        "--server",
        default=os.environ.get("GITHUB_SERVER_URL", "https://github.com"),
        help="Base URL for commit links [env: GITHUB_SERVER_URL]",
    )
    parser.add_argument(
        "--built-at",
        default=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        help="Build timestamp to display (default: now, UTC)",
    )
    args = parser.parse_args(argv)

    if not args.commit:
        raise SystemExit("No commit given: pass --commit or set GITHUB_SHA")

    markup = stamp(args.page, args.commit, args.repo, args.server, args.built_at)
    print(f"Stamped {args.page} with {args.commit[:7]}")
    print(f"  {markup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
