"""Loopback checks for issues #11/#12 in a real browser (320px and 390px).

Starts the preview app in this process with the integrated report explicitly
enabled, registers a synthetic chart (1992-08-14 10:30, 홍길동) and verifies the
reading flow: folding table of contents, progress bar, aria-current, the saved
position across reloads and tab switches, inline glossary terms, the bottom
choice bar (shown only near the end, with its answer visible outside the bar),
the share-card home address and the report’s on-demand fonts.

The report reads one chapter at a time by default: a chapter is opened from the
table of contents or the bottom pager (which names the next chapter), and a
toggle switches to the whole report in one scroll.

Every request stays on 127.0.0.1; screenshots are written to --output.

    python3 scripts/check_harujido_web_reading_flow_browser.py --output qa-out/issue12
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import urlparse

from check_harujido_web_integrated_browser import CONTRAST
from harujido_web_browser_forms import open_birth_form, open_reading_view
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
for folder in ("plugins", "web"):
    sys.path.insert(0, str(REPO / folder))
from harujido_web import create_app  # noqa: E402

PROFILE = {"birth_date": "1992-08-14", "birth_time": "10:30", "gender": "male", "display_name": "홍길동"}
PUBLIC_ORIGIN = "https://harujido.example.test"
POSITION_KEY = "harujido:integrated:read-position"


def start_preview():
    temporary = tempfile.TemporaryDirectory(prefix="harujido-flow-preview-")
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(Path(temporary.name) / "preview.sqlite3"),
                      "COOKIE_SECURE": False, "VERSION": "local-preview",
                      "INTEGRATED_ENABLED": True, "BIRTH_LOCATION_ENABLED": True,
                      "START_CLEANUP": False})
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, temporary


def chapter_top(page, chapter):
    return page.locator(f"#chapter-{chapter}").bounding_box()["y"]


def check_failed_calculation(page, cache):
    # Exercise the real report builder with complete input and one failed adapter.
    cache.clear()
    page.evaluate("history.replaceState(null, '', '#view-integrated')")
    with patch("hermes_ext.harujido.oracle_method_adapters.adapt_ziwei", side_effect=RuntimeError):
        with page.expect_response("**/api/readings/integrated") as response:
            page.reload()
        report = response.value.json()
    assert report["used_count"] == 4
    message = "[자미두수] 이 체계는 지금 계산하지 못했어요."
    notice = page.locator("#integrated-failures")
    expect(notice).to_be_visible()
    expect(notice).to_have_text(message)
    expect(page.locator("#integrated-methods-section")).not_to_have_attribute("open", "")
    page.locator("#reading-mode-toggle").click()
    folds = page.locator(".chapter-evidence-fold:visible")
    expect(folds).to_have_count(4)
    for fold in folds.all():
        fold.locator("summary").click()
        expect(fold.locator(".error")).to_be_visible()
        expect(fold.locator(".error")).to_have_text(message)
        expect(fold.locator(".system-block[data-method=ziwei]")).to_have_count(0)
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        assert page.locator("#integrated-result .error:visible").evaluate_all(f"""nodes => {{
          const contrast = {CONTRAST};
          return nodes.length === 5 && nodes.every(node => {{
            const style = getComputedStyle(node);
            return contrast(style.color, style.backgroundColor) >= 4.5 && node.scrollWidth <= node.clientWidth;
          }});
        }}"""), scheme
    page.locator("#reading-mode-toggle").click()
    assert page.evaluate("!viewCache.has('integrated')")
    open_reading_view(page, "today")
    expect(page.locator("#daily-result")).to_be_visible()
    with page.expect_response("**/api/readings/integrated") as retried:
        open_reading_view(page, "integrated")
    assert retried.value.json()["used_count"] == 5
    expect(page.locator("#integrated-result")).to_be_visible()
    expect(notice).to_be_hidden()
    assert page.evaluate("viewCache.has('integrated')")


def turn_to(page, chapter):
    """Open a chapter the way a reader does: its title in the table of contents."""
    page.locator(f'#reading-toc a[data-chapter="{chapter}"]').click()
    expect(page.locator(f"#chapter-{chapter}")).to_be_visible()
    page.wait_for_timeout(600)      # let the smooth scroll to the chapter top settle


def check_edit_cycles(page, output):
    failures = []
    bar, save = page.locator("#read-cta"), page.locator("#save-button")
    chapter = page.locator("#chapter-resources")
    for width, height, reduced in ((320, 640, 360), (390, 844, 480)):
        for action in ("abandon", "save"):
            page.set_viewport_size({"width": width, "height": height})
            turn_to(page, "resources")
            expect(bar).to_be_visible()
            open_birth_form(page)
            expect(bar).to_be_hidden()
            # The jump lands on the one required field, not the optional nickname.
            expect(page.locator("#birth-date")).to_be_focused()
            assert page.locator("#form-title").bounding_box()["y"] >= 0
            name = page.locator("#display-name")
            name.fill(f"QA-{width}")
            # Resize with an input focused to simulate the keyboard's viewport cost.
            for viewport in (height, reduced):
                page.set_viewport_size({"width": width, "height": viewport})
                # Let the keyboard resize handler finish bringing the focused name
                # into view before simulating the reader scrolling to Save.
                page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                # Align the whole button at the lower edge, where a fixed bar could intercept it.
                save.evaluate("el => el.scrollIntoView({block:'end', behavior:'instant'})")
                page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                hit = save.evaluate("""el => {
                  const b = el.getBoundingClientRect();
                  return b.top >= 0 && b.bottom <= innerHeight + 1 &&
                    el.contains(document.elementFromPoint(b.x+b.width/2, b.y+b.height/2));
                }""")
                if action == "abandon":
                    page.screenshot(path=output / f"edit-{width}x{viewport}.png",
                                    mask=[page.locator("#birth-form input, #birth-form select")])
                if not hit or bar.is_visible():
                    failures.append((width, viewport, action, hit, bar.is_visible()))
            if action == "abandon":
                # Back closes the edit and returns to the report.
                page.go_back()
                expect(page.locator("#profile-card")).to_be_hidden()
                turn_to(page, "resources")
                expect(bar).to_be_visible()
            elif not failures:
                with page.expect_response(lambda res: res.url.endswith("/api/profile") and
                                          res.request.method == "PUT") as saved:
                    save.tap()
                assert saved.value.ok and saved.value.json()["profile"]["display_name"] == f"QA-{width}"
                expect(page.locator("#integrated-result")).to_be_visible(timeout=40000)
                expect(bar).to_be_hidden()
                # A saved profile starts a new report: it opens at chapter 01, not the old page.
                expect(page.locator("#chapter-intro")).to_be_visible(timeout=40000)
                expect(chapter).to_be_hidden()
            else:
                page.go_back()
    assert not failures, f"(width, height, action, save hit, CTA visible): {failures}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    base = None
    server, thread, temporary = start_preview()
    base = f"http://127.0.0.1:{server.server_port}"
    origin = urlparse(base)
    errors, external, passed = [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=not args.headed)
            context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                          has_touch=True, locale="ko-KR")
            context.add_init_script("""
              window.reportInk = []; window.reportFonts = {};
              const fill = CanvasRenderingContext2D.prototype.fillText;
              CanvasRenderingContext2D.prototype.fillText = function(text, x, y, ...rest) {
                window.reportInk.push(String(text)); window.reportFonts[String(text)] = this.font;
                return fill.call(this, text, x, y, ...rest);
              };
            """)

            def only_local(route):
                target = urlparse(route.request.url)
                if target.netloc != origin.netloc:
                    external.append(target.netloc)
                    route.abort()
                    return
                route.continue_()

            context.route("**/*", only_local)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base)
            assert page.evaluate("fetch('/healthz').then(r=>r.json()).then(r=>r.version)") == "local-preview"

            # --- register a synthetic chart -------------------------------------
            open_birth_form(page)
            page.locator("#display-name").fill(PROFILE["display_name"])
            page.locator("#birth-date").fill(PROFILE["birth_date"])
            page.locator("#unknown-time").uncheck()
            page.locator("#birth-time").fill(PROFILE["birth_time"])
            page.locator("#gender").select_option(PROFILE["gender"])
            page.locator("#city-preset").select_option("서울")
            page.locator("#save-button").click()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=40000)
            expect(page.locator("#chapter-intro")).to_be_visible(timeout=40000)
            passed.append("real integrated report renders with chapters")

            data = page.evaluate("fetch('/api/readings/integrated').then(r=>r.json())")
            assert data["computed"] and len(data["chapters"]) == 7
            assert [m["method"] for m in data["methods"] if m["status"] == "ready"] == [
                "bazi", "ziwei", "western", "vedic", "qimen"]
            assert page.locator(".reading-chapter").count() == 7
            ids = [chapter["id"] for chapter in data["chapters"]]
            practices = [chapter for chapter in data["chapters"] if chapter["practice"]]
            assert practices
            for chapter in practices:
                expect(page.locator(f"#chapter-{chapter['id']} .chapter-practice .label-tag")).to_have_text("해 볼 것")
                assert f"해 볼 것 — {chapter['practice']}" in data["text"]
            limits = data["chapters"][-1]
            assert limits["id"] == "limits" and limits["title"] == "성향 분석의 한계", limits
            expect(page.locator('#reading-toc a[data-chapter="limits"]')).to_contain_text("성향 분석의 한계")
            expect(page.locator("#integrated-limits-section")).to_be_hidden()
            expect(page.locator("#integrated-limitations")).to_be_empty()
            assert "읽기 전에 알아둘 점" not in page.locator("#integrated-result").text_content()
            # 원국 근거 is the quiet last block of chapters 02-05, after the reading itself.
            with_basis = [chapter for chapter in data["chapters"] if chapter["basis"]]
            assert [chapter["number"] for chapter in with_basis] == [2, 3, 4, 5], with_basis
            # Open in reverse order to exercise glossary ownership independently
            # of the order in which a reader asks for the evidence.
            for chapter in reversed(with_basis):
                fold = page.locator(f"#chapter-{chapter['id']} .chapter-evidence-fold")
                expect(fold.locator(":scope > *")).to_have_count(1)
                fold.evaluate("el => el.open = true")
                expect(fold).to_have_attribute("data-hydrated", "1")
                fold.evaluate("el => el.open = false")
            # First mention and accessible IDs must be independent of toggle order.
            assert page.locator("#integrated-chapters .label-tag").evaluate_all("""labels =>
              labels.length > 0 && labels.every(tag => tag.nextSibling?.nodeType === Node.TEXT_NODE
                && tag.nextSibling.data === ' ')""")
            assert page.locator("#integrated-chapters").evaluate("""host => {
              const buttons = [...host.querySelectorAll('button.term')];
              const terms = buttons.map(button => button.dataset.term);
              return terms.length > 0 && new Set(terms).size === terms.length && buttons.every(button => {
                const before = document.createRange();
                before.setStart(host, 0);
                before.setEndBefore(button);
                const copy = before.cloneContents();
                copy.querySelectorAll('.chapter-question, .label-tag, h4, summary, .term-note, .chapter-why')
                    .forEach(n => n.remove());
                return !copy.textContent.includes(button.dataset.term)
                  && button.textContent === button.dataset.term
                  && button.querySelector('.term-mark').getAttribute('aria-hidden') === 'true'
                  && button.getAttribute('aria-expanded') === 'false'
                  && !button.nextElementSibling;
              });
            }""")
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                for width in (320, 390):
                    page.set_viewport_size({"width": width, "height": 844})
                    for chapter in with_basis:
                        foot = page.evaluate("""(id) => {
                          const body = document.querySelector(`#chapter-${id} .chapter-evidence-fold`);
                          const kids = [...body.children];
                          const foot = body.querySelector(':scope > .chapter-basis-foot');
                          const text = foot.matches('p') ? foot : foot.querySelector('.chapter-basis');
                          const later = ['.chapter-scene', '.chapter-practice', '.chapter-closing']
                            .map(sel => body.querySelector(':scope > ' + sel)).filter(Boolean);
                          const para = body.querySelector(':scope > .system-block:not(.chapter-basis-foot) > p, :scope > p:not([class])');
                          return {last: kids[kids.length - 1] === foot, count: body.querySelectorAll('.chapter-basis').length,
                            afterAll: later.every(n => kids.indexOf(n) < kids.indexOf(foot)),
                            afterParagraph: kids.indexOf(para.closest('.system-block') || para) < kids.indexOf(foot),
                            size: parseFloat(getComputedStyle(text).fontSize), body: parseFloat(getComputedStyle(para).fontSize),
                            text: text.textContent};
                        }""", chapter["id"])
                        label = (scheme, width, chapter["id"], foot)
                        assert foot["last"] and foot["count"] == 1 and foot["afterAll"] and foot["afterParagraph"], label
                        assert foot["text"].startswith("원국 근거") and foot["size"] <= 14 < foot["body"], label
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (scheme, width)
            page.emulate_media(color_scheme="light")
            page.set_viewport_size({"width": 390, "height": 844})
            story = data["text"]
            for chapter in with_basis:
                head = story.index(f"{chapter['number']}. {chapter['question']}")
                assert story.index(chapter["closing"], head) < story.index(f"원국 근거 — {chapter['basis']}", head)
            passed.append("chapter 07 is '성향 분석의 한계'; 원국 근거 closes chapters 02-05 on screen and in the story text")

            # --- one chapter at a time (default) ---------------------------------
            assert page.locator(".reading-chapter:visible").count() == 1
            expect(page.locator("#chapter-temperament")).to_be_hidden()
            expect(page.locator("#chapter-pager")).to_be_visible()
            expect(page.locator("#chapter-prev")).to_be_hidden()
            expect(page.locator("#chapter-count")).to_have_text("1 / 7")
            second_title = f"02 {data['chapters'][1]['title']}"
            expect(page.locator("#chapter-next")).to_have_text(f"다음 장 · {second_title} →")
            expect(page.locator("#reading-mode-toggle")).to_have_text("전체 한 번에 보기")
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                for control in ("#chapter-next", "#reading-mode-toggle", "#reading-toc a[data-chapter]"):
                    box = page.locator(control).first.bounding_box()
                    assert box["height"] >= 44 - .01, (width, control, box)
            page.screenshot(path=str(args.output / "390-paged-first.png"))
            page.locator("#chapter-next").click()
            expect(page.locator("#chapter-temperament")).to_be_visible()
            expect(page.locator("#chapter-intro")).to_be_hidden()
            expect(page.locator("#chapter-count")).to_have_text("2 / 7")
            expect(page.locator("#chapter-prev")).to_be_visible()
            assert page.evaluate("location.hash") == "#chapter-temperament"
            current = page.locator('.toc-list a[aria-current="location"]')
            assert current.count() == 1 and current.get_attribute("data-chapter") == "temperament"
            page.wait_for_timeout(700)
            assert page.evaluate(f"JSON.parse(localStorage.getItem('{POSITION_KEY}'))['chapter']") == "temperament"
            assert page.evaluate("document.activeElement.id") == "chapter-temperament"
            assert -80 <= chapter_top(page, "temperament") <= 240, chapter_top(page, "temperament")
            page.locator("#chapter-prev").click()
            expect(page.locator("#chapter-intro")).to_be_visible()
            expect(page.locator("#chapter-temperament")).to_be_hidden()
            passed.append("paged reading shows one chapter; the pager names the next chapter, moves both ways and updates hash, TOC and position")

            # --- the whole report in one scroll, on request ---------------------
            page.locator("#reading-mode-toggle").click()
            expect(page.locator("#reading-mode-toggle")).to_have_text("한 장씩 보기")
            assert page.locator(".reading-chapter:visible").count() == 7
            expect(page.locator("#chapter-pager")).to_be_hidden()
            for chapter in data["chapters"][-2:]:
                panel = page.locator(f"#chapter-{chapter['id']}")
                expect(panel.locator(":scope > p")).to_be_visible()
                fold = panel.locator(".chapter-close-fold")
                assert fold.get_attribute("open") is None
                expect(fold.locator(".chapter-body")).to_have_count(0)
                fold.locator("summary").press("Enter")
                expect(fold.locator(".chapter-body p:not(.chapter-closing)")).to_have_text(
                    chapter["paragraphs"], use_inner_text=True)
                fold.locator("summary").press("Enter")
                expect(fold.locator(".chapter-body")).to_be_hidden()
            page.locator('#reading-toc a[data-chapter="intro"]').press("Enter")
            assert data["chapters"][-1]["paragraphs"] == data["limitations"]
            expect(page.locator("#integrated-limits-section")).to_be_hidden()
            passed.append("chapter 07 shows every limitation once in the full report")
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                for part in ("basis", "limits"):
                    line = page.locator(f"#chapter-{part} > p")
                    assert line.evaluate("el => el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1")
                numbers = page.locator(".chapter-number").evaluate_all("""nodes => nodes.map(node => {
                  const range = document.createRange();
                  range.selectNodeContents(node);
                  return [node.textContent, range.getClientRects().length];
                })""")
                assert numbers == [[f"{number:02}", 1] for number in range(1, 8)]
            page.locator("#reading-mode-toggle").click()
            expect(page.locator("#reading-mode-toggle")).to_have_text("전체 한 번에 보기")
            assert page.locator(".reading-chapter:visible").count() == 1
            expect(page.locator("#chapter-intro")).to_be_visible()
            passed.append("the mode toggle shows all seven chapters in one scroll and returns to one chapter at a time")
            expect(page.locator(".lead-kicker")).to_have_text(data["lead"]["kicker"])
            expect(page.locator(".cross-summary-fold > summary")).to_have_text("다섯 체계 교차 요약 보기")
            expect(page.locator(".cross-summary-fold .cross-anchor")).to_have_count(2)
            expect(page.locator(".cross-summary-fold .cross-anchor:visible")).to_have_count(0)
            assert page.locator(".lead-conclusion").text_content() == data["lead"]["conclusion"]
            assert page.locator(".lead-analogy").text_content() == data["lead"]["analogy"]
            assert page.locator(".chapter-question").first.text_content().strip().startswith("01")
            # The bar is a choice about what comes next, not a wall at the start.
            expect(page.locator("#read-cta")).to_be_hidden()
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-cta-space').trim()") == "0px"
            passed.append("issue #11 lead block and seven chapters render without the bottom bar")

            # --- folding table of contents --------------------------------------
            assert page.locator(".toc-group").count() == 3
            assert page.locator(".toc-list a").count() == 7
            second = page.locator(".toc-toggle").nth(1)
            second.click()
            expect(page.locator("#toc-list-themes")).to_be_hidden()
            assert second.get_attribute("aria-expanded") == "false"
            second.click()
            expect(page.locator("#toc-list-themes")).to_be_visible()
            assert second.get_attribute("aria-expanded") == "true"
            passed.append("folding TOC groups collapse and expand")

            # --- the bar waits for the last theme -------------------------------
            turn_to(page, "work")
            expect(page.locator("#read-cta")).to_be_hidden()      # still in the theme chapters
            turn_to(page, "resources")
            expect(page.locator("#read-cta")).to_be_visible(timeout=10000)
            expect(page.locator("#read-cta-free")).to_be_visible()
            copy = page.locator(".read-cta-copy")
            expect(copy).to_have_text("성향 풀이를 다 읽었어요")
            for number in (6, 7):
                page.locator("#chapter-next").click()
                expect(page.locator("#chapter-count")).to_have_text(f"{number} / 7")
                expect(copy).to_be_visible()
                expect(copy).to_have_text("성향 풀이를 다 읽었어요")
            page.go_back()
            expect(page.locator("#chapter-basis")).to_be_focused()
            expect(page.locator("#chapter-count")).to_have_text("6 / 7")
            expect(copy).to_be_visible()
            expect(copy).to_have_text("성향 풀이를 다 읽었어요")
            page.screenshot(path=args.output / "cta-back-basis.png")
            passed.append("the bar confirms the end of the theme chapters on 5–7 and Back to 6")

            # --- leaving the last chapters hides the bar again (issue #17) ------
            turn_to(page, "work")
            expect(page.locator("#read-cta")).to_be_hidden(timeout=10000)
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-cta-space').trim()") == "0px"
            turn_to(page, "resources")
            expect(page.locator("#read-cta")).to_be_visible(timeout=10000)   # not dismissed, so it returns
            passed.append("the choice bar hides when reading moves back before the last chapters")

            # --- progress runs over the report, not the whole document ----------
            turn_to(page, ids[0])
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(400)
            before = int(page.locator("#reading-progress").get_attribute("aria-valuenow"))
            turn_to(page, "relationships")
            middle = int(page.locator("#reading-progress").get_attribute("aria-valuenow"))
            turn_to(page, "resources")
            after = int(page.locator("#reading-progress").get_attribute("aria-valuenow"))
            assert before <= middle < after, (before, middle, after)
            assert after < 100, after            # the last chapter is still ahead
            current = page.locator('.toc-list a[aria-current="location"]')
            assert current.count() == 1
            assert current.get_attribute("data-chapter") == "resources"
            assert page.evaluate("getComputedStyle(document.getElementById('reading-progress-fill')).width") != "0px"
            turn_to(page, ids[-1])
            expect(page.locator("#chapter-next")).to_be_hidden()          # the last chapter has no next page
            expect(page.locator("#chapter-count")).to_have_text("7 / 7")
            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            page.wait_for_timeout(400)
            assert int(page.locator("#reading-progress").get_attribute("aria-valuenow")) == 100
            passed.append("progress bar follows the report (start 0, last chapter 100) and one TOC entry is aria-current")

            # --- inline glossary term -------------------------------------------
            term = page.locator("#integrated-chapters .term").first
            turn_to(page, term.evaluate("el => el.closest('.reading-chapter').dataset.chapter"))
            fold = term.locator("xpath=ancestor::details[contains(@class,'chapter-evidence-fold')]")
            if fold.count():
                fold.locator("summary").click()
            expect(term).to_have_accessible_name(term.get_attribute("data-term"))
            assert term.locator(".term-mark").evaluate("el => getComputedStyle(el, '::before').content") == '"?"'
            term.click()
            assert term.get_attribute("aria-expanded") == "true"
            note = page.locator("#" + term.get_attribute("aria-controls"))
            expect(note).to_be_visible()
            assert note.text_content().strip()
            assert term.evaluate("""(btn, id) => {
              const note = document.getElementById(id);
              const host = btn.closest('p, li, dd, td, h1, h2, h3, h4, h5, h6, .time-frame-heading, .entry-line');
              return !!host && (host.matches('li, dd, td') ? host.contains(note) && host.lastElementChild === note
                : !host.contains(note) && (host.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0);
            }""", term.get_attribute("aria-controls"))
            page.screenshot(path=str(args.output / "390-term-expanded.png"), full_page=False)
            term.click()
            expect(note).to_be_hidden()
            glossary_toggle = page.locator("#reading-glossary > summary")
            expect(glossary_toggle).to_have_text("자주 나오는 말 14가지")
            glossary_toggle.click()
            expect(page.locator("#glossary-list dt")).to_have_count(14)
            terms = page.locator("#glossary-list dt").all_text_contents()
            assert len(terms) == 14 and {"기문국", "직부·직사"}.issubset(terms)
            passed.append("first mention expands and the 14-term glossary includes the two natal Qimen terms")

            # --- saved position survives a reload and a wait --------------------
            turn_to(page, "work")
            page.wait_for_timeout(700)
            stored = page.evaluate(f"JSON.parse(localStorage.getItem('{POSITION_KEY}'))")
            assert stored and stored["chapter"] == "work" and time.time() * 1000 - stored["at"] < 300000
            assert stored["structure"] == ",".join(chapter["id"] for chapter in data["chapters"])
            page.reload()
            expect(page.locator('[data-view="integrated"]')).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#chapter-work")).to_be_visible(timeout=40000)
            assert page.locator(".reading-chapter:visible").count() == 1       # restored as one page
            page.wait_for_timeout(600)
            assert -80 <= chapter_top(page, "work") <= 240, chapter_top(page, "work")
            # Nothing may overwrite the restored chapter while the page settles.
            page.wait_for_timeout(1500)
            settled = page.evaluate(f"JSON.parse(localStorage.getItem('{POSITION_KEY}'))['chapter']")
            assert settled == "work", settled
            page.reload()
            expect(page.locator('[data-view="integrated"]')).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#chapter-work")).to_be_visible(timeout=40000)
            page.wait_for_timeout(600)
            assert -80 <= chapter_top(page, "work") <= 240, chapter_top(page, "work")
            assert page.evaluate(f"JSON.parse(localStorage.getItem('{POSITION_KEY}'))['chapter']") == "work"
            passed.append("last read chapter is restored, survives a wait and a second reload")

            # --- another tab must not move or save the reading position ---------
            kept = page.evaluate(f"localStorage.getItem('{POSITION_KEY}')")
            open_reading_view(page, "today")
            expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
            expect(page.locator("#integrated-result")).to_be_hidden()
            expect(page.locator("#read-cta")).to_be_hidden()
            expect(page.locator("#reading-progress")).to_be_hidden()
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(700)
            assert page.evaluate(f"localStorage.getItem('{POSITION_KEY}')") == kept
            open_reading_view(page, "integrated")
            expect(page.locator("#chapter-work")).to_be_visible(timeout=40000)
            page.wait_for_timeout(600)
            assert -80 <= chapter_top(page, "work") <= 240, chapter_top(page, "work")
            passed.append("scrolling another tab keeps the stored chapter and leaves no bar or progress behind")

            # --- bottom choice bar must not cover the last line ------------------
            for width, height, name in ((320, 640, "320"), (390, 844, "390")):
                page.set_viewport_size({"width": width, "height": height})
                # Reflow can put the chapter above the viewport and hide the bar.
                # Enter it at each width so the measurement uses a visible bar.
                turn_to(page, ids[-1])
                page.locator("#read-cta").wait_for(state="visible", timeout=10000)
                cta = page.locator("#read-cta")
                cta.scroll_into_view_if_needed()
                bar = cta.bounding_box()
                last = page.locator(".reading-chapter").last.bounding_box()
                assert last["y"] + last["height"] <= bar["y"] - 2, (width, last, bar)
                dock = page.locator("#bottom-menu").bounding_box()
                assert bar["y"] + bar["height"] <= dock["y"], (width, bar, dock)
                assert cta.evaluate("el => el.previousElementSibling.id") == "chapter-pager"
                space = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-cta-space')")
                assert space.strip() == "0px"
                page.screenshot(path=str(args.output / f"inline-cta-{name}.png"))
            passed.append("mobile reading choice stays inline below the chapter and above the dock when scrolled into view")
            page.locator("#read-cta-free").click()
            expect(page.locator("#read-cta")).to_be_hidden()
            # The answer is visible outside the bar it answers, and reading continues in place.
            status = page.locator("#read-cta-status")
            expect(status).to_be_visible()
            assert "무료로 볼 수 있습니다" in status.text_content()
            space_after = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-cta-space')")
            assert space_after.strip() == "0px", (space_after, page.evaluate("document.documentElement.style.getPropertyValue('--read-cta-space')"))
            assert page.evaluate("document.activeElement.classList.contains('reading-chapter')")
            page.screenshot(path=str(args.output / "390-bar-answered.png"))
            passed.append("bottom CTA keeps clear of the last line at 320/390 and its answer is visibly announced")

            # --- share cards carry the public home address ----------------------
            page.evaluate(f"document.body.dataset.publicOrigin = '{PUBLIC_ORIGIN}'")
            page.locator("#open-integrated-share").click()
            expect(page.locator("#integrated-share-canvas")).to_be_visible(timeout=40000)
            assert page.evaluate("window.reportInk.some(t => t.includes('내 사주로 시작하기 · harujido.example.test'))")
            assert not page.evaluate("window.reportInk.some(t => t.includes('127.0.0.1'))")
            while not page.locator("#integrated-page-next").is_disabled():
                page.locator("#integrated-page-next").click()
                page.wait_for_timeout(150)
            label = page.evaluate("window.reportInk.filter(t => t.startsWith('내 사주로 시작하기')).pop()")
            assert label and "harujido.example.test" in label
            width = page.evaluate("""label => {
              const ctx = document.createElement('canvas').getContext('2d');
              ctx.font = window.reportFonts[label];        // the size the card actually drew with
              return {width: ctx.measureText(label).width, font: window.reportFonts[label]}; }""", label)
            assert width["width"] <= 920, width
            page.screenshot(path=str(args.output / "390-share-last-page.png"))
            # A long address is measured, shortened and marked, never left to overflow.
            long_home = "https://" + "가" * 71 + "/"      # 80 characters, far wider than the column
            assert len(long_home) == 80
            long_label = page.evaluate("""async home => {
              window.reportInk = []; window.reportFonts = {};
              await HarujidoIntegratedCard.render('짧은 결과 원문입니다.\\n', () => true, home);
              return window.reportInk.filter(t => t.startsWith('내 사주로 시작하기')).pop(); }""", long_home)
            assert long_label and "…" in long_label
            long_width = page.evaluate("""label => {
              const ctx = document.createElement('canvas').getContext('2d');
              ctx.font = window.reportFonts[label];
              return ctx.measureText(label).width; }""", long_label)
            assert long_width <= 920, long_width
            page.locator("#close-integrated-share").click()
            open_reading_view(page, "today")
            expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
            page.locator("#open-share").click()
            expect(page.locator("#share-canvas")).to_be_visible(timeout=30000)
            assert page.evaluate("window.reportInk.some(t => t.startsWith('내 사주로 시작하기'))")
            assert not page.evaluate("window.reportInk.some(t => t.includes('127.0.0.1'))")
            page.locator("#close-share").click()
            passed.append("both share cards end with the configured public address, measured to fit")
            print("checks so far:", len(passed), flush=True)

            # Reading and exporting the report uses the Hanja face on demand.
            fonts = page.evaluate("""performance.getEntriesByType('resource')
                .filter(e => e.name.endsWith('.woff2')).map(e => new URL(e.name).pathname)""")
            assert "/assets/fonts/pretendard-core.woff2" in fonts, fonts
            assert "/assets/fonts/harujido-hanja.woff2" in fonts, fonts
            passed.append("the report and its share cards use the local core and Hanja faces")

            check_failed_calculation(page, server.app.extensions["harujido_reading_cache"])
            passed.append("a failed Ziwei adapter is named in both themes and a same-document revisit recalculates the report")

            # --- an older server without the story still renders the list layout ---
            legacy = {key: value for key, value in data.items() if key not in {"chapters", "lead", "glossary"}}
            page.route("**/api/readings/integrated", lambda route: route.fulfill(response=route.fetch(), json=legacy))
            page.reload()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=20000)
            expect(page.locator("#integrated-themes")).to_be_visible()
            expect(page.locator("#integrated-limits-section")).to_be_visible()
            expect(page.locator("#integrated-limitations li")).to_have_text(data["limitations"])
            expect(page.locator("#integrated-failures")).to_be_hidden()
            expect(page.locator("#integrated-failures")).to_be_empty()
            expect(page.locator("#reading-toc")).to_be_hidden()
            expect(page.locator("#chapter-pager")).to_be_hidden()
            expect(page.locator("#reading-mode")).to_be_hidden()
            expect(page.locator("#read-cta")).to_be_hidden()
            assert page.locator("#integrated-themes .integrated-theme").count() == 4
            page.unroute("**/api/readings/integrated")
            passed.append("an older response without chapters falls back to the list layout")

            # --- privacy --------------------------------------------------------
            for private in (PROFILE["birth_date"], PROFILE["birth_time"]):
                assert private not in json.dumps(data, ensure_ascii=False)
            name = PROFILE["display_name"]
            intro = data["chapters"][0]
            named = [data["lead"]["kicker"], data["lead"]["analogy"], intro["paragraphs"][0],
                     intro["paragraph_blocks"][0]["text"], data["chapters"][-1]["closing"]]
            assert all(f"{name}님" in text for text in named), named
            encoded = json.dumps(data, ensure_ascii=False)
            assert encoded.count(name) == len(named)
            assert "님" not in data["text"] and all("님" not in line for line in data["summary"])
            assert not external, external
            assert not errors, errors

            page.set_viewport_size({"width": 390, "height": 844})
            page.reload(wait_until="domcontentloaded")
            expect(page.locator("#reading-toc")).to_be_visible(timeout=40000)
            turn_to(page, "temperament")
            page.locator("#chapter-temperament").scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(args.output / "390-chapter.png"))
            page.locator("#reading-toc").scroll_into_view_if_needed()
            page.screenshot(path=str(args.output / "390-toc.png"))
            page.set_viewport_size({"width": 320, "height": 640})
            page.locator("#reading-lead").scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(args.output / "320-lead.png"))
            check_edit_cycles(page, args.output)
            passed.append("Save receives taps during mobile edits; leaving without saving restores the reading CTA")
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=10)
        temporary.cleanup()

    summary = {"ok": True, "checks": passed, "screenshots": sorted(p.name for p in args.output.glob("*.png")),
               "url": base}
    (args.output / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
