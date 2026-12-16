"""Check natal-marker rendering in a temporary loopback preview.

Uses synthetic adult profiles and explicitly identified chart-response fixtures.
No production server, external requests, or real birth records are allowed.
All generated files, including the panel-only PNG, go inside --output.
"""

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from harujido_web_browser_forms import open_birth_form, open_chart_page, open_delete_dialog, open_reading_view
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins"))
from hermes_ext.harujido.natal_marker_narrative import build_natal_marker_reading
from hermes_ext.harujido.natal_profile import build_natal_profile
from hermes_ext.harujido.natal_markers import evaluate_natal_markers


SOURCES = (
    "plugins/hermes_ext/harujido/natal_markers.py",
    "plugins/hermes_ext/harujido/natal_marker_narrative.py",
    "web/harujido_web/chart_boundary.py",
    "plugins/hermes_ext/harujido/natal_profile.py",
    "plugins/hermes_ext/harujido/natal_summary.py",
    "plugins/hermes_ext/harujido/natal_pillars.py",
    "plugins/hermes_ext/harujido/bazi_bridge.py",
    "plugins/hermes_ext/harujido/scripts/life_kline_bazi_bridge.mjs",
    "web/harujido_web/service.py",
    "web/harujido_web/static/app.js",
    "web/harujido_web/static/index.html",
    "web/harujido_web/static/style.css",
    "scripts/check_harujido_web_natal_markers_browser.py",
)
LABELS = ["두 기둥의 지지 조합", "년지 기준", "일지 기준", "간이 기준 · 자·오·묘·유",
          "겁살", "재살", "천살", "지살", "연살(도화)", "월살", "망신살",
          "장성살", "반안살", "역마살", "육해살", "화개살", "천을귀인", "태극귀인", "문곡귀인", "천주귀인", "정록(건록)",
          "문창귀인", "학당귀인", "암록", "금여", "월덕귀인", "천덕귀인", "삼기귀인",
          "현침살", "괴강살", "백호대살", "양인살", "홍염살", "귀문관살"]
# 년지 午(寅午戌) 기준 십이신살 자리와 화면 표기. The module table is checked by
# tests; this list keeps the rendering check readable.
SPIRIT_TARGETS = (("亥", "해"), ("子", "자"), ("丑", "축"), ("寅", "인"),
                  ("卯", "묘"), ("辰", "진"), ("巳", "사"), ("午", "오"),
                  ("未", "미"), ("申", "신"), ("酉", "유"), ("戌", "술"))
