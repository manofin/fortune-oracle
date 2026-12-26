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
SHARE = {"event": "share_requested", "view": REPORT}
ARRIVAL = {"event": "shared_link_visit", "view": REPORT}
PUBLIC_LINK = "https://harujido.kr/2027?ref=share"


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
    fonts = page.evaluate("""() => document.fonts.ready.then(() => performance.getEntriesByType('resource')
        .map(r => r.name.split('/').pop()).filter(name => name.endsWith('.woff2')).sort())""")
    assert set(fonts) == {"harujido-new-year.woff2", "pretendard-core.woff2", "pretendard-report.woff2"}, fonts
    if page.context.browser.browser_type.name == "chromium":
        assert 0 < total <= BUDGET_BYTES, total
    # Read timing entries before Playwright installs its clock, which stubs performance.
    page.clock.set_fixed_time("2026-10-28T01:00:00Z")
    expect(page.locator(".book-caption strong")).to_have_text("14,900원")
    expect(page.locator(".book-caption strong")).to_be_in_viewport(ratio=1)
    capture("landing")
    question = page.locator(".year-question")
    expect(question.locator("h2")).to_have_text("챗GPT에 사주를 물어보는 것과 무엇이 다른가요?")
    question.scroll_into_view_if_needed()
    capture("question")
    page.evaluate("window.scrollTo(0, 0)")
    comparison = page.locator(".report-comparison")
    expect(comparison).to_be_visible()
    expect(comparison.locator("dt")).to_have_text(["무료 키워드", "무료 예시", "유료 PDF", "달력 파일"])
    expect(comparison).to_contain_text("가상 인물 서준 님의 11·1·2쪽")
    assert page.locator(".book-art").evaluate("""art => {
        const box = art.getBoundingClientRect();
        const front = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        return front === art.querySelector(".leaf-11");
    }""")
    lines = comparison.locator("dd").evaluate_all("""rows => rows.map(row =>
        Math.round(row.getBoundingClientRect().height / parseFloat(getComputedStyle(row).lineHeight)))""")
    assert lines == [1, 1, 2, 1], (width, scheme, lines)
    comparison.evaluate("el => el.scrollIntoView({block: 'center'})")
    capture("comparison")
    assert not apis and not context.cookies()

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
        assert response.value.json()["keyword"] == "芽 움트기"
        expect(page.locator("#keyword-value")).to_have_text("움트기(芽)")
        hanja = page.locator("#keyword-value .keyword-hanja")
        meaning = page.locator("#keyword-value .keyword-meaning")
        expect(hanja).to_have_text("芽")
        expect(hanja).to_have_attribute("lang", "ko")
        expect(meaning).to_have_text("움트기")
        assert hanja.bounding_box()["x"] < meaning.bounding_box()["x"]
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
        expect(page.locator("#keyword-value")).to_have_text("가림(擇)")
        expect(sentence).to_contain_text("2027년 6월 6일부터 7월 6일까지")
        assert KEYWORD in apis and "/api/profile" not in apis

    opener = page.locator(".book-open")
    adult = page.locator("[data-sample-adult]")
    interest = page.locator("[data-sample-interest]")
    opener.press("Enter")
    expect(page.locator(".year-preview > summary")).to_be_focused()
    expect(page.locator("[data-sample-status]")).to_contain_text("조회를 기록했어요")
    expect(page.locator(".page-picker label")).to_have_text(["11쪽 주요 시기", "1쪽 표지", "2쪽 한 해 요약"])
    expect(page.locator("#pick-11")).to_be_checked()
    expect(page.locator(".print-sheet:visible")).to_have_id("sheet-11")
    intro = page.locator("#sheet-11 .month-intro")
    expect(intro).to_be_visible()
    assert intro.evaluate("""el => {
        const box = el.getBoundingClientRect();
        return box.height <= parseFloat(getComputedStyle(el).lineHeight) + 1 &&
            box.bottom <= el.parentElement.querySelector("img").getBoundingClientRect().top;
    }""")
    assert events == ([{"event": "channel_visit", "view": "friend"}] if channel else []) + [OPEN], events
    expect(interest).to_be_disabled()
    page.locator(".year-preview > summary").press("Enter")
    expect(opener).to_be_focused()
    opener.press("Enter")
    expect(page.locator(".year-preview > summary")).to_be_focused()
    assert events.count(OPEN) == 1
    for n in (1, 2, 11):
        page.locator(f'label[for="pick-{n}"]').click()
        visible = page.locator(".print-sheet:visible")
        expect(visible).to_have_id(f"sheet-{n}")
        assert intro.is_visible() == (n == 11)
        # WebKit may replace a lazy placeholder while img.decode() is pending.
        expect(visible.locator("img")).to_have_js_property("naturalWidth", 1488)
        expect(visible.locator("img")).to_have_js_property("naturalHeight", 2105)
        page.locator(".year-preview").evaluate("el => el.scrollIntoView()")
        capture(f"page-{n}")
    page.locator("#sheet-11 summary").click()
    expect(page.locator("#sheet-11 .period-card")).to_have_count(6)
    page.locator("#sheet-11 .transcript").evaluate("el => el.scrollIntoView()")
    capture("text")
    page.locator("#sheet-11 summary").click()
    assert events.count(OPEN) == 1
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

        # The real server refuses contact details; the draft stays so they can be removed.
        contact_draft = "가격이 부담돼요. 답장은 someone@example.com"
        textarea.fill(contact_draft)
        submit.click()
        expect(error_box).to_contain_text("이메일이나 전화번호가 있으면 보낼 수 없어요")
        expect(textarea).to_have_value(contact_draft)
        expect(textarea).to_be_focused()
        expect(textarea).to_have_attribute("aria-invalid", "true")
        capture("feedback-contact")
        feedbacks.clear()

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
        expect(page.locator("#year-share")).to_be_enabled()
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


