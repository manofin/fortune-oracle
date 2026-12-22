"""Check the one-question-per-screen entry wizard in a temporary loopback preview.

Uses synthetic adult profiles only. No production server, external request, or
real birth record is allowed. All generated files go inside --output.
Run with HARUJIDO_WEB_BIRTH_LOCATION_ENABLED=0 and =1 to check both payloads.
"""

import argparse
import json
from itertools import product
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

from harujido_web_browser_forms import open_delete_dialog, open_reading_view, open_birth_form

from check_harujido_web_client_state_browser import expect_share_card_rendered


LOCATION_KEYS = {"birthplace_text", "latitude", "longitude", "birth_place"}
SOLAR_KEYS = {"use_true_solar_time", "solar_longitude"}


def assert_city_catalog(page):
    preset = page.locator("#city-preset")
    major = page.locator("#wizard-cities button").all_text_contents()
    assert major == "서울 부산 대구 인천 광주 대전 울산 세종 수원 창원 청주 제주".split()
    domestic, overseas = page.locator("#wizard-city-select optgroup").evaluate_all("""groups =>
      groups.map(group => [...group.children].map(option => option.label))""")
    assert 55 <= len(domestic) <= 70 and {"강릉", "전주"} <= set(domestic)
    assert domestic == sorted(domestic) and overseas == sorted(overseas)
    names = [*major, *domestic, *overseas]
    assert len(names) == len(set(names))
    cities = preset.locator("optgroup option").evaluate_all("""options => options.map(option => [
      option.label, Number(option.dataset.lat), Number(option.dataset.lon), option.dataset.zone
    ])""")
    assert [row[0] for row in cities] == names
    assert all(33 <= lat <= 39 and 124 <= lon <= 132 and zone == "Asia/Seoul"
               for name, lat, lon, zone in cities if name in domestic)
    # Profiles saved by the original picker must still match their exact coordinates.
    original_cities = [
        ["서울", 37.57, 126.98, "Asia/Seoul"],
        ["부산", 35.18, 129.08, "Asia/Seoul"],
        ["대구", 35.87, 128.60, "Asia/Seoul"],
        ["인천", 37.46, 126.71, "Asia/Seoul"],
        ["광주", 35.16, 126.85, "Asia/Seoul"],
        ["대전", 36.35, 127.38, "Asia/Seoul"],
        ["울산", 35.54, 129.31, "Asia/Seoul"],
        ["수원", 37.26, 127.03, "Asia/Seoul"],
        ["청주", 36.64, 127.49, "Asia/Seoul"],
        ["전주", 35.82, 127.15, "Asia/Seoul"],
        ["춘천", 37.88, 127.73, "Asia/Seoul"],
        ["제주", 33.50, 126.53, "Asia/Seoul"],
        ["도쿄", 35.69, 139.69, "Asia/Tokyo"],
        ["베이징", 39.90, 116.41, "Asia/Shanghai"],
        ["상하이", 31.23, 121.47, "Asia/Shanghai"],
        ["타이베이", 25.03, 121.57, "Asia/Taipei"],
        ["뉴욕", 40.71, -74.01, "America/New_York"],
        ["로스앤젤레스", 34.05, -118.24, "America/Los_Angeles"],
        ["런던", 51.51, -0.13, "Europe/London"],
        ["시드니", -33.87, 151.21, "Australia/Sydney"],
    ]
    assert all(row in cities for row in original_cities)
    expect(preset.locator("option[value=custom]")).to_have_text("직접 입력")


def check_city_layout(page, mode, output, layouts, shots):
    fields = page.locator("#solar-fields")
    for width in (320, 390):
        page.set_viewport_size({"width": width, "height": 780})
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            issues = fields.evaluate("""section => {
              const controls = [...section.querySelectorAll('label, input, select, p')]
                .filter(el => el.checkVisibility() && el.getClientRects().length);
              const bounds = section.closest('fieldset').getBoundingClientRect();
              const issues = [];
              controls.forEach((el, i) => {
                const box = el.getBoundingClientRect();
                if (box.left < bounds.left || box.right > bounds.right + 1) issues.push(el.outerHTML);
                for (const other of controls.slice(i + 1)) {
                  const rect = other.getBoundingClientRect();
                  if (Math.min(rect.right, box.right) - Math.max(rect.left, box.left) > 1 &&
                      Math.min(rect.bottom, box.bottom) - Math.max(rect.top, box.top) > 1)
                    issues.push([el.outerHTML, other.outerHTML]);
                }
              });
              if (document.documentElement.scrollWidth > innerWidth) issues.push('page overflow');
              return issues;
            }""")
            name = f"{width}-{scheme}-city-{mode}"
            assert not issues, (name, issues)
            fields.screenshot(path=str(output / f"{name}.png"), animations="disabled")
            layouts.append(name)
            shots.append(f"{name}.png")


def set_visual_viewport(page, height, top=0, event="resize"):
    # Emulate the keyboard on the native VisualViewport without resizing the layout viewport.
    page.evaluate("""async ([height, offsetTop, event]) => {
      Object.defineProperties(visualViewport, {
        height: {configurable: true, value: height},
        offsetTop: {configurable: true, value: offsetTop}
      });
      visualViewport.dispatchEvent(new Event(event));
      await new Promise(requestAnimationFrame);
    }""", [height, top, event])


