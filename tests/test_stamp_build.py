"""Tests for the deploy-time build stamp.

These are plain unit tests: the stamping happens in CI before the site is
uploaded, so there is no browser involved.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "stamp_build.py"
SOURCE_PAGE = REPO_ROOT / "docs" / "index.html"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import stamp_build  # noqa: E402

COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def page(tmp_path: Path) -> Path:
    copy = tmp_path / "index.html"
    shutil.copy(SOURCE_PAGE, copy)
    return copy


def stamp(page: Path, commit: str = COMMIT, repo: str = "sjmurdoch/glasgow-scotties") -> str:
    stamp_build.stamp(page, commit, repo, "https://github.com", "2026-08-04 21:00 UTC")
    return page.read_text()


def test_the_shipped_page_carries_a_placeholder_to_stamp():
    """The workflow depends on this hook; renaming it must fail loudly."""
    assert '<span id="build-version">' in SOURCE_PAGE.read_text()


def test_an_unstamped_page_says_it_is_a_working_copy():
    assert "running from a working copy" in SOURCE_PAGE.read_text()


def test_stamping_records_the_short_commit(page):
    result = stamp(page)
    assert "0123456" in result
    assert "running from a working copy" not in result


def test_stamping_links_to_the_commit(page):
    result = stamp(page)
    assert f'href="https://github.com/sjmurdoch/glasgow-scotties/commit/{COMMIT}"' in result


def test_stamping_twice_replaces_rather_than_nests(page):
    """Every push re-stamps a fresh checkout, but nesting would still be a bug."""
    stamp(page)
    result = stamp(page, commit="fedcba9876543210fedcba9876543210fedcba98")

    assert "fedcba9" in result
    assert "0123456" not in result
    assert result.count('<span id="build-version">') == 1
    assert result.count("</span>") == SOURCE_PAGE.read_text().count("</span>")


def test_stamping_without_a_repository_still_names_the_commit(page):
    stamp_build.stamp(page, COMMIT, "", "https://github.com", "2026-08-04 21:00 UTC")
    result = page.read_text()
    assert "0123456" in result
    assert "/commit/" not in result


def test_a_renamed_placeholder_fails_loudly(tmp_path: Path):
    broken = tmp_path / "index.html"
    broken.write_text("<footer><p>no placeholder here</p></footer>")
    with pytest.raises(SystemExit, match="no <span"):
        stamp(broken)


def test_values_are_escaped_into_the_markup(page):
    stamp_build.stamp(page, COMMIT, 'evil"><script>x</script>', "https://github.com", "now")
    result = page.read_text()
    assert "<script>x</script>" not in result
    assert "&lt;script&gt;" in result or "%3Cscript%3E" in result


def test_the_script_runs_from_the_command_line(page):
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--page",
            str(page),
            "--commit",
            COMMIT,
            "--repo",
            "sjmurdoch/glasgow-scotties",
            "--built-at",
            "2026-08-04 21:00 UTC",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "0123456" in completed.stdout
    assert "0123456" in page.read_text()


def test_the_script_reads_github_actions_environment(page, monkeypatch):
    """The workflow step passes no arguments, so the env fallbacks must work."""
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.setenv("GITHUB_REPOSITORY", "sjmurdoch/glasgow-scotties")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")

    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--page", str(page)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.returncode == 0
    assert f"/commit/{COMMIT}" in page.read_text()


def test_missing_commit_is_refused(page, monkeypatch):
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    completed = subprocess.run(
        [sys.executable, str(SCRIPT), "--page", str(page)],
        capture_output=True,
        text=True,
    )
    assert completed.returncode != 0
    assert "No commit given" in completed.stderr


def test_the_workflow_stamps_before_uploading():
    """Order matters: stamping after the upload would ship an unstamped page."""
    workflow = (REPO_ROOT / ".github" / "workflows" / "pages.yml").read_text()
    stamp_at = workflow.find("stamp_build.py")
    upload_at = workflow.find("upload-pages-artifact")
    assert stamp_at != -1, "the deploy workflow does not run the stamper"
    assert stamp_at < upload_at, "the stamp step must come before the upload"


def test_stamped_markup_is_well_formed(page):
    result = stamp(page)
    fragment = re.search(r'<span id="build-version">(.*?)</span>', result, re.DOTALL).group(1)
    assert fragment.count("<a") == fragment.count("</a>")
    assert fragment.count("<code>") == fragment.count("</code>")
