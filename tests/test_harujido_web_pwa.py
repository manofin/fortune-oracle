"""Home-screen install: a public manifest and icons, with no personal data or session side effects."""

import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

import pytest
from PIL import Image, ImageColor

from _harujido_paths import repo_path
from test_harujido_web import app  # noqa: F401  (pytest fixture)

STATIC = Path(repo_path("web/harujido_web/static"))
PAGES = ("/", "/sundial", "/yut", "/stars", "/2027", "/samples", "/invite/", "/terms", "/privacy", "/preview/concern")


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            self.links.append(dict(attrs))


def links(html):
    parser = Head()
    parser.feed(html)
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
        assert image.size == (180, 180) and image.mode == "RGB" and "transparency" not in image.info


@pytest.mark.parametrize("name", [
    "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png",
])
def test_icons_render_the_compass_on_opaque_paper(name):
    apple = name == "apple-touch-icon.png"
    background = ImageColor.getrgb("#FFFFFF" if apple else "#141B1E")
    with Image.open(STATIC / "icons" / name) as image:
        assert image.mode == "RGB"
        assert image.getpixel((0, 0)) == background
        # The needle cuts into the centre of the full compass only.
        assert image.getpixel((image.width // 2, image.height // 2)) == (
            ImageColor.getrgb("#D89F24") if apple else background)
        for x, y, colour in [(128, 64, "#22303A"), (192, 128, "#235F6B"),
                             (128, 192, "#C13B2A"), (64, 128, "#DFD5BC"), (116, 135, "#D89F24")]:
            assert image.getpixel((image.width * x // 256, image.height * y // 256)) == ImageColor.getrgb(colour)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("variant", ["full", "small"])
def test_compass_source_geometry_and_strokes(variant, theme):
    svg = ElementTree.parse(STATIC / f"icons/compass-{variant}-{theme}.svg").getroot()
    assert svg.get("viewBox") == "0 0 256 256"
    assert not svg.findall(".//*[@id]")
    rect = svg.find("{*}rect")
    assert (rect.get("width"), rect.get("height"), rect.get("rx")) == ("256", "256", "44")
    assert rect.get("fill") == ("#141B1E" if theme == "dark" else "#FFFFFF")
    points = svg.findall("{*}g/{*}path")
    assert [p.get("fill") for p in points[:4]] == ["#22303A", "#235F6B", "#C13B2A", "#DFD5BC"]
    assert svg.find(".//{*}polygon").get("fill") == "#D89F24"
    assert len(svg.findall(".//{*}line")) == (12 if variant == "full" else 0)
    assert len(points) == (6 if variant == "full" else 4)
    if theme == "dark":
        assert [p.get("stroke-width") for p in points[:4]] == (
            ["7", "2.6", "2.6", "2.6"] if variant == "small" else ["2.1"] * 4)
    else:
        assert points[3].get("stroke") == "#B0A48A"
        assert points[3].get("stroke-width") == ("3.0" if variant == "small" else "2.2")


def test_favicon_uses_the_simple_compass_at_all_sizes():
    icons = STATIC / "icons"
    source = (icons / "compass-small-light.svg").read_bytes()
    assert (icons / "favicon.svg").read_bytes() == source.replace(
        b'width="40" height="40"', b'width="24" height="24"')
    with Image.open(icons / "favicon.ico") as ico:
        assert ico.ico.sizes() == {(16, 16), (32, 32), (48, 48)}
        for size in ico.ico.sizes():
            edge = size[0]
            img = ico.ico.getimage(size).convert("RGB")
            assert img.getpixel((edge // 2, edge // 2)) == ImageColor.getrgb("#D89F24")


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
def test_public_pages_link_manifest_and_icons(app, page):
    app.config.update(CONCERN_PREVIEW_ENABLED=True, STARS_ENABLED=True)
    response = app.test_client().get(page)
    assert response.status_code == 200
    head = links(response.text)
    if page != "/preview/concern":
        assert any(item["rel"] == "manifest" and item["href"] == "/assets/manifest.webmanifest" for item in head)
    icons = [item for item in head if item.get("rel") in {"icon", "apple-touch-icon"}]
    assert len(icons) == 4
    assert all(urlsplit(item["href"]).query.startswith("v=") for item in icons)
    assert {(item["rel"], item.get("media"), urlsplit(item["href"]).path) for item in icons} == {
        ("icon", "(prefers-color-scheme: light)", "/assets/icons/favicon.svg"),
        ("icon", "(prefers-color-scheme: dark)", "/assets/icons/compass-small-dark.svg"),
        ("icon", "not (prefers-color-scheme)", "/assets/icons/favicon.ico"),
        ("apple-touch-icon", None, "/assets/icons/apple-touch-icon.png"),
    }


@pytest.mark.parametrize("page", PAGES)
def test_public_pages_offer_one_theme_toggle_and_keep_the_system_fallback(app, page):
    app.config.update(CONCERN_PREVIEW_ENABLED=True, STARS_ENABLED=True)
    html = app.test_client().get(page).text
    head, body = html.split("</head>", 1)
    assert head.count('<script src="/assets/theme.js"></script>') == 1
    assert head.index("/assets/theme.css") < head.index("/assets/theme-dark.css") < head.index("/assets/theme.js")
    dark = next(link for link in links(head) if link.get("href") == "/assets/theme-dark.css")
    assert dark["media"] == "(prefers-color-scheme: dark)" and dark["blocking"] == "render"
    header = body.split("</header>", 1)[0]
    assert body.count('class="theme-toggle"') == 1
    assert '<button type="button" class="theme-toggle" aria-label="다크 모드" aria-pressed="false" hidden>' in header


@pytest.mark.parametrize("name", ["favicon.svg", "favicon.ico", "apple-touch-icon.png"])
def test_browser_default_paths_serve_the_same_icon(app, name):
    client = app.test_client()
    response = client.get("/" + name)
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    assert response.data == client.get("/assets/icons/" + name).data == (STATIC / "icons" / name).read_bytes()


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
