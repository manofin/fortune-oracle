"""Verify the shared theme control on a temporary local site with Playwright."""

from playwright.sync_api import expect, sync_playwright

from check_harujido_web_concern_preview_browser import preview


def check_theme(page, theme):
    dark = theme == "dark"
    button = page.get_by_role("button", name="다크 모드", exact=True)
    expect(button).to_have_attribute("aria-pressed", str(dark).lower())
    expect(button).to_have_attribute("title", "라이트 모드로 전환" if dark else "다크 모드로 전환")
    expect(page.locator("html")).to_have_css("color-scheme", theme)
    assert page.evaluate("""mode => {
        const matching = selector => [...document.querySelectorAll(selector)].filter(n => matchMedia(n.media).matches);
        const colors = matching('meta[name="theme-color"]'), icons = matching('link[rel="icon"]');
        const paper = getComputedStyle(document.documentElement).getPropertyValue('--paper').trim();
        const icon = mode === 'dark' ? 'compass-small-dark.svg' : 'favicon.svg';
        const mark = getComputedStyle(document.querySelector('.brand-mark')).backgroundImage;
        return colors.length === 1 && colors[0].content === paper
            && icons.length === 1 && new URL(icons[0].href).pathname === '/assets/icons/' + icon
            && mark.includes('compass-full-' + mode + '.svg');
    }""", theme)
    return button


def check_pages(browser, origin):
    with browser.new_context(color_scheme="light") as context:
        page = context.new_page()
        for path in ("/", "/2027", "/samples", "/terms", "/privacy", "/invite/", "/preview/concern"):
            assert page.goto(origin + path).ok
            page.evaluate("document.fonts.ready")
            button = check_theme(page, "light")
            for width in (320, 375, 390, 1280):
                page.set_viewport_size({"width": width, "height": 844})
                assert button.evaluate("""button => {
                    const rect = button.getBoundingClientRect();
                    const peers = document.querySelectorAll('header .brand, .topnav a, .masthead .badge');
                    return document.documentElement.scrollWidth <= innerWidth && rect.right <= innerWidth
                        && rect.width >= 44 && rect.height >= 44 && [...peers].every(el => {
                            const r = el.getBoundingClientRect();
                            return r.right <= rect.left && r.top < rect.bottom && r.bottom > rect.top;
                        });
                }"""), (path, width)
            button.press("Space")
            check_theme(page, "dark")
            expect(button).to_be_focused()
            page.reload()
            check_theme(page, "dark").press("Enter")
            check_theme(page, "light")


def check_preference(browser, origin):
    with browser.new_context(color_scheme="dark") as context:
        first, second = context.new_page(), context.new_page()
        first.goto(origin + "/")
        second.goto(origin + "/2027")
        check_theme(first, "dark")
        first.evaluate("localStorage.setItem('harujido.theme', 'invalid')")
        first.reload()
        check_theme(first, "dark")
        first.evaluate("localStorage.removeItem('harujido.theme')")
        first.emulate_media(color_scheme="light")
        toggle = check_theme(first, "light")
        assert first.evaluate("localStorage.length") == 0
        second.locator("#keyword-date").fill("19920308")
        toggle.click()
        check_theme(first, "dark")
        first.emulate_media(color_scheme="dark")
        first.emulate_media(color_scheme="light")
        check_theme(first, "dark")
        check_theme(second, "dark").click()
        check_theme(first, "light")
        expect(second.locator("#keyword-date")).to_have_value("19920308")
        first.evaluate("localStorage.removeItem('harujido.theme')")
        check_theme(second, "dark")

    with browser.new_context(color_scheme="dark") as context:
        context.add_init_script("Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }});")
        page = context.new_page()
        page.goto(origin + "/privacy")
        check_theme(page, "dark").click()
        check_theme(page, "light")

    with browser.new_context(java_script_enabled=False, color_scheme="dark") as context:
        page = context.new_page()
        page.goto(origin + "/terms")
        expect(page.locator(".theme-toggle")).to_be_hidden()
        expect(page.locator("html")).to_have_css("color-scheme", "dark")


if __name__ == "__main__":
    with preview(True) as (origin, _), sync_playwright() as p, p.chromium.launch() as browser:
        check_pages(browser, origin)
        check_preference(browser, origin)
        print("Theme controls, keyboard, persistence, system changes, tab sync and fallbacks passed.")
