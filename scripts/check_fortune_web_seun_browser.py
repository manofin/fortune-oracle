"""Check the 세운·월운 panel in a temporary loopback preview.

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
    "plugins/hermes_ext/fortune_oracle/seun_report.py",
    "plugins/hermes_ext/fortune_oracle/bazi_bridge.py",
    "plugins/hermes_ext/fortune_oracle/scripts/life_kline_bazi_bridge.mjs",
    "web/fortune_web/chart_boundary.py",
    "web/fortune_web/service.py",
    "web/fortune_web/static/app.js",
    "web/fortune_web/static/index.html",
    "web/fortune_web/static/style.css",
    "scripts/check_fortune_web_seun_browser.py",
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
        panel = page.locator("#seun-details")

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

        def open_panel():
            expect(panel).to_be_visible()
            if not panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()
            expect(page.locator("#seun-lede")).to_be_visible()

        def close_panel():
            if panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()

        actual = save("09:30", "male")
        payload = actual["seun"]
        assert payload["status"] == "ready"
        open_panel()
        seun = payload["seun"]
        current, = payload["months"]
        assert current["index"] == payload["current_month_index"] and current["is_current"] is True
        assert current["start_date"] <= payload["as_of"] <= current["end_date"]
        assert not {"next_seun", "interpretation", "reflection", "caution", "month_practice"} & payload.keys()
        expect(panel.locator("#seun-current")).to_contain_text(seun["pillar"])
        expect(panel.locator("#seun-guide")).to_contain_text(current["label"])
        expect(panel.locator("#seun-guide")).to_contain_text(current["pillar"])
        expect(panel.locator("#seun-guide")).to_contain_text(current["ten_god"])
        expect(panel).not_to_contain_text("올해 해볼 일")
        expect(panel.locator("#seun-limits")).to_contain_text("진태양시·경도 보정은 적용하지 않았습니다")
        assert "1990-05-17" not in panel.inner_text() and "합성검토" not in panel.inner_text()
        checks.append({"case": "actual_free_seun", "passed": True})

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
        panel.screenshot(path=str(args.output / "seun-mobile.png"))

        oversized = {**payload, "months": payload["months"] * 2}
        page.evaluate("data => drawSeun(data)", oversized)
        expect(panel).to_be_hidden()
        expect(page.locator("#seun-current")).to_be_empty()
        checks.append({"case": "reject_multiple_months", "passed": True})

        unknown_time = save("", "male")
        close_panel()
        assert unknown_time["seun"]["status"] == "ready", unknown_time["seun"]
        expect(panel.locator("#seun-summary-label")).to_have_text(
            f"올해 {seun['pillar']} {seun['pillar_korean']} · 지금 {current['label']}")
        assert unknown_time["dayun"]["status"] == "insufficient_input"
        checks.append({"case": "actual_unknown_time_keeps_seun_but_blocks_dayun", "passed": True})

        page.locator("#delete-button").click()
        with page.expect_response(lambda r: r.request.method == "DELETE"
                                  and urlsplit(r.url).path == "/api/profile") as deletion:
            page.locator("#confirm-delete").click()
        assert deletion.value.status == 200
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        expect(panel).to_be_hidden()
        expect(page.locator("#seun-current")).to_be_empty()
        checks.append({"case": "actual_deletion_clears_seun", "passed": True})
        browser_version = browser.version
        browser.close()

    assert not errors and not external, {"errors": errors, "external": external}
    assert source_hashes == fingerprints(), "Source changed during verification; rerun against one revision"
    report = {
        "source": "local Chromium; synthetic adult profiles",
        "browser": browser_version, "physical_device_tested": False,
        "checks": checks, "layouts": layouts, "page_errors": errors,
        "external_requests": external, "source_sha256": source_hashes,
        "screenshot": "seun-mobile.png",
    }
    (args.output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"checks": len(checks), "layouts": len(layouts), "page_errors": errors,
                      "external_requests": external, "output": str(args.output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
