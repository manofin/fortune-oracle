"""Local browser checks for public samples, anonymous interest, and deletion.

Use only the temporary preview. Captures fixed event labels; never supplies a
birth profile, contacts, payment information, or an external network request.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

from check_harujido_web_first_screen_budget import FONT_BUDGET_BYTES
from check_harujido_web_font_budget_browser import visible_chunks
from check_harujido_web_integrated_browser import CONTRAST
from harujido_web_browser_forms import settle


PRECISE = "precise_topic_v1"
QUESTION = "single_question_v1"
PRODUCTS = (PRECISE, QUESTION)
VIEWED = "product_sample_viewed"
INTEREST = "product_sample_interest"
CONTENT_NOTICE = "풀이 내용에 대한 관심만 기록해요."


def check_fonts(page, path):
    """Home needs core and its heading face. The comparison also uses report, Hangul and Hanja faces."""
    fonts = page.evaluate("""() => Object.fromEntries(performance.getEntriesByType('resource')
        .filter(r => r.name.endsWith('.woff2')).map(r => [r.name.split('/').pop(), r.encodedBodySize]))""")
    core = "pretendard-core.woff2"
    assert 0 < fonts[core] <= FONT_BUDGET_BYTES, (path, fonts)
    expected = {core, "harujido-serif.woff2"} if path == "/" else visible_chunks(page)
    assert set(fonts) == expected, (path, fonts, expected)
    assert page.evaluate("""async () => {
        const shared = [...document.querySelectorAll('.brand, .topnav a, .edition')];
        const ending = document.querySelector('#cmp-title')?.textContent.split(' ').at(-1) || '';
        const text = shared.map(el => el.innerText).join(' ') + ending;
        const [core] = await document.fonts.load('14px Pretendard', '日');
        const faces = await document.fonts.load('14px Pretendard', text);
        return faces.length === 1 && faces[0] === core &&
            shared.every(el => getComputedStyle(el).fontFamily.startsWith('Pretendard'));
    }"""), path
    return fonts


def check_text_contrast(page):
    # These pages use opaque text and solid surfaces. Resolve transparent ancestors
    # so that nested cards and disabled controls are checked against their own paper.
    settle(page)
    failures = page.locator("body *:visible").evaluate_all(f"""nodes => {{
        const contrast = {CONTRAST};
        const css = getComputedStyle;
        return nodes.flatMap(node => {{
            if (![...node.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim())) return [];
            let surface = node;
            while (css(surface).backgroundColor === 'rgba(0, 0, 0, 0)') surface = surface.parentElement;
            const ratio = contrast(css(node).color, css(surface).backgroundColor);
            return ratio >= 4.5 ? [] : [{{tag: node.tagName, name: node.className, ratio}}];
        }});
    }}""")
    assert not failures, (page.url, page.viewport_size, failures)


def check_mobile_design(page, base, output):
    home, fonts = {}, {}
    for path in ("/", "/terms", "/privacy", "/samples"):
        page.goto(base + path)
        page.evaluate("document.fonts.ready")
        if path in ("/", "/samples"):
            fonts[path] = check_fonts(page, path)
        if path == "/samples":
            page.locator(".cmp-chapters").evaluate_all("chapters => chapters.forEach(el => el.open = true)")
            page.evaluate("document.fonts.ready")
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                label = (path, scheme, width)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label
                assert page.locator(".table-scroll:visible").evaluate_all(
                    "tables => tables.every(el => el.scrollWidth <= el.clientWidth)"), label
                header = page.evaluate("""() => {
                    const root = getComputedStyle(document.documentElement);
                    const box = selector => document.querySelector(selector).getBoundingClientRect();
                    // The 44px touch target can hide two lines of text inside a single row.
                    const oneLine = selector => {
                        const range = document.createRange();
                        const nodes = document.querySelector(selector).childNodes;
                        range.selectNodeContents([...nodes].find(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim()));
                        return range.getClientRects().length === 1;
                    };
                    const bar = box('.topbar'), brand = box('.brand'), mark = box('.brand-mark');
                    const nav = box('.topnav a'), edition = box('.hero-copy h1, .edition, .eyebrow');
                    const keys = ['--paper', '--white', '--ink', '--green', '--accent', '--line',
                        '--soft', '--muted', '--control', '--on-green'];
                    return {
                        tokens: Object.fromEntries(keys.map(k => [k, root.getPropertyValue(k).trim()])),
                        height: bar.height, inset: bar.x, mark: [mark.width, mark.height],
                        singleRow: brand.top === nav.top && brand.right < nav.left &&
                            oneLine('.brand') && oneLine('.topnav a'),
                        eyebrow: [edition.x, edition.y],
                    };
                }""")
                assert header["singleRow"] and header["height"] == 56, (label, header)
                meta = page.locator(f'meta[name="theme-color"][media="(prefers-color-scheme: {scheme})"]')
                assert meta.get_attribute("content") == header["tokens"]["--paper"], label
                if path == "/":
                    home[scheme, width] = header
                else:
                    assert header == home[scheme, width], (label, header, home[scheme, width])
                    check_text_contrast(page)
                if path == "/samples":
                    expect(page.locator(".cmp-pair")).to_be_in_viewport()
                    expect(page.locator(".cmp-pair .is-refl").first).to_have_css("border-left-style", "solid")
                    expect(page.locator(".cmp-key.is-refl")).to_have_css("border-style", "solid")
                    page.screenshot(path=str(output / f"samples-{scheme}-{width}.png"))
        if path == "/samples":
            page.locator('.topnav a[href="/#birth-form"]').click()
            expect(page.locator("#wizard-year")).to_be_focused()
            expect(page.locator("#wizard-year")).to_be_in_viewport()
    return fonts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser", choices=("chromium", "firefox", "webkit"), default="chromium")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    assert not origin.username and not origin.password and not origin.query and not origin.fragment
    args.output.mkdir(parents=True, exist_ok=True)
    passed, errors, external, requests, events = [], [], [], [], []
    state = {"event": INTEREST, "mode": "pass", "held": []}

    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch()
        browser_version = browser.version
        context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")

        def only_local(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        context.route("**/*", only_local)
        page = context.new_page()
        page.on("pageerror", lambda err: errors.append(str(err)))

        def capture(request):
            requests.append((request.method, urlsplit(request.url).path))
            if urlsplit(request.url).path == "/api/events":
                events.append(request.post_data_json)

        page.on("request", capture)

        def event_transport(route):
            payload = route.request.post_data_json
            if payload.get("event") != state["event"] or state["mode"] == "pass":
                route.fallback()
            elif state["mode"] == "hold":
                state["held"].append(route)
            elif state["mode"] == "failure":
                route.fulfill(status=503, json={"ok": False, "text": "PRIVATE /private/marker"})
            elif state["mode"] == "wrong_status":
                route.fulfill(status=200, json={"ok": True})
            elif state["mode"] == "false_ack":
                route.fulfill(status=202, json={"ok": False})
            elif state["mode"] == "bad_json":
                route.fulfill(status=202, content_type="application/json", body="not-json")
            elif state["mode"] == "expired":
                route.fulfill(status=401, json={"ok": False, "error": "session_expired"})

        page.route("**/api/events", event_transport)
        assert context.request.get(base + "/healthz").json()["version"] == "local-preview"
        # Keep Home's session cookie and entry flow separate from the anonymous catalog.
        with browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce") as visual:
            visual.route("**/*", only_local)
            preview = visual.new_page()
            preview.on("pageerror", lambda err: errors.append(str(err)))
            fonts = check_mobile_design(preview, base, args.output)
        passed.append("Samples and legal pages match Home's palette, seal and single-row header in both themes at 320/390px")
        passed.append("Public pages fit without horizontal overflow and visible sample and notice text meets 4.5:1 contrast")
        passed.append("Home and Samples share the core font within budget and load only the required font subsets")
        passed.append("The sample header opens Home's inline birth form")
        page.goto(base + "/samples")
        page.wait_for_load_state("networkidle")
        assert not context.cookies()
        assert not [path for _, path in requests if path.startswith("/api/")]
        assert page.locator('input[type="date"], input[type="email"], input[type="tel"]').count() == 0
        assert page.locator("[data-sample-open]").count() == len(PRODUCTS)
        body = page.locator("body").inner_text()
        for text in ("종합 정밀 풀이", "한 주제 정밀 풀이", "질문 하나 (맞춤 고민)", CONTENT_NOTICE):
            assert text in body
        for text in ("12,900", "19,900", "내 사용설명서", "대화집", "네 관점", "9,900", "3,900", "14,900", "이 가격"):
            assert text not in body, text
        expect(page.locator("#sample-question .topic-list li")).to_have_count(5)
        expect(page.locator('#sample-question [aria-label="한 주제 풀이 목차"] li')).to_have_count(5)
        expect(page.locator(".cmp-pair [data-block=refl] h4").filter(has_text="먼저 실천할 점")).to_have_count(2)
        expect(page.locator('.cmp-chapter[data-chapter="05"] [data-block=refl] h4').filter(
            has_text="실천할 점")).to_have_count(2)
        passed.append("Both unpriced samples load without birth inputs, cookies, or API calls")

        # Value first, then samples, then the calculation proof: document order and
        # painted order, on a phone and a desktop.
        for width, height in ((390, 844), (1280, 960)):
            page.set_viewport_size({"width": width, "height": height})
            order = page.evaluate("""() => {
                const nodes = ['#sample-compare .cmp-pair', '#sample-question .price-line',
                    '#sample-precise .price-line', '#sample-proof table[data-compare=calculated]',
                    '#cmp-chapters-A', '#cmp-chapters-B'].map(selector => document.querySelector(selector));
                return {
                    document: nodes.every((node, i) => !i ||
                        !!(nodes[i - 1].compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)),
                    tops: nodes.map(node => node.getBoundingClientRect().top + scrollY),
                };
            }""")
            assert order["document"], order
            assert order["tops"] == sorted(order["tops"]), (width, order)
            before_price = page.evaluate("""() => {
                const range = document.createRange();
                range.setStart(document.querySelector('main'), 0);
                range.setEndBefore(document.querySelector('#sample-list'));
                return range.toString();
            }""")
            assert "한 주제 풀이" in before_price and "종합 풀이" in before_price and "2027 신년 리포트" in before_price
            assert "그래서 같은 고민이 이렇게 다르게 읽혀요" in before_price
            strip_links = page.locator("#sample-price-strip a")
            assert [a.get_attribute("href") for a in strip_links.all()] == ["#sample-question", "#sample-precise", "/2027"]
            for target_id in ("#sample-question", "#sample-precise"):
                expect(page.locator(target_id)).to_be_visible()
            between = page.evaluate("""() => {
                const range = document.createRange();
                range.setStartBefore(document.querySelector('#sample-compare'));
                range.setEndBefore(document.querySelector('#sample-list'));
                return range.toString();
            }""")
            assert "3,900" not in between and "9,900" not in between
            page.screenshot(path=str(args.output / f"first-screen-{width}.png"))
        page.set_viewport_size({"width": 390, "height": 844})
        passed.append("The A/B takeaway comes before both example cards; the 16-item table and both 5-chapter proofs come after them")

        def opener(product):
            return page.locator(f'[data-sample-open="{product}"]')

        def button(product):
            return page.locator(f'[data-sample-interest="{product}"]')

        def adult(product):
            return page.locator(f'[data-sample-adult="{product}"]')

        def status(product):
            return page.locator(f'[data-sample-status="{product}"]')

        def matching(event, product):
            return [e for e in events if e == {"event": event, "view": product}]

        def open_sample(product):
            with page.expect_response(lambda r: urlsplit(r.url).path == "/api/events"
                                      and r.request.post_data_json == {"event": VIEWED, "view": product}) as receipt:
                opener(product).click()
            assert receipt.value.status == 202
            summary = page.locator(f"#sp-report-{product} > summary")
            expect(summary).to_be_focused()
            assert 0 <= summary.bounding_box()["y"] <= 32

        def inspect_report(product):
            for width, height in ((320, 640), (390, 844), (1280, 960)):
                page.set_viewport_size({"width": width, "height": height})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                report = page.locator(f"#sp-report-{product}")
                assert report.locator(".report-body").is_visible()
                assert report.locator(".report-review li").count() == 3
                assert float(report.locator(".report-body").evaluate("el => parseFloat(getComputedStyle(el).fontSize)")) >= 16
                report.screenshot(path=str(args.output / f"{product}-{width}.png"))
            page.set_viewport_size({"width": 390, "height": 844})

        def inspect_boundary(product):
            """Issue #13: the first preview paragraph is real text, then one free boundary, then locked titles."""
            article = page.locator(f'article[data-product="{product}"]')
            states = article.locator(".toc-preview li").evaluate_all(
                "items => items.map(item => item.dataset.tocState)")
            assert states == ["free", "locked", "locked", "locked", "locked"], (product, states)
            assert article.locator(".toc-state.is-locked").count() >= 4
            assert article.locator(".toc-state.is-free").first.inner_text() == "미리보기"
            chapter_four_title = "04 · 연애·인간관계의 습관"
            expect(article.locator(".toc-preview li").nth(3).locator(".toc-item-title")).to_have_text(chapter_four_title)
            report = page.locator(f"#sp-report-{product}")
            free = report.locator('.sample-chapter[data-chapter-state="free"]')
            expect(free).to_be_visible()
            paragraph = free.locator("p.lh-multi")
            expect(paragraph).to_have_count(1)
            expect(paragraph).to_contain_text("첫 대운은")
            assert free.locator("p").count() == 1
            boundary = report.locator(".free-boundary")
            expect(boundary).to_be_visible()
            assert boundary.locator(".free-boundary-label").inner_text() == "여기까지 무료"
            expect(boundary.locator(".free-boundary-note")).to_have_text(
                "돈·일·관계와 다음 대운, 12개월 흐름의 해석은 정밀 풀이에서")
            locked = report.locator('.sample-chapter[data-chapter-state="locked"]')
            assert locked.count() == 4
            expect(locked.nth(2).locator("h3")).to_have_text(chapter_four_title)
            for index in range(4):
                expect(locked.nth(index).locator("h3")).to_be_visible()
                assert "잠김" in locked.nth(index).inner_text()
                assert locked.nth(index).locator("blockquote").count() == 0
            assert report.evaluate("""el => {
                const free = el.querySelector('.sample-chapter[data-chapter-state="free"]');
                const boundary = el.querySelector('.free-boundary');
                const locked = el.querySelector('.sample-chapter[data-chapter-state="locked"]');
                return free.getBoundingClientRect().top < boundary.getBoundingClientRect().top
                  && boundary.getBoundingClientRect().top < locked.getBoundingClientRect().top;
            }""")
            price = article.locator(".price-line")
            expect(price).to_be_visible()
            assert "판매 준비 중" in price.inner_text() and "9,900" not in article.inner_text()
            expect(article.locator(f'[data-sample-interest="{product}"]')).to_be_visible()
            assert article.locator(".price-terms a").evaluate_all(
                "links => links.map(link => link.getAttribute('href'))") == [
                "/terms#refund", "/terms#terms", "/terms#business", "/terms#privacy"]
            for width in (320, 360, 412):
                page.set_viewport_size({"width": width, "height": 844})
                links = article.locator(".price-terms a").all()
                for link in links:
                    box = link.bounding_box()
                    assert box["width"] >= 44 and box["height"] >= 44, box
            page.set_viewport_size({"width": 390, "height": 844})
            text = article.inner_text()
            for forbidden in ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지"):
                assert forbidden not in text, (product, forbidden)
            assert article.locator("[class*=countdown],[id*=countdown],[id*=timer],timer").count() == 0
            article.locator(".sample-outline").screenshot(
                path=str(args.output / f"{product}-outline-390.png"), animations="disabled")
            report.screenshot(path=str(args.output / f"{product}-free-boundary-390.png"), animations="disabled")
            # The single-topic link appears once quietly without repeating the pre-sale badge.
            offer = report.locator(".sample-question-offer")
            expect(offer).to_be_visible()
            offer_text = offer.inner_text()
            assert "준비하고 있어요" not in offer_text and "3,900" not in offer_text
            assert offer.get_by_role("link").get_attribute("href") == "#sample-question"
            passed.append("The precise outline marks 미리보기 and 2-5장 잠김 with titles kept, reads one summary paragraph as "
                          "real text, ends it with 여기까지 무료, offers unpriced feedback and links the four notices")

        for width, height in ((320, 640), (390, 844), (1280, 960)):
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            boxes = page.locator("[data-sample-open]").evaluate_all("""els => els.map(el => {
                const r = el.getBoundingClientRect(); return {height:r.height,left:r.left,right:r.right};
            })""")
            assert all(b["height"] >= 44 and b["left"] >= 0 and b["right"] <= width + .1 for b in boxes)
            page.screenshot(path=str(args.output / f"catalog-{width}.png"), full_page=True)
        passed.append("320/390/1280px catalog fits without horizontal overflow; sample actions have 44px targets")

        page.set_viewport_size({"width": 390, "height": 844})
        # Run the existing acknowledgement and retry checks on the precise product.
        first = second = third = PRECISE
        # Failed collection must not block reading. A keyboard reader keeps focus
        # in the opened report even while its original action is disabled.
        state.update(event=VIEWED, mode="failure")
        opener(first).focus()
        page.keyboard.press("Enter")
        expect(status(first)).to_contain_text("본문은 읽을 수 있어요")
        expect(page.locator(f"#sp-report-{first} > summary")).to_be_focused()
        adult(first).check()
        expect(button(first)).to_be_disabled()
        assert "/private/marker" not in status(first).inner_text()
        close_first = page.locator(f'[data-sample-close="{first}"]')
        close_first.focus()
        page.keyboard.press("Enter")
        expect(opener(first)).to_be_focused()
        expect(page.locator(f"#sp-report-{first}")).not_to_have_attribute("open", "")
        adult(first).uncheck()
        state.update(event=INTEREST, mode="pass")
        open_sample(first)
        inspect_report(first)
        inspect_boundary(first)
        view_count = len(matching(VIEWED, first))
        close_first.focus()
        page.keyboard.press("Enter")
        expect(opener(first)).to_be_focused()
        opener(first).press("Enter")
        expect(page.locator(f"#sp-report-{first} > summary")).to_be_focused()
        page.keyboard.press("Space")
        expect(opener(first)).to_have_attribute("aria-expanded", "false")
        page.keyboard.press("Space")
        expect(opener(first)).to_have_attribute("aria-expanded", "true")
        assert len(matching(VIEWED, first)) == view_count
        expect(opener(first)).to_have_accessible_name("종합 정밀 풀이 · 샘플 닫기")
        passed.append("View failure preserves the readable free chapter; keyboard open/close keeps focus and reopening adds no duplicate view")
        expect(button(first)).to_be_disabled()
        adult(first).check()
        expect(button(first)).to_be_enabled()
        button(first).focus()
        with page.expect_response(lambda r: urlsplit(r.url).path == "/api/events"
                                  and r.request.post_data_json == {"event": INTEREST, "view": first}) as receipt:
            page.keyboard.press("Space")
        assert receipt.value.status == 202 and receipt.value.json() == {"ok": True}
        expect(status(first)).to_contain_text("관심")
        before = len(matching(INTEREST, first))
        button(first).evaluate("node => node.click()")
        assert len(matching(INTEREST, first)) == before
        assert context.request.get(base + "/api/session").json()["profile"] is None
        page.screenshot(path=str(args.output / "manual-confirmed-mobile.png"), full_page=True)
        passed.append("Actual anonymous view and adult self-confirmation enable keyboard interest; duplicate clicks send once")

        # The precise view and confirmation do not authorize the question offer.
        adult(QUESTION).check()
        expect(button(QUESTION)).to_be_disabled()
        assert not [event for event in events if event["view"] == QUESTION]
        page.locator(".sample-question-offer").get_by_role("link").click()
        assert urlsplit(page.url).fragment == "sample-question"
        expect(button(QUESTION)).to_be_disabled()
        question_report = page.locator(f"#sp-report-{QUESTION}")
        summary = question_report.locator("summary")
        with page.expect_response(lambda r: urlsplit(r.url).path == "/api/events"
                                  and r.request.post_data_json == {"event": VIEWED, "view": QUESTION}) as receipt:
            summary.press("Space")
        assert receipt.value.status == 202 and receipt.value.json() == {"ok": True}
        expect(question_report.locator(".sample-chapter")).to_have_count(2)
        expect(question_report.locator(".sample-chapter").last).to_be_visible()
        question_report.screenshot(path=str(args.output / "single-question-390.png"))
        expect(button(QUESTION)).to_be_enabled()
        expect(button(QUESTION)).to_have_accessible_description(
            f"{CONTENT_NOTICE} 예시를 읽고 성인 확인을 하면 관심을 표시할 수 있어요. "
            "샘플 조회를 기록했어요. 성인 확인 후 관심을 표시할 수 있어요.")
        summary.press("Space")
        expect(button(QUESTION)).to_be_disabled()
        summary.press("Space")
        expect(button(QUESTION)).to_be_enabled()
        assert len(matching(VIEWED, QUESTION)) == 1
        button(QUESTION).click()
        expect(button(QUESTION)).to_have_attribute("data-confirmed", "true")
        button(QUESTION).evaluate("node => node.click()")
        assert len(matching(INTEREST, QUESTION)) == 1
        expect(button(PRECISE)).to_have_attribute("data-confirmed", "true")
        passed.append("The single-question sample supports native keyboard opening, shows its own "
                      "notice, and records one independent view and interest")

        # Server KST boundaries have separate HTTP tests; here move only the UI
        # clock to verify that an old confirmation cannot authorize a new day.
        page.clock.set_fixed_time("2026-11-10T14:59:59Z")
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        page.clock.set_fixed_time("2026-11-10T15:00:01Z")
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(button(first)).to_be_disabled()
        expect(adult(first)).not_to_be_checked()
        open_sample(first)
        adult(first).check()
        expect(button(first)).to_be_enabled()
        passed.append("KST midnight clears confirmations and requires a fresh view plus adult self-confirmation")

        # A successful sample view is necessary for an honest interest response.
        # The product was viewed and confirmed adult above on the new UI day.
        for mode in ("failure", "wrong_status", "false_ack", "bad_json"):
            state["mode"] = mode
            button(second).click()
            expect(button(second)).to_be_enabled()
            assert status(second).inner_text()
            assert "/private/marker" not in status(second).inner_text()
            assert "기록했" not in status(second).inner_text()
        state["mode"] = "pass"
        button(second).click()
        expect(status(second)).to_contain_text("관심")
        expect(button(second)).to_be_disabled()
        passed.append("503, HTTP200, false ACK and malformed JSON allow retry without false success; retry succeeds")

        # Another UI day clears the confirmation so the next flows start unconfirmed.
        page.clock.set_fixed_time("2026-11-11T15:00:01Z")
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(button(third)).to_be_disabled()
        open_sample(third)
        adult(third).check()
        state["mode"] = "expired"
        button(third).click()
        expect(status(third)).to_contain_text("세션")
        expect(button(third)).to_be_disabled()
        expect(adult(third)).not_to_be_checked()
        state["mode"] = "pass"
        open_sample(third)
        adult(third).check()
        expect(button(third)).to_be_enabled()
        passed.append("A401 invalidates prior view and adult state; an explicit reopen restores a usable session")
        state["mode"] = "hold"
        button(third).click()
        expect(button(third)).to_be_disabled()
        button(third).evaluate("node => {node.click(); node.click();}")
        assert len(state["held"]) == 1
        expect(button(third)).to_be_enabled(timeout=12000)
        assert "기록했" not in status(third).inner_text()
        for held in state["held"]:
            try:
                held.fulfill(status=202, json={"ok": True})
            except Error:
                pass
        state["held"].clear()
        expect(button(third)).to_be_enabled()
        passed.append("Stalled interest times out; double click and delayed ACK cannot create false confirmation")

        # Remove the anonymous session while an acknowledgement is still pending.
        button(third).click()
        expect(button(third)).to_be_disabled()
        page.locator("#sp-delete-button").click()
        expect(page.locator("#sp-delete-dialog")).to_be_visible()
        assert page.locator("#sp-delete-dialog").evaluate("el => getComputedStyle(el).animationName") == "none"
        expect(page.locator("#sp-delete-dialog")).to_contain_text("출생정보")
        with page.expect_response(lambda r: urlsplit(r.url).path == "/api/profile"
                                  and r.request.method == "DELETE") as deletion:
            page.locator("#sp-delete-confirm").click()
        assert deletion.value.status == 200
        expect(page.locator("#sp-delete-status")).to_contain_text("삭제했어요")
        page.locator("#sp-delete-cancel").click()
        expect(page.locator("#sp-delete-dialog")).to_be_hidden()
        for held in state["held"]:
            try:
                held.fulfill(status=202, json={"ok": True})
            except Error:
                pass
        state["held"].clear()
        assert not context.cookies()
        for product in PRODUCTS:
            expect(adult(product)).not_to_be_checked()
            expect(button(product)).to_be_disabled()
        passed.append("Confirmed deletion clears the anonymous session and pending UI without automatically recreating a cookie")
        passed.append("Reduced motion removes deletion dialog animation")

        # Rapid collapse while bootstrap or the event receipt is pending must
        # leave a usable keyboard target and must not issue another session GET.
        pending_context = browser.new_context(viewport={"width": 390, "height": 844})
        pending_context.route("**/*", only_local)
        pending = pending_context.new_page()
        pending.on("pageerror", lambda err: errors.append(str(err)))
        bootstrap, pending_receipts, pending_events = [], [], []
        pending.route("**/api/session", lambda route: bootstrap.append(route))
        pending.expose_function("sessionHeld", lambda: bool(bootstrap))
        pending.route("**/api/events", lambda route: pending_receipts.append(route))
        pending.on("request", lambda request: pending_events.append(request.post_data_json)
                   if urlsplit(request.url).path == "/api/events" else None)
        pending.goto(base + "/samples")
        pending_open = pending.locator(f'[data-sample-open="{first}"]')
        pending_close = pending.locator(f'[data-sample-close="{first}"]')
        pending_summary = pending.locator(f"#sp-report-{first} > summary")
        pending_open.focus()
        pending.keyboard.press("Enter")
        expect(pending_open).to_be_disabled()
        # The UI locks immediately. Fetch starts only after acquiring the cross-tab lock.
        pending.wait_for_function("() => window.sessionHeld()")
        assert len(bootstrap) == 1

        def collapse_while_pending():
            pending_close.focus()
            pending.keyboard.press("Enter")
            expect(pending_summary).to_be_focused()
            expect(pending_summary).to_be_visible()
            pending.keyboard.press("Shift+Tab")
            assert pending.evaluate("document.activeElement.tagName !== 'BODY' && !document.activeElement.disabled")
            pending_summary.focus()
            pending.keyboard.press("Enter")
            expect(pending_summary).to_be_focused()
            assert len(bootstrap) == 1

        collapse_while_pending()
        with pending.expect_request(lambda request: urlsplit(request.url).path == "/api/events"):
            bootstrap[0].continue_()
        expect(pending_open).to_be_disabled()
        assert len(pending_receipts) == 1
        collapse_while_pending()
        pending_receipts[0].fulfill(status=503, json={"ok": False})
        expect(pending_open).to_be_enabled()
        expect(pending.locator(f'[data-sample-status="{first}"]')).to_contain_text("본문은 읽을 수 있어요")
        pending_close.focus()
        pending.keyboard.press("Enter")
        expect(pending_open).to_be_focused()
        assert len(pending_events) == 1 and len(bootstrap) == 1
        pending_context.close()
        passed.append("Rapid close and Shift+Tab keep usable focus during bootstrap, pending view and failed acknowledgement without duplicate requests")

        # Two opens share one cookie-creating GET. Deletion must drain that GET
        # before deleting, or its Set-Cookie could replace the deleted session.
        race_context = browser.new_context(viewport={"width": 390, "height": 844})
        race_context.route("**/*", only_local)
        race = race_context.new_page()
        race.on("pageerror", lambda err: errors.append(str(err)))
        held_sessions, race_events, race_deletes = [], [], []
        race.route("**/api/session", lambda route: held_sessions.append(route))
        race.expose_function("sessionHeld", lambda: bool(held_sessions))

        def capture_race(request):
            path = urlsplit(request.url).path
            if path == "/api/events":
                race_events.append(request.post_data_json)
            elif path == "/api/profile" and request.method == "DELETE":
                race_deletes.append(request)

        race.on("request", capture_race)
        race.goto(base + "/samples")
        race.locator(f'[data-sample-open="{first}"]').click()
        expect(race.locator(f'[data-sample-open="{first}"]')).to_be_disabled()
        race.locator(f'[data-sample-open="{QUESTION}"]').click()
        expect(race.locator(f'[data-sample-open="{QUESTION}"]')).to_be_disabled()
        race.wait_for_function("() => window.sessionHeld()")
        assert len(held_sessions) == 1
        race.locator("#sp-delete-button").click()
        race.locator("#sp-delete-confirm").click()
        expect(race.locator("#sp-delete-cancel")).to_be_disabled()
        race.keyboard.press("Escape")
        expect(race.locator("#sp-delete-dialog")).to_be_visible()
        assert not race_events and not race_deletes
        held_sessions.pop().continue_()
        expect(race.locator("#sp-delete-status")).to_contain_text("삭제했어요")
        assert len(race_deletes) == 1 and not race_events and not race_context.cookies()
        passed.append("Two pending opens share a session bootstrap that deletion drains; no late cookie or event write")
        race_context.close()

        # The full editorial examples remain usable when JavaScript is disabled.
        # Native details do not create a session or quietly collect a view.
        plain_context = browser.new_context(java_script_enabled=False, viewport={"width": 320, "height": 640})
        plain_context.route("**/*", only_local)
        plain = plain_context.new_page()
        plain_requests = []
        plain.on("request", lambda r: plain_requests.append(urlsplit(r.url).path))
        plain.goto(base + "/samples")
        precise = plain.locator(f"#sp-report-{PRECISE}")
        precise.locator("summary").click()
        expect(precise.locator('.sample-chapter[data-chapter-state="free"]')).to_be_visible()
        expect(precise.locator(".free-boundary")).to_be_visible()
        assert precise.locator('.sample-chapter[data-chapter-state="locked"]').count() == 4
        expect(precise.locator(".report-review")).to_be_visible()
        question = plain.locator(f"#sp-report-{QUESTION}")
        question.locator("summary").click()
        expect(question.locator(".sample-chapter").last).to_be_visible()
        for report in (precise, question):
            expect(report.locator("[data-sample-close]")).to_be_hidden()
        assert not plain_context.cookies()
        assert not [path for path in plain_requests if path.startswith("/api/")]
        plain_context.close()
        passed.append("Both sample previews remain readable without JavaScript, API calls or cookies")

        assert all(set(e) == {"event", "view"} and e["event"] in {VIEWED, INTEREST}
                   and e["view"] in PRODUCTS for e in events)
        assert not [path for method, path in requests if method == "PUT"]
        assert not [path for _, path in requests if path.startswith(("/api/readings", "/api/compat", "/api/chart"))]
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        assert not errors and not external
        passed.append("Only fixed event labels sent; no profile writes, calculations, browser persistence, external requests, or JS errors")
        passed.append("The representative report fits 320/390/1280px without horizontal overflow")
        browser.close()

    result = {"passed": passed, "page_errors": errors, "external_requests": external, "font_bytes": fonts,
              "events": events, "browser": args.browser, "browser_version": browser_version,
              "source": f"actual local {args.browser}; anonymous temporary sessions; not public deployment",
              "device_scope": "Linux browser resized to phone/desktop viewports; not physical iPhone or Safari"}
    (args.output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