def check_friend_share(context, base, out, width, scheme):
    page = context.new_page()
    errors, events, apis = [], [], []
    page.on("pageerror", lambda _: errors.append("page error"))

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

    def capture(label):
        page.locator(".year-offer").evaluate("el => el.scrollIntoView()")
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        check_text_contrast(page)
        page.screenshot(path=out / f"{width}-{scheme}-{label}.png", animations="disabled", scale="css")

    context.route("**/*", local)
    page.clock.set_fixed_time("2026-10-28T01:00:00Z")
    if width == 390 and scheme == "light":
        for query in ("?ref=other", "?ref=share&ref=share"):
            page.goto(base + "/2027" + query, wait_until="networkidle")
            assert page.url == base + "/2027" and not apis and not context.cookies()

    # A real landing is recorded even before opening the PDF or entering a birthday.
    page.goto(base + "/2027?ref=share&session_id=PRIVATE_CANARY#private", wait_until="networkidle")
    assert page.url == base + "/2027#private"
    assert apis == ["/api/session", "/api/events"] and events == [ARRIVAL]
    page.locator(".book-open").click()
    status = page.locator("[data-sample-status]")
    expect(status).to_contain_text("샘플 조회를 기록했어요")
    expect(page.locator("[data-sample-adult]")).not_to_be_checked()
    button = page.get_by_role("button", name="친구에게 공유하기")
    notice = page.locator("#year-share-status")
    manual_link = page.locator("#year-share-link")
    expect(button).to_be_enabled()
    assert button.bounding_box()["height"] >= 44
    assert button.bounding_box()["y"] < status.bounding_box()["y"]
    capture("friend-share")

    # The native sheet and the OS clipboard are test doubles. The session and
    # fixed-label measurements use the local server and its real CSRF checks.
    page.evaluate("""() => {
      window.copies = []; window.shared = [];
      Object.defineProperties(navigator, {
        share: {configurable: true, writable: true, value: undefined},
        canShare: {configurable: true, value: () => true},
        clipboard: {configurable: true, value: {writeText: async text => copies.push(text)}}
      });
      history.replaceState(null, "", "/2027?birth_date=19920308&session_id=PRIVATE_CANARY#private");
    }""")
    # A calendar error only blocks the personal keyword, including when a
    # public share starts and finishes and both buttons are rendered again.
    lunar = width == 390 and scheme == "light"
    if lunar:
        page.locator("#keyword-calendar").select_option("lunar")
        page.locator("#keyword-leap").check()
        page.locator("#keyword-date").fill("20260601")
        expect(page.locator("#keyword-date-preview")).to_contain_text("윤달이 없어요")
        expect(page.locator("#keyword-submit")).to_be_disabled()
        expect(button).to_be_enabled()
    with page.expect_response(lambda r: r.url == base + "/api/events" and r.request.post_data_json == SHARE) as receipt:
        button.click()
    assert receipt.value.status == 202
    expect(notice).to_have_text("링크를 복사했어요")
    expect(manual_link).to_be_hidden()
    assert page.evaluate("copies") == [PUBLIC_LINK]
    assert events == [ARRIVAL, OPEN, SHARE]
    capture("link-copied")

    if width == 390:
        # Neither the keyword result nor a draft opinion may reach another app.
        if lunar:
            expect(page.locator("#keyword-submit")).to_be_disabled()
            page.locator("#keyword-date").fill("20250601")
            expect(page.locator("#keyword-date-preview")).to_have_text("양력 2025년 7월 25일로 계산해요")
        else:
            page.locator("#keyword-date").fill("19920308")
        page.locator("#keyword-submit").click()
        expect(page.locator("#keyword-result")).to_be_visible()
        if lunar:
            expect(page.locator("#keyword-birth")).to_have_text("음력 2025년 윤6월 1일(양력 2025년 7월 25일) 기준")
            expect(page.locator("#keyword-value")).not_to_be_empty()
        page.locator("[data-feedback-toggle]").check()
        page.locator("#feedback-text").fill("PRIVATE_DRAFT")
        page.evaluate("""() => {
          navigator.share = data => new Promise(resolve => { shared.push(data); window.finish = resolve; });
        }""")
        button.press("Enter")
        expect(button).to_be_disabled()
        button.evaluate("el => el.click()")
        assert page.evaluate("shared") == [{"title": "2027년, 무엇에 집중하면 좋을까?",
                                            "text": "2027년 내 흐름을 미리 보는 하루지도", "url": PUBLIC_LINK}]
        page.evaluate("finish()")
        expect(button).to_be_enabled()
        expect(notice).to_contain_text("공유 화면")
        page.evaluate("() => { navigator.share = async () => { throw new DOMException('', 'AbortError'); }; }")
        button.click()
        expect(notice).to_have_text("공유를 취소했어요.")
        assert page.evaluate("copies") == [PUBLIC_LINK]
        expect(manual_link).to_be_hidden()
        expect(page.locator("#feedback-text")).to_have_value("PRIVATE_DRAFT")
        page.evaluate("() => { navigator.share = async () => { throw new DOMException('', 'NotSupportedError'); }; }")
        button.click()
        expect(notice).to_have_text("링크를 복사했어요")
        assert page.evaluate("copies") == [PUBLIC_LINK] * 2
        page.evaluate("""() => {
          Object.defineProperty(navigator, "canShare", {value: () => false});
          navigator.share = async () => { throw new Error("must not call share"); };
        }""")
        button.click()
        expect(notice).to_have_text("링크를 복사했어요")
        assert page.evaluate("copies") == [PUBLIC_LINK] * 3
        page.evaluate("""() => {
          navigator.share = undefined;
          navigator.clipboard.writeText = async () => { throw new DOMException('', 'NotAllowedError'); };
        }""")
        button.click()
        expect(notice).to_contain_text("직접 복사")
        expect(manual_link).to_have_value(PUBLIC_LINK)
        expect(manual_link).to_be_focused()
        expect(status).to_contain_text("샘플 조회를 기록했어요")
        page.wait_for_load_state("networkidle")
        assert events == [ARRIVAL, OPEN] + [SHARE] * 6
    assert not errors and not page.evaluate("localStorage.length + sessionStorage.length")
    print(f"PASS {width} {scheme}: public friend link, click and referral metrics, clipboard")


