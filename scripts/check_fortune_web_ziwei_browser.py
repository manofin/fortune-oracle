"""Check the 자미두수 12궁 panel in a temporary loopback preview.

Uses synthetic adult profiles only. No production server, external request, or
real birth record is allowed. All generated files go inside --output.
"""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "plugins/hermes_ext/fortune_oracle/ziwei_report.py",
    "plugins/hermes_ext/fortune_oracle/ziwei_bridge.py",
    "plugins/hermes_ext/fortune_oracle/scripts/ziwei_iztro_adapter.mjs",
    "web/fortune_web/service.py",
    "web/fortune_web/static/app.js",
    "web/fortune_web/static/index.html",
    "web/fortune_web/static/style.css",
    "scripts/check_fortune_web_ziwei_browser.py",
)


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Temporary loopback preview origin")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    origin = urlsplit(args.url)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    assert not origin.username and not origin.password and not origin.query and not origin.fragment
    assert origin.path in {"", "/"}, "Provide the preview origin without a path"
    base = args.url.rstrip("/")
    args.output.mkdir(parents=True, exist_ok=True)
    source_hashes = fingerprints()
    checks, layouts, errors, external = [], [], [], []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 844},
                                      color_scheme="light", is_mobile=True, has_touch=True)

        def only_local(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        context.route("**/*", only_local)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        assert context.request.get(base + "/healthz").json()["version"] == "local-preview"
        page.goto(base)
        page.evaluate("document.fonts.ready")
        panel = page.locator("#ziwei-details")

        def save(clock, gender):
            page.locator("#display-name").fill("합성검토")
            page.locator("#birth-date").fill("1990-05-17")
            page.locator("#unknown-time").set_checked(not clock)
            if clock:
                page.locator("#birth-time").fill(clock)
            page.locator("#birth-zone").select_option("한국 시간")
            page.locator("#gender").select_option(gender)
            with page.expect_response(lambda r: urlsplit(r.url).path == "/api/chart") as response:
                page.locator("#save-button").click()
            assert response.value.status == 200
            result = response.value.json()
            expect(page.locator("#save-button")).to_be_enabled(timeout=20000)
            return result

        def open_panel(expand_palaces=True):
            expect(panel).to_be_visible()
            if not panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()
            expect(page.locator("#ziwei-lede")).to_be_visible()
            if expand_palaces and page.locator("#ziwei-all").is_visible() \
                    and not page.locator("#ziwei-all").evaluate("el => el.open"):
                page.locator("#ziwei-all > summary").click()
                expect(page.locator("#ziwei-palaces > li").first).to_be_visible()

        def close_panel():
            if panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()

        actual = save("09:30", "male")
        payload = actual["ziwei"]
        assert payload["status"] == "ready" and len(payload["palaces"]) == 12, payload
        assert payload["empty_palace_count"] >= 1, payload
        current = payload["current_daxian"]
        assert current is not None, payload

        close_panel()
        expect(panel.locator("#ziwei-summary-label")).to_contain_text("명궁")
        expect(panel.locator("#ziwei-summary-label")).to_contain_text(current["palace_name"])
        open_panel(expand_palaces=False)
        expect(page.locator("#ziwei-overview")).to_be_visible()
        expect(page.locator("#ziwei-overview")).to_contain_text(current["palace_name"])
        expect(page.locator("#ziwei-borrowing-rule")).to_be_visible()
        expect(page.locator("#ziwei-borrowing-rule")).to_contain_text("대궁 차성")
        assert not page.locator("#ziwei-all").evaluate("el => el.open")

        open_panel(expand_palaces=True)
        assert page.locator("#ziwei-palaces > li").count() == 12
        assert page.locator("#ziwei-palaces > li[aria-current='true']").count() == 1
        current_row = page.locator("#ziwei-palaces > li[aria-current='true']")
        expect(current_row).to_contain_text(current["palace_name"])
        expect(current_row).to_contain_text("현재 대한")
        assert page.locator("#ziwei-palaces .ziwei-borrowing-note").count() == payload["empty_palace_count"]
        expect(page.locator("#ziwei-palaces .ziwei-borrowing-note").first).to_contain_text("대궁 차성")
        limits = page.locator("#ziwei-limits").inner_text()
        assert "대궁 차성" in limits and "진태양시·경도 보정은 적용하지 않았습니다" in limits
        assert "외모·질병·사건" in limits
        assert "1990-05-17" not in panel.inner_text() and "합성검토" not in panel.inner_text()
        checks.append({"case": "actual_ready_ziwei_twelve_palaces", "passed": True,
                       "current_daxian": current["palace_name"],
                       "empty_palaces": payload["empty_palace_count"]})

        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                panel.scroll_into_view_if_needed()
                geometry = panel.evaluate("""el => {
                    const rows = [...el.querySelectorAll('.ziwei-palace')];
                    const current = el.querySelector('.ziwei-palace[aria-current="true"]');
                    const paper = getComputedStyle(document.documentElement).backgroundColor;
                    return {
                        width: innerWidth, pageWidth: document.documentElement.scrollWidth,
                        rows: rows.length,
                        clipped: [...el.querySelectorAll('p, li, span, summary, strong')].some(node =>
                            node.scrollWidth > node.clientWidth + 1),
                        currentBackground: getComputedStyle(current).backgroundColor,
                        currentBorder: parseFloat(getComputedStyle(current).borderInlineStartWidth),
                        paper
                    };
                }""")
                assert geometry["pageWidth"] <= width, geometry
                assert geometry["rows"] == 12 and not geometry["clipped"], geometry
                assert geometry["currentBackground"] not in {"transparent", "rgba(0, 0, 0, 0)", geometry["paper"]}, geometry
                assert geometry["currentBorder"] >= 2, geometry
                layouts.append({"scheme": scheme, **geometry})
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 390, "height": 844})
        panel.screenshot(path=str(args.output / "ziwei-mobile.png"))

        unknown_time = save("", "male")
        assert unknown_time["ziwei"]["status"] == "insufficient_input"
        close_panel()
        expect(panel.locator("#ziwei-summary-label")).to_have_text("계산 보류")
        open_panel(expand_palaces=False)
        expect(page.locator("#ziwei-lede")).to_contain_text("출생시각")
        assert page.locator("#ziwei-palaces > li").count() == 0
        checks.append({"case": "actual_unknown_time_blocks_ziwei", "passed": True})

        unknown_gender = save("09:30", "unknown")
        assert unknown_gender["ziwei"]["status"] == "insufficient_input"
        close_panel()
        expect(panel.locator("#ziwei-summary-label")).to_have_text("계산 보류")
        open_panel(expand_palaces=False)
        expect(page.locator("#ziwei-lede")).to_contain_text("성별")
        assert page.locator("#ziwei-palaces > li").count() == 0
        checks.append({"case": "actual_unknown_gender_blocks_ziwei", "passed": True})

        page.locator("#delete-button").click()
        with page.expect_response(lambda r: r.request.method == "DELETE"
                                  and urlsplit(r.url).path == "/api/profile") as deletion:
            page.locator("#confirm-delete").click()
        assert deletion.value.status == 200
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        expect(panel).to_be_hidden()
        assert page.locator("#ziwei-palaces > li").count() == 0
        checks.append({"case": "actual_deletion_clears_ziwei", "passed": True})
        browser_version = browser.version
        browser.close()

    assert not errors and not external, {"errors": errors, "external": external}
    assert source_hashes == fingerprints(), "Source changed during verification; rerun against one revision"
    report = {
        "source": "local Chromium; synthetic adult profiles",
        "browser": browser_version, "physical_device_tested": False,
        "checks": checks, "layouts": layouts, "page_errors": errors,
        "external_requests": external, "source_sha256": source_hashes,
        "screenshot": "ziwei-mobile.png",
    }
    (args.output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"checks": len(checks), "layouts": len(layouts), "page_errors": errors,
                      "external_requests": external, "output": str(args.output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
