"""Exercise /yut on a temporary loopback app."""
import argparse
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_harujido_web_first_screen_budget import BUDGET_BYTES
from check_harujido_web_font_budget_browser import preview
from check_harujido_web_product_samples_browser import check_text_contrast

VIEW = "yut_v1"
LINK = "http://localhost/yut?ref=share"
# Bytes whose low bit is 1 land flat side up. Each row is one throw of four sticks.
RIGGED = """rows => { crypto.getRandomValues = array => { array.set(rows.shift()); return array; }; }"""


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
        # Measure settled colors, not a button halfway through its transition.
        page.evaluate("Promise.all(document.getAnimations().map(a => a.finished.catch(() => {})))")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
        check_text_contrast(page)
        page.screenshot(path=out / f"{width}-{scheme}-{label}.png", animations="disabled", full_page=True)

    page.goto(base + "/yut?c=friend&x=PRIVATE", wait_until="networkidle")
    assert not apis and not context.cookies() and page.url == base + "/yut"
    total = page.evaluate("""() => [...performance.getEntriesByType('navigation'),
      ...performance.getEntriesByType('resource')].reduce((sum, row) => sum + row.transferSize, 0)""")
    assert 0 < total <= BUDGET_BYTES, total
    throw, slots, title = page.locator("#yut-throw"), page.locator("[data-throw]"), page.locator("#lot-title")
    box = throw.bounding_box()
    if width >= 390:
        assert box["y"] + box["height"] <= page.viewport_size["height"], box
    capture("landing")

    def play(*flat_counts):
        page.evaluate(RIGGED, [[int(i < n) for i in range(4)] for n in flat_counts])
        for _ in flat_counts:
            throw.click()

    # 도, 개, 걸 is lot 123. Nothing but the campaign marker leaves the page.
    play(1)
    expect(slots).to_have_text(["도", "–", "–"])
    expect(page.locator(".stick.is-flat")).to_have_count(1)
    expect(page.locator("#yut-status")).to_contain_text("첫 번째 던진 윷은 도예요.")
    expect(throw).to_have_text("두 번째 윷 던지기")
    expect(page.locator("#yut-result")).to_be_hidden()
    play(2, 3)
    expect(slots).to_have_text(["도", "개", "걸"])
    expect(page.locator("#yut-status")).to_have_text("세 번째 던진 윷은 걸이에요.")
    expect(title).to_have_text("나방이 등불에 달려들어요.")
    expect(title).to_be_focused()
    expect(page.locator("#lot-text")).to_have_text("飛蛾撲燈")
    expect(page.locator("#lot-variant")).to_be_hidden()
    expect(page.locator("#card-save")).to_be_enabled()
    for control in page.locator(".card-actions button:visible, .lot-source a:visible, .result-next a").all():
        assert control.bounding_box()["height"] >= 44
    capture("result")
    with page.expect_download() as download:
        page.locator("#card-save").click()
    card = out / f"{width}-{scheme}-card.png"
    download.value.save_as(card)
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

    # 윷 and 모 share one lot. A repeat clears the last result first.
    play(4, 0, 1)
    expect(slots).to_have_text(["윷", "모", "도"])
    expect(title).to_have_text("생긴 일이 아득해요.")
    play(1, 0)
    expect(page.locator("#yut-result")).to_be_hidden()
    play(4)
    expect(title).to_have_text("가난한 이가 보배를 얻어요.")
    expect(page.locator("#lot-variant")).to_contain_text("貧者得寶")
    expect(page.locator("#card-share")).to_be_visible()
    page.locator("#card-share").click()
    expect(page.locator("#card-status")).to_have_text("공유 화면에 카드를 전달했어요.")
    payload = page.evaluate("shared")
    assert payload[0]["files"] == [["harujido-yut.png", "image/png"]] and LINK in payload[0]["text"]
    assert "보배" not in str(payload)
    page.wait_for_load_state("networkidle")
    assert events.count({"event": "share_requested", "view": VIEW}) == 3
    assert events.count({"event": "channel_visit", "view": "friend"}) == 1 and len(events) == 4
    assert set(apis) == {"/api/session", "/api/events"}
    assert page.evaluate("[localStorage.length, sessionStorage.length]") == [0, 0] and page.url == base + "/yut"

    page.locator(".yut-book summary").click()
    expect(page.locator("tr.is-drawn")).to_have_attribute("data-lot", "144")
    capture("book")
    fonts = page.evaluate("""() => performance.getEntriesByType('resource')
        .map(r => r.name.split('/').pop()).filter(name => name.endsWith('.woff2'))""")
    assert sorted(set(fonts)) == ["harujido-yut.woff2", "pretendard-core.woff2"], fonts

    events.clear()
    page.goto(base + "/yut?ref=share", wait_until="networkidle")
    assert events == [{"event": "shared_link_visit", "view": VIEW}] and page.url == base + "/yut"
    assert not errors, errors
    print(f"PASS {width} {scheme}: throws, lots, card, share ({total:,} B first visit)")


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
        # Without JavaScript the table still answers a throw of real sticks.
        with browser.new_context(java_script_enabled=False) as context:
            page = context.new_page()
            page.goto(base + "/yut")
            page.locator(".yut-book summary").click()
            expect(page.locator('[data-lot="111"]')).to_contain_text("兒見慈母")
        browser.close()


if __name__ == "__main__":
    main()
