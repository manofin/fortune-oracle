"""G1 invite conversion and privacy checks in Chromium on an isolated loopback app."""
from datetime import datetime, timezone
import json
from urllib.parse import urlsplit

from playwright.sync_api import expect
import pytest

from check_harujido_web_pager_browser import browser
from check_harujido_web_reading_flow_browser import start_preview
from harujido_web_browser_forms import open_birth_form, open_reading_view, open_special_form


KEY = "harujido.invite_handoff.v1"
SENDER = "1992-08-14"
RECIPIENT = "1998-07-24"


@pytest.fixture
def preview():
    server, thread, temporary = start_preview()
    try:
        yield f"http://127.0.0.1:{server.server_port}", server.app
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        temporary.cleanup()


@pytest.fixture
def context(browser, preview):
    base, _ = preview
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)

    def only_local(route):
        assert urlsplit(route.request.url).netloc == urlsplit(base).netloc
        route.continue_()

    context.route("**/*", only_local)
    try:
        yield context
    finally:
        context.close()


def owner_invite(context, base):
    page = context.new_page()
    page.goto(base)
    open_birth_form(page)
    page.locator("#birth-date").fill(SENDER)
    page.locator("#save-button").click()
    expect(page.locator("#integrated-result")).to_be_visible(timeout=25000)
    page.locator("#invite-create").tap()
    expect(page.locator("#invite-copy")).to_be_visible()
    return page, page.locator("#invite-url").input_value()


def read_invite(page, link, *, date=RECIPIENT, lunar=False):
    page.goto(link)
    if lunar:
        page.locator("#invite-calendar").select_option("lunar")
        page.locator("#invite-leap").check()
    page.locator("#invite-date").fill(date)
    if lunar and date == "2023-02-01":
        expect(page.locator("#invite-date-preview")).to_have_text("양력 2023년 3월 22일로 계산해요")
    page.locator("#invite-submit").tap()
    expect(page.locator("#invite-convert")).to_be_visible()
    assert page.evaluate("sessionStorage.length") == 0
    assert RECIPIENT not in page.evaluate("JSON.stringify(localStorage)")


