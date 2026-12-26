"""Check the free reading against synthetic charts in a local browser.

Use the five-engine test environment with HARUJIDO_EPHEMERIS_PATH set. The
loopback preview fixes the reading date in 2026 and uses a temporary database.
Write screenshots outside the source tree with --output.
"""
import argparse
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from check_harujido_web_font_budget_browser import preview
from harujido_web_browser_forms import open_birth_form

# The first two pairs share top poles but have majorities in different
# chapters. Additional cases match the actual verdicts, even on the same day pillar.
CASES = (
    ("a", "가람", "1986-07-14", "09:21", "己未", 2028, 1, 6),
    ("b", "나래", "1992-06-02", "07:11", "己酉", 2031, 3, 4),
    ("c", "다온", "1990-06-06", "", "壬寅", None, 8, 11),
    ("d", "라온", "1988-12-30", "12:30", "己未", 2036, 1, 6),
    ("e", "마루", "1989-10-26", "12:30", "己未", 2033, 1, 6),
    ("f", "나래", "1992-06-02", "06:11", "己酉", 2031, 3, 4),
    ("g", "라온", "1988-12-30", "22:30", "己未", 2036, 1, 6),
    ("h", "마루", "1989-04-29", "12:30", "己未", 2031, 1, 6),
)


def register(page, name, date, clock):
    open_birth_form(page)
    page.locator("#display-name").fill(name)
    page.locator("#birth-date").fill(date)
    page.locator("#gender").select_option("female")
    page.locator("#unknown-time").set_checked(not clock)
    if clock:
        page.locator("#birth-time").fill(clock)
        page.locator("#city-preset").select_option("서울")
    with page.expect_response("**/api/readings/integrated") as report, page.expect_response("**/api/chart") as chart:
        page.locator("#save-button").click()
    assert report.value.ok and chart.value.ok
    return report.value.json(), chart.value.json()


def capture(page, path):
    page.evaluate("document.fonts.ready")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path.name
    page.screenshot(path=path, animations="disabled")


