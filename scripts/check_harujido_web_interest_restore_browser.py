"""Issue #29: today's '관심 완료' labels survive a reload; deletion resets them.

Starts the preview app in this process (loopback only, temporary DB) and uses an
invented profile (1990-05-17 12:30, 가상<복원검증>). The done state is read back
from the server's existing same-day receipts in `GET /api/session`; the check
asserts that a reload keeps the labels without re-sending `/api/events`, that a
second browser session sees nothing, that the KST day boundary and profile
deletion reset the labels, and that no browser storage or URL state is written.
All ordered subsets of the original four themes also exercise the same UI round trip.

    python3 scripts/check_harujido_web_interest_restore_browser.py --output qa-out/issue29
"""
import argparse
from datetime import datetime, timezone
from itertools import permutations
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from urllib.parse import urlsplit

from harujido_web_browser_forms import open_birth_form, open_delete_dialog
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
for folder in ("plugins", "web"):
    sys.path.insert(0, str(REPO / folder))
from harujido_web import create_app  # noqa: E402

ORIGINAL_THEMES = ("relationships", "resources", "career", "study")
THEMES = (*ORIGINAL_THEMES, "question")
SAMPLES = ("precise_topic_v1", "single_question_v1")
CONFIRMED = "관심을 기록했어요. 알림은 발송되지 않아요."
# Browser and server wall clocks move together; 14:50Z is 23:50 KST.
DAY_ONE = datetime(2026, 11, 7, 14, 50, tzinfo=timezone.utc)
DAY_TWO = datetime(2026, 11, 7, 15, 5, tzinfo=timezone.utc)
# Counts every write a page could use to remember the state on its own.
STORAGE_SPY = """(() => {
  const writes = [];
  for (const name of ["setItem", "removeItem", "clear"]) {
    const original = Storage.prototype[name];
    Storage.prototype[name] = function (...args) { writes.push(name); return original.apply(this, args); };
  }
  window.__storageWrites = writes;
})();"""


