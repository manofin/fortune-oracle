"""Home-screen install: a public manifest and icons, with no personal data or session side effects."""

import json
from html.parser import HTMLParser
from pathlib import Path

import pytest
from PIL import Image, ImageColor

from _harujido_paths import repo_path
from test_harujido_web import app  # noqa: F401  (pytest fixture)

STATIC = Path(repo_path("web/harujido_web/static"))
PAGES = ("index.html", "samples.html", "invite.html", "terms.html", "privacy.html")


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            self.links.append(dict(attrs))


def links(page):
    parser = Head()
    parser.feed((STATIC / page).read_text(encoding="utf-8"))
    return parser.links


def manifest():
    return json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))


def test_manifest_meets_install_criteria():
    data = manifest()
    assert data["name"] and data["short_name"]
    assert data["start_url"] == "/" and data["scope"] == "/" and data["id"] == "/"
    assert data["display"] == "standalone"
    sizes = {(icon["sizes"], icon.get("purpose", "any")) for icon in data["icons"]}
    assert ("192x192", "any") in sizes and ("512x512", "any") in sizes and ("512x512", "maskable") in sizes


def test_manifest_colors_match_the_light_theme():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    data = manifest()
    assert "--paper: #f6f4ed;" in css
    assert data["background_color"] == data["theme_color"] == "#f6f4ed"
    assert '<meta name="theme-color" content="#f6f4ed" media="(prefers-color-scheme: light)">' in html


def test_manifest_icons_exist_with_declared_sizes():
    for icon in manifest()["icons"]:
        assert icon["src"].startswith("/assets/icons/") and icon["type"] == "image/png"
        path = STATIC / icon["src"].removeprefix("/assets/")
        with Image.open(path) as image:
            assert image.format == "PNG"
            assert f"{image.width}x{image.height}" == icon["sizes"]
    with Image.open(STATIC / "icons/apple-touch-icon.png") as image:
        assert image.size == (180, 180)


@pytest.mark.parametrize("name", [
    "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png",
])
def test_icons_render_og_ring_on_dark_brand_paper(name):
    background = ImageColor.getrgb("#17231f")
    expected = {ImageColor.getrgb(color) for color in
                ("#3f9a6c", "#d6513c", "#b4841f", "#7d8794", "#2e4b7c")}
    with Image.open(STATIC / "icons" / name) as image:
        rgb = image.convert("RGB")
        assert rgb.getpixel((0, 0)) == background
        assert rgb.getpixel((rgb.width // 2, rgb.height // 2)) == background
        assert expected <= {color for _, color in rgb.getcolors(rgb.width * rgb.height)}


def test_maskable_icon_keeps_the_mark_inside_the_safe_zone():
    """Launchers may crop maskable icons to a circle of 80% of the edge."""
    with Image.open(STATIC / "icons/icon-maskable-512.png") as image:
        rgb = image.convert("RGB")
        background = rgb.getpixel((0, 0))
        marked = [(x, y) for x in range(0, 512, 4) for y in range(0, 512, 4)
                  if rgb.getpixel((x, y)) != background]
    assert marked
    radius = 0.4 * 512
    assert all((x - 256) ** 2 + (y - 256) ** 2 <= radius ** 2 for x, y in marked)


def test_manifest_holds_no_origin_or_personal_fields():
    text = (STATIC / "manifest.webmanifest").read_text(encoding="utf-8")
    assert "http" not in text and "?" not in text
    assert not {"related_applications", "shortcuts", "share_target", "protocol_handlers"} & manifest().keys()


@pytest.mark.parametrize("page", PAGES)
def test_public_pages_link_manifest_and_icons(page):
    found = {(link.get("rel"), link.get("href")) for link in links(page)}
    assert ("manifest", "/assets/manifest.webmanifest") in found, page
    assert ("apple-touch-icon", "/assets/icons/apple-touch-icon.png") in found, page
    assert ("icon", "/assets/icons/icon-192.png") in found, page


def test_manifest_and_icons_are_served_without_a_session(app):  # noqa: F811
    client = app.test_client()
    response = client.get("/assets/manifest.webmanifest")
    assert response.status_code == 200
    assert response.mimetype == "application/manifest+json"
    assert json.loads(response.data)["start_url"] == "/"
    assert "Set-Cookie" not in response.headers
    assert response.headers["Cache-Control"] == "public, max-age=0, must-revalidate"
    for icon in [*manifest()["icons"], {"src": "/assets/icons/apple-touch-icon.png"}]:
        served = client.get(icon["src"])
        assert served.status_code == 200 and served.mimetype == "image/png", icon["src"]
        assert "Set-Cookie" not in served.headers
