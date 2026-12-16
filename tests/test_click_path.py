"""Exercise visible link navigation without contacting a real dealership."""

import pytest
from playwright.sync_api import sync_playwright

from dealer_inquiry import js, pipeline
from dealer_inquiry.models import Report, Settings
from dealer_inquiry.pipeline import (
    Blocked, Budget, click_navigation, click_trigger, find_new_inventory,
    inspect_inventory, is_vehicle_page_here, load, open_inventory, open_vehicle,
    run_site,
)
from fixture_server import FixtureSite


def test_dry_run_clicks_inventory_and_vehicle_links(tmp_path):
    # Each destination only exposes its content if the preceding link's click
    # handler ran. Directly navigating to the extracted href cannot pass.
    with FixtureSite("i-click-path") as site:
        report = run_site(site.url, Settings(out_dir=tmp_path, dry_run=True,
                                            headless=True, budget_seconds=120))
        assert report.outcome == "dry_run_ready", report.to_dict()
        assert site.posts == []
        assert report.inventory_url.endswith("/new-inventory/")
        assert "1FTEW1EP0NFA10001" in report.vehicle_url


def test_trigger_click_survives_widget_rerender():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content("<a href='https://dealer.example/vehicle?form=inquiry'>Request Info</a>")
            page.evaluate("""() => document.querySelector('a').addEventListener('click', event => {
              event.preventDefault();
              document.body.insertAdjacentHTML('beforeend',
                '<form><label>Email<input type="email" name="email"></label><button type="submit">Send message</button></form>');
            })""")
            trigger = page.evaluate(js.TRIGGERS)[0]
            page.evaluate("() => document.querySelector('[data-di-trigger]').removeAttribute('data-di-trigger')")
            click_trigger(page.main_frame, trigger["idx"], trigger["text"])
            assert page.locator("form input[type=email]").count() == 1
        finally:
            browser.close()


def test_explicit_form_link_uses_keyboard_when_pointer_target_is_covered():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content("""<a href="https://dealer.example/vehicle?form=inquiry">Open inquiry form</a>
              <div style="position:fixed;inset:0;z-index:2"></div>""")
            page.evaluate("""() => document.querySelector('a').addEventListener('click', event => {
              event.preventDefault();
              document.body.insertAdjacentHTML('beforeend', '<form><input type=email></form>');
            })""")
            trigger = page.evaluate(js.TRIGGERS)[0]
            click_trigger(page.main_frame, trigger["idx"], trigger["text"], timeout_ms=150)
            assert page.locator("form input[type=email]").count() == 1
        finally:
            browser.close()


def test_dialog_opener_uses_keyboard_when_pointer_target_is_covered():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content("""<button type="button" target="dialog">Confirm Availability</button>
              <div style="position:fixed;inset:0;z-index:2"></div>""")
            page.evaluate("""() => document.querySelector('button').addEventListener('click', () => {
              document.body.insertAdjacentHTML('beforeend', '<form><input type=email></form>');
            })""")
            trigger = page.evaluate(js.TRIGGERS)[0]
            click_trigger(page.main_frame, trigger["idx"], trigger["text"], timeout_ms=150)
            assert page.locator("form input[type=email]").count() == 1
        finally:
            browser.close()


@pytest.mark.parametrize(
    ("status", "body", "expected", "expected_detail"),
    [
        (429, "Too many requests", "rate_limited", "HTTP 429 rate limit response"),
        (
            403,
            "Access Denied. Reference #123. See errors.edgesuite.net",
            "blocked_bot_protection",
            "Access denied by EdgeSuite (HTTP 403)",
        ),
    ],
)
def test_clicked_navigation_reports_block_without_fallback(
    tmp_path, status, body, expected, expected_detail
):
    with FixtureSite("i-click-path") as site, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(site.url)
            requests = []

            def respond(route):
                requests.append(route.request.url)
                route.fulfill(status=status, content_type="text/html", body=body)

            page.route("**/new-inventory/", respond)
            with pytest.raises(Blocked) as error:
                find_new_inventory(page, site.url, Settings(out_dir=tmp_path),
                                   Budget(60), Report(homepage=site.url))
            assert error.value.outcome == expected
            assert error.value.detail == expected_detail
            assert len(requests) == 1  # Do not retry a refusal via a direct URL.
        finally:
            browser.close()


