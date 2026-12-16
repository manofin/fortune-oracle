"""Chromium checks for the reading dock and More sheet on an isolated loopback app."""

from collections import Counter
from datetime import date, datetime, timedelta, timezone
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

from playwright.sync_api import expect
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
          window.followingCaller = fetchChart().then(result => result.computed);
          caller.abort();
        }""")
    assert page.evaluate("window.abortedCaller") == "AbortError"
    page.wait_for_function("chartFlight && !chartFlight.controller.signal.aborted")
    assert len(held) == 1
    held[0].continue_()
    assert page.evaluate("window.followingCaller") is True
    assert page.evaluate("getCachedChart()?.computed") is True
    assert len(held) == 1
