"""Check the 자미두수 명궁 panel in a temporary loopback preview.

Uses synthetic adult profiles only. No production server, external request, or
real birth record is allowed. All generated files go inside --output.
"""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def skip_onboarding(page):
    """Close the first-visit step dialog onto the full form whenever it covers it.

    These checks drive the full #birth-form; the dialog itself is covered by
    scripts/check_fortune_web_onboarding_browser.py.
    """
    def close(dialog):
        dialog.locator("#ob-close").click()
        page.wait_for_function("() => !document.getElementById('onboarding').open"
                               " && !(history.state && history.state.fortuneOnboarding)")
    page.add_locator_handler(page.locator("#onboarding"), close)


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "plugins/hermes_ext/fortune_oracle/ziwei_report.py",
    "plugins/hermes_ext/fortune_oracle/ziwei_bridge.py",
    "plugins/hermes_ext/fortune_oracle/scripts/ziwei_iztro_adapter.mjs",
    "web/fortune_web/chart_boundary.py",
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
        skip_onboarding(page)
        page.on("pageerror", lambda error: errors.append(str(error)))
        assert context.request.get(base + "/healthz").json()["version"] == "local-preview"
        page.goto(base)
        page.evaluate("document.fonts.ready")
        panel = page.locator("#ziwei-details")

        def save(clock, gender, birth_date="1990-05-17"):
            page.locator("#display-name").fill("합성검토")
            page.locator("#birth-date").fill(birth_date)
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

        def open_panel():
            expect(panel).to_be_visible()
            if not panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()
            expect(page.locator("#ziwei-lede")).to_be_visible()

        def close_panel():
            if panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()

        actual = save("09:30", "male")
        payload = actual["ziwei"]
        assert payload["status"] == "ready"
        open_panel()
        ming, = payload["palaces"]
        assert ming["id"] == "ming" and "current_daxian" not in payload
        expect(panel.locator("#ziwei-summary-label")).to_contain_text("명궁")
        expect(panel.locator(".ziwei-overview-reading")).to_have_text(ming["reading"])
        meta = panel.locator(".ziwei-overview-meta")
        expect(meta).to_contain_text(f"궁 간지 {ming['ganzhi']}({ming['ganzhi_korean']})")
        expect(meta).to_contain_text(f"대한 {ming['daxian_ganzhi']}({ming['daxian_ganzhi_korean']})")
        expect(panel.locator("#ziwei-limits")).to_contain_text("진태양시·경도 보정은 적용하지 않았습니다")
        assert "1990-05-17" not in panel.inner_text() and "합성검토" not in panel.inner_text()
        checks.append({"case": "actual_free_ziwei", "passed": True})

        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                geometry = panel.evaluate("""el => ({
                    pageWidth: document.documentElement.scrollWidth,
                    clipped: [...el.querySelectorAll('p, strong, span, summary')].some(node =>
                        node.scrollWidth > node.clientWidth + 1)
                })""")
                assert geometry["pageWidth"] <= width and not geometry["clipped"], geometry
                layouts.append({"scheme": scheme, "width": width, **geometry})
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 390, "height": 844})
        panel.screenshot(path=str(args.output / "ziwei-mobile.png"))

        oversized = {**payload, "palaces": payload["palaces"] * 2}
        page.evaluate("data => drawZiwei(data)", oversized)
        expect(panel).to_be_hidden()
        expect(page.locator("#ziwei-overview")).to_be_empty()
        checks.append({"case": "reject_multiple_palaces", "passed": True})

        for invalid in (
            {**payload, "palaces": [{**ming, "id": "travel"}]},
            {**payload, "reference_date": "2026-02-30"},
        ):
            page.evaluate("data => drawZiwei(data)", invalid)
            expect(panel).to_be_hidden()
        checks.append({"case": "reject_non_ming_or_invalid_reference", "passed": True})

        empty_chart = save("09:30", "male", birth_date="1990-05-07")
        empty_ming, = empty_chart["ziwei"]["palaces"]
        assert empty_ming["id"] == "ming" and empty_ming["is_empty"]
        open_panel()
        expect(panel.locator(".ziwei-overview-stars")).to_have_text("공궁 (주성 없음)")
        expect(panel.locator(".ziwei-overview-reading")).to_have_text(empty_ming["reading"])
        expect(panel).not_to_contain_text("천이궁")
        checks.append({"case": "actual_empty_ming_without_borrowing", "passed": True})

        unknown_time = save("", "male")
        assert unknown_time["ziwei"]["status"] == "insufficient_input"
        close_panel()
        expect(panel.locator("#ziwei-summary-label")).to_have_text("계산 보류")
        open_panel()
        expect(page.locator("#ziwei-lede")).to_contain_text("출생시각")
        expect(page.locator("#ziwei-overview")).to_be_empty()
        checks.append({"case": "actual_unknown_time_blocks_ziwei", "passed": True})

        unknown_gender = save("09:30", "unknown")
        assert unknown_gender["ziwei"]["status"] == "insufficient_input"
        close_panel()
        expect(panel.locator("#ziwei-summary-label")).to_have_text("계산 보류")
        open_panel()
        expect(page.locator("#ziwei-lede")).to_contain_text("성별")
        expect(page.locator("#ziwei-overview")).to_be_empty()
        checks.append({"case": "actual_unknown_gender_blocks_ziwei", "passed": True})

        page.locator("#delete-button").click()
        with page.expect_response(lambda r: r.request.method == "DELETE"
                                  and urlsplit(r.url).path == "/api/profile") as deletion:
            page.locator("#confirm-delete").click()
        assert deletion.value.status == 200
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        expect(panel).to_be_hidden()
        expect(page.locator("#ziwei-overview")).to_be_empty()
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
