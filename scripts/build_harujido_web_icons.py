"""Render the checked-in compass SVGs offline with Playwright Chromium and Pillow."""
import base64
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ICONS = Path(__file__).resolve().parents[1] / "web/harujido_web/static/icons"


def render(page, svg, edge, background=None):
    """Render each size from the vector so small icons keep their own edges."""
    data = base64.b64encode(svg.read_bytes()).decode("ascii")
    png = page.evaluate("""async ([data, size, background]) => {
        const img = new Image();
        img.src = 'data:image/svg+xml;base64,' + data;
        await img.decode();
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = size;
        const ctx = canvas.getContext('2d');
        if (background) {
            ctx.fillStyle = background;
            ctx.fillRect(0, 0, size, size);
        }
        ctx.drawImage(img, 0, 0, size, size);
        return canvas.toDataURL('image/png').split(',')[1];
    }""", [data, edge * 4, background])
    with Image.open(BytesIO(base64.b64decode(png))) as image:
        return image.convert("RGB" if background else "RGBA").resize((edge, edge), Image.Resampling.BOX)


def main():
    small = ICONS / "compass-small-light.svg"
    full = ICONS / "compass-full-dark.svg"
    (ICONS / "favicon.svg").write_bytes(small.read_bytes().replace(
        b'width="40" height="40"', b'width="24" height="24"'))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.route("**/*", lambda route: route.abort())
        frames = [render(page, small, side) for side in (48, 32, 16)]
        frames[0].save(ICONS / "favicon.ico", sizes=[im.size for im in frames], append_images=frames[1:])
        render(page, small, 180, "#FFFFFF").save(ICONS / "apple-touch-icon.png", optimize=True)
        for side in (192, 512):
            icon = render(page, full, side, "#141B1E")
            icon.save(ICONS / f"icon-{side}.png", optimize=True)
            if side == 512:
                # The compass tips already fit inside the maskable 80% circle.
                icon.save(ICONS / "icon-maskable-512.png", optimize=True)
        browser.close()


if __name__ == "__main__":
    main()
