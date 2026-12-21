"""Public files and rendered templates share a source directory, not a URL."""
import gzip
from pathlib import Path

import pytest

from test_harujido_web import app
from harujido_web import app as web_app


STATIC = Path(__file__).resolve().parents[1] / "web/harujido_web/static"


@pytest.mark.parametrize("filename", sorted(p.relative_to(STATIC).as_posix() for p in STATIC.rglob("*.html")))
def test_asset_route_never_serves_template_source(app, filename):
    client = app.test_client()
    for request in (client.get, client.head):
        response = request("/assets/" + filename, headers={"Accept-Encoding": "gzip"})
        assert response.status_code == 404
        assert "Set-Cookie" not in response.headers
        assert b"{{" not in response.data and b"{%" not in response.data


@pytest.mark.parametrize("filename", [
    "theme.js", "theme.css", "theme-dark.css",
    "app.js", "style.css", "manifest.webmanifest", "icons/icon-192.png", "fonts/pretendard-core.woff2",
    "icons/compass-full-dark.svg", "icons/compass-full-light.svg", "icons/compass-small-dark.svg",
    "icons/compass-small-light.svg", "icons/favicon.svg", "icons/favicon.ico",
    "fonts/OFL.txt", "fonts/Pretendard-OFL.txt", "share/harujido-og.png", "2027/thumb-1.webp",
])
def test_public_assets_retain_cache_and_encoding(app, filename):
    response = app.test_client().get("/assets/" + filename, headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200 and response.cache_control.public
    if filename.endswith((".js", ".css", ".svg")):
        assert response.headers["Content-Encoding"] == "gzip"
        data = gzip.decompress(response.data)
    else:
        assert "Content-Encoding" not in response.headers
        data = response.data
    assert data == (STATIC / filename).read_bytes()


@pytest.mark.parametrize("filename", [
    "fragments/../app.js", "icons/../style.css", "2027/../manifest.webmanifest",
    "fonts/../fonts/pretendard-core.woff2", "icons//icon-192.png", "share/./harujido-og.png",
])
def test_public_assets_require_their_canonical_directory(app, filename):
    assert app.test_client().get("/assets/" + filename).status_code == 404


def test_existing_files_require_both_the_public_directory_and_format(app, tmp_path, monkeypatch):
    static = tmp_path / "static"
    names = ["future.js", "future.map", ".hidden.js", "private/source.js", "icons/source.js",
             "icons/sub/icon.png", "icons/future.svg", "icons/future.ico", "fonts/notes.txt", "2027/draft.html"]
    for name in names:
        path = static / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic")
    (static / "linked.js").symlink_to(static / "2027/draft.html")
    (static / "share").symlink_to(static / "icons/sub", target_is_directory=True)
    monkeypatch.setattr(web_app, "__file__", str(tmp_path / "app.py"))
    client = web_app.create_app(app.config).test_client()
    assert client.get("/assets/future.js").data == b"synthetic"
    for name in [*names[1:], "linked.js", "share/icon.png"]:
        assert client.get("/assets/" + name).status_code == 404, name
