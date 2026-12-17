"""Exercise /2027 on a temporary loopback app. Use only fictional input."""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from check_harujido_web_first_screen_budget import BUDGET_BYTES
from check_harujido_web_font_budget_browser import preview
from check_harujido_web_product_samples_browser import check_text_contrast

REPORT = "new_year_2027_v1"
OPEN = {"event": "product_sample_viewed", "view": REPORT}
INTEREST = {"event": "product_sample_interest", "view": REPORT}
KEYWORD = "/api/2027/keyword"


def check(context, base, out, width, scheme):
    page = context.new_page()
    errors, events, apis = [], [], []
    page.on("pageerror", lambda _: errors.append("page error"))

    def local(route):
        request = route.request
        if not request.url.startswith(base + "/"):
            errors.append("external request")
            return route.abort()
        if request.url.startswith(base + "/api/"):
            path = request.url.removeprefix(base)
            apis.append(path)
            if path == "/api/events":
                events.append(request.post_data_json)
        return route.continue_()

    context.route("**/*", local)

    def capture(label):
        page.evaluate("() => document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
        check_text_contrast(page)
        page.screenshot(path=out / f"{width}-{scheme}-{label}.png", animations="disabled", scale="css")

    channel = width == 390
    page.goto(base + "/2027" + ("?c=friend" if channel else "?c=friend&c=x"), wait_until="networkidle")
    assert not apis and not context.cookies() and page.url == base + "/2027"
    total, images = page.evaluate("""() => {
      const rows = [...performance.getEntriesByType('navigation'), ...performance.getEntriesByType('resource')];
      return [rows.reduce((sum, row) => sum + row.transferSize, 0), rows.filter(r => r.name.includes('/page-')).length];
    }""")
    assert images == 0, (total, images)
    if page.context.browser.browser_type.name == "chromium":
        assert 0 < total <= BUDGET_BYTES, total
    # Read timing entries before Playwright installs its clock, which stubs performance.
    page.clock.set_fixed_time("2026-10-28T01:00:00Z")
    expect(page.locator(".book-caption strong")).to_have_text("14,900원")
    expect(page.locator(".book-caption strong")).to_be_in_viewport(ratio=1)
    capture("landing")

    field, submit = page.locator("#keyword-date"), page.locator("#keyword-submit")
    if width == 390:
        field.fill("20020230")
        submit.click()
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(page.locator("#keyword-result")).to_be_hidden()
        field.fill("20020914")
        with page.expect_response("**" + KEYWORD) as response:
            field.press("Enter")
        assert response.value.request.post_data_json == {"birth_date": "2002-09-14"}
        expect(page.locator("#keyword-value")).to_have_text(response.value.json()["keyword"])
        expect(page.locator("#keyword-result")).to_be_focused()
        sentence = page.locator("#keyword-question")
        expect(sentence).to_have_text("2027년 4월 5일부터 5월 5일까지는 한동안 덮어 둔 작업을 다시 펼쳐 볼 때예요.")
        expect(page.locator(".keyword-basis summary")).to_have_text("키워드와 시기를 고른 근거")
        page.locator(".keyword-basis summary").click()
        for text in ("식신", "육합", "청명부터 입하 전날까지"):
            expect(page.locator("#keyword-basis")).to_contain_text(text)
        capture("keyword")
        field.fill("19920308")
        expect(page.locator("#keyword-result")).to_be_hidden()
        page.route("**" + KEYWORD, lambda r: r.fulfill(status=503, json={"ok": False}), times=1)
        submit.click()
        expect(page.locator("#keyword-error")).to_contain_text("다시")
        expect(page.locator("#keyword-value")).to_be_empty()
        expect(sentence).to_be_empty()
        expect(page.locator("#keyword-basis")).to_be_empty()
        submit.click()
        expect(page.locator("#keyword-value")).to_have_text("기회 고르기")
        expect(sentence).to_contain_text("2027년 6월 6일부터 7월 6일까지")
        assert KEYWORD in apis and "/api/profile" not in apis

    opener = page.locator(".book-open")
    adult = page.locator("[data-sample-adult]")
    interest = page.locator("[data-sample-interest]")
    opener.press("Enter")
    expect(page.locator(".year-preview > summary")).to_be_focused()
    expect(page.locator("[data-sample-status]")).to_contain_text("조회를 기록했어요")
    assert events == ([{"event": "channel_visit", "view": "friend"}] if channel else []) + [OPEN], events
    expect(interest).to_be_disabled()
    page.locator(".year-preview > summary").press("Enter")
    expect(opener).to_be_focused()
    opener.press("Enter")
    expect(page.locator(".year-preview > summary")).to_be_focused()
    assert events.count(OPEN) == 1
    for n in (1, 2, 9):
        page.locator(f'label[for="pick-{n}"]').click()
        visible = page.locator(".print-sheet:visible")
        expect(visible).to_have_id(f"sheet-{n}")
        # WebKit may replace a lazy placeholder while img.decode() is pending.
        expect(visible.locator("img")).to_have_js_property("naturalWidth", 1488)
        expect(visible.locator("img")).to_have_js_property("naturalHeight", 2105)
        page.locator(".year-preview").evaluate("el => el.scrollIntoView()")
        capture(f"page-{n}")
    page.locator("#sheet-9 summary").click()
    expect(page.locator(".month-table tbody tr")).to_have_count(12)
    page.locator("#sheet-9 .transcript").evaluate("el => el.scrollIntoView()")
    capture("text")
    page.locator("#sheet-9 summary").click()
    adult.check()
    expect(interest).to_be_enabled()
    page.locator(".year-offer").evaluate("el => el.scrollIntoView()")
    capture("offer")
    interest.press("Space")
    expect(interest).to_have_attribute("data-confirmed", "true")
    interest.evaluate("el => el.click()")
    expect(interest).to_be_disabled()
    assert events.count(INTEREST) == 1
    page.reload()
    opener.click()
    expect(interest).to_have_attribute("data-confirmed", "true")
    expect(field).to_be_empty()
    assert events.count(INTEREST) == 1
    page.locator("#sp-delete-button").click()
    page.locator("#sp-delete-confirm").click()
    expect(page.locator("#sp-delete-status")).to_contain_text("삭제했어요")
    expect(interest).to_be_disabled()
    assert not context.cookies() and not errors
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    size = f"{total} B" if total else "size unavailable"
    print(f"PASS {width} {scheme}: {size}, 3 PDF sheets, 1 interest, restore and delete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable-path", type=Path, help="Local Playwright browser executable")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with (preview() as base, sync_playwright() as pw,
          getattr(pw, args.browser).launch(executable_path=args.executable_path) as browser):
        for width, height in ((390, 844), (1280, 900), (320, 640)):
            for scheme in ("light", "dark"):
                with browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                         is_mobile=width < 800, has_touch=width < 800, reduced_motion="reduce",
                                         timezone_id="Asia/Seoul", locale="ko-KR", service_workers="block") as context:
                    check(context, base, args.output, width, scheme)


if __name__ == "__main__":
    main()