def check_case(page, base, case, output):
    key, name, date, clock, pillar, change, clash, harmony = case
    page.goto(base)
    report, chart = register(page, name, date, clock)
    assert chart["pillars"]["day"] == pillar
    if clock:
        assert report["used_count"] == 5, "Enable the local DE440s kernel for the matching pair"
    lead = report["lead"]
    fact = page.locator("#reading-lead").get_by_text(lead["personal_fact"], exact=True)
    assert pillar in lead["personal_fact"]
    conclusion = page.locator("#reading-lead .lead-conclusion")
    expect(conclusion).to_have_text(lead["conclusion"])
    expect(fact).to_be_visible()
    frame = page.locator("#time-frame")
    expect(frame).to_contain_text("丁未")
    notice = page.locator("#new-year-notice-link")
    expect(notice).to_be_visible()
    expect(notice).to_have_attribute("href", "/2027")
    expect(page.locator("#reading-lead .lead-boundary")).to_be_hidden()
    capture(page, output / f"{key}-top.png")
    dock_top = page.locator("#bottom-menu").bounding_box()["y"]
    for node in (conclusion, fact):
        box = node.bounding_box()
        assert 0 <= box["y"] < box["y"] + box["height"] <= dock_top, (key, box, dock_top)

    assert chart["time_frame"]["next_change_year"] == change
    annual = chart["time_frame"]["annual"]
    assert annual["year"] == 2027 and annual["pillar"] == "丁未"
    assert annual["clash_months"] == [clash] and annual["harmony_months"] == [harmony]
    expect(page.locator("#time-frame-clash")).to_contain_text("2028년 1월" if clash == 1 else f"{clash}월")
    expect(page.locator("#time-frame-harmony")).to_contain_text(f"{harmony}월")
    intro = chart["premium_intro"]
    if clock:
        cycle, = chart["dayun"]["cycles"]
        current = page.locator("#time-frame-current")
        expect(current).to_contain_text(cycle["pillar"])
        expect(current).to_contain_text(f"{cycle['start_year']}~{cycle['end_year']}년")
        expect(page.locator("#time-frame-next")).to_contain_text(f"{change}년")
        assert intro["status"] == "ready" and len(intro["paragraphs"]) == 1
    else:
        expect(page.locator("#time-frame-current, #time-frame-next")).to_have_count(0)
        expect(page.locator("#time-frame-dayun-reason")).to_contain_text("출생시각")
        assert intro["status"] == "unavailable" and intro["paragraphs"] == []
    frame.evaluate("el => scrollBy({top: el.getBoundingClientRect().top - 16, behavior: 'instant'})")
    capture(page, output / f"{key}-time.png")
    notice.scroll_into_view_if_needed()
    expect(notice).to_be_in_viewport(ratio=1)
    assert notice.bounding_box()["height"] >= 44 - 0.01
    capture(page, output / f"{key}-preview.png")
    card = page.locator("#premium-interest").bounding_box()
    assert 0 <= card["y"] < card["y"] + card["height"] <= dock_top, (key, card, dock_top)
    for copy in (page.locator("#integrated-result").text_content(), page.locator("#premium-interest").text_content()):
        assert not any(word in copy for word in ("조심", "위험", "흉", "액운", "불길", "손해", "경고"))
    theme_blocks = [ch["paragraph_blocks"][0] for ch in report["chapters"] if ch["group"] == "themes"]
    # A theme without evidence has no chapter, as with a birth date that has no time.
    themes = [theme for theme in report["themes"] if theme["claims"]]
    assert [ch["id"] for ch in report["chapters"] if ch["group"] == "themes"] == [theme["id"] for theme in themes]
    poles = []
    for block, theme in zip(theme_blocks, themes, strict=True):
        by_method = {}
        for claim in theme["claims"]:
            by_method.setdefault(claim["method"], set()).add(claim["pole"])
        votes = Counter(next(iter(ps)) for ps in by_method.values() if len(ps) == 1)
        peak = max(votes.values(), default=0)
        leaders = [p for p in votes if votes[p] == peak]
        poles.append(leaders[0] if len(leaders) == 1 else None)
        assert block.get("top_pole") == (poles[-1] if peak * 2 > len(by_method) else None), block
        assert not block["headline"].endswith(" 쪽") and not block["reading"].endswith("편에 가까워요."), block
        if len(leaders) == 1 and peak * 2 <= len(by_method):
            assert block["mode"] == "divided" and block["headline"] == "여러 방향", block
        elif block["mode"] == "tie":
            assert block["headline"] == "갈림", block
            options = block["tie_options"]
            named = block["reading"] if len(options) == 2 else block["basis_line"]
            assert all(opt["label"] in named for opt in options), block
    return {
        "poles": poles,
        "headlines": [block["headline"] for block in theme_blocks],
        "conclusion": lead["conclusion"], "fact": lead["personal_fact"], "frame": frame.inner_text(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    results, errors = [], []
    with preview() as base, sync_playwright() as playwright, playwright.chromium.launch() as browser:
        def local_only(route):
            if urlsplit(route.request.url).netloc == urlsplit(base).netloc:
                route.continue_()
            else:
                errors.append("off-site request")
                route.abort()

        for case in CASES:
            with browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                     has_touch=True, locale="ko-KR", timezone_id="Asia/Seoul",
                                     reduced_motion="reduce", service_workers="block") as context:
                context.route("**/*", local_only)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                results.append(check_case(page, base, case, output))
    a, b, _, d, e, f, g, h = results
    assert not errors, errors
    for first, second in ((a, b), (d, e), (a, f), (g, h)):
        assert first["poles"] == second["poles"] and len(first["poles"]) == 4
        assert first["fact"] != second["fact"] and first["frame"] != second["frame"]
    for first, second in ((a, b), (d, e)):
        assert first["headlines"] != second["headlines"] and first["conclusion"] != second["conclusion"]
    for first, second in ((a, f), (g, h)):
        assert first["headlines"] == second["headlines"] and first["conclusion"] == second["conclusion"]
    assert "갑자" in d["fact"] and "갑술" in e["fact"]
    assert "갑자" in g["fact"] and "무진" in h["fact"]
    print("PASS – eight real readings, two matching and two divided pairs, distinct facts and dates, 24 screenshots")


if __name__ == "__main__":
    main()
