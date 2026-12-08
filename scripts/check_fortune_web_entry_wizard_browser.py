"""Check the one-question-per-screen entry wizard in a temporary loopback preview.

Uses synthetic adult profiles only. No production server, external request, or
real birth record is allowed. All generated files go inside --output.
"""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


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

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()

        def new_page(width, scheme="light"):
            context = browser.new_context(viewport={"width": width, "height": 780}, color_scheme=scheme,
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
            expect(page.locator(f'{wizard_sel} [data-step="{name}"]')).to_be_visible()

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
                      overflow: d.scrollWidth > d.clientWidth + 1, wide: wide.length, spill: spill.length};
            }""")
            assert box["dialogRight"] <= box["width"] and not box["overflow"] and box["wide"] == 0 \
                and box["spill"] == 0, (label, box)
            layouts.append(label)

        def shot(page, name):
            path = args.output / f"{name}.png"
            page.locator(wizard_sel).screenshot(path=str(path))
            shots.append(path.name)

        def saved_profile(page, action):
            with page.expect_response(lambda r: urlsplit(r.url).path == "/api/profile"
                                      and r.request.method == "PUT") as response:
                action()
            assert response.value.status == 200, response.value.text()
            return json.loads(response.value.request.post_data)

        # 1. Solar date + 시진, every step at 390 and 320, light and dark.
        for width, scheme in ((390, "light"), (320, "dark")):
            context, page = new_page(width, scheme)
            page.locator(".hero .cta").click()
            expect(page.locator(wizard_sel)).to_be_visible()
            step(page, "gender"); fits(page, f"{width}-{scheme}-gender"); shot(page, f"{width}-{scheme}-1-gender")
            page.locator(f'{wizard_sel} [data-gender="male"]').click()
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
            # Widest realistic values first, so a clipped field is caught.
            page.locator("#wizard-month").fill("12"); page.locator("#wizard-day").fill("28")
            fits(page, f"{width}-{scheme}-date-wide")
            page.locator("#wizard-month").fill("5")
            page.locator("#wizard-day").fill("17")
            fits(page, f"{width}-{scheme}-date"); shot(page, f"{width}-{scheme}-2-date")
            page.locator("#wizard-date-next").click()
            step(page, "time"); fits(page, f"{width}-{scheme}-time"); shot(page, f"{width}-{scheme}-3-time")
            page.locator("#wizard-back").click()
            step(page, "date")
            expect(page.locator("#wizard-year")).to_have_value("1990")
            page.locator("#wizard-date-next").click()
            page.locator("#wizard-hours button", has_text="오시").click()
            step(page, "name")
            page.locator("#wizard-name").fill("합성검토")
            fits(page, f"{width}-{scheme}-name"); shot(page, f"{width}-{scheme}-4-name")
            page.locator("#wizard-name-next").click()
            step(page, "confirm")
            summary = page.locator("#wizard-summary").inner_text()
            for text in ("남성", "양력 1990. 5. 17", "오시 (11~13시) · 12:00으로 계산", "합성검토", "한국 시간"):
                assert text in summary, (text, summary)
            fits(page, f"{width}-{scheme}-confirm"); shot(page, f"{width}-{scheme}-5-confirm")
            sent = saved_profile(page, lambda: page.locator("#wizard-submit").click())
            assert sent["birth_date"] == "1990-05-17" and sent["birth_time"] == "12:00", sent
            assert sent["birth_time_precision"] == "shichen", sent
            assert sent["gender"] == "male" and sent["display_name"] == "합성검토", sent
            assert sent["timezone"] == "한국 시간" and sent["birth_calendar"] == "solar", sent
            expect(page.locator(wizard_sel)).to_be_hidden()
            expect(page.locator("#reading-title")).to_be_visible(timeout=20000)
            card = page.locator("#profile-card")
            expect(card).to_be_hidden()
            page.get_by_role("link", name="정보 수정").click()
            expect(card).to_be_visible()
            expect(page.locator("#birth-date")).to_be_focused()
            page.locator("#display-name").fill("취소할 변경")
            page.locator("#cancel-profile").click()
            expect(card).to_be_hidden()
            expect(page.locator("#display-name")).to_have_value("합성검토")
            # With a saved profile the CTA no longer opens the wizard.
            assert page.evaluate("wizardOpen()") is False
            page.get_by_role("link", name="정보 수정").click()
            expect(card).to_be_visible()
            page.locator("#delete-button").click()
            page.locator("#confirm-delete").click()
            expect(page.locator("#empty-state")).to_be_visible()
            expect(card).to_have_attribute("hidden", "")
            expect(card).to_be_hidden()
            page.locator(".hero .cta").click()
            step(page, "gender")
            checks.append(f"edit-cancel-delete-reenter-{width}")
            checks.append(f"solar-sijin-{width}-{scheme}")
            context.close()

        # 2. Lunar leap month + 자시 after midnight.
        context, page = new_page(390)
        page.locator(".hero .cta").click()
        page.locator(f'{wizard_sel} [data-gender="female"]').click()
        page.locator(f'{wizard_sel} [data-calendar="lunar"]').click()
        expect(page.locator("#wizard-leap-label")).to_be_visible()
        page.locator("#wizard-year").fill("1987"); page.locator("#wizard-month").fill("6")
        page.locator("#wizard-day").fill("3"); page.locator("#wizard-leap").check()
        page.locator("#wizard-date-next").click()
        page.locator("#wizard-hours button", has_text="자시").click()
        expect(page.locator("#wizard-zi")).to_be_visible()
        page.locator('#wizard-zi [data-time="00:30"]').click()
        page.locator("#wizard-name-next").click()
        sent = saved_profile(page, lambda: page.locator("#wizard-submit").click())
        assert sent["birth_time_precision"] == "shichen", sent
        assert sent["birth_calendar"] == "lunar" and sent["birth_leap_month"] is True, sent
        assert sent["birth_date"] == "1987-06-03" and sent["birth_time"] == "00:30", sent
        assert sent["gender"] == "female" and sent["display_name"] == "", sent
        checks.append("lunar-leap-zi")
        context.close()

        # 3. Going back to choose an exact or unknown time drops the bucket.
        for direct in (True, False):
            context, page = new_page(390)
            page.locator(".hero .cta").click()
            page.keyboard.press("Escape")
            expect(page.locator(wizard_sel)).to_be_hidden()
            page.locator(".hero .cta").click()
            page.locator(f'{wizard_sel} [data-gender="unknown"]').click()
            expect(page.locator("#wizard-year")).to_be_focused()
            page.locator("#wizard-year").fill("2000"); page.locator("#wizard-month").fill("2")
            page.locator("#wizard-day").fill("4"); page.locator("#wizard-date-next").click()
            page.locator("#wizard-hours button", has_text="해시").click()
            page.locator("#wizard-back").click()
            if direct:
                page.locator(".wizard-exact > summary").click()
                page.locator("#wizard-time").fill("22:00")
                page.locator("#wizard-time-next").click()
            else:
                page.locator(f'{wizard_sel} .wizard-wide').click()
            page.locator("#wizard-name-next").click()
            expect(page.locator("#wizard-summary")).to_contain_text("직접 입력" if direct else "모름")
            sent = saved_profile(page, lambda: page.locator("#wizard-submit").click())
            assert sent.get("birth_time_precision", "exact") == "exact", sent
            assert sent["birth_time"] == ("22:00" if direct else "") and sent["gender"] == "unknown", sent
            expect(page.locator("#chart-warning")).to_be_visible(timeout=20000)
            expect(page.locator("#chart-warning button")).to_have_count(0)
            checks.append("bucket-to-direct-time" if direct else "bucket-to-unknown-time")
            context.close()

        # 4. "더 입력할 게 있어요" hands the answers to the full form without saving.
        context, page = new_page(390)
        page.locator(".hero .cta").click()
        page.locator(f'{wizard_sel} [data-gender="male"]').click()
        expect(page.locator("#wizard-year")).to_be_focused()
        page.locator("#wizard-year").fill("2000"); page.locator("#wizard-month").fill("2")
        page.locator("#wizard-day").fill("4"); page.locator("#wizard-date-next").click()
        page.locator("#wizard-hours button", has_text="해시").click()
        page.locator("#wizard-name-next").click()
        page.locator("#wizard-full-form").click()
        expect(page.locator(wizard_sel)).to_be_hidden()
        expect(page.locator("#birth-zone")).to_be_focused()
        expect(page.locator("#birth-date")).to_have_value("2000-02-04")
        expect(page.locator("#birth-time")).to_have_value("22:00")
        expect(page.locator("#gender")).to_have_value("male")
        checks.append("handoff-to-full-form")
        sent = saved_profile(page, lambda: page.locator("#save-button").click())
        assert sent["birth_time_precision"] == "shichen", sent
        warning = page.locator("#chart-warning")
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
        expect(warning).to_be_visible()
        expect(warning).not_to_contain_text("선택한 시진 범위")
        expect(edit).to_have_count(0)
        checks.append("boundary-notice-cleared-after-exact-edit")
        context.close()
        browser.close()

    assert not errors, errors
    assert not external, external
    result = {"checks": len(checks), "layouts": len(layouts), "page_errors": errors,
              "external_requests": external, "screenshots": shots, "output": str(args.output)}
    (args.output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result[k] for k in ("checks", "layouts", "page_errors", "external_requests")}))


if __name__ == "__main__":
    main()