DAY_PILLAR_CRITERIA = {
    "괴강살": "정통 4일주(庚辰·庚戌·壬辰·戊戌) 적용, 확장표(戊辰·壬戌) 제외",
    "백호대살": "표준 7일주(甲辰·乙未·丙戌·丁丑·戊辰·壬戌·癸丑) 적용",
}


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def inspect_complete_reading(page, panel):
    """Check meaning and order against the known synthetic chart, not generated DOM."""
    values = page.locator("#natal-marker-results dd")
    expected = [
        "조건에 맞음 · 년주 오(午) ↔ 일주 축(丑)",
        "조건에 맞는 자리 없음",
        "조건에 맞음 · 년주 오(午)",
        "조건에 맞음 · 년주 오(午)",
        "조건에 맞는 자리 없음",   # 겁살
        "조건에 맞는 자리 없음",   # 재살
        "조건에 맞음 · 일주 축(丑)",  # 천살
        "조건에 맞는 자리 없음",   # 지살
        "조건에 맞는 자리 없음",   # 연살
        "조건에 맞음 · 시주 진(辰)",  # 월살
        "조건에 맞음 · 월주 사(巳)",  # 망신살
        "조건에 맞음 · 년주 오(午)",  # 장성살
        "조건에 맞는 자리 없음",   # 반안살
        "조건에 맞는 자리 없음",   # 역마살
        "조건에 맞는 자리 없음",   # 육해살
        "조건에 맞는 자리 없음",   # 화개살
    ]
    # Direct text includes the status span and matched positions; the separate
    # small element is the criterion below them, not part of the result line.
    visible_results = values.evaluate_all("""elements => elements.map(el =>
        [...el.childNodes].filter(node => node.nodeName !== 'SMALL')
            .map(node => node.textContent).join('').trim())""")
    assert visible_results[16:] == [
        "조건에 맞음 · 년간 庚 → 일주 축(丑)",
        "조건에 맞음 · 일간 己 → 일주 축(丑) / 일간 己 → 시주 진(辰)",
        "조건에 맞음 · 년간 庚 → 월주 사(巳)",
        "조건에 맞는 자리 없음",
        "조건에 맞음 · 일간 己 → 년주 오(午)",
        "조건에 맞는 자리 없음",  # 문창귀인
        "조건에 맞는 자리 없음",  # 학당귀인
        "조건에 맞는 자리 없음",  # 암록
        "조건에 맞는 자리 없음",  # 금여
        "조건에 맞음 · 년주 경(庚)",  # 월덕귀인
        "조건에 맞음 · 월주 신(辛)",  # 천덕귀인
        "조건에 맞는 자리 없음",  # 삼기귀인
        "조건에 맞음 · 년주 오(午) / 월주 신(辛)",
        "조건에 맞는 자리 없음",  # 괴강살
        "조건에 맞는 자리 없음",  # 백호대살
        "조건에 맞는 자리 없음",  # 양인살
        "조건에 맞음 · 시주 진(辰)",  # 홍염살
        "조건에 맞음 · 년주 오(午) ↔ 일주 축(丑)",  # 귀문관살
    ]
    assert visible_results[:16] == expected, visible_results
    criteria = values.locator("small.marker-criterion")
    assert criteria.all_text_contents() == [
        "년주 오(午) 기준으로 묘(卯) 자리를 찾습니다.",
        "일주 축(丑) 기준으로 오(午) 자리를 찾습니다.",
        *[f"년주 오(午) 기준으로 {korean}({hanja}) 자리를 찾습니다."
          for hanja, korean in SPIRIT_TARGETS],
        "일간 己 → 지지 유(酉)", "일간 己 → 지지 유(酉)", "일간 己 → 지지 미(未)", "일간 己 → 지지 신(申)",
        "월지 巳 → 천간 경(庚)", "월지 巳 → 천간 신(辛)", "년·월·일 또는 월·일·시의 연속된 천간 기준",
        *[f"일주 己丑 기준 · {criterion}" for criterion in DAY_PILLAR_CRITERIA.values()],
        "일간 己 · 양간에만 적용", "일간 己 → 지지 진(辰)",
    ]
    criterion_layout = criteria.evaluate_all("""elements => elements.map(el => ({
        display: getComputedStyle(el).display,
        fontSize: parseFloat(getComputedStyle(el).fontSize),
        belowStatus: el.getBoundingClientRect().top >=
            el.parentElement.querySelector('span').getBoundingClientRect().bottom - 1
    }))""")
    assert all(item["display"] == "block" and item["belowStatus"]
               and item["fontSize"] >= 12 for item in criterion_layout), criterion_layout
    assert all(word not in panel.inner_text() for word in ("강도", "상위", "성공 확률"))
    return {"case": "actual_chart_complete", "passed": True, "rules": len(visible_results),
            "visible_results": visible_results, "criteria": criteria.all_text_contents(),
            "criterion_layout": criterion_layout}


def measure_panel(panel):
    return panel.evaluate("""el => {
        const box = el.getBoundingClientRect();
        const text = [...el.querySelectorAll('p, dt, dd, small, h4, h5, summary')].filter(node => node.offsetWidth);
        return {
            width: innerWidth, pageWidth: document.documentElement.scrollWidth,
            panelWidth: box.width, panelHeight: box.height,
            textOutside: text.some(node => {
                const bounds = node.getBoundingClientRect();
                const range = document.createRange(); range.selectNodeContents(node);
                return [...range.getClientRects()].some(rect => rect.width && rect.height &&
                    (rect.left < bounds.left - 1 || rect.right > bounds.right + 1));
            }),
            clipped: text.some(node => node.scrollHeight > node.clientHeight + 1 &&
                ['hidden', 'clip'].includes(getComputedStyle(node).overflowY)),
            color: getComputedStyle(el).color,
            paper: getComputedStyle(document.documentElement).backgroundColor
        };
    }""")


def inspect_marker_cards(page, reading):
    lead = page.locator("#natal-hits .marker-lead")
    expect(lead).to_be_visible()
    expect(lead.locator("h4")).to_have_text(reading["summary"]["headline"])
    expect(lead.locator("p")).to_have_text(reading["summary"]["text"])
    groups = page.locator("#natal-hits .marker-group")
    expect(groups.locator("h4")).to_have_text([g["title"] for g in reading["groups"]])
    for index, group in enumerate(reading["groups"]):
        cards = groups.nth(index).locator(".marker-card")
        expected = [
            ("h5", [item["title"] for item in group["items"]]),
            ("small", [f"전통 용어: {item['label']} · {item['pillar_label']}" for item in group["items"]]),
            ("p", [item["reading"] for item in group["items"]]),
        ]
        for selector, values in expected:
            elements = cards.locator(selector)
            expect(elements).to_have_text(values)
            assert all(el.is_visible() for el in elements.all())


