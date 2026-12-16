"""Submission outcomes must be based on a new, relevant confirmation."""

import pytest
from playwright.sync_api import sync_playwright

from dealer_inquiry import heuristics as h
from dealer_inquiry.models import Report, Settings
from dealer_inquiry.pipeline import best_form, submit_and_confirm


@pytest.mark.parametrize("copy", [
    "Thank you for your interest in one of our new or used models.",
    "Thank you for visiting our dealership.",
    "Thank You!",
    "No, Thank You",
    "We have received many awards for excellent service.",
])
def test_generic_dealer_copy_is_not_a_submission_confirmation(copy):
    assert not h.success_windows(copy)


def test_existing_confirmation_does_not_become_new_when_adjacent_content_changes():
    before = "Your request has been received. Old form content"
    after = "Your request has been received. Different marketing content"
    assert not (h.success_windows(after) - h.success_windows(before))


@pytest.mark.parametrize(("message", "expected", "confirmation"), [
    ("Thank you for your interest in one of our new or used models.", "likely_submitted", ""),
    ("No, Thank You", "likely_submitted", ""),
    ("Thank you! An experienced Internet Manager will contact you shortly.", "confirmed", "will contact you"),
    ("We'll contact you shortly.", "confirmed", "we'll contact you"),
    ("We’ll contact you shortly.", "confirmed", "we’ll contact you"),
    ("One of our Internet Sales Coordinators will be contacting you soon.",
     "confirmed", "will be contacting you"),
    ("Thank you for sharing your information. One of our team members will soon be in touch.",
     "confirmed", "thank you for sharing your information"),
])
def test_post_and_closed_form_require_relevant_confirmation(tmp_path, message, expected, confirmation):
    """The browser receives a 200 POST, then shows either site copy or a lead confirmation."""
    homepage = "https://dealer.example/vehicle"
    html = """<html><head><meta charset="utf-8"></head><body>
      <p>Your request has been received.</p>
      <form id="lead">
        <h1>Request information on this vehicle</h1>
        <label>First name <input name="first_name"></label>
        <label>Email <input name="email" type="email"></label>
        <label>Phone <input name="phone" type="tel"></label>
        <button type="submit">Submit</button>
      </form>
      <p id="result" hidden></p>
      <script>
        document.querySelector('#lead').addEventListener('submit', async (event) => {
          event.preventDefault();
          await fetch('/lead', {method: 'POST'});
          document.querySelector('#lead').hidden = true;
          document.querySelector('#result').textContent = MESSAGE;
          document.querySelector('#result').hidden = false;
        });
      </script>
    </body></html>""".replace("MESSAGE", repr(message))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(homepage, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.route("https://dealer.example/lead", lambda route: route.fulfill(status=200, body="ok"))
        page.goto(homepage)
        scope = best_form(page)
        assert scope is not None
        report = Report(homepage=homepage)
        result = submit_and_confirm(page, scope, Settings(confirm_seconds=1), report, tmp_path)
        assert result == expected
        assert "POST status 200; form closed True" in report.stages[-1].detail
        assert report.confirmation == confirmation
        browser.close()


def test_inline_form_confirmation_is_new_even_if_same_copy_was_elsewhere(tmp_path):
    homepage = "https://dealer.example/vehicle"
    html = """<html><head><meta charset="utf-8"></head><body>
      <p>We'll contact you shortly.</p>
      <form id="lead">
        <label>First name <input name="first_name"></label>
        <label>Email <input name="email" type="email"></label>
        <label>Phone <input name="phone" type="tel"></label>
        <button type="submit">Quick Quote</button>
      </form>
      <script>
        document.querySelector('#lead').addEventListener('submit', async (event) => {
          event.preventDefault();
          await fetch('/lead', {method: 'POST'});
          document.querySelector('#lead').innerHTML = "<p>We'll contact you shortly.</p>";
        });
      </script>
    </body></html>"""

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(homepage, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.route("https://dealer.example/lead", lambda route: route.fulfill(status=200, body="ok"))
        page.goto(homepage)
        scope = best_form(page)
        assert scope is not None
        report = Report(homepage=homepage)
        outcome = submit_and_confirm(page, scope, Settings(confirm_seconds=1), report, tmp_path)
        assert outcome == "confirmed"
        assert report.confirmation == "we'll contact you"
        assert "form closed False" in report.stages[-1].detail
        browser.close()
