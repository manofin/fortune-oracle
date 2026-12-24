"""Exercise /sundial on a temporary loopback app. Use only fictional input."""
import argparse
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_harujido_web_first_screen_budget import BUDGET_BYTES
from check_harujido_web_font_budget_browser import preview
from check_harujido_web_product_samples_browser import check_text_contrast

VIEW = "sundial_v1"
LINK = "http://localhost/sundial?ref=share"
PRIVATE = ("19920308", "1992-03-08", "09:15", "08:31", "서울", "병진", "정사", "126.98")


def fill(page, date="19920308", hour="9", minute="15", city="서울"):
    page.locator("#sundial-date").fill(date)
    page.locator("#sundial-hour").fill(hour)
    page.locator("#sundial-minute").fill(minute)
    page.locator("#sundial-city").select_option(city)


def check(context, base, out, width, scheme):
    page = context.new_page()
    errors, events, apis = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def local(route):
        request = route.request
        if not request.url.startswith(base + "/"):
            errors.append("external request")
            return route.abort()
        if request.url.startswith(base + "/api/"):
            apis.append(request.url.removeprefix(base))
            if request.url == base + "/api/events":
                events.append(request.post_data_json)
        return route.continue_()

    context.route("**/*", local)

    def capture(label):
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
        check_text_contrast(page)
        page.screenshot(path=out / f"{width}-{scheme}-{label}.png", animations="disabled", full_page=True)

    # A plain visit starts no session. Its address keeps no marker or private query.
    page.goto(base + "/sundial?c=friend&birth=PRIVATE", wait_until="networkidle")
    assert not apis and not context.cookies() and page.url == base + "/sundial"
    total = page.evaluate("""() => [...performance.getEntriesByType('navigation'),
      ...performance.getEntriesByType('resource')].reduce((sum, row) => sum + row.transferSize, 0)""")
    assert 0 < total <= BUDGET_BYTES, total
    expect(page.locator("#sundial-result")).to_be_hidden()
    capture("landing")

    # Each missing field names itself; nothing is calculated.
    submit, problem = page.locator("#sundial-submit"), page.locator("#sundial-error")
    submit.click()
    expect(problem).to_contain_text("생년월일")
    expect(page.locator("#sundial-date")).to_be_focused()
    page.locator("#sundial-date").fill("19920308")
    page.locator("#sundial-hour").fill("25")
    submit.click()
    expect(problem).to_contain_text("0~23")
    fill(page, city="")
    submit.click()
    expect(problem).to_contain_text("도시를 골라")
    expect(page.locator("#sundial-city")).to_be_focused()
    assert not apis

    fill(page)
    submit.click()
    title = page.locator("#result-title")
    expect(title).to_have_text("해시계로는 용의 시간, 진시예요")
    expect(title).to_be_focused()
    expect(page.locator("#result-rows")).to_contain_text("병진")
    expect(page.locator("#result-edge")).to_be_hidden()
    expect(page.locator("#card-save")).to_be_enabled()
    expect(page.locator("#card-share")).to_be_hidden()
    expect(page.locator("[data-hour].is-sun")).to_have_attribute("data-hour", "진")
    for control in page.locator(".card-actions button:visible").all():
        assert control.bounding_box()["height"] >= 44
    page.locator(".result-basis summary").click()
    capture("result")

    label = page.locator("#sundial-card").get_attribute("aria-label")
    assert "용의 시간" in label and "사시" in label and not any(value in label for value in PRIVATE)
    with page.expect_download() as download:
        page.locator("#card-save").click()
    card = out / f"{width}-{scheme}-card.png"
    download.value.save_as(card)
    assert download.value.suggested_filename == "harujido-sundial.png"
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

    # A birth just inside a double hour gets a warning; an unchanged hour gets its own wording.
    fill(page, hour="9", minute="44")
    expect(page.locator("#sundial-result")).to_be_hidden()
    submit.click()
    expect(page.locator("#result-edge")).to_be_visible()
    fill(page, hour="10", minute="30")
    submit.click()
    expect(title).to_have_text("해시계로도 뱀의 시간, 사시예요")
    expect(page.locator("#card-share")).to_be_enabled()
    page.locator("#card-share").click()
    expect(page.locator("#card-status")).to_have_text("공유 화면에 카드를 전달했어요.")
    payload = page.evaluate("shared")
    assert payload[0]["files"] == [["harujido-sundial.png", "image/png"]] and LINK in payload[0]["text"]
    assert not any(value in str(payload) for value in (*PRIVATE, "사시", "진시"))
    page.wait_for_load_state("networkidle")
    assert events.count({"event": "share_requested", "view": VIEW}) == 3
    assert {"event": "channel_visit", "view": "friend"} in events and len(events) == 4
    assert page.evaluate("[localStorage.length, sessionStorage.length]") == [0, 0]
    assert page.url == base + "/sundial"

    # Failures keep the input and allow another try.
    page.route("**/api/sundial", lambda route: route.fulfill(status=503, json={"ok": False}))
    submit.click()
    expect(problem).to_contain_text("잠시 후 다시")
    expect(page.locator("#sundial-date")).to_have_value("19920308")
    page.unroute("**/api/sundial")
    # Another tab deleted or replaced this browser's session.
    context.clear_cookies()
    submit.click()
    expect(problem).to_contain_text("다시 눌러")
    submit.click()
    expect(title).to_be_visible()

    # Deleting information in another tab clears this result too.
    other = context.new_page()
    other.goto(base + "/privacy")
    other.evaluate("() => { const c = new BroadcastChannel('harujido-browser-state'); c.postMessage('profile-invalidated'); }")
    expect(page.locator("#sundial-result")).to_be_hidden()

    events.clear()
    page.goto(base + "/sundial?ref=share", wait_until="networkidle")
    assert events == [{"event": "shared_link_visit", "view": VIEW}] and page.url == base + "/sundial"
    assert not errors, errors
    print(f"PASS {width} {scheme}: input, clocks, card, share, recovery ({total:,} B first visit)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with preview() as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width, height, scheme in ((320, 640, "dark"), (390, 844, "light"), (1280, 900, "light")):
            with browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                     accept_downloads=True) as context:
                check(context, base, args.output, width, scheme)
        browser.close()


if __name__ == "__main__":
    main()