def luminance(rgb):
    channels = [int(value) / 255 for value in rgb.removeprefix("rgb(").removesuffix(")").split(",")]
    linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels]
    return sum(v * weight for v, weight in zip(linear, (.2126, .7152, .0722)))


def marker_contrast(hits):
    # Resolve inherited/translucent-free backgrounds at the rendered nodes.
    pairs = hits.evaluate("""root => {
        const bg = node => {
            while (node && getComputedStyle(node).backgroundColor === "rgba(0, 0, 0, 0)") node = node.parentElement;
            return getComputedStyle(node).backgroundColor;
        };
        const pairs = [];
        for (const el of root.querySelectorAll("p, h4, h5, small")) {
            pairs.push([getComputedStyle(el).color, bg(el), 4.5]);
        }
        for (const el of root.querySelectorAll(".marker-lead, .marker-card")) {
            const border = getComputedStyle(el).borderInlineStartColor;
            pairs.push([border, bg(el), 3], [border, bg(el.parentElement), 3]);
        }
        return pairs;
    }""")
    for first, second, minimum in pairs:
        dark, light = sorted((luminance(first), luminance(second)))
        assert (light + .05) / (dark + .05) >= minimum, (first, second, minimum)


def summary_contrast(card):
    colors = card.evaluate("""el => ({
        background: getComputedStyle(el).backgroundColor,
        text: [...new Set([...el.querySelectorAll('h4, h5, p, summary')].map(n => getComputedStyle(n).color))]
    })""")

    background = luminance(colors["background"])
    ratios = []
    for color in colors["text"]:
        dark, light = sorted((background, luminance(color)))
        ratios.append((light + .05) / (dark + .05))
    return min(ratios)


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
    state = {"override": None, "hold": False, "held": []}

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

        def chart_transport(route):
            if state["hold"]:
                state["held"].append(route)
            elif state["override"] is not None:
                response = route.fetch()
                route.fulfill(response=response, json=deepcopy(state["override"]))
            else:
                route.fallback()

        page.route("**/api/chart", chart_transport)
        assert context.request.get(base + "/healthz").json()["version"] == "local-preview"
        page.goto(base)
        page.evaluate("document.fonts.ready")
        panel = page.locator("#natal-markers")

        def open_panel():
            open_chart_page(page, "markers")
            expect(panel).to_be_visible()
            if not panel.evaluate("el => el.open"):
                panel.locator("summary").click()
            expect(page.locator("#natal-marker-results")).to_be_visible()
            assert page.locator("#natal-marker-results h4").all_text_contents() == ["원진", "도화", "십이신살", "귀인·특수 신살"]
            assert page.locator("#natal-marker-results dt").all_text_contents() == LABELS

        def save(birth, clock, gender="unknown"):
            open_birth_form(page)
            page.locator("#display-name").fill("합성검토")
            page.locator("#birth-date").fill(birth)
            page.locator("#unknown-time").set_checked(not clock)
            if clock:
                page.locator("#birth-time").fill(clock)
            page.locator("#birth-zone").select_option("한국 시간")
            page.locator("#gender").select_option(gender)
            with page.expect_response(lambda r: urlsplit(r.url).path == "/api/chart") as response:
                page.locator("#save-button").click()
                if page.locator('[data-view="integrated"]').count():
                    open_reading_view(page, "today")
            assert response.value.status == 200
            result = response.value.json()
            expect(page.locator("#save-button")).to_be_enabled(timeout=20000)
            open_chart_page(page, "markers")
            assert not panel.evaluate("el => el.open")
            inspect_marker_cards(page, result["natal_marker_reading"])
            open_panel()
            return result

        def assert_cleared():
            expect(panel).to_be_hidden()
            expect(page.locator("#natal-hits")).to_be_empty()
            expect(page.locator("#natal-marker-results")).to_have_text("")
            expect(page.locator("#natal-coverage")).to_have_text("")
            assert not panel.evaluate("el => el.open")

        def next_view(view):
            page.evaluate("clearReadingCache()")
            with page.expect_response(lambda r: urlsplit(r.url).path == "/api/chart") as response:
                open_reading_view(page, view)
            assert response.value.status == 200
            expect(page.locator(f'[data-view="{view}"]')).to_be_enabled(timeout=20000)

        actual = save("1990-05-24", "07:30")
        assert actual["pillars"] == {"year": "庚午", "month": "辛巳", "day": "己丑", "time": "戊辰"}
        assert actual["natal_markers"] == evaluate_natal_markers(actual["pillars"])
        assert actual["natal_profile"] == build_natal_profile(actual["pillars"])
        expect(page.locator("#pillars .pillar-fact")).to_have_count(12)
        expect(page.locator("#natal-summary")).to_contain_text("일간 물상 · 기토")
        checks.append(inspect_complete_reading(page, panel))
        rationale = actual["natal_summary"]["lines"][-1]["detail"]
        assert "일간(토)이 강해 일간을 제어하는 목을 우선하고, 남은 후보 중 가중치가 가장 낮은 수" in rationale

        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            for width in (320, 390):
                page.set_viewport_size({"width": width, "height": 844})
                open_chart_page(page, "origin")
                card = page.locator(".natal-reading")
                expect(card.locator("h4")).to_have_text(actual["natal_summary"]["headline"])
                assert card.locator(".natal-reading-line > p").all_text_contents() == [
                    line["text"] for line in actual["natal_summary"]["lines"]]
                detail = card.locator(".natal-reading-line").last.locator("details.natal-reading-detail")
                toggle = detail.locator("summary")
                expect(toggle).to_have_text("왜 이 오행을 골랐나요?")
                assert toggle.bounding_box()["height"] >= 44
                expect(detail).to_have_js_property("open", False)
                expect(detail.locator("p")).to_be_hidden()
                toggle.click()
                expect(detail.locator("p")).to_be_visible()
                expect(detail.locator("p")).to_have_text(rationale)
                evidence = card.locator(":scope > details")
                expect(evidence.locator("summary")).to_have_text("세 줄의 계산 근거")
                evidence.locator("summary").click()
                assert evidence.locator("p").all_text_contents() == [
                    f"{line['label']} · {line['basis']}" for line in actual["natal_summary"]["lines"]]
                contrast = summary_contrast(card)
                assert contrast >= 4.5, (scheme, contrast)
                summary_geometry = measure_panel(card)
                assert summary_geometry["pageWidth"] <= width, summary_geometry
                assert not summary_geometry["textOutside"] and not summary_geometry["clipped"], summary_geometry
                evidence.locator("summary").click()
                toggle.click()
                panel.evaluate("el => el.open = false")
                open_chart_page(page, "markers")
                expect(panel.locator("summary")).to_have_text("판정 기준과 전체 34개 확인표 보기")
                expect(page.get_by_text("조건에 맞는 자리 없음", exact=True).first).to_be_hidden()
                assert "조건에 맞는 자리 없음" not in page.locator("#chart-page-markers").inner_text()
                inspect_marker_cards(page, actual["natal_marker_reading"])
                marker_contrast(page.locator("#natal-hits"))
                open_panel()
                assert panel.locator("dt:visible").count() == 34
                hits_layout = measure_panel(page.locator("#natal-hits"))
                assert not hits_layout["textOutside"] and not hits_layout["clipped"], hits_layout
                panel.scroll_into_view_if_needed()
                geometry = measure_panel(panel)
                assert geometry["pageWidth"] <= width, geometry
                assert not geometry["textOutside"] and not geometry["clipped"], geometry
                chart = measure_panel(page.locator("#chart-section"))
                assert not chart["textOutside"] and not chart["clipped"], chart
                layouts.append({"scheme": scheme, "summary_min_contrast": contrast, **geometry})
        page.emulate_media(color_scheme="light")
        page.set_viewport_size({"width": 390, "height": 844})
        assert "합성검토" not in panel.inner_text() and "1990-05-24" not in panel.inner_text()
        assert not panel.locator("input").count()
        screenshot_name = "natal-markers-mobile.png"
        panel.evaluate("el => el.open = false")
        page.locator("#chart-page-markers").screenshot(path=str(args.output / screenshot_name))

        im_sul = save("1985-01-23", "12:00", "male")
        assert im_sul["pillars"] == {"year": "甲子", "month": "丁丑", "day": "壬戌", "time": "丙午"}
        for label, status in (("괴강살", "조건에 맞는 자리 없음"), ("백호대살", "조건에 맞음")):
            value = page.locator("#natal-marker-results dd").nth(LABELS.index(label))
            expect(value.locator("span")).to_have_text(status)
            criterion = value.locator("small.marker-criterion")
            expect(criterion).to_be_visible()
            expect(criterion).to_have_text(f"일주 壬戌 기준 · {DAY_PILLAR_CRITERIA[label]}")
        checks.append({"case": "actual_im_sul_day_pillar_criteria", "passed": True})

        unknown = save("1988-03-02", "")
        assert unknown["natal_markers"]["coverage"]["missing_positions"] == ["time"]
        expect(page.locator("#pillars .pillar").last).to_have_text("시주미산출")
        assert sum(unknown["natal_profile"]["group_counts"].values()) == 5
        unknown_rules = unknown["natal_markers"]["rules"]
        assert all(rule["status"] == "insufficient_input" for rule in unknown_rules[:4])
        assert [rule["id"] for rule in unknown_rules[4:16] if rule["status"] == "detected"] == [
            "spirit_yeokma", "spirit_hwagae"]
        unknown_texts = page.locator("#natal-marker-results dd").all_text_contents()
        assert all("입력 부족" in text and "조건에 맞는 자리 없음" not in text
                   for text in unknown_texts[:4])
        assert sum("조건에 맞음" in text for text in unknown_texts[4:16]) == 2
        expect(page.locator("#natal-coverage")).to_contain_text("확인한 자리 년주·월주·일주.")
        checks.append({"case": "actual_unknown_hour_no_false_negative", "passed": True})

        boundary = save("1990-02-04", "")
        assert boundary["pillars"] == {"year": "", "month": "", "day": "庚子", "time": ""}
        assert boundary["natal_markers"]["coverage"]["missing_positions"] == ["year", "month", "time"]
        expect(page.locator("#natal-coverage")).to_contain_text("확인한 자리 일주.")
        expect(page.locator("#natal-marker-results dd").nth(1).locator("small")).to_have_text(
            "년주가 정해져야 기준 글자를 고를 수 있습니다.")
        expect(page.locator("#natal-marker-results dd").nth(3)).to_have_text("조건에 맞음 · 일주 자(子)")
        checks.append({"case": "actual_ipchun_unknown_year_month_hour", "passed": True,
                       "missing": ["year", "month", "time"]})

        month_boundary = save("1990-03-06", "")
        assert month_boundary["natal_markers"]["coverage"]["missing_positions"] == ["month", "time"]
        expect(page.locator("#natal-coverage")).to_contain_text("확인한 자리 년주·일주.")
        checks.append({"case": "actual_month_boundary_unknown_month_hour", "passed": True})

        # Injected chart fixture: every repeated position must survive rendering.
        repeated = deepcopy(actual)
        repeated["pillars"] = {"year": "甲子", "month": "乙未", "day": "甲子", "time": "乙未"}
        repeated["elements"] = {"목(木)": 4, "화(火)": 0, "토(土)": 2, "금(金)": 0, "수(水)": 2}
        repeated["natal_markers"] = evaluate_natal_markers(repeated["pillars"])
        repeated["natal_profile"] = build_natal_profile(repeated["pillars"])
        repeated["natal_marker_reading"] = build_natal_marker_reading(repeated["natal_markers"])
        state["override"] = repeated
        next_view("tomorrow")
        open_panel()
        first = page.locator("#natal-marker-results dd").first.inner_text()
        for text in ("년주 자(子) ↔ 월주 미(未)", "년주 자(子) ↔ 시주 미(未)",
                     "월주 미(未) ↔ 일주 자(子)", "일주 자(子) ↔ 시주 미(未)"):
            assert text in first
        page.set_viewport_size({"width": 320, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        checks.append({"case": "injected_repeated_positions_preserved", "passed": True, "wonjin_pairs": 4})

        # Check the remaining positive evidence shapes with synthetic pillar sets.
        # These fixtures enter through /api/chart, like the live preview response.
        for view, pillars, examples in (
            ("today", ("甲子", "戊辰", "庚戌", "乙酉"), {
                "삼기귀인": "천상삼기 · 년간 甲 → 월간 戊 → 일간 庚",
                "괴강살": "일주 경술(庚戌)", "양인살": "일간 庚 → 지지 유(酉)",
            }),
            ("tomorrow", ("甲辰", "丁卯", "甲辰", "壬申"), {
                "금여": "년주 진(辰) / 일주 진(辰)", "천덕귀인": "월지 卯 → 지지 신(申)",
                "백호대살": "일주 갑진(甲辰)",
            }),
            ("today", ("戊戌", "辛酉", "乙丑", "壬午"), {
                "문창귀인": "일간 乙 → 지지 오(午)", "학당귀인": "일간 乙 → 지지 오(午)",
                "암록": "일간 乙 → 지지 술(戌)", "귀문관살": "일주 축(丑) ↔ 시주 오(午) (인접)",
            }),
        ):
            fixture = deepcopy(actual)
            fixture["pillars"] = dict(zip(("year", "month", "day", "time"), pillars))
            fixture["natal_markers"] = evaluate_natal_markers(fixture["pillars"])
            fixture["natal_profile"] = build_natal_profile(fixture["pillars"])
            fixture["natal_marker_reading"] = build_natal_marker_reading(fixture["natal_markers"])
            state["override"] = fixture
            next_view(view)
            open_panel()
            for label, basis in examples.items():
                value = page.locator("#natal-marker-results dd").nth(LABELS.index(label))
                expect(value.locator("span")).to_have_text("조건에 맞음")
                expect(value).to_contain_text(basis)
                if label in DAY_PILLAR_CRITERIA:
                    expect(value.locator("small.marker-criterion")).to_have_text(
                        f"일주 {pillars[2]} 기준 · {DAY_PILLAR_CRITERIA[label]}")
                expect(page.locator("#natal-hits")).to_contain_text(label)
            geometry = measure_panel(panel)
            assert geometry["pageWidth"] <= 320 and not geometry["textOutside"] and not geometry["clipped"], geometry
        checks.append({"case": "injected_v4_detected_axes_and_adjacent_pairs", "passed": True})

        # A new tab clears the previous facts before its pending chart returns.
        state["override"] = None
        state["hold"] = True
        page.evaluate("clearReadingCache()")
        with page.expect_request(lambda r: urlsplit(r.url).path == "/api/chart"):
            open_reading_view(page, "tomorrow")
        assert_cleared()
        expect(page.locator("#natal-summary")).to_be_empty()
        assert len(state["held"]) == 1
        state["hold"] = False
        state["held"].pop().continue_()
        expect(page.locator('[data-view="tomorrow"]')).to_be_enabled(timeout=20000)
        open_panel()
        expect(page.locator("#natal-coverage")).to_contain_text("확인한 자리 년주·일주.")
        checks.append({"case": "tab_loading_clears_and_replaces_previous_marker_facts", "passed": True})

        legacy = deepcopy(actual)
        legacy.pop("natal_markers")
        state["override"] = legacy
        next_view("today")
        assert_cleared()
        expect(page.locator("#chart-section")).to_be_visible()
        checks.append({"case": "legacy_chart_keeps_chart_but_clears_marker_panel", "passed": True})

        for label in ("unknown_version", "partial_rules"):
            state["override"] = deepcopy(actual)
            next_view("tomorrow")
            open_panel()
            payload = deepcopy(actual)
            if label == "unknown_version":
                payload["natal_markers"]["schema_version"] = 99
            else:
                payload["natal_markers"]["rules"].pop()
            state["override"] = payload
            next_view("today")
            assert_cleared()
            checks.append({"case": f"injected_{label}_clears_marker_panel", "passed": True})

        state["override"] = None
        next_view("tomorrow")
        open_panel()
        open_delete_dialog(page)
        with page.expect_response(lambda r: r.request.method == "DELETE"
                                  and urlsplit(r.url).path == "/api/profile") as deletion:
            page.locator("#confirm-delete").click()
        assert deletion.value.status == 200
        expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
        assert_cleared()
        expect(page.locator("#natal-summary")).to_be_empty()
        assert context.request.get(base + "/api/session").json()["profile"] is None
        checks.append({"case": "actual_deletion_clears_marker_content_and_profile", "passed": True})
        browser_version = browser.version
        browser.close()

    assert not errors and not external, {"errors": errors, "external": external}
    assert source_hashes == fingerprints(), "Source changed during verification; rerun against one revision"
    report = {
        "source": "local Chromium; synthetic adult profiles and explicitly injected chart fixtures",
        "browser": browser_version, "physical_device_tested": False,
        "checks": checks, "layouts": layouts, "page_errors": errors, "external_requests": external,
        "source_sha256": source_hashes, "screenshot": screenshot_name,
    }
    (args.output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"checks": len(checks), "layouts": len(layouts), "page_errors": errors,
                      "external_requests": external, "output": str(args.output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
