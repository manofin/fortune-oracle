"""Measure cold first screens on the loopback app with Chromium's network stack.

    python scripts/check_harujido_web_font_budget_browser.py

Both optional UI features are enabled, and the first visit is measured with
STARS_ENABLED off and on. A returning reader brings only a real
session cookie for a synthetic profile into a new browser context. Chromium
counts every HTTP response, including the document, fonts, scripts and APIs.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
from urllib.parse import urlsplit

from check_harujido_web_first_screen_budget import BUDGET_BYTES

ROOT = Path(__file__).resolve().parents[1]
RETURNING_WARN_BYTES = 400 * 1024
NICKNAME = "힣뷁"
PROFILE = {"birth_date": "1990-05-17", "birth_time": "12:30", "timezone": "Asia/Seoul",
           "gender": "male", "display_name": NICKNAME}


def returning_budget_warning(total: int) -> str | None:
    if total > RETURNING_WARN_BYTES:
        return (f"Returning cold load transferred {total:,} B, exceeding the "
                f"{RETURNING_WARN_BYTES:,} B warning threshold.")
    return None


@contextmanager
def preview(**options):
    from werkzeug.serving import make_server

    for folder in ("plugins", "web"):
        sys.path.insert(0, str(ROOT / folder))
    from harujido_web import create_app

    with tempfile.TemporaryDirectory(prefix="harujido-font-budget-") as temp:
        app = create_app({"SECRET_KEY": secrets.token_hex(32), "WEB_STORE": str(Path(temp) / "qa.sqlite3"),
                          "START_CLEANUP": False, "COOKIE_SECURE": False, "INTEGRATED_ENABLED": True,
                          "BIRTH_LOCATION_ENABLED": True, "STARS_ENABLED": False, "NOW": datetime(2026, 10, 28, 1, tzinfo=timezone.utc), **options})
        # Match the static budget preview. A random port in canonical/share URLs changes gzip size.
        app.context_processor(lambda: {"public_origin": "http://localhost"})
        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()


def seed_profile(playwright, origin):
    api = playwright.request.new_context(base_url=origin)
    try:
        session = api.get("/api/session")
        assert session.ok
        saved = api.put("/api/profile", data=PROFILE, headers={"X-CSRF-Token": session.json()["csrf"]})
        assert saved.ok and saved.json()["profile"]["display_name"] == NICKNAME
        return api.storage_state()["cookies"]
    finally:
        api.dispose()


def visible_chunks(page):
    # Use the delivered CSS descriptors. Chunk boundaries can change on a rebuild.
    rules = page.evaluate("""() => {
      function faces(sheet) {
        return [...sheet.cssRules].flatMap(rule => {
          if (rule.type === CSSRule.IMPORT_RULE) return faces(rule.styleSheet);
          // The heading face repeats characters of the body face.
          if (rule.type !== CSSRule.FONT_FACE_RULE || rule.style.getPropertyValue('font-family') !== 'Pretendard') return [];
          return [{src: rule.style.getPropertyValue('src'), range: rule.style.getPropertyValue('unicode-range')}];
        });
      }
      return [...document.styleSheets].flatMap(faces);
    }""")
    expected = set()
    for char in set(page.locator("body").inner_text()):
        point = ord(char)
        matches = []
        for rule in rules:
            for part in rule["range"].split(","):
                bounds = part.strip().removeprefix("U+").split("-")
                if int(bounds[0], 16) <= point <= int(bounds[-1], 16):
                    matches.append(rule["src"])
                    break
        if not matches and char not in NICKNAME:
            continue
        assert len(matches) == 1, (char, matches)
        filename = re.search(r"/([\w-]+\.woff2)[\"')]", matches[0])
        assert filename, (char, matches)
        expected.add(filename[1])
    return expected


def measure(browser, origin, cookies=()):
    from playwright.sync_api import expect

    with browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                             locale="ko-KR", service_workers="block") as context:
        if cookies:
            context.add_cookies(cookies)
        errors, external = [], []

        def only_local(route):
            if route.request.url.startswith(origin + "/"):
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        context.route("**/*", only_local)
        # The app ignores its metrics acknowledgement. Read its real body so
        # Chromium emits loadingFinished and includes it in the transfer count.
        context.add_init_script("""{
          const fetch = window.fetch;
          window.fetch = async (...args) => {
            const response = await fetch(...args);
            if (new URL(response.url).pathname === '/api/events') await response.clone().arrayBuffer();
            return response;
          };
        }""")
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        cdp = context.new_cdp_session(page)
        cdp.send("Network.enable")
        cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        paths, responses, lengths = {}, {}, {}

        def requested(event):
            url = event["request"]["url"]
            if url.startswith(("http://", "https://")):
                assert not event.get("redirectResponse"), url
                paths[event["requestId"]] = urlsplit(url).path

        def responded(event):
            response = event["response"]
            assert not response.get("fromDiskCache") and not response.get("fromServiceWorker")
            responses[event["requestId"]] = (response["status"], event["type"])

        cdp.on("Network.requestWillBeSent", requested)
        cdp.on("Network.responseReceived", responded)
        cdp.on("Network.loadingFinished", lambda e: lengths.update({e["requestId"]: e["encodedDataLength"]}))
        page.goto(origin + "/")
        if cookies:
            title = page.locator(".lead-conclusion")
            expect(page.locator("#reading-lead")).to_contain_text(f"{NICKNAME}님의", timeout=40000)
            expect(title).to_be_visible()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=40000)
        else:
            expect(page.locator("body")).to_have_attribute("data-state", "empty")
            expect(page.locator("#empty-state")).to_be_visible()
        page.evaluate("document.fonts.ready")
        page.wait_for_load_state("networkidle")

        rows = []
        for request_id, path in paths.items():
            assert request_id in lengths and request_id in responses, f"Incomplete request {path}"
            status, kind = responses[request_id]
            size = lengths[request_id]
            assert 200 <= status < 300 and size > 0, (path, status, size)
            rows.append({"path": path, "type": kind, "bytes": size})
        assert not errors and not external, (errors, external)
        paths_seen = {row["path"] for row in rows}
        assert {"/", "/api/session"} <= paths_seen
        # The introduction shows until the session answers, so a returning reader loads its heading font too.
        expected = {"pretendard-core.woff2", "harujido-serif.woff2"}
        rendered = []
        if cookies:
            assert {"/api/readings/integrated", "/api/chart", "/api/events"} <= paths_seen
            expected.update(visible_chunks(page))
            document = cdp.send("DOM.getDocument")["root"]["nodeId"]
            title_id = cdp.send("DOM.querySelector", {"nodeId": document, "selector": ".lead-conclusion"})["nodeId"]
            rendered = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": title_id})["fonts"]
            assert title.evaluate("el => getComputedStyle(el).fontFamily.split(',')[0]") == "Pretendard"
            assert rendered and all(f["isCustomFont"] and f["familyName"] == "Harujido Sans" for f in rendered), rendered
            # Chromium drops spaces at soft line breaks in the wrapped conclusion.
            text = title.inner_text()
            glyphs = sum(f["glyphCount"] for f in rendered)
            assert len("".join(text.split())) <= glyphs <= len(text), (glyphs, text)
        fonts = sorted(row["path"] for row in rows
                       if row["type"] == "Font" or row["path"].endswith(".woff2"))
        assert fonts == sorted("/assets/fonts/" + name for name in expected), (fonts, expected)
        total = sum(row["bytes"] for row in rows)
        result = {"bytes": total, "fonts": fonts, "heading_fonts": rendered, "responses": rows,
                  "external_requests": external}
        if cookies:
            warning = returning_budget_warning(total)
            if warning:
                print(warning, file=sys.stderr)
            result.update(reference_bytes=total, warn_threshold_bytes=RETURNING_WARN_BYTES, warning=warning)
        else:
            assert total <= BUDGET_BYTES, (total, BUDGET_BYTES, rows)

        # Freeze the cold-load totals above. Record only new transfers after
        # each interaction, so navigating to a chapter cannot mask eager fonts.
        if cookies:
            seen = set(paths)
            stages = {}

            def record(stage):
                page.evaluate("document.fonts.ready")
                page.wait_for_load_state("networkidle")
                added = paths.keys() - seen
                for key in added:
                    assert responses[key][0] == 200 and lengths[key] > 0, paths[key]
                stages[stage] = {
                    "bytes": sum(lengths[key] for key in added),
                    "fonts": sorted(paths[key] for key in added if responses[key][1] == "Font"),
                }
                seen.update(added)
                assert not errors and not external, (errors, external)

            page.locator("#chapter-next").click()
            fold = page.locator("#chapter-temperament .chapter-evidence-fold")
            expect(fold).to_be_visible()
            record("chapter_02")
            fold.locator("summary").press("Enter")
            expect(fold.locator(".system-block[data-method]:visible")).to_have_count(5)
            expect(fold.locator(".chapter-basis-foot")).to_be_visible()
            record("chapter_02_evidence")
            for selector in ("#reading-glossary", "#integrated-methods-section", "#integrated-facts",
                             "#integrated-original"):
                page.locator(selector + " > summary").click()
                expect(page.locator(selector)).to_have_attribute("data-hydrated", "1")
            for method in page.locator("details.integrated-method").all():
                method.locator("summary").click()
                expect(method.locator(".method-reading")).to_be_visible()
            record("other_disclosures")
            page.locator("#reading-mode-toggle").click()
            expect(page.locator(".chapter-evidence-fold:visible")).to_have_count(4)
            record("all_chapters")
            for panel in page.locator("#integrated-chapters details").all():
                if panel.get_attribute("open") is not None:
                    continue
                panel.locator("summary").click()
                expect(panel).to_have_attribute("data-hydrated", "1")
            record("remaining_evidence")
            result["interactions"] = stages
            assert "/assets/fonts/harujido-hanja.woff2" in stages["chapter_02_evidence"]["fonts"], stages
        return result


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Directory for the JSON measurement")
    parser.add_argument("--verify-entry-qa", action="store_true", help="Compare this run with the entry QA record")
    args = parser.parse_args()
    with preview() as origin, preview(STARS_ENABLED=True) as stars_origin, sync_playwright() as playwright, playwright.chromium.launch() as browser:
        anonymous = measure(browser, origin)
        anonymous_stars = measure(browser, stars_origin)
        returning = measure(browser, origin, seed_profile(playwright, origin))
        result = json.dumps({"chromium": browser.version, "budget_bytes": BUDGET_BYTES,
                             "anonymous": anonymous, "anonymous_stars": anonymous_stars, "returning": returning}, ensure_ascii=False, indent=2)
        if args.verify_entry_qa:
            from check_harujido_web_first_screen_budget import measure as static_measure
            sizes = static_measure()
            record = (ROOT / "docs/qa/easy-home-entry/README.md").read_text(encoding="utf-8")
            expected = [sizes["text_bytes"], sizes["font_bytes"], anonymous["bytes"], BUDGET_BYTES, returning["bytes"]]
            line = next(line for line in record.splitlines() if "첫 화면의 압축 텍스트" in line)
            actual = [int(n.replace(",", "")) for n in re.findall(r"([0-9,]+)B", line)]
            assert actual == expected, (actual, expected)
        print(result)
        if args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / "result.json").write_text(result + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
