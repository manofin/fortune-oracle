"""Chromium checks for the reading dock and More sheet on an isolated loopback app."""

from collections import Counter
from datetime import date, datetime, timedelta, timezone
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect
import pytest

from check_harujido_web_invite_handoff_browser import browser, context, open_reading_at_top, preview
from harujido_web import service, storage
from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_more_menu, open_reading_view


@pytest.mark.parametrize("width,height", [(360, 740), (390, 844)])
@pytest.mark.parametrize("now", [
    datetime(2026, 12, 13, 3, tzinfo=timezone.utc),
    datetime(2027, 2, 6, 3, tzinfo=timezone.utc),
], ids=["standard", "long-low-score"])
def test_evidence_and_full_invite_fit_above_dock(context, preview, width, height, now):
    page = open_reading_at_top(context, preview, width, height, "today", now=now)
    evidence = page.locator("#daily-details-summary")
    share = page.locator("#open-share")
    pager_prev = page.locator("#view-prev")
    pager_next = page.locator("#view-next")
    button = page.locator("#invite-create")
    dock = page.locator("#bottom-menu")
    assert page.evaluate("[innerWidth, innerHeight, document.documentElement.scrollWidth]") == [width, height, width]
    for control in (evidence, share, pager_prev, pager_next, button, dock):
        expect(control).to_be_in_viewport(ratio=1)
    assert evidence.bounding_box()["y"] < pager_next.bounding_box()["y"] < button.bounding_box()["y"]
    assert pager_next.bounding_box()["y"] + pager_next.bounding_box()["height"] <= dock.bounding_box()["y"]
    assert abs(evidence.bounding_box()["y"] - share.bounding_box()["y"]) < share.bounding_box()["height"]
    assert button.bounding_box()["y"] + button.bounding_box()["height"] <= dock.bounding_box()["y"]
    if now.year == 2027:
        expect(page.locator("#low-score-guidance")).to_be_visible()
    evidence.focus()
    page.keyboard.press("Tab")
    expect(share).to_be_focused()
    page.keyboard.press("Tab")
    expect(pager_prev).to_be_focused()
    page.keyboard.press("Tab")
    expect(pager_next).to_be_focused()
    page.keyboard.press("Tab")
    expect(button).to_be_focused()