@pytest.mark.parametrize("lunar", [False, True], ids=["solar", "lunar-leap"])
def test_recipient_reading_is_unsaved_until_explicit_consent(context, browser, preview, lunar):
    base, app = preview
    _, link = owner_invite(context, base)
    guest = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    date = "2023-02-01" if lunar else RECIPIENT
    guest.add_init_script(f"""
      const originalFetch = window.fetch;
      window.fetch = function(url, ...args) {{
        if (url === "/api/session") window.handoffAtBootstrap = sessionStorage.getItem({json.dumps(KEY)});
        return originalFetch.call(this, url, ...args);
      }};
    """)
    try:
        page = guest.new_page()
        urls, profile_writes = [], []

        def observe(request):
            urls.append(request.url)
            if request.method == "PUT" and request.url.endswith("/api/profile"):
                profile_writes.append(request.url)

        page.on("request", observe)
        read_invite(page, link, date=date, lunar=lunar)
        label = "음력 2023년 윤2월 1일(양력 2023년 3월 22일)" if lunar else "양력 1998년 7월 24일"
        expect(page.locator("#invite-birth-label")).to_have_text(label)
        expect(page.locator("#invite-date-preview")).to_be_empty()
        assert not guest.cookies()
        payload = {"birth_date": date, "timezone": "Asia/Seoul"}
        assert guest.request.post(base + "/api/readings/invite", data=payload,
                                  headers={"Origin": base}).status == 401
        with page.expect_response(lambda response: response.url.endswith("/api/events")
                                  and response.request.post_data_json["event"] == "invite_reading_viewed") as receipt:
            page.locator("#invite-convert").tap()
            expect(page.locator("#invite-reading")).to_be_visible(timeout=25000)
        assert receipt.value.status == 202
        expect(page.locator("#invite-reading-birth")).to_have_text(label)
        assert guest.request.post(base + "/api/readings/invite", data=payload,
                                  headers={"Origin": base}).status == 403
        assert page.evaluate("window.handoffAtBootstrap === null")
        assert page.evaluate("sessionStorage.length") == 0
        assert page.evaluate("document.referrer") == ""
        expect(page.locator("#birth-date")).to_have_value("")
        assert page.evaluate("location.href") == base + "/"
        store = app.extensions["harujido_store"]
        token = next(cookie["value"] for cookie in guest.cookies() if cookie["name"] == "harujido_session")
        with store.connect() as db:
            row = db.execute("SELECT profile FROM web_sessions WHERE id = ?", (store.key(token),)).fetchone()
            assert tuple(row) == (None,)
            receipts = [tuple(row) for row in db.execute("SELECT * FROM metric_receipts")]
            assert all(date not in str(row) and SENDER not in str(row) for row in receipts)
            assert {row[2] for row in receipts if row[3] == "invite"} == {
                "invite_reading_viewed", "invite_created", "invite_friend_read",
            }
        page.locator("#invite-more-readings").tap()
        expect(page.locator("#invite-save-guidance")).to_be_visible()
        expect(page.locator("#invite-save-profile")).to_be_focused()
        assert not profile_writes
        if lunar:
            page.locator("#invite-save-profile").tap()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=25000)
            page.reload()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=25000)
            expect(page.locator("#birth-date")).to_have_value(date)
            expect(page.locator("#birth-calendar")).to_have_value("lunar")
            expect(page.locator("#birth-leap-month")).to_be_checked()
            assert len(profile_writes) == 1
            assert store.find(token)["profile"]["birth_date_input"] == date
            with store.connect() as db:
                assert db.execute("SELECT event FROM metric_receipts WHERE session_id = ? AND event = 'invite_profile_saved'",
                                  (store.key(token),)).fetchone() is not None
        else:
            page.reload()
            expect(page.locator("#empty-state")).to_be_visible()
            expect(page.locator("#invite-reading")).to_be_hidden()
            expect(page.locator("#invite-reading-text")).to_be_empty()
            expect(page.locator("#birth-date")).to_have_value("")
            assert store.find(token)["profile"] is None
            assert not profile_writes
        assert page.evaluate("sessionStorage.length") == 0
        history = guest.new_cdp_session(page).send("Page.getNavigationHistory")["entries"]
        private_surfaces = urls + [row["url"] for row in history] + [
            page.evaluate("JSON.stringify(history.state)"),
            page.evaluate("document.referrer"),
            page.evaluate("JSON.stringify(localStorage)"),
            json.dumps(guest.cookies()),
        ]
        assert all(date not in surface and SENDER not in surface for surface in private_surfaces)
    finally:
        guest.close()


def test_existing_profile_wins_and_main_comparison_never_writes_handoff(context, preview):
    base, _ = preview
    page, link = owner_invite(context, base)
    open_special_form(page, "compat")
    page.locator("#partner-date").fill(RECIPIENT)
    page.locator("#compat-submit").tap()
    expect(page.locator("#compat-result")).to_be_visible()
    assert page.evaluate("sessionStorage.length") == 0
    read_invite(page, link)
    profile_writes = []
    page.on("request", lambda request: profile_writes.append(request.url) if request.method == "PUT" else None)
    page.locator("#invite-convert").tap()
    expect(page.locator("#integrated-result")).to_be_visible(timeout=25000)
    expect(page.locator("#birth-date")).to_have_value(SENDER)
    expect(page.locator("#invite-profile-notice")).to_contain_text("이미 저장된 출생정보")
    assert page.evaluate("sessionStorage.length") == 0
    assert not profile_writes


