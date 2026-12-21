"""Exercise the standalone concern preview in Chromium against a temporary loopback app."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "plugins"), str(ROOT / "web")]

from harujido_web import create_app


PAGE = "/preview/concern"
READING = "**/api/readings/concern"
EVENT = "**/api/events"
SESSION = "**/api/session"
PROFILE = "**/api/profile"
NOW = datetime(2026, 10, 29, 1, tzinfo=timezone.utc)
BIRTH = "1990-05-17"
NAME = "가상 별명"
NOTICE = re.compile(r"구매가 아니며.*청구되지 않습니다")
CHOICES = {"money": "돈", "work": "일", "relationship": "관계", "direction": "방향"}


class QuietHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        pass


@contextmanager
def preview(enabled):
    with tempfile.TemporaryDirectory(prefix=".concern-browser-", dir=ROOT) as temp:
        app = create_app({
            "SECRET_KEY": secrets.token_hex(32), "WEB_STORE": str(Path(temp) / "preview.sqlite3"),
            "COOKIE_SECURE": False, "START_CLEANUP": False, "PUBLIC_ORIGIN": "",
            "CONCERN_PREVIEW_ENABLED": enabled, "BIRTH_LOCATION_ENABLED": True, "NOW": NOW,
        })
        with make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietHandler) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}", app
            finally:
                server.shutdown()
                worker.join()


def register(page, zone="Asia/Seoul"):
    form = page.locator("#concern-profile-form")
    expect(form).to_be_visible()
    expect(form.locator('[name="unknown_time"]')).to_be_checked()
    expect(form.locator('[name="birth_time"]')).to_be_disabled()
    expect(page.locator('[data-concern="money"]')).to_be_disabled()
    page.locator("#profile-save").click()
    expect(page.locator("#profile-error")).to_be_visible()
    form.locator('[name="display_name"]').fill(NAME)
    form.locator('[name="birth_date"]').fill(BIRTH)
    form.locator('[name="timezone"]').select_option(zone)
    page.locator("#profile-save").click()
    expect(page.locator("#profile-ready")).to_be_visible()


def choose(page, concern):
    button = page.locator(f'[data-concern="{concern}"]')
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#concern-meta")).to_have_text(f"2026-10-29 · {CHOICES[concern]} 고민")
    expect(page.locator("#concern-first-line")).to_contain_text("일간 임(壬)")
    expect(page.locator("#concern-first-line")).to_contain_text("오늘 일진 병자(丙子)")
    expect(page.locator("#concern-first-line")).to_contain_text("편재")
    expect(page.locator("#concern-basis-summary")).to_contain_text(
        "편재가 나와요. 편재는 흩어진 자원과 기회를 넓게 보는 힘을 뜻해요."
    )
    expect(page.locator("#concern-basis-list")).to_be_visible()
    expect(page.locator("#concern-basis-list")).to_contain_text("육충")
    expect(page.locator("#concern-basis-list")).to_contain_text("출생시각을 몰라 시주와 대운은 빼고")
    expect(page.locator("#concern-boundary-note")).to_be_visible()
    expect(page.locator("#concern-avoid-card")).to_be_visible()
    expect(page.locator("#concern-avoid-action")).to_have_text(re.compile(r"마세요\.$"))
    expect(page.locator("#concern-avoid-reason")).to_contain_text("육충")
    expect(page.locator("#concern-safety-notice")).to_be_visible()
    expect(page.locator("main")).not_to_contain_text(BIRTH)
    expect(page.locator("main")).not_to_contain_text(NAME)
    assert page.url.endswith(PAGE)


def assert_layout(page):
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    # Only the decorative masthead loads a compass. The reading stays text-only.
    mark = page.locator("header.masthead .brand-mark[aria-hidden='true']")
    expect(mark).to_be_visible()
    expect(mark).to_have_css("background-image", re.compile(r"compass-full-(light|dark)\.svg"))
    expect(page.locator("header.masthead .theme-toggle svg[aria-hidden=true]")).to_have_count(1)
    assert page.locator("svg").count() == 1
    assert not page.locator("img, canvas, [role='progressbar'], [class*='strength'], [id*='chart']").count()
    expect(page.locator("main")).not_to_contain_text(re.compile(r"극신약|극신강|12개월|3년 흐름|유료 목차|두께"))
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")


def assert_notice(page):
    notice = page.locator("#concern-interest-notice")
    expect(notice).to_be_visible()
    expect(notice).to_have_text(NOTICE)


def exercise_layout(page, origin):
    page.goto(origin + PAGE)
    register(page)
    assert_layout(page)
    lines, actions, reasons = set(), set(), set()
    for concern in CHOICES:
        choose(page, concern)
        lines.add(page.locator("#concern-first-line").inner_text())
        actions.add(page.locator("#concern-avoid-action").inner_text())
        reasons.add(page.locator("#concern-avoid-reason").inner_text())
        assert_layout(page)
    assert len(lines) == len(actions) == len(reasons) == 4

    interest = page.locator("#concern-interest-btn")
    assert_notice(page)
    with page.expect_response(EVENT) as sent:
        interest.click()
    assert sent.value.status == 202
    assert sent.value.request.post_data_json == {"event": "premium_interest", "view": "question"}
    assert sent.value.request.headers.get("x-csrf-token")
    expect(interest).to_be_disabled()
    expect(interest).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#concern-interest-status")).to_contain_text("관심을 기록했습니다.")
    assert_notice(page)
    page.reload()
    expect(page.locator("#concern-result-section")).to_be_hidden()
    choose(page, "direction")
    expect(interest).to_be_disabled()
    assert_notice(page)
    choose(page, "work")
    expect(interest).to_be_enabled()
    expect(interest).to_have_attribute("aria-pressed", "false")


def assert_wiped(page, *, reconciling=False):
    if not reconciling:
        expect(page.locator("#concern-refresh")).to_be_visible()
    expect(page.locator("#concern-result-section")).to_be_hidden()
    for selector in ("#concern-meta", "#concern-first-line", "#concern-basis-list", "#concern-avoid-action",
                     "#concern-avoid-reason", "#concern-interest-status", "#concern-disclaimer"):
        expect(page.locator(selector)).to_be_empty()
    expect(page.locator('[data-concern][aria-pressed="true"]')).to_have_count(0)
    expect(page.locator('[data-concern]:disabled')).to_have_count(4)
    expect(page.locator("#profile-ready")).to_be_hidden()
    expect(page.locator("#concern-profile-form")).to_be_hidden()
    expect(page.locator("#profile-delete-confirm")).to_be_hidden()
    for name in ("display_name", "birth_date", "birth_time", "custom_timezone"):
        expect(page.locator(f'#concern-profile-form [name="{name}"]')).to_have_value("")


def confirm_delete(page):
    page.locator("#profile-delete").click()
    expect(page.locator("#profile-delete-confirm")).to_be_visible()
    page.locator("#profile-delete-confirm-btn").click()


def exercise_recovery(page, context, origin):
    page.goto(origin + PAGE)
    register(page)

    def unavailable(route):
        route.fulfill(status=503, json={"ok": False, "text": "잠시 후 다시 시도해 주세요."})

    page.route(READING, unavailable, times=1)
    page.locator('[data-concern="money"]').click()
    expect(page.locator("#concern-error")).to_be_visible()
    expect(page.locator("#concern-result-section")).to_be_hidden()
    choose(page, "money")
    expect(page.locator("#concern-error")).to_be_hidden()

    # Hold a reading while a different choice completes.
    held = []
    page.route(READING, lambda route: held.append(route), times=1)
    with page.expect_request(READING):
        page.locator('[data-concern="work"]').click()
    expect(page.locator("#concern-loading")).to_be_visible()
    choose(page, "relationship")
    assert len(held) == 1
    held.pop().continue_()

    page.route(EVENT, unavailable, times=1)
    interest = page.locator("#concern-interest-btn")
    interest.click()
    expect(page.locator("#concern-interest-status")).to_contain_text("관심을 기록하지 못했어요.")
    expect(interest).to_be_enabled()
    expect(interest).to_have_attribute("aria-pressed", "false")
    assert_notice(page)

    context.clear_cookies()
    with page.expect_response(EVENT) as expired:
        interest.click()
    assert expired.value.status == 401
    assert_wiped(page)
    page.locator("#concern-refresh").click()
    register(page)
    choose(page, "work")
    context.clear_cookies()
    with page.expect_response(READING) as expired:
        page.locator('[data-concern="money"]').click()
    assert expired.value.status == 401
    assert_wiped(page)
    page.locator("#concern-refresh").click()
    register(page)
    choose(page, "work")

    sibling = context.new_page()
    sibling.goto(origin + PAGE)
    choose(sibling, "relationship")
    page.locator("#profile-edit").click()
    expect(page.locator('[name="birth_date"]')).to_have_value(BIRTH)
    page.locator('[name="display_name"]').fill("다른 가상 별명")
    page.locator("#profile-save").click()
    expect(page.locator("#profile-ready")).to_be_visible()
    assert_wiped(sibling)
    sibling.locator("#concern-refresh").click()
    choose(sibling, "relationship")
    choose(page, "money")
    delete_requests = []
    page.on("request", lambda request: delete_requests.append(request) if request.method == "DELETE" else None)
    delete_button = page.locator("#profile-delete")
    cancel = page.locator("#profile-delete-cancel-btn")
    confirmation = page.locator("#profile-delete-confirm")
    for cancel_with in (cancel.click, lambda: page.keyboard.press("Escape")):
        delete_button.click()
        expect(delete_button).to_have_attribute("aria-expanded", "true")
        expect(confirmation).to_contain_text("기본 화면·프리뷰의 이용 기록을 모두 지웁니다.")
        expect(cancel).to_be_focused()
        assert not delete_requests
        cancel_with()
        expect(confirmation).to_be_hidden()
        expect(delete_button).to_be_focused()
        expect(page.locator("#profile-ready")).to_be_visible()
        expect(page.locator("#concern-result-section")).to_be_visible()
    assert not delete_requests
    with page.expect_response(PROFILE) as deleted:
        confirm_delete(page)
    assert deleted.value.status == 200 and deleted.value.request.method == "DELETE"
    assert_wiped(page)
    assert_wiped(sibling)
    sibling.close()

    page.locator("#concern-refresh").click()
    register(page)
    choose(page, "direction")
    page.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
    assert_wiped(page)
    with page.expect_response("**/api/session") as restored:
        page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    assert restored.value.ok
    expect(page.locator("#profile-ready")).to_be_visible()
    expect(page.locator("#concern-first-line")).to_be_empty()


def exercise_lost_response(page, context, origin, method):
    page.goto(origin + PAGE)
    register(page)
    choose(page, "direction")
    interest = page.locator("#concern-interest-btn")
    interest.click()
    expect(interest).to_have_attribute("aria-pressed", "true")
    sibling = context.new_page()
    sibling.goto(origin + PAGE)
    choose(sibling, "work")
    completed = []

    def drop_response(route):
        upstream = route.fetch()
        assert upstream.status == 200 and route.request.method == method
        completed.append(upstream.json())
        route.abort("failed")

    reconciliation = []
    page.route(PROFILE, drop_response, times=1)
    page.route(SESSION, lambda route: reconciliation.append(route), times=1)
    form = page.locator("#concern-profile-form")
    updated_birth = "1990-05-18"
    with page.expect_request(SESSION):
        if method == "DELETE":
            confirm_delete(page)
        else:
            page.locator("#profile-edit").click()
            form.locator('[name="birth_date"]').fill(updated_birth)
            page.locator("#profile-save").click()
    assert completed[0]["ok"]
    assert_wiped(page, reconciling=True)
    assert_wiped(sibling)
    assert len(reconciliation) == 1
    with page.expect_response(SESSION) as session:
        reconciliation.pop().continue_()
    reloaded = session.value.json()
    saved = reloaded["profile"]
    if method == "DELETE":
        assert saved is None
        assert reloaded["interest"]["premium_interest"] == []
        expect(page.locator("#session-status")).to_have_text("출생정보가 삭제된 것을 확인했습니다.")
        expect(form).to_be_visible()
        expect(form.locator('[name="birth_date"]')).to_have_value("")
    else:
        assert saved["birth_date"] == updated_birth
        assert reloaded["interest"]["premium_interest"] == ["question"]
        expect(page.locator("#session-status")).to_have_text("저장된 출생정보를 다시 불러왔습니다.")
        page.locator('[data-concern="direction"]').click()
        expect(page.locator("#concern-first-line")).to_contain_text("일간 계(癸)")
        expect(interest).to_have_attribute("aria-pressed", "true")
        page.locator("#profile-edit").click()
        expect(form.locator('[name="birth_date"]')).to_have_value(updated_birth)
    sibling.close()


def exercise_close_during_mutation(page, context, origin, method):
    page.goto(origin + PAGE)
    register(page)
    reader = context.new_page()
    reader.goto(origin + PAGE)
    choose(reader, "work")
    editor = context.new_page()
    editor.goto(origin + PAGE)
    editor.locator("#profile-edit").click()
    editor_birth = editor.locator('#concern-profile-form [name="birth_date"]')
    expect(editor_birth).to_be_visible()
    expect(editor_birth).to_have_value(BIRTH)

    held = []
    delivered = []
    page.route(PROFILE, lambda route: held.append(route), times=1)
    page.expose_function("mutationHeld", lambda: bool(held))
    page.on("response", lambda response: delivered.append(response) if response.url == origin + "/api/profile" else None)
    updated_birth = "1990-05-18"
    with page.expect_request(PROFILE):
        if method == "DELETE":
            confirm_delete(page)
        else:
            page.locator("#profile-edit").click()
            page.locator('#concern-profile-form [name="birth_date"]').fill(updated_birth)
            page.locator("#profile-save").click()

    # The request event can precede the route callback after the session lock.
    page.wait_for_function("() => window.mutationHeld()")
    assert len(held) == 1 and held[0].request.method == method
    upstream = held[0].fetch()
    assert upstream.status == 200 and upstream.json()["ok"]
    server_profile = context.request.get(origin + "/api/session").json()["profile"]
    if method == "DELETE":
        assert server_profile is None
        # Deletion warns siblings before the response or tab teardown.
        assert_wiped(reader)
        assert_wiped(editor)
    else:
        assert server_profile["birth_date"] == updated_birth
        # A PUT may still be rejected, so its siblings wait for teardown or a response.
        expect(reader.locator("#concern-result-section")).to_be_visible()
        expect(editor_birth).to_have_value(BIRTH)
    assert not delivered
    page.close()
    assert page.is_closed()
    assert not delivered
    held.pop().abort()
    assert_wiped(reader)
    assert_wiped(editor)
    editor.locator("#profile-edit").evaluate("button => button.click()")
    assert_wiped(editor)
    reader.close()
    editor.close()


def exercise_failed_reconciliation(page, origin):
    page.goto(origin + PAGE)
    register(page)
    choose(page, "work")
    page.route(PROFILE, lambda route: route.fulfill(status=200, body="invalid JSON"), times=1)
    page.route(SESSION, lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
    confirm_delete(page)
    expect(page.locator("#session-status")).to_contain_text("출생정보를 불러오지 못했어요.")
    assert_wiped(page)
    page.locator("#concern-refresh").click()
    expect(page.locator("#session-status")).to_have_text("출생정보가 아직 남아 있습니다. 삭제를 다시 시도해 주세요.")
    expect(page.locator("#profile-ready")).to_be_visible()
    expect(page.locator("#concern-result-section")).to_be_hidden()


def exercise_managed_profile(page, context, origin, extra, *, mobile):
    session = context.request.get(origin + "/api/session").json()
    saved = context.request.put(origin + "/api/profile", headers={"X-CSRF-Token": session["csrf"]},
                                data={"birth_date": BIRTH, "birth_time": "12:30", "timezone": "Asia/Seoul",
                                      "display_name": NAME, **extra})
    assert saved.ok
    page.goto(origin + PAGE)
    expect(page.locator("#profile-ready")).to_be_visible()
    full_editor = page.locator("#profile-ready #concern-full-editor-link")
    expect(full_editor).to_be_visible()
    expect(full_editor).to_have_attribute("href", "/")
    edit = page.locator("#profile-edit")
    expect(edit).to_be_hidden()
    puts = []
    page.on("request", lambda request: puts.append(request) if request.method == "PUT" else None)
    edit.evaluate("button => button.click()")
    form = page.locator("#concern-profile-form")
    expect(form).to_be_hidden()
    form.evaluate("""form => {
        form.elements.birth_date.value = "1990-05-18";
        form.elements.timezone.value = "America/New_York";
        form.dispatchEvent(new Event("submit", {cancelable: true}));
    }""")
    for concern, label in CHOICES.items():
        page.locator(f'[data-concern="{concern}"]').click()
        expect(page.locator("#concern-meta")).to_have_text(f"2026-10-29 · {label} 고민")
    assert not puts
    assert context.request.get(origin + "/api/session").json()["profile"] == saved.json()["profile"]

    with page.expect_response(origin + "/") as landing:
        full_editor.click()
    assert landing.value.status == 200
    expect(page.locator("#reading-panel")).to_be_visible()
    expect(page.locator("#form-card")).to_be_hidden()
    if mobile:
        page.get_by_role("button", name="더보기", exact=True).click()
        menu = page.locator("#extra-menu")
        expect(menu).to_be_visible()
        menu.get_by_role("button", name="출생정보 수정", exact=True).click()
    else:
        page.get_by_role("link", name="정보 수정", exact=True).click()
    expect(page.locator("#profile-card")).to_be_visible()
    birth_form = page.locator("#form-card")
    expect(birth_form).to_be_visible()
    expect(birth_form.locator("#birth-date")).to_have_value(BIRTH)
    expect(birth_form.locator("#birth-time")).to_have_value("12:30")
    expect(birth_form.locator("#display-name")).to_have_value(NAME)
    expect(birth_form.locator("#birth-zone")).to_have_value("한국 시간")
    if extra.get("use_true_solar_time"):
        expect(birth_form.locator("#use-solar-time")).to_be_checked()
        expect(birth_form.locator("#birth-longitude")).to_have_value(str(extra["solar_longitude"]))
    else:
        expect(birth_form.locator("#birthplace-text")).to_have_value(extra["birthplace_text"])
        expect(birth_form.locator("#birth-latitude")).to_have_value(str(extra["latitude"]))
        expect(birth_form.locator("#birth-longitude")).to_have_value(str(extra["longitude"]))
    assert not puts

    page.goto(origin + PAGE)
    with page.expect_response(PROFILE) as deleted:
        confirm_delete(page)
    assert deleted.value.status == 200 and deleted.value.request.method == "DELETE"
    assert_wiped(page)
    assert context.request.get(origin + "/api/session").json()["profile"] is None


def exercise_timezone_validation(page, context, origin):
    page.goto(origin + PAGE)
    register(page)
    sibling = context.new_page()
    sibling.goto(origin + PAGE)
    choose(sibling, "work")
    page.locator("#profile-edit").click()
    form = page.locator("#concern-profile-form")
    birth = form.locator('[name="birth_date"]')
    zone = form.locator('[name="timezone"]')
    custom = form.locator('[name="custom_timezone"]')
    puts = []
    page.on("request", lambda request: puts.append(request) if request.method == "PUT" else None)
    zone.evaluate("select => select.selectedIndex = -1")
    page.locator("#profile-save").click()
    expect(page.locator("#profile-error")).to_contain_text("출생 시간대")
    expect(zone).to_be_focused()
    assert not puts
    zone.select_option("custom")
    custom.fill("   ")
    page.locator("#profile-save").click()
    expect(custom).to_be_focused()
    assert not puts

    custom.fill("Europe/Paris")
    birth.fill("1990-02-31")
    page.locator("#profile-save").click()
    expect(page.locator("#concern-birth-date-preview")).to_contain_text("달력에 있는 날짜")
    expect(birth).to_be_focused()
    assert not puts
    # The calendar now catches missing days locally. A nonexistent time zone
    # still exercises the server's rejection without losing an edit.
    birth.fill("1990-02-28")
    custom.fill("Europe/Invalid")
    with page.expect_response(PROFILE) as rejected:
        page.locator("#profile-save").click()
    assert rejected.value.status == 400 and rejected.value.json()["error"] == "invalid_profile"
    expect(page.locator("#profile-error")).to_have_text(rejected.value.json()["text"])
    expect(form).to_be_visible()
    expect(birth).to_have_value("1990-02-28")
    expect(custom).to_have_value("Europe/Invalid")
    expect(sibling.locator("#concern-result-section")).to_be_visible()
    expect(sibling.locator("#concern-refresh")).to_be_hidden()
    choose(sibling, "direction")
    page.locator("#profile-cancel").click()
    expect(birth).to_have_value("")
    expect(custom).to_have_value("")
    page.locator("#profile-edit").click()
    expect(birth).to_have_value(BIRTH)
    expect(zone).to_have_value("Asia/Seoul")
    sibling.close()


def exercise_midnight(page, origin, app):
    page.goto(origin + PAGE)
    register(page)
    choose(page, "direction")
    interest = page.locator("#concern-interest-btn")
    interest.click()
    expect(interest).to_have_attribute("aria-pressed", "true")
    app.config["NOW"] = NOW + timedelta(days=1)
    try:
        assert page.evaluate("new Date().toISOString().slice(0, 10)") == "2026-10-29"
        pending = []
        page.route(SESSION, lambda route: pending.append(route), times=1)
        with page.expect_request(SESSION), page.expect_response(READING) as reading:
            page.locator('[data-concern="direction"]').click()
        assert reading.value.json()["date"] == "2026-10-30"
        expect(page.locator("#concern-meta")).to_have_text("2026-10-30 · 방향 고민")
        expect(interest).to_have_attribute("aria-pressed", "false")
        expect(interest).to_be_disabled()
        with page.expect_response(SESSION) as session:
            pending.pop().continue_()
        assert session.value.json()["interest"] == {
            "day": "2026-10-30", "premium_interest": [], "product_sample_interest": [],
        }
        expect(interest).to_be_enabled()
        expect(page.locator("#concern-interest-status")).to_be_empty()

        page.clock.set_fixed_time(NOW + timedelta(days=1))
        page.locator("#profile-edit").click()
        page.locator('#concern-profile-form [name="display_name"]').fill("가상 수정")
        page.locator("#profile-save").click()
        expect(page.locator("#profile-ready")).to_be_visible()
        app.config["NOW"] += timedelta(days=1)
        with page.expect_response(SESSION) as session:
            page.locator('[data-concern="direction"]').click()
        assert session.value.json()["interest"]["day"] == "2026-10-31"
        expect(page.locator("#concern-meta")).to_have_text("2026-10-31 · 방향 고민")
        expect(interest).to_be_enabled()
    finally:
        app.config["NOW"] = NOW


def exercise_date_events(page, origin, app):
    page.goto(origin + PAGE)
    register(page)
    choose(page, "direction")
    interest = page.locator("#concern-interest-btn")
    try:
        for offset, event in enumerate(("focus", "visibilitychange", "pageshow", "click"), start=1):
            if event == "click":
                with page.expect_response(READING):
                    page.locator('[data-concern="money"]').click()
                expect(interest).to_be_enabled()
            else:
                interest.click()
                expect(interest).to_have_attribute("aria-pressed", "true")
            app.config["NOW"] = NOW + timedelta(days=offset)
            page.clock.set_fixed_time(app.config["NOW"])
            with page.expect_response(SESSION), page.expect_response(READING) as reading:
                if event == "click":
                    interest.click()
                else:
                    target = "document" if event == "visibilitychange" else "window"
                    page.evaluate(f"{target}.dispatchEvent(new Event('{event}'))")
            assert reading.value.json()["date"] == app.config["NOW"].date().isoformat()
            expect(interest).to_be_enabled()
            expect(interest).to_have_attribute("aria-pressed", "false")
    finally:
        app.config["NOW"] = NOW


def exercise_distinct_calendar_days(page, origin, app):
    before = NOW.replace(hour=14, minute=59)
    after = before + timedelta(minutes=2)
    app.config["NOW"] = before
    try:
        page.clock.set_fixed_time(before)
        page.goto(origin + PAGE)
        register(page, zone="America/Los_Angeles")
        choose(page, "direction")
        interest = page.locator("#concern-interest-btn")
        interest.click()
        expect(interest).to_have_attribute("aria-pressed", "true")
        readings = []
        page.on("request", lambda request: readings.append(request) if request.url.endswith("/readings/concern") else None)
        app.config["NOW"] = after
        page.clock.set_fixed_time(after)
        with page.expect_response(SESSION) as session:
            page.evaluate("window.dispatchEvent(new Event('focus'))")
        assert session.value.json()["interest"]["day"] == "2026-10-30"
        expect(interest).to_be_enabled()
        expect(interest).to_have_attribute("aria-pressed", "false")
        expect(page.locator("#concern-meta")).to_have_text("2026-10-29 · 방향 고민")
        assert not readings
    finally:
        app.config["NOW"] = NOW


@contextmanager
def observed_context(browser, origin, width, height, scheme):
    mobile = width < 600
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                  is_mobile=mobile, has_touch=mobile)
    external, page_errors, console_errors = [], [], []

    def local_only(route):
        if route.request.url.startswith(origin + "/"):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    def observe(page):
        page.clock.set_fixed_time(NOW)
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("console", lambda msg: console_errors.append(msg) if msg.type == "error" else None)

    context.route("**/*", local_only)
    context.on("page", observe)
    try:
        yield context, console_errors
        assert not external, external
        assert not page_errors, page_errors
    finally:
        context.close()


def main():
    with sync_playwright() as playwright:
        with preview(False) as (disabled, _):
            request = playwright.request.new_context(base_url=disabled)
            try:
                for path in (PAGE, PAGE + "/"):
                    assert request.get(path).status == 404
                assert request.post("/api/readings/concern", data={"concern": "money"}).status == 404
            finally:
                request.dispose()
        print("Disabled preview page, trailing slash and API: 404")

        with preview(True) as (origin, app), playwright.chromium.launch() as browser:
            for width, height in ((360, 740), (390, 844), (1440, 900)):
                for scheme in ("light", "dark"):
                    with observed_context(browser, origin, width, height, scheme) as (context, console):
                        exercise_layout(context.new_page(), origin)
                        assert not console, [msg.text for msg in console]
                    print(f"{width}x{height} {scheme}: 4 readings, interest reload, no overflow, external requests or errors")
            with observed_context(browser, origin, 390, 844, "light") as (context, console):
                exercise_recovery(context.new_page(), context, origin)
                assert len(console) == 4, [msg.text for msg in console]
                for msg in console:
                    assert msg.location["url"] in {origin + "/api/events", origin + "/api/readings/concern"}
                    assert re.search(r"Failed to load resource.*\b(?:401|503)\b", msg.text), msg.text
            print("Recovery: selection cancellation, 503 retries, 401, sibling save/delete, delete confirmation, pagehide/pageshow")
            for method in ("DELETE", "PUT"):
                with observed_context(browser, origin, 390, 844, "light") as (context, console):
                    exercise_lost_response(context.new_page(), context, origin, method)
                    assert len(console) == 1 and "net::ERR_FAILED" in console[0].text
                    assert console[0].location["url"] == origin + "/api/profile"
                print(f"Lost {method}: profile fields and both tabs cleared, then session reconciled")
                with observed_context(browser, origin, 390, 844, "light") as (context, console):
                    exercise_close_during_mutation(context.new_page(), context, origin, method)
                    assert not console, [msg.text for msg in console]
                print(f"Closed tab during {method}: server returned 200, browser response held, both sibling tabs cleared")
            with observed_context(browser, origin, 390, 844, "light") as (context, console):
                exercise_failed_reconciliation(context.new_page(), origin)
                assert len(console) == 1 and "503" in console[0].text
                assert console[0].location["url"] == origin + "/api/session"
            print("Invalid mutation response: failed reconciliation kept fields cleared, retry confirmed profile remained")
            for width, height in ((360, 740), (1440, 900)):
                for label, extra in (
                    ("true solar", {"use_true_solar_time": True, "solar_longitude": 126.978}),
                    ("saved city", {"birthplace_text": "서울", "latitude": 37.56, "longitude": 126.978}),
                ):
                    with observed_context(browser, origin, width, height, "light") as (context, console):
                        exercise_managed_profile(context.new_page(), context, origin, extra, mobile=width == 360)
                        assert not console, [msg.text for msg in console]
                    print(f"Managed {label} {width}x{height}: followed link to populated full editor, preview deletion passed")
            with observed_context(browser, origin, 390, 844, "light") as (context, console):
                exercise_timezone_validation(context.new_page(), context, origin)
                assert len(console) == 1 and "400" in console[0].text
                assert console[0].location["url"] == origin + "/api/profile"
            print("Profile validation: empty time zones sent no PUT, explicit 400 preserved edits and sibling reading")
            for check in (exercise_midnight, exercise_date_events, exercise_distinct_calendar_days):
                with observed_context(browser, origin, 390, 844, "light") as (context, console):
                    check(context.new_page(), origin, app)
                    assert not console, [msg.text for msg in console]
            print("Midnight: server-only rollover, client date events and independent KST/profile dates passed")


if __name__ == "__main__":
    main()