def check_share_tabs(browser, base):
    # Delay the link tab's first cookie. The other tab must wait before it can
    # create or delete a session. Use the preview server's fixed KST day.
    for action in ("delete", "interest", "feedback", "both-open"):
        with browser.new_context(timezone_id="Asia/Seoul", locale="ko-KR") as context:
            link, other = context.new_page(), context.new_page()
            pending, events, errors = [], [], []
            for page in (link, other):
                page.clock.set_fixed_time("2026-10-28T01:00:00Z")
                page.on("pageerror", lambda _: errors.append("page error"))
            link.route("**/api/session", lambda route: pending.append(route), times=1)
            link.on("request", lambda r: events.append(r.post_data_json) if r.url == base + "/api/events" else None)
            link.bring_to_front()
            with link.expect_request("**/api/session") as arrival:
                link.goto(base + "/2027?ref=share&c=friend")
            assert arrival.value.headers.get("x-harujido-session") == "metrics"
            other.goto(base + "/2027")
            other.locator(".book-open").click()
            other.wait_for_function("""async () => {
              const {pending} = await navigator.locks.query();
              return pending.some(lock => lock.name === 'harujido-session');
            }""")
            assert not context.cookies()
            pending[0].continue_()
            expect(other.locator("[data-sample-status]")).to_contain_text("샘플 조회를 기록했어요")
            link.wait_for_load_state("networkidle")
            assert events == [ARRIVAL] and len(context.cookies()) == 1
            if action == "delete":
                other.locator("#sp-delete-button").click()
                other.locator("#sp-delete-confirm").click()
                expect(other.locator("#sp-delete-status")).to_contain_text("삭제했어요")
                expect(link.locator("[data-sample-status]")).to_contain_text("다른 탭")
                assert not context.cookies() and not errors
                continue
            if action == "both-open":
                link.locator(".book-open").click()
                expect(link.locator("[data-sample-status]")).to_contain_text("샘플 조회를 기록했어요")
                link.locator("[data-feedback-toggle]").check()
                link.locator("#feedback-text").fill("LOCAL_DRAFT")
            if action in ("interest", "both-open"):
                other.locator("[data-sample-adult]").check()
                other.locator("[data-sample-interest]").click()
                expect(other.locator("[data-sample-interest]")).to_have_attribute("data-confirmed", "true")
            else:
                # The first view must refresh choices even after a keyword lookup.
                link.locator("#keyword-date").fill("19920308")
                link.locator("#keyword-submit").click()
                expect(link.locator("#keyword-result")).to_be_visible()
                other.locator("[data-feedback-toggle]").check()
                other.locator("#feedback-text").fill("분량이 궁금해요.")
                other.locator("#feedback-form button").click()
                expect(other.locator("[data-sample-status]")).to_have_text("의견 고마워요")
            link.bring_to_front()
            if action == "both-open":
                expect(link.locator("[data-sample-status]")).to_contain_text("다른 탭")
                expect(link.locator("[data-feedback-toggle]")).to_be_disabled()
                expect(link.locator("#feedback-form")).to_be_hidden()
                expect(link.locator("#year-share")).to_be_enabled()
            link.locator(".book-open").click()
            expect(link.locator("[data-sample-status]")).to_contain_text(
                "의견 고마워요" if action == "feedback" else "이미 관심을 남겼어요")
            expect(link.locator("[data-feedback-toggle]")).to_be_disabled()
            expect(link.locator("#feedback-text")).to_have_value("")
            views = [OPEN] * (2 if action == "both-open" else 1)
            assert events == [ARRIVAL, {"event": "channel_visit", "view": "friend"}, *views] and not errors
    print("PASS delayed referral across tabs, delete, fresh interest/feedback, explicit channel attribution")

    with browser.new_context() as context:
        page = context.new_page()
        page.add_init_script('Object.defineProperty(navigator, "locks", {value: undefined})')
        events = []
        page.on("request", lambda r: events.append(r.post_data_json) if r.url == base + "/api/events" else None)
        page.goto(base + "/2027?ref=share", wait_until="networkidle")
        assert not context.cookies() and not events
        page.locator(".book-open").click()
        expect(page.locator("[data-sample-status]")).to_contain_text("샘플 조회를 기록했어요")
        assert events == [ARRIVAL, OPEN]
    print("PASS when Web Locks are unavailable, referral waits for an explicit action")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable-path", type=Path, help="Local Playwright browser executable")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with (preview() as base, sync_playwright() as pw,
          getattr(pw, args.browser).launch(executable_path=args.executable_path) as browser):
        check_share_tabs(browser, base)
        for width, height in ((390, 844), (1280, 900), (320, 640)):
            for scheme in ("light", "dark"):
                with browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                         is_mobile=width < 800, has_touch=width < 800, reduced_motion="reduce",
                                         timezone_id="Asia/Seoul", locale="ko-KR", service_workers="block") as context:
                    check(context, base, args.output, width, scheme)
                check_feedback_flow(browser, base, args.output, width, height, scheme)
                with browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                         is_mobile=width < 800, has_touch=width < 800, reduced_motion="reduce",
                                         timezone_id="Asia/Seoul", locale="ko-KR", service_workers="block") as context:
                    check_friend_share(context, base, args.output, width, scheme)


if __name__ == "__main__":
    main()
