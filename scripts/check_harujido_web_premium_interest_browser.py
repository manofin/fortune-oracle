"""Loopback-only contracts for the home /2027 notice and free/paid boundary.

Starts the preview app in this process with the integrated report enabled,
registers an invented profile and checks the home single-line /2027 notice,
the 전 장 무료 outline, #read-cta-primary linking to /2027, the /terms notices,
and profile deletion. No payments, contact collection, or third-party requests.

    python3 scripts/check_harujido_web_premium_interest_browser.py --output qa-out/issue13
"""
import argparse
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from urllib.parse import urlsplit

from check_harujido_web_integrated_browser import CONTRAST
from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_reading_view
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
for folder in ("plugins", "web"):
    sys.path.insert(0, str(REPO / folder))
from harujido_web import create_app  # noqa: E402

NOTICE_ANCHORS = ['id="refund"', 'id="terms"', 'id="business"', 'id="privacy"']
RETIRED_COPY = (
    "종합 정밀 풀이", "한 주제 정밀 풀이", "여기까지 무료", "잠김",
    "출시 알림 받기", "가설 가격", "19.9", "9,900", "3,900", "14,900",
)


def start_preview():
    temporary = tempfile.TemporaryDirectory(prefix="harujido-premium-preview-")
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(Path(temporary.name) / "preview.sqlite3"),
                      "COOKIE_SECURE": False, "VERSION": "local-preview",
                      "INTEGRATED_ENABLED": True, "BIRTH_LOCATION_ENABLED": True,
                      "START_CLEANUP": False})
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, temporary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()
    server, thread, temporary = start_preview()
    base = f"http://127.0.0.1:{server.server_port}"
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
    args.output.mkdir(parents=True, exist_ok=True)
    passed, errors, external, events, geometry = [], [], [], [], []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)

        def only_local(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        context.route("**/*", only_local)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: events.append(req.post_data_json)
                if urlsplit(req.url).path == "/api/events" else None)

        assert context.request.get(base + "/healthz").json()["version"] == "local-preview"
        page.goto(base)
        expect(page.locator("#empty-state")).to_be_visible()
        section = page.locator("#premium-interest")
        expect(section).to_be_hidden()
        assert page.locator("input[type=email],input[type=tel]").count() == 0
        assert not [e for e in events if e.get("event") in {"premium_interest", "product_sample_interest"}]
        passed.append("No /2027 notice or contact inputs before a free reading; no automatic interest event")

        # Registration alone must not expose the /2027 notice when the free reading failed.
        page.route("**/api/readings/integrated", lambda route: route.fulfill(
            status=503, json={"ok": False, "computed": False, "text": "가상 무료 풀이 실패"}))
        open_birth_form(page)
        page.locator("#display-name").fill("가상<관심검증>")
        page.locator("#birth-date").fill("1990-05-17")
        page.locator("#unknown-time").uncheck()
        page.locator("#birth-time").fill("12:30")
        page.locator("#gender").select_option("female")
        page.locator("#save-button").click()
        expect(page.locator("#reading-error")).to_contain_text("가상 무료 풀이 실패")
        expect(section).to_be_hidden()
        page.unroute("**/api/readings/integrated")

        open_reading_view(page, "today")
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        expect(section).to_be_visible()
        notice = section.locator("#new-year-notice-link")
        expect(notice).to_be_visible()
        expect(notice).to_have_attribute("href", "/2027")
        assert page.evaluate("""() => {
            const noticeSection = document.querySelector('#premium-interest');
            return !!(document.querySelector('#daily-result').compareDocumentPosition(noticeSection) & Node.DOCUMENT_POSITION_FOLLOWING)
              && !!(document.querySelector('.special-readings').compareDocumentPosition(noticeSection) & Node.DOCUMENT_POSITION_FOLLOWING);
        }""")
        assert section.locator(".premium-summary, article.premium-card, [data-premium-interest], "
                               "#premium-outline, #premium-jump, #premium-free-boundary").count() == 0
        text = section.inner_text()
        assert "2027 신년 리포트" in text and "무료 키워드와 미리보기" in text
        for retired in RETIRED_COPY:
            assert retired not in text, retired
        passed.append("One single-line /2027 notice replaces retired home paywall cards after a successful free reading")

        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width, height, label in ((320, 640, "small-phone"), (390, 844, "mobile"), (1280, 960, "desktop")):
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("document.fonts.ready")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                metrics = notice.evaluate(f"""link => {{
                    const contrast = {CONTRAST};
                    const r = link.getBoundingClientRect();
                    const s = getComputedStyle(link);
                    const strong = getComputedStyle(link.querySelector('strong'));
                    const textEl = getComputedStyle(link.querySelector('.year-notice-text'));
                    return {{
                        left: r.left, right: r.right, width: r.width, height: r.height,
                        strongContrast: contrast(strong.color, s.backgroundColor),
                        textContrast: contrast(textEl.color, s.backgroundColor),
                    }};
                }}""")
                assert 43.99 <= metrics["height"] <= 80 and metrics["left"] >= 0 and metrics["right"] <= width + 0.01, (scheme, label, metrics)
                assert metrics["strongContrast"] >= 4.5 and metrics["textContrast"] >= 4.5, (scheme, label, metrics)
                geometry.append({"scheme": scheme, "viewport": label, "width": width, **metrics})
                section.screenshot(path=str(args.output / f"{width}-{scheme}-notice.png"), animations="disabled")
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 390, "height": 844})
        passed.append("320/390/1280px light/dark layouts fit cleanly with >=44px target height and AA contrast")

        chart = context.request.get(base + "/api/chart").json()
        preview = chart["premium_intro"]
        assert preview["rule_version"] == "premium-intro-v2" and preview["status"] == "ready"
        assert preview["basis"] == "" and len(preview["paragraphs"]) == 1

        open_reading_view(page, "integrated")
        expect(page.locator("#integrated-result")).to_be_visible(timeout=90000)
        expect(page.locator("#reading-toc a[data-chapter]").first).to_be_visible(timeout=90000)
        expect(page.locator("#reading-toc-note")).to_be_visible()
        assert "전 장 무료" in page.locator("#reading-toc-note").inner_text()
        assert "이 리포트 읽는 법" in page.locator("#chapter-intro").inner_text()
        assert preview["paragraphs"][0] not in page.locator("#integrated-result").inner_text()
        page.evaluate("location.hash = 'chapter-limits'")
        expect(page.locator("#chapter-limits")).to_be_visible()
        expect(page.locator("#read-cta-primary")).to_have_text("2027 신년 리포트 보기")
        expect(page.locator('.topnav a[href="/2027"]')).to_have_count(1)
        page_html, visible = page.content(), page.locator("body").inner_text()
        for retired in RETIRED_COPY:
            assert retired not in visible, retired
            # The hidden home introduction names the /2027 price.
            assert retired == "14,900" or retired not in page_html, retired
        for forbidden in ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지",
                          "조심", "위험", "흉", "액운", "불길", "손해", "경고"):
            assert forbidden not in page.locator("#integrated-result").inner_text(), forbidden
        notice.scroll_into_view_if_needed()
        box = section.bounding_box()
        dock_top = page.locator("#bottom-menu").bounding_box()["y"]
        assert box and 0 <= box["y"] < box["y"] + box["height"] <= dock_top, (box, dock_top)

        notice_page = context.request.get(base + "/terms")
        assert notice_page.status == 200
        notice_html = notice_page.text()
        for anchor in NOTICE_ANCHORS:
            assert anchor in notice_html, anchor
        passed.append("Integrated report stays 전 장 무료, links #read-cta-primary and home notice to /2027, omits retired paywall/prices, and preserves /terms anchors")

        notice.click()
        expect(page).to_have_url(base + "/2027")
        expect(page.locator("#year-title")).to_contain_text("2027년")
        expect(page.locator(".book-caption strong")).to_have_text("14,900원")
        passed.append("Home notice link navigates cleanly to /2027")

        page.goto(base)
        expect(page.locator("#integrated-result")).to_be_visible(timeout=90000)
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        expect(page.locator("#delete-dialog")).to_be_hidden()
        expect(page.locator("#time-frame-body")).to_be_empty()
        expect(section).to_be_hidden()
        assert not [e for e in events if e.get("event") in {"premium_interest", "product_sample_interest"}]
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert not errors and not external, (errors, external)
        passed.append("Deletion hides notice, clears chart/reading UI, leaves zero storage, zero JS errors, and zero external requests")
        context.close()
        browser.close()

    result = {"passed": passed, "page_errors": errors, "external_requests": external,
              "event_count": len(events), "geometry": geometry,
              "scope": "Local Chromium with a synthetic profile. Verifies single-line /2027 home notice, /2027 navigation, 전 장 무료 outline, and /terms anchors."}
    (args.output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))
    server.shutdown()
    thread.join(timeout=10)
    temporary.cleanup()


if __name__ == "__main__":
    main()