def check_keyboard_layout(page, step, height, pan_event, keyboard_boxes):
    dialog = page.locator("#entry-wizard")
    fields = ["#wizard-name"] if step == "name" else ["#wizard-year", "#wizard-month", "#wizard-day"]
    expect(page.locator(fields[0])).to_be_focused()
    selectors = ["#entry-wizard", ".wizard-top", f"#wizard-heading-{step}", *fields, f"#wizard-{step}-next"]
    if step == "name":
        selectors.append("#wizard-name-note")
    width = page.viewport_size["width"]
    for top, event in ((0, "resize"), (20, pan_event)):
        set_visual_viewport(page, height, top, event)
        label = f"{width}-keyboard-{step}-{height}-top-{top}"
        boxes = page.evaluate("""selectors => Object.fromEntries(selectors.map(selector => {
          const {top, bottom, left, right} = document.querySelector(selector).getBoundingClientRect();
          return [selector, {top, bottom, left, right}];
        }))""", selectors)
        frame = boxes["#entry-wizard"]
        assert top <= frame["top"] < frame["bottom"] <= top + height, (label, boxes)
        assert abs((frame["top"] + frame["bottom"]) / 2 - (top + height / 2)) <= 1, (label, boxes)
        for selector, box in boxes.items():
            assert frame["top"] <= box["top"] < box["bottom"] <= frame["bottom"], (label, selector, boxes)
            assert 0 <= box["left"] < box["right"] <= width, (label, selector, boxes)
            if selector in fields or selector.endswith("-next"):
                assert min(box["right"] - box["left"], box["bottom"] - box["top"]) >= 44, (label, selector, box)
        expect(dialog).to_have_attribute("data-keyboard", "open")
        assert dialog.evaluate("""d => d.scrollWidth <= d.clientWidth &&
            document.documentElement.scrollWidth <= innerWidth"""), label
        keyboard_boxes[label] = boxes
    for selector in fields:
        expect(page.locator(selector)).to_have_attribute("enterkeyhint", "next")
        assert page.locator(selector).evaluate("el => parseFloat(getComputedStyle(el).fontSize) >= 16")
    set_visual_viewport(page, page.viewport_size["height"])
    assert dialog.evaluate("""d => {
      const r = d.getBoundingClientRect();
      return !d.hasAttribute('data-keyboard') && !d.style.marginTop && !d.style.marginBottom &&
        !d.style.maxHeight && Math.abs((r.top + r.bottom - innerHeight) / 2) <= 1;
    }""")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Temporary loopback preview origin")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    origin = urlsplit(args.url)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    assert origin.path in {"", "/"}, "Provide the preview origin without a path"
    base = args.url.rstrip("/")
    args.output.mkdir(parents=True, exist_ok=True)
    checks, layouts, errors, external, shots = [], [], [], [], []
    keyboard_boxes = {}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()

        def new_page(width, scheme="light", height=780):
            context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                          is_mobile=True, has_touch=True)

            def only_local(route):
                if urlsplit(route.request.url).netloc != origin.netloc:
                    external.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", only_local)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base)
            page.evaluate("document.fonts.ready")
            expect(page.locator("#profile-card")).to_have_attribute("hidden", "")
            expect(page.locator("#birth-form")).to_be_hidden()
            return context, page

        wizard_sel = "#entry-wizard"

        def step(page, name):
            steps = ["date", "time", "city", "gender", "name", "confirm"]
            index = steps.index(name)
            expect(page.locator(f'{wizard_sel} [data-step="{name}"]')).to_be_visible()
            dots = page.locator(".wizard-dots li")
            expect(dots).to_have_count(len(steps))
            expect(dots.nth(index)).to_have_class("is-current")
            expect(page.locator("#wizard-progress")).to_have_text(f"{len(steps)}단계 중 {index + 1}단계")

        def fits(page, label):
            box = page.evaluate("""() => {
              const d = document.getElementById('entry-wizard');
              const wide = [...d.querySelectorAll('*')].filter(el => el.offsetParent &&
                el.getBoundingClientRect().right > d.getBoundingClientRect().right + 1);
              // Each control's own text must stay inside its box (e.g. the 일 suffix, 21~23시).
              const boxes = [...d.querySelectorAll('.wizard-date label, .wizard-hour')].filter(el => el.offsetParent);
              const spill = boxes.filter(box => [...box.children].some(child => {
                const a = child.getBoundingClientRect(), b = box.getBoundingClientRect();
                return a.right > b.right + 1 || a.left < b.left - 1;
              }) || [...box.querySelectorAll('span')].some(s => s.getClientRects().length > 1)
                 || [...box.querySelectorAll('input')].some(i => i.scrollWidth > i.clientWidth));
              return {dialogRight: d.getBoundingClientRect().right, width: innerWidth,
                      overflow: document.documentElement.scrollWidth > innerWidth || d.scrollWidth > d.clientWidth + 1,
                      wide: wide.length, spill: spill.length};
            }""")
            assert box["dialogRight"] <= box["width"] and not box["overflow"] and box["wide"] == 0 \
                and box["spill"] == 0, (label, box)
            layouts.append(label)

        def shot(page, name):
            path = args.output / f"{name}.png"
            page.locator(wizard_sel).screenshot(path=str(path))
            shots.append(path.name)

        def grid_buttons(grid):
            return grid.get_by_role("button").evaluate_all("""buttons => buttons.map(button => {
                const {left, width, height} = button.getBoundingClientRect();
                return [left, width, height];
            })""")

        def expect_empty_comparison(page):
            table = page.locator("#solar-compare")
            expect(table).to_have_js_property("hidden", True)
            expect(table.locator("td")).to_have_count(0)
            expect(table.locator("caption")).to_have_text("")

        def expect_chart_without_comparison(page):
            expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
            expect(page.locator("#chart-section")).to_be_visible(timeout=20000)
            expect_empty_comparison(page)

        def saved_profile(page, action):
            with page.expect_response(lambda r: urlsplit(r.url).path == "/api/profile"
                                      and r.request.method == "PUT") as response:
                action()
            assert response.value.status == 200, response.value.text()
            return json.loads(response.value.request.post_data)

        # A soft keyboard shrinks and may pan the visual viewport while the modal stays in the top layer.
        for width, height, visible, pan_event in ((390, 844, 400, "resize"), (360, 640, 360, "scroll")):
            context, page = new_page(width, height=height)
            page.locator(".hero .cta").click()
            step(page, "date")
            if width == 360:
                # A browser that resizes both viewports can leave less space than the date step needs.
                page.set_viewport_size({"width": width, "height": 240})
                dialog = page.locator(wizard_sel)
                expect(dialog).to_have_attribute("data-keyboard", "open")
                assert dialog.evaluate("""d => {
                  const r = d.getBoundingClientRect();
                  return r.top >= 8 && r.bottom <= innerHeight - 8 &&
                    d.scrollHeight > d.clientHeight && getComputedStyle(d).overflowY === 'auto';
                }""")
                page.set_viewport_size({"width": width, "height": height})
                expect(page.locator("#entry-wizard[data-keyboard]")).to_have_count(0)
                layouts.append("360-keyboard-both-viewports-240")
            check_keyboard_layout(page, "date", visible, pan_event, keyboard_boxes)
            page.locator("#wizard-year").fill("1990")
            page.locator("#wizard-month").fill("05")
            day = page.locator("#wizard-day")
            day.fill("17")
            day.dispatch_event("keydown", {"key": "Enter", "isComposing": True})
            step(page, "date")
            day.press("Enter")
            step(page, "time")
            page.get_by_role("button", name="몰라요 · 시간 없이 볼게요").click()
            page.locator("#wizard-city-skip").click()
            page.locator(f'{wizard_sel} [data-gender="unknown"]').click()
            step(page, "name")
            check_keyboard_layout(page, "name", visible, pan_event, keyboard_boxes)
            name = page.locator("#wizard-name")
            name.fill("합성검토")
            for composing in ({"isComposing": True}, {"keyCode": 229}):
                name.dispatch_event("keydown", {"key": "Enter", **composing})
                step(page, "name")
            set_visual_viewport(page, visible)
            name.press("Enter")
            step(page, "confirm")
            expect(page.locator("#wizard-summary")).to_contain_text("합성검토")
            expect(page.locator(wizard_sel)).to_have_attribute("data-keyboard", "open")
            page.locator("#wizard-close").click()
            expect(page.locator("#entry-wizard[data-keyboard]")).to_have_count(0)
            assert page.locator(wizard_sel).evaluate("""d => !d.open && !d.style.marginTop &&
                !d.style.marginBottom && !d.style.maxHeight""")
            checks.append(f"keyboard-and-ime-{width}")
            context.close()
        layouts.extend(keyboard_boxes)

        # 1. Solar date + 시진, every step at 390 and 320, light and dark.
        for width, scheme in product((320, 390), ("light", "dark")):
            context, page = new_page(width, scheme)
            page.locator(".hero .cta").click()
            expect(page.locator(wizard_sel)).to_be_visible()
            location_enabled = page.locator("body").get_attribute("data-birth-location-enabled") == "true"
            step(page, "date")
            expect(page.locator("#wizard-year")).to_be_focused()
            page.locator("#wizard-date-next").click()
            expect(page.locator("#wizard-date-error")).to_be_visible()
            page.locator("#wizard-year").type("1990")
            expect(page.locator("#wizard-month")).to_be_focused()
            page.locator("#wizard-month").type("02")
            expect(page.locator("#wizard-day")).to_be_focused()
            page.locator("#wizard-day").type("30")
            page.locator("#wizard-date-next").click()
            expect(page.locator("#wizard-date-error")).to_contain_text("달력에 있는 날짜")
            page.locator("#wizard-year").fill("1899")
            page.locator("#wizard-month").fill("12")
            page.locator("#wizard-day").fill("31")
            page.locator("#wizard-date-next").click()
            expect(page.locator("#wizard-date-error")).to_contain_text("1900")
            page.locator("#wizard-year").fill("1990")
            # Widest realistic values first, so a clipped field is caught.
            page.locator("#wizard-day").fill("28")
            fits(page, f"{width}-{scheme}-date-wide")
            page.locator("#wizard-month").fill("5")
            page.locator("#wizard-day").fill("17")
            fits(page, f"{width}-{scheme}-date"); shot(page, f"{width}-{scheme}-1-date")
            page.locator("#wizard-date-next").click()
            step(page, "time"); fits(page, f"{width}-{scheme}-time"); shot(page, f"{width}-{scheme}-2-time")
            hours = grid_buttons(page.locator("#wizard-hours"))
            page.locator("#wizard-back").click()
            step(page, "date")
            expect(page.locator("#wizard-year")).to_have_value("1990")
            page.locator("#wizard-date-next").click()
            page.locator("#wizard-hours button", has_text="오시").click()
            step(page, "city")
            expect(page.get_by_role("heading", name="태어난 곳을 아세요?")).to_be_visible()
            expect(page.get_by_label("버튼에 없는 도시 직접 선택 (가나다순)")).to_be_visible()
            expect(page.get_by_role("button", name="몰라요 · 건너뛸게요")).to_be_visible()
            expect(page.locator("#wizard-city-select option[value=custom]")).to_have_count(int(location_enabled))
            assert_city_catalog(page)
            assert grid_buttons(page.locator("#wizard-cities")) == hours
            fits(page, f"{width}-{scheme}-city"); shot(page, f"{width}-{scheme}-3-city")
            page.get_by_role("button", name="대구", exact=True).click()
            step(page, "gender")
            fits(page, f"{width}-{scheme}-gender"); shot(page, f"{width}-{scheme}-4-gender")
            page.locator(f'{wizard_sel} [data-gender="male"]').click()
            step(page, "name")
            page.locator("#wizard-name").fill("합성검토")
            fits(page, f"{width}-{scheme}-name"); shot(page, f"{width}-{scheme}-5-name")
            page.locator("#wizard-name-next").click()
            step(page, "confirm")
            summary = page.locator("#wizard-summary").inner_text()
            for text in ("남성", "양력 1990. 5. 17", "오시 (11~13시) · 12:00으로 계산", "합성검토", "한국 시간", "대구"):
                assert text in summary, (text, summary)
            fits(page, f"{width}-{scheme}-confirm"); shot(page, f"{width}-{scheme}-6-confirm")
            sent = saved_profile(page, lambda: page.locator("#wizard-submit").click())
            assert sent["birth_date"] == "1990-05-17" and sent["birth_time"] == "12:00", sent
            assert sent["birth_time_precision"] == "shichen", sent
            assert sent["gender"] == "male" and sent["display_name"] == "합성검토", sent
            assert sent["timezone"] == "Asia/Seoul" and sent["birth_calendar"] == "solar", sent
            assert SOLAR_KEYS.isdisjoint(sent)
            if location_enabled:
                assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("대구", 35.87, 128.6)
            else:
                assert LOCATION_KEYS.isdisjoint(sent) and "대구" not in sent.values()
            expect(page.locator(wizard_sel)).to_be_hidden()
            expect(page.locator("#reading-title")).to_be_visible(timeout=20000)
            if location_enabled:
                page.reload()
                expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
            open_reading_view(page, "today")
            expect_chart_without_comparison(page)
            card = page.locator("#profile-card")
            expect(card).to_be_hidden()
            open_birth_form(page)
            expect(card).to_be_visible()
            expect(page.locator("#birth-date")).to_be_focused()
            if location_enabled:
                expect(page.locator("#city-preset")).to_have_value("대구")
            birth_time = page.locator("#birth-time")
            solar = page.locator("#use-solar-time")
            solar_note = page.locator("#solar-time-note")
            expect(birth_time).to_have_value("12:00")
            expect(solar).to_be_disabled()
            expect(solar).not_to_be_checked()
            expect(solar_note).to_contain_text("시진 대표 시각(12:00)")
            checks.append(f"shichen-requires-exact-time-{width}-{scheme}")
            page.locator("#display-name").fill("취소할 변경")
            page.locator("#cancel-profile").click()
            expect(card).to_be_hidden()
            expect(page.locator("#display-name")).to_have_value("합성검토")
            # With a saved profile the CTA no longer opens the wizard.
            assert page.evaluate("wizardOpen()") is False
            open_birth_form(page)
            expect(card).to_be_visible()
            expect(solar).not_to_be_checked()
            expect(solar_note).to_contain_text("시진 대표 시각(12:00)")
            if (width, scheme) == (320, "light"):
                birth_time.fill("")
                birth_time.fill("12:00")
                solar.check()
                confirmed = saved_profile(page, lambda: page.locator("#save-button").click())
                assert confirmed["birth_time"] == "12:00" and "birth_time_precision" not in confirmed, confirmed
                assert confirmed["use_true_solar_time"] is True, confirmed
                expect(card).to_be_hidden()
                expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
                open_birth_form(page)
                expect(solar).to_be_checked()
                checks.append("confirmed-exact-time-saved-with-solar-correction")
            else:
                birth_time.evaluate("el => { el.value = '12:03'; el.dispatchEvent(new Event('change', {bubbles:true})); }")
                expect(solar_note).not_to_contain_text("시진 대표 시각")
                changed = saved_profile(page, lambda: page.locator("#save-button").click())
                assert changed["birth_time"] == "12:03" and "birth_time_precision" not in changed
                assert SOLAR_KEYS.isdisjoint(changed)
                open_birth_form(page)
                checks.append(f"change-only-exact-time-{width}-{scheme}")
            page.locator("#cancel-profile").click()
            open_delete_dialog(page)
            page.locator("#confirm-delete").click()
            expect(page.locator("#empty-state")).to_be_visible()
            expect(card).to_have_attribute("hidden", "")
            expect(card).to_be_hidden()
            page.locator(".hero .cta").click()
            step(page, "date")
            checks.append(f"edit-cancel-delete-reenter-{width}-{scheme}")
            checks.append(f"solar-sijin-{width}-{scheme}")
            context.close()

        # 2. Lunar leap month + 자시 after midnight.
        context, page = new_page(390)
        page.locator(".hero .cta").click()
        page.locator(f'{wizard_sel} [data-calendar="lunar"]').click()
        expect(page.locator("#wizard-leap-label")).to_be_visible()
        page.locator("#wizard-year").fill("1987"); page.locator("#wizard-month").fill("6")
        page.locator("#wizard-day").fill("3"); page.locator("#wizard-leap").check()
        page.locator("#wizard-date-next").click()
        page.locator("#wizard-hours button", has_text="자시").click()
        expect(page.locator("#wizard-zi")).to_be_visible()
        page.locator('#wizard-zi [data-time="00:30"]').click()
        step(page, "city")
        page.locator("#wizard-city-select").select_option(label="전주")
        page.locator(f'{wizard_sel} [data-gender="female"]').click()
        page.locator("#wizard-name-next").click()
        sent = saved_profile(page, lambda: page.locator("#wizard-submit").click())
        assert sent["birth_time_precision"] == "shichen", sent
        assert sent["birth_calendar"] == "lunar" and sent["birth_leap_month"] is True, sent
        assert sent["birth_date"] == "1987-06-03" and sent["birth_time"] == "00:30", sent
        assert sent["gender"] == "female" and sent["display_name"] == "", sent
        assert sent["timezone"] == "Asia/Seoul" and SOLAR_KEYS.isdisjoint(sent)
        if location_enabled:
            assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("전주", 35.82, 127.15)
        else:
            assert LOCATION_KEYS.isdisjoint(sent) and "전주" not in sent.values()
            # 전주 and 천안 share a rounded longitude. Keep the chosen city in this page,
            # then show the saved longitude on reload when the name cannot be recovered.
            expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
            open_birth_form(page)
            page.locator("#birth-time").fill("00:31")
            page.locator("#use-solar-time").check()
            preset = page.locator("#city-preset")
            expect(preset).to_have_value("전주")
            corrected = saved_profile(page, lambda: page.locator("#save-button").click())
            assert corrected["solar_longitude"] == 127.15 and LOCATION_KEYS.isdisjoint(corrected)
            expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
            open_birth_form(page)
            expect(preset).to_have_value("전주")
            page.reload()
            expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
            open_birth_form(page)
            expect(preset).to_have_value("custom")
            expect(page.locator("#solar-longitude")).to_have_value("127.15")
            checks.append("ambiguous-solar-longitude-keeps-city-only-in-current-page")
        checks.append("lunar-leap-zi-and-smaller-city")
        context.close()

        # 3. Going back to choose an exact or unknown time drops the bucket.
        for direct in (True, False):
            context, page = new_page(390)
            page.locator(".hero .cta").click()
            page.keyboard.press("Escape")
            expect(page.locator(wizard_sel)).to_be_hidden()
            page.locator(".hero .cta").click()
            expect(page.locator("#wizard-year")).to_be_focused()
            page.locator("#wizard-year").fill("2000"); page.locator("#wizard-month").fill("2")
            page.locator("#wizard-day").fill("4"); page.locator("#wizard-date-next").click()
            page.locator("#wizard-hours button", has_text="해시").click()
            step(page, "city")
            page.locator("#wizard-back").click()
            step(page, "time")
            if direct:
                page.locator(".wizard-exact > summary").click()
                page.locator("#wizard-time").fill("22:00")
                page.locator("#wizard-time-next").click()
            else:
                page.get_by_role("button", name="몰라요 · 시간 없이 볼게요").click()
            step(page, "city")
            page.locator("#wizard-city-select").select_option(label="뉴욕")
            step(page, "gender")
            if not direct:
                page.locator("#wizard-back").click()
                step(page, "city")
                page.locator("#wizard-city-skip").click()
            page.locator(f'{wizard_sel} [data-gender="unknown"]').click()
            page.locator("#wizard-name-next").click()
            expect(page.locator("#wizard-summary")).to_contain_text("직접 입력" if direct else "모름")
            sent = saved_profile(page, lambda: page.locator("#wizard-submit").click())
            assert sent.get("birth_time_precision", "exact") == "exact", sent
            assert sent["birth_time"] == ("22:00" if direct else "") and sent["gender"] == "unknown", sent
            open_reading_view(page, "today")
            expect(page.locator("#chart-warning")).to_be_visible(timeout=20000)
            expect(page.locator("#chart-warning button")).to_have_count(0)
            assert SOLAR_KEYS.isdisjoint(sent)
            open_birth_form(page)
            solar = page.locator("#use-solar-time")
            if direct:
                assert sent["timezone"] == "America/New_York"
                if location_enabled:
                    assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("뉴욕", 40.71, -74.01)
                else:
                    assert LOCATION_KEYS.isdisjoint(sent) and "뉴욕" not in sent.values()
                expect(solar).to_be_enabled()
                expect(solar).not_to_be_checked()
                solar.check()
                expect(page.locator("#city-preset")).to_have_value("뉴욕")
                corrected = saved_profile(page, lambda: page.locator("#save-button").click())
                assert corrected["use_true_solar_time"] and corrected["solar_longitude"] == -74.01
                if not location_enabled:
                    assert LOCATION_KEYS.isdisjoint(corrected) and "뉴욕" not in corrected.values()
            else:
                assert sent["timezone"] == "Asia/Seoul" and LOCATION_KEYS.isdisjoint(sent)
                profile = context.request.get(base + "/api/session").json()["profile"]
                assert profile["timezone"] == "Asia/Seoul" and LOCATION_KEYS.isdisjoint(profile)
                unknown_time = page.locator("#unknown-time")
                expect(unknown_time).to_be_checked()
                for unknown in (True, False):
                    unknown_time.set_checked(unknown)
                    expect(page.locator("#birth-time")).to_have_value("")
                    expect(solar).to_be_disabled()
                    expect(page.locator("#solar-time-note")).to_have_text("정확한 출생시각을 입력하면 보정할 수 있어요.")
            checks.append("bucket-to-direct-time-overseas-city" if direct else "bucket-to-unknown-time-skip-city")
            context.close()

        # 4. "더 입력할 게 있어요" hands the answers to the full form without saving.
        context, page = new_page(390)
        page.locator(".hero .cta").click()
        expect(page.locator("#wizard-year")).to_be_focused()
        page.locator("#wizard-year").fill("2000"); page.locator("#wizard-month").fill("2")
        page.locator("#wizard-day").fill("4"); page.locator("#wizard-date-next").click()
        page.locator("#wizard-hours button", has_text="해시").click()
        page.locator("#wizard-city-skip").click()
        page.locator(f'{wizard_sel} [data-gender="male"]').click()
        page.locator("#wizard-name-next").click()
        page.locator("#wizard-full-form").click()
        expect(page.locator(wizard_sel)).to_be_hidden()
        expect(page.locator("#city-preset" if location_enabled else "#birth-zone")).to_be_focused()
        expect(page.locator("#birth-date")).to_have_value("2000-02-04")
        expect(page.locator("#birth-time")).to_have_value("22:00")
        expect(page.locator("#gender")).to_have_value("male")
        expect(page.locator("#use-solar-time")).to_be_disabled()
        checks.append("handoff-to-full-form")
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert sent["birth_time_precision"] == "shichen", sent
        assert {"use_true_solar_time", "solar_longitude"}.isdisjoint(sent)
        warning = page.locator("#chart-warning")
        open_reading_view(page, "today")
        expect(warning).to_be_visible(timeout=20000)
        expect(warning).to_contain_text("년·월주가 달라질 수 있어요")
        edit = warning.get_by_role("button", name="정확한 시각 직접 입력하기")
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 780})
            edit.scroll_into_view_if_needed()
            fits_button = edit.evaluate("""button => {
              const r = button.getBoundingClientRect(), parent = button.parentElement.getBoundingClientRect();
              return r.height >= 44 && r.left >= parent.left && r.right <= parent.right + 1 &&
                     document.documentElement.scrollWidth <= innerWidth && button.scrollWidth <= button.clientWidth;
            }""")
            assert fits_button, width
            if width == 320:
                edit.focus()
                edit.press("Enter")
            else:
                edit.click()
            expect(page.locator("#profile-card")).to_be_visible()
            expect(page.locator("#birth-time")).to_be_focused()
            expect(page.locator("#birth-time")).to_be_in_viewport()
            if width == 320:
                page.locator("#cancel-profile").click()
                expect(page.locator("#profile-card")).to_be_hidden()
            layouts.append(f"{width}-boundary-action")
        page.locator("#birth-time").fill("22:00")
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert sent["birth_time"] == "22:00" and sent.get("birth_time_precision", "exact") == "exact", sent
        expect(page.locator("#save-button")).to_be_enabled(timeout=20000)
        open_reading_view(page, "today")
        expect(warning).to_be_visible()
        expect(warning).not_to_contain_text("선택한 시진 범위")
        expect(edit).to_have_count(0)
        checks.append("boundary-notice-cleared-after-exact-edit")
        context.close()

        context, page = new_page(390)
        session = context.request.get(base + "/api/session").json()
        legacy = {"birth_date": "1990-01-15", "birth_time": "12:00", "birth_time_precision": "shichen",
                  "timezone": "Asia/Seoul", "use_true_solar_time": True, "solar_longitude": 126.98}
        response = context.request.put(base + "/api/profile", data=legacy, headers={"X-CSRF-Token": session["csrf"]})
        assert response.ok, response.text()
        page.reload()
        expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
        open_birth_form(page)
        expect(page.locator("#use-solar-time")).to_be_disabled()
        expect(page.locator("#solar-time-note")).to_contain_text("저장한 진태양시 보정은")
        page.locator("#display-name").fill("합성검토")
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert legacy.items() <= sent.items(), sent
        assert legacy.items() <= context.request.get(base + "/api/session").json()["profile"].items()
        open_reading_view(page, "today")
        expect_chart_without_comparison(page)
        expect(page.locator("#solar-basis-body")).to_contain_text("시진의 대표 시각")
        checks.append("shichen-preserves-saved-solar-preference")
        context.close()

        context, page = new_page(390, height=844)
        for city, date, clock_time, summary, cells in (
            ("뉴욕", "1990-07-15", "00:01", "시진과 시주가 달라요. 날짜가 바뀌어 일주도 달라요.",
             ["자시", "해시", "무자", "정해", "신사", "경진"]),
            ("도쿄", "2001-04-15", "23:59", "시진과 시주는 같고 일주만 달라요.",
             ["자시", "자시", "갑자", "갑자", "무신", "기유"]),
            ("서울", "1990-01-15", "00:10", "시진과 시주는 같고 일주만 달라요.",
             ["자시", "자시", "병자", "병자", "경진", "기묘"]),
            ("서울", "1990-01-15", "12:00", "시진과 시주가 같아요.", ["오시", "오시", "임오", "임오"]),
            ("서울", "1990-01-15", "13:10", "시진과 시주가 달라요.", ["미시", "오시", "계미", "임오"]),
        ):
            open_birth_form(page)
            page.locator("#birth-date").fill(date)
            page.locator("#unknown-time").uncheck()
            page.locator("#birth-time").fill(clock_time)
            page.locator("#gender").select_option("male")
            page.locator("#use-solar-time").check()
            page.locator("#city-preset").select_option(label=city)
            saved_profile(page, lambda: page.locator("#save-button").click())
            open_reading_view(page, "today")
            table = page.locator("#solar-compare")
            expect(table).to_be_visible(timeout=20000)
            expect(table.locator("caption")).to_have_text(summary)
            expect(table.locator("td")).to_have_text(cells)
            checks.append(f"solar-comparison-{clock_time}")
            if city == "뉴욕":
                expect(page.locator("#solar-basis-body")).to_contain_text("서머타임 제거")
                expect(page.locator("#solar-clock")).to_contain_text("전날 22:59")
            if city == "도쿄":
                expect(page.locator("#solar-clock")).to_contain_text("다음 날 00:17")

        open_birth_form(page)
        page.locator("#use-solar-time").uncheck()
        saved_profile(page, lambda: page.locator("#save-button").click())
        open_reading_view(page, "today")
        expect_chart_without_comparison(page)
        open_delete_dialog(page)
        page.locator("#confirm-delete").click()
        expect(page.locator("#reading-panel")).to_be_hidden()
        expect_empty_comparison(page)
        checks.append("solar-comparison-edit-opt-out-delete")
        context.close()

        # Exercise the real chart response and the full rendering path with missing evidence.
        context, page = new_page(390)
        session = context.request.get(base + "/api/session").json()
        profile = {"birth_date": "1990-07-15", "birth_time": "00:01", "timezone": "America/New_York",
                   "use_true_solar_time": True, "solar_longitude": -74.01}
        response = context.request.put(base + "/api/profile", data=profile, headers={"X-CSRF-Token": session["csrf"]})
        assert response.ok, response.text()

        def incomplete_chart(route):
            response = route.fetch()
            chart = response.json()
            target = chart["solar_time_correction"]
            for key in path[:-1]:
                target = target[key]
            if replacement is None:
                del target[path[-1]]
            else:
                target[path[-1]] = replacement
            route.fulfill(response=response, json=chart)

        page.route("**/api/chart", incomplete_chart)
        for path, replacement in (
            (("pillar_changes",), None), (("pillar_changes",), {}),
            (("pillar_changes", "hour"), None), (("pillar_changes", "day"), None),
            (("pillar_changes", "hour", "before"), None), (("pillar_changes", "day", "after"), None),
            (("pillar_changes", "hour", "after"), "甲子"),
            (("pillars_changed",), None), (("pillars_changed",), False),
        ):
            page.reload()
            expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
            open_reading_view(page, "today")
            expect_chart_without_comparison(page)
            details = page.locator("#solar-basis-body")
            expect(details).to_contain_text("총 보정")
            for text in ("일주 변경", "시주 변경", "보정 전과 같음", "undefined"):
                expect(details).not_to_contain_text(text)
        checks.append("incomplete-solar-evidence-keeps-chart-and-daily")
        context.close()

        # The synthetic exact time crosses a two-hour boundary in Seoul.
        context, page = new_page(390)
        requests, events = [], []

        def record(request):
            requests.append(unquote(request.url))
            if urlsplit(request.url).path == "/api/events":
                events.append(request.post_data_json)

        page.on("request", record)
        open_birth_form(page)
        page.locator("#birth-date").fill("2001-04-15")
        page.locator("#unknown-time").uncheck()
        page.locator("#birth-time").fill("13:10")
        page.locator("#gender").select_option("male")
        solar = page.locator("#use-solar-time")
        preset = page.locator("#city-preset")
        manual = page.locator("#solar-custom")
        custom = page.locator("#birth-longitude" if location_enabled else "#solar-longitude")
        expect(solar).not_to_be_checked()
        solar.check()
        expect(manual).to_be_hidden()
        preset.select_option(label="서울")
        expect(manual).to_be_hidden()
        expect(page.locator("#birthplace-text:visible, #birth-latitude:visible, #birth-longitude:visible, #solar-longitude:visible")).to_have_count(0)
        expect(page.get_by_text("출생지 추가", exact=False)).to_have_count(0)
        check_city_layout(page, "preset", args.output, layouts, shots)
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert sent["timezone"] == "Asia/Seoul" and sent["solar_longitude"] == 126.98
        assert sent["use_true_solar_time"] is True
        if location_enabled:
            assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("서울", 37.57, 126.98)
        else:
            assert LOCATION_KEYS.isdisjoint(sent) and "서울" not in sent.values()
        basis = page.locator("#solar-basis")
        open_reading_view(page, "today")
        expect(basis.locator("summary")).to_contain_text("진태양시", timeout=20000)
        clock = page.locator("#chart-section > .section-top + #solar-clock")

        def check_clock_line(text):
            expect(clock).to_be_visible()
            expect(clock).to_have_text(text, use_inner_text=True)
            page.evaluate("document.fonts.ready")
            assert clock.evaluate("el => el.offsetHeight <= parseFloat(getComputedStyle(el).lineHeight) + 1")

        check_clock_line("입력 13:10 → 시주에 쓴 진태양시 12:37:35(-32.41분)")
        expect(basis).to_have_js_property("open", False)
        basis.locator("summary").click()
        for item in ("2001-04-15 13:10", "2001-04-15 12:", "126.98° / 135°", "-32.08분",
                     "균시차", "총 보정", "시주 변경", "未", "午"):
            expect(basis).to_contain_text(item)
        corrected_clock = basis.get_by_text("보정한 진태양시", exact=True).locator("+ dd").inner_text().split()[1][:5]
        checks.append("solar-preset-timezone-validation-and-pillar-basis")

        page.evaluate("""() => {
            window.cardInk = [];
            const original = CanvasRenderingContext2D.prototype.fillText;
            CanvasRenderingContext2D.prototype.fillText = function(text, ...args) {
                window.cardInk.push(text);
                return original.call(this, text, ...args);
            };
        }""")
        page.locator("#open-share").click()
        expect_share_card_rendered(page, "solar-corrected daily share")
        page.locator("#close-share").click()
        assert "하루지도" in page.evaluate("window.cardInk")
        integrated = page.locator('[data-view="integrated"]')
        if integrated.count():
            open_reading_view(page, "integrated")
            page.locator("#open-integrated-share").click(timeout=20000)
            expect(page.locator("#download-integrated-share")).to_be_enabled(timeout=20000)
            page.locator("#close-integrated-share").click()
            open_reading_view(page, "today")
            expect(page.locator("#open-share")).to_be_enabled(timeout=20000)
        assert events and all(set(event) == {"event", "view"} for event in events)
        shared = "\n".join(page.evaluate("window.cardInk") + requests + [page.url, json.dumps(events, ensure_ascii=False)])
        for private in ("126.98", "2001-04-15", "2001.04.15", "13:10", corrected_clock, "서울"):
            assert private not in shared
        checks.append("solar-location-and-birth-time-excluded-from-sharing-urls-and-events")

        def reload_edit():
            page.reload()
            expect(page.locator("#view-pager")).to_be_visible(timeout=20000)
            open_birth_form(page)

        reload_edit()
        expect(solar).to_be_checked()
        expect(preset).to_have_value("서울")
        expect(manual).to_be_hidden()
        preset.select_option(label="도쿄")
        page.locator("#birth-time").fill("23:59")
        saved_profile(page, lambda: page.locator("#save-button").click())
        open_reading_view(page, "today")
        check_clock_line("입력 23:59 → 시주에 쓴 진태양시 다음 날 00:17:33(+18.55분)")
        page.set_viewport_size({"width": 320, "height": 780})
        check_clock_line("입력 23:59 → 진태양시 다음 날 00:17(+18.55분)")
        page.set_viewport_size({"width": 390, "height": 780})
        reload_edit()
        preset.select_option(label="뉴욕")
        zone = page.locator("#birth-zone")
        expect(zone).to_have_value("미국 동부 시간")
        expect(zone).to_be_disabled()
        expect(manual).to_be_hidden()
        preset.select_option("custom")
        expect(zone).to_be_enabled()
        expect(custom).to_have_value("-74.01")
        zone.select_option("한국 시간")
        expect(preset).to_have_value("custom")
        expect(manual).to_be_visible()
        expect(page.locator("#birth-longitude:visible, #solar-longitude:visible")).to_have_count(1)
        custom.fill("180.1")
        assert custom.evaluate("el => el.validity.rangeOverflow")
        if location_enabled:
            page.locator("#birthplace-text").fill("가상 좌표")
            page.locator("#birth-latitude").fill("-12.345")
        # Seoul time at longitude zero puts the corrected clock on the previous date.
        page.locator("#birth-time").fill("00:10")
        custom.fill("0")
        check_city_layout(page, "custom", args.output, layouts, shots)
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert sent["solar_longitude"] == 0
        if location_enabled:
            assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("가상 좌표", -12.345, 0)
        else:
            assert LOCATION_KEYS.isdisjoint(sent)
        open_reading_view(page, "today")
        expect(basis.locator("summary")).to_contain_text("진태양시", timeout=20000)
        expect(clock).to_contain_text("입력 00:10 → 시주에 쓴 진태양시 전날")
        reload_edit()
        expect(preset).to_have_value("custom")
        expect(custom).to_have_value("0")
        if location_enabled:
            expect(page.locator("#birthplace-text")).to_have_value("가상 좌표")
            expect(page.locator("#birth-latitude")).to_have_value("-12.345")
            solar.uncheck()
            sent = saved_profile(page, lambda: page.locator("#save-button").click())
            assert SOLAR_KEYS.isdisjoint(sent)
            assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("가상 좌표", -12.345, 0)
            reload_edit()
            expect(preset).to_have_value("custom")
            expect(solar).not_to_be_checked()
        preset.select_option("")
        expect(zone).to_be_enabled()
        solar.uncheck()
        expect(custom).to_be_hidden()
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert (SOLAR_KEYS | LOCATION_KEYS).isdisjoint(sent)
        open_reading_view(page, "today")
        expect(basis.locator("summary")).to_contain_text("현지 시각", timeout=20000)
        expect(page.locator("#solar-guide a")).to_be_visible()
        expect(page.locator("#solar-compare")).to_be_hidden()
        expect(clock).to_be_hidden()
        expect(clock).to_be_empty()
        reload_edit()
        expect(solar).not_to_be_checked()
        solar.check()
        expect(preset).to_have_value("")
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert sent["use_true_solar_time"] is True
        assert (LOCATION_KEYS | {"solar_longitude"}).isdisjoint(sent)
        open_reading_view(page, "today")
        expect(basis).to_contain_text("경도가 없어 진태양시 보정을 적용하지 않았습니다.", timeout=20000)
        expect(page.locator("#solar-compare")).to_be_hidden()
        expect(clock).to_be_hidden()
        expect(clock).to_be_empty()
        reload_edit()
        expect(solar).to_be_checked()
        expect(preset).to_have_value("")
        preset.select_option(label="대구")
        page.locator("#unknown-time").check()
        expect(solar).to_be_disabled()
        expect(solar).not_to_be_checked()
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert SOLAR_KEYS.isdisjoint(sent)
        if location_enabled:
            assert (sent["birthplace_text"], sent["latitude"], sent["longitude"]) == ("대구", 35.87, 128.6)
        else:
            assert LOCATION_KEYS.isdisjoint(sent)
        open_reading_view(page, "today")
        expect(basis.locator("summary")).to_contain_text("시각 모름", timeout=20000)
        expect(page.locator("#solar-compare")).to_be_hidden()
        expect(clock).to_be_hidden()
        expect(clock).to_be_empty()
        basis.locator("summary").click()
        expect(basis).to_contain_text("출생시각을 몰라")
        expect(basis).not_to_contain_text("2001-04-15")
        checks.append("solar-direct-zero-opt-out-and-unknown-time")
        context.close()

        if location_enabled:
            context, page = new_page(320)
            page.locator(".hero .cta").click()
            page.locator("#wizard-year").fill("2000")
            page.locator("#wizard-month").fill("2")
            page.locator("#wizard-day").fill("4")
            page.locator("#wizard-date-next").click()
            page.get_by_role("button", name="몰라요 · 시간 없이 볼게요").click()
            page.locator("#wizard-city-select").select_option("custom")
            expect(page.locator("#entry-wizard")).to_be_hidden()
            expect(page.locator("#city-preset")).to_have_value("custom")
            expect(page.locator("#birthplace-text")).to_be_focused()
            expect(page.locator("#birth-latitude")).to_be_visible()
            expect(page.locator("#birth-longitude")).to_be_visible()
            expect(page.locator("#birth-date")).to_have_value("2000-02-04")
            expect(page.locator("#unknown-time")).to_be_checked()
            assert context.request.get(base + "/api/session").json()["profile"] is None
            checks.append("custom-city-handoff")
            context.close()

            # Older profiles could save solar longitude separately or without a location.
            context, page = new_page(390)
            session = context.request.get(base + "/api/session").json()
            legacy = {"birth_date": "2001-04-15", "birth_time": "13:10", "timezone": "Asia/Seoul",
                      "use_true_solar_time": True, "solar_longitude": 126.98}
            location = {"birthplace_text": "가상 좌표", "latitude": -12.345, "longitude": 0}
            for saved_location in ({}, location):
                response = context.request.put(base + "/api/profile", data={**legacy, **saved_location},
                                               headers={"X-CSRF-Token": session["csrf"]})
                assert response.ok, response.text()
                reload_edit()
                expect(page.locator("#city-preset")).to_have_value("custom")
                expect(page.locator("#use-solar-time")).to_be_checked()
                expect(page.locator("#birth-longitude")).to_have_value("0" if saved_location else "126.98")
                if saved_location:
                    expect(page.locator("#saved-solar-note")).to_contain_text("126.98")
                    expect(page.locator("#saved-solar-note")).to_be_visible()
                page.locator("#display-name").fill("합성검토")
                sent = saved_profile(page, lambda: page.locator("#save-button").click())
                assert sent["solar_longitude"] == legacy["solar_longitude"] and sent["use_true_solar_time"] is True
                if saved_location:
                    assert saved_location.items() <= sent.items()
                else:
                    assert LOCATION_KEYS.isdisjoint(sent)
                    reload_edit()
                    page.locator("#use-solar-time").uncheck()
                    sent = saved_profile(page, lambda: page.locator("#save-button").click())
                    assert (LOCATION_KEYS | SOLAR_KEYS).isdisjoint(sent)
            reload_edit()
            page.locator("#birth-longitude").fill("-3.25")
            sent = saved_profile(page, lambda: page.locator("#save-button").click())
            assert sent["solar_longitude"] == sent["longitude"] == -3.25
            assert sent["latitude"] == location["latitude"]
            checks.append("legacy-solar-only-and-distinct-longitudes-survive-profile-edits")
            context.close()
        browser.close()

    assert not errors, errors
    assert not external, external
    result = {"checks": len(checks), "layouts": len(layouts), "birth_location_enabled": location_enabled, "page_errors": errors,
              "external_requests": external, "keyboard_boxes": keyboard_boxes, "screenshots": shots, "output": str(args.output)}
    (args.output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result[k] for k in ("checks", "layouts", "birth_location_enabled", "page_errors", "external_requests")}))


if __name__ == "__main__":
    main()
