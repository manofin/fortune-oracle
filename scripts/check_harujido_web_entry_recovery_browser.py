"""Synthetic loopback regressions for entry recovery and optional chart failures."""
import sys
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect, sync_playwright

from check_harujido_web_entry_wizard_browser import check_keyboard_layout
from check_harujido_web_reading_flow_browser import start_preview
from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_reading_view


@pytest.fixture(scope="module")
def preview():
    server, thread, temporary = start_preview()
    try:
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            yield server, browser
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        temporary.cleanup()


@pytest.fixture
def page(preview, request):
    server, browser = preview
    enabled = getattr(request, "param", True)
    server.app.config.update(INTEGRATED_ENABLED=enabled, BIRTH_LOCATION_ENABLED=enabled)
    origin = f"http://127.0.0.1:{server.server_port}"
    width = request.getfixturevalue("width") if "width" in request.fixturenames else 390
    with browser.new_context(base_url=origin, viewport={"width": width, "height": 844},
                             is_mobile=width == 390, has_touch=width == 390) as context:
        errors = []
        context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        tab = context.new_page()
        # When the last `times=1` route expires, Playwright lets every pending request go, even one a test
        # is holding or aborting. A route that matches nothing keeps that from happening.
        tab.route("**/unused", lambda route: route.abort())
        tab.on("pageerror", lambda error: errors.append(str(error)))
        yield tab
        assert not errors


def seed(page, **fields):
    session = page.request.get("/api/session")
    token = session.json()["csrf"]
    data = {"birth_date": "2024-06-13", "birth_time": "12:00", "timezone": "Asia/Seoul", **fields}
    assert page.request.put("/api/profile", data=data, headers={"X-CSRF-Token": token,
                                                               "X-Harujido-State": session.headers["x-harujido-state"]}).ok


def enter(page, date="20240613", city="서울", time="1310"):
    page.goto("/")
    page.locator("#wizard-year").press_sequentially(date[:4])
    page.keyboard.type(date[4:])
    page.locator("#entry-hour").press_sequentially(time[:2])
    page.keyboard.type(time[2:])
    page.locator("#wizard-city-select").select_option(label=city)


def result(page):
    expect(page.locator("#reading-lead, #daily-result").filter(visible=True)).to_be_visible(timeout=20000)
    expect(page.locator("#clock-result[aria-busy]")).to_have_count(0, timeout=10000)


def test_failed_chart_cannot_claim_clock(page):
    seed(page, birth_time="13:10", use_true_solar_time=True, solar_longitude=126.98)

    def failed(route):
        response = route.fetch()
        route.fulfill(response=response, json={"ok": False, "computed": False})

    page.route("**/api/chart", failed, times=1)
    page.goto("/")
    result(page)
    expect(page.locator("#reading-lead")).to_contain_text("무오시")
    label = page.locator("#clock-label").inner_text()
    assert "시계 시각" not in label and "확인" in label, label
    page.locator("#clock-retry").click()
    expect(page.locator("#clock-label")).to_have_text("진태양시 기준 풀이")
    expect(page.locator("#clock-comparison")).to_be_visible()


def test_old_failure_after_same_view_refresh(page):
    held = []
    def hold(route):
        if route.request.method == "POST" and not held:
            held.append(route)
        else:
            route.continue_()

    page.route("**/api/chart", hold)
    enter(page)
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/chart")):
        page.locator("#wizard-submit").click()
    expect(page.locator("#reading-lead")).to_be_visible()
    page.clock.set_fixed_time(datetime.now(timezone.utc) + timedelta(days=1))
    open_reading_view(page, "integrated")
    expect(page.locator("#clock-comparison")).to_be_visible(timeout=20000)
    with page.expect_request_finished(lambda r: r.method == "POST" and r.url.endswith("/api/chart")):
        held[0].fulfill(status=503, json={"ok": False})
    page.evaluate("new Promise(requestAnimationFrame)")
    text = page.locator("#clock-result").inner_text()
    assert "기미" in text and "무오" in text, text