def test_load_waits_for_automatic_security_verification_then_uses_success_response(monkeypatch):
    challenge = """<html><body>
      <h1>Performing security verification</h1>
      <p>This website uses a security service to protect against malicious bots.</p>
      <script>setTimeout(() => location.reload(), 350)</script>
    </body></html>"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            monkeypatch.setattr(page, "wait_for_load_state", lambda *args, **kwargs: None)
            requests = 0

            def respond(route):
                nonlocal requests
                requests += 1
                if requests == 1:
                    route.fulfill(status=403, content_type="text/html", body=challenge)
                else:
                    route.fulfill(status=200, content_type="text/html", body="<h1>New vehicle inventory</h1>")

            page.route("https://dealer.example/inventory/", respond)
            ok, detail = load(page, "https://dealer.example/inventory/", timeout_ms=5000)
            assert ok
            assert detail == "HTTP 200 after browser verification"
            assert requests == 2
        finally:
            browser.close()


def test_click_navigation_waits_for_automatic_security_verification(monkeypatch):
    challenge = """<html><body>
      <h1>Performing security verification</h1>
      <p>This website uses a security service to protect against malicious bots.</p>
      <script>setTimeout(() => location.reload(), 850)</script>
    </body></html>"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content('<a href="https://dealer.example/inventory/">New Inventory</a>')
            monkeypatch.setattr(page, "wait_for_load_state", lambda *args, **kwargs: None)
            monkeypatch.setattr(pipeline, "BROWSER_VERIFICATION_GRACE_MS", 1500)
            requests = 0

            def respond(route):
                nonlocal requests
                requests += 1
                if requests == 1:
                    route.fulfill(status=403, content_type="text/html", body=challenge)
                else:
                    route.fulfill(status=200, content_type="text/html", body="<h1>New vehicle inventory</h1>")

            page.route("https://dealer.example/inventory/", respond)
            ok, detail = click_navigation(
                page, page.get_by_role("link", name="New Inventory"), "https://dealer.example/"
            )
            assert ok
            assert detail == "clicked"
            assert requests == 2
        finally:
            browser.close()


def test_click_navigation_keeps_unresolved_security_verification_blocked(monkeypatch):
    challenge = """<html><body>
      <h1>Performing security verification</h1>
      <p>This website uses a security service to protect against malicious bots.</p>
    </body></html>"""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content('<a href="https://dealer.example/inventory/">New Inventory</a>')
            monkeypatch.setattr(page, "wait_for_load_state", lambda *args, **kwargs: None)
            monkeypatch.setattr(pipeline, "BROWSER_VERIFICATION_GRACE_MS", 250)
            requests = []

            def respond(route):
                requests.append(route.request.url)
                route.fulfill(status=403, content_type="text/html", body=challenge)

            page.route("https://dealer.example/inventory/", respond)
            with pytest.raises(Blocked) as error:
                click_navigation(page, page.get_by_role("link", name="New Inventory"), "https://dealer.example/")
            assert error.value.outcome == "blocked_bot_protection"
            assert error.value.detail == "Browser security verification did not complete (HTTP 403)"
            assert len(requests) == 1
        finally:
            browser.close()


@pytest.mark.parametrize("stage", ["inventory", "vehicle"])
def test_direct_url_fallback_rejects_redirect_off_dealer_site(tmp_path, stage):
    # Use intercepted requests: both destinations look valid, but neither is
    # allowed to become the successful result after a cross-site redirect.
    with FixtureSite("i-click-path") as site, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(site.url)
            target = site.url.replace("127.0.0.1", "localhost") + "redirect-target/"
            page.route("**/redirect-test", lambda route: route.fulfill(
                status=302, headers={"Location": target}))
            settings = Settings(out_dir=tmp_path)
            url = site.url + "redirect-test"
            if stage == "inventory":
                ok, detail = open_inventory(page, url, site.url, settings)
            else:
                ok, detail = open_vehicle(page, url, settings)
            assert page.url == target, (ok, detail)
            assert not ok
            assert "left dealer site" in detail
            # Prove the redirect guard, not an unrelated page-shape check, is
            # what rejected this otherwise plausible destination.
            if stage == "inventory":
                assert inspect_inventory(page, site.url)[0]
            else:
                assert is_vehicle_page_here(page)
        finally:
            browser.close()
