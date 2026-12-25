"""Real loopback browser contract; synthetic inputs and no external requests."""
from contextlib import contextmanager
from pathlib import Path
import secrets
import sys
import os

import pytest
from threading import Thread

from harujido_web_browser_forms import open_birth_form, open_chart_page, open_delete_dialog, open_free_entry, open_special_form
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import create_app


@contextmanager
def preview(tmp_path):
    app = create_app({"TESTING": True, "CONCERN_PREVIEW_ENABLED": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "browser.sqlite3"), "COOKIE_SECURE": False})
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_lunar_register_reload_edit_partner_and_solar_reset(tmp_path, width):
    with preview(tmp_path) as url, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": width, "height": 844})
        page = context.new_page()
        errors, external = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        def route(request):
            if not request.request.url.startswith(url + "/"):
                external.append(request.request.url)
                request.abort()
            else:
                request.continue_()
        context.route("**/*", route)
        page.goto(url)
        open_birth_form(page)
        expect(page.locator("#birth-calendar")).to_be_visible()
        page.locator("#birth-calendar").select_option("lunar")
        # A lunar February 30 must not be constrained by Gregorian type=date.
        page.locator("#birth-date").fill("2023-02-30")
        assert page.locator("#birth-date").evaluate("e => e.checkValidity()")
        expect(page.locator("#birth-date-preview")).to_have_text("양력 2023년 3월 21일로 계산해요")
        page.locator("#birth-leap-month").check()
        expect(page.locator("#birth-date-preview")).to_contain_text("29일까지")
        assert not page.locator("#birth-form").evaluate("f => f.checkValidity()")
        page.locator("#birth-date").fill("2023-02-01")
        expect(page.locator("#birth-date-preview")).to_have_text("양력 2023년 3월 22일로 계산해요")
        assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        if os.environ.get("LUNAR_SCREENSHOTS"):
            output = Path(os.environ["LUNAR_SCREENSHOTS"])
            output.mkdir(parents=True, exist_ok=True)
            page.locator(".form-card").screenshot(path=str(output / f"lunar-form-{width}.png"))
        page.locator('#birth-form button[type="submit"]').click()
        expect(page.locator("#form-error")).to_be_hidden()
        expect(page.locator("#save-button")).to_be_enabled()
        result = page.request.get(url + "/api/session").json()["profile"]
        assert result["birth_date"] == "2023-03-22"
        expect(page.locator("#birth-input-label")).to_have_text("내 생일 · 음력 2023년 윤2월 1일(양력 2023년 3월 22일)")
        page.reload()
        expect(page.locator("#birth-date")).to_have_value("2023-02-01")
        expect(page.locator("#birth-leap-month")).to_be_checked()
        open_birth_form(page)
        page.locator("#display-name").fill("가상 음력")
        with page.expect_response("**/api/profile"):
            page.locator('#birth-form button[type="submit"]').click()
        assert page.request.get(url + "/api/session").json()["profile"]["birth_date"] == "2023-03-22"
        open_special_form(page, "compat")
        page.locator("#partner-calendar").select_option("lunar")
        page.locator("#partner-date").fill("2017-05-01")
        page.locator("#partner-leap-month").check()
        expect(page.locator("#partner-date-preview")).to_have_text("양력 2017년 6월 24일로 계산해요")
        with page.expect_response("**/api/compat") as response:
            page.locator("#compat-submit").click()
        assert response.value.status == 200
        assert response.value.json()["computed"]
        expect(page.locator("#partner-calendar-basis")).to_have_text("상대 생일 · 음력 윤달")
        expect(page.locator("#compat-result")).not_to_contain_text("2017년")
        expect(page.locator("#partner-calendar")).to_have_value("solar")
        expect(page.locator("#partner-date-preview")).to_be_empty()
        assert page.locator("#partner-date").get_attribute("type") == "date"
        sibling = context.new_page()
        sibling.on("pageerror", lambda error: errors.append(str(error)))
        sibling.goto(url)
        expect(sibling.locator("#birth-date")).to_have_value("2023-02-01")
        expect(sibling.locator("#birth-leap-month")).to_be_checked()
        open_chart_page(sibling, "markers")
        sibling.locator("#natal-markers > summary").click()
        expect(sibling.locator("#natal-marker-results h4")).to_have_text(["원진", "도화", "십이신살", "귀인·특수 신살"])
        open_birth_form(page)
        page.locator("#birth-calendar").select_option("solar")
        expect(page.locator("#birth-leap-month")).not_to_be_checked()
        page.locator("#birth-date").fill("2023-03-22")
        with page.expect_response("**/api/profile"):
            page.locator('#birth-form button[type="submit"]').click()
        result = page.request.get(url + "/api/session").json()["profile"]
        assert result["birth_calendar"] == "solar" and not result["birth_leap_month"]
        expect(sibling.locator("#birth-calendar")).to_have_value("solar")
        expect(sibling.locator("#birth-leap-month")).not_to_be_checked()
        expect(sibling.locator("#birth-date")).to_have_value("")
        expect(sibling.locator("#natal-marker-results")).to_be_empty()
        expect(sibling.locator("#daily-action")).to_be_empty()
        expect(sibling.locator("#reading-panel")).to_be_hidden()
        expect(sibling.locator("#birth-input-label")).to_be_empty()
        expect(sibling.locator("#birth-date-preview")).to_be_empty()
        expect(page.locator("#birth-input-label")).to_have_text("내 생일 · 양력 2023년 3월 22일")
        assert not errors and not external
        browser.close()


