"""Presentation contracts for the mobile reading and profile screens."""
from pathlib import Path

from _harujido_paths import repo_path


STATIC = Path(repo_path("web/harujido_web/static"))


def test_month_exposes_direction_key_selection_and_full_list():
    page = (STATIC / "index.html").read_text()
    assert "일간 지수의 방향 · ▲ 상승 · ● 보합 · ▼ 하락" in page
    assert 'id="month-day" class="field-note" aria-live="polite"' in page
    assert '<summary>이번 달 모든 날짜의 지수 보기</summary><ul id="month-days">' in page


def test_share_auxiliary_text_at_phone_width():
    import re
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
