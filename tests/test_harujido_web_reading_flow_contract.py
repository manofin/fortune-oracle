"""Issue #12: the reading-flow client contract.

Behaviour is verified in Chromium by scripts/check_harujido_web_reading_flow_browser.py.
These checks keep that behaviour wired to the shipped markup and keep the flow
self-contained: it must not fetch, store birth data or send the reading anywhere.
"""
from pathlib import Path

from _harujido_paths import repo_path

STATIC = Path(repo_path("web/harujido_web/static"))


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
    assert "계속 읽기" in html
    assert 'id="read-cta-primary" class="read-cta-primary" type="button">2027 신년 리포트 보기' in html
    css = read("style.css")
    assert "safe-area-inset-bottom" in css
    why_css = css[css.index(".chapter-why > summary"):css.index(".chapter-why ul")]
    assert "cursor: pointer" in why_css and ".chapter-why > summary::before" in why_css


def test_flow_keeps_position_in_this_browser_only_and_expires():
    flow = read("reading-flow.js")
    assert 'const POSITION_KEY = "harujido:integrated:read-position"' in flow
    assert "90 * 24 * 60 * 60 * 1000" in flow
    assert "localStorage" in flow and "sessionStorage" not in flow
    # No network, no profile fields and no reading text leave the page.
    for forbidden in ("fetch(", "XMLHttpRequest", "sendBeacon", "birth_date", "birth_time"):
        assert forbidden not in flow
    # What is stored is only the chapter id, time, group state and the report shape.
    assert "writeStored({chapter" in flow
    assert 'setItem(POSITION_KEY, JSON.stringify(record))' in flow
    assert "record.structure !== structure" in flow


def test_toc_folds_marks_current_chapter_and_the_bar_hides_behind_a_choice():
    flow = read("reading-flow.js")
    assert 'setAttribute("aria-expanded"' in flow
    assert 'setAttribute("aria-current", "location")' in flow
    assert "aria-valuenow" in flow
    assert "--read-cta-space" in flow
    assert "ResizeObserver" in flow
    app = read("app.js")
    assert "HarujidoReadingFlow.attach(result" in app
    assert "HarujidoReadingFlow?.detach()" in app
    assert "HarujidoReadingFlow?.forget()" in app        # profile deletion clears the position


def test_share_cards_end_with_a_home_link_and_no_reading():
    for name in ("share-card.js", "integrated-card.js"):
        source = read(name)
        assert "내 사주로 시작하기" in source
        assert "homeLabel" in source
    app = read("app.js")
    # The printed address is the configured public origin, never this browser's host.
    assert "function publicHomeAddress" in app
    assert "document.body.dataset.publicOrigin" in app
    assert "home:publicHomeAddress()" in app
    assert "publicHomeAddress());" in app
    assert 'data-public-origin="{{ public_origin }}"' in read("index.html")
    assert "measureText" in read("integrated-card.js")


def test_inline_terms_expand_and_glossary_count_matches_the_dictionary():
    flow = read("reading-flow.js")
    assert "term-note" in flow and "aria-controls" in flow
    from hermes_ext.harujido import reading_narrative
    terms = {entry["term"] for entry in reading_narrative.GLOSSARY}
    assert len(terms) == len(reading_narrative.GLOSSARY) == 14
    assert {"기문국", "직부·직사"} <= terms
    assert f"자주 나오는 말 {len(terms)}가지" in read("index.html")


def test_empty_state_explains_first_step_and_updates_by_requested_tab():
    html = read("index.html")
    assert 'id="empty-state-guide"' in html
    assert "생년월일을 입력하면 내 성향과 오늘·내일·이번 달 풀이를 무료로 바로 볼 수 있어요." in html
    app = read("app.js")
    assert "EMPTY_STATE_GUIDES" in app
    assert "result.chapters.length < 3 || result.chapters.length > 8" in app
    for phrase in (
        "생년월일을 입력하면 오늘의 키워드와 해석 지수를 바로 볼 수 있어요.",
        "생년월일을 입력하면 내일의 키워드와 해석 지수를 바로 볼 수 있어요.",
        "생년월일을 입력하면 이번 달 날짜별 흐름 차트를 바로 볼 수 있어요.",
    ):
        assert phrase in app


def test_the_bar_answer_is_announced_outside_the_hidden_bar():
    html = read("index.html")
    start, status = html.index('<div id="read-cta"'), html.index('<p id="read-cta-status"')
    block = html[start:status]
    # The status element must not sit inside the bar it answers.
    assert "read-cta-status" not in block
    assert block.count("<div") == block.count("</div>")
    assert 'class="reading-status"' in html and 'role="status"' in html
    assert ".reading-status:empty" in read("style.css")


def test_the_bar_waits_for_the_end_of_the_report():
    flow = read("reading-flow.js")
    assert "function maybeShowBar" in flow and "chapters.length - 3" in flow
    # Moving back before the last chapters puts the bar away (issue #17), and a
    # bar that is already shown does not stack another size observer.
    decide = flow[flow.index("function maybeShowBar"):flow.index("function wireBar")]
    assert "else if" in decide and "hideBar()" in decide and "dismissed = true" not in decide
    show = flow[flow.index("function showBar"):flow.index("function hideBar")]
    assert "if (!bar.hidden && ro) return;" in show
    assert "isHidden()" in flow          # another tab must not measure or save
    assert 'primary.hidden = typeof options.onPrimary !== "function"' in flow
    # The report is shown before it is measured, and the flow holds no debug hook.
    app = read("app.js")
    assert app.index('$("integrated-result").hidden = false') < app.index("HarujidoReadingFlow.attach(")
    assert "_debug" not in flow
