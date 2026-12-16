"""Presentation contracts for the mobile reading and profile screens."""
from pathlib import Path
import re

from _harujido_paths import repo_path


STATIC = Path(repo_path("web/harujido_web/static"))


def test_month_exposes_direction_key_selection_and_full_list():
    page = (STATIC / "index.html").read_text()
    assert "일간 지수의 방향 · ▲ 상승 · ● 보합 · ▼ 하락" in page
    assert 'id="month-day" class="field-note" aria-live="polite"' in page
    assert '<summary>이번 달 모든 날짜의 지수 보기</summary><ul id="month-days">' in page


def test_share_auxiliary_text_at_phone_width():
    source = (STATIC / "share-card.js").read_text()
    for text in ('date.replaceAll', '오락과 자기성찰을 위한 참고'):
        line, = [line for line in source.splitlines() if text in line]
        size = int(re.search(r', (\d+), colors.ink', line).group(1))
        assert size * 360 / 1080 >= 14


def test_form_help_and_compatibility_glossary():
    page = (STATIC / "index.html").read_text()
    assert 'aria-describedby="name-limit"' in page and "최대 30자" in page
    compat = page.split('id="compat-result"', 1)[1].split("</article>", 1)[0]
    for term in ("일간", "육합", "육충"):
        assert f"<dt>{term}</dt><dd>" in compat
    assert "시험·발표 준비 (면접" in page
    assert "백업" in page.split('id="delete-dialog"', 1)[1].split("</dialog>", 1)[0]


def test_view_address_accepts_only_fixed_screen_names():
    import subprocess
    source = (STATIC / "app.js").read_text()
    helpers = source[source.index("const readingViews"):source.index("function connectBrowserState")]
    subprocess.run(["node", "-e", helpers + """
const assert = require('node:assert/strict');
const location = new URL('https://example.test/');
const history = {replaceState: (_, __, url) => {location.href = new URL(url, location);}};
for (const view of ['today', 'tomorrow', 'month', 'integrated', 'compat', 'dday', 'chart']) {
  rememberView(view);
  assert.equal(viewFromAddress(), view);
  location.hash = '#' + view;
  assert.equal(viewFromAddress(), view);
  forgetView();
  assert.equal(location.hash, '');
}
rememberView('profile-value');
assert.equal(location.hash, '');
location.hash = '#view-unknown';
assert.equal(viewFromAddress(), undefined);
"""], check=True)


def test_reading_dock_has_safe_area_viewport_and_named_sheet():
    page = (STATIC / "index.html").read_text()
    assert 'content="width=device-width, initial-scale=1, viewport-fit=cover"' in page
    assert '<nav id="bottom-menu" aria-label="주요 메뉴"></nav>' in page
    assert '<dialog id="extra-menu" aria-labelledby="sheet-title">' in page
    assert page.index('id="daily-details-summary"') < page.index('id="invite-controls"')


def _hex_luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
    return sum(v * weight for v, weight in zip(linear, (.2126, .7152, .0722)))


def test_bottom_menu_surface_differs_from_content_and_meets_contrast():
    design = Path(repo_path("DESIGN.md")).read_text(encoding="utf-8")
    frontmatter = design.split("---", 2)[1]
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    mobile_css = "\n".join(re.findall(r"^@media \(max-width: 45rem\) \{\n(.*?)^\}", css, re.M | re.S))
    dock_rule = re.search(r"^  #bottom-menu\s*\{([^}]*)\}", mobile_css, re.M)[1]
    declarations = {line.strip() for line in dock_rule.splitlines()}
    assert {"background: var(--dock-bg);", "border-top: 1px solid var(--control);"} <= declarations

    dark_css = css.split("@media (prefers-color-scheme: dark) {", 1)[1]
    for scheme, theme_css, expected in (("light", css, "#e7e2d5"), ("dark", dark_css, "#0e1714")):
        design_theme = re.search(rf"^  {scheme}:\n((?:^    .*\n)+)", frontmatter, re.M)[1]
        root_rule = re.search(r":root\s*\{([^}]*)\}", theme_css)[1]
        colors = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6});", root_rule))
        design_colors = dict(re.findall(r'^    ([\w-]+): "(#[0-9a-fA-F]{6})"$', design_theme, re.M))
        assert design_colors["dock-bg"] == colors["dock-bg"] == expected, scheme
        assert colors["dock-bg"] not in {colors[key] for key in ("paper", "white", "soft")}, scheme

        for first, second, minimum in (
            ("muted", "dock-bg", 4.5),
            ("green", "dock-bg", 4.5),
            ("on-green", "green", 4.5),
            ("control", "dock-bg", 3.0),
            ("control", "white", 3.0),
            ("accent", "dock-bg", 3.0),
        ):
            dark, light = sorted(_hex_luminance(colors[key]) for key in (first, second))
            ratio = (light + .05) / (dark + .05)
            assert ratio >= minimum, (scheme, first, second, ratio, minimum)