def start_preview():
    temporary = tempfile.TemporaryDirectory(prefix="harujido-interest-restore-")
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(Path(temporary.name) / "preview.sqlite3"),
                      "COOKIE_SECURE": False, "VERSION": "local-preview", "START_CLEANUP": False,
                      "NOW": DAY_ONE})
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return app, server, thread, temporary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    app, server, thread, temporary = start_preview()
    base = f"http://127.0.0.1:{server.server_port}"
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    args.output.mkdir(parents=True, exist_ok=True)
    passed, errors, external, events, sessions = [], [], [], [], []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)

        def only_local(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        def open_context():
            context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            context.route("**/*", only_local)
            context.add_init_script(STORAGE_SPY)
            page = context.new_page()
            page.clock.set_fixed_time(DAY_ONE)
            page.on("pageerror", lambda error: errors.append(str(error)))

            def capture(request):
                path = urlsplit(request.url).path
                if path == "/api/events":
                    events.append(request.post_data_json)

            def session_response(response):
                if urlsplit(response.url).path == "/api/session":
                    sessions.append({"cache": response.headers.get("cache-control"),
                                     "interest": response.json().get("interest")})

            page.on("request", capture)
            page.on("response", session_response)
            return context, page

        def interest_events(event="premium_interest"):
            return [item for item in events if item.get("event") == event]

        def button(page, theme):
            return page.locator(f'[data-premium-interest="{theme}"]')

        def register(page, name):
            page.goto(base)
            expect(page.locator("#empty-state")).to_be_visible()
            open_birth_form(page)
            page.locator("#display-name").fill(name)
            page.locator("#birth-date").fill("1990-05-17")
            page.locator("#unknown-time").uncheck()
            page.locator("#birth-time").fill("12:30")
            page.locator("#gender").select_option("female")
            page.locator("#save-button").click()
            expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
            expect(page.locator("#premium-interest")).to_be_visible()

        def done(page):
            return {theme for theme in THEMES if button(page, theme).get_attribute("data-confirmed") == "true"}

        def no_browser_state(page):
            assert page.evaluate("localStorage.length + sessionStorage.length") == 0
            assert page.evaluate("window.__storageWrites.length") == 0
            assert urlsplit(page.url).query == ""
            assert urlsplit(page.url).fragment in {"", "view-today"}, page.url

        context, page = open_context()
        register(page, "가상<복원검증>")
        assert done(page) == set()
        selected_topics = ("career", "study", "question")
        for theme in selected_topics:
            button(page, theme).click()
            expect(page.locator(f"#premium-status-{theme}")).to_have_text(CONFIRMED)
        assert len(interest_events()) == len(selected_topics)
        passed.append("The local server acknowledges theme interests including the question topic")

        before_events, before_sessions = len(events), len(sessions)
        page.reload()
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        expect(page.locator("#premium-interest")).to_be_visible()
        expect(button(page, "career")).to_have_attribute("data-confirmed", "true")
        assert done(page) == set(selected_topics), done(page)
        assert "관심 보냈어요" in button(page, "study").get_attribute("aria-label")
        restored = sessions[before_sessions]
        assert restored["cache"] == "no-store", restored
        assert restored["interest"] == {"day": "2026-11-07", "premium_interest": sorted(selected_topics),
                                        "product_sample_interest": []}, restored
        assert len(interest_events()) == len(selected_topics), "a reload must not re-send interest"
        button(page, "career").click()
        expect(page.locator("#premium-status-career")).to_contain_text("하루 한 번")
        assert len(interest_events()) == len(selected_topics), "an already-done label must not POST again"
        assert all(item.get("event") != "premium_interest" for item in events[before_events:])
        no_browser_state(page)
        passed.append("Reload restores today's done labels from GET /api/session (no-store); pressing one again sends nothing")

        other_context, other = open_context()
        register(other, "가상<다른세션>")
        assert done(other) == set()
        assert sessions[-1]["interest"]["premium_interest"] == [], sessions[-1]
        other.reload()
        expect(other.locator("#premium-interest")).to_be_visible(timeout=20000)
        assert done(other) == set()
        no_browser_state(other)
        other_context.close()
        passed.append("A second browser session sees none of the first session's labels")

        # Product sample interest is restored only after the visitor opens the sample
        # again: /samples makes no API request on load.
        def sample_control(page, control, product):
            return page.locator(f'[data-sample-{control}="{product}"]')

        page.goto(base + "/samples")
        for product in SAMPLES:
            sample_control(page, "open", product).click()
            expect(sample_control(page, "status", product)).to_contain_text("샘플 조회를 기록했어요", timeout=10000)
            sample_control(page, "adult", product).check()
            sample_interest = sample_control(page, "interest", product)
            sample_interest.click()
            expect(sample_interest).to_have_attribute("data-confirmed", "true")
        receipts = [{"event": "product_sample_interest", "view": product} for product in SAMPLES]
        assert interest_events("product_sample_interest") == receipts
        session_count = len(sessions)
        page.reload()
        page.wait_for_load_state("networkidle")
        assert len(sessions) == session_count, "the samples page must not look up the session on load"
        for product in SAMPLES:
            sample_interest = sample_control(page, "interest", product)
            expect(sample_interest).to_have_attribute("data-confirmed", "false")
            sample_control(page, "open", product).click()
            expect(sample_interest).to_have_attribute("data-confirmed", "true", timeout=10000)
            expect(sample_control(page, "status", product)).to_contain_text("오늘 이미 관심을 남겼어요")
            expect(sample_interest).to_be_disabled()
        assert len(sessions) == session_count + 1
        assert sessions[-1]["interest"]["product_sample_interest"] == list(SAMPLES), sessions[-1]
        assert interest_events("product_sample_interest") == receipts
        no_browser_state(page)
        passed.append("Each product's interest is restored after reopening its sample, without a second interest POST")

        other_context, other = open_context()
        other.goto(base + "/samples")
        for product in SAMPLES:
            sample_control(other, "open", product).click()
            expect(sample_control(other, "status", product)).to_contain_text("샘플 조회를 기록했어요", timeout=10000)
            expect(sample_control(other, "interest", product)).to_have_attribute("data-confirmed", "false")
        assert sessions[-1]["interest"]["product_sample_interest"] == [], sessions[-1]
        no_browser_state(other)
        other_context.close()
        passed.append("Opening the same samples in a new browser session sees no previous confirmations")

        # KST midnight: the same session's receipts belong to yesterday.
        app.config["NOW"] = DAY_TWO
        page.clock.set_fixed_time(DAY_TWO)
        page.goto(base)
        expect(page.locator("#premium-interest")).to_be_visible(timeout=20000)
        assert sessions[-1]["interest"] == {"day": "2026-11-08", "premium_interest": [],
                                            "product_sample_interest": []}, sessions[-1]
        assert done(page) == set()
        app.config["NOW"] = DAY_ONE
        page.clock.set_fixed_time(DAY_ONE)
        page.reload()
        expect(page.locator("#premium-interest")).to_be_visible(timeout=20000)
        expect(button(page, "career")).to_have_attribute("data-confirmed", "true")
        passed.append("After KST midnight the labels reset; the previous day's receipts are not offered")

        open_delete_dialog(page)
        # The page clears the old profile before requesting the new session.
        # Wait for that response so the assertion cannot read the old receipts.
        with page.expect_response("**/api/session") as fresh:
            page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        assert fresh.value.ok and fresh.value.json()["interest"] == {
            "day": "2026-11-07", "premium_interest": [], "product_sample_interest": [],
        }
        expect(page.locator("#status")).to_have_text("출생정보를 삭제했습니다.")
        assert done(page) == set()
        assert sessions[-1]["interest"]["premium_interest"] == [], sessions[-1]
        page.reload()
        expect(page.locator("#empty-state")).to_be_visible()
        register(page, "가상<삭제후>")
        assert done(page) == set()
        assert sessions[-1]["interest"]["premium_interest"] == [], sessions[-1]
        assert sessions[-1]["interest"]["product_sample_interest"] == [], sessions[-1]
        page.locator("#premium-interest").screenshot(path=str(args.output / "after-delete.png"), animations="disabled")
        no_browser_state(page)
        passed.append("Profile deletion resets the labels, also after a reload and a new registration")

        # Regression 2cbce6c: restoration must depend only on today's receipts,
        # regardless of which themes were chosen or the order of their clicks.
        # Enumerate every ordered subset (65 traces), including no selection.
        generated_traces = 0
        for size in range(len(ORIGINAL_THEMES) + 1):
            for order in permutations(ORIGINAL_THEMES, size):
                generated_traces += 1
                case_context, case_page = open_context()
                before = len(interest_events())
                expected_events = [{"event": "premium_interest", "view": theme} for theme in order]
                expected_receipt = {"day": "2026-11-07", "premium_interest": sorted(order),
                                    "product_sample_interest": []}
                try:
                    register(case_page, f"가상<조합{generated_traces}>")
                    assert done(case_page) == set(), order
                    selected = set()
                    for theme in order:
                        button(case_page, theme).click()
                        expect(case_page.locator(f"#premium-status-{theme}")).to_have_text(CONFIRMED)
                        selected.add(theme)
                        assert done(case_page) == selected, order
                    no_browser_state(case_page)
                    for duplicate_clicks in (True, False):
                        case_page.reload()
                        expect(case_page.locator("#premium-interest")).to_be_visible(timeout=20000)
                        for theme in THEMES:
                            expect(button(case_page, theme)).to_have_attribute(
                                "data-confirmed", str(theme in selected).lower())
                        assert sessions[-1]["cache"] == "no-store", order
                        assert sessions[-1]["interest"] == expected_receipt, order
                        assert interest_events()[before:] == expected_events, order
                        if duplicate_clicks:
                            for theme in reversed(order):
                                button(case_page, theme).click()
                                expect(case_page.locator(f"#premium-status-{theme}")).to_contain_text("하루 한 번")
                        assert interest_events()[before:] == expected_events, order
                        no_browser_state(case_page)
                except AssertionError as error:
                    raise AssertionError(f"Interest restoration trace {order!r} failed") from error
                finally:
                    case_context.close()
        passed.append(f"All {generated_traces} ordered theme subsets preserve only server receipts across two reloads and duplicate clicks")

        serialized = json.dumps(events, ensure_ascii=False)
        assert all(private not in serialized for private in ("1990-05-17", "12:30", "가상<"))
        assert not errors and not external, (errors, external)
        passed.append("No page errors, external requests, browser storage writes or URL state")
        context.close()
        browser.close()

    result = {"passed": passed, "page_errors": errors, "external_requests": external,
              "generated_interest_traces": generated_traces,
              "event_count": len(events), "session_responses": len(sessions),
              "scope": "Local Chromium with synthetic profiles and a temporary DB. No production data."}
    (args.output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    server.shutdown()
    thread.join(timeout=10)
    temporary.cleanup()


if __name__ == "__main__":
    main()
