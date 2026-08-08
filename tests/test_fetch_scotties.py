"""Tests for the trail scraper.

The marker descriptions this reads are HTML popup bodies from a site we do not
control, and they end up as stop names in the shipped data, so what `strip_html`
lets through is a security boundary rather than a formatting detail.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import fetch_scotties  # noqa: E402


@pytest.mark.parametrize(
    "fragment",
    [
        "&lt;img src=x onerror=alert(1)&gt;",
        "&#60;svg onload=alert(1)&#62;",
        "&#x3c;script&#x3e;alert(1)&#x3c;/script&#x3e;",
        "<script>alert(1)</script>",
    ],
)
def test_the_sanitiser_cannot_manufacture_a_tag(fragment):
    """It used to strip tags and unescape entities in that order, so an
    entity-encoded tag sailed past the regex with no angle brackets to match and
    was then assembled into a live one by the unescape that followed."""
    cleaned = fetch_scotties.strip_html(fragment)
    assert "<" not in cleaned, cleaned
    assert ">" not in cleaned, cleaned


@pytest.mark.parametrize(
    "fragment,expected",
    [
        ("<b>Buchanan</b> Galleries", "Buchanan Galleries"),
        ("The Mitchell Library", "The Mitchell Library"),
        ("Plantation Quay (near STV)", "Plantation Quay (near STV)"),
        ("Kelvingrove  ", "Kelvingrove"),
        ("Tam &amp; Rab", "Tam & Rab"),
        ("St Clare&#8217;s", "St Clare’s"),
    ],
)
def test_real_stop_names_survive_unchanged(fragment, expected):
    assert fetch_scotties.strip_html(fragment) == expected
