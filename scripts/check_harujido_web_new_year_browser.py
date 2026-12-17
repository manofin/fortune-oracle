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
        expect(submit).to_be_disabled()
        field.press("Enter")
        assert not apis
        expect(page.locator("#keyword-date-preview")).to_contain_text("달력에 있는 날짜")
        expect(field).to_have_attribute("aria-invalid", "true")
        expect(page.locator("#keyword-result")).to_be_hidden()
        capture("invalid-date")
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
    feedback_toggle = page.locator("[data-feedback-toggle]")
    feedback_panel = page.locator("[data-feedback-panel]")
    expect(feedback_toggle).to_be_enabled()
    expect(feedback_panel).to_be_hidden()
    page.locator(".year-offer").evaluate("el => el.scrollIntoView()")
    capture("offer")
    interest.press("Space")
    expect(interest).to_have_attribute("data-confirmed", "true")
    expect(feedback_toggle).to_be_disabled()
    expect(feedback_toggle).not_to_be_checked()
    expect(feedback_panel).to_be_hidden()
    interest.evaluate("el => el.click()")
    expect(interest).to_be_disabled()
    assert events.count(INTEREST) == 1
    page.reload()
    opener.click()
    expect(interest).to_have_attribute("data-confirmed", "true")
    expect(feedback_toggle).to_be_disabled()
    expect(field).to_be_empty()
    assert events.count(INTEREST) == 1
    page.locator("#sp-delete-button").click()
    page.locator("#sp-delete-confirm").click()
    expect(page.locator("#sp-delete-status")).to_contain_text("삭제했어요")
    expect(interest).to_be_disabled()
    expect(feedback_toggle).to_be_disabled()
    assert not context.cookies() and not errors
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    size = f"{total} B" if total else "size unavailable"
    print(f"PASS {width} {scheme}: {size}, 3 PDF sheets, 1 interest, restore and delete")