def test_routes_restore_scroll_evidence_and_history_and_reset_on_deletion(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    evidence = page.locator("#daily-evidence")
    page.locator("#daily-details-summary").click()
    expect(evidence).to_be_visible()
    page.evaluate("scrollTo(0, 380)")
    saved = page.evaluate("scrollY")
    assert saved >= 200
    open_reading_view(page, "integrated")
    expect(page.locator("#integrated-result")).to_be_visible(timeout=25000)
    open_reading_view(page, "compat")
    expect(page.locator("#reading-title")).to_have_text("궁합")
    expect(page.locator("#compat-details")).not_to_have_attribute("open", "")
    expect(page.locator("#invite-create")).to_be_visible()
    page.go_back()
    expect(page.locator("#integrated-result")).to_be_visible()
    page.go_forward()
    expect(page.locator("#reading-title")).to_have_text("궁합")
    for view, title, output in [
        ("tomorrow", "내일 풀이", "#daily-result"),
        ("month", "이번 달 흐름", "#month-result"),
        ("dday", "중요한 날", "#date-form"),
        ("chart", "나의 팔자", "#chart-section"),
    ]:
        open_reading_view(page, view)
        expect(page).to_have_url(re.compile(f"#view-{view}$"))
        expect(page.locator("#reading-title")).to_have_text(title)
        expect(page.locator(output)).to_be_visible(timeout=20000)
        if view == "dday":
            page.locator("#date-submit").click()
            expect(page.locator("#daily-result")).to_be_visible()
        open_more_menu(page)
        expect(page.locator(f'#more-rows [data-dest="{view}"] .current-mark')).to_be_visible()
        page.locator("#sheet-close").click()
    open_reading_view(page, "today")
    expect(evidence).to_be_visible()
    page.wait_for_function("saved => Math.abs(scrollY - saved) <= 2", arg=saved)
    open_reading_view(page, "today")
    page.wait_for_function("() => scrollY === 0")
    open_more_menu(page)
    page.locator('#more-rows [data-dest="edit-profile"]').click()
    expect(page.locator("#profile-card")).to_be_visible()
    expect(page.locator("#birth-date")).to_be_focused()
    expect(page.locator("#bottom-menu")).to_be_hidden()
    page.locator("#cancel-profile").click()
    open_delete_dialog(page)
    page.locator("#confirm-delete").click()
    expect(page.locator("#empty-state")).to_be_visible()
    assert page.evaluate("routePositions.size") == 0
    expect(page.locator("#daily-details")).not_to_have_attribute("open", "")


def test_dialog_focus_and_visual_viewport_hide_dock(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    dock = page.locator("#bottom-menu")
    more = page.locator('#bottom-menu [data-dest="more"]')
    open_more_menu(page)
    expect(more).to_have_attribute("aria-expanded", "true")
    expect(dock).to_be_hidden()
    page.keyboard.press("Escape")
    expect(more).to_have_attribute("aria-expanded", "false")
    expect(more).to_be_focused()
    page.locator("#open-share").click()
    expect(page.locator("#share-dialog")).to_be_visible()
    expect(dock).to_be_hidden()
    page.keyboard.press("Escape")
    open_delete_dialog(page)
    expect(page.locator("#delete-dialog")).to_be_visible()
    expect(dock).to_be_hidden()
    page.locator("#cancel-delete").click()
    open_reading_view(page, "dday")
    page.locator("#target-date").focus()
    expect(dock).to_be_hidden()
    page.locator("#reading-title").focus()
    expect(dock).to_be_visible()
    assert dock.evaluate("""el => {
      document.body.dataset.keyboard = "open";
      return getComputedStyle(el).display;
    }""") == "none"
    page.evaluate("""() => {
      const vv = visualViewport;
      Object.defineProperty(vv, "height", {configurable:true, value: innerHeight - 200});
      vv.dispatchEvent(new Event("resize"));
    }""")
    expect(page.locator("body")).to_have_attribute("data-keyboard", "open")
    expect(dock).to_be_hidden()
    page.evaluate('delete visualViewport.height; visualViewport.dispatchEvent(new Event("resize"))')
    expect(dock).to_be_visible()


def _rgb_luminance(rgb):
    channels = [int(value) / 255 for value in rgb.removeprefix("rgb(").removesuffix(")").split(",")]
    linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
    return sum(v * weight for v, weight in zip(linear, (.2126, .7152, .0722)))


def _assert_contrast(first, second, minimum):
    dark, light = sorted((_rgb_luminance(first), _rgb_luminance(second)))
    ratio = (light + .05) / (dark + .05)
    assert ratio >= minimum, (first, second, ratio, minimum)


def _assert_dock_surface(page, result_selector, active_tab, panel_selector=None):
    dock = page.locator("#bottom-menu")
    expect(dock).to_be_visible()
    expect(page.locator(result_selector)).to_be_visible()
    colors = dock.evaluate("""(el, {result, panel}) => {
      const style = getComputedStyle(el);
      const bg = node => getComputedStyle(node).backgroundColor;
      const body = bg(document.body);
      return {
        dock: style.backgroundColor,
        // The root paints the paper surface behind the transparent body.
        paper: body === "rgba(0, 0, 0, 0)" ? bg(document.documentElement) : body,
        card: bg(document.querySelector(result)),
        panel: panel ? bg(document.querySelector(panel)) : null,
        border: style.borderTopColor,
        borderWidth: parseFloat(style.borderTopWidth),
        buttons: Array.from(el.querySelectorAll("button"), button => ({
          dest: button.dataset.dest,
          active: button.getAttribute("aria-current") === "page",
          label: getComputedStyle(button).color,
          icon: getComputedStyle(button.querySelector(".picture svg")).stroke,
          pill: bg(button.querySelector(".picture")),
        })),
      };
    }""", {"result": result_selector, "panel": panel_selector})
    for surface in ("paper", "card"):
        assert colors["dock"] != colors[surface], colors
        assert _rgb_luminance(colors["dock"]) < _rgb_luminance(colors[surface]), colors
    if panel_selector:
        assert colors["dock"] != colors["panel"], colors
    assert colors["borderWidth"] >= 1, colors
    _assert_contrast(colors["border"], colors["dock"], 3.0)
    _assert_contrast(colors["border"], colors["card"], 3.0)
    assert [button["dest"] for button in colors["buttons"] if button["active"]] == [active_tab]
    assert any(not button["active"] for button in colors["buttons"])
    for button in colors["buttons"]:
        _assert_contrast(button["label"], colors["dock"], 4.5)
        if button["active"]:
            _assert_contrast(button["pill"], colors["dock"], 3.0)
            _assert_contrast(button["icon"], button["pill"], 4.5)
        else:
            _assert_contrast(button["icon"], colors["dock"], 4.5)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_reading_cta_is_inline_and_dock_respects_width(context, preview, scheme):
    page = open_reading_at_top(context, preview, 390, 844, "integrated")
    page.emulate_media(color_scheme=scheme)
    page.evaluate("location.hash = 'chapter-resources'")
    cta = page.locator("#read-cta")
    expect(cta).to_be_visible()
    assert cta.evaluate("el => el.previousElementSibling.id") == "chapter-pager"
    assert cta.evaluate("el => getComputedStyle(el).position") == "static"
    cta.scroll_into_view_if_needed()
    assert cta.bounding_box()["y"] + cta.bounding_box()["height"] <= page.locator("#bottom-menu").bounding_box()["y"]
    dock = page.locator("#bottom-menu")
    _assert_dock_surface(page, "#integrated-result", "integrated", "#read-cta")
    for width, height in [(320, 568), (412, 844), (621, 844), (720, 900)]:
        page.set_viewport_size({"width": width, "height": height})
        expect(dock).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    for width in (768, 960, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        expect(dock).to_be_hidden()
        expect(page.locator("#reading-panel > .tabs")).to_be_visible()
        expect(page.locator(".profile-actions")).to_be_visible()
        expect(page.locator("#read-cta + #read-cta-status")).to_be_attached()
        expect(cta).to_have_css("position", "fixed")

    page.set_viewport_size({"width": 390, "height": 844})
    open_reading_view(page, "month")
    _assert_dock_surface(page, "#month-result", "more")


def test_flag_off_dock_has_three_tabs(context, preview):
    preview[1].config["INTEGRATED_ENABLED"] = False
    page = open_reading_at_top(context, preview, 320, 568, "today")
    expect(page.locator("#bottom-menu button")).to_have_text(["오늘", "궁합", "더보기"])
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


@pytest.mark.parametrize("continuous", [False, True], ids=["paged", "all-chapters"])
def test_inline_cta_stays_visible_after_final_chapter_scrolls_offscreen(context, preview, continuous):
    page = open_reading_at_top(context, preview, 390, 844, "integrated")
    page.emulate_media(reduced_motion="reduce")
    last = page.locator("#integrated-chapters .reading-chapter").last
    page.evaluate("chapter => { location.hash = chapter; }", last.get_attribute("id"))
    expect(last).to_be_visible()
    if continuous:
        page.locator("#reading-mode-toggle").click()
        expect(page.locator("#integrated-chapters .reading-chapter:visible").first).to_be_visible()
    cta = page.locator("#read-cta")
    expect(cta).to_be_visible()
    # Scroll past the chapter, but leave the inline choice at the top of the viewport.
    bottom = last.evaluate("el => el.getBoundingClientRect().bottom + scrollY")
    page.evaluate("bottom => scrollTo(0, Math.ceil(bottom) + 4)", bottom)
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    assert last.evaluate("el => el.getBoundingClientRect().bottom") < 0
    expect(cta).to_be_in_viewport(ratio=1)
    cta.locator("#read-cta-free").click()
    expect(cta).to_be_hidden()


def test_active_today_retries_http_failure(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "integrated")
    page.route("**/api/readings/today", lambda route: route.fulfill(status=503, json={"text": "잠시 후 다시 시도해 주세요."}))
    with page.expect_response("**/api/readings/today") as failed:
        open_reading_view(page, "today")
    assert failed.value.status == 503
    expect(page.locator("#reading-error")).to_have_text("잠시 후 다시 시도해 주세요.")
    expect(page.locator("#daily-result")).to_be_hidden()
    expect(page.locator('#bottom-menu [data-dest="today"]')).to_have_attribute("aria-current", "page")
    page.unroute("**/api/readings/today")
    with page.expect_response("**/api/readings/today") as retried:
        open_reading_view(page, "today")
    assert retried.value.ok
    expect(page.locator("#daily-result")).to_be_visible()
    expect(page.locator("#reading-error")).to_be_hidden()


def submit_dday(page):
    open_reading_view(page, "dday")
    date_input = page.locator("#target-date")
    selected = (date.fromisoformat(date_input.get_attribute("min")) + timedelta(days=2)).isoformat()
    date_input.fill(selected)
    page.locator("#scenario").select_option("exam")
    page.locator("#date-submit").click()
    expect(page.locator("#reading-date")).to_have_text(selected)
    return selected


def submit_compatibility(page):
    open_reading_view(page, "compat")
    page.locator("#compat-details > summary").click()
    page.locator("#partner-date").fill("1991-06-03")
    page.locator("#compat-submit").click()
    expect(page.locator("#compat-result")).to_be_visible()


def expect_daily_metadata_cleared(page):
    expect(page.locator("#daily-result")).to_be_hidden()
    assert page.locator("#reading-date").get_attribute("datetime") is None
    for field in ("reading-date", "reading-date-label", "reading-timezone", "keywords", "score", "day-pillar"):
        expect(page.locator("#" + field)).to_be_empty()


def observe_reading_resets(page):
    page.evaluate("""() => {
      window.readingResets = [];
      const reset = resetRouteState;
      resetRouteState = () => {
        reset();
        window.readingResets.push(viewCache.size === 0 && cachedChart === null);
      };
    }""")


@pytest.mark.parametrize("reset", ["profile-save", "profile-delete", "sibling-save"])
def test_special_results_restore_scroll_and_clear_with_profile(context, preview, reset):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    page.clock.set_fixed_time(preview[1].config["NOW"])
    assert page.evaluate("viewCache.has('today') && cachedChart !== null")
    observe_reading_resets(page)
    submissions = []
    page.on("request", lambda request: submissions.append(request.url) if request.method == "POST"
            and request.url.endswith(("/api/readings/date", "/api/compat")) else None)

    def save_scroll():
        position = page.evaluate("() => { scrollTo(0, document.documentElement.scrollHeight - innerHeight - 40); return scrollY; }")
        assert position >= 200
        return position

    selected = submit_dday(page)
    date_input = page.locator("#target-date")
    page.locator("#daily-details-summary").click()
    evidence = page.locator("#daily-evidence")
    expect(evidence).to_be_visible()
    dated_text = evidence.inner_text()
    dday_scroll = save_scroll()

    submit_compatibility(page)
    result = page.locator("#compat-result")
    compat_text = page.locator("#compat-text").inner_text()
    compat_scroll = save_scroll()

    open_reading_view(page, "dday")
    expect(page.locator("#dday-details")).to_have_attribute("open", "")
    expect(date_input).to_have_value(selected)
    expect(page.locator("#scenario")).to_have_value("exam")
    expect(evidence).to_have_text(dated_text, use_inner_text=True)
    expect(evidence).to_be_visible()
    page.wait_for_function("saved => Math.abs(scrollY - saved) <= 2", arg=dday_scroll)

    open_reading_view(page, "compat")
    expect(page.locator("#compat-details")).to_have_attribute("open", "")
    expect(result).to_be_visible()
    expect(page.locator("#compat-text")).to_have_text(compat_text, use_inner_text=True)
    expect(page.locator("#partner-date")).to_have_value("")
    page.wait_for_function("saved => Math.abs(scrollY - saved) <= 2", arg=compat_scroll)
    assert len(submissions) == 2
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0

    if reset == "profile-delete":
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible()
        assert page.evaluate("routePositions.size === 0 && viewCache.size === 0 && cachedChart === null")
        # Register again in this same document to catch any stale state surviving deletion.
        open_birth_form(page)
        page.locator("#birth-date").fill("1990-08-21")
        page.locator("#save-button").click()
        expect(page.locator("#profile-card")).to_be_hidden()
    elif reset == "sibling-save":
        sibling = context.new_page()
        sibling.goto(preview[0] + "/#view-today")
        expect(sibling.locator("#daily-result")).to_be_visible()
        open_birth_form(sibling)
        sibling.locator("#display-name").fill("다른 탭")
        sibling.locator("#save-button").click()
        expect(page.locator("#empty-state")).to_be_visible()
        assert page.evaluate("routePositions.size === 0 && viewCache.size === 0 && cachedChart === null")
        expect(page.locator("#compat-text")).to_be_empty()
        expect(page.locator("#daily-evidence")).to_be_empty()
        page.reload()
    else:
        open_reading_view(page, "dday")
        expect(page.locator("#reading-date")).to_have_attribute("datetime", selected)
        open_birth_form(page)
        page.locator("#display-name").fill("수정한 이름")
        page.locator("#save-button").click()
        expect(page.locator("#profile-card")).to_be_hidden()
        expect(page.locator("#integrated-result")).to_be_visible()
        expect_daily_metadata_cleared(page)
        assert page.evaluate("routePositions.size") == 0
        assert page.evaluate("window.readingResets") == [True]

    expect(page.locator("#bottom-menu")).to_be_visible()
    open_reading_view(page, "dday")
    expect(date_input).to_have_value(date_input.get_attribute("min"))
    expect(page.locator("#scenario")).to_have_value("general")
    expect(page.locator("#daily-result")).to_be_hidden()
    expect(page.locator("#daily-details")).not_to_have_attribute("open", "")
    page.wait_for_function("() => scrollY === 0")
    open_reading_view(page, "compat")
    expect(page.locator("#compat-details")).not_to_have_attribute("open", "")
    expect(result).to_be_hidden()
    expect(page.locator("#compat-text")).to_be_empty()
    page.wait_for_function("() => scrollY === 0")
    assert len(submissions) == 2


@pytest.mark.parametrize("session_loss", ["missing-cookie", "missing-cookie-uncached", "expired-session", "expired-interest"])
def test_authoritative_401_clears_readings_and_session(context, preview, monkeypatch, session_loss):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    submit_dday(page)
    submit_compatibility(page)
    assert page.evaluate("['dday', 'compat'].every(view => routePositions.get(view)?.result)")
    token = next(cookie["value"] for cookie in context.cookies() if cookie["name"] == "harujido_session")

    if session_loss.startswith("missing-cookie"):
        assert page.evaluate("viewCache.has('today') && !viewCache.has('tomorrow') && cachedChart !== null")
        cached = session_loss == "missing-cookie"
        if cached:
            # Let the invite lookup be the first request that observes session loss.
            page.wait_for_function("inviteRequest === null")
            page.route("**/api/events", lambda route: route.fulfill(status=202, json={"ok": True}))
        context.clear_cookies(name="harujido_session")
        path = "/api/compat/invite" if cached else "/api/readings/tomorrow"
        with page.expect_response("**" + path) as failed:
            open_reading_view(page, "today" if cached else "tomorrow")
    else:
        app = preview[1]
        app.config["NOW"] += timedelta(days=100)
        # Reading dates and session TTL use separate clocks. Move only the store's
        # wall clock and retain the cookie so the real expiry path rejects it.
        future = storage.time.time() + timedelta(days=100).total_seconds()
        monkeypatch.setattr(storage, "time", SimpleNamespace(time=lambda: future))
        path, selector = ("/api/compat/invite", "#invite-create") if session_loss == "expired-session" else (
            "/api/events", '[data-premium-interest="career"]')
        with page.expect_response(lambda response: response.url.endswith(path)
                                  and response.request.method == "POST"
                                  and (path != "/api/events" or response.request.post_data_json == {
                                      "event": "premium_interest", "view": "career",
                                  })) as failed:
            page.locator(selector).click()
        assert f"harujido_session={token}" in failed.value.request.all_headers().get("cookie", "")

    assert failed.value.status == 401
    error = failed.value.json()
    assert error["error"] == "session_required"
    expect(page.locator("#status")).to_have_text(error["text"])
    expect(page).to_have_url(preview[0] + "/")
    expect(page.locator("#empty-state")).to_be_visible()
    expect(page.locator("#birth-date")).to_have_value("")
    assert page.evaluate("profile === null && csrf === '' && !sessionReady && routePositions.size === 0")
    assert page.evaluate("viewCache.size === 0 && cachedChart === null")

    for view in ("dday", "compat"):
        page.evaluate("view => { location.hash = 'view-' + view; }", view)
        page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        expect(page.locator("#reading-panel")).to_be_hidden()
        expect(page.locator("#bottom-menu")).to_be_hidden()
        expect_daily_metadata_cleared(page)
        for field in ("compat-text", "daily-evidence", "full-text"):
            expect(page.locator("#" + field)).to_be_empty()


def test_reading_results_stay_in_memory_until_profile_changes(context, preview, monkeypatch):
    _, app = preview
    cache = app.extensions["harujido_reading_cache"]
    profiles = {name: [] for name in ("integrated", "daily", "kline", "chart")}

    def watch(name, calculate):
        def spy(profile, *args, **kwargs):
            profiles[name].append((profile["birth_date"], cache.stats()["entries"]))
            return calculate(profile, *args, **kwargs)
        return spy

    for name in profiles:
        monkeypatch.setattr(service, name, watch(name, getattr(service, name)))

    endpoints = {"/api/readings/integrated", "/api/readings/today", "/api/readings/tomorrow", "/api/kline", "/api/chart"}
    requests = Counter()

    def observe(request):
        path = urlsplit(request.url).path
        if path in endpoints:
            requests[path] += 1

    context.on("request", observe)
    page = open_reading_at_top(context, preview, 390, 844, "integrated")
    results = {"today": "#daily-result", "tomorrow": "#daily-result", "month": "#month-result",
               "integrated": "#integrated-result", "chart": "#chart-section"}

    for view in ("today", "month", "tomorrow", "chart"):
        open_reading_view(page, view)
        expect(page.locator(results[view])).to_be_visible()

    page.evaluate("""() => {
      window.loadingTransitions = [];
      const setBusy = busy;
      busy = value => { window.loadingTransitions.push(value); setBusy(value); };
    }""")
    for view in ("today", "integrated", "month", "chart"):
        open_reading_view(page, view)
        expect(page.locator(results[view])).to_be_visible()
    assert True not in page.evaluate("window.loadingTransitions")
    assert requests == Counter(dict.fromkeys(endpoints, 1))
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    assert {name: len(calls) for name, calls in profiles.items()} == {
        "integrated": 1, "daily": 2, "kline": 1, "chart": 1,
    }
    assert cache.stats()["entries"] == 5

    before_reload = {name: list(calls) for name, calls in profiles.items()}
    page.reload()
    expect(page.locator("#chart-section")).to_be_visible()
    assert requests["/api/chart"] == 2
    assert profiles == before_reload

    open_reading_view(page, "today")
    expect(page.locator("#daily-result")).to_be_visible()
    open_reading_view(page, "chart")
    expect(page.locator("#chart-section")).to_be_visible()
    assert profiles == before_reload
    assert page.evaluate("viewCache.has('today') && cachedChart !== null")

    observe_reading_resets(page)
    open_birth_form(page)
    page.locator("#birth-date").fill("1990-08-21")
    page.locator("#save-button").click()
    expect(page.locator("#profile-card")).to_be_hidden()
    expect(page.locator("#integrated-result")).to_be_visible()
    page.wait_for_function("getCachedChart() !== null")
    assert page.evaluate("window.readingResets") == [True]
    for name in ("integrated", "chart"):
        assert profiles[name][:-1] == before_reload[name]
        assert profiles[name][-1][0] == "1990-08-21"
    assert min(profiles[name][-1][1] for name in ("integrated", "chart")) == 0
    assert cache.stats()["entries"] == 2
    open_reading_view(page, "today")
    expect(page.locator("#daily-result")).to_be_visible()
    assert profiles["daily"] == [*before_reload["daily"], ("1990-08-21", 2)]

    open_delete_dialog(page)
    page.locator("#confirm-delete").click()
    expect(page.locator("#empty-state")).to_be_visible()
    assert page.evaluate("viewCache.size === 0 && cachedChart === null")
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    assert cache.stats() == {"sessions": 0, "entries": 0, "bytes": 0}


def test_aborted_chart_caller_leaves_shared_request_running(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    held = []
    page.route("**/api/chart", lambda route: held.append(route))
    with page.expect_request("**/api/chart"):
        page.evaluate("""() => {
          clearReadingCache();
          const caller = new AbortController();
          window.abortedCaller = fetchChart(caller.signal).catch(error => error.name);
          window.followingCaller = fetchChart();
          caller.abort();
        }""")
    assert page.evaluate("window.abortedCaller") == "AbortError"
    page.wait_for_function("chartFlight && !chartFlight.controller.signal.aborted")
    assert len(held) == 1
    held[0].continue_()
    assert page.evaluate("(async () => (await window.followingCaller).computed)()") is True
    assert page.evaluate("getCachedChart() === null")
    page.evaluate("(async () => renderChart(await window.followingCaller, readingDayKey()))()")
    assert page.evaluate("getCachedChart()?.computed") is True
    assert len(held) == 1


@pytest.mark.parametrize("view", ["tomorrow", "today", "dday", "csrf", "no-profile"])
def test_replaced_cookie_clears_results_without_broadcast(context, browser, preview, view):
    base, _ = preview
    context.add_init_script("window.BroadcastChannel = undefined")
    page = open_reading_at_top(context, preview, 390, 844, "today", now=datetime.now(timezone.utc))
    assert page.evaluate("!browserStateChannel && browserStateTag && cachedChart && getCachedView('today')")
    own_tag = page.evaluate("browserStateTag")
    if view == "dday":
        submit_dday(page)
    if view != "csrf":
        open_reading_view(page, "compat")
    page.wait_for_function("() => inviteRequest === null")

    other = browser.new_context()
    try:
        seeded = other.request.get(base + "/api/session")
        if view != "no-profile":
            seeded = other.request.put(base + "/api/profile",
                                       headers={"Origin": base, "X-CSRF-Token": seeded.json()["csrf"]},
                                       data={"birth_date": "1988-08-21", "display_name": "다른 세션"})
        assert seeded.ok and seeded.headers["x-harujido-state"] != own_tag
        context.add_cookies(other.cookies())
    finally:
        other.close()

    page.evaluate("""() => {
      window.mixedRender = false;
      const draw = drawDaily;
      drawDaily = (result, view, options) => {
        if (view === "tomorrow") window.mixedRender = true;
        draw(result, view, options);
      };
    }""")
    if view == "csrf":
        with page.expect_response(lambda response: response.url.endswith("/api/compat/invite")
                                  and response.request.method == "POST") as observed:
            page.locator("#invite-create").click()
        assert observed.value.status == 403
    elif view == "no-profile":
        with page.expect_response("**/api/readings/tomorrow") as observed:
            open_reading_view(page, "tomorrow")
        assert observed.value.status == 409
        expect(page.locator("#status")).to_contain_text("출생정보를 먼저 등록")
    else:
        if view == "today":
            # The invite GET should observe the changed tag before layout telemetry tries CSRF.
            page.route("**/api/events", lambda route: route.fulfill(status=202, json={"ok": True}))
        path = "/api/readings/tomorrow" if view == "tomorrow" else "/api/compat/invite"
        with page.expect_response("**" + path) as observed:
            open_reading_view(page, view)
        assert observed.value.headers["x-harujido-state"] != own_tag
        expect(page.locator("#status")).to_contain_text("다른 탭에서")
    expect(page.locator("#empty-state")).to_be_visible()
    assert page.evaluate("!window.mixedRender && profile === null && !browserStateTag && !sessionExpiresAtMs")
    assert page.evaluate("viewCache.size === 0 && cachedChart === null && routePositions.size === 0")
    expect(page.locator("#chart-section")).to_be_hidden()
    expect(page.locator("#daily-result")).to_be_hidden()


def test_expiry_replaces_held_invite_get_on_cached_tab(context, preview):
    _, app = preview
    page = open_reading_at_top(context, preview, 390, 844, "today")
    store = app.extensions["harujido_store"]
    token = next(cookie["value"] for cookie in context.cookies() if cookie["name"] == app.config["COOKIE_NAME"])
    held = []

    def hold_first_get(route):
        if not held:
            response = route.fetch()
            assert response.status == 200
            held.append(route)
        else:
            route.continue_()

    page.route("**/api/compat/invite", hold_first_get)
    with page.expect_request("**/api/compat/invite"):
        open_reading_view(page, "compat")
    page.wait_for_function("() => inviteRequestMethod === 'GET'")
    page.evaluate("window.heldInviteSignal = inviteRequest.signal")
    # The browser received the original expiry at bootstrap. Advance the server
    # session alone so this exercises the fresh invite request.
    with store.connect() as db:
        db.execute("UPDATE web_sessions SET expires = 0 WHERE id = ?", (store.key(token),))
    page.route("**/api/events", lambda route: route.fulfill(status=202, json={"ok": True}))
    with page.expect_response("**/api/compat/invite") as expired:
        open_reading_view(page, "today")
    assert expired.value.status == 401
    expect(page.locator("#empty-state")).to_be_visible()
    assert page.evaluate("window.heldInviteSignal.aborted && !profile && !cachedChart && !viewCache.size")


@pytest.mark.parametrize("entry", ["dday", "visible"])
def test_local_expiry_clears_cached_results(context, preview, entry):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    deadline = page.evaluate("sessionExpiresAtMs")
    assert deadline > 0
    page.clock.set_fixed_time(datetime.fromtimestamp(deadline / 1000, timezone.utc))
    if entry == "dday":
        open_reading_view(page, "dday")
    else:
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator("#status")).to_contain_text("이용 세션이 만료됐습니다")
    expect(page.locator("#empty-state")).to_be_visible()
    assert page.evaluate("!profile && !browserStateTag && !sessionExpiresAtMs && !viewCache.size && !cachedChart")


def test_active_tab_rollover_refreshes_today_and_discards_past_dday(context, preview):
    _, app = preview
    before = datetime(2026, 12, 16, 14, 59, tzinfo=timezone.utc)
    page = open_reading_at_top(context, preview, 390, 844, "today", now=before)
    page.clock.set_fixed_time(before)
    open_reading_view(page, "month")
    expect(page.locator("#month-result")).to_be_visible()
    open_reading_view(page, "dday")
    minimum = page.locator("#target-date").get_attribute("min")
    page.locator("#target-date").fill(minimum)
    page.locator("#date-submit").click()
    expect(page.locator("#daily-result")).to_be_visible()
    open_reading_view(page, "today")
    with page.expect_response("**/api/readings/today"):
        # The first render used the real browser clock before it was pinned.
        page.evaluate("viewCache.delete('today')")
        open_reading_view(page, "today")
    expect(page.locator("#reading-date")).to_have_attribute("datetime", "2026-12-16")

    after = before + timedelta(minutes=2)
    page.clock.set_fixed_time(after)
    app.config["NOW"] = after
    with page.expect_response("**/api/readings/today"):
        open_reading_view(page, "today")
    expect(page.locator("#reading-date")).to_have_attribute("datetime", "2026-12-17")
    open_reading_view(page, "dday")
    expect(page.locator("#daily-result")).to_be_hidden()
    expect(page.locator("#target-date")).to_have_attribute("min", "2026-12-17")
    expect(page.locator("#target-date")).to_have_value("2026-12-17")
    assert page.evaluate("!routePositions.get('dday')?.result")


def test_integrated_cache_hit_retries_chart_and_recovers_intro(context, preview):
    base, _ = preview
    csrf = context.request.get(base + "/api/session").json()["csrf"]
    saved = context.request.put(base + "/api/profile", headers={"Origin": base, "X-CSRF-Token": csrf},
                                data={"birth_date": "1992-08-14", "timezone": "Asia/Seoul"})
    assert saved.ok
    page = context.new_page()
    page.route("**/api/chart", lambda route: route.fulfill(status=503, json={"text": "차트 계산 중 오류"}))
    with page.expect_response("**/api/chart") as failed:
        page.goto(base + "/#view-integrated")
    assert failed.value.status == 503
    expect(page.locator("#integrated-result")).to_be_visible()
    page.wait_for_function("() => !chartFlight && !cachedChart && viewCache.has('integrated')")

    open_reading_view(page, "compat")
    page.unroute("**/api/chart")
    requests = []
    page.on("request", lambda request: requests.append(urlsplit(request.url).path))
    response = context.request.get(base + "/api/chart")
    chart = response.json()
    chart["premium_intro"] = {"schema_version": 1, "rule_version": "premium-intro-v1", "status": "ready",
                              "paragraphs": ["서장 첫 문단", "서장 두 번째 문단"], "basis": "계산 근거"}
    page.route("**/api/chart", lambda route: route.fulfill(
        json=chart, headers={key: value for key, value in response.headers.items() if key.startswith("x-harujido-")}
    ))
    with page.expect_response("**/api/chart") as recovered:
        open_reading_view(page, "integrated")
    assert recovered.value.ok
    expect(page.locator("#integrated-result")).to_be_visible()
    page.locator("#premium-free-chapter summary").click()
    expect(page.locator("#premium-intro-body")).to_contain_text("서장 첫 문단")
    assert requests.count("/api/chart") == 1
    assert "/api/readings/integrated" not in requests


def test_chart_with_invalid_nested_data_is_not_retained_after_failed_draw(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    chart = context.request.get(preview[0] + "/api/chart").json()
    chart["natal_summary"] = {"headline": "요약", "lines": None}

    page.evaluate("clearReadingCache()")
    page.route("**/api/chart", lambda route: route.fulfill(json=chart))
    open_reading_view(page, "chart")
    expect(page.locator("#reading-error")).to_be_visible()
    assert page.evaluate("!cachedChart")

    page.unroute("**/api/chart")
    with page.expect_response("**/api/chart") as retried:
        open_reading_view(page, "chart")
    assert retried.value.ok
    expect(page.locator("#chart-section")).to_be_visible()
    assert page.evaluate("!!cachedChart")


def test_integrated_cache_hit_records_once_each_korean_day(context, preview):
    base, app = preview
    csrf = context.request.get(base + "/api/session").json()["csrf"]
    assert context.request.put(base + "/api/profile", headers={"Origin": base, "X-CSRF-Token": csrf},
                               data={"birth_date": "1992-08-14", "timezone": "America/Los_Angeles"}).ok
    before = datetime(2026, 12, 16, 14, 59, tzinfo=timezone.utc)
    app.config["NOW"] = before
    page = context.new_page()
    page.clock.set_fixed_time(before)
    requests = []

    def observe(request):
        if request.url.endswith("/api/events") and request.post_data_json == {
            "event": "reading_viewed", "view": "integrated",
        }:
            requests.append(request)

    page.on("request", observe)
    page.goto(base + "/#view-integrated")
    expect(page.locator("#integrated-result")).to_be_visible()
    open_reading_view(page, "compat")
    open_reading_view(page, "integrated")
    expect(page.locator("#integrated-result")).to_be_visible()
    assert len(requests) == 1

    after = before + timedelta(minutes=2)
    app.config["NOW"] = after
    page.clock.set_fixed_time(after)
    assert page.evaluate("!!getCachedView('integrated') && !!getCachedChart()")
    open_reading_view(page, "compat")
    with page.expect_response(lambda response: response.url.endswith("/api/events")
                              and response.request.post_data_json == {
        "event": "reading_viewed", "view": "integrated",
    }):
        open_reading_view(page, "integrated")
    open_reading_view(page, "compat")
    open_reading_view(page, "integrated")
    expect(page.locator("#integrated-result")).to_be_visible()
    assert len(requests) == 2


@pytest.mark.parametrize("failure", ["rate-limited", "missing-invite-tag", "missing-reading-tag"])
def test_cached_results_are_hidden_when_state_verification_fails(context, preview, failure):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    assert page.evaluate("!!getCachedChart() && !!getCachedView('today')")
    open_reading_view(page, "compat")
    page.wait_for_function("() => inviteRequest === null")
    path = "/api/readings/tomorrow" if failure == "missing-reading-tag" else "/api/compat/invite"

    def without_verification(route):
        if failure == "rate-limited":
            route.fulfill(status=429, json={"text": "잠시 후 상태를 다시 확인해 주세요."})
        else:
            result = route.fetch()
            assert result.status == 200 and result.headers["x-harujido-state"]
            route.fulfill(json=result.json(), headers={"X-Harujido-Reading-Day": result.headers["x-harujido-reading-day"]})

    page.route("**" + path, without_verification)
    open_reading_view(page, "tomorrow" if failure == "missing-reading-tag" else "today")
    expect(page.locator("#daily-result")).to_be_hidden()
    expect(page.locator("#chart-section")).to_be_hidden()
    if failure == "rate-limited":
        expect(page.locator("#reading-error")).to_have_text("잠시 후 상태를 다시 확인해 주세요.")
        assert page.evaluate("profile !== null && !!browserStateTag")
    else:
        expect(page.locator("#empty-state")).to_be_visible()
        expect(page.locator("#status")).to_contain_text("세션 상태를 확인하지 못했어요")
        assert page.evaluate("profile === null && browserStateTag === ''")
    assert page.evaluate("!viewCache.size && !cachedChart && !shareSource")


def test_cancelled_invite_get_during_profile_save_leaves_invite_ui_intact(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    held = []
    page.route("**/api/compat/invite", lambda route: held.append(route))
    with page.expect_request("**/api/compat/invite"):
        page.evaluate("() => { updateInvite('GET'); window.previousInviteSignal = inviteRequest.signal; }")
    page.route("**/api/profile", lambda route: route.fulfill(status=400, json={"text": "출생정보 확인 오류"}))
    open_birth_form(page)
    page.locator("#save-button").click()
    expect(page.locator("#form-error")).to_have_text("출생정보 확인 오류")
    assert held and page.evaluate("window.previousInviteSignal.aborted && inviteRequest === null")
    expect(page.locator("#invite-create")).to_have_text("친구와 여행 궁합 보기")
    expect(page.locator("#invite-owner-status")).to_be_empty()
    expect(page.locator("#invite-revoke")).to_be_hidden()
    assert page.evaluate("viewCache.has('today') && !!cachedChart")


def test_old_put_failure_preserves_new_sessions_readings_and_chart_flight(context, preview):
    base, _ = preview
    page = open_reading_at_top(context, preview, 390, 844, "today")
    old_put, new_chart = [], []
    page.route("**/api/profile", lambda route: old_put.append(route))
    open_birth_form(page)
    page.locator("#display-name").fill("이전저장")
    with page.expect_request("**/api/profile"):
        page.locator("#save-button").click()
    assert old_put

    page.evaluate("() => { forgetView(); invalidateBrowserState(); }")
    context.clear_cookies(name="harujido_session")
    csrf = context.request.get(base + "/api/session").json()["csrf"]
    saved = context.request.put(base + "/api/profile", headers={"Origin": base, "X-CSRF-Token": csrf},
                                data={"birth_date": "1988-08-21", "display_name": "현재프로필"})
    assert saved.ok
    page.route("**/api/chart", lambda route: new_chart.append(route))
    with page.expect_request("**/api/chart"):
        page.evaluate("bootstrap()")
    expect(page.locator("#integrated-result")).to_be_visible()
    submit_dday(page)
    page.evaluate("""() => {
      window.nextChart = chartFlight;
      window.nextTag = browserStateTag;
      const notify = notifyBrowserState;
      notifyBrowserState = () => { notify(); window.oldPutFinished = true; };
    }""")
    assert new_chart and page.evaluate("!!window.nextChart && !!routePositions.get('dday').result")
    old_put[0].abort("failed")
    page.wait_for_function("() => window.oldPutFinished")
    assert page.evaluate("""profile.display_name === '현재프로필' && browserStateTag === window.nextTag
        && viewCache.has('integrated') && !!routePositions.get('dday').result
        && chartFlight === window.nextChart && !chartFlight.controller.signal.aborted""")
    expect(page.locator("#daily-result")).to_be_visible()
    new_chart[0].continue_()


@pytest.mark.parametrize("device_day_changes", [True, False], ids=["clock-aligned", "clock-behind"])
def test_active_dday_and_server_day_reconcile_after_midnight(context, preview, device_day_changes):
    _, app = preview
    before = datetime(2026, 12, 16, 14, 59, tzinfo=timezone.utc)
    page = open_reading_at_top(context, preview, 390, 844, "today", now=before)
    open_reading_view(page, "dday")
    page.locator("#target-date").fill("2026-12-16")
    page.locator("#date-submit").click()
    expect(page.locator("#daily-result")).to_be_visible()
    assert page.evaluate("routePositions.get('dday').result && viewCache.size === 1 && !!cachedChart")

    tomorrow = before + timedelta(minutes=2)
    app.config["NOW"] = tomorrow
    if device_day_changes:
        page.clock.set_fixed_time(tomorrow)
    with page.expect_response("**/api/compat/invite") as fresh:
        open_reading_view(page, "dday")
    assert fresh.value.headers["x-harujido-reading-day"] == "2026-12-17"
    expect(page.locator("#daily-result")).to_be_hidden()
    expect(page.locator("#target-date")).to_have_value("2026-12-17")
    assert page.evaluate("""serverReadingDay === '2026-12-17' && !routePositions.get('dday')?.result
                            && !viewCache.size && !cachedChart""")


def test_server_day_remains_authoritative_when_device_clock_is_ahead(context, preview):
    base, _ = preview
    before = datetime(2026, 12, 16, 14, 59, tzinfo=timezone.utc)
    page = open_reading_at_top(context, preview, 390, 844, "today", now=before)
    page.clock.set_fixed_time(before + timedelta(minutes=2))
    page.reload()
    expect(page.locator("#daily-result")).to_be_visible()
    expect(page.locator("#reading-date")).to_have_attribute("datetime", "2026-12-16")
    assert page.evaluate("""readingDayKey() === '2026-12-17' && serverReadingDay === '2026-12-16'
                            && !getCachedView('today') && !getCachedChart()""")
    with page.expect_response(base + "/api/readings/today"):
        open_reading_view(page, "today")
    expect(page.locator("#reading-date")).to_have_attribute("datetime", "2026-12-16")
    assert page.evaluate("serverReadingDay === '2026-12-16' && !viewCache.size && !cachedChart")


def test_missing_bootstrap_state_tag_disables_client_cache(context, preview):
    def strip_session_state(route):
        response = route.fetch()
        headers = dict(response.headers)
        assert headers.pop("x-harujido-state")
        route.fulfill(response=response, headers=headers)

    context.route("**/api/session", strip_session_state)
    page = open_reading_at_top(context, preview, 390, 844, "today")
    assert page.evaluate("!browserStateTag && viewCache.size === 0 && cachedChart === null")

    for _ in range(2):
        open_reading_view(page, "compat")
        with page.expect_response("**/api/readings/today") as reading, page.expect_response("**/api/chart") as chart:
            open_reading_view(page, "today")
        assert reading.value.ok and chart.value.ok
        assert reading.value.headers["x-harujido-state"]
        expect(page.locator("#daily-result")).to_be_visible()
        assert page.evaluate("!browserStateTag && viewCache.size === 0 && cachedChart === null")


def test_daily_without_score_is_retried_on_revisit(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    page.evaluate("clearReadingCache()")

    def remove_score(route):
        response = route.fetch()
        result = response.json()
        del result["reading"]["score"]
        headers = {name: value for name, value in response.headers.items() if name.startswith("x-harujido-")}
        route.fulfill(json=result, headers=headers)

    page.route("**/api/readings/today", remove_score)
    with page.expect_response("**/api/readings/today"):
        open_reading_view(page, "today")
    expect(page.locator("#daily-result")).to_be_visible()
    assert page.evaluate("!!browserStateTag && !viewCache.has('today')")
    page.unroute("**/api/readings/today", remove_score)
    open_reading_view(page, "compat")
    with page.expect_response("**/api/readings/today") as retried:
        open_reading_view(page, "today")
    assert "score" in retried.value.json()["reading"]
    expect(page.locator("#daily-result")).to_be_visible()
    assert page.evaluate("viewCache.has('today')")


@pytest.mark.parametrize("conflict", ["same-session", "other-session", "other-session-same-input"])
def test_uncertain_profile_save_requires_same_session_and_matching_profile(context, browser, preview, conflict):
    base, _ = preview
    page = open_reading_at_top(context, preview, 390, 844, "today")
    original_csrf = page.evaluate("csrf")
    other = None if conflict == "same-session" else browser.new_context()
    conflicting_context = other or context
    replacement_csrf = other.request.get(base + "/api/session").json()["csrf"] if other else original_csrf

    def lose_reply(route):
        if conflict == "other-session-same-input":
            replacement = route.request.post_data_json
        else:
            replacement = {"birth_date": "1988-08-21", "display_name": "다른곳저장"}
        saved = conflicting_context.request.put(
            base + "/api/profile", data=replacement,
            headers={"Origin": base, "X-CSRF-Token": replacement_csrf},
        )
        assert saved.ok
        if other:
            context.add_cookies(other.cookies())
        route.abort("failed")

    try:
        page.route("**/api/profile", lose_reply)
        open_birth_form(page)
        page.locator("#display-name").fill("내가작성한별명")
        page.locator("#birth-date").fill("1994-01-20")
        with page.expect_response("**/api/session"):
            page.locator("#save-button").click()
        expect(page.locator("#form-error")).to_contain_text("다른 탭이나 세션에서 출생정보가 바뀌었어요")
        expect(page.locator("#status")).not_to_contain_text("출생정보가 저장된 것을 확인했어요")
        expect(page.locator("#display-name")).to_have_value("내가작성한별명")
        expect(page.locator("#birth-date")).to_have_value("1994-01-20")
        expect(page.locator("#reading-panel")).to_be_hidden()
        assert page.evaluate("!shareSource && !viewCache.size && !cachedChart && !routePositions.size")
    finally:
        if other:
            other.close()


@pytest.mark.parametrize("loss", ["expired", "changed"])
def test_cached_chart_independently_verifies_session_while_invite_delete_waits(context, browser, preview, loss):
    base, app = preview
    context.add_init_script("window.BroadcastChannel = undefined")
    page = open_reading_at_top(context, preview, 390, 844, "today")
    page.locator("#invite-create").click()
    expect(page.locator("#invite-revoke")).to_be_visible()
    open_reading_view(page, "compat")
    expect(page.locator("#invite-revoke")).to_be_enabled()
    held_delete, verification = [], []

    def hold_mutation_and_check(route):
        if route.request.method == "DELETE":
            held_delete.append(route)
        else:
            verification.append((route, route.fetch()))

    page.route("**/api/compat/invite", hold_mutation_and_check)
    with page.expect_request(lambda request: request.url.endswith("/api/compat/invite") and request.method == "DELETE"):
        page.locator("#invite-revoke").click()
    assert held_delete
    page.evaluate("window.inviteMutation = inviteRequest")
    if loss == "expired":
        store = app.extensions["harujido_store"]
        token = next(cookie["value"] for cookie in context.cookies() if cookie["name"] == app.config["COOKIE_NAME"])
        with store.connect() as db:
            db.execute("UPDATE web_sessions SET expires = 0 WHERE id = ?", (store.key(token),))
    else:
        other = browser.new_context()
        try:
            csrf = other.request.get(base + "/api/session").json()["csrf"]
            assert other.request.put(base + "/api/profile", data={"birth_date": "1988-08-21"},
                                     headers={"Origin": base, "X-CSRF-Token": csrf}).ok
            context.add_cookies(other.cookies())
        finally:
            other.close()
    with page.expect_request(lambda request: request.url.endswith("/api/compat/invite") and request.method == "GET"):
        open_reading_view(page, "chart")
    expect(page.locator("#chart-section")).to_be_visible()
    assert page.evaluate("inviteRequest === window.inviteMutation && !inviteRequest.signal.aborted && !!sessionVerifyRequest")
    assert page.evaluate("document.getElementById('invite-controls').disabled")
    route, response = verification[0]
    assert response.status == (401 if loss == "expired" else 200)
    route.fulfill(response=response)
    expect(page.locator("#empty-state")).to_be_visible()
    expect(page.locator("#chart-section")).to_be_hidden()
    assert page.evaluate("!profile && !browserStateTag && !cachedChart && !sessionVerifyRequest")


@pytest.mark.parametrize("edit", [None, "target-date", "scenario"], ids=["restore", "date-edited", "scenario-edited"])
def test_device_day_ahead_restores_valid_dday_after_server_confirmation(context, preview, edit):
    before = datetime(2026, 12, 16, 14, 59, tzinfo=timezone.utc)
    page = open_reading_at_top(context, preview, 390, 844, "today", now=before)
    open_reading_view(page, "dday")
    page.locator("#target-date").fill("2026-12-16")
    page.locator("#scenario").select_option("exam")
    page.locator("#date-submit").click()
    expect(page.locator("#daily-result")).to_be_visible()
    open_reading_view(page, "compat")
    page.wait_for_function("() => inviteRequest === null")
    page.clock.set_fixed_time(before + timedelta(days=1))
    verification = []
    page.route("**/api/compat/invite", lambda route: verification.append((route, route.fetch())))
    with page.expect_request("**/api/compat/invite"):
        open_reading_view(page, "dday")
    expect(page.locator("#daily-result")).to_be_hidden()
    assert page.evaluate("pendingDdayRestore && readingDayKey() === '2026-12-17'")
    route, response = verification[0]
    assert response.headers["x-harujido-reading-day"] == "2026-12-16"
    if edit is not None:
        if edit == "target-date":
            page.locator("#target-date").fill("2026-12-18")
        else:
            page.locator("#scenario").select_option("general")
        assert page.evaluate("!pendingDdayRestore && !routePositions.get('dday')?.result")
    route.fulfill(response=response)
    page.wait_for_function("() => inviteRequest === null")
    if edit is not None:
        expect(page.locator("#daily-result")).to_be_hidden()
        expect(page.locator("#target-date")).to_have_value("2026-12-18" if edit == "target-date" else "2026-12-16")
        expect(page.locator("#scenario")).to_have_value("general" if edit == "scenario" else "exam")
        return
    expect(page.locator("#daily-result")).to_be_visible()
    expect(page.locator("#reading-date")).to_have_attribute("datetime", "2026-12-16")
    expect(page.locator("#scenario")).to_have_value("exam")
    assert page.evaluate("!pendingDdayRestore && serverReadingDay === '2026-12-16'")


@pytest.mark.parametrize("pair", ["both-matched", "different-states", "chart-untagged", "reading-untagged"])
def test_untagged_bootstrap_does_not_share_pending_chart_or_mix_response_states(context, browser, preview, pair):
    base, _ = preview
    context.add_init_script("window.BroadcastChannel = undefined")
    old_chart = []

    def strip_state(route):
        response = route.fetch()
        headers = dict(response.headers)
        assert headers.pop("x-harujido-state")
        route.fulfill(response=response, headers=headers)

    def chart_transport(route):
        if not old_chart:
            old_chart.append((route, route.fetch()))
        elif pair == "different-states":
            route.fulfill(response=old_chart[0][1])
        elif pair == "chart-untagged":
            strip_state(route)
        else:
            route.continue_()

    context.route("**/api/session", strip_state)
    page = open_reading_at_top(context, preview, 390, 844, "today")
    page.route("**/api/chart", chart_transport)
    with page.expect_response("**/api/readings/integrated"):
        open_reading_view(page, "integrated")
    assert old_chart and page.evaluate("!browserStateTag && chartFlight === null")
    old_tag = old_chart[0][1].headers["x-harujido-state"]

    other = browser.new_context()
    try:
        csrf = other.request.get(base + "/api/session").json()["csrf"]
        saved = other.request.put(base + "/api/profile",
                                  data={"birth_date": "1988-08-21", "display_name": "다른세션"},
                                  headers={"Origin": base, "X-CSRF-Token": csrf})
        assert saved.ok and saved.headers["x-harujido-state"] != old_tag
        other_tag = saved.headers["x-harujido-state"]
        context.add_cookies(other.cookies())
    finally:
        other.close()
    if pair == "reading-untagged":
        page.route("**/api/readings/tomorrow", strip_state)

    page.evaluate("""() => {
      window.renderedPair = [];
      const chart = renderChart, daily = drawDaily;
      renderChart = (...args) => { renderedPair.push(responseState.get(args[0])?.tag); return chart(...args); };
      drawDaily = (...args) => { renderedPair.push(responseState.get(args[0])?.tag); return daily(...args); };
    }""")
    with page.expect_response("**/api/readings/tomorrow"), page.expect_response("**/api/chart"):
        page.evaluate("location.hash = '#view-tomorrow'")
    try:
        old_chart[0][0].fulfill(response=old_chart[0][1])
    except Error:
        pass
    if pair == "both-matched":
        expect(page.locator("#daily-result")).to_be_visible()
        assert page.evaluate("window.renderedPair") == [other_tag, other_tag]
        assert page.evaluate("!browserStateTag && chartFlight === null && !cachedChart && !viewCache.size")
    else:
        expect(page.locator("#empty-state")).to_be_visible()
        expect(page.locator("#status")).to_contain_text("다른 탭에서")
        expect(page.locator("#daily-result")).to_be_hidden()
        expect(page.locator("#chart-section")).to_be_hidden()
        assert page.evaluate("!profile && !window.renderedPair.length")


@pytest.mark.parametrize("invalid", [None, "?"], ids=["null", "invalid-glyph"])
def test_chart_with_invalid_dayun_pillar_is_never_cached(context, preview, invalid):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    source = context.request.get(preview[0] + "/api/chart")
    chart = source.json()
    chart["dayun"] = {
        "schema_version": 1, "rule_version": "dayun-display-v1", "status": "ready", "summary": [],
        "current_year": 2026, "current_index": 0,
        "cycles": [{"index": 0, "pillar": invalid, "pillar_korean": "갑자", "ten_god": "비견",
                    "stem_element": "목", "branch_element": "수", "start_year": 2021, "end_year": 2030,
                    "age_from": 25, "age_to": 34, "is_current": True}],
    }
    headers = {name: value for name, value in source.headers.items() if name.startswith("x-harujido-")}
    page.evaluate("clearReadingCache()")
    page.route("**/api/chart", lambda route: route.fulfill(json=chart, headers=headers))
    open_reading_view(page, "chart")
    expect(page.locator("#chart-section")).to_be_visible()
    expect(page.locator("#dayun-details")).to_have_attribute("hidden", "")
    assert page.evaluate("cachedChart === null")
    page.unroute("**/api/chart")
    with page.expect_response("**/api/chart") as recovered:
        open_reading_view(page, "chart")
    assert recovered.value.ok
    expect(page.locator("#dayun-details")).not_to_have_attribute("hidden", "")
    assert page.evaluate("!!cachedChart")


def test_dday_without_score_is_not_restored_from_route_memory(context, preview):
    page = open_reading_at_top(context, preview, 390, 844, "today")

    def remove_score(route):
        response = route.fetch()
        result = response.json()
        del result["reading"]["score"]
        route.fulfill(response=response, json=result)

    page.route("**/api/readings/date", remove_score)
    submit_dday(page)
    expect(page.locator("#daily-result")).to_be_visible()
    assert page.evaluate("!!browserStateTag && !routePositions.get('dday')?.result")
    open_reading_view(page, "compat")
    open_reading_view(page, "dday")
    expect(page.locator("#daily-result")).to_be_hidden()


@pytest.mark.parametrize("first", ["chart", "integrated"])
@pytest.mark.parametrize("mismatch", ["different-tags", "chart-untagged", "both-untagged"])
def test_unverified_integrated_and_intro_cannot_mix_in_either_arrival_order(context, browser, preview, first, mismatch):
    base, _ = preview
    paths = {"integrated": "/api/readings/integrated", "chart": "/api/chart"}

    def register(client, birth_date):
        csrf = client.request.get(base + "/api/session").json()["csrf"]
        assert client.request.put(base + "/api/profile", headers={"Origin": base, "X-CSRF-Token": csrf},
                                  data={"birth_date": birth_date, "birth_time": "10:30", "gender": "male"}).ok

    register(context, "1992-08-14")
    report = context.request.get(base + paths["integrated"])
    other = browser.new_context()
    try:
        if mismatch == "different-tags":
            register(other, "1988-08-21")
        chart = (other if mismatch == "different-tags" else context).request.get(base + paths["chart"])
        assert report.ok and chart.ok
        assert (report.headers["x-harujido-state"] != chart.headers["x-harujido-state"]) == (mismatch == "different-tags")

        def strip_bootstrap_tag(route):
            response = route.fetch()
            headers = dict(response.headers)
            headers.pop("x-harujido-state")
            route.fulfill(response=response, headers=headers)

        held = {}
        context.route("**/api/session", strip_bootstrap_tag)
        def hold_response(route):
            held[urlsplit(route.request.url).path] = route

        for path in paths.values():
            context.route("**" + path, hold_response)
        page = context.new_page()
        with page.expect_request("**" + paths["chart"]), page.expect_request("**" + paths["integrated"]):
            page.goto(base + "/#view-integrated")
        assert page.evaluate("!browserStateTag && chartFlight === null")
        page.evaluate("""() => {
          window.receivedParts = [];
          window.paintedParts = [];
          const record = responseState.set.bind(responseState);
          responseState.set = (result, state) => {
            if (result.kind === "integrated" || result.pillars) {
              window.receivedParts.push(result.kind === "integrated" ? "integrated" : "chart");
            }
            return record(result, state);
          };
          const integrated = drawIntegrated, intro = drawPremiumIntro;
          drawIntegrated = (...args) => { window.paintedParts.push("integrated"); return integrated(...args); };
          drawPremiumIntro = chart => {
            if (chart) window.paintedParts.push("chart");
            return intro(chart);
          };
        }""")

        def release(kind):
            response = chart if kind == "chart" else report
            headers = dict(response.headers)
            if mismatch == "both-untagged" or (mismatch == "chart-untagged" and kind == "chart"):
                headers.pop("x-harujido-state")
            held[paths[kind]].fulfill(response=response, headers=headers)

        release(first)
        page.wait_for_function("kind => window.receivedParts[0] === kind", arg=first)
        assert page.evaluate("window.paintedParts") == []
        expect(page.locator("#integrated-result")).to_be_hidden()
        release("chart" if first == "integrated" else "integrated")
        expect(page.locator("#empty-state")).to_be_visible()
        expect(page.locator("#status")).to_have_text(
            "다른 탭에서 출생정보나 세션이 바뀌었어요. 새로고침해 현재 정보를 확인해 주세요."
        )
        assert page.evaluate("window.receivedParts.length === 2 && !window.paintedParts.length && !profile && !viewCache.size && !cachedChart")
        expect(page.locator("#integrated-result")).to_be_hidden()
        expect(page.locator("#premium-free-chapter")).to_be_hidden()
    finally:
        other.close()


@pytest.mark.parametrize("view,path,result", [
    ("chart", "/api/chart", "#chart-section"),
    ("integrated", "/api/readings/integrated", "#integrated-result"),
])
def test_untagged_calculation_is_not_cached_with_a_verified_session(context, preview, view, path, result):
    page = open_reading_at_top(context, preview, 390, 844, "today")
    original_tag = page.evaluate("browserStateTag")
    assert original_tag
    page.evaluate("clearReadingCache()")

    def strip_state(route):
        response = route.fetch()
        headers = dict(response.headers)
        assert headers.pop("x-harujido-state") == original_tag
        route.fulfill(response=response, headers=headers)

    page.route("**" + path, strip_state)
    if view == "integrated":
        # Exercise storing the report on its own when its optional chart fails.
        page.route("**/api/chart", lambda route: route.fulfill(status=503, json={"text": "차트 계산 중 오류"}))
    with page.expect_response("**" + path) as untagged:
        open_reading_view(page, view)
    assert untagged.value.ok and "x-harujido-state" not in untagged.value.headers
    expect(page.locator(result)).to_be_visible()
    assert page.evaluate("browserStateTag") == original_tag
    assert page.evaluate("cachedChart === null && viewCache.size === 0")

    page.unroute("**" + path, strip_state)
    if view == "integrated":
        page.unroute("**/api/chart")
    open_reading_view(page, "compat")
    with page.expect_response("**" + path) as verified:
        open_reading_view(page, view)
    assert verified.value.headers["x-harujido-state"] == original_tag
    expect(page.locator(result)).to_be_visible()
    assert page.evaluate("view => view === 'chart' ? !!getCachedChart() : !!getCachedView(view)", view)


@pytest.mark.parametrize("birth_date", ["2025-05-17", "1901-05-17"], ids=["before-first", "after-last"])
def test_chart_outside_dayun_cycles_is_reused_in_browser(context, preview, birth_date):
    base, app = preview
    app.config["NOW"] = datetime(2026, 10, 28, 1, tzinfo=timezone.utc)
    csrf = context.request.get(base + "/api/session").json()["csrf"]
    assert context.request.put(base + "/api/profile", headers={"Origin": base, "X-CSRF-Token": csrf},
                               data={"birth_date": birth_date, "birth_time": "12:30", "gender": "male"}).ok
    page = context.new_page()
    page.clock.set_fixed_time(app.config["NOW"])
    requests = []
    page.on("request", lambda request: requests.append(request.url) if request.url.endswith("/api/chart") else None)
    page.goto(base + "/#view-chart")
    expect(page.locator("#chart-section")).to_be_visible()
    assert page.evaluate("getCachedChart()?.dayun?.current_index === null && getCachedChart().dayun.cycles.length === 0")
    expect(page.locator("#dayun-summary-label")).to_have_text("표시 구간 밖")
    open_reading_view(page, "compat")
    open_reading_view(page, "chart")
    expect(page.locator("#chart-section")).to_be_visible()
    assert len(requests) == 1