def capture(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if os.environ.get("LUNAR_SCREENSHOTS"):
        output = Path(os.environ["LUNAR_SCREENSHOTS"])
        output.mkdir(parents=True, exist_ok=True)
        page.evaluate("document.fonts.ready")
        width = page.viewport_size["width"]
        page.screenshot(path=output / f"{width}-{name}.png", animations="disabled", scale="css")


@pytest.mark.parametrize("width,height", [(320, 640), (390, 844), (1280, 900)])
def test_keyword_previews_locally_and_only_submits_a_valid_date(tmp_path, width, height):
    with preview(tmp_path) as url, sync_playwright() as p, p.chromium.launch() as browser:
        context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=width < 800,
                                      has_touch=width < 800, locale="ko-KR", timezone_id="Asia/Seoul")
        page = context.new_page()
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request))
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/")
                      else route.abort())
        page.goto(url + "/2027", wait_until="networkidle")
        calendar, leap = page.locator("#keyword-calendar"), page.locator("#keyword-leap")
        field, note = page.locator("#keyword-date"), page.locator("#keyword-date-preview")
        submit = page.locator("#keyword-submit")
        expect(calendar).to_have_value("solar")
        expect(leap).to_be_hidden()
        field.fill("19871015")
        field.blur()
        expect(note).to_be_hidden()
        capture(page, "solar")
        calendar.select_option("lunar")
        expect(leap).to_be_visible()
        field.fill("19870823")
        field.blur()
        expect(note).to_have_text("양력 1987년 10월 15일로 계산해요")
        capture(page, "lunar")
        field.fill("20230201")
        leap.check()
        expect(note).to_have_text("양력 2023년 3월 22일로 계산해요")
        capture(page, "leap")
        field.fill("20240201")
        field.blur()
        expect(note).to_contain_text("윤달이 없어요")
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(submit).to_be_disabled()
        capture(page, "error")
        field.press("Enter")
        leap.uncheck()
        expect(submit).to_be_enabled()
        for invalid, reason in (("20230130", "29일까지"), ("20501119", "2050년"), ("18991231", "1900년")):
            field.fill(invalid)
            expect(note).to_contain_text(reason)
            expect(submit).to_be_disabled()
        field.fill("2023-02-01")
        leap.check()
        assert not any(r.url.startswith(url + "/api/") for r in requests)
        assert not context.cookies()
        with page.expect_response("**/api/2027/keyword") as response:
            submit.click()
        assert response.value.status == 200
        assert response.value.request.post_data_json == {
            "birth_date": "2023-02-01", "birth_calendar": "lunar", "birth_leap_month": True}
        expect(page.locator("#keyword-birth")).to_have_text("음력 2023년 윤2월 1일(양력 2023년 3월 22일) 기준")
        capture(page, "keyword")
        # Trigger a real aggregate event while both birth dates are displayed.
        with page.expect_response("**/api/events") as event:
            page.locator(".book-open").press("Enter")
        assert event.value.status == 202
        assert event.value.request.post_data_json == {
            "event": "product_sample_viewed", "view": "new_year_2027_v1"}
        page.locator(".year-preview > summary").press("Enter")
        calendar.select_option("solar")
        expect(leap).to_be_hidden()
        expect(leap).not_to_be_checked()
        expect(note).to_be_empty()
        expect(page.locator("#keyword-result")).to_be_hidden()
        expect(page.locator("#keyword-birth")).to_be_empty()
        # March 22 in Korea while UTC still reads March 21.
        page.clock.set_fixed_time("2023-03-21T16:00:00Z")
        field.fill("20230322")
        expect(submit).to_be_enabled()
        field.fill("20230323")
        expect(note).to_contain_text("미래")
        calendar.select_option("lunar")
        leap.check()
        field.fill("20230201")
        expect(note).to_have_text("양력 2023년 3월 22일로 계산해요")
        field.fill("20230202")
        expect(note).to_contain_text("미래")
        expect(submit).to_be_disabled()
        page.clock.set_fixed_time("2023-03-22T15:01:00Z")
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(note).to_have_text("양력 2023년 3월 23일로 계산해요")
        expect(submit).to_be_enabled()
        calendar.select_option("solar")
        field.fill("20230324")
        expect(submit).to_be_disabled()
        page.clock.set_fixed_time("2023-03-23T15:01:00Z")
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(note).to_be_hidden()
        expect(submit).to_be_enabled()
        assert page.evaluate("!localStorage.length && !sessionStorage.length")
        for request in requests:
            assert request.url.startswith(url + "/")
            assert not any(year in request.url for year in ("1987", "2023", "2024", "2050"))
            if request.url.endswith("/api/events"):
                assert "birth" not in request.post_data and "2023" not in request.post_data
        assert not errors


