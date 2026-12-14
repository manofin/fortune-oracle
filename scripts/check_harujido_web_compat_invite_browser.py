"""Exercise a compatibility invite across two isolated Chromium contexts on loopback."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_special_form


# Fictional inputs, never an operator profile. Use a custom zone to distinguish
# a disclosure from the static zone choices offered to every visitor.
SENDER_DATE = "1983-03-19"
SENDER_TIME = "18:27"
SENDER_ZONE = "Pacific/Marquesas"
SENDER_NAME = "가상초대테스트"
RECIPIENT_DATE = "1998-07-24"
RECIPIENT_TIME = "08:43"
INVALID_NOTICE = "만료되었거나 취소된 초대 링크예요."


def assert_private(text, private_values, surface):
    assert all(value not in text for value in private_values), f"Private value found in {surface}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base = args.url.rstrip("/")
    origin = urlsplit(base)
    assert origin.scheme == "http" and origin.hostname in {"127.0.0.1", "localhost"}
    assert not any((origin.username, origin.password, origin.path, origin.query, origin.fragment))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        sender = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        recipient = browser.new_context(viewport={"width": 390, "height": 844})
        external_requests, errors, requests = [], [], []

        def only_local(route):
            if urlsplit(route.request.url).netloc != origin.netloc:
                external_requests.append(route.request.resource_type)
                route.abort()
            else:
                route.continue_()

        for context in (sender, recipient):
            context.route("**/*", only_local)
        assert sender.request.get(base + "/healthz").json()["version"] == "local-preview"
        owner = sender.new_page()
        guest = recipient.new_page()
        for page in (owner, guest):
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
        guest.on("request", lambda request: requests.append((request.method, request.url)))

        owner.goto(base)
        open_birth_form(owner)
        owner.locator("#display-name").fill(SENDER_NAME)
        owner.locator("#birth-date").fill(SENDER_DATE)
        owner.locator("#unknown-time").uncheck()
        owner.locator("#birth-time").fill(SENDER_TIME)
        owner.locator("#gender").select_option("female")
        owner.locator("#birth-zone").select_option("custom")
        owner.locator("#birth-zone-custom").fill(SENDER_ZONE)
        owner.locator("#save-button").click()
        expect(owner.locator("#daily-result")).to_be_visible(timeout=30000)
        chart = sender.request.get(base + "/api/chart").json()
        assert chart["computed"]
        pillars = list(chart["pillars"].values())
        assert len(pillars) == 4 and all(pillars)
        private = [SENDER_DATE[:4], SENDER_DATE, SENDER_TIME, SENDER_ZONE, SENDER_NAME, "female", *pillars]

        open_special_form(owner, "compat")
        for term in ("5회", "72시간", "합·충"):
            expect(owner.locator("#invite-controls")).to_contain_text(term)
        owner.locator("#invite-create").click()
        expect(owner.locator("#invite-copy")).to_be_visible()
        owner.locator("#invite-copy").click()
        link = owner.evaluate("navigator.clipboard.readText()")
        assert link == owner.locator("#invite-url").input_value()
        parts = urlsplit(link)
        assert parts.scheme == origin.scheme and parts.netloc == origin.netloc
        assert parts.path == "/invite/" and not parts.query and re.fullmatch(r"[A-Za-z0-9_-]{32}", parts.fragment)
        assert_private(link, private, "invite URL")

        with guest.expect_response(lambda res: res.url.endswith("/api/compat/invite/preview")) as preview:
            guest.goto(link)
        assert preview.value.ok
        assert_private(json.dumps(preview.value.json(), ensure_ascii=False), private, "invite metadata")
        expect(guest.locator("#invite-form")).to_be_visible()
        expect(guest.locator("#invite-intro")).to_contain_text("합·충")
        for term in ("5회", "72시간"):
            expect(guest.locator("#invite-form")).to_contain_text(term)
        assert_private(guest.content(), private, "recipient form")
        guest.locator("#invite-date").fill(RECIPIENT_DATE)
        guest.locator("#invite-unknown-time").uncheck()
        guest.locator("#invite-time").fill(RECIPIENT_TIME)
        with guest.expect_response(lambda res: res.url.endswith("/api/compat/invite/read")) as reading:
            guest.locator("#invite-submit").click()
        result = reading.value.json()
        assert reading.value.ok and result["computed"] and result["text"]
        assert_private(json.dumps(result, ensure_ascii=False), private + [RECIPIENT_DATE, RECIPIENT_TIME], "result JSON")
        expect(guest.locator("#invite-result")).to_contain_text(result["text"].splitlines()[0])
        expect(guest.locator("#invite-start")).to_be_visible()
        assert urlsplit(guest.locator("#invite-start").evaluate("el => el.href")).path == "/"
        assert_private(guest.content(), private, "rendered result")
        expect(guest.locator("#invite-date")).to_have_value("")
        expect(guest.locator("#invite-time")).to_have_value("")

        # The first four visits after the initial reading still admit a calculation.
        for _ in range(4):
            guest.reload()
            guest.locator("#invite-date").fill(RECIPIENT_DATE)
            with guest.expect_response(lambda res: res.url.endswith("/api/compat/invite/read")) as reading:
                guest.locator("#invite-submit").click()
            assert reading.value.ok and reading.value.json()["computed"]
            expect(guest.locator("#invite-result")).to_be_visible()
        with guest.expect_response(lambda res: res.url.endswith("/api/compat/invite/preview")) as exhausted:
            guest.reload()
        assert exhausted.value.status == 404
        expect(guest.locator("#invite-status")).to_contain_text(INVALID_NOTICE)
        expect(guest.locator("#invite-result")).to_be_hidden()
        expect(guest.locator("#invite-form")).to_be_hidden()

        # Keep a form open on a fresh link while the owner deletes the profile.
        with owner.expect_response(lambda res: res.request.method == "POST" and res.url.endswith("/api/compat/invite")):
            owner.locator("#invite-create").click()
        expect(owner.locator("#invite-url")).not_to_have_value(link)
        replacement = owner.locator("#invite-url").input_value()
        assert replacement.startswith(base + "/invite/#")
        guest.goto(replacement)
        guest.locator("#invite-date").fill(RECIPIENT_DATE)
        open_delete_dialog(owner)
        with owner.expect_response(lambda res: res.request.method == "DELETE" and res.url.endswith("/api/profile")) as deletion:
            owner.locator("#confirm-delete").click()
        assert deletion.value.ok
        with guest.expect_response(lambda res: res.url.endswith("/api/compat/invite/read")) as rejected:
            guest.locator("#invite-submit").click()
        assert rejected.value.status in (404, 410)
        expect(guest.locator("#invite-status")).to_contain_text(INVALID_NOTICE)
        with guest.expect_response(lambda res: res.url.endswith("/api/compat/invite/preview")) as invalid:
            guest.reload()
        assert invalid.value.status in (404, 410)
        expect(guest.locator("#invite-status")).to_contain_text(INVALID_NOTICE)
        expect(guest.locator("#invite-result")).to_be_hidden()
        expect(guest.locator("#invite-form")).to_be_hidden()

        api_paths = set()
        for method, url in requests:
            # URL fragments are local; Playwright may retain them for navigation events.
            parsed = urlsplit(url)
            assert not parsed.query
            assert_private(parsed.path, [parts.fragment, urlsplit(replacement).fragment, *private,
                                         RECIPIENT_DATE, RECIPIENT_TIME], "request URL")
            if parsed.path.startswith("/api/"):
                api_paths.add((method, parsed.path))
        assert api_paths == {("POST", "/api/compat/invite/preview"), ("POST", "/api/compat/invite/read")}
        assert not recipient.cookies()
        assert guest.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        guest.locator("#invite-start").click()
        expect(guest.locator("#entry-wizard")).to_be_visible()
        expect(guest.locator("#birth-date")).to_have_value("")
        assert not errors and not external_requests
        version = browser.version
        recipient.close()
        sender.close()
        browser.close()

    args.output.mkdir(parents=True, exist_ok=True)
    report = {"browser": "chromium", "version": version, "contexts": 2,
              "passed": ["create and copy", "anonymous compatibility reading", "sender privacy",
                         "no recipient persistence", "fifth reading renders and link then expires",
                         "profile deletion invalidates the open link"]}
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
