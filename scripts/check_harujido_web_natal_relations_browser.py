"""Check natal-relation SVG arc rendering in a temporary loopback preview.

    python scripts/check_harujido_web_natal_relations_browser.py --output DIR
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from check_harujido_web_font_budget_browser import preview
from harujido_web_browser_forms import open_delete_dialog, open_reading_view, settle

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins"))
from hermes_ext.harujido.natal_marker_narrative import build_natal_marker_reading
from hermes_ext.harujido.natal_markers import evaluate_natal_markers
from hermes_ext.harujido.natal_profile import build_natal_profile
from hermes_ext.harujido.natal_relations import evaluate_natal_relations

PROFILE = {"display_name": "가상별명", "birth_date": "1992-03-08", "birth_time": "07:30",
           "gender": "female", "timezone": "Asia/Seoul"}
JS_PATH = "/assets/natal-relations.js"
CSS_PATH = "/assets/natal-relations.css"

DENSE_PILLARS = {"year": "甲寅", "month": "己巳", "day": "庚申", "time": "乙亥"}
REPEATED_PILLARS = {"year": "甲寅", "month": "丙寅", "day": "乙亥", "time": "丁亥"}
UNKNOWN_TIME_PILLARS = {"year": "甲子", "month": "己丑", "day": "丙寅", "time": ""}
ZERO_PILLARS = {"year": "甲子", "month": "丙子", "day": "丁巳", "time": "戊戌"}


def apply_fixture(base_chart, pillars):
    chart = deepcopy(base_chart)
    chart["pillars"] = dict(pillars)
    chart["natal_profile"] = build_natal_profile(pillars)
    chart["natal_markers"] = evaluate_natal_markers(pillars)
    chart["natal_marker_reading"] = build_natal_marker_reading(chart["natal_markers"])
    chart["natal_relations"] = evaluate_natal_relations(pillars)
    return chart


def luminance(rgb):
    nums = [float(v) for v in rgb.removeprefix("rgb(").removeprefix("rgba(").removesuffix(")").split(",")[:3]]
    linear = [(v / 255) / 12.92 if (v / 255) <= .04045 else (((v / 255) + .055) / 1.055) ** 2.4 for v in nums]
    return sum(v * w for v, w in zip(linear, (.2126, .7152, .0722)))


def contrast(first, second):
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + .05) / (dark + .05)


def check_geometry_and_contrast(page, width, scheme):
    report = page.evaluate("""() => {
      const origin = document.getElementById('chart-page-origin');
      const pillars = document.getElementById('pillars');
      const cells = [...pillars.querySelectorAll(':scope > .pillar')];
      const stemBand = document.getElementById('natal-rel-stem-band');
      const branchBand = document.getElementById('natal-rel-branch-band');
      const stemTile = cells[0].querySelector('strong .ch:first-child')?.getBoundingClientRect();
      const branchTile = cells[0].querySelector('strong .ch:last-child')?.getBoundingClientRect();
      const fact = cells[0].querySelector('.pillar-fact')?.getBoundingClientRect();
      const pillRects = [...document.querySelectorAll('.natal-rel-pill-bg')].map(el => {
        const r = el.getBoundingClientRect();
        return {id: el.closest('.natal-rel-arc')?.dataset.relId, band: el.closest('.natal-rel-band')?.id,
                left: r.left, right: r.right, top: r.top, bottom: r.bottom};
      });
      const paper = getComputedStyle(document.documentElement).backgroundColor;
      const chipChecks = [...document.querySelectorAll('.natal-rel-chip')].map(el => ({
        text: getComputedStyle(el).color, bg: getComputedStyle(el).backgroundColor,
        h: el.getBoundingClientRect().height,
        right: el.getBoundingClientRect().right,
      }));
      const arcChecks = [...document.querySelectorAll('.natal-rel-path')].map(el => ({
        stroke: getComputedStyle(el).stroke,
      }));
      const detail = document.querySelector('.natal-rel-detail');
      return {
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: innerWidth,
        stemBottom: stemBand ? stemBand.getBoundingClientRect().bottom : null,
        stemTileTop: stemTile ? stemTile.top : null,
        branchTop: branchBand ? branchBand.getBoundingClientRect().top : null,
        branchBottom: branchBand ? branchBand.getBoundingClientRect().bottom : null,
        branchTileBottom: branchTile ? branchTile.bottom : null,
        factTop: fact ? fact.top : null,
        pillRects, paper, chipChecks, arcChecks,
        detailColor: detail ? getComputedStyle(detail).color : null,
        detailBg: detail ? getComputedStyle(detail).backgroundColor : null,
        originWidth: origin.getBoundingClientRect().width,
      };
    }""")
    assert report["scrollWidth"] <= width, (width, scheme, report["scrollWidth"])
    if report["stemBottom"] is not None:
        assert report["stemBottom"] <= report["stemTileTop"] + 2, report
    if report["branchTop"] is not None:
        assert report["branchTop"] >= report["branchTileBottom"] - 2, report
        assert report["branchBottom"] <= report["factTop"] + 2, report

    pills = report["pillRects"]
    for i in range(len(pills)):
        for j in range(i + 1, len(pills)):
            a, b = pills[i], pills[j]
            if a["band"] != b["band"]:
                continue
            overlap = not (a["right"] <= b["left"] + 0.5 or b["right"] <= a["left"] + 0.5
                           or a["bottom"] <= b["top"] + 0.5 or b["bottom"] <= a["top"] + 0.5)
            assert not overlap, (width, scheme, a, b)

    for chip in report["chipChecks"]:
        assert chip["h"] >= 44, chip
        assert chip["right"] <= width + 1, (width, chip)
        assert contrast(chip["text"], chip["bg"]) >= 4.5, (width, scheme, chip)
    for arc in report["arcChecks"]:
        assert contrast(arc["stroke"], report["paper"]) >= 3.0, (width, scheme, arc, report["paper"])
    assert contrast(report["detailColor"], report["detailBg"]) >= 4.5, (width, scheme, report["detailColor"], report["detailBg"])


def check_hit_targets(page, width, scheme):
    # Finding #1: every dot center and pill center must resolve to its own arc ID.
    mismatches = page.evaluate("""() => {
      const bad = [];
      for (const node of document.querySelectorAll('.natal-rel-dot, .natal-rel-pill-bg')) {
        node.scrollIntoView({block: 'center', inline: 'nearest'});
        const rect = node.getBoundingClientRect();
        const cx = rect.left + rect.width / 2;
        const cy = rect.top + rect.height / 2;
        const expected = node.closest('.natal-rel-arc')?.dataset.relId;
        const actual = document.elementFromPoint(cx, cy)?.closest('.natal-rel-arc')?.dataset.relId || null;
        if (actual !== expected) bad.push({expected, actual, cls: node.getAttribute('class'), cx, cy});
      }
      return bad;
    }""")
    assert not mismatches, (width, scheme, mismatches)


def check_focus_contrast(page, focused_id, width, scheme):
    # Finding #3: compute alpha-composited contrast for the focused dimmed arc and unfocused dimmed pills.
    data = page.evaluate("""focusedId => {
      const parseColor = str => {
        const m = str.match(/rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?\\)/);
        if (!m) return null;
        return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
      };
      const blend = (fg, bg, opacity) => {
        const a = fg[3] * opacity;
        return `rgb(${Math.round(fg[0] * a + bg[0] * (1 - a))}, ${Math.round(fg[1] * a + bg[1] * (1 - a))}, ${Math.round(fg[2] * a + bg[2] * (1 - a))})`;
      };
      const effOpacity = el => {
        let o = 1;
        while (el && el.nodeType === 1) {
          o *= parseFloat(getComputedStyle(el).opacity || '1');
          el = el.parentElement;
        }
        return o;
      };
      const paper = parseColor(getComputedStyle(document.documentElement).backgroundColor);
      const focusedArc = document.querySelector(`.natal-rel-arc[data-rel-id="${focusedId}"]`);
      const focusedPillBg = focusedArc.querySelector('.natal-rel-pill-bg');
      const focusedPillText = focusedArc.querySelector('.natal-rel-pill-text');
      const unfocusedDimmed = [...document.querySelectorAll('.natal-rel-arc.is-dimmed')]
        .filter(arc => arc.dataset.relId !== focusedId)
        .map(arc => {
          const text = arc.querySelector('.natal-rel-pill-text');
          return {
            id: arc.dataset.relId,
            textColor: blend(parseColor(getComputedStyle(text).fill), paper, effOpacity(text)),
          };
        });
      return {
        paper: blend(paper, paper, 1),
        outlineStyle: getComputedStyle(focusedPillBg).outlineStyle,
        outlineWidth: parseFloat(getComputedStyle(focusedPillBg).outlineWidth),
        outlineColor: blend(parseColor(getComputedStyle(focusedPillBg).outlineColor), paper, effOpacity(focusedPillBg)),
        focusedTextColor: blend(parseColor(getComputedStyle(focusedPillText).fill), paper, effOpacity(focusedPillText)),
        unfocusedDimmed,
      };
    }""", focused_id)
    assert data["outlineStyle"] != "none" and data["outlineWidth"] >= 3, (width, scheme, data)
    assert contrast(data["outlineColor"], data["paper"]) >= 3.0, (width, scheme, data)
    assert contrast(data["focusedTextColor"], data["paper"]) >= 4.5, (width, scheme, data)
    for item in data["unfocusedDimmed"]:
        assert contrast(item["textColor"], data["paper"]) >= 4.5, (width, scheme, item, data["paper"])


def open_origin_chart(context, base, fixture_fn=None, *, hold_assets=None, hold_css_only=None, abort_css=False):
    page = context.new_page()
    requests, errors, console_errors, external = [], [], [], []

    def route_all(route):
        url = route.request.url
        if not url.startswith((base + "/", "data:", "blob:")):
            external.append(url)
            route.abort()
            return
        path = urlsplit(url).path
        if abort_css and path == CSS_PATH:
            route.abort()
            return
        if hold_css_only is not None and path == CSS_PATH:
            hold_css_only.append(route)
            return
        if hold_assets is not None and path in (JS_PATH, CSS_PATH):
            hold_assets.append(route)
            return
        if fixture_fn is not None and path == "/api/chart":
            response = route.fetch()
            body = fixture_fn(response.json())
            route.fulfill(response=response, json=body)
            return
        route.continue_()

    context.route("**/*", route_all)
    page.on("request", lambda r: requests.append(urlsplit(r.url).path))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

    page.goto(base, wait_until="networkidle")
    assert JS_PATH not in requests and CSS_PATH not in requests, "Anonymous home must not load relation assets"
    session = context.request.get(base + "/api/session").json()
    saved = context.request.put(base + "/api/profile", data=PROFILE, headers={"X-CSRF-Token": session["csrf"]})
    assert saved.ok, saved.text()
    page.goto(base, wait_until="networkidle")
    expect(page.locator("#reading-panel")).to_be_visible(timeout=30000)
    # Returning landing stays on integrated tab; relation assets must still not be requested.
    if page.locator('[data-view="integrated"]').count():
        expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        assert JS_PATH not in requests and CSS_PATH not in requests, "Integrated tab must not load relation assets"
        open_reading_view(page, "today")
    expect(page.locator("#chart-section")).to_be_visible(timeout=30000)
    return page, requests, errors, console_errors, external


def delete_profile(page):
    open_delete_dialog(page)
    page.locator("#confirm-delete").click()
    expect(page.locator("#status")).to_have_text("출생정보를 삭제했습니다.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    out = parser.parse_args().output
    out.mkdir(parents=True, exist_ok=True)

    with preview() as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch()

        # 1. Dense multi-relation chart across 320, 390, 1280 and light/dark
        for width, scheme in ((320, "light"), (320, "dark"), (390, "light"), (390, "dark"), (1280, "light"), (1280, "dark")):
            context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme)
            page, _, errors, console_errors, external = open_origin_chart(
                context, base, fixture_fn=lambda c: apply_fixture(c, DENSE_PILLARS),
            )
            expect(page.locator("#natal-relations")).to_be_visible(timeout=15000)
            expect(page.locator("#natal-rel-stem-band svg .natal-rel-arc")).to_have_count(3)
            expect(page.locator("#natal-rel-branch-band svg .natal-rel-arc")).to_have_count(9)
            settle(page)
            check_geometry_and_contrast(page, width, scheme)
            page.locator("#chart-section").scroll_into_view_if_needed()
            settle(page)
            check_hit_targets(page, width, scheme)
            # Physically click the year endpoint dot of stem:tiangan_chong:year-day (Finding #1).
            dot = page.locator('.natal-rel-arc[data-rel-id="stem:tiangan_chong:year-day"] .natal-rel-dot').first
            dot.scroll_into_view_if_needed()
            box = dot.bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            expect(page.locator('.natal-rel-arc[data-rel-id="stem:tiangan_chong:year-day"]')).to_have_attribute("aria-pressed", "true")
            expect(page.locator(".natal-rel-detail")).to_contain_text("천간충")
            page.keyboard.press("Escape")
            expect(page.locator(".natal-rel-detail")).to_have_class("natal-rel-detail is-idle")
            page.locator("#chart-section .section-top h3").hover()
            settle(page)
            page.locator("#chart-page-origin").screenshot(path=out / f"dense-{width}-{scheme}-idle.png")

            # Click a 3-pillar trio chip (인사신 형)
            trio_chip = page.locator('.natal-rel-chip[data-rel-id="branch:xing:year-month-day"]')
            trio_chip.click()
            expect(trio_chip).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#pillars > .pillar.is-rel-linked")).to_have_count(3)
            expect(page.locator("#pillars > .pillar.is-rel-dimmed")).to_have_count(1)
            expect(page.locator(".natal-rel-detail")).to_contain_text("지지 형(인사신)")
            expect(page.locator(".natal-rel-detail")).to_contain_text("인(寅)·사(巳)·신(申)")
            settle(page)
            check_geometry_and_contrast(page, width, scheme)
            page.locator("#chart-section .section-top h3").hover()
            settle(page)
            page.locator("#chart-page-origin").screenshot(path=out / f"dense-{width}-{scheme}-selected-trio.png")

            # Finding #3: real keyboard focus (Tab / Shift+Tab) onto a dimmed arc while trio is selected.
            dimmed_stem = page.locator('.natal-rel-arc[data-rel-id="stem:tiangan_he:year-month"]')
            dimmed_stem.focus()
            page.keyboard.press("Tab")
            page.keyboard.press("Shift+Tab")
            settle(page)
            check_focus_contrast(page, "stem:tiangan_he:year-month", width, scheme)
            if width == 390:
                page.locator("#chart-page-origin").screenshot(path=out / f"dense-{width}-{scheme}-tab-focus.png")

            # Finding #5: resize viewport while an SVG arc has focus and confirm focus + Enter stay intact.
            if width == 390 and scheme == "light":
                page.set_viewport_size({"width": 400, "height": 900})
                settle(page)
                focused_after = page.evaluate("() => document.activeElement?.closest?.('.natal-rel-arc')?.dataset?.relId || null")
                assert focused_after == "stem:tiangan_he:year-month", focused_after
                page.keyboard.press("Enter")
                expect(page.locator('.natal-rel-arc[data-rel-id="stem:tiangan_he:year-month"]')).to_have_attribute("aria-pressed", "true")
                page.set_viewport_size({"width": 390, "height": 900})
                settle(page)

            # Click a 2-pillar stem arc via keyboard
            stem_arc = page.locator('.natal-rel-arc[data-rel-id="stem:tiangan_chong:year-day"]')
            stem_arc.focus()
            stem_arc.press("Enter")
            expect(stem_arc).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#pillars > .pillar.is-rel-linked")).to_have_count(2)
            expect(page.locator(".natal-rel-detail")).to_contain_text("천간충")
            expect(page.locator(".natal-rel-detail")).to_contain_text("갑(甲)·경(庚)")

            if width == 1280:
                page.locator("#chart-page-origin").screenshot(path=out / f"dense-{width}-{scheme}-selected-stem.png")
                branch_chip = page.locator('.natal-rel-chip[data-rel-id="branch:liu_he:year-time"]')
                branch_chip.hover()
                expect(page.locator(".natal-rel-detail")).to_contain_text("지지 육합")
                # Move pointer to the neutral section heading so it cannot land on another chip/arc.
                page.locator("#chart-section .section-top h3").hover()
                expect(page.locator(".natal-rel-detail")).to_contain_text("천간충")

            page.keyboard.press("Escape")
            expect(page.locator("#pillars > .pillar.is-rel-linked")).to_have_count(0)
            expect(page.locator(".natal-rel-detail")).to_have_class("natal-rel-detail is-idle")
            assert not errors and not console_errors and not external, (errors, console_errors, external)
            print(f"PASS dense {width} {scheme}")
            context.close()

        # 2. Unknown birth time (3 pillars, 시주 미산출)
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        page, _, errors, console_errors, external = open_origin_chart(
            context, base, fixture_fn=lambda c: apply_fixture(c, UNKNOWN_TIME_PILLARS),
        )
        expect(page.locator("#natal-relations")).to_be_visible(timeout=15000)
        expect(page.locator("#pillars .pillar").last).to_have_text("시주미산출")
        settle(page)
        alignment = page.evaluate("""() => {
          const pillars = document.getElementById('pillars');
          const pRect = pillars.getBoundingClientRect();
          const cells = [...pillars.querySelectorAll(':scope > .pillar')];
          const centers = cells.map(c => (c.getBoundingClientRect().left + c.getBoundingClientRect().width / 2) - pRect.left);
          const dots = [...document.querySelectorAll('.natal-rel-arc')].map(arc => {
            const id = arc.dataset.relId;
            const xs = [...arc.querySelectorAll('.natal-rel-dot')].map(d => parseFloat(d.getAttribute('cx')));
            return {id, xs};
          });
          return {centers, dots};
        }""")
        pos_map = {"year": 0, "month": 1, "day": 2}
        for item in alignment["dots"]:
            positions = item["id"].split(":")[2].split("-")
            assert "time" not in positions, item
            for pos, x in zip(positions, item["xs"], strict=True):
                assert abs(x - alignment["centers"][pos_map[pos]]) <= 2.0, (item, alignment["centers"])
        check_geometry_and_contrast(page, 390, "light")
        page.locator("#chart-section").scroll_into_view_if_needed()
        settle(page)
        page.locator("#chart-page-origin").screenshot(path=out / "unknown-time-390-light.png")
        assert not errors and not console_errors and not external, (errors, console_errors, external)
        print("PASS unknown time (3 pillars) alignment")
        context.close()

        # 3. Zero-relation chart
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        page, requests, errors, console_errors, external = open_origin_chart(
            context, base, fixture_fn=lambda c: apply_fixture(c, ZERO_PILLARS),
        )
        settle(page)
        expect(page.locator("#natal-rel-stem-band")).to_have_count(0)
        expect(page.locator("#natal-rel-branch-band")).to_have_count(0)
        expect(page.locator("#natal-relations")).to_have_count(0)
        assert JS_PATH not in requests and CSS_PATH not in requests
        assert not page.locator("#pillars").evaluate("el => el.classList.contains('has-rel-stem') || el.classList.contains('has-rel-branch')")
        page.locator("#chart-section").scroll_into_view_if_needed()
        settle(page)
        page.locator("#chart-page-origin").screenshot(path=out / "zero-relations-390-light.png")
        assert not errors and not console_errors and not external, (errors, console_errors, external)
        print("PASS zero-relation chart leaves no gap or asset request")
        context.close()

        # 4. Deletion clears SVG, selection, and CSS vars
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        page, _, errors, console_errors, external = open_origin_chart(
            context, base, fixture_fn=lambda c: apply_fixture(c, DENSE_PILLARS),
        )
        expect(page.locator("#natal-relations")).to_be_visible(timeout=15000)
        page.locator(".natal-rel-chip").first.click()
        expect(page.locator("#pillars > .pillar.is-rel-linked")).to_have_count(2)
        delete_profile(page)
        expect(page.locator("#natal-rel-stem-band")).to_have_count(0)
        expect(page.locator("#natal-rel-branch-band")).to_have_count(0)
        expect(page.locator("#natal-relations")).to_have_count(0)
        expect(page.locator(".is-rel-linked, .is-rel-dimmed")).to_have_count(0)
        assert not page.locator("#pillars").evaluate("el => el.style.getPropertyValue('--rel-stem-h') || el.style.getPropertyValue('--rel-branch-h')")
        assert not errors and not console_errors and not external, (errors, console_errors, external)
        print("PASS deletion clears SVG, selection, and spacing vars")
        context.close()

        # 5. Late module/CSS load after deletion must not remount anything
        held = []
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        page, _, errors, console_errors, external = open_origin_chart(
            context, base, fixture_fn=lambda c: apply_fixture(c, DENSE_PILLARS), hold_assets=held,
        )
        assert held, "Relation module should have been requested"
        delete_profile(page)
        for route in held:
            route.continue_()
        page.wait_for_load_state("networkidle")
        settle(page)
        expect(page.locator("#natal-relations")).to_have_count(0)
        expect(page.locator("#natal-rel-stem-band")).to_have_count(0)
        expect(page.locator("#natal-rel-branch-band")).to_have_count(0)
        assert not errors and not console_errors and not external, (errors, console_errors, external)
        print("PASS late load after deletion mounts nothing")
        context.close()

        # 6. Finding #2: CSS-only failure leaves chart untouched and retries on next entry.
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        css_state = {"abort": True}
        page = context.new_page()
        errors, external = [], []

        def retry_route(route):
            url = route.request.url
            if not url.startswith((base + "/", "data:", "blob:")):
                external.append(url)
                route.abort()
                return
            path = urlsplit(url).path
            if css_state["abort"] and path == CSS_PATH:
                route.abort()
                return
            if path == "/api/chart":
                res = route.fetch()
                route.fulfill(response=res, json=apply_fixture(res.json(), DENSE_PILLARS))
                return
            route.continue_()

        context.route("**/*", retry_route)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base, wait_until="networkidle")
        session = context.request.get(base + "/api/session").json()
        assert context.request.put(base + "/api/profile", data=PROFILE, headers={"X-CSRF-Token": session["csrf"]}).ok
        page.goto(base, wait_until="networkidle")
        expect(page.locator("#reading-panel")).to_be_visible(timeout=30000)
        if page.locator('[data-view="integrated"]').count():
            expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
            open_reading_view(page, "today")
        expect(page.locator("#chart-section")).to_be_visible(timeout=30000)
        page.wait_for_timeout(300)
        settle(page)
        expect(page.locator("#natal-relations-css")).to_have_count(0)
        expect(page.locator("#natal-rel-stem-band")).to_have_count(0)
        expect(page.locator("#natal-rel-branch-band")).to_have_count(0)
        expect(page.locator("#natal-relations")).to_have_count(0)
        assert not page.locator("#pillars").evaluate("el => el.classList.contains('has-rel-stem') || el.classList.contains('has-rel-branch')")
        expect(page.locator("#chart-section")).to_be_visible()
        # Re-enable CSS and navigate away & back to verify retry succeeds.
        css_state["abort"] = False
        open_reading_view(page, "tomorrow")
        expect(page.locator("#natal-relations")).to_be_visible(timeout=15000)
        expect(page.locator("#natal-rel-stem-band svg .natal-rel-arc")).to_have_count(3)
        assert not errors and not external, (errors, external)
        print("PASS CSS failure cleans up and retries on next chart draw")
        context.close()

        # 7. Finding #2: CSS-only held while JS finishes, then deleted before CSS arrives.
        held_css = []
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        page, _, errors, console_errors, external = open_origin_chart(
            context, base, fixture_fn=lambda c: apply_fixture(c, DENSE_PILLARS), hold_css_only=held_css,
        )
        expect(page.locator("#natal-relations-css")).to_have_count(1)
        assert held_css, "CSS request should have been held"
        delete_profile(page)
        for route in held_css:
            route.continue_()
        page.wait_for_load_state("networkidle")
        settle(page)
        expect(page.locator("#natal-relations")).to_have_count(0)
        expect(page.locator("#natal-rel-stem-band")).to_have_count(0)
        expect(page.locator("#natal-rel-branch-band")).to_have_count(0)
        assert not errors and not console_errors and not external, (errors, console_errors, external)
        print("PASS CSS-only late load after deletion mounts nothing")
        context.close()

        # 8. Finding #4: repeated branches produce unique chip text and aria-label.
        context = browser.new_context(viewport={"width": 390, "height": 900}, color_scheme="light")
        page, _, errors, console_errors, external = open_origin_chart(
            context, base, fixture_fn=lambda c: apply_fixture(c, REPEATED_PILLARS),
        )
        expect(page.locator("#natal-relations")).to_be_visible(timeout=15000)
        chip_names = page.locator(".natal-rel-chip").evaluate_all(
            "els => els.map(el => ({text: el.textContent.trim(), aria: el.getAttribute('aria-label')}))"
        )
        assert len(chip_names) == 9, chip_names
        assert len({c["text"] for c in chip_names}) == len(chip_names), chip_names
        assert len({c["aria"] for c in chip_names}) == len(chip_names), chip_names
        assert not errors and not console_errors and not external, (errors, console_errors, external)
        print("PASS repeated-branch chips have unique labels and accessible names")
        context.close()

        browser.close()


if __name__ == "__main__":
    main()
