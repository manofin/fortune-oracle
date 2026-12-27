"""Exercise /stars on a temporary loopback app. Use only fictional input."""
import argparse
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_harujido_web_first_screen_budget import BUDGET_BYTES
from check_harujido_web_font_budget_browser import preview
from check_harujido_web_product_samples_browser import check_text_contrast

VIEW = "stars_v1"
LINK = "http://localhost/stars?ref=share"
PRIVATE = ("19920308", "1992-03-08", "2월 5일", "畢", "필(", "흔들리지")


def check(context, base, out, width, scheme):
    page = context.new_page()
    errors, events, apis, sent = [], [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)

    def local(route):
        request = route.request
        if not request.url.startswith(base + "/"):
            errors.append("external request")
            return route.abort()
        sent.append(request.url + (request.post_data or ""))
        if request.url.startswith(base + "/api/"):
            apis.append(request.url.removeprefix(base))
            if request.url == base + "/api/events":
                events.append(request.post_data_json)
        return route.continue_()

    context.route("**/*", local)

    def capture(label):
        page.evaluate("document.fonts.ready")
        # Measure settled colors, not a button halfway through its transition.
        page.evaluate("Promise.all(document.getAnimations().map(a => a.finished.catch(() => {})))")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
        check_text_contrast(page)
        page.screenshot(path=out / f"{width}-{scheme}-{label}.png", animations="disabled", full_page=True)

    page.goto(base + "/stars?c=friend&birth=PRIVATE", wait_until="networkidle")
    assert not apis and not context.cookies() and page.url == base + "/stars"
    total = page.evaluate("""() => [...performance.getEntriesByType('navigation'),
      ...performance.getEntriesByType('resource')].reduce((sum, row) => sum + row.transferSize, 0)""")
    assert 0 < total <= BUDGET_BYTES, total
    date, leap, submit = page.locator("#star-date"), page.locator("#star-leap"), page.locator("#star-submit")
    problem, name, result = page.locator("#star-error"), page.locator("#result-name"), page.locator("#star-result")
    box = submit.bounding_box()
    if width >= 390:
        assert box["y"] + box["height"] <= page.viewport_size["height"], box
    expect(leap).to_be_hidden()
    capture("landing")

    def calendar(value):
        page.locator(f"input[name=calendar][value={value}]").check()

    # Bad input names its reason and shows no result.
    submit.click()
    expect(problem).to_contain_text("숫자 8자리")
    expect(date).to_be_focused()
    date.fill("19000130")
    submit.click()
    expect(problem).to_contain_text("1900년 1월 31일부터")
    date.fill("19920231")
    expect(page.locator("#star-date-preview")).to_contain_text("양력 달력에 있는 날짜")
    expect(submit).to_be_disabled()
    calendar("lunar")
    date.fill("19880515")
    leap.check()
    expect(page.locator("#star-date-preview")).to_contain_text("윤달이 없어요")
    expect(submit).to_be_disabled()
    expect(result).to_be_hidden()

    # A solar birthday shows its lunar date first. This one is the sutra's own example, 2/5.
    calendar("solar")
    date.fill("19920308")
    expect(leap).to_be_hidden()
    expect(page.locator("#star-lunar")).to_have_text("음력 1992년 2월 5일로 찾아요")
    submit.click()
    expect(name).to_have_text("필(畢) 별자리")
    expect(page.locator("#result-title")).to_be_focused()
    expect(page.locator("#result-reading dt")).to_have_text(["기질", "강점", "유의점"])
    expect(page.locator("#result-method")).to_contain_text("거기서 10일을 거꾸로 세면 필(畢)예요.")
    expect(page.locator("#result-leap")).to_be_hidden()
    expect(page.locator("#result-sky circle")).to_have_count(8)
    expect(page.locator(".is-mine")).to_have_attribute("data-cell", "畢")
    expect(page.locator("#card-save")).to_be_enabled()
    for control in page.locator(".card-actions button:visible, .calendar-choice label, .star-result summary, .result-next a").all():
        assert control.bounding_box()["height"] >= 44
    for summary in page.locator(".star-result summary").all():
        summary.click()
    capture("result")
    with page.expect_download() as download:
        page.locator("#card-save").click()
    card = out / f"{width}-{scheme}-card.png"
    download.value.save_as(card)
    assert download.value.suggested_filename == "harujido-stars.png"
    with Image.open(card) as image:
        assert image.size == (1080, 1350) and image.format == "PNG" and not image.getexif() and not image.text

    # The OS share sheet and clipboard are test doubles.
    page.evaluate("""() => { window.shared = []; window.copied = [];
      Object.defineProperties(navigator, {
        share: {configurable: true, value: async data => { shared.push({...data, files: data.files.map(f => [f.name, f.type])}); }},
        canShare: {configurable: true, value: () => true},
        clipboard: {configurable: true, value: {writeText: async text => { copied.push(text); }}}}); }""")
    page.locator("#card-link").click()
    expect(page.locator("#card-status")).to_have_text("링크를 복사했어요.")
    assert page.evaluate("copied") == [LINK]

    # A copy that fails late must not speak for the next result.
    page.evaluate("() => { navigator.clipboard.writeText = () => new Promise((_, reject) => { window.failCopy = reject; }); }")
    page.locator("#card-link").click()
    date.fill("19920309")
    submit.click()
    expect(name).to_have_text("자(觜) 별자리")
    page.evaluate("failCopy(new Error('late'))")
    page.evaluate("new Promise(resolve => setTimeout(resolve, 50))")
    expect(page.locator("#card-url")).to_be_hidden()
    expect(page.locator("#card-status")).to_have_text("")

    # A leap month follows the same month number and says so. Editing hides the old result.
    calendar("lunar")
    expect(result).to_be_hidden()
    date.fill("19870622")
    leap.check()
    expect(page.locator("#star-date-preview")).to_contain_text("양력 1987년 8월 16일로 계산해요")
    submit.click()
    leap_name = name.text_content()
    expect(page.locator("#result-leap")).to_contain_text("하루지도가 정한 기준")
    leap.uncheck()
    expect(result).to_be_hidden()
    submit.click()
    expect(name).to_have_text(leap_name)
    expect(page.locator("#result-leap")).to_be_hidden()

    # Simplified drawings and the unread shape are disclosed under the figure.
    for day, shown, note in (("19870615", "여(女)", "비워 두었어요"), ("19871215", "성(星)", "여섯을 그린 간략한"),
                             ("19870115", "익(翼)", "열둘을 그린 간략한")):
        date.fill(day)
        submit.click()
        expect(name).to_have_text(f"{shown} 별자리")
        expect(page.locator("#result-shape")).to_contain_text(note)
        expect(page.locator("#result-method")).to_contain_text("그 별자리 그대로예요.")
    capture("simplified")
    expect(page.locator("#card-share")).to_be_visible()
    page.locator("#card-share").click()
    expect(page.locator("#card-status")).to_have_text("공유 화면에 카드를 전달했어요.")
    payload = page.evaluate("shared")
    assert payload[0]["files"] == [["harujido-stars.png", "image/png"]] and LINK in payload[0]["text"]
    assert "익" not in str(payload) and "翼" not in str(payload)
    page.wait_for_load_state("networkidle")
    assert events.count({"event": "share_requested", "view": VIEW}) == 4
    assert events.count({"event": "channel_visit", "view": "friend"}) == 1 and len(events) == 5
    assert set(apis) == {"/api/session", "/api/events"}
    assert not any(value in row for value in PRIVATE for row in sent)
    assert page.evaluate("[localStorage.length, sessionStorage.length]") == [0, 0] and page.url == base + "/stars"

    page.locator(".star-book summary").click()
    expect(page.locator("[data-star]:visible")).to_have_count(27)
    capture("book")
    fonts = page.evaluate("""() => performance.getEntriesByType('resource')
        .map(r => r.name.split('/').pop()).filter(name => name.endsWith('.woff2'))""")
    assert sorted(set(fonts)) == ["harujido-stars.woff2", "pretendard-core.woff2"], fonts

    # Deleting information in another tab clears the birthday typed here.
    other = context.new_page()
    other.goto(base + "/privacy")
    other.evaluate("() => { const c = new BroadcastChannel('harujido-browser-state'); c.postMessage('profile-invalidated'); }")
    expect(result).to_be_hidden()
    expect(page.locator(".ring-title")).to_have_text("스물일곱 별자리")
    expect(page.locator(".ring-note")).to_have_text("보름을 기준으로 하루에 하나씩")
    expect(date).to_have_value("")

    # A session reply that arrives after the deletion must not bring the old token back.
    tokens = []
    page.route("**/api/events", lambda route: (tokens.append(route.request.headers["x-csrf-token"]), route.fulfill(status=202, json={"ok": True})))
    replies = iter(("a" * 64, "b" * 64))
    held = []
    page.route("**/api/session", lambda route: held.append(route))
    date.fill("19920308")
    submit.click()
    for index in range(2):
        with page.expect_request("**/api/session"):
            page.locator("#card-link").click()
        page.wait_for_timeout(50)
        if not index:
            other.evaluate("() => { const c = new BroadcastChannel('harujido-browser-state'); c.postMessage('profile-invalidated'); }")
            expect(result).to_be_hidden()
        with page.expect_response("**/api/events"):
            held.pop().fulfill(json={"csrf": next(replies)})
        if not index:
            date.fill("19920308")
            submit.click()
    assert tokens == ["a" * 64, "b" * 64], "the revoked token was reused"
    page.unroute("**/api/events")
    page.unroute("**/api/session")

    # Midnight in Korea allows one more birthday but keeps the result on screen.
    late = context.new_page()
    late.clock.install(time="2027-02-20T14:59:00Z")
    late.goto(base + "/stars", wait_until="networkidle")
    late.locator("#star-date").fill("19920308")
    late.locator("#star-submit").click()
    late.clock.run_for(120_000)
    expect(late.locator("#result-name")).to_have_text("필(畢) 별자리")
    late.locator("#star-date").fill("20270221")
    expect(late.locator("#star-lunar")).to_have_text("음력 2027년 1월 15일로 찾아요")
    late.close()

    events.clear()
    page.goto(base + "/stars?ref=share", wait_until="networkidle")
    assert events == [{"event": "shared_link_visit", "view": VIEW}] and page.url == base + "/stars"
    assert not errors, errors
    print(f"PASS {width} {scheme}: input, mansions, leap month, card, share ({total:,} B first visit)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with preview(STARS_ENABLED=True) as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width, height, scheme in ((320, 640, "dark"), (390, 844, "light"), (1280, 900, "light")):
            with browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                     accept_downloads=True) as context:
                check(context, base, args.output, width, scheme)
        # Without JavaScript every reading is still available.
        with browser.new_context(java_script_enabled=False) as context:
            page = context.new_page()
            page.goto(base + "/stars")
            page.locator(".star-book summary").click()
            expect(page.locator('[data-star="室"]')).to_contain_text("먼저 내딛는 발")
        browser.close()


if __name__ == "__main__":
    main()
