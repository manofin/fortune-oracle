"""Loopback checks for issues #11/#12 in a real browser (320px and 390px).

Starts the preview app in this process with the integrated report explicitly
enabled, registers a synthetic chart (1992-08-14 10:30, 홍길동) and verifies the
reading flow: folding table of contents, progress bar, aria-current, the saved
position after reload, inline glossary terms, the bottom choice bar that must not
cover the last line, the share-card home link and the first-screen font weight.

Every request stays on 127.0.0.1; screenshots are written to --output.

    python3 scripts/check_fortune_web_reading_flow_browser.py --output qa-out/issue12
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugins"))
from fortune_web import create_app  # noqa: E402

PROFILE = {"birth_date": "1992-08-14", "birth_time": "10:30", "gender": "male", "display_name": "홍길동"}


def start_preview():
    temporary = tempfile.TemporaryDirectory(prefix="fortune-flow-preview-")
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
    args.output.mkdir(parents=True, exist_ok=True)
    base = None
    server, thread, temporary = start_preview()
    base = f"http://127.0.0.1:{server.server_port}"
    origin = urlparse(base)
    errors, external, passed = [], [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=not args.headed)
            context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                          has_touch=True, locale="ko-KR")
            context.add_init_script("""
              window.reportInk = [];
              const fill = CanvasRenderingContext2D.prototype.fillText;
              CanvasRenderingContext2D.prototype.fillText = function(text, x, y, ...rest) {
                window.reportInk.push(String(text)); return fill.call(this, text, x, y, ...rest);
              };
            """)

            def only_local(route):
                target = urlparse(route.request.url)
                if target.netloc != origin.netloc:
                    external.append(target.netloc)
                    route.abort()
                    return
                route.continue_()

            context.route("**/*", only_local)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base)
            assert page.evaluate("fetch('/healthz').then(r=>r.json()).then(r=>r.version)") == "local-preview"

            # --- register a synthetic chart -------------------------------------
            page.locator("#display-name").fill(PROFILE["display_name"])
            page.locator("#birth-date").fill(PROFILE["birth_date"])
            page.locator("#unknown-time").uncheck()
            page.locator("#birth-time").fill(PROFILE["birth_time"])
            page.locator("#gender").select_option(PROFILE["gender"])
            page.locator("#save-button").click()
            expect(page.locator("#daily-result")).to_be_visible(timeout=40000)
            page.locator('[data-view="integrated"]').click()
            expect(page.locator("#chapter-temperament")).to_be_visible(timeout=40000)
            passed.append("real integrated report renders with chapters")

            data = page.evaluate("fetch('/api/readings/integrated').then(r=>r.json())")
            assert data["computed"] and len(data["chapters"]) == 7
            assert page.locator(".reading-chapter").count() == 7
            assert page.locator(".lead-conclusion").text_content() == data["lead"]["conclusion"]
            assert page.locator(".lead-analogy").text_content() == data["lead"]["analogy"]
            assert page.locator(".chapter-question").first.text_content().strip().startswith("01")
            passed.append("issue #11 lead block and seven question chapters render")

            # --- folding table of contents --------------------------------------
            assert page.locator(".toc-group").count() == 3
            assert page.locator(".toc-list a").count() == 7
            second = page.locator(".toc-toggle").nth(1)
            second.click()
            expect(page.locator("#toc-list-themes")).to_be_hidden()
            assert second.get_attribute("aria-expanded") == "false"
            second.click()
            expect(page.locator("#toc-list-themes")).to_be_visible()
            assert second.get_attribute("aria-expanded") == "true"
            passed.append("folding TOC groups collapse and expand")

            # --- progress bar and aria-current ----------------------------------
            before = int(page.locator("#reading-progress").get_attribute("aria-valuenow"))
            page.locator("#chapter-resources").scroll_into_view_if_needed()
            page.evaluate("window.scrollBy(0, 120)")
            page.wait_for_timeout(400)
            after = int(page.locator("#reading-progress").get_attribute("aria-valuenow"))
            assert after > before, (before, after)
            current = page.locator('.toc-list a[aria-current="location"]')
            assert current.count() == 1
            assert current.get_attribute("data-chapter") == "resources"
            assert page.evaluate("getComputedStyle(document.getElementById('reading-progress-fill')).width") != "0px"
            passed.append("progress bar advances and one TOC entry is aria-current")

            # --- inline glossary term -------------------------------------------
            term = page.locator(".term").first
            term.click()
            assert term.get_attribute("aria-expanded") == "true"
            note = page.locator(".term-note").first
            expect(note).to_be_visible()
            assert note.text_content().strip()
            page.screenshot(path=str(args.output / "390-term-expanded.png"), full_page=False)
            term.click()
            expect(note).to_be_hidden()
            page.locator("#reading-glossary summary").click()
            assert page.locator("#glossary-list dt").count() == 12
            passed.append("first mention expands and the 12-term glossary is present")

            # --- saved position survives a reload -------------------------------
            page.locator("#chapter-work").scroll_into_view_if_needed()
            page.wait_for_timeout(700)
            stored = page.evaluate("JSON.parse(localStorage.getItem('fortune:integrated:read-position'))")
            assert stored and stored["chapter"] and time.time() * 1000 - stored["at"] < 300000
            page.reload()
            expect(page.locator("#daily-result")).to_be_visible(timeout=40000)
            page.locator('[data-view="integrated"]').click()
            expect(page.locator("#chapter-work")).to_be_visible(timeout=40000)
            page.wait_for_timeout(600)
            top = page.locator("#chapter-work").bounding_box()["y"]
            assert -80 <= top <= 240, top
            passed.append("last read chapter is restored after a reload")

            # --- bottom choice bar must not cover the last line ------------------
            page.locator("#read-cta").wait_for(state="visible", timeout=10000)
            expect(page.locator("#read-cta-free")).to_be_visible()
            for width, height, name in ((320, 640, "320"), (390, 844, "390")):
                page.set_viewport_size({"width": width, "height": height})
                # Park the report's last line just above the fixed bar, the position where
                # a fixed CTA would hide it, and keep the bottom padding as the escape hatch.
                page.evaluate("""() => {
                  const chapters = document.querySelectorAll(".reading-chapter");
                  const last = chapters[chapters.length - 1];
                  const bar = document.getElementById("read-cta").getBoundingClientRect().height;
                  const box = last.getBoundingClientRect();
                  window.scrollBy(0, box.bottom - (innerHeight - bar - 24));
                }""")
                page.wait_for_timeout(400)
                bar = page.locator("#read-cta").bounding_box()
                last = page.locator(".reading-chapter").last.bounding_box()
                assert last["y"] + last["height"] <= bar["y"] - 2, (width, last, bar)
                space = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-cta-space')")
                assert space.strip() not in ("", "0px")
                page.screenshot(path=str(args.output / f"{name}-bottom-choice.png"))
            page.locator("#read-cta-free").click()
            expect(page.locator("#read-cta")).to_be_hidden()
            assert "무료로 읽을 수 있습니다" in page.locator("#read-cta-status").text_content()
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--read-cta-space')").strip() == "0px"
            passed.append("bottom CTA keeps clear of the last line at 320/390 and offers the free option")

            # --- share cards carry a home link ----------------------------------
            page.locator("#open-integrated-share").click()
            expect(page.locator("#integrated-share-canvas")).to_be_visible(timeout=40000)
            assert page.evaluate("window.reportInk.some(t => t.includes('내 사주로 시작하기 · 127.0.0.1'))")
            while not page.locator("#integrated-page-next").is_disabled():
                page.locator("#integrated-page-next").click()
                page.wait_for_timeout(150)
            assert page.evaluate("window.reportInk.some(t => t.includes('내 사주로 시작하기'))")
            page.screenshot(path=str(args.output / "390-share-last-page.png"))
            page.locator("#close-integrated-share").click()
            page.locator('[data-view="today"]').click()
            expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
            page.locator("#open-share").click()
            expect(page.locator("#share-canvas")).to_be_visible(timeout=30000)
            assert page.evaluate("window.reportInk.some(t => t.startsWith('내 사주로 시작하기'))")
            page.locator("#close-share").click()
            passed.append("both share cards end with a home link for the recipient")
            print("checks so far:", len(passed), flush=True)

            # --- first-screen weight and fonts ----------------------------------
            entries = page.evaluate("performance.getEntriesByType('resource').map(e => ({name:e.name, size:e.transferSize, encoded:e.encodedBodySize}))")
            fonts = {Path(urlparse(entry["name"]).path).name: entry for entry in entries if entry["name"].endswith(".woff2")}
            assert set(fonts) == {"pretendard-variable.woff2", "fortune-korean.woff2"}, fonts.keys()
            assert all(entry["encoded"] < 200 * 1024 for entry in fonts.values()), fonts
            assert page.evaluate("document.fonts.check('700 16px Pretendard')")
            passed.append("both web fonts load subset files under 200KB")

            # --- an older server without the story still renders the list layout ---
            legacy = {key: value for key, value in data.items() if key not in {"chapters", "lead", "glossary"}}
            page.route("**/api/readings/integrated", lambda route: route.fulfill(json=legacy))
            page.locator('[data-view="today"]').click()
            expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
            page.locator('[data-view="integrated"]').click()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=20000)
            expect(page.locator("#integrated-themes")).to_be_visible()
            expect(page.locator("#reading-toc")).to_be_hidden()
            assert page.locator("#integrated-themes .integrated-theme").count() == 4
            page.unroute("**/api/readings/integrated")
            passed.append("an older response without chapters falls back to the list layout")

            # --- privacy --------------------------------------------------------
            for private in (PROFILE["display_name"], PROFILE["birth_date"], PROFILE["birth_time"]):
                assert private not in json.dumps(data, ensure_ascii=False)
            assert not external, external
            assert not errors, errors

            page.set_viewport_size({"width": 390, "height": 844})
            page.locator('[data-view="integrated"]').click()
            expect(page.locator("#chapter-temperament")).to_be_visible(timeout=40000)
            page.locator("#chapter-temperament").scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(args.output / "390-chapter.png"))
            page.locator("#reading-toc").scroll_into_view_if_needed()
            page.screenshot(path=str(args.output / "390-toc.png"))
            page.set_viewport_size({"width": 320, "height": 640})
            page.locator("#reading-lead").scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(args.output / "320-lead.png"))
            browser.close()
    finally:
        server.shutdown()
        thread.join(timeout=10)
        temporary.cleanup()

    summary = {"ok": True, "checks": passed, "screenshots": sorted(p.name for p in args.output.glob("*.png")),
               "url": base}
    (args.output / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
