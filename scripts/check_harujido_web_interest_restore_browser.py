"""Issue #29: today's sample interest receipts survive a reload; deletion and KST midnight reset them.

Starts the preview app in this process (loopback only, temporary DB) and uses an
invented profile (1990-05-17 12:30, 가상<복원검증>). Checks that the home page shows only
the single-line /2027 notice without retired theme chips, and verifies server-receipt
restoration across /samples and /2027 via `GET /api/session` (`Cache-Control: no-store`):
reload keeps confirmations without duplicate `/api/events`, a second session sees nothing,
KST midnight and profile deletion reset receipts, and no browser storage or URL state is written.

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

SAMPLES = ("precise_topic_v1", "single_question_v1")
NEW_YEAR = "new_year_2027_v1"
PRODUCTS = (*SAMPLES, NEW_YEAR)
CONFIRMED = "관심을 기록했어요. 결제나 알림 신청은 진행되지 않아요."
# Browser and server wall clocks move together; 14:50Z is 23:50 KST.
DAY_ONE = datetime(2026, 11, 7, 14, 50, tzinfo=timezone.utc)
DAY_TWO = datetime(2026, 11, 7, 15, 5, tzinfo=timezone.utc)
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
                if urlsplit(request.url).path == "/api/events":
                    events.append(request.post_data_json)

            def session_response(response):
                if urlsplit(response.url).path == "/api/session":
                    sessions.append({"cache": response.headers.get("cache-control"),
                                     "interest": response.json().get("interest")})

            page.on("request", capture)
            page.on("response", session_response)
            return context, page

        def interest_events(event="product_sample_interest"):
            return [item for item in events if item.get("event") == event]

        def sample_control(page, control, product):
            return page.locator(f'[data-sample-{control}="{product}"]')

        def page_for_product(product):
            return base + ("/2027" if product == NEW_YEAR else "/samples")

        def open_product(page, product):
            target = page_for_product(product)
            if page.url != target:
                page.goto(target)
                page.wait_for_load_state("networkidle")
            sample_control(page, "open", product).click()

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
            expect(page.locator("#new-year-notice-link")).to_have_attribute("href", "/2027")
            expect(page.locator("[data-premium-interest]")).to_have_count(0)

        def no_browser_state(page):
            assert page.evaluate("localStorage.length + sessionStorage.length") == 0
            assert page.evaluate("window.__storageWrites.length") == 0
            assert urlsplit(page.url).query == ""
            assert urlsplit(page.url).fragment in {"", "view-today"}, page.url

        context, page = open_context()
        register(page, "가상<복원검증>")
        assert sessions[-1]["cache"] == "no-store"
        assert sessions[-1]["interest"] == {
            "day": "2026-11-07", "premium_interest": [], "product_sample_interest": [],
        }, sessions[-1]
        no_browser_state(page)
        passed.append("Home shows single-line /2027 notice without retired theme chips and GET /api/session is no-store")

        # Product sample & /2027 interest restore only after deliberate open; page load makes no API call.
        for product in PRODUCTS:
            open_product(page, product)
            expected_view_msg = "조회를 기록했어요" if product == NEW_YEAR else "샘플 조회를 기록했어요"
            expect(sample_control(page, "status", product)).to_contain_text(expected_view_msg, timeout=10000)
            sample_control(page, "adult", product).check()
            sample_interest = sample_control(page, "interest", product)
            sample_interest.click()
            expect(sample_interest).to_have_attribute("data-confirmed", "true")
            expect(sample_control(page, "status", product)).to_have_text(CONFIRMED)
        receipts = [{"event": "product_sample_interest", "view": product} for product in PRODUCTS]
        assert interest_events() == receipts

        for url, group in ((base + "/samples", SAMPLES), (base + "/2027", (NEW_YEAR,))):
            session_count = len(sessions)
            page.goto(url)
            page.wait_for_load_state("networkidle")
            assert len(sessions) == session_count, f"{url} must not look up session on load"
            for product in group:
                sample_interest = sample_control(page, "interest", product)
                expect(sample_interest).to_have_attribute("data-confirmed", "false")
                sample_control(page, "open", product).click()
                expect(sample_interest).to_have_attribute("data-confirmed", "true", timeout=10000)
                expect(sample_control(page, "status", product)).to_contain_text("오늘 이미 관심을 남겼어요")
                expect(sample_interest).to_be_disabled()
        assert sessions[-1]["cache"] == "no-store"
        assert sessions[-1]["interest"]["product_sample_interest"] == sorted(PRODUCTS), sessions[-1]
        assert interest_events() == receipts, "reopen after reload must not re-send interest"
        no_browser_state(page)
        passed.append("Each product sample and /2027 interest is restored on reopen without a second interest POST")

        other_context, other = open_context()
        for product in PRODUCTS:
            open_product(other, product)
            expect(sample_control(other, "status", product)).to_contain_text("조회를 기록했어요", timeout=10000)
            expect(sample_control(other, "interest", product)).to_have_attribute("data-confirmed", "false")
        assert sessions[-1]["interest"]["product_sample_interest"] == [], sessions[-1]
        no_browser_state(other)
        other_context.close()
        passed.append("Opening /samples and /2027 in a second session sees no previous confirmations")

        # KST midnight: the same session's receipts belong to yesterday.
        app.config["NOW"] = DAY_TWO
        page.clock.set_fixed_time(DAY_TWO)
        for product in PRODUCTS:
            open_product(page, product)
            expect(sample_control(page, "status", product)).to_contain_text("조회를 기록했어요", timeout=10000)
            expect(sample_control(page, "interest", product)).to_have_attribute("data-confirmed", "false")
        assert sessions[-1]["interest"] == {
            "day": "2026-11-08", "premium_interest": [], "product_sample_interest": [],
        }, sessions[-1]

        app.config["NOW"] = DAY_ONE
        page.clock.set_fixed_time(DAY_ONE)
        page.goto(base + "/2027")
        page.wait_for_load_state("networkidle")
        sample_control(page, "open", NEW_YEAR).click()
        expect(sample_control(page, "interest", NEW_YEAR)).to_have_attribute("data-confirmed", "true", timeout=10000)
        passed.append("After KST midnight the labels reset; previous day receipts remain isolated to DAY_ONE")

        # Profile deletion from home resets all receipts across reload and re-registration.
        page.goto(base)
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        open_delete_dialog(page)
        with page.expect_response("**/api/session") as fresh:
            page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        assert fresh.value.ok and fresh.value.json()["interest"] == {
            "day": "2026-11-07", "premium_interest": [], "product_sample_interest": [],
        }
        expect(page.locator("#status")).to_have_text("출생정보를 삭제했습니다.")
        page.reload()
        expect(page.locator("#empty-state")).to_be_visible()
        register(page, "가상<삭제후>")
        assert sessions[-1]["interest"]["product_sample_interest"] == [], sessions[-1]
        page.locator("#premium-interest").screenshot(path=str(args.output / "after-delete.png"), animations="disabled")
        open_product(page, NEW_YEAR)
        expect(sample_control(page, "interest", NEW_YEAR)).to_have_attribute("data-confirmed", "false", timeout=10000)
        no_browser_state(page)
        passed.append("Home deletion resets sample/2027 receipts across reload and re-registration")

        # Exhaustive ordered subset check across all 3 products (16 traces).
        generated_traces = 0
        for size in range(len(PRODUCTS) + 1):
            for order in permutations(PRODUCTS, size):
                generated_traces += 1
                case_context, case_page = open_context()
                before = len(interest_events())
                expected_events = [{"event": "product_sample_interest", "view": product} for product in order]
                expected_receipt = {"day": "2026-11-07", "premium_interest": [],
                                    "product_sample_interest": sorted(order)}
                try:
                    if not order:
                        case_page.goto(base + "/samples")
                        case_page.wait_for_load_state("networkidle")
                    for product in order:
                        open_product(case_page, product)
                        expect(sample_control(case_page, "status", product)).to_contain_text("조회를 기록했어요", timeout=10000)
                        sample_control(case_page, "adult", product).check()
                        btn = sample_control(case_page, "interest", product)
                        btn.click()
                        expect(btn).to_have_attribute("data-confirmed", "true")
                    no_browser_state(case_page)
                    for duplicate_open in (True, False):
                        for url, group in ((base + "/samples", SAMPLES), (base + "/2027", (NEW_YEAR,))):
                            case_page.goto(url)
                            case_page.wait_for_load_state("networkidle")
                            for product in group:
                                sample_control(case_page, "open", product).click()
                                expected_done = product in order
                                expect(sample_control(case_page, "interest", product)).to_have_attribute(
                                    "data-confirmed", str(expected_done).lower(), timeout=10000)
                                if expected_done and duplicate_open:
                                    expect(sample_control(case_page, "status", product)).to_contain_text("오늘 이미 관심을 남겼어요")
                                    expect(sample_control(case_page, "interest", product)).to_be_disabled()
                                elif not expected_done:
                                    expect(sample_control(case_page, "status", product)).to_contain_text("조회를 기록했어요", timeout=10000)
                        assert sessions[-1]["cache"] == "no-store", order
                        assert sessions[-1]["interest"] == expected_receipt, order
                        assert interest_events()[before:] == expected_events, order
                        no_browser_state(case_page)
                except AssertionError as error:
                    raise AssertionError(f"Interest restoration trace {order!r} failed") from error
                finally:
                    case_context.close()
        passed.append(f"All {generated_traces} ordered product subsets preserve only server receipts across reloads")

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