@pytest.mark.parametrize("width", [390, 1280])
def test_wizard_and_concern_show_the_same_pre_submit_feedback(tmp_path, width):
    with preview(tmp_path) as url, sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": width, "height": 844}, timezone_id="America/New_York")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        open_free_entry(page)
        expect(page.locator("#wizard-year")).to_be_in_viewport()
        page.locator('[data-calendar="lunar"]').click()
        for part, value in (("year", "1987"), ("month", "8"), ("day", "23")):
            page.locator("#wizard-" + part).fill(value)
        note = page.locator("#wizard-date-preview")
        expect(note).to_have_text("양력 1987년 10월 15일로 계산해요")
        capture(page, "wizard")
        page.locator("#wizard-leap").check()
        expect(note).to_be_hidden()
        expect(page.locator("#wizard-date-error")).to_contain_text("윤달이 없어요")
        page.locator("#wizard-submit").click()
        expect(page.locator("#wizard-year")).to_be_visible()
        page.locator('[data-calendar="solar"]').click()
        expect(page.locator("#wizard-leap")).not_to_be_checked()
        expect(page.locator("#wizard-date-error")).to_be_hidden()
        page.locator('[data-calendar="lunar"]').click()
        page.locator("#wizard-submit").click()
        expect(page.locator("#birth-input-label")).to_contain_text("음력 1987년 8월 23일(양력 1987년 10월 15일)")
        capture(page, "entry-result")
        expect(note).to_be_empty()
        # The inline flow has now saved a profile. Start the concern form empty.
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#wizard-year")).to_be_visible()
        assert page.request.get(url + "/api/session").json()["profile"] is None
        page.goto(url + "/preview/concern")
        page.locator('[name="birth_calendar"]').select_option("lunar")
        field = page.locator('[name="birth_date"]')
        leap = page.locator('[name="birth_leap_month"]')
        field.fill("2023-02-30")
        leap.check()
        expect(page.locator("#concern-birth-date-preview")).to_contain_text("29일까지")
        assert not field.evaluate("e => e.checkValidity()")
        field.fill("2023-02-01")
        expect(page.locator("#concern-birth-date-preview")).to_have_text("양력 2023년 3월 22일로 계산해요")
        capture(page, "concern")
        page.locator("#profile-save").click()
        expect(page.locator("#profile-birth-label")).to_have_text("음력 2023년 윤2월 1일(양력 2023년 3월 22일)")
        expect(page.locator("#concern-birth-date-preview")).to_be_empty()
        assert not errors


