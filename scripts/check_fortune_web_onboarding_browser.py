"""Local-only browser regressions for the first-visit step-by-step input dialog.

Run against a loopback preview (``web/preview.py``) with synthetic adult profiles.
Every request outside the preview origin is aborted and counted as a failure.

    .venv/bin/python -B web/preview.py --port 8793 &
    .venv/bin/python -B scripts/check_fortune_web_onboarding_browser.py \
        --url http://127.0.0.1:8793 --output /tmp/fortune-onboarding
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

# Wraps Storage writes so the check can prove the dialog never persists entered values.
STORAGE_PROBE = """
(() => {
  window.__storageWrites = [];
  const original = Storage.prototype.setItem;
  Storage.prototype.setItem = function (key, value) {
    window.__storageWrites.push([String(key), String(value)]);
    return original.call(this, key, value);
  };
})();
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8793")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = args.url.rstrip("/")
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    args.output.mkdir(parents=True, exist_ok=True)
    passed, errors, external = [], [], []

    with sync_playwright() as p:
        browser = p.chromium.launch()

        def only_local(route):
            if urlsplit(route.request.url).netloc == origin.netloc:
                route.continue_()
            else:
                external.append(route.request.url)
                route.abort()

        def new_page(width=390, height=844, scheme="light"):
            context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
            context.route("**/*", only_local)
            context.add_init_script(STORAGE_PROBE)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            puts = []
            page.on("request", lambda request: puts.append(json.loads(request.post_data or "{}"))
                    if urlsplit(request.url).path == "/api/profile" and request.method == "PUT" else None)
            page.goto(base)
            return context, page, puts

        def wizard_open(page):
            expect(page.locator("#onboarding")).to_have_attribute("open", "", timeout=15000)

        def step(page, name):
            expect(page.locator("#onboarding")).to_have_attribute("data-step", name)
            expect(page.locator(f'.ob-step[data-step="{name}"]')).to_be_visible()

        def enter_date(page, year, month, day):
            page.locator("#ob-year").click()
            page.keyboard.type(year)
            expect(page.locator("#ob-month")).to_be_focused()   # auto-advance after 4 digits
            page.keyboard.type(month)
            expect(page.locator("#ob-day")).to_be_focused()
            page.keyboard.type(day)

        def storage_free(page, *values):
            writes = page.evaluate("() => window.__storageWrites")
            leaked = [w for w in writes if any(v and v in w[0] + w[1] for v in values)]
            assert not leaked, leaked
            assert page.evaluate("() => history.state === null || Object.keys(history.state).every(k => k === 'fortuneOnboarding')")
            assert urlsplit(page.url).path == "/" and not urlsplit(page.url).query
            for value in values:
                assert value not in page.url

        def check_layout(page, label):
            data = page.evaluate("""() => {
              const d = document.getElementById('onboarding');
              const buttons = [...d.querySelectorAll('button')].filter(b => b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden');
              const small = buttons.filter(b => b.getBoundingClientRect().height < 44 || b.getBoundingClientRect().width < 44).map(b => b.id || b.textContent.trim());
              return {small, overflow: d.scrollWidth > d.clientWidth + 1, pageOverflow: document.documentElement.scrollWidth > innerWidth,
                      bottom: d.getBoundingClientRect().bottom, inner: innerHeight};
            }""")
            assert not data["small"], (label, data["small"])
            assert not data["overflow"] and not data["pageOverflow"], (label, data)
            assert data["bottom"] <= data["inner"] + 1, (label, data)

        # 1. First visit: opens by itself, modal, labelled, focus inside, progress announced.
        context, page, puts = new_page()
        dialog = page.locator("#onboarding")
        wizard_open(page)
        dialog = page.locator("#onboarding")
        assert dialog.evaluate("d => d.matches(':modal')")
        expect(dialog).to_have_attribute("aria-modal", "true")
        expect(dialog).to_have_attribute("aria-labelledby", "ob-title-gender")
        expect(page.locator("#ob-progress")).to_have_text("1/5단계 · 성별")
        expect(page.locator("#ob-progress")).to_have_attribute("aria-live", "polite")
        expect(page.locator("#ob-title-gender")).to_be_focused()
        assert page.evaluate("() => history.state && history.state.fortuneOnboarding === true")
        for _ in range(14):   # focus trap: Tab never leaves the dialog
            page.keyboard.press("Tab")
            assert page.evaluate("() => document.getElementById('onboarding').contains(document.activeElement)")
        page.keyboard.press("Shift+Tab")
        assert page.evaluate("() => document.getElementById('onboarding').contains(document.activeElement)")
        passed.append("no profile: dialog opens automatically, :modal + aria-modal, titled step, 1/5 announced, focus trapped")

        # 2. Happy path: solar date + 오시 -> representative 12:00, confirm wording, same PUT contract.
        page.locator('[data-gender="female"]').click()
        step(page, "date")
        expect(page.locator("#ob-progress")).to_have_text("2/5단계 · 태어난 날")
        expect(page.locator("#ob-leap-label")).to_be_hidden()
        expect(page.locator("#ob-zone-label")).to_have_text("한국 시간")
        for selector in ("#ob-year", "#ob-month", "#ob-day"):
            assert page.locator(selector).get_attribute("inputmode") == "numeric"
        enter_date(page, "1990", "05", "17")
        storage_free(page, "1990", "17")
        page.locator("#ob-date-next").click()
        step(page, "time")
        expect(page.locator(".ob-sijin-button")).to_have_count(13)
        page.locator('[data-sijin="o"]').click()
        step(page, "name")
        expect(page.locator("#ob-name")).to_be_focused()
        page.keyboard.type("가상한낮")
        page.keyboard.press("Enter")
        step(page, "confirm")
        summary = page.locator("#ob-summary").inner_text()
        assert "여성" in summary and "양력 1990년 5월 17일" in summary and "가상한낮" in summary and "한국 시간" in summary, summary
        assert "오시(11~13시) · 대표 시각 12:00 기준" in summary, summary
        expect(page.locator("#ob-time-note")).to_contain_text("대운")
        expect(page.locator("#ob-time-note")).to_contain_text("자미두수")
        storage_free(page, "가상한낮", "1990-05-17", "12:00")
        page.locator("#ob-submit").click()
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        expect(dialog).not_to_have_attribute("open", "")
        expect(page.locator("#reading-title")).to_have_text("가상한낮님의 하루")
        assert len(puts) == 1, puts
        sent = puts[0]
        assert sent["birth_date"] == "1990-05-17" and sent["birth_time"] == "12:00", sent
        assert sent["birth_calendar"] == "solar" and sent["birth_leap_month"] is False and sent["gender"] == "female", sent
        assert sent["display_name"] == "가상한낮" and sent["timezone"] == "한국 시간", sent
        assert set(sent) <= {"display_name", "birth_calendar", "birth_date", "birth_time", "timezone", "gender",
                             "birth_leap_month", "birthplace_text", "latitude", "longitude"}, sent
        page.wait_for_timeout(500)
        storage_free(page, "가상한낮", "1990-05-17")
        assert not page.evaluate("() => history.state && history.state.fortuneOnboarding")
        passed.append("solar + 오시: PUT /api/profile gets 1990-05-17 12:00 (오시 midpoint), summary says '대표 시각 12:00 기준'")

        # 3. A saved profile never shows the dialog.
        page.reload()
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        page.wait_for_timeout(400)
        expect(dialog).not_to_have_attribute("open", "")
        passed.append("saved profile: reload shows the reading, dialog stays closed")

        # 4. Delete -> first-visit state again -> dialog reopens.
        page.locator("#delete-button").click()
        page.locator("#confirm-delete").click()
        wizard_open(page)
        page.keyboard.press("Escape")
        expect(dialog).not_to_have_attribute("open", "")
        passed.append("after delete: dialog opens again; Esc closes it")
        context.close()

        # 5. Lunar + 윤달 + exact time; name skipped.
        context, page, puts = new_page()
        dialog = page.locator("#onboarding")
        wizard_open(page)
        page.locator('[data-gender="male"]').click()
        page.locator('.ob-seg label:has-text("음력")').click()
        expect(page.locator("#ob-leap-label")).to_be_visible()
        expect(page.locator("#ob-lunar-note")).to_be_visible()
        enter_date(page, "1990", "05", "10")
        page.locator("#ob-leap").check()
        page.locator("#ob-date-next").click()
        step(page, "time")
        page.locator("#ob-exact-toggle").click()
        expect(page.locator("#ob-time")).to_be_focused()
        page.locator("#ob-time-next").click()
        expect(page.locator("#ob-time-error")).to_be_visible()   # empty exact time stays in step
        step(page, "time")
        page.locator("#ob-time").fill("14:25")
        page.locator("#ob-time-next").click()
        step(page, "name")
        page.locator("#ob-name-skip").click()
        step(page, "confirm")
        summary = page.locator("#ob-summary").inner_text()
        assert "음력 1990년 5월 10일 (윤달)" in summary and "14:25" in summary and "입력 안 함" in summary and "남성" in summary, summary
        expect(page.locator("#ob-time-note")).to_be_hidden()
        page.locator("#ob-submit").click()
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        sent = puts[-1]
        assert sent["birth_calendar"] == "lunar" and sent["birth_leap_month"] is True, sent
        assert sent["birth_date"] == "1990-05-10" and sent["birth_time"] == "14:25" and sent["display_name"] == "", sent
        saved = page.request.get(base + "/api/session").json()["profile"]
        assert saved["birth_calendar"] == "lunar" and saved["birth_leap_month"] is True and saved["birth_date_input"] == "1990-05-10", saved
        expect(page.locator("#reading-title")).to_have_text("나의 하루")
        passed.append("lunar 윤달 + exact 14:25 + skipped name: leap checkbox only for 음력, server saved lunar leap profile")
        context.close()

        # 6. 자시 split keeps the civil date; 몰라요 sends no time; server lunar error returns to step 2.
        context, page, puts = new_page()
        dialog = page.locator("#onboarding")
        wizard_open(page)
        page.locator('[data-gender="female"]').click()
        enter_date(page, "1988", "11", "23")
        page.locator("#ob-date-next").click()
        page.locator('[data-sijin="ja-night"]').click()
        page.locator("#ob-name-next").click()
        summary = page.locator("#ob-summary").inner_text()
        assert "밤 자시(23~24시, 입력한 날 밤) · 대표 시각 23:30 기준" in summary and "양력 1988년 11월 23일" in summary, summary
        page.locator("#ob-back").click()
        page.locator("#ob-back").click()
        step(page, "time")
        expect(page.locator('[data-sijin="ja-night"]')).to_have_attribute("aria-pressed", "true")
        page.locator('[data-sijin="ja-dawn"]').click()
        page.locator("#ob-name-next").click()
        summary = page.locator("#ob-summary").inner_text()
        assert "새벽 자시(0~1시, 입력한 날 새벽) · 대표 시각 00:30 기준" in summary and "양력 1988년 11월 23일" in summary, summary
        # Route the save so both 자시 payloads can be compared without changing the server.
        page.route("**/api/profile", lambda route: route.fulfill(status=400, json={
            "ok": False, "field": "birth_date", "text": "가상 서버 날짜 오류"}) if route.request.method == "PUT" else route.continue_())
        page.locator("#ob-submit").click()
        step(page, "date")
        expect(page.locator("#ob-date-error")).to_have_text("가상 서버 날짜 오류")
        expect(page.locator("#ob-year")).to_have_attribute("aria-invalid", "true")
        expect(dialog).to_have_attribute("open", "")
        assert puts[-1]["birth_date"] == "1988-11-23" and puts[-1]["birth_time"] == "00:30", puts[-1]
        page.unroute("**/api/profile")
        page.locator("#ob-date-next").click()
        page.locator('[data-sijin="ja-night"]').click()
        page.locator("#ob-name-next").click()
        page.route("**/api/profile", lambda route: route.fulfill(status=400, json={
            "ok": False, "field": "birth_time", "text": "가상 서버 시각 오류"}) if route.request.method == "PUT" else route.continue_())
        page.locator("#ob-submit").click()
        step(page, "time")
        expect(page.locator("#ob-time-error")).to_have_text("가상 서버 시각 오류")
        assert puts[-1]["birth_date"] == "1988-11-23" and puts[-1]["birth_time"] == "23:30", puts[-1]
        page.unroute("**/api/profile")
        passed.append("자시 split: 새벽 자시 -> 1988-11-23 00:30, 밤 자시 -> 1988-11-23 23:30 (date unchanged); server date/time errors jump back into the step")
        page.locator("#ob-unknown").click()
        expect(page.locator("#ob-unknown")).to_have_attribute("aria-pressed", "true")
        page.locator("#ob-name-next").click()
        assert "모름" in page.locator("#ob-summary").inner_text()
        expect(page.locator("#ob-time-note")).to_contain_text("시주와 대운")
        page.locator("#ob-submit").click()
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        assert puts[-1]["birth_time"] == "", puts[-1]
        assert page.request.get(base + "/api/session").json()["profile"]["birth_time"] in ("", None)
        passed.append("몰라요: explicit unknown time saved with birth_time empty (#26 semantics)")
        context.close()

        # 7. Invalid dates stay inside the step; server lunar validation surfaces there too.
        context, page, puts = new_page()
        dialog = page.locator("#onboarding")
        wizard_open(page)
        page.locator('[data-gender="unknown"]').click()
        enter_date(page, "1990", "02", "30")
        page.locator("#ob-date-next").click()
        step(page, "date")
        expect(page.locator("#ob-date-error")).to_have_text("실제 달력에 있는 날짜를 입력해 주세요.")
        expect(page.locator("#ob-day")).to_have_attribute("aria-invalid", "true")
        page.locator("#ob-year").fill("2999")
        page.locator("#ob-month").fill("01")
        page.locator("#ob-day").fill("01")
        page.locator("#ob-date-next").click()
        expect(page.locator("#ob-date-error")).to_have_text("출생일은 오늘 이전 날짜로 입력해 주세요.")
        page.locator('.ob-seg label:has-text("음력")').click()
        page.locator("#ob-year").fill("1991")
        page.locator("#ob-month").fill("05")
        page.locator("#ob-day").fill("01")
        page.locator("#ob-leap").check()      # 1991 has no leap month: only the server knows
        page.locator("#ob-date-next").click()
        page.locator("#ob-unknown").click()
        page.locator("#ob-name-skip").click()
        assert "선택 안 함" in page.locator("#ob-summary").inner_text()
        page.locator("#ob-submit").click()
        step(page, "date")
        expect(page.locator("#ob-date-error")).to_contain_text("윤달")
        expect(dialog).to_have_attribute("open", "")
        assert puts[-1]["gender"] == "unknown"
        assert page.request.get(base + "/api/session").json()["profile"] is None
        passed.append("invalid solar date, future date and server-rejected lunar leap month all stay in step 2 with a field error")
        context.close()

        # 8. Close (x), Esc and the browser back button land on the full form with values carried over.
        context, page, puts = new_page()
        dialog = page.locator("#onboarding")
        wizard_open(page)
        page.evaluate("() => { window.__sameDocument = true; }")
        page.locator('[data-gender="male"]').click()
        enter_date(page, "1985", "11", "03")
        page.locator("#ob-date-next").click()
        page.locator('[data-sijin="sul"]').click()
        page.locator("#ob-name").fill("가상닫기")
        page.locator("#ob-close").click()
        expect(dialog).not_to_have_attribute("open", "")
        expect(page.locator("#gender")).to_have_value("male")
        expect(page.locator("#birth-date")).to_have_value("1985-11-03")
        expect(page.locator("#unknown-time")).not_to_be_checked()
        expect(page.locator("#birth-time")).to_have_value("20:00")
        expect(page.locator("#display-name")).to_have_value("가상닫기")
        expect(page.locator("#display-name")).to_be_focused()
        assert not page.evaluate("() => history.state && history.state.fortuneOnboarding")
        assert len(puts) == 0
        passed.append("close (x): full form keeps 남성 / 1985-11-03 / 술시 20:00 / name, focus on the matching field, no save")

        page.locator(".hero .cta").click()
        wizard_open(page)
        expect(page.locator('[data-gender="male"]')).to_have_attribute("aria-pressed", "true")
        page.locator('[data-gender="male"]').click()
        expect(page.locator("#ob-year")).to_have_value("1985")
        page.locator("#ob-year").fill("1986")
        page.go_back()
        expect(dialog).not_to_have_attribute("open", "")
        assert page.evaluate("() => window.__sameDocument === true"), "back button left the page"
        assert urlsplit(page.url).netloc == origin.netloc
        expect(page.locator("#birth-date")).to_have_value("1986-11-03")
        passed.append("hero CTA reopens the dialog prefilled; browser/Android back closes it in the same document and carries values")

        page.locator(".hero .cta").click()
        wizard_open(page)
        page.locator('[data-gender="female"]').click()
        page.keyboard.press("Escape")
        expect(dialog).not_to_have_attribute("open", "")
        expect(page.locator("#gender")).to_have_value("female")
        expect(page.locator("#birth-date")).to_be_focused()
        page.locator(".hero .cta").click()
        wizard_open(page)
        page.locator('[data-gender="female"]').click()
        page.locator("#ob-abroad").click()
        expect(dialog).not_to_have_attribute("open", "")
        expect(page.locator("#birth-zone")).to_be_focused()
        page.locator("#birth-zone").select_option("custom")
        page.locator("#birth-zone-custom").fill("Europe/Paris")
        page.locator("#save-button").click()
        expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        saved = page.request.get(base + "/api/session").json()["profile"]
        assert saved["timezone"] == "Europe/Paris" and saved["birth_date"] == "1986-11-03" and saved["birth_time"] == "20:00", saved
        storage_free(page, "가상닫기", "1986-11-03")
        passed.append("Esc closes onto the form; '해외에서 태어났어요' opens the full form timezone (#34) and the full form still saves")
        context.close()

        # 9. Typing into the full form before the session resolves keeps the dialog closed.
        context = browser.new_context(viewport={"width": 390, "height": 844})
        context.route("**/*", only_local)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        held = []
        page.route("**/api/session", lambda route: held.append(route))
        page.goto(base)
        page.locator("#display-name").fill("가상먼저")
        held.pop().continue_()
        page.unroute("**/api/session")
        expect(page.locator("#save-button")).to_be_enabled()
        page.wait_for_timeout(300)
        expect(page.locator("#onboarding")).not_to_have_attribute("open", "")
        passed.append("full form already in use before the session is ready: dialog does not open over it")
        context.close()

        # 10. 320/390, light/dark: every step fits, controls >= 44px; keyboard-up height keeps the CTA visible.
        for width, scheme in ((320, "light"), (320, "dark"), (390, "light"), (390, "dark")):
            context, page, puts = new_page(width, 640, scheme)
            wizard_open(page)
            shots = []

            def shot(name):
                page.wait_for_timeout(300)   # let the progress dot transition settle
                check_layout(page, f"{width}-{scheme}-{name}")
                path = args.output / f"onboarding-{width}-{scheme}-{name}.png"
                page.screenshot(path=str(path))
                shots.append(path)

            shot("1-gender")
            page.locator('[data-gender="female"]').click()
            enter_date(page, "1992", "08", "14")
            shot("2-date")
            page.locator("#ob-date-next").click()
            shot("3-time")
            page.locator('[data-sijin="sa"]').click()
            shot("4-name")
            page.locator("#ob-name-next").click()
            shot("5-confirm")
            # A software keyboard leaves roughly 360px; the primary action must stay on screen.
            page.set_viewport_size({"width": width, "height": 360})
            page.locator("#ob-back").click()
            page.locator("#ob-back").click()
            page.locator("#ob-back").click()
            page.locator("#ob-day").focus()
            for target in ("#ob-day", "#ob-date-next"):
                box = page.locator(target).bounding_box()
                assert box and box["y"] >= 0 and box["y"] + box["height"] <= 360 + 1, (width, scheme, target, box)
            page.locator("#ob-date-next").click()
            page.locator('[data-sijin="sa"]').click()
            page.locator("#ob-name-next").click()
            page.locator("#ob-submit").scroll_into_view_if_needed()
            box = page.locator("#ob-submit").bounding_box()
            assert box and box["y"] + box["height"] <= 360 + 1, (width, scheme, box)
            assert page.evaluate("() => getComputedStyle(document.getElementById('onboarding')).backgroundColor") != ""
            context.close()
        passed.append("320/390 x light/dark: all five steps fit without horizontal overflow, buttons >= 44px, CTA visible at 360px height")

        browser.close()

    assert not errors, errors
    assert not external, external
    report = {"passed": passed, "page_errors": errors, "external_requests": external}
    (args.output / "onboarding-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for line in passed:
        print("PASS", line)
    print(f"{len(passed)} checks passed · external requests 0 · page errors 0")


if __name__ == "__main__":
    main()