@pytest.mark.parametrize("outcome", [
    "expired", "malformed", "version", "source", "future", "date-format", "invalid-json",
    "storage-blocked", "save-failed", "manual",
])
def test_handoff_fallback_paths(context, browser, preview, outcome):
    base, _ = preview
    _, link = owner_invite(context, base)
    guest = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    try:
        page = guest.new_page()
        read_invite(page, link)
        actions = {
            "expired": "data.created -= 10*60*1000",
            "malformed": "data.birth.extra = true",
            "version": "data.v = 2",
            "source": "data.source = 'unknown'",
            "future": "data.created += 60*1000",
            "date-format": "data.birth.birth_date = '19980724'",
            "invalid-json": "return write.call(this, key, 'non-json')",
            "storage-blocked": "throw new DOMException('blocked', 'SecurityError')",
        }
        if outcome in actions:
            page.evaluate(f"""() => {{
                const write = Storage.prototype.setItem;
                Storage.prototype.setItem = function(key, value) {{
                    const data = JSON.parse(value);
                    {actions[outcome]};
                    write.call(this, key, JSON.stringify(data));
                }};
            }}""")
        if outcome == "save-failed":
            page.route("**/api/profile", lambda route: route.fulfill(status=503, json={"text": "저장 실패"}))
            page.locator("#invite-convert").tap()
            expect(page.locator("#invite-reading")).to_be_visible()
            page.locator("#invite-save-profile").tap()
            expect(page.locator("#invite-save-error")).to_contain_text("저장 실패")
            expect(page.locator("#invite-save-profile")).to_be_enabled()
            expect(page.locator("#birth-date")).to_have_value("")
        elif outcome in {"storage-blocked", "manual"}:
            page.locator("#invite-start" if outcome == "manual" else "#invite-convert").tap()
            expect(page.locator("#entry-wizard")).to_be_visible()
            expect(page.locator("#birth-date")).to_have_value("")
        else:
            page.locator("#invite-convert").tap()
            expect(page.locator("#empty-state")).to_be_visible()
            expect(page.locator("#save-button")).to_be_enabled()
            expect(page.locator("#birth-date")).to_have_value("")
            expect(page.locator("#invite-reading")).to_be_hidden()
        assert page.evaluate("sessionStorage.length") == 0
        assert page.request.get(base + "/api/session").json()["profile"] is None
    finally:
        guest.close()


def test_invite_card_position(context, preview):
    base, _ = preview
    page, _ = owner_invite(context, base)
    for selector, view in (("#integrated-result", "integrated"), ("#daily-result", "today")):
        if view == "today":
            open_reading_view(page, "today")
        expect(page.locator(selector)).to_be_visible()
        page.evaluate("document.fonts.ready")
        measurement = page.evaluate("""selector => {
          const y = el => document.querySelector(el).getBoundingClientRect().top + window.scrollY;
          return {card: Math.round(y("#invite-controls")), result: Math.round(y(selector)), height: innerHeight};
        }""", selector)
        offset = measurement["card"] - measurement["result"]
        print(f"{view}: card={measurement['card']}px result={measurement['result']}px offset={offset}px")
        assert 0 < offset <= measurement["height"] == 844


def open_reading_at_top(context, preview, width, height, view, *, now=datetime(2026, 12, 13, 3, tzinfo=timezone.utc)):
    base, app = preview
    # Pin the daily text and seed a profile without the form's automatic scroll.
    app.config["NOW"] = now
    csrf = context.request.get(base + "/api/session").json()["csrf"]
    saved = context.request.put(
        base + "/api/profile", headers={"Origin": base, "X-CSRF-Token": csrf},
        data={"birth_date": SENDER, "timezone": "Asia/Seoul"},
    )
    assert saved.ok
    page = context.new_page()
    page.clock.set_fixed_time(now)
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{base}/#view-{view}")
    result = "#integrated-result" if view == "integrated" else "#daily-result"
    expect(page.locator(result)).to_be_visible(timeout=25000)
    expect(page.locator("#invite-create")).to_be_enabled()
    page.evaluate("document.fonts.ready")
    return page


