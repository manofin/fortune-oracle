"""Issue #12: the reading-flow client contract.

Behaviour is verified in Chromium by scripts/check_fortune_web_reading_flow_browser.py.
These checks keep that behaviour wired to the shipped markup and keep the flow
self-contained: it must not fetch, store birth data or send the reading anywhere.
"""
from pathlib import Path

from _fo_paths import repo_path

STATIC = Path(repo_path("web/fortune_web/static"))


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_page_exposes_progress_toc_chapters_glossary_and_choice_bar():
    html = read("index.html")
    assert 'id="reading-progress"' in html and 'role="progressbar"' in html
    assert 'aria-label="읽기 진행률"' in html
    assert 'id="reading-toc"' in html and 'aria-label="리포트 목차"' in html
    assert 'id="integrated-chapters"' in html
    assert 'id="reading-glossary"' in html
    assert 'id="read-cta"' in html
    assert "남은 부분 무료로 읽기" in html
    assert "정밀 풀이 살펴보기" in html
    assert "safe-area-inset-bottom" in read("style.css")


def test_flow_keeps_position_in_this_browser_only_and_expires():
    flow = read("reading-flow.js")
    assert 'const POSITION_KEY = "fortune:integrated:read-position"' in flow
    assert "90 * 24 * 60 * 60 * 1000" in flow
    assert "localStorage" in flow and "sessionStorage" not in flow
    # No network, no profile fields and no reading text leave the page.
    for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "birth_date", "birth_time"):
        assert forbidden not in flow
    # What is stored is only the chapter id, time and group state.
    assert "writeStored({chapter" in flow
    assert 'setItem(POSITION_KEY, JSON.stringify(record))' in flow


def test_toc_folds_marks_current_chapter_and_the_bar_hides_behind_a_choice():
    flow = read("reading-flow.js")
    assert 'setAttribute("aria-expanded"' in flow
    assert 'setAttribute("aria-current", "location")' in flow
    assert "aria-valuenow" in flow
    assert "--read-cta-space" in flow
    assert "ResizeObserver" in flow
    app = read("app.js")
    assert "FortuneReadingFlow.attach(result" in app
    assert "FortuneReadingFlow?.detach()" in app
    assert "FortuneReadingFlow?.forget()" in app        # profile deletion clears the position


def test_share_cards_end_with_a_home_link_and_no_reading():
    for name in ("share-card.js", "integrated-card.js"):
        source = read(name)
        assert "내 사주로 시작하기" in source
        assert "homeLabel" in source
    app = read("app.js")
    assert 'home:location.origin + "/"' in app
    assert 'location.origin + "/")' in app


def test_inline_terms_expand_and_the_dictionary_has_twelve_entries():
    flow = read("reading-flow.js")
    assert "term-note" in flow and "aria-controls" in flow
    from hermes_ext.fortune_oracle import reading_narrative
    assert len(reading_narrative.GLOSSARY) == 12
    assert len({entry["term"] for entry in reading_narrative.GLOSSARY}) == 12