@pytest.mark.parametrize("view", ["compat", "dday", "concern", "concern-deleted"])
def test_stale_birth_clears_without_cross_tab_signals(tmp_path, view):
    with preview(tmp_path) as url, sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.add_init_script("window.BroadcastChannel = undefined")
        api = page.request
        headers = {"X-CSRF-Token": api.get(url + "/api/session").json()["csrf"]}
        profile = url + "/api/profile"
        assert api.put(profile, headers=headers, data={"birth_date": "1987-08-23", "birth_calendar": "lunar"}).ok
        concern = view.startswith("concern")
        page.goto(url + ("/preview/concern" if concern else "/"), wait_until="networkidle")
        label = page.locator("#profile-birth-label" if concern else "#birth-input-label")
        expect(label).to_contain_text("양력 1987년 10월 15일")
        if not concern:
            open_special_form(page, view)
        if view == "concern-deleted":
            assert api.delete(profile, headers=headers).ok
            assert api.get(url + "/api/session").ok
        else:
            assert api.put(profile, headers=headers, data={"birth_date": "1998-05-02"}).ok
        if concern:
            page.locator('[data-concern="work"]').click()
            expect(page.locator("#concern-refresh")).to_be_visible()
            expect(page.locator("#concern-result-section")).to_be_hidden()
        else:
            if view == "compat":
                page.locator("#partner-date").fill("1995-05-23")
                page.locator("#compat-submit").click()
            else:
                page.locator("#date-submit").click()
            expect(page.locator("#reading-panel")).to_be_hidden()
            expect(page.locator("#birth-date-preview")).to_be_empty()
            expect(page.locator("#birth-date")).to_have_value("")
        expect(label).to_be_empty()