@pytest.mark.parametrize("width,height", [(390, 844), (360, 740)])
@pytest.mark.parametrize("view", ["integrated", "today"])
def test_invite_button_position(context, preview, width, height, view):
    page = open_reading_at_top(context, preview, width, height, view)
    card = page.locator("#invite-controls")
    button = card.locator("#invite-create")
    expect(button).to_be_visible()
    assert page.evaluate("[scrollX, scrollY, innerWidth, innerHeight]") == [0, 0, width, height]
    box = button.bounding_box()
    bounds = card.bounding_box()
    title = card.locator("legend").bounding_box()
    bottom = box["y"] + box["height"]
    print(f"{view} {width}x{height}: button={box['y']:.2f}..{bottom:.2f}px clearance={height - bottom:.2f}px")
    assert 0 <= bounds["x"] <= box["x"]
    assert box["x"] + box["width"] <= bounds["x"] + bounds["width"] <= width
    assert title["x"] < box["x"] if view == "today" else title["y"] + title["height"] <= box["y"]
    assert bottom <= bounds["y"] + bounds["height"]
    assert bottom <= card.locator(".field-note:visible").first.bounding_box()["y"]
    assert 0 <= box["y"] and bottom <= height
    if view == "integrated":
        assert bottom <= page.locator("#bottom-menu").bounding_box()["y"]
    expect(button).to_be_in_viewport(ratio=1)


def test_compact_today_keeps_long_guidance_before_invite(context, preview):
    # This real reading includes an extended caution and the low-score explanation.
    page = open_reading_at_top(context, preview, 360, 740, "today", now=datetime(2027, 2, 6, 3, tzinfo=timezone.utc))
    card = page.locator("#invite-controls")
    button = card.locator("#invite-create")
    bounds = card.bounding_box()
    assert page.evaluate("[scrollY, innerWidth, innerHeight]") == [0, 360, 740]
    for selector in ("#day-relation", "#daily-action", "#daily-caution", "#score", "#low-score-guidance"):
        item = page.locator(selector)
        expect(item).to_be_visible()
        assert item.evaluate("el => el.getBoundingClientRect().bottom") <= bounds["y"]
    expect(button).to_be_in_viewport(ratio=1)
    for selector in ("#daily-details-summary", "#open-share"):
        item = page.locator(selector)
        expect(item).to_be_visible()
        assert item.bounding_box()["y"] < bounds["y"]
    page.locator("#daily-details-summary").tap()
    expect(page.locator("#daily-evidence")).to_be_visible()
    page.locator("#open-share").tap()
    expect(page.locator("#share-dialog")).to_be_visible()


def test_compact_today_resize_preserves_invite_and_tab_order(context, preview):
    page = open_reading_at_top(context, preview, 360, 740, "today")
    page.locator("#invite-create").tap()
    copy = page.locator("#invite-copy")
    expect(copy).to_be_focused()
    link = page.locator("#invite-url").input_value()
    for width, height in ((740, 360), (360, 740)):
        page.set_viewport_size({"width": width, "height": height})
        expect(page.locator("#daily-result #invite-controls")).to_have_count(0)
        expect(copy).to_be_focused()
        assert page.locator("#invite-url").input_value() == link
    for view, placement in (
        ("tomorrow", "#daily-result:not([hidden]) ~ #view-pager:not([hidden]) + #invite-controls"),
        ("integrated", "#reading-lead + #invite-controls"),
        ("today", "#daily-result:not([hidden]) ~ #view-pager:not([hidden]) + #invite-controls"),
    ):
        open_reading_view(page, view)
        if view != "integrated":
            expect(page.locator("#view-count")).to_have_text("3 / 4" if view == "tomorrow" else "2 / 4")
        expect(page.locator(placement)).to_be_visible()
        if view != "integrated":
            expect(page.locator("#view-pager")).to_be_visible()
            expect(page.locator("#chart-section")).to_be_visible()
            assert (
                page.locator("#view-pager").bounding_box()["y"]
                < page.locator("#invite-controls").bounding_box()["y"]
                < page.locator("#chart-section").bounding_box()["y"]
            )
        expect(page.locator("#invite-controls")).to_have_count(1)
        expect(page.locator("#invite-create")).to_be_enabled()
        expect(page.locator("#invite-revoke")).to_be_visible()
        assert page.locator("#invite-url").input_value() == link


