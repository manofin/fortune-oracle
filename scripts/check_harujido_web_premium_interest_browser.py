"""Loopback-only contracts for the premium interest cards and the issue #13 boundary.

Starts the preview app in this process with the integrated report enabled,
registers an invented profile and intercepts failure responses.
It verifies the 미리보기/잠김 outline, the PDF preview paragraph and
the `여기까지 무료` boundary, the price/interest card and the four linked notices,
then the contact-free interest receipts. No launch notifications, payments or
third-party requests.

    python3 scripts/check_harujido_web_premium_interest_browser.py --output qa-out/issue13
"""
import argparse
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from urllib.parse import urlsplit

from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_reading_view
from playwright.sync_api import Error, expect, sync_playwright
from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
for folder in ("plugins", "web"):
    sys.path.insert(0, str(REPO / folder))
from harujido_web import create_app  # noqa: E402

THEMES = ("relationships", "resources", "career", "study", "question")
THEME_LABELS = {"relationships": "연애운", "resources": "금전운", "career": "일·진로",
                "study": "공부·준비", "question": "질문 하나"}
CONFIRMED = "관심을 기록했어요. 알림은 발송되지 않아요."
NOTICE_ANCHORS = ['id="refund"', 'id="terms"', 'id="business"', 'id="privacy"']
PRICE_NOTE = "가설 가격 · 판매 준비 중"


