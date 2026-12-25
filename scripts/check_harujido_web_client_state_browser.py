"""Local-only browser regressions for session readiness and client state."""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from harujido_web_browser_forms import open_birth_form, open_daily_result, open_delete_dialog, open_reading_view, open_special_form
from playwright.sync_api import Error, expect, sync_playwright


def discard_routes(routes):
    for route in routes:
        try:
            route.abort()
        except Error:
            pass


# Stage trace for every share-card open: font loads, preview draw, PNG encoding and
# status changes, each tagged with the share generation and a performance.now() stamp.
SHARE_TRACE = """(() => {
  const trace = window.cardTrace = [];
  const dialogOpen = () => !!document.getElementById('share-dialog')?.open;
  const generation = () => typeof shareVersion === 'number' ? shareVersion : null;
  const record = (stage, version = generation()) => {
    trace.push([version, Math.round(performance.now()), stage]);
    if (trace.length > 200) trace.shift();
  };
  const load = FontFaceSet.prototype.load;
  FontFaceSet.prototype.load = function (font, ...args) {
    if (!dialogOpen()) return load.call(this, font, ...args);
    const version = generation();
    record('font ' + font, version);
    const result = load.call(this, font, ...args);
    result.then(() => record('font loaded ' + font, version),
                error => record('font failed ' + font + ': ' + error?.message, version));
    return result;
  };
  const draw = CanvasRenderingContext2D.prototype.drawImage;
  CanvasRenderingContext2D.prototype.drawImage = function (...args) {
    if (this.canvas.id !== 'share-canvas') return draw.apply(this, args);
    record('draw');
    try { const result = draw.apply(this, args); record('drawn'); return result; }
    catch (error) { record('draw threw: ' + error?.message); throw error; }
  };
  const encode = HTMLCanvasElement.prototype.toBlob;
  HTMLCanvasElement.prototype.toBlob = function (callback, ...args) {
    if (!dialogOpen()) return encode.call(this, callback, ...args);
    const version = generation();
    record('toBlob', version);
    return encode.call(this, blob => { record(blob ? 'PNG ' + blob.size : 'PNG null', version); callback(blob); }, ...args);
  };
  document.addEventListener('DOMContentLoaded', () => {
    const status = document.getElementById('share-status'), dialog = document.getElementById('share-dialog');
    if (!status || !dialog) return;
    new MutationObserver(() => record('status ' + (dialog.open ? '' : '(closed) ') + status.textContent))
      .observe(status, {childList: true, characterData: true, subtree: true});
    dialog.addEventListener('close', () => record('close event'));
  });
})()"""


def share_diagnostics(page):
    try:
        return page.evaluate("""() => ({
          open: $('share-dialog').open, generation: shareVersion, status: $('share-status').textContent,
          canvasHidden: $('share-canvas').hidden, canvasWidth: $('share-canvas').width,
          downloadDisabled: $('download-share').disabled, nativeHidden: $('native-share').hidden,
          shareFile: shareFile && {name: shareFile.name, size: shareFile.size},
          fonts: document.fonts.status, now: Math.round(performance.now()),
          trace: (window.cardTrace || []).slice(-40)
        })""")
    except Error as error:
        return {"unavailable": str(error)}


def share_failure(page, label, error):
    state = share_diagnostics(page)
    print(json.dumps({"share_failure": label, "error": str(error).splitlines()[0][:300], "state": state},
                     ensure_ascii=False), file=sys.stderr, flush=True)
    return AssertionError(f"[{label}] {error}\nshare stage trace: {json.dumps(state, ensure_ascii=False)}")


def expect_share_card_rendered(page, label="share card"):
    # The app replaces the loading text with either its success message or the render error.
    try:
        status = page.wait_for_function("""() => {
          const status = document.getElementById('share-status').textContent;
          return status === '카드를 만들고 있습니다…' ? false : {status};
        }""", timeout=15000).json_value()["status"]
        assert status == "미리보기를 확인한 뒤 나눠 보세요.", f"Share card render failed: {status!r}"
        expect(page.locator("#download-share")).to_be_enabled()
        expect(page.locator("#share-canvas")).to_be_visible()
        assert page.evaluate("shareFile instanceof File && shareFile.size > 0"), "ready card without a PNG file"
    except (AssertionError, Error) as error:
        raise share_failure(page, label, error) from error