def test_compact_today_keeps_legacy_reading_ahead_of_invite(context, preview):
    events = []
    context.on("request", lambda r: events.append(r.post_data_json["event"])
               if r.url.endswith("/api/events") else None)

    def without_sections(route):
        response = route.fetch()
        data = response.json()
        del data["sections"]
        route.fulfill(response=response, json=data)

    context.route(preview[0] + "/api/readings/today", without_sections)
    page = open_reading_at_top(context, preview, 360, 740, "today")
    expect(page.locator("#daily-guidance")).to_be_hidden()
    expect(page.locator("#daily-result ~ #view-pager + #invite-controls")).to_be_visible()
    page.locator("#daily-details-summary").tap()
    expect(page.locator("#full-text")).to_be_visible()
    assert "reading_viewed" in events and not any(name.startswith("today_") for name in events)
    assert layout_counts(preview) == {}


def layout_counts(preview):
    with preview[1].extensions["harujido_store"].connect() as db:
        return {(r["event"], r["view"]): r["count"] for r in db.execute(
            "SELECT event, view, count FROM metric_counts WHERE event LIKE 'today_%'")}


def open_measured_today(context, preview, width, height, layout):
    def is_view(response):
        return response.url.endswith("/api/events") and response.request.post_data_json == {
            "event": "today_layout_viewed", "view": layout}

    with context.expect_event("response", predicate=is_view, timeout=25000) as viewed:
        page = open_reading_at_top(context, preview, width, height, "today")
    assert viewed.value.status == 202
    return page


@pytest.mark.parametrize("width,height,layout", [
    (360, 740, "narrow_evidence_first"),
    (390, 844, "wide_evidence_first"),
])
def test_today_layout_counts_real_opens_and_successful_invites(context, preview, width, height, layout):
    events, markers = [], []

    def record(req):
        if req.url.endswith("/api/events") and req.post_data_json["event"].startswith("today_"):
            events.append(req.post_data_json)
        if req.url.endswith("/api/compat/invite"):
            markers.append((req.method, req.headers.get("x-harujido-today-layout")))

    context.on("request", record)
    page = open_measured_today(context, preview, width, height, layout)
    summary, button = page.locator("#daily-details-summary"), page.locator("#invite-create")
    assert page.evaluate("scrollY") == 0
    assert events == [{"event": "today_layout_viewed", "view": layout}]
    assert layout_counts(preview) == {("today_layout_viewed", layout): 1}
    assert summary.bounding_box()["y"] < button.bounding_box()["y"]
    expect(summary).to_be_in_viewport(ratio=1)
    expect(button).to_be_in_viewport(ratio=1)
    print(f"layout={layout} width={width} summary={summary.bounding_box()['y']:.2f} "
          f"invite={button.bounding_box()['y']:.2f}")
    opened = {"event": "today_evidence_opened", "view": layout}
    for interaction in ("tap", "keyboard"):
        with page.expect_response(lambda r: r.url.endswith("/api/events") and
                                 r.request.post_data_json == opened) as response:
            if interaction == "tap":
                summary.tap()
            else:
                summary.focus()
                page.keyboard.press("Enter")
        assert response.value.status == 202
        expect(page.locator("#daily-evidence")).to_be_visible()
        summary.tap()
        expect(page.locator("#daily-evidence")).to_be_hidden()
    for _ in range(2):
        with page.expect_response(lambda r: r.url.endswith("/api/compat/invite")
                                  and r.request.method == "POST") as result:
            button.tap()
        assert result.value.status == 201
        expect(page.locator("#invite-copy")).to_be_visible()
        expect(button).to_be_enabled()
    page.locator("#invite-revoke").tap()
    expect(page.locator("#invite-link")).to_be_hidden()
    assert markers == [("GET", None), ("POST", layout), ("POST", layout), ("DELETE", None)]
    assert events[1:] == [opened, opened]
    assert layout_counts(preview) == {(event, layout): 1 for event in (
        "today_layout_viewed", "today_evidence_opened", "today_invite_created")}


