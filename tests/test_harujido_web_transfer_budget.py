"""Issue #12: first screen stays inside the 300KB-ish budget and the fonts stay subset.

These tests pin the rendered home page, static assets and the returning-visit warning.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys

import pytest

from _harujido_paths import repo_path
from test_harujido_web import app

SCRIPT = Path(repo_path("scripts/check_harujido_web_first_screen_budget.py"))
STATIC = Path(repo_path("web/harujido_web/static"))


def run_budget(stars):
    options = ["--stars"] if stars else []
    result = subprocess.run([sys.executable, str(SCRIPT), "--json", *options], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("stars", [False, True])
def test_first_screen_is_within_the_issue_budget(stars):
    data = run_budget(stars)
    assert data["ok"], data
    assert not data["missing"]
    assert data["total_bytes"] <= 314_880
    assert {row["path"] for row in data["rows"]} == {
        "index.html", "fonts.css", "style.css", "home.css", "theme.css", "theme-dark.css", "theme.js",
        "icons/compass-full-dark.svg", "icons/star-chart.svg", "birth-cities.js", "birth-calendar.js", "app.js",
        "share-card.js", "integrated-card.js", "reading-flow.js",
        "fonts/pretendard-core.woff2", "fonts/harujido-serif.woff2", "2027/thumb-11.webp"}
    assert data["total_bytes"] == data["text_bytes"] + data["font_bytes"] + data["image_bytes"]
    assert data["image_bytes"] == (STATIC / "2027/thumb-11.webp").stat().st_size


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


@pytest.mark.parametrize("stars", [False, True])
def test_text_path_is_small_and_gzip_measured(app, stars):
    data = run_budget(stars)
    app.config.update(INTEGRATED_ENABLED=True, BIRTH_LOCATION_ENABLED=True, STARS_ENABLED=stars)
    html = app.test_client().get("/", headers={"Accept-Encoding": "gzip"})
    assert html.status_code == 200 and html.headers["Content-Encoding"] == "gzip"
    rendered = gzip.decompress(html.data)
    assert b"data-months='{" in rendered and b'"years":' in rendered
    for row in data["rows"]:
        if row["path"] == "index.html":
            assert row["raw"] == len(rendered)
            assert row["transfer"] == len(html.data)
        elif row["kind"] == "text":
            path = STATIC / row["path"]
            assert row["transfer"] == len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))
    # 2026-12-23 판매 전 화면 작업 여유 확보. 다음 상향 전 줄이는 작업 먼저
    assert data["text_budget_bytes"] == 128 * 1024
    assert data["text_bytes"] <= 128 * 1024


def test_images_are_lazy_and_sized_when_they_exist():
    """Report previews load near the screen and keep their place while they do."""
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
    assert seen
