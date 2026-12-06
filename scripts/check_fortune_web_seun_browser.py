"""Check the 세운·월운 panel in a temporary loopback preview.

Uses synthetic adult profiles only. No production server, external request, or
real birth record is allowed. All generated files go inside --output.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "plugins/hermes_ext/fortune_oracle/seun_report.py",
    "plugins/hermes_ext/fortune_oracle/bazi_bridge.py",
    "plugins/hermes_ext/fortune_oracle/scripts/life_kline_bazi_bridge.mjs",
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

        def open_panel(expand_months=True):
            expect(panel).to_be_visible()
            if not panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()
            expect(page.locator("#seun-lede")).to_be_visible()
            if expand_months and page.locator("#seun-all").is_visible() \
                    and not page.locator("#seun-all").evaluate("el => el.open"):
                page.locator("#seun-all > summary").click()
                expect(page.locator("#seun-months > li").first).to_be_visible()

        def close_panel():
            if panel.evaluate("el => el.open"):
                panel.locator(":scope > summary").click()

        actual = save("09:30", "male")
        payload = actual["seun"]
        assert payload["status"] == "ready" and len(payload["months"]) == 12, payload
        seun = payload["seun"]
        current = payload["months"][payload["current_month_index"]]
        assert current["is_current"] is True
        close_panel()
        expect(panel.locator("#seun-summary-label")).to_have_text(
            f"올해 {seun['pillar']} {seun['pillar_korean']} · 지금 {current['label']}")
        open_panel(expand_months=False)
        assert page.locator("#seun-months > li").count() == 12
        assert page.locator("#seun-months > li[aria-current='true']").count() == 1
        current_row = page.locator("#seun-months > li[aria-current='true']")
        expect(current_row.locator(".seun-month-label")).to_have_text(current["label"])
        expect(current_row.locator(".seun-month-god")).to_have_text(
            f"{current['ten_god']} · {current['stem_element']}")
        expect(current_row.locator(".seun-month-period")).to_have_text(
            f"{int(current['start_date'][5:7])}.{int(current['start_date'][8:10])}"
            f"~{int(current['end_date'][5:7])}.{int(current['end_date'][8:10])}")
        expect(page.locator("#seun-current")).to_contain_text("올해 세운")
        expect(page.locator("#seun-current")).to_contain_text(seun["pillar"])
        expect(page.locator("#seun-current .seun-current-reading")).to_contain_text("일간")
        expect(page.locator("#seun-current .seun-practice")).to_contain_text("올해 해볼 일")
        expect(page.locator("#seun-guide")).to_contain_text("이번 달은")
        expect(page.locator("#seun-guide")).to_contain_text("천간")
        expect(page.locator("#seun-next-summary")).to_contain_text("다음 세운은")
        # 한 화면에 행동 제안 하나: 기본 화면은 올해 제안만 보이고, 이번 달 제안은 접힌 월운 목록 안에 있다.
        expect(page.locator("#seun-guide")).not_to_contain_text(payload["month_practice"])
        assert not page.locator("#seun-all").evaluate("el => el.open")
        assert page.locator("#seun-month-practice").is_hidden()
        assert page.locator("#seun-current .seun-practice").is_visible()
        assert page.locator("#seun-practice").count() == 0  # 옛 ID(행동 제안과 다른 문장을 보이던 이름)는 남기지 않는다.
        open_panel()
        expect(page.locator("#seun-month-practice")).to_be_visible()
        expect(page.locator("#seun-month-practice")).to_contain_text(payload["month_practice"])
        expect(page.locator("#seun-month-practice")).to_contain_text("이번 달 해볼 일")
        limits = page.locator("#seun-limits").inner_text()
        assert "절기 기반 정밀 계산" in limits and "진태양시·경도 보정은 적용하지 않았습니다" in limits
        assert "예측하지 않습니다" in limits and "성향 리포트" in limits
        assert "1990-05-17" not in panel.inner_text() and "합성검토" not in panel.inner_text()
        assert not panel.locator("input").count()
        assert re.fullmatch(r"\d{1,2}\.\d{1,2}~\d{1,2}\.\d{1,2}",
                            current_row.locator(".seun-month-period").inner_text().strip())
        checks.append({"case": "actual_ready_seun_and_twelve_months", "passed": True,
                       "year": seun["year"], "pillar": seun["pillar"],
                       "current_month": current["label"],
                       "ten_gods": sorted({m["ten_god"] for m in payload["months"]})})

        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                panel.scroll_into_view_if_needed()
                geometry = panel.evaluate("""el => {
                    const rows = [...el.querySelectorAll('.seun-month')];
                    const current = el.querySelector('.seun-month[aria-current="true"]');
                    const paper = getComputedStyle(document.documentElement).backgroundColor;
                    return {
                        width: innerWidth, pageWidth: document.documentElement.scrollWidth,
                        rows: rows.length,
                        clipped: [...el.querySelectorAll('p, li, span, summary')].some(node =>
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
        panel.screenshot(path=str(args.output / "seun-mobile.png"))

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
        assert page.locator("#seun-months > li").count() == 0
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