def test_today_metrics_follow_orientation_without_leaking_into_other_readings(context, preview):
    page = open_measured_today(context, preview, 360, 740, "narrow_evidence_first")
    with page.expect_response(lambda r: r.url.endswith("/api/events") and r.request.post_data_json ==
                              {"event": "today_layout_viewed", "view": "wide_evidence_first"}):
        page.set_viewport_size({"width": 740, "height": 360})
    with page.expect_response(lambda r: r.url.endswith("/api/events") and
                              r.request.post_data_json["event"] == "today_evidence_opened"):
        page.locator("#daily-details-summary").tap()
    expected = {("today_layout_viewed", "narrow_evidence_first"): 1,
                ("today_layout_viewed", "wide_evidence_first"): 1,
                ("today_evidence_opened", "wide_evidence_first"): 1}
    assert layout_counts(preview) == expected
    for view in ("tomorrow", "integrated"):
        open_reading_view(page, view)
        if view == "tomorrow":
            page.locator("#daily-details-summary").tap()
            expect(page.locator("#daily-evidence")).to_be_visible()
        else:
            expect(page.locator("#integrated-result")).to_be_visible()
        with page.expect_request(lambda r: r.url.endswith("/api/compat/invite") and r.method == "POST") as post:
            page.locator("#invite-create").tap()
        assert "x-harujido-today-layout" not in post.value.headers
        expect(page.locator("#invite-copy")).to_be_visible()
    assert layout_counts(preview) == expected


@pytest.mark.parametrize("failure", [429, 503, "network"])
def test_unsaved_calculation_failure_prefills_birth_form(context, browser, preview, failure):
    base, _ = preview
    _, link = owner_invite(context, base)
    with browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True) as guest:
        page = guest.new_page()
        date = "2023-02-01"
        read_invite(page, link, date=date, lunar=True)

        def fail(route):
            if failure == "network":
                route.abort("failed")
            else:
                route.fulfill(status=failure, json={"text": "풀이를 잠시 이용할 수 없어요."})

        page.route("**/api/readings/invite", fail)
        page.locator("#invite-convert").tap()
        expect(page.locator("#profile-card")).to_be_visible()
        expect(page.locator("#form-error")).to_contain_text("연결" if failure == "network" else "풀이를 잠시")
        expect(page.locator("#birth-date")).to_have_value(date)
        expect(page.locator("#birth-calendar")).to_have_value("lunar")
        expect(page.locator("#birth-leap-month")).to_be_checked()
        assert page.evaluate("sessionStorage.length") == 0
        assert page.request.get(base + "/api/session").json()["profile"] is None


