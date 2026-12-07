"""Check the 자미두수 12궁 panel in a temporary loopback preview.

Uses synthetic adult profiles only. No production server, external request, or
real birth record is allowed. All generated files go inside --output.
"""

import argparse
from copy import deepcopy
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

        age_context = f"{payload['reference_date']} 기준 허세 {payload['nominal_age']}세"
        close_panel()
        expect(panel.locator("#ziwei-summary-label")).to_contain_text("명궁")
        expect(panel.locator("#ziwei-summary-label")).to_contain_text(current["palace_name"])
        open_panel(expand_palaces=False)
        expect(page.locator("#ziwei-overview")).to_be_visible()
        expect(page.locator("#ziwei-overview")).to_contain_text(current["palace_name"])
        expect(page.locator("#ziwei-overview .ziwei-overview-meta")).to_contain_text(age_context)
        expect(page.locator("#ziwei-borrowing-rule")).to_be_visible()
        expect(page.locator("#ziwei-borrowing-rule")).to_contain_text("대궁 차성")
        assert not page.locator("#ziwei-all").evaluate("el => el.open")

        open_panel(expand_palaces=True)
        assert page.locator("#ziwei-palaces > li").count() == 12
        assert page.locator("#ziwei-palaces > li[aria-current='true']").count() == 1
        current_row = page.locator("#ziwei-palaces > li[aria-current='true']")
        expect(current_row).to_contain_text(current["palace_name"])
        expect(current_row).to_contain_text("현재 대한")

        def row_pos(palace):
            return (f"궁 간지 {palace['ganzhi']}({palace['ganzhi_korean']}) · "
                    f"대한 {palace['daxian_ganzhi']}({palace['daxian_ganzhi_korean']}) "
                    f"{palace['daxian_age_from']}~{palace['daxian_age_to']}세")

        for palace in payload["palaces"]:
            expect(page.locator(f"#ziwei-palaces > li[data-palace='{palace['id']}'] .ziwei-palace-pos")) \
                .to_have_text(row_pos(palace))
        assert page.locator("#ziwei-palaces .ziwei-borrowing-note").count() == payload["empty_palace_count"]
        expect(page.locator("#ziwei-palaces .ziwei-borrowing-note").first).to_contain_text("대궁 차성")
        limits = page.locator("#ziwei-limits").inner_text()
        assert "대궁 차성" in limits and "진태양시·경도 보정은 적용하지 않았습니다" in limits
        assert "외모·질병·사건" in limits
        assert "기준일의 허세" in limits and "연 나이(" not in limits
        assert current["age_from"] <= payload["nominal_age"] <= current["age_to"], payload
        assert "1990-05-17" not in panel.inner_text() and "합성검토" not in panel.inner_text()
        checks.append({"case": "actual_ready_ziwei_twelve_palaces", "passed": True,
                       "current_daxian": current["palace_name"],
                       "empty_palaces": payload["empty_palace_count"]})

        # Synthetic divergence: the current palace's own 간지 and the current
        # 대한 간지 are separate fields. Shift only the 대한 stem so the two
        # differ, then the overview must show current_daxian.ganzhi as 대한.
        stems = "甲乙丙丁戊己庚辛壬癸"
        stems_ko = "갑을병정무기경신임계"
        branches_ko = dict(zip("子丑寅卯辰巳午未申酉戌亥", "자축인묘진사오미신유술해"))
        current_palace = next(p for p in payload["palaces"] if p["is_current_daxian"])
        shifted_stem = stems[(stems.index(current_palace["ganzhi"][0]) + 2) % 10]
        divergent = shifted_stem + current_palace["ganzhi"][1]
        divergent_ko = stems_ko[stems.index(shifted_stem)] + branches_ko[divergent[1]]
        assert divergent != current_palace["ganzhi"]

        def divergent_chart(route):
            body = route.fetch().json()
            ziwei = body["ziwei"]
            for palace in ziwei["palaces"]:
                if palace["is_current_daxian"]:
                    palace["daxian_ganzhi"], palace["daxian_ganzhi_korean"] = divergent, divergent_ko
            ziwei["current_daxian"]["ganzhi"] = divergent
            ziwei["current_daxian"]["ganzhi_korean"] = divergent_ko
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(body, ensure_ascii=False))

        page.route("**/api/chart", divergent_chart)
        mocked = save("09:30", "male")["ziwei"]
        page.unroute("**/api/chart", divergent_chart)
        assert mocked["current_daxian"]["ganzhi"] == divergent
        open_panel(expand_palaces=False)
        meta = page.locator("#ziwei-overview .ziwei-overview-meta")
        expected_meta = (f"궁 간지 {current_palace['ganzhi']}({current_palace['ganzhi_korean']}) · "
                         f"대한 {divergent}({divergent_ko}) 허세 "
                         f"{current['age_from']}~{current['age_to']}세 · {age_context}")
        expect(meta).to_have_text(expected_meta)
        assert f"{current_palace['ganzhi']} {current_palace['ganzhi_korean']} · 대한" not in meta.inner_text()
        open_panel(expand_palaces=True)
        mocked_current = next(p for p in mocked["palaces"] if p["is_current_daxian"])
        current_pos = page.locator("#ziwei-palaces > li[aria-current='true'] .ziwei-palace-pos")
        expect(current_pos).to_have_text(row_pos(mocked_current))
        expect(current_pos).to_contain_text(f"궁 간지 {current_palace['ganzhi']}")
        expect(current_pos).to_contain_text(f"대한 {divergent}({divergent_ko})")
        checks.append({"case": "synthetic_divergent_daxian_ganzhi_in_overview", "passed": True,
                       "palace_ganzhi": current_palace["ganzhi"], "daxian_ganzhi": divergent,
                       "meta": meta.inner_text(), "current_row": current_pos.inner_text()})

        # Restore the unmodified chart before layout checks.
        save("09:30", "male")
        open_panel(expand_palaces=True)

        def check_layouts(has_current):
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
                            currentBackground: current && getComputedStyle(current).backgroundColor,
                            currentBorder: current && parseFloat(getComputedStyle(current).borderInlineStartWidth),
                            paper
                        };
                    }""")
                    assert geometry["pageWidth"] <= width, geometry
                    assert geometry["rows"] == 12 and not geometry["clipped"], geometry
                    if has_current:
                        assert geometry["currentBackground"] not in {"transparent", "rgba(0, 0, 0, 0)", geometry["paper"]}, geometry
                        assert geometry["currentBorder"] >= 2, geometry
                    layouts.append({"scheme": scheme, "has_current": has_current, **geometry})

        check_layouts(has_current=True)
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 390, "height": 844})
        panel.screenshot(path=str(args.output / "ziwei-mobile.png"))

        # Replay a ready chart without a reference horoscope, as returned by ziwei_report.
        reason = "기준일 운한 계산을 받지 못해 현재 대한 구간을 표시하지 않습니다."

        def missing_reference(route):
            body = route.fetch().json()
            ziwei = body["ziwei"]
            ziwei.update(current_daxian=None, reference_date="", nominal_age=None)
            ziwei["summary"][1] = reason
            for palace in ziwei["palaces"]:
                palace["is_current_daxian"] = False
            route.fulfill(json=body)

        page.route("**/api/chart", missing_reference)
        save("09:30", "male")
        page.unroute("**/api/chart", missing_reference)
        open_panel()
        expect(page.locator("#ziwei-overview").get_by_text(reason, exact=True)).to_be_visible()
        expect(page.locator("#ziwei-palaces [aria-current='true']")).to_have_count(0)
        check_layouts(has_current=False)
        checks.append({"case": "missing_reference_explains_absent_daxian", "passed": True})

        # Matching invalid values must fail too, even when both copies agree.
        for field, value, both in (
            ("reference_date", "2026-02-30", True), ("nominal_age", "37", True),
            ("reference_date", "2000-01-01", False), ("nominal_age", current["nominal_age"] + 1, False),
        ):
            invalid = deepcopy(payload)
            if both:
                invalid[field] = value
            invalid["current_daxian"][field] = value
            page.evaluate("data => drawZiwei(data)", invalid)
            expect(panel).to_be_hidden()
            expect(page.locator("#ziwei-overview")).to_be_empty()
        checks.append({"case": "invalid_or_mismatched_reference_rejected", "passed": True})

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