@pytest.mark.parametrize("detailed", [False, True])
@pytest.mark.parametrize("replace", [False, True])
def test_recovered_session_requires_choice(page, detailed, replace):
    seed(page)
    writes = []
    page.on("request", lambda r: writes.append(r) if r.method == "PUT" else None)
    page.route("**/api/session", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
    enter(page, "19900517", "뉴욕")
    if detailed:
        page.locator("#wizard-full-form").click()
        page.locator("#display-name").fill("가상")
    submit = page.locator("#save-button" if detailed else "#wizard-submit")
    submit.click()
    dialog = page.locator("#profile-choice")
    expect(page.locator("#profile-choice[open], #reading-panel:visible")).to_be_visible()
    if not dialog.is_visible():
        expect(submit).to_be_enabled(timeout=20000)
    assert dialog.is_visible() and not writes, (dialog.is_visible(), len(writes))
    expect(dialog).to_be_in_viewport(ratio=1)
    expect(page.locator("#reading-panel")).to_be_hidden()
    assert page.request.get("/api/session").json()["profile"]["birth_date"] == "2024-06-13"
    page.keyboard.press("Escape")
    expect(page.locator("#birth-date")).to_have_value("1990-05-17")
    expect(page.locator("#birth-time")).to_have_value("13:10")
    expect(page.locator("#city-preset")).to_have_value("뉴욕")
    if detailed:
        expect(page.locator("#display-name")).to_have_value("가상")
    else:
        expect(page.locator("#wizard-year")).to_have_value("1990")
    submit.click()
    expect(dialog).to_be_visible()
    assert not writes
    page.locator("#replace-profile" if replace else "#keep-profile").click()
    result(page)
    expect(page.locator("#reading-title")).to_be_focused()
    assert page.locator("#target-date").input_value()
    expect(page.locator("#reading-lead")).to_be_in_viewport()
    saved = page.request.get("/api/session").json()["profile"]
    assert len(writes) == int(replace)
    assert saved["birth_date"] == ("1990-05-17" if replace else "2024-06-13")
    assert saved["timezone"] == ("America/New_York" if replace else "Asia/Seoul")
    assert ("무신" in page.locator("#reading-lead").inner_text()) != replace


@pytest.mark.parametrize("page", [True, False], indirect=True)
def test_unknown_time_keeps_inactive_correction(page):
    seed(page, birth_time="", use_true_solar_time=True, solar_longitude=126.98)
    page.goto("/")
    result(page)
    open_birth_form(page)
    page.locator("#display-name").fill("가상")
    with page.expect_response("**/api/profile"):
        page.locator("#save-button").click()
    saved = page.request.get("/api/session").json()["profile"]
    values = (saved.get("use_true_solar_time"), saved.get("solar_longitude"), saved["display_name"])
    assert values == (True, 126.98, "가상"), values
    result(page)
    expect(page.locator("#clock-lead")).to_be_hidden()
    open_birth_form(page)
    page.locator("#unknown-time").uncheck()
    page.locator("#birth-time").fill("13:10")
    with page.expect_response("**/api/profile"):
        page.locator("#save-button").click()
    saved = page.request.get("/api/session").json()["profile"]
    values = (saved.get("use_true_solar_time"), saved.get("solar_longitude"), saved["birth_time"])
    assert values == (True, 126.98, "13:10"), values
    expect(page.locator("#clock-label")).to_have_text("진태양시 기준 풀이")


@pytest.mark.parametrize("link", ["#wizard-full-form", ".skip-input"])
def test_partial_time_blocks_handoff(page, link):
    enter(page, time="13")
    page.locator("#wizard-submit").click()
    expect(page.locator("#entry-time-error")).to_be_visible()
    page.locator(link).press("Enter")
    assert page.locator("#profile-card").is_hidden(), page.locator("#unknown-time").is_checked()
    expect(page.locator("#entry-time-error")).to_be_in_viewport()
    expect(page.locator("#entry-hour")).to_have_value("13")


def test_skip_preserves_detail(page):
    enter(page)
    open_birth_form(page)
    page.locator("#birth-date").fill("1990-05-17")
    page.locator("#use-solar-time").check()
    page.locator("#display-name").fill("검토")
    page.locator(".skip-input").press("Enter")
    expect(page.locator("#birth-date")).to_be_focused()
    values = page.evaluate("""() => ['birth-date','use-solar-time','display-name'].map(id => {
      const e = document.getElementById(id); return e.type === 'checkbox' ? e.checked : e.value;
    })""")
    assert values == ["1990-05-17", True, "검토"]


def test_forward_opens_form(page):
    enter(page)
    open_birth_form(page)
    page.go_back()
    expect(page.locator("#wizard-year")).to_be_focused()
    page.go_forward()
    expect(page.locator("#birth-date")).to_be_focused(timeout=1500)
    expect(page.locator("#birth-date")).to_have_value("2024-06-13")
    expect(page.locator("#birth-time")).to_have_value("13:10")


@pytest.mark.parametrize("page", [False], indirect=True)
def test_gender_help_in_daily_view(page):
    enter(page)
    page.locator("#wizard-submit").click()
    result(page)
    help_text = page.locator("#gender-help")
    assert help_text.is_visible()
    for term in ("성별", "자미두수", "대운", "지수"):
        expect(help_text).to_contain_text(term)
    help_text.locator("a").click()
    expect(page.locator("#gender")).to_be_visible()


@pytest.mark.parametrize("page", [False], indirect=True)
@pytest.mark.parametrize("failure", ["503", "contradiction"])
def test_comparison_retry_without_location_storage(page, failure):
    posts = []
    def change(route):
        if route.request.method == "POST":
            posts.append(route.request.post_data_json)
            if len(posts) == 1:
                if failure == "503":
                    return route.fulfill(status=503, json={"ok": False})
                response = route.fetch()
                data = response.json()
                basis = data["solar_time_correction"]
                basis["true_solar_time"] = basis["true_solar_time"].replace("12:38", "13:38")
                return route.fulfill(response=response, json=data)
        route.continue_()

    page.route("**/api/chart", change)
    enter(page)
    page.locator("#wizard-submit").click()
    result(page)
    text = page.locator("#clock-result").inner_text()
    assert "비교하지 못했어요" in text and page.locator("#clock-retry").is_visible(), text
    page.locator("#clock-retry").click()
    expect(page.locator("#clock-comparison td")).to_have_text(["미시", "오시", "기미", "무오"])
    assert posts == [{"solar_longitude": 126.98}] * 2
    assert "longitude" not in page.request.get("/api/session").json()["profile"]


def test_keyboard_auto_scroll(page):
    page.goto("/")
    check_keyboard_layout(page, ("#wizard-year", "#entry-hour", "#wizard-city-select", "#wizard-submit"), {})


def test_initial_session_failure_visible(page):
    page.route("**/api/session", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
    page.goto("/")
    expect(page.locator("#wizard-submit")).to_be_enabled()
    expect(page.locator("#entry-error")).to_be_in_viewport(ratio=1, timeout=1000)


@pytest.mark.parametrize("detailed", [False, True])
def test_session_retry_protects_submitted_draft(page, detailed):
    seed(page)
    page.route("**/api/session", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
    enter(page, "19900517", "뉴욕")
    if detailed:
        open_birth_form(page)
    held = []
    page.route("**/api/session", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/session"):
        page.locator("#save-button" if detailed else "#wizard-submit").click()
    field = page.locator("#display-name" if detailed else "#wizard-year")
    field.focus()
    changed = field.evaluate("el => el === document.activeElement")
    held[0].continue_()
    expect(page.locator("#profile-choice")).to_be_visible()
    assert not changed, "draft still editable during session retry"
    page.keyboard.press("Escape")
    expect(page.locator("#save-button" if detailed else "#wizard-submit")).to_be_enabled()
    field.focus()
    expect(field).to_be_focused()
    if detailed:
        assert page.url.endswith("#form-card")


def recovered_choice(page, detailed=False, city="뉴욕", date="19900517", time="1310"):
    page.route("**/api/session", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
    enter(page, date, city, time)
    if detailed:
        open_birth_form(page)
        page.locator("#display-name").fill("검토")
    page.locator("#save-button" if detailed else "#wizard-submit").click()
    expect(page.locator("#profile-choice")).to_be_visible()


@pytest.mark.parametrize("detailed", [False, True])
def test_sibling_delete_consumes_choice_history(page, detailed):
    seed(page)
    page.goto("/samples")
    recovered_choice(page, detailed)
    # Only the deletion signal arrives, without an earlier profile-invalidated.
    other = page.context.new_page()
    other.goto("/samples")
    token = other.request.get("/api/session").json()["csrf"]
    assert other.request.delete("/api/profile", headers={"X-CSRF-Token": token}).ok
    page.evaluate("addEventListener('popstate', () => window.popped = true, {once:true})")
    other.evaluate("new BroadcastChannel('harujido-browser-state').postMessage('profile-deleted')")
    page.wait_for_function("window.popped", timeout=5000)
    expect(page.locator("#profile-choice")).to_be_hidden()
    expect(page.locator("#wizard-year")).to_have_value("")
    expect(page.locator("#profile-card")).to_be_hidden()
    assert page.url.endswith("/")
    page.go_back()
    assert page.url.endswith("/" if detailed else "/samples")


def test_replacement_without_location(page, preview):
    seed(page, birthplace_text="서울", latitude=37.57, longitude=126.98,
         use_true_solar_time=True, solar_longitude=126.98, gender="male", display_name="가상")
    config = preview[0].app.config
    config.update(INTEGRATED_ENABLED=False, BIRTH_LOCATION_ENABLED=False)
    recovered_choice(page, city="부산", date="20240613", time="1327")
    page.locator("#replace-profile").click()
    result(page)
    expect(page.locator("#clock-comparison")).to_contain_text("13:03:39")
    saved = page.request.get("/api/session").json()["profile"]
    config.update(INTEGRATED_ENABLED=True, BIRTH_LOCATION_ENABLED=True)
    page.reload()
    result(page)
    assert not set(saved).intersection({"latitude", "longitude", "birthplace_text", "solar_longitude"}), saved
    assert not saved.get("use_true_solar_time") and not saved["display_name"] and saved["gender"] == "unknown"
    expect(page.locator("#clock-comparison")).to_have_count(0)


@pytest.mark.parametrize("detailed", [False, True])
def test_choice_history(page, detailed):
    seed(page)
    page.goto("/samples")
    recovered_choice(page, detailed)
    page.go_back()
    expect(page.locator("#profile-choice")).to_be_hidden()
    if detailed:
        expect(page.locator("#display-name")).to_have_value("검토")
        page.go_back()
    assert page.url.endswith("/"), page.url
    expect(page.locator("#reading-panel")).to_be_hidden()
    expect(page.locator("#wizard-year")).to_have_value("1990")
    page.go_forward()
    expect(page.locator("#reading-panel")).to_be_hidden()
    expect(page.locator("#wizard-year")).to_have_value("1990")
    assert page.evaluate("[history.state, localStorage.length, sessionStorage.length]") == [None, 0, 0]
    assert page.url.endswith("#form-card" if detailed else "/")
    assert page.request.get("/api/session").json()["profile"]["birth_date"] == "2024-06-13"


@pytest.mark.parametrize("page", [False, True], indirect=True)
@pytest.mark.parametrize("hold", [False, True])
def test_rejected_edit_comparison(page, hold):
    posts = []

    def intercept(route):
        if route.request.method == "POST":
            posts.append(route)
            if len(posts) == 1:
                if not hold:
                    route.fulfill(status=503, json={"ok": False})
                return
        route.continue_()

    page.route("**/api/chart", intercept)
    enter(page, city="뉴욕")
    page.locator("#wizard-submit").click()
    expect(page.locator("#reading-lead, #daily-result").filter(visible=True)).to_be_visible(timeout=20000)
    if not hold:
        expect(page.locator("#clock-retry")).to_be_visible()
    open_birth_form(page)
    page.locator("#birth-date").fill("2024-03-10")
    page.locator("#birth-time").fill("02:30")
    with page.expect_response("**/api/profile") as response:
        page.locator("#save-button").click()
    assert response.value.status == 400
    page.locator("#cancel-profile").click()
    if not hold:
        page.locator("#clock-retry").click()
    expect(page.locator("#clock-comparison")).to_be_visible(timeout=3000)
    assert len(posts) == 2


@pytest.mark.parametrize("page", [False, True], indirect=True)
def test_lost_replacement_response(page):
    seed(page)
    recovered_choice(page, True)

    def lose(route):
        assert route.fetch().status == 200
        route.fulfill(status=503, json={"ok": False})

    page.route("**/api/profile", lose)
    page.locator("#replace-profile").click()
    result(page)
    box = page.locator("#clock-comparison").bounding_box()
    assert page.locator("#profile-card").is_hidden() and 0 <= box["y"] <= 844 - box["height"], box
    expect(page.locator("#reading-title")).to_be_focused()
    assert page.locator("#target-date").input_value()
    assert page.request.get("/api/session").json()["profile"]["birth_date"] == "1990-05-17"


def test_inconsistent_basis(page):
    seed(page, birth_time="13:10", use_true_solar_time=True, solar_longitude=126.98)
    methods = []

    def change(route):
        methods.append(route.request.method)
        if len(methods) == 1:
            response = route.fetch()
            data = response.json()
            data["solar_time_correction"].update(applied=False, reason="disabled")
            return route.fulfill(response=response, json=data)
        route.continue_()

    page.route("**/api/chart", change)
    page.goto("/")
    result(page)
    assert "확인하지 못했어요" in page.locator("#clock-label").inner_text(), methods
    page.locator("#clock-retry").click()
    expect(page.locator("#clock-label")).to_have_text("진태양시 기준 풀이")
    assert methods == ["GET", "GET"]


@pytest.mark.parametrize("detailed", [False, True])
def test_replacement_lock(page, detailed):
    seed(page)
    recovered_choice(page, detailed)
    held = []
    page.route("**/api/profile", lambda route: held.append(route))
    with page.expect_request("**/api/profile"):
        page.locator("#replace-profile").click()
    field = page.locator("#display-name" if detailed else "#wizard-year")
    field.focus()
    editable = field.evaluate("el => el === document.activeElement")
    held[0].continue_()
    assert not editable, "editable during PUT"
    result(page)


def test_replacement_changed_in_other_tab(page):
    seed(page)
    recovered_choice(page)
    seed(page, birth_date="2000-01-02")
    with page.expect_response("**/api/profile") as response:
        page.locator("#replace-profile").click()
    assert response.value.status == 409
    assert page.request.get("/api/session").json()["profile"]["birth_date"] == "2000-01-02"
    page.locator("#wizard-submit").click()
    expect(page.locator("#profile-choice")).to_be_visible()
    page.locator("#keep-profile").click()
    result(page)
    expect(page.locator("#birth-date")).to_have_value("2000-01-02")


def test_first_save_races_other_tab(page):
    enter(page)
    expect(page.locator("#wizard-submit")).to_be_enabled()
    seed(page, birth_date="2000-01-02")
    with page.expect_response("**/api/profile") as response:
        page.locator("#wizard-submit").click()
    assert response.value.status == 409
    page.locator("#wizard-submit").click()
    expect(page.locator("#profile-choice")).to_be_visible()
    expect(page.locator("#wizard-year")).to_have_value("2024")


def test_lost_reply_after_other_tab_changed_profile(page):
    seed(page)
    recovered_choice(page)

    def lost(route):
        assert route.fetch().ok
        seed(page, birth_date="2000-01-02")
        route.fulfill(status=503, json={"ok": False})

    page.route("**/api/profile", lost, times=1)
    page.locator("#replace-profile").click()
    expect(page.locator("#entry-error")).to_contain_text("다른 탭")
    expect(page.locator("#reading-panel")).to_be_hidden()
    expect(page.locator("#wizard-year")).to_have_value("1990")
    page.locator("#wizard-submit").click()
    page.locator("#keep-profile").click()
    result(page)
    expect(page.locator("#birth-date")).to_have_value("2000-01-02")


@pytest.mark.parametrize("broadcast", [True, False])
def test_late_edit_before_server(page, broadcast):
    seed(page)
    if not broadcast:
        page.add_init_script("window.BroadcastChannel = undefined")
    page.goto("/")
    result(page)
    other = page.context.new_page()
    other.goto("/")
    result(other)
    open_birth_form(page)
    page.locator("#display-name").fill("검토")
    held = []
    page.route("**/api/profile", lambda route: held.append(route))
    with page.expect_request("**/api/profile"):
        page.locator("#save-button").click()
    open_birth_form(other)
    other.locator("#birth-time").fill("13:10")
    other.locator("#city-preset").select_option(value="부산")
    with other.expect_response("**/api/profile") as first:
        other.locator("#save-button").click()
    assert first.value.status == 200
    result(other)
    if broadcast:
        expect(page.locator("#reading-panel")).to_be_hidden()
    with page.expect_response("**/api/profile") as late:
        held[0].continue_()
    saved = page.request.get("/api/session").json()["profile"]
    assert (late.value.status, saved["birth_time"], saved.get("display_name")) == (409, "13:10", "")
    assert saved == first.value.json()["profile"]
    expect(page.locator("#entry-error")).to_contain_text("새로고침")
    expect(page.locator("#entry-error")).to_be_focused()
    expect(page.locator("#profile-card")).to_be_hidden()
    expect(page.locator("#display-name")).to_have_value("")
    page.reload()
    result(page)


@pytest.mark.parametrize("failed", [False, True])
def test_sibling_save_preserves_first_entry(page, failed):
    enter(page, "19900517", "뉴욕")
    expect(page.locator("#wizard-submit")).to_be_enabled()
    page.evaluate("""() => new BroadcastChannel('harujido-browser-state').onmessage =
        e => window.received = e.data""")
    other = page.context.new_page()
    enter(other)
    if failed:
        other.route("**/api/profile", lambda r: r.fulfill(status=503, json={"ok": False}))
    with other.expect_response("**/api/profile") as response:
        other.locator("#wizard-submit").click()
    assert response.value.status == (503 if failed else 200)
    page.wait_for_function("window.received === 'profile-invalidated'")
    values = page.evaluate("""['wizard-year','wizard-month','wizard-day','entry-hour','entry-minute',
        'wizard-city-select'].map(id => document.getElementById(id).value)""")
    assert values == ["1990", "05", "17", "13", "10", "뉴욕"]
    page.locator("#wizard-submit").click()
    if failed:
        result(page)
    else:
        expect(page.locator("#profile-choice")).to_be_visible()


def test_new_entry_after_conflict_survives_sibling_save(page):
    seed(page)
    page.goto("/")
    result(page)
    other = page.context.new_page()
    other.goto("/")
    result(other)
    open_birth_form(page)
    page.locator("#display-name").fill("검토")
    held = []
    page.route("**/api/profile", lambda route: held.append(route))
    with page.expect_request("**/api/profile"):
        page.locator("#save-button").click()
    open_birth_form(other)
    other.locator("#birth-time").fill("13:10")
    with other.expect_response("**/api/profile"):
        other.locator("#save-button").click()
    result(other)
    held[0].continue_()
    expect(page.locator("#entry-error")).to_be_visible()
    page.locator("#wizard-year").press_sequentially("1990")
    page.keyboard.type("0517")
    page.evaluate("""() => new BroadcastChannel('harujido-browser-state').onmessage =
        e => window.received = e.data""")
    open_birth_form(other)
    other.locator("#display-name").fill("둘째")
    with other.expect_response("**/api/profile"):
        other.locator("#save-button").click()
    page.wait_for_function("window.received === 'profile-invalidated'")
    assert page.evaluate("""['wizard-year','wizard-month','wizard-day'].map(
        id => document.getElementById(id).value)""") == ["1990", "05", "17"]


def test_sibling_save_while_choice_is_open_keeps_entry(page):
    enter(page, "19900517", "뉴욕")
    expect(page.locator("#wizard-submit")).to_be_enabled()
    page.evaluate("""() => new BroadcastChannel('harujido-browser-state').onmessage =
        e => window.received = e.data""")
    other = page.context.new_page()
    enter(other)
    with other.expect_response("**/api/profile"):
        other.locator("#wizard-submit").click()
    result(other)
    page.locator("#wizard-full-form").click()
    page.locator("#save-button").click()
    expect(page.locator("#profile-choice")).to_be_visible()
    page.evaluate("window.received = ''")
    open_birth_form(other)
    other.locator("#display-name").fill("둘째")
    with other.expect_response("**/api/profile"):
        other.locator("#save-button").click()
    page.wait_for_function("window.received === 'profile-invalidated'")
    expect(page.locator("#profile-choice")).to_be_hidden()
    expect(page.locator("#profile-card")).to_be_visible()
    page.go_back()
    expect(page.locator("#profile-card")).to_be_hidden()
    assert page.url.endswith("/")
    expect(page.locator("#wizard-year")).to_have_value("1990")
    page.locator("#wizard-submit").click()
    expect(page.locator("#profile-choice")).to_be_visible()
    page.locator("#replace-profile").click()
    result(page)
    assert page.request.get("/api/session").json()["profile"]["birth_date"] == "1990-05-17"


def test_late_first_save_keeps_entry(page):
    enter(page, "19900517", "뉴욕")
    expect(page.locator("#wizard-submit")).to_be_enabled()
    held = []
    page.route("**/api/profile", lambda route: held.append(route))
    with page.expect_request("**/api/profile"):
        page.locator("#wizard-submit").click()
    other = page.context.new_page()
    enter(other)
    with other.expect_response("**/api/profile") as first:
        other.locator("#wizard-submit").click()
    assert first.value.status == 200
    result(other)
    with page.expect_response("**/api/profile") as late:
        held[0].continue_()
    assert late.value.status == 409
    expect(page.locator("#entry-error")).to_contain_text("다시 저장")
    expect(page.locator("#wizard-year")).to_have_value("1990")
    page.unroute("**/api/profile")
    page.locator("#wizard-submit").click()
    expect(page.locator("#profile-choice")).to_be_visible()


@pytest.mark.parametrize("conflict_first", [True, False])
def test_late_conflict_never_restores_deleted_details(page, conflict_first):
    """Older tabs, the preview and a tab closed mid-delete never send profile-deleted."""
    seed(page)
    page.goto("/")
    result(page)
    other = page.context.new_page()
    other.goto("/terms")
    signal = """() => { window.channel = new BroadcastChannel('harujido-browser-state');
        window.channel.postMessage('profile-invalidated'); }"""
    open_birth_form(page)
    page.locator("#display-name").fill("검토")
    held = []
    page.route("**/api/profile", lambda route: held.append(route))
    with page.expect_request("**/api/profile"):
        page.locator("#save-button").click()
    seed(page, birth_time="13:10")
    token = page.request.get("/api/session").json()["csrf"]

    def delete():
        assert page.request.delete("/api/profile", headers={"X-CSRF-Token": token}).ok

    if conflict_first:
        # The server answered 409 before the deletion, but the reply arrives after it.
        reply = held[0].fetch()
        assert reply.status == 409
    other.evaluate(signal)
    expect(page.locator("#reading-panel")).to_be_hidden()
    delete()
    with page.expect_response("**/api/profile") as late:
        held[0].fulfill(response=reply) if conflict_first else held[0].continue_()
    assert late.value.status == (409 if conflict_first else 401)
    expect(page.locator("#wizard-submit")).to_be_enabled()
    if conflict_first:
        expect(page.locator("#entry-error")).to_be_visible()
    expect(page.locator("#profile-card")).to_be_hidden()
    expect(page.locator("#birth-date")).to_have_value("")
    expect(page.locator("#display-name")).to_have_value("")


@pytest.mark.parametrize("during_check", [True, False])
def test_leaving_unconfirmed_edit_cannot_overwrite_it(page, during_check):
    seed(page)
    page.goto("/")
    result(page)
    open_birth_form(page)
    page.locator("#birth-time").fill("13:10")
    page.locator("#display-name").fill("재시도")

    def lost(route):
        assert route.fetch().ok
        route.abort()

    page.route("**/api/profile", lost, times=1)
    page.route("**/api/session", lambda route: route.abort(), times=1)
    page.locator("#save-button").click()
    expect(page.locator("#form-error")).to_be_visible()
    expect(page.locator("#save-button")).to_be_enabled()
    # Keep the return check offline so reopening still uses the old state tag.
    page.route("**/api/session", lambda route: route.abort(), times=1)
    if during_check:
        held = []
        page.route("**/api/session", lambda route: held.append(route), times=1)
        with page.expect_request("**/api/session"):
            page.locator("#save-button").click()
        page.go_back()
        expect(page.locator("#profile-card")).to_be_hidden()
        held[0].abort()
    else:
        page.locator("#cancel-profile").click()
    expect(page.locator("#reading-error")).to_be_visible()
    expect(page.locator("#save-button")).to_be_enabled()
    page.evaluate("location.hash = '#form-card'")
    expect(page.locator("#profile-card")).to_be_visible()
    page.locator("#display-name").fill("다음")
    with page.expect_response("**/api/profile") as retry:
        page.locator("#save-button").click()
    assert retry.value.status == 409
    saved = page.request.get("/api/session").json()["profile"]
    assert (saved["birth_time"], saved["display_name"]) == ("13:10", "재시도")
    expect(page.locator("#entry-error")).to_contain_text("새로고침")


@pytest.mark.parametrize("name", ["다음", "검토"])
def test_retry_after_lost_save_and_lost_check_stays_an_edit(page, name):
    seed(page)
    page.goto("/")
    result(page)
    open_birth_form(page)
    page.locator("#display-name").fill("검토")

    def lost(route):
        assert route.fetch().ok
        route.abort()

    page.route("**/api/profile", lost, times=1)
    page.route("**/api/session", lambda route: route.abort(), times=1)
    page.locator("#save-button").click()
    expect(page.locator("#form-error")).to_be_visible()
    expect(page.locator("#save-button")).to_be_enabled()
    page.locator("#display-name").fill(name)
    with page.expect_response("**/api/profile") as retry:
        page.locator("#save-button").click()
    assert retry.value.status == 200
    assert retry.value.request.headers["x-harujido-profile-source"] == "edit"
    result(page)
    assert page.request.get("/api/session").json()["profile"]["display_name"] == name


def start_edit(page, width):
    assert page.viewport_size["width"] == width
    page.add_init_script("window.BroadcastChannel = undefined")
    seed(page)
    page.goto("/")
    result(page)
    open_birth_form(page)
    page.locator("#birth-time").fill("13:10")


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("stage", ["lost", "retry-delete", "retry-change", "cancel-delete"])
def test_lost_edit_clears_stale_profile(page, width, stage):
    start_edit(page, width)
    other = page.context.new_page()
    other.goto("/")
    result(other)
    writes = []
    page.on("request", lambda req: writes.append(req) if req.method == "PUT" else None)
    held = []
    page.route("**/api/profile", lambda route: held.append(route), times=1)
    with page.expect_request("**/api/profile"):
        page.locator("#save-button").click()
    if stage != "lost":
        page.route("**/api/session", lambda route: route.abort(), times=1)
        held[0].abort()
        expect(page.locator("#form-error")).to_be_visible()
    if stage == "retry-change":
        seed(other, birth_time="15:00")
    else:
        open_delete_dialog(other)
        with other.expect_response("**/api/profile"):
            other.locator("#confirm-delete").click()
    if stage == "lost":
        held[0].abort()
    elif stage == "cancel-delete":
        page.locator("#cancel-profile").click()
    else:
        page.locator("#save-button").click()
    expect(page.locator("#entry-error")).to_be_focused()
    expect(page.locator("#entry-error")).to_contain_text("새로고침")
    expect(page.locator("#profile-card")).to_be_hidden()
    expect(page.locator("#reading-panel")).to_be_hidden()
    expect(page.locator("#birth-date")).to_have_value("")
    expect(page.locator("#wizard-year")).to_have_value("")
    page.locator("#birth-form").evaluate("form => form.requestSubmit()")
    assert len(writes) == 1
    if stage != "retry-change":
        assert page.request.get("/api/session").json()["profile"] is None


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("back", [False, True])
@pytest.mark.parametrize("offline", [False, True])
def test_unconfirmed_edit_return(page, width, back, offline):
    start_edit(page, width)

    def lose_reply(route):
        if back:
            assert route.fetch().ok
        route.abort()

    page.route("**/api/profile", lose_reply, times=1)
    page.route("**/api/session", lambda route: route.abort(), times=2 if offline else 1)
    page.locator("#save-button").click()
    expect(page.locator("#form-error")).to_be_visible()
    if back:
        page.go_back()
    else:
        page.locator("#cancel-profile").click()
    expect(page.locator("#profile-card")).to_be_hidden()
    if offline:
        expect(page.locator("#reading-error")).to_be_visible()
        open_reading_view(page, "integrated")
    result(page)
    expect(page.locator("#reading-error")).to_be_hidden()
    expected = "13:10" if back else "12:00"
    assert page.request.get("/api/session").json()["profile"]["birth_time"] == expected
    expect(page.locator("#birth-time")).to_have_value(expected)
    expect(page.locator("#reading-lead")).to_contain_text("기미시" if back else "무오시")


def test_leaving_pending_edit_before_both_requests_fail(page):
    start_edit(page, 390)
    held = []
    page.route("**/api/profile", lambda route: held.append(route), times=1)
    page.route("**/api/session", lambda route: route.abort(), times=1)
    with page.expect_request("**/api/profile"):
        page.locator("#save-button").click()
    page.go_back()
    expect(page.locator("#profile-card")).to_be_hidden()
    held[0].abort()
    expect(page.locator("#reading-error")).to_contain_text("인터넷 연결")
    expect(page.locator("#save-button")).to_be_enabled()
    with page.expect_response("**/api/session"):
        open_reading_view(page, "integrated")
    result(page)
    expect(page.locator("#reading-error")).to_be_hidden()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, *sys.argv[1:]]))