def test_unsaved_exception_stays_out_of_browser_diagnostics(context, browser, preview, monkeypatch):
    base, _ = preview
    _, link = owner_invite(context, base)
    with browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True) as guest:
        page = guest.new_page()
        read_invite(page, link)
        diagnostics, requests, attempted = [], [], []
        page.on("console", lambda message: diagnostics.append(message.text))
        page.on("pageerror", lambda error: diagnostics.append(str(error)))
        page.on("request", lambda request: requests.append(request))

        def fail(profile):
            attempted.append(profile["birth_date"])
            raise RuntimeError("PRIVATE_ENGINE_DETAIL " + json.dumps(profile))

        monkeypatch.setattr("harujido_web.service.integrated", fail)
        with page.expect_response("**/api/readings/invite") as result:
            page.locator("#invite-convert").tap()
        assert result.value.status == 500
        assert attempted == [RECIPIENT]
        diagnostics.append(result.value.text())
        expect(page.locator("#form-error")).to_contain_text("요청을 처리하지 못했습니다")
        expect(page.locator("#birth-date")).to_have_value(RECIPIENT)
        assert page.evaluate("sessionStorage.length") == 0
        assert RECIPIENT not in page.evaluate("JSON.stringify(localStorage)")
        page.reload()
        expect(page.locator("#save-button")).to_be_enabled()
        expect(page.locator("#birth-date")).to_have_value("")
        assert page.request.get(base + "/api/session").json()["profile"] is None
        for request in requests:
            assert urlsplit(request.url).netloc == urlsplit(base).netloc
            diagnostics.append(request.url)
            if request != result.value.request:
                diagnostics.append(request.post_data or "")
        assert all(RECIPIENT not in text and "PRIVATE_ENGINE_DETAIL" not in text for text in diagnostics)


@pytest.mark.parametrize(("first_failure", "outcome"), [
    (401, "saved"), (403, "saved"), (401, "failed"), (403, "existing"), (409, "existing"),
])
def test_invite_save_recovers_once_or_preserves_existing_profile(context, browser, preview, first_failure, outcome):
    base, app = preview
    _, link = owner_invite(context, base)
    with browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True) as guest:
        page = guest.new_page()
        read_invite(page, link)
        page.locator("#invite-convert").tap()
        expect(page.locator("#invite-reading")).to_be_visible()
        requests, session_requests = [], []
        token = next(cookie["value"] for cookie in guest.cookies() if cookie["name"] == "harujido_session")
        page.on("request", lambda request: session_requests.append(request)
                if request.url.endswith("/api/session") else None)

        def save(route):
            requests.append(route.request.post_data_json)
            if outcome == "existing":
                store = app.extensions["harujido_store"]
                assert store.save(token, {"birth_date": SENDER, "birth_time": "", "timezone": "Asia/Seoul",
                                          "display_name": "", "gender": "unknown"})
            if first_failure == 409 or (len(requests) == 2 and outcome == "saved"):
                route.continue_()
            elif outcome == "saved" and first_failure == 401:
                app.extensions["harujido_store"].delete(token)
                route.continue_()
            elif outcome == "saved" and first_failure == 403:
                headers = route.request.headers
                headers.pop("x-csrf-token", None)
                route.continue_(headers=headers)
            else:
                code = "csrf_invalid" if first_failure == 403 else "session_required"
                route.fulfill(status=first_failure, json={"error": code, "text": "저장 세션을 확인해 주세요."})

        page.route("**/api/profile", save)
        page.locator("#invite-save-profile").tap()
        if outcome == "failed":
            expect(page.locator("#form-error")).to_contain_text("저장 세션")
            expect(page.locator("#birth-date")).to_have_value(RECIPIENT)
            assert app.extensions["harujido_store"].find(token)["profile"] is None
        else:
            expect(page.locator("#integrated-result")).to_be_visible(timeout=25000)
            expect(page.locator("#birth-date")).to_have_value(SENDER if outcome == "existing" else RECIPIENT)
            if outcome == "existing":
                expect(page.locator("#invite-profile-notice")).to_contain_text("이미 저장된 출생정보")
        if outcome == "saved" and first_failure == 401:
            new_token = next(cookie["value"] for cookie in guest.cookies() if cookie["name"] == "harujido_session")
            assert new_token != token
        assert len(session_requests) == 1
        assert len(requests) == (1 if outcome == "existing" else 2)
        assert all(payload == requests[0] and payload["birth_date"] == RECIPIENT for payload in requests)
        assert page.evaluate("sessionStorage.length") == 0