def start_preview():
    temporary = tempfile.TemporaryDirectory(prefix="harujido-premium-preview-")
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(Path(temporary.name) / "preview.sqlite3"),
                      "COOKIE_SECURE": False, "VERSION": "local-preview",
                      "INTEGRATED_ENABLED": True, "BIRTH_LOCATION_ENABLED": True,
                      "START_CLEANUP": False})
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, temporary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    server, thread, temporary = start_preview()
    base = f"http://127.0.0.1:{server.server_port}"
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    args.output.mkdir(parents=True, exist_ok=True)
    passed, errors, external, events, geometry = [], [], [], [], []
    state = {"mode": "pass", "held": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)

        def only_local(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        context.route("**/*", only_local)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))

        def capture(request):
            if urlsplit(request.url).path == "/api/events":
                events.append(request.post_data_json)

        page.on("request", capture)

        def interest_transport(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                route.fallback()
                return
            payload = route.request.post_data_json
            if payload.get("event") != "premium_interest":
                route.fallback()
                return
            mode = state["mode"]
            if mode == "hold":
                state["held"].append(route)
            elif mode == "server_failure":
                route.fulfill(status=503, json={"ok": False, "error": "interest_unavailable", "text": "内部 /private/marker"})
            elif mode == "wrong_status":
                route.fulfill(status=200, json={"ok": True})
            elif mode == "false_ack":
                route.fulfill(status=202, json={"ok": False})
            elif mode == "bad_json":
                route.fulfill(status=202, content_type="application/json", body="not-json")
            else:
                route.fallback()

        page.route("**/api/events", interest_transport)
        assert context.request.get(base + "/healthz").json()["version"] == "local-preview"
        page.goto(base)
        expect(page.locator("#empty-state")).to_be_visible()
        section = page.locator("#premium-interest")
        expect(section).to_be_hidden()
        assert page.locator("input[type=email],input[type=tel]").count() == 0
        assert not [event for event in events if event.get("event") == "premium_interest"]
        passed.append("No interest cards or contact inputs before a free reading; no automatic interest event")

        # Registration alone must not promote a forthcoming product when its free
        # reading failed. The subsequent retry uses the real local calculation.
        page.route("**/api/readings/integrated", lambda route: route.fulfill(
            status=503, json={"ok": False, "computed": False, "text": "가상 무료 풀이 실패"}))
        open_birth_form(page)
        page.locator("#display-name").fill("가상<관심검증>")
        page.locator("#birth-date").fill("1990-05-17")
        page.locator("#unknown-time").uncheck()
        page.locator("#birth-time").fill("12:30")
        page.locator("#gender").select_option("female")
        page.locator("#save-button").click()
        expect(page.locator("#reading-error")).to_contain_text("가상 무료 풀이 실패")
        expect(section).to_be_hidden()
        page.unroute("**/api/readings/integrated")
        open_reading_view(page, "today")
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        expect(section).to_be_visible()
        # Issue #18: one summary card with five topic chips, not priced cards per topic.
        assert section.locator(".premium-summary").count() == 1
        assert section.locator("article.premium-card").count() == 0
        assert section.locator("[data-premium-interest]").evaluate_all(
            "buttons => buttons.map(button => button.dataset.premiumInterest)") == list(THEMES)
        assert page.evaluate("""() => {
            const premium = document.querySelector('#premium-interest');
            return !!(document.querySelector('#daily-result').compareDocumentPosition(premium) & Node.DOCUMENT_POSITION_FOLLOWING)
              && !!(document.querySelector('.special-readings').compareDocumentPosition(premium) & Node.DOCUMENT_POSITION_FOLLOWING);
        }""")
        text = section.inner_text()
        assert "준비 중" in text and "유료" in text
        assert "종합 정밀 풀이" in text and "한 주제 정밀 풀이 · 주제당 3,900원" in text
        assert section.locator(".premium-privacy").inner_text() == (
            "연락처는 받지 않으며 알림도 보내지 않습니다. "
            "관심은 이 브라우저 세션 기준으로 테마별 하루 한 번 집계하고, "
            "정보 삭제나 만료 후에는 날짜별 합계만 남습니다."
        )
        assert "출시 알림 받기" not in text and "19.9" not in text
        passed.append("One forthcoming paid-reflection card with five topic chips appears only after a successful free result, after More readings")

        for width, height, label in ((320, 640, "small-phone"), (390, 844, "mobile"), (1280, 960, "desktop")):
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            boxes = section.locator("[data-premium-interest]").evaluate_all("""buttons => buttons.map(button => {
                const r = button.getBoundingClientRect();
                return {left:r.left, right:r.right, height:r.height, width:r.width};
            })""")
            assert all(box["height"] >= 43.99 and box["width"] >= 43.99
                       and box["left"] >= 0 and box["right"] <= width + .01 for box in boxes), (label, boxes)
            geometry.append({"viewport": label, "width": width, "buttons": boxes,
                             "section_height": section.bounding_box()["height"]})
            if label == "mobile":
                assert geometry[-1]["section_height"] <= 844, geometry[-1]
            section.screenshot(path=str(args.output / f"{label}-premium-cards.png"), animations="disabled")
            page.screenshot(path=str(args.output / f"{label}-full-page.png"), full_page=True, animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})
        passed.append("320/390/1280px layouts fit without horizontal overflow; all five topic chips have at least 44px targets")
        chart = context.request.get(base + "/api/chart").json()
        preview = chart["premium_intro"]
        assert preview["rule_version"] == "premium-intro-v2" and preview["status"] == "ready"
        assert preview["basis"] == "" and len(preview["paragraphs"]) == 1
        intro = page.locator("#premium-intro-body > p")
        expect(intro).to_have_text(preview["paragraphs"])
        passed.append("Daily view shows one preview paragraph from the chart")

        # Issue #13: the free/paid boundary on the reader's own integrated report.
        open_reading_view(page, "integrated")
        expect(page.locator("#integrated-result")).to_be_visible(timeout=90000)
        expect(page.locator("#reading-toc a[data-chapter]").first).to_be_visible(timeout=90000)
        expect(page.locator("#premium-outline")).to_be_visible(timeout=20000)
        # The free report states that it is free in every chapter, so its outline
        # cannot be read as the paid 미리보기/잠김 scale.
        expect(page.locator("#reading-toc-note")).to_be_visible()
        assert "전 장 무료" in page.locator("#reading-toc-note").inner_text()
        toc = page.locator("#premium-outline .premium-toc-item")
        assert toc.evaluate_all("items => items.map(item => item.dataset.premiumState)") == [
            "free", "locked", "locked", "locked", "locked"]
        titles = toc.evaluate_all(
            "items => items.map(item => item.querySelector('.premium-toc-title').textContent.trim())")
        assert len(titles) == 5 and all(len(title) > 4 for title in titles), titles
        assert page.locator("#premium-outline .toc-state.is-locked").count() == 4
        assert page.locator("#premium-outline .toc-state.is-locked").first.inner_text() == "잠김"
        expect(page.locator("#premium-outline .toc-state.is-free")).to_have_text("미리보기")
        expect(intro).to_have_text(preview["paragraphs"])
        expect(intro).to_be_visible()
        assert intro.count() == 1
        assert page.locator("#premium-intro-basis").count() == 0
        # Move by keyboard to the one card and keep the sample link and prices there.
        jump = page.locator("#premium-jump")
        jump.press("Enter")
        expect(page.locator("#premium-title")).to_be_focused()
        offer = section.get_by_role("link", name="한 주제 풀이 예시 보기")
        expect(offer).to_have_attribute("href", "/samples#sample-question")
        first_free_href = page.locator("#reading-toc a[data-chapter]").first.get_attribute("href")
        free_first_text = page.locator(first_free_href).inner_text()
        assert first_free_href == "#chapter-intro"
        assert "이 리포트 읽는 법" in free_first_text and len(free_first_text.strip()) >= 80
        assert preview["paragraphs"][0] not in page.locator("#integrated-result").inner_text()
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width, height in ((320, 640), (390, 844), (1280, 960)):
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                badges = section.locator(".toc-state").evaluate_all("""items => items.map(badge => {
                    const title = badge.previousElementSibling.getBoundingClientRect();
                    const rect = badge.getBoundingClientRect();
                    return rect.left >= title.right && rect.right <= innerWidth
                        && getComputedStyle(badge).borderStyle !== 'none';
                })""")
                assert len(badges) == 5 and all(badges), (width, scheme, badges)
                page.evaluate("window.scrollTo(0, 0)")
                if width == 390:
                    nav_y = page.locator("#bottom-menu").bounding_box()["y"]
                    for selector in (".lead-conclusion", ".personal-fact-value"):
                        box = page.locator(selector).bounding_box()
                        assert box and 0 <= box["y"] and box["y"] + box["height"] <= nav_y, (selector, scheme, box, nav_y)
                page.screenshot(path=str(args.output / f"{width}-{scheme}-first-screen.png"), animations="disabled")
                if width == 390:
                    jump.press("Enter")
                    expect(page.locator("#premium-title")).to_be_focused()
                    card = section.locator(".premium-summary").bounding_box()
                    assert card and 0 <= card["y"] < card["y"] + card["height"] <= nav_y, (scheme, card, nav_y)
                    page.screenshot(path=str(args.output / f"390-{scheme}-preview-with-menu.png"), animations="disabled")
                page.locator("#time-frame").screenshot(
                    path=str(args.output / f"{width}-{scheme}-time-frame.png"), animations="disabled")
                section.screenshot(path=str(args.output / f"{width}-{scheme}-preview.png"), animations="disabled")
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 390, "height": 844})
        boundary = page.locator("#premium-free-boundary")
        expect(boundary).to_be_visible()
        assert boundary.locator(".free-boundary-label").inner_text() == "여기까지 무료"
        assert boundary.locator(".free-boundary-note").inner_text() == "돈·일·관계와 다음 대운, 12개월 흐름의 해석은 정밀 풀이에서"
        assert page.locator("text=여기까지 무료").count() == 1
        # Issue #18: each tier's price is stated once, in the same card as the topic
        # chips, and labelled hypothetical once per price instead of on every topic.
        price = section.locator(".premium-price")
        assert price.count() == 1
        expect(price).to_be_visible()
        assert "9,900원" in price.inner_text() and PRICE_NOTE in price.inner_text()
        section_text = section.inner_text()
        assert section_text.count("9,900") == 1 and section_text.count("3,900") == 1, section_text
        assert section_text.count("가설 가격") == 2, section_text
        # One notice link; the four notices live on the one /terms page.
        terms = section.locator(".premium-terms a")
        assert terms.count() == 1 and terms.get_attribute("href") == "/terms"
        assert section.locator('a[href^="/terms"]').count() == 1
        notice_page = context.request.get(base + "/terms")
        assert notice_page.status == 200
        notice_html = notice_page.text()
        for anchor in NOTICE_ANCHORS:
            assert anchor in notice_html, anchor
        for forbidden in ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지",
                          "조심", "위험", "흉", "액운", "불길", "손해", "경고"):
            assert forbidden not in section_text, forbidden
        assert page.locator("#premium-interest [class*=countdown],#premium-interest [id*=countdown],"
                            "#premium-interest [id*=timer],#premium-interest timer").count() == 0
        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Issue #18: the visible area ends at the top of the dock.
        integrated_height = section.bounding_box()["height"]
        dock_top = page.locator("#bottom-menu").bounding_box()["y"]
        geometry.append({"viewport": "mobile-integrated", "width": 390, "section_height": integrated_height,
                         "available_height": dock_top})
        assert integrated_height <= dock_top, (integrated_height, dock_top)
        page.locator("#premium-outline").screenshot(
            path=str(args.output / "390-premium-outline-free-boundary.png"), animations="disabled")
        section.screenshot(path=str(args.output / "390-premium-summary-card.png"), animations="disabled")
        # Phones fold only the per-chapter scope; titles and states stay visible and
        # one control opens and closes the scope lines.
        toggle = page.locator("#premium-toc-toggle")
        notes = page.locator("#premium-outline .premium-toc-note")
        expect(toggle).to_be_visible()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        assert notes.evaluate_all("items => items.every(item => item.offsetParent === null)")
        toggle.press("Enter")
        expect(toggle).to_have_attribute("aria-expanded", "true")
        assert notes.evaluate_all("items => items.length === 5 && items.every(item => item.offsetParent !== null)")
        page.locator("#premium-outline").screenshot(
            path=str(args.output / "390-premium-outline-expanded.png"), animations="disabled")
        toggle.press("Enter")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        page.set_viewport_size({"width": 1280, "height": 960})
        expect(toggle).to_be_hidden()
        assert notes.evaluate_all("items => items.every(item => item.offsetParent !== null)")
        page.set_viewport_size({"width": 390, "height": 844})
        passed.append("Integrated report: titles and 미리보기/잠김 badges fit all widths in both themes; "
                      "one visible PDF paragraph, one 여기까지 무료 boundary, one price per tier, one /terms "
                      "link, the section fits one 390x844 screen, phones open chapter scope lines with one control; "
                      "no countdown, stars or certainty wording")
        # The interest-receipt contracts below use the daily view.
        open_reading_view(page, "today")
        expect(page.locator("#daily-result")).to_be_visible(timeout=30000)
        expect(section).to_be_visible()

        def button(theme):
            return page.locator(f'[data-premium-interest="{theme}"]')

        def status(theme):
            return page.locator(f"#premium-status-{theme}")

        def expect_idle(theme):
            expect(button(theme)).to_have_attribute("data-confirmed", "false")
            expect(button(theme)).to_have_text(THEME_LABELS[theme])
            expect(button(theme)).to_have_attribute("aria-label", f"{THEME_LABELS[theme]} 관심 있어요")

        def premium_events(theme=None):
            return [e for e in events if e.get("event") == "premium_interest"
                    and (theme is None or e["view"] == theme)]

        button("relationships").focus()
        with page.expect_response(lambda response: urlsplit(response.url).path == "/api/events"
                                  and response.request.post_data_json == {"event": "premium_interest", "view": "relationships"}) as receipt:
            page.keyboard.press("Space")
        assert receipt.value.status == 202 and receipt.value.json()["ok"] is True
        expect(button("relationships")).to_have_attribute("data-confirmed", "true")
        expect(button("relationships")).to_have_text(THEME_LABELS["relationships"])
        expect(button("relationships")).to_have_attribute("aria-label", "연애운 관심 보냈어요")
        expect(status("relationships")).to_have_text(CONFIRMED)
        assert status("relationships").get_attribute("role") == "status"
        section.screenshot(path=str(args.output / "mobile-confirmed-interest.png"), animations="disabled")
        before = len(premium_events("relationships"))
        button("relationships").click()
        expect(status("relationships")).to_contain_text("하루 한 번")
        assert len(premium_events("relationships")) == before
        passed.append("Keyboard activation confirms only after the real202 ACK; repeated same-day interest does not send again")

        state["mode"] = "hold"
        button("resources").click()
        expect(button("resources")).to_be_disabled()
        expect(button("career")).to_be_enabled()
        assert CONFIRMED not in status("resources").inner_text()
        # Direct repeated clicks while awaiting ACK cannot enqueue duplicates.
        button("resources").evaluate("node => { node.click(); node.click(); }")
        assert len(premium_events("resources")) == 1
        assert len(state["held"]) == 1
        state["held"].pop().fulfill(status=503, json={"ok": False, "error": "interest_unavailable", "text": "内部 /private/marker"})
        expect(button("resources")).to_be_enabled()
        expect_idle("resources")
        expect(status("resources")).not_to_have_text(CONFIRMED)
        assert status("resources").inner_text()
        assert "/private/marker" not in status("resources").inner_text()
        section.screenshot(path=str(args.output / "mobile-retry-interest.png"), animations="disabled")
        state["mode"] = "pass"
        button("resources").click()
        expect(status("resources")).to_have_text(CONFIRMED)
        expect(page.locator("#daily-result")).to_be_visible()
        passed.append("Pending state is card-local, duplicate clicks are suppressed,503 shows safe retry and successful retry records interest")

        for mode in ("wrong_status", "false_ack", "bad_json"):
            state["mode"] = mode
            button("career").click()
            expect(button("career")).to_be_enabled()
            expect_idle("career")
            expect(status("career")).not_to_have_text(CONFIRMED)
            assert status("career").inner_text()
        state["mode"] = "pass"
        button("career").click()
        expect(status("career")).to_have_text(CONFIRMED)
        passed.append("HTTP200,202 with okfalse and malformed JSON never become a false acknowledgement; retry succeeds")

        state["mode"] = "hold"
        button("study").click()
        expect(button("study")).to_be_disabled()
        expect(button("study")).to_be_enabled(timeout=11000)
        expect_idle("study")
        assert CONFIRMED not in status("study").inner_text()
        for held in state["held"]:
            try:
                held.fulfill(status=202, json={"ok": True})
            except Error:
                pass  # An aborted request no longer has a live route.
        state["held"].clear()
        expect_idle("study")
        state["mode"] = "pass"
        button("study").click()
        expect(status("study")).to_have_text(CONFIRMED)
        passed.append("Stalled interest request times out and allows retry; a late ACK cannot overwrite the timed-out state")

        with page.expect_response(lambda response: urlsplit(response.url).path == "/api/events"
                                  and response.request.post_data_json == {"event": "premium_interest", "view": "question"}) as receipt:
            button("question").click()
        assert receipt.value.status == 202 and receipt.value.json()["ok"] is True
        expect(status("question")).to_have_text(CONFIRMED)
        expect(button("question")).to_have_attribute("aria-label", "질문 하나 관심 보냈어요")
        assert len(premium_events("question")) == 1
        section.screenshot(path=str(args.output / "mobile-all-five-topics.png"), animations="disabled")
        passed.append("The fifth chip 질문 하나 sends view=question and confirms on the real 202 ACK")

        # Fixed browser wall time moves only UI deduplication to another KST day;
        # the server's real day deduplication has independent HTTP regression tests.
        page.clock.set_fixed_time("2026-11-07T14:59:59Z")
        button("relationships").click()
        expect(status("relationships")).to_have_text(CONFIRMED)
        before = len(premium_events("relationships"))
        button("relationships").click()
        expect(status("relationships")).to_contain_text("하루 한 번")
        assert len(premium_events("relationships")) == before
        page.clock.set_fixed_time("2026-11-07T15:00:01Z")
        button("relationships").click()
        expect(status("relationships")).to_have_text(CONFIRMED)
        assert len(premium_events("relationships")) == before + 1
        passed.append("In-memory confirmation resets at KST midnight; no new browser persistence is introduced")

        state["mode"] = "hold"
        button("resources").click()
        expect(button("resources")).to_be_disabled()
        assert len(state["held"]) == 1
        open_reading_view(page, "tomorrow")
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        expect(section).to_be_visible()
        try:
            state["held"].pop().fulfill(status=202, json={"ok": True})
        except Error:
            pass
        expect_idle("resources")
        assert CONFIRMED not in status("resources").inner_text()
        passed.append("Changing free-reading view cancels pending interest; stale view acknowledgement is ignored")

        button("resources").click()
        expect(button("resources")).to_be_disabled()
        assert len(state["held"]) == 1
        expect(intro).to_have_text(preview["paragraphs"])
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        expect(page.locator("#delete-dialog")).to_be_hidden()
        expect(intro).not_to_have_text(preview["paragraphs"][0])
        expect(page.locator("#time-frame-body")).to_be_empty()
        try:
            state["held"].pop().fulfill(status=202, json={"ok": True})
        except Error:
            pass
        expect(section).to_be_hidden()
        for theme in THEMES:
            expect(status(theme)).to_have_text("")
            expect_idle(theme)
        passed.append("Deleting the synthetic profile clears interest UI and ignores delayed acknowledgement")

        captured = premium_events()
        assert {event["view"] for event in captured} == set(THEMES)
        assert all(set(event) == {"event", "view"} and event["view"] in THEMES for event in captured)
        serialized = json.dumps(captured, ensure_ascii=False)
        assert all(private not in serialized for private in ("1990-05-17", "12:30", "가상<관심검증>", "Asia/Seoul", "email", "phone"))
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert not errors and not external
        passed.append("Only fixed event/theme labels leave the browser; no contacts, profile values, browser storage or external requests")
        context.close()
        browser.close()

    result = {"passed": passed, "page_errors": errors, "external_requests": external,
              "premium_event_count": len(captured), "theme_labels": list(THEMES), "geometry": geometry,
              "scope": "Local Chromium with a synthetic profile, real local ACKs and intercepted error/delay responses. No production data, payments or notifications.",
              "issue13": {"notice_link": "/terms", "notice_anchors": NOTICE_ANCHORS, "outline_states": ["free", "locked", "locked", "locked", "locked"]}}
    (args.output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    server.shutdown()
    thread.join(timeout=10)
    temporary.cleanup()


if __name__ == "__main__":
    main()