def check_feedback_flow(browser, base, out, width, height, scheme):
    with browser.new_context(viewport={"width": width, "height": height},
                             color_scheme=scheme, is_mobile=width < 800, has_touch=width < 800,
                             reduced_motion="reduce", timezone_id="Asia/Seoul", locale="ko-KR",
                             service_workers="block") as context:
        page = context.new_page()
        errors, feedbacks = [], []
        page.on("pageerror", lambda _: errors.append("page error"))

        def local(route):
            request = route.request
            if not request.url.startswith(base + "/"):
                errors.append("external request")
                return route.abort()
            if request.url == base + "/api/feedback":
                feedbacks.append(request.post_data_json)
            return route.continue_()

        context.route("**/*", local)

        def capture(label):
            page.evaluate("() => document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, label)
            check_text_contrast(page)
            page.screenshot(path=out / f"{width}-{scheme}-{label}.png", animations="disabled", scale="css")

        # The preview server uses this fixed KST day for daily receipts.
        page.clock.set_fixed_time("2026-10-28T01:00:00Z")
        page.goto(base + "/2027", wait_until="networkidle")
        opener = page.locator(".book-open")
        adult = page.locator("[data-sample-adult]")
        interest = page.locator("[data-sample-interest]")
        toggle = page.locator("[data-feedback-toggle]")
        panel = page.locator("[data-feedback-panel]")
        textarea = page.locator("#feedback-text")
        count = page.locator("#feedback-count")
        submit = page.locator("#feedback-form button")
        status = page.locator("[data-sample-status]")
        error_box = page.locator("#feedback-error")

        expect(toggle).to_be_disabled()
        opener.click()
        expect(page.locator("[data-sample-status]")).to_contain_text("조회를 기록했어요")
        # Feedback is available without confirming age or saving a profile.
        expect(adult).not_to_be_checked()
        expect(interest).to_be_disabled()
        expect(toggle).to_be_enabled()
        expect(panel).to_be_hidden()
        page.locator(".year-offer").evaluate("el => el.scrollIntoView()")
        capture("feedback-collapsed")

        # Keyboard operation keeps the checkbox available for collapsing the form.
        toggle.press("Space")
        expect(panel).to_be_visible()
        expect(toggle).to_be_focused()
        expect(page.locator("#feedback-form label")).to_have_text(
            "어떤 점이 바뀌면 관심이 생길까요? (가격, 내용, 분량 등) 이름·연락처는 적지 말아 주세요."
        )
        expect(count).to_have_text("0 / 500자")
        expect(submit).to_be_disabled()
        toggle.press("Space")
        expect(panel).to_be_hidden()
        adult.check()
        expect(interest).to_be_enabled()
        toggle.check()
        expect(interest).to_be_disabled()
        toggle.uncheck()
        expect(interest).to_be_enabled()
        adult.uncheck()
        toggle.check()
        expect(panel).to_be_visible()
        expect(adult).not_to_be_checked()

        # Blank input, including fillers and isolated variation selectors.
        for empty in ("   \n  ", "\u200b", "\u3164", "\ufe0f", "\u2800"):
            textarea.fill(empty)
            expect(submit).to_be_disabled()
        textarea.fill("👩‍💻")
        expect(submit).to_be_enabled()

        # Count code points, including non-BMP emoji. Never silently truncate a paste.
        textarea.fill("가" * 499 + "🌱")
        expect(count).to_have_text("500 / 500자")
        expect(submit).to_be_enabled()
        textarea.fill("가" * 500 + "🌱")
        expect(count).to_have_text("501 / 500자")
        expect(count).to_have_attribute("data-over", "true")
        expect(error_box).to_contain_text("500자 이내")
        expect(submit).to_be_disabled()
        expect(textarea).to_have_attribute("aria-invalid", "true")
        assert not feedbacks

        # Valid text enables submit without adult check
        sample_feedback = "가격이 조금 부담돼요. 분량이나 구성 예시를 더 보고 싶어요."
        textarea.fill(sample_feedback)
        expect(count).to_have_text(f"{len(sample_feedback)} / 500자")
        expect(error_box).to_be_empty()
        expect(submit).to_be_enabled()
        page.locator(".year-offer").evaluate("el => el.scrollIntoView()")
        capture("feedback-expanded")
        if width == 390 and scheme == "light":
            for code, fragment in ((429, "요청이 많아요"), (503, "다시 보내 주세요")):
                page.route("**/api/feedback", lambda route: route.fulfill(
                    status=code, json={"ok": False, "text": "untrusted message"}), times=1)
                submit.click()
                expect(error_box).to_contain_text(fragment)
                expect(error_box).not_to_contain_text("untrusted")
                expect(textarea).to_have_value(sample_feedback)
                expect(submit).to_be_enabled()
                expect(panel).to_be_visible()
        submit.click()
        expect(status).to_have_text("의견 고마워요")
        expect(panel).to_be_hidden()
        expect(toggle).to_be_disabled()
        expect(toggle).to_be_checked()
        expect(adult).not_to_be_checked()
        expect(interest).to_be_disabled()
        expect(textarea).to_have_value("")
        expect(status).to_be_focused()
        assert feedbacks == [{"campaign": REPORT, "text": sample_feedback}]
        page.locator(".year-offer").evaluate("el => el.scrollIntoView()")
        capture("feedback-submitted")

        # Reload restores feedback state and keeps interest disabled
        page.reload(wait_until="networkidle")
        opener.click()
        expect(status).to_contain_text("의견 고마워요")
        expect(toggle).to_be_disabled()
        expect(toggle).to_be_checked()
        expect(interest).to_be_disabled()
        expect(textarea).to_have_value("")
        assert len(feedbacks) == 1
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        page.locator("#sp-delete-button").click()
        page.locator("#sp-delete-confirm").click()
        expect(page.locator("#sp-delete-status")).to_contain_text("삭제했어요")
        expect(toggle).not_to_be_checked()
        expect(status).not_to_contain_text("의견 고마워요")
        assert not context.cookies()
        assert not errors
        print(f"PASS {width} {scheme}: feedback toggle, validation, submit, mutual exclusion, and reload restore")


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
                check_feedback_flow(browser, base, args.output, width, height, scheme)


if __name__ == "__main__":
    main()
