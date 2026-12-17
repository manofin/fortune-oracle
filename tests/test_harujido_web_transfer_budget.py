"""Issue #12: first screen stays inside the 300KB-ish budget and the fonts stay subset.

These tests pin the static asset budget and the browser's returning-visit warning.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys

from _harujido_paths import repo_path

SCRIPT = Path(repo_path("scripts/check_harujido_web_first_screen_budget.py"))
STATIC = Path(repo_path("web/harujido_web/static"))


def run_budget():
    result = subprocess.run([sys.executable, str(SCRIPT), "--json"], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


def test_first_screen_is_within_the_issue_budget():
    data = run_budget()
    assert data["ok"], data
    assert not data["missing"]
    assert data["total_bytes"] <= 314_880
    assert {row["path"] for row in data["rows"]} == {
        "index.html", "fonts.css", "style.css", "birth-calendar.js", "app.js", "share-card.js", "integrated-card.js", "reading-flow.js",
        "fonts/pretendard-core.woff2"}


def test_browser_budget_and_returning_warning(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    from check_harujido_web_font_budget_browser import (
        BUDGET_BYTES,
        RETURNING_WARN_BYTES,
        returning_budget_warning,
    )

    assert BUDGET_BYTES == int(300 * 1024 * 1.025) == 314_880
    assert RETURNING_WARN_BYTES == 400 * 1024 == 409_600
    assert returning_budget_warning(RETURNING_WARN_BYTES - 1) is None
    assert returning_budget_warning(RETURNING_WARN_BYTES) is None

    warning = returning_budget_warning(RETURNING_WARN_BYTES + 1)
    assert isinstance(warning, str) and warning


def test_text_path_is_small_and_gzip_measured():
    data = run_budget()
    for row in data["rows"]:
        if row["kind"] == "text":
            path = STATIC / row["path"]
            assert row["transfer"] == len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))
    assert data["text_bytes"] <= 120 * 1024


def test_images_are_lazy_and_sized_when_they_exist():
    """Today the pages draw pictures on canvas; any future <img> must be lazy and sized."""
    from html.parser import HTMLParser

    class Images(HTMLParser):
        def __init__(self):
            super().__init__()
            self.images = []
        def handle_starttag(self, tag, attrs):
            if tag == "img":
                self.images.append(dict(attrs))

    seen = 0
    for page in STATIC.glob("*.html"):
        parser = Images()
        parser.feed(page.read_text(encoding="utf-8"))
        for image in parser.images:
            seen += 1
            assert image.get("loading") == "lazy", (page.name, image)
            assert image.get("width") and image.get("height"), (page.name, image)
    assert seen >= 0