def check_share_render_paths(page):
    """Fault-inject each share-card stage; every case must end in one consistent state."""
    launch, close, status = page.locator("#open-share"), page.locator("#close-share"), page.locator("#share-status")
    loading = "카드를 만들고 있습니다…"

    failures = []

    def guarded(label, steps):
        # Run every case even after a failure so one run reports each broken stage.
        try:
            steps()
        except (AssertionError, Error) as error:
            failures.append(str(error) if "share stage trace" in str(error) else str(share_failure(page, label, error)))
        finally:
            page.evaluate("""async () => {
              delete document.fonts.load; delete navigator.share; delete navigator.canShare;
              delete $('share-canvas').getContext('2d').drawImage; delete window.releaseOld;
              const dialog = $('share-dialog');
              if (dialog.open) {
                const closed = new Promise(resolve => dialog.addEventListener('close', resolve, {once:true}));
                dialog.close(); await closed;
              }
            }""")

    def expect_failure(message):
        # The drawing case encodes a PNG first. A busy browser may hold it for 5.7 s, so wait as long as for a ready card.
        expect(status).to_have_text(message, timeout=15000)
        expect(page.locator("#share-canvas")).to_be_hidden()
        expect(page.locator("#download-share")).to_be_disabled()
        expect(page.locator("#native-share")).to_be_hidden()
        assert page.evaluate("shareFile === null"), f"failed card kept a PNG file: {message}"
        close.click()

    hold_font = """() => {
      document.fonts.load = function (...args) {
        delete this.load;
        return new Promise((resolve, reject) => {
          window.releaseFont = fail => fail ? reject(new Error('font-probe')) : resolve(this.load(...args));
        });
      };
    }"""

    def delayed_font():
        page.evaluate(hold_font)
        launch.click()
        expect(status).to_have_text(loading)
        expect(page.locator("#share-canvas")).to_be_hidden()
        expect(page.locator("#download-share")).to_be_disabled()
        # Cross the old 5 s visibility budget while the success oracle is waiting.
        page.evaluate("() => { setTimeout(() => window.releaseFont(false), 5500); }")
        expect_share_card_rendered(page, "delayed font 5.5s")
        close.click()

    def rejected_font():
        page.evaluate(hold_font)
        launch.click()
        expect(status).to_have_text(loading)
        page.evaluate("() => window.releaseFont(true)")
        expect_failure("font-probe")

    def stale_png(fail):
        page.evaluate("""() => {
          const proto = HTMLCanvasElement.prototype, encode = proto.toBlob;
          proto.toBlob = function (callback, ...args) {
            proto.toBlob = encode;
            encode.call(this, blob => { window.releaseOld = fail => callback(fail ? null : blob); }, ...args);
          };
        }""")
        launch.click()
        page.wait_for_function("() => typeof window.releaseOld === 'function'")
        expect(status).to_have_text(loading)
        page.evaluate("""() => {
          window.closedOnce = new Promise(resolve =>
            $('share-dialog').addEventListener('close', resolve, {once:true}));
          $('close-share').click();
          $('open-share').click();
        }""")
        page.evaluate("async () => { await window.closedOnce; }")
        expect_share_card_rendered(page, f"reopen before stale {'null' if fail else 'PNG'}")
        page.evaluate("""fail => {
          window.newFile = shareFile;
          window.releaseOld(fail);
          delete window.releaseOld;
        }""", fail)
        expect_share_card_rendered(page, f"after stale {'null' if fail else 'PNG'}")
        assert page.evaluate("shareFile === window.newFile && shareFile.size > 0"), "stale encode replaced the file"
        close.click()

    def null_blob():
        page.evaluate("""() => {
          const proto = HTMLCanvasElement.prototype, encode = proto.toBlob;
          proto.toBlob = callback => { proto.toBlob = encode; callback(null); };
        }""")
        launch.click()
        expect_failure("이미지를 만들지 못했습니다. 다시 시도해 주세요.")

    def draw_throws():
        page.evaluate("""() => {
          const ctx = $('share-canvas').getContext('2d');
          ctx.drawImage = () => { delete ctx.drawImage; throw new Error('preview-probe'); };
        }""")
        launch.click()
        expect_failure("preview-probe")

    def can_share_throws():
        page.evaluate("""() => {
          Object.defineProperties(navigator, {
            share: {configurable:true, value:async () => {}},
            canShare: {configurable:true, value:() => { throw new Error('native-probe'); }}
          });
        }""")
        launch.click()
        expect_share_card_rendered(page, "canShare throws")
        expect(page.locator("#native-share")).to_be_hidden()
        assert page.evaluate("$('share-dialog').dataset.nativeShare") == "false"
        close.click()

    def error_after_close():
        # close() queues its event; a rejection settling first must not rewrite the closed dialog.
        page.evaluate(hold_font)
        launch.click()
        expect(status).to_have_text(loading)
        page.evaluate("""async () => {
          const closed = new Promise(resolve => $('share-dialog').addEventListener('close', resolve, {once:true}));
          $('share-dialog').close();
          window.releaseFont(true);
          await closed;
          await new Promise(resolve => setTimeout(resolve, 50));
        }""")
        assert not page.evaluate("$('share-dialog').open")
        closed_status = page.evaluate("$('share-status').textContent")
        assert closed_status == loading, f"closed dialog status rewritten to {closed_status!r}"
        assert page.evaluate("shareFile === null")
        launch.click()
        expect_share_card_rendered(page, "reopen after closed-dialog error")
        close.click()

    for label, steps in (("delayed font 5.5s", delayed_font), ("font reject", rejected_font),
                         ("reopen stale PNG", lambda: stale_png(False)),
                         ("reopen stale null", lambda: stale_png(True)),
                         ("toBlob null", null_blob), ("drawImage throws", draw_throws),
                         ("canShare throws", can_share_throws), ("closed-dialog error", error_after_close)):
        guarded(label, steps)
    assert not failures, f"{len(failures)} share-card stage case(s) failed:\n" + "\n".join(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8782")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = args.url.rstrip("/")
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    args.output.mkdir(parents=True, exist_ok=True)
    passed, errors, external = [], [], []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 844})
        context.add_init_script(SHARE_TRACE)

        def only_local(route):
            if urlsplit(route.request.url).netloc == origin.netloc:
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        context.route("**/*", only_local)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        profile_puts = []
        page.on("request", lambda request: profile_puts.append(request)
                if urlsplit(request.url).path == "/api/profile" and request.method == "PUT" else None)

        def fill_form(name):
            open_birth_form(page)
            page.locator("#display-name").fill(name)
            page.locator("#birth-date").fill("1990-05-17")
            page.locator("#unknown-time").uncheck()
            page.locator("#birth-time").fill("12:30")
            page.locator("#birth-zone").select_option("한국 시간")
            page.locator("#gender").select_option("male")

        held = []
        page.route("**/api/session", lambda route: held.append(route))
        page.goto(base)
        fill_form("새세션대기")
        expect(page.locator("#save-button")).to_be_disabled()
        page.locator("#save-button").evaluate("node => node.click()")
        page.locator("#display-name").press("Enter")
        page.wait_for_timeout(150)
        assert len(profile_puts) == 0
        assert len(held) == 1
        held.pop().continue_()
        page.unroute("**/api/session")
        page.locator("#save-button").click()
        open_daily_result(page)
        expect(page.locator("#reading-title")).to_have_text("새세션대기님의 하루")
        assert len(profile_puts) == 1
        passed.append("fresh cookie: delayed session permits no PUT; one click after ready saves exactly once")

        page.route("**/api/session", lambda route: held.append(route))
        page.reload()
        expect(page.locator("#save-button")).to_be_disabled()
        fill_form("기존세션대기")
        page.locator("#display-name").press("Enter")
        page.locator("#birth-form").evaluate("node => node.requestSubmit()")
        page.wait_for_timeout(150)
        assert len(profile_puts) == 1
        assert len(held) == 1
        held.pop().continue_()
        page.unroute("**/api/session")
        expect(page.locator("#profile-choice")).to_be_visible()
        assert len(profile_puts) == 1
        page.locator("#replace-profile").click()
        expect(page.locator("#profile-card")).to_be_hidden()
        open_daily_result(page)
        expect(page.locator("#reading-title")).to_have_text("기존세션대기님의 하루")
        assert len(profile_puts) == 2
        passed.append("existing cookie: a guarded submit waits for bootstrap and saves exactly once")

        retry = browser.new_context(viewport={"width": 390, "height": 844})
        retry.add_init_script(SHARE_TRACE)
        retry.route("**/*", only_local)
        retry_page = retry.new_page()
        retry_page.on("pageerror", lambda error: errors.append(str(error)))
        retry_puts = []
        retry_sessions = []
        retry_page.on("request", lambda request: retry_puts.append(request)
                      if urlsplit(request.url).path == "/api/profile" and request.method == "PUT" else None)

        def fail_first_session(route):
            retry_sessions.append(route.request)
            if len(retry_sessions) == 1:
                retry_held.append(route)
            else:
                route.continue_()

        retry_held = []
        retry_page.route("**/api/session", fail_first_session)
        retry_page.goto(base)
        open_birth_form(retry_page)
        retry_page.locator("#display-name").fill("세션재시도")
        retry_page.locator("#birth-date").fill("1990-05-17")
        retry_page.locator("#display-name").press("Enter")
        retry_page.locator("#birth-form").evaluate("node => node.requestSubmit()")
        expect(retry_page.locator("#save-button")).to_be_disabled()
        assert len(retry_held) == 1
        retry_held.pop().fulfill(status=503, json={"ok": False, "text": "가상 세션 실패"})
        expect(retry_page.locator("#form-error")).to_be_visible()
        expect(retry_page.locator("#save-button")).to_be_enabled()
        assert len(retry_puts) == 0
        retry_page.locator("#save-button").click()
        open_daily_result(retry_page)
        expect(retry_page.locator("#reading-title")).to_have_text("세션재시도님의 하루")
        assert len(retry_sessions) == 2
        assert len(retry_puts) == 1
        passed.append("failed session leaves a working same-form retry; second session and first PUT succeed without reload")
        check_share_render_paths(retry_page)
        passed.append("share card: delayed/rejected font, stale reopen PNG/null, toBlob null, drawImage and "
                      "canShare exceptions and a closed-dialog error each end in one consistent state")
        retry.close()

        page.route("**/api/session", lambda route: held.append(route))
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        expect(page.locator("#save-button")).to_be_disabled()
        fill_form("삭제후재초기화")
        page.locator("#display-name").press("Enter")
        page.wait_for_timeout(150)
        assert len(profile_puts) == 2
        assert len(held) == 1
        held.pop().continue_()
        page.unroute("**/api/session")
        page.locator("#save-button").click()
        open_daily_result(page)
        expect(page.locator("#reading-title")).to_have_text("삭제후재초기화님의 하루")
        assert len(profile_puts) == 3
        passed.append("post-delete session reinitialization blocks early PUT and accepts one fresh registration")

        observations = {"invalid_save_statuses": [], "successful_save_statuses": []}
        page.locator("#open-share").click()
        expect_share_card_rendered(page)
        page.locator("#close-share").click()
        open_birth_form(page)
        page.locator("#birth-zone").select_option("custom")
        page.locator("#birth-zone-custom").fill("Not/A_Real_Zone")
        with page.expect_response(lambda response: urlsplit(response.url).path == "/api/profile"
                                  and response.request.method == "PUT") as invalid_daily:
            page.locator("#save-button").click()
        assert invalid_daily.value.status == 400
        observations["invalid_save_statuses"].append(invalid_daily.value.status)
        expect(page.locator("#birth-zone-error")).to_be_visible()
        expect(page.locator("#daily-result")).to_be_visible()
        expect(page.locator("#save-button")).to_be_enabled()
        assert page.evaluate("shareSource !== null")
        page.locator("#open-share").click()
        expect(page.locator("#share-dialog")).to_be_visible()
        expect_share_card_rendered(page)
        page.evaluate("window.failedSaveSource = shareSource")
        page.locator("#close-share").click()
        passed.append("real PUT 400 preserves the visible daily result and its working share card")

        fill_form("성공재저장")
        with page.expect_response(lambda response: urlsplit(response.url).path == "/api/profile"
                                  and response.request.method == "PUT") as saved_daily:
            page.locator("#save-button").click()
        assert saved_daily.value.status == 200
        observations["successful_save_statuses"].append(saved_daily.value.status)
        open_daily_result(page)
        expect(page.locator("#reading-title")).to_have_text("성공재저장님의 하루")
        assert page.evaluate("shareSource !== window.failedSaveSource && shareFile === null && !document.getElementById('share-dialog').open")
        passed.append("successful profile replacement invalidates the previous share source and file")

        page.set_viewport_size({"width": 1280, "height": 960})
        with page.expect_response("**/api/kline") as month_response:
            open_reading_view(page, "month")
        candles = month_response.value.json()["candles"]
        page.reload()
        expect(page.locator("#kline-chart svg")).to_be_visible(timeout=15000)
        labels = page.locator("#month-days li").all_text_contents()
        assert len(labels) == len(candles)
        for candle, label in zip(candles, labels):
            delta = candle["close"] - candle["open"]
            direction = "▲ 상승" if delta > .5 else "▼ 하락" if delta < -.5 else "● 보합"
            display_close = int(candle["close"] + 0.5)
            assert label == f"{candle['date']} · 일간 지수 {display_close}점 · {direction}"
        for index in (0, len(labels) // 2, len(labels) - 1):
            page.locator('#kline-chart rect[cursor="pointer"]').nth(index).click()
            expect(page.locator("#month-day")).to_have_text(labels[index])
        assert urlsplit(page.url).fragment == "view-month"
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        passed.append("reload restores month, all day labels match candles and bar taps reveal exact values")
        expect(page.locator("#kline-chart svg")).to_be_visible(timeout=15000)
        page.wait_for_function("""() => {
          const svg = document.querySelector('#kline-chart svg');
          return Math.abs(svg.viewBox.baseVal.width - svg.getBoundingClientRect().width) < 1;
        }""")
        open_birth_form(page)
        page.locator("#birth-zone").select_option("custom")
        page.locator("#birth-zone-custom").fill("Not/A_Real_Zone")
        with page.expect_response(lambda response: urlsplit(response.url).path == "/api/profile"
                                  and response.request.method == "PUT") as invalid_month:
            page.locator("#save-button").click()
        assert invalid_month.value.status == 400
        observations["invalid_save_statuses"].append(invalid_month.value.status)
        expect(page.locator("#birth-zone-error")).to_be_visible()
        expect(page.locator("#month-result")).to_be_visible()
        assert page.evaluate("monthResizeObserver !== null")
        page.set_viewport_size({"width": 320, "height": 844})
        page.wait_for_function("""() => {
          const svg = document.querySelector('#kline-chart svg');
          return Math.abs(svg.viewBox.baseVal.width - svg.getBoundingClientRect().width) < 1;
        }""")
        font_sizes = page.locator("#kline-chart text").evaluate_all("""nodes => nodes.map(el => {
          const matrix = el.getScreenCTM();
          return parseFloat(getComputedStyle(el).fontSize) * Math.hypot(matrix.a, matrix.b);
        })""")
        assert font_sizes and min(font_sizes) >= 12 - .01
        observations["month_resize"] = {"from": 1280, "to": 320,
                                       "minimum_text_css_px": min(font_sizes),
                                       "observer_alive": page.evaluate("monthResizeObserver !== null")}
        passed.append("real PUT 400 keeps the month observer alive; 1280-to-320 resize retains at least 12px text")

        fill_form("월간복구")
        with page.expect_response(lambda response: urlsplit(response.url).path == "/api/profile"
                                  and response.request.method == "PUT") as saved_month:
            page.locator("#save-button").click()
        assert saved_month.value.status == 200
        observations["successful_save_statuses"].append(saved_month.value.status)
        open_daily_result(page)
        expect(page.locator("#month-result")).to_be_hidden()
        assert page.evaluate("monthResizeObserver === null")
        # A second tab's non-sensitive view marker must also disappear on deletion.
        sibling = context.new_page()
        sibling.goto(base + "/#view-compat")
        open_special_form(sibling, "compat")
        expect(sibling.locator("#partner-date")).to_be_visible()
        expect(sibling.locator("#partner-date")).to_have_value("")
        open_reading_view(page, "tomorrow")
        expect(page.locator("#daily-result")).to_be_visible(timeout=15000)
        page.evaluate("window.beforeDeleteSource = shareSource")
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        assert page.evaluate("profile === null && shareSource === null && shareFile === null && !document.getElementById('share-dialog').open")
        expect(page.locator("#daily-result")).to_be_hidden()
        expect(page.locator("#pillars")).to_have_text("")
        expect(sibling.locator("#empty-state")).to_be_visible()
        assert not urlsplit(sibling.url).fragment and not urlsplit(page.url).fragment
        sibling.close()
        passed.append("successful deletion discards chart, share, profile and both tabs' view markers")

        stalled_session = []
        page.route("**/api/session", lambda route: stalled_session.append(route))
        page.reload()
        fill_form("세션시간복구")
        expect(page.locator("#save-button")).to_be_disabled()
        expect(page.locator("#form-error")).to_contain_text("응답이 지연", timeout=20000)
        expect(page.locator("#save-button")).to_be_enabled()
        discard_routes(stalled_session)
        page.unroute("**/api/session")
        page.locator("#save-button").click()
        open_daily_result(page)
        expect(page.locator("#reading-title")).to_have_text("세션시간복구님의 하루")
        passed.append("stalled session times out, re-enables the form and retries without reload")

        stalled_reading = []
        open_reading_view(page, "month")
        expect(page.locator("#month-result")).to_be_visible()
        expect(page).to_have_url(base + "/#view-month")
        page.reload()
        expect(page.locator("#month-result")).to_be_visible()
        page.route("**/api/readings/today", lambda route: stalled_reading.append(route))
        open_reading_view(page, "today")
        expect(page.locator("#reading-error")).to_contain_text("응답이 지연", timeout=20000)
        expect(page.locator('[data-view="today"]')).to_be_enabled()
        discard_routes(stalled_reading)
        page.unroute("**/api/readings/today")
        page.route("**/api/readings/today", lambda route: route.fulfill(status=503, json={"text": "잠시 후 다시 시도해 주세요."}))
        with page.expect_response("**/api/readings/today") as failed:
            open_reading_view(page, "today")
        assert failed.value.status == 503
        expect(page.locator("#reading-error")).to_have_text("잠시 후 다시 시도해 주세요.")
        page.unroute("**/api/readings/today")
        with page.expect_response("**/api/readings/today") as retried:
            open_reading_view(page, "today")
        assert retried.value.ok
        expect(page.locator("#daily-result")).to_be_visible(timeout=15000)
        expect(page.locator("#reading-error")).to_be_hidden()
        passed.append("Today reports a timeout and HTTP 503, then retries the active tab without leaving it")

        stalled_put = []
        def hold_profile_put(route):
            if route.request.method == "PUT":
                stalled_put.append(route)
            else:
                route.continue_()
        page.route("**/api/profile", hold_profile_put)
        open_birth_form(page)
        page.locator("#display-name").fill("저장시간초과")
        page.locator("#save-button").click()
        expect(page.locator("#form-error")).to_contain_text("응답이 지연", timeout=20000)
        expect(page.locator("#save-button")).to_be_enabled()
        expect(page.locator("#reading-title")).to_have_text("세션시간복구님의 하루")
        expect(page.locator("#display-name")).to_have_value("저장시간초과")
        assert page.evaluate("shareSource !== null && viewCache.size === 0 && cachedChart === null")
        discard_routes(stalled_put)
        page.unroute("**/api/profile", hold_profile_put)
        page.locator("#display-name").fill("저장시간복구")
        page.locator("#save-button").click()
        open_daily_result(page)
        expect(page.locator("#reading-title")).to_have_text("저장시간복구님의 하루")
        passed.append("stalled profile PUT times out without destroying old results and a later save succeeds")

        failed_share_events = []
        held_share_events = []
        page.on("requestfailed", lambda request: failed_share_events.append(request)
                if urlsplit(request.url).path == "/api/events" and request.post_data_json == {"event":"share_card_opened", "view":"today"} else None)
        def hold_share_event(route):
            if route.request.post_data_json == {"event":"share_card_opened", "view":"today"}:
                held_share_events.append(route)
            else:
                route.continue_()
        page.route("**/api/events", hold_share_event)
        page.locator("#open-share").click()
        expect_share_card_rendered(page)
        for _ in range(500):
            if failed_share_events:
                break
            page.wait_for_timeout(20)
        assert len(failed_share_events) == 1
        discard_routes(held_share_events)
        page.unroute("**/api/events", hold_share_event)
        page.locator("#close-share").click()
        observations["timed_out_share_events"] = len(failed_share_events)
        passed.append("stalled telemetry times out without blocking or invalidating the share card")

        late_save = []
        def hold_completed_put(route):
            if route.request.method == "PUT":
                late_save.append((route, route.fetch()))
            else:
                route.continue_()
        page.route("**/api/profile", hold_completed_put)
        open_birth_form(page)
        page.locator("#display-name").fill("삭제전늦은저장")
        page.locator("#save-button").click()
        for _ in range(250):
            if late_save:
                break
            page.wait_for_timeout(20)
        assert len(late_save) == 1
        # The mobile menu stays hidden throughout an edit. Desktop exposes the
        # profile actions alongside the form, including during a pending save.
        page.set_viewport_size({"width": 1280, "height": 900})
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        try:
            late_save[0][0].fulfill(response=late_save[0][1])
        except Error:
            pass
        page.unroute("**/api/profile", hold_completed_put)
        assert page.evaluate("profile === null && shareSource === null && document.getElementById('display-name').value === ''")
        passed.append("deletion cancels an in-flight save and a late completed PUT cannot restore personal state")

        fill_form("기존프로필")
        page.locator("#save-button").click()
        open_daily_result(page)
        open_special_form(page, "dday")
        page.locator("#date-submit").click()
        expect(page.locator("#daily-result")).to_be_visible()
        open_reading_view(page, "today")
        expect(page.locator("#reading-title")).to_have_text("기존프로필님의 하루")
        expect(page.locator("#daily-result")).to_be_visible()
        assert page.evaluate("viewCache.has('today') && cachedChart && routePositions.get('dday').result")
        previous_tag = page.evaluate("browserStateTag")
        page.evaluate("window.oldShareSource = shareSource")
        committed = []

        def drop_completed_put(route):
            result = route.fetch()
            assert result.status == 200 and result.json()["profile"]["display_name"] == "새프로필"
            committed.append(result.headers["x-harujido-state"])
            route.abort("failed")

        page.route("**/api/profile", drop_completed_put)
        open_birth_form(page)
        page.locator("#display-name").fill("새프로필")
        with page.expect_response("**/api/session") as synchronized:
            page.locator("#save-button").click()
        assert synchronized.value.headers["x-harujido-state"] == committed[0] != previous_tag
        assert synchronized.value.json()["profile"]["display_name"] == "새프로필"
        expect(page.locator("#status")).to_have_text("출생정보가 저장된 것을 확인했어요.")
        expect(page.locator("#profile-card")).to_be_hidden()
        expect(page.locator("#display-name")).to_have_value("새프로필")
        expect(page.locator("#reading-title")).to_have_text("새프로필님의 하루")
        expect(page.locator("#daily-result")).to_be_visible()
        assert page.evaluate("shareSource !== window.oldShareSource && !routePositions.get('dday')?.result")
        page.unroute("**/api/profile", drop_completed_put)
        passed.append("a committed PUT with a lost reply revalidates the session and replaces the old rendered profile")

        submitted = {
            "birth_calendar": "lunar", "birth_leap_month": True, "birth_date": "2023-02-01",
            "birth_time": "10:30", "timezone": "한국 시간", "display_name": " 가상 별명 ",
            "gender": "", "use_true_solar_time": True, "solar_longitude": 126.5,
            "birthplace_text": " 가상 지역 ", "latitude": 37, "longitude": 127,
        }
        saved = {**submitted, "birth_date": "2023-03-22", "birth_date_input": submitted["birth_date"],
                 "timezone": "Asia/Seoul", "display_name": "가상 별명", "gender": "unknown",
                 "birthplace_text": "가상 지역"}
        assert page.evaluate("([submitted, saved]) => submittedProfileMatches(submitted, saved)", [submitted, saved])
        for key, value in {"solar_longitude": 127, "birth_leap_month": False, "birth_date_input": "2023-02-02"}.items():
            assert not page.evaluate("([submitted, saved]) => submittedProfileMatches(submitted, saved)",
                                     [submitted, {**saved, key: value}])
        passed.append("profile reconciliation compares normalized lunar input and exact location and solar settings")

        page.route("**/api/profile", lambda route: route.abort("failed"))
        page.route("**/api/session", lambda route: route.abort("failed"))
        open_birth_form(page)
        page.locator("#display-name").fill("오프라인입력")
        page.locator("#save-button").click()
        expect(page.locator("#form-error")).to_contain_text("연결이 잠시 끊겼")
        expect(page.locator("#profile-card")).to_be_visible()
        expect(page.locator("#display-name")).to_have_value("오프라인입력")
        expect(page.locator("#daily-result")).to_be_hidden()
        assert page.evaluate("!viewCache.size && !cachedChart && !shareSource")
        passed.append("a failed session check hides the unverified reading and keeps the edit form intact")

        assert not errors and not external, {"page_errors": errors, "external_requests": external}
        context.close()
        browser.close()

    result = {"passed": passed, "observations": observations, "page_errors": errors, "external_requests": external,
              "scope": "local Chromium, temporary preview store and synthetic profiles"}
    (args.output / "client-state-browser-result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
