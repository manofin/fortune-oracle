"""Check 'AI 질문용 원국 복사' in a temporary loopback preview with a synthetic profile.

    python scripts/check_harujido_web_chart_copy_browser.py --output DIR
"""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from check_harujido_web_font_budget_browser import preview
from harujido_web_browser_forms import open_delete_dialog, open_reading_view, settle

PROFILE = {"display_name": "가상별명", "birth_date": "1992-03-08", "birth_time": "07:30",
           "gender": "female", "timezone": "Asia/Seoul"}
MODULE = "/assets/chart-copy.js"


def open_chart(browser, base, width, scheme, *, clipboard="ok", hold=None):
    context = browser.new_context(viewport={"width": width, "height": 844}, color_scheme=scheme)
    if clipboard == "ok":
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
    else:
        context.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: () => Promise.reject(new Error('denied'))}})""")
    page = context.new_page()
    requests, errors = [], []
    page.on("request", lambda request: requests.append(request))
    page.on("pageerror", lambda error: errors.append(str(error)))
    if hold is not None:
        page.route("**" + MODULE, lambda route: hold.append(route))
    page.goto(base, wait_until="networkidle")
    assert not any(MODULE in request.url for request in requests), "The first visit must not load the module"
    session = context.request.get(base + "/api/session").json()
    saved = context.request.put(base + "/api/profile", data=PROFILE, headers={"X-CSRF-Token": session["csrf"]})
    assert saved.ok, saved.text()
    page.goto(base, wait_until="networkidle")
    expect(page.locator("#reading-panel")).to_be_visible(timeout=30000)
    open_reading_view(page, "today")
    expect(page.locator("#chart-section")).to_be_visible(timeout=30000)
    if hold is None:
        expect(page.locator("#chart-copy")).to_have_count(1)
    return context, page, requests, errors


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
        for width, scheme in ((390, "light"), (390, "dark"), (320, "light"), (1280, "light"), (1280, "dark")):
            context, page, requests, errors = open_chart(browser, base, width, scheme)
            button = page.get_by_role("button", name="AI 질문용 원국 복사")
            before = len(requests)
            button.click()
            expect(page.locator("#chart-copy .status")).to_have_text("복사했어요. 쓰는 AI에 붙여 넣어 보세요.")
            text = page.evaluate("navigator.clipboard.readText()")
            assert text.startswith("[사주 원국]\n년주: 임신(壬申)\n월주: 계묘(癸卯)\n일주: 계미(癸未)\n시주: 병진(丙辰)\n"), text
            assert all(part in text for part in ("현재 대운: ", "올해 세운: ", "계산 기준: 시계 시각"))
            assert not any(part in text for part in ("가상별명", "1992", "07:30"))
            assert len(requests) == before, "Copying must not send a request"
            assert all(request.url.startswith((base, "data:", "blob:")) for request in requests)
            assert button.bounding_box()["height"] >= 44
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            settle(page)
            page.locator("#chart-copy").evaluate("node => node.scrollIntoView({block: 'center'})")
            page.screenshot(path=out / f"{width}-{scheme}-copied.png")
            assert not errors, errors
            print(f"PASS {width} {scheme}: copy, notice, no request")
            context.close()

        context, page, _, errors = open_chart(browser, base, 390, "light", clipboard="denied")
        page.get_by_role("button", name="AI 질문용 원국 복사").click()
        field = page.get_by_label("복사할 원국")
        expect(field).to_be_focused()
        assert field.evaluate("node => node.value.slice(node.selectionStart, node.selectionEnd) === node.value && node.value.length > 50")
        assert field.evaluate("node => node.scrollHeight <= node.clientHeight + 1"), "The whole text must show"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out / "390-light-denied.png")
        field.blur()  # The bottom menu hides while a field has focus.
        delete_profile(page)
        expect(page.locator("#chart-copy")).to_have_count(0)
        assert "임신(壬申)" not in page.content()
        assert not errors, errors
        print("PASS clipboard denied: selectable text; deleting the profile removes it")
        context.close()

        held = []
        context, page, _, errors = open_chart(browser, base, 390, "light", hold=held)
        assert held, "The module should have been requested"
        delete_profile(page)
        for route in held:
            route.continue_()
        page.wait_for_load_state("networkidle")
        settle(page)
        expect(page.locator("#chart-copy")).to_have_count(0)
        assert not errors, errors
        print("PASS late module load after deletion brings nothing back")
        context.close()
        browser.close()


if __name__ == "__main__":
    main()