@pytest.mark.parametrize("action", ["share-401", "share-403", "first-open", "reopen"])
def test_keyword_forgets_deleted_session_without_cross_tab_signals(tmp_path, action):
    with preview(tmp_path) as url, sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.add_init_script("window.BroadcastChannel = undefined")
        page.goto(url + "/2027")
        page.locator("#keyword-calendar").select_option("lunar")
        page.locator("#keyword-leap").check()
        page.locator("#keyword-date").fill("20250601")
        page.locator("#keyword-submit").click()
        expect(page.locator("#keyword-birth")).to_contain_text("양력 2025년 7월 25일")
        events = []
        page.on("request", lambda r: events.append(r.post_data_json) if r.url == url + "/api/events" else None)
        if action != "first-open":
            page.locator(".book-open").click()
            expect(page.locator("[data-sample-status]")).to_contain_text("샘플 조회를 기록했어요")
            page.locator("[data-feedback-toggle]").check()
            page.locator("#feedback-text").fill("LOCAL_DRAFT")
        if action == "reopen":
            # Reopening the same session preserves its draft without a second view.
            page.locator(".year-preview > summary").press("Enter")
            page.route("**/api/session", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
            page.locator(".book-open").click()
            expect(page.locator("[data-sample-status]")).to_contain_text("조회 기록을 확인하지 못했어요")
            expect(page.locator("#feedback-text")).to_be_hidden()
            expect(page.locator("[data-feedback-toggle]")).to_be_disabled()
            page.locator(".book-open").click()
            expect(page.locator("#feedback-text")).to_be_visible()
            expect(page.locator("#feedback-text")).to_have_value("LOCAL_DRAFT")
            page.locator(".book-open").click()
            expect(page.locator("#feedback-text")).to_be_hidden()
            assert events == [{"event": "product_sample_viewed", "view": "new_year_2027_v1"}]

        # The other tab removes the cookie and may start a replacement session.
        api = page.request
        headers = {"X-CSRF-Token": api.get(url + "/api/session").json()["csrf"]}
        assert api.delete(url + "/api/profile", headers=headers).ok
        if action in ("share-403", "reopen"):
            assert api.get(url + "/api/session").ok
        if action in ("first-open", "reopen"):
            page.locator(".book-open").click()
        else:
            page.evaluate("""delay => {
              Object.defineProperty(navigator, "share", {value: undefined});
              Object.defineProperty(navigator, "clipboard", {value: {writeText: async () => {
                if (delay) await new Promise(resolve => { window.finishCopy = resolve; });
                throw new Error("clipboard unavailable");
              }}});
            }""", action == "share-403")
            with page.expect_response("**/api/events") as receipt:
                page.locator("#year-share").click()
            assert receipt.value.status == (401 if action == "share-401" else 403)
            assert receipt.value.request.post_data_json == {"event": "share_requested", "view": "new_year_2027_v1"}
        expect(page.locator("#keyword-date")).to_have_value("")
        expect(page.locator("#keyword-date-preview")).to_be_empty()
        expect(page.locator("#keyword-leap")).not_to_be_checked()
        expect(page.locator("#keyword-birth")).to_be_empty()
        expect(page.locator("#keyword-value")).to_be_empty()
        expect(page.locator("#keyword-result")).to_be_hidden()
        expect(page.locator("#feedback-text")).to_have_value("")
        if action == "share-403":
            expect(page.locator("#year-share")).to_be_disabled()
            page.evaluate("finishCopy()")
        if action.startswith("share-"):
            expect(page.locator("#year-share-link")).to_be_visible()
            expect(page.locator("#year-share-link")).to_have_value("https://harujido.kr/2027?ref=share")
        page.locator(".book-open").click()
        expect(page.locator("[data-sample-status]")).to_contain_text("샘플 조회를 기록했어요")
        expect(page.locator("#keyword-date")).to_have_value("")


def test_wizard_forgets_leap_month_and_location_after_submission_and_deletion(tmp_path):
    with preview(tmp_path) as url, sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(url)
        open_free_entry(page)
        expect(page.locator("#wizard-year")).to_be_in_viewport()
        page.locator('[data-calendar="lunar"]').click()
        for part, value in (("year", "1987"), ("month", "6"), ("day", "1")):
            page.locator("#wizard-" + part).fill(value)
        page.locator("#wizard-leap").check()
        page.locator("#choose-hours").click()
        page.locator("#wizard-hours button", has_text="오시").click()
        page.locator("#wizard-city-select").select_option(label="뉴욕")
        with page.expect_response("**/api/profile") as response:
            page.locator("#wizard-submit").click()
        assert response.value.ok
        expect(page.locator("#birth-input-label")).to_contain_text("음력 1987년 윤6월 1일(양력 1987년 7월 26일)")
        open_delete_dialog(page)
        with page.expect_response("**/api/profile") as response:
            page.locator("#confirm-delete").click()
        assert response.value.ok
        expect(page.locator("#birth-input-label")).to_be_empty()
        expect(page.locator("#wizard-year")).to_have_value("")
        expect(page.locator("#wizard-city-select")).to_have_value("")
        expect(page.locator("#wizard-leap")).not_to_be_checked()
        expect(page.locator('[data-calendar="solar"]')).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#gender")).to_have_value("unknown")
        expect(page.locator("#display-name")).to_have_value("")
        expect(page.locator("#birth-time")).to_have_value("")
        assert page.evaluate("""!selectedHour && !savedCityChoice && calendar === 'solar' &&
            birthTimePrecision === 'exact' && !wizardDateInput() && entryTime() === ''""")
