"""A delayed third-party vehicle widget exposes a form only after its CTA is clicked."""

import pytest
from playwright.sync_api import sync_playwright

from dealer_inquiry import heuristics, js
from dealer_inquiry.models import Contact, Report, Settings
from dealer_inquiry.pipeline import (
    Budget,
    BudgetExceeded,
    Scope,
    accept_cookie_notice_if_only_choice,
    fill_form,
    best_form,
    choose_submit,
    open_inquiry_form,
    submission_consent_blocker,
    submission_guard_reason,
)


@pytest.mark.parametrize("form_tag", ["form", "div"])
@pytest.mark.parametrize("reject_text", ["Deny targeting cookies", "Deny marketing cookies"])
def test_delayed_embedded_widget_form_is_opened_and_filled_without_submit(tmp_path, form_tag, reject_text):
    homepage = "https://dealer.example/vehicle"
    widget = "https://widget.example/vehicle"
    html = """<html><body><script>
      setTimeout(() => {
        const consent = document.createElement('button');
        consent.textContent = 'REJECT_TEXT';
        consent.onclick = () => {
          consent.remove();
          setTimeout(() => {
            const iframe = document.createElement('iframe');
            iframe.src = 'https://widget.example/vehicle';
            document.body.appendChild(iframe);
          }, 400);
        };
        document.body.appendChild(consent);
      }, 400);
    </script></body></html>""".replace("REJECT_TEXT", reject_text)
    frame_html = """<html><body>
      <a href='/vehicle?form=lead' aria-label='Open Unlock Price &amp; Speak with Expert form'
         onclick="event.preventDefault(); setTimeout(() => document.querySelector('#lead').style.display='block', 600)">Details</a>
      <FORM_TAG id='lead' role='dialog' style='display:none' onsubmit='event.preventDefault(); window.submitted=true'>
        <h2>See Your Price</h2>
        <div class='field-group'>
        <label>First Name <input name='firstName'></label>
        <label>Last Name <input name='lastName'></label>
        <label>Email <input name='email' type='email'></label>
        <label>Phone <input name='phone' type='tel'></label>
        </div>
        <button type='submit' onclick='window.submitted=true'>Unlock the best price</button>
      </FORM_TAG></body></html>""".replace("FORM_TAG", form_tag)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(homepage, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.route(widget, lambda route: route.fulfill(body=frame_html, content_type="text/html"))
        page.goto(homepage)
        report = Report(homepage=homepage, dry_run=True)
        settings = Settings(out_dir=tmp_path, dry_run=True)
        scope = open_inquiry_form(page, homepage, settings, Budget(30), report)
        assert scope is not None
        assert scope.frame.url == widget
        fill_form(scope, Contact(), report)
        assert scope.frame.locator("input[name=firstName]").input_value() == "Test"
        assert scope.frame.locator("input[name=lastName]").input_value() == "Lead"
        assert scope.frame.locator("input[name=email]").input_value()
        assert not scope.frame.evaluate("Boolean(window.submitted)")
        browser.close()


@pytest.mark.parametrize("form_tag", ["form", "div"])
@pytest.mark.parametrize("fields", ["<input name='firstName'><input name='phone' type='tel'>", "<input name='email' type='email'>", "<label>Email<input type='text'></label>"])
def test_unrecognized_form_submit_is_never_clicked_as_trigger(tmp_path, form_tag, fields):
    html = """<html><body>
      <FORM_TAG>FIELDS
        <button type='button' onclick="window.clicked=true; fetch('https://dealer.example/lead', {method:'POST'})">Unlock Price</button>
      </FORM_TAG>
    </body></html>""".replace("FORM_TAG", form_tag).replace("FIELDS", fields)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        posts = []
        page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        page.set_content(html)
        report = Report(homepage="https://dealer.example", dry_run=True)
        with pytest.raises(BudgetExceeded):
            open_inquiry_form(page, "https://dealer.example", Settings(out_dir=tmp_path, dry_run=True), Budget(2), report)
        assert not page.evaluate("Boolean(window.clicked)")
        assert posts == []
        browser.close()


def test_search_inputs_do_not_hide_an_inquiry_trigger():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content("""<main><section><label>Search<input type='text'></label><input type='submit' value='Search'>
        <button type='button'>Check Availability</button></section></main>""")
        triggers = page.evaluate(js.TRIGGERS)
        ranked = heuristics.rank_triggers(triggers, "https://dealer.example")
        assert [text for _, _, text in ranked] == ["Check Availability"]
        browser.close()


def test_text_widget_opens_phone_message_form_and_dry_run_never_submits(tmp_path):
    homepage = "https://dealer.example/vehicle"
    html = """<html><head><style>
      @keyframes wobble { from { transform: translateY(0); } to { transform: translateY(4px); } }
      #text-widget { animation: wobble .12s infinite alternate; }
    </style></head><body>
      <button id="text-widget">Text</button>
      <script>
        document.querySelector('#text-widget').addEventListener('click', () => {
          const modal = document.createElement('div');
          modal.setAttribute('role', 'dialog');
          modal.innerHTML = `<h2>Text Us</h2><p>Get information on a vehicle.</p>
            <form id="message-form">
              <label>Name<input name="name" placeholder="Name"></label>
              <label>Mobile Phone Number<input name="phoneNumber" type="tel" placeholder="Mobile Phone Number"></label>
              <label>Message<textarea name="message" placeholder="Message"></textarea></label>
              <p>By clicking Submit, you consent to receiving communications via text message, including recurring automated marketing calls and texts.</p>
              <button type="submit">Submit message</button>
            </form>`;
          modal.querySelector('form').addEventListener('submit', event => {
            event.preventDefault(); window.submitted = true;
          });
          document.body.appendChild(modal);
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        report = Report(homepage=homepage, dry_run=True)
        settings = Settings(out_dir=tmp_path, dry_run=True)
        scope = open_inquiry_form(page, homepage, settings, Budget(10), report)
        assert scope is not None
        fill_form(scope, Contact(), report)
        assert scope.frame.locator("input[name=name]").input_value() == "Test Lead"
        assert scope.frame.locator("input[name=phoneNumber]").input_value() == Contact().phone
        assert scope.frame.locator("textarea[name=message]").input_value() == Contact().message
        assert submission_guard_reason(scope, report) == (
            "submitting this inquiry explicitly consents to recurring marketing communications"
        )
        assert not page.evaluate("Boolean(window.submitted)")
        browser.close()


@pytest.mark.parametrize("required", [False, True])
def test_prechecked_marketing_opt_in_is_cleared_and_required_one_blocks(tmp_path, required):
    required_attr = "required" if required else ""
    html = f"""<html><body><form>
      <label>First Name <input name='firstName'></label>
      <label>Last Name <input name='lastName'></label>
      <label>Email <input name='email' type='email'></label>
      <label><input type='checkbox' name='marketing' checked {required_attr}>
        I agree to receive marketing and promotional SMS messages</label>
      <button type='submit'>Submit</button>
    </form></body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        selectors = ["input[name=firstName]", "input[name=lastName]", "input[name=email]", "input[name=marketing]"]
        fields = [
            {"idx": i, "tag": "input", "type": typ, "name": name, "label": label, "placeholder": "",
             "aria_label": "", "id": "", "required": req, "value": "", "checked": checked, "visible": True}
            for i, (typ, name, label, req, checked) in enumerate([
                ("text", "firstName", "First Name", False, False),
                ("text", "lastName", "Last Name", False, False),
                ("email", "email", "Email", False, False),
                ("checkbox", "marketing", "I agree to receive marketing and promotional SMS messages", required, True),
            ])
        ]
        for i, selector in enumerate(selectors):
            page.locator(selector).evaluate("(el, index) => el.setAttribute('data-di-field', String(index))", i)
        scope = Scope(frame=page.main_frame, scan={"fields": fields, "scope": 0, "kind": "form"})
        report = Report(homepage="https://dealer.example/vehicle", dry_run=True)
        fill_form(scope, Contact(), report)
        assert not page.locator("input[name=marketing]").is_checked()
        blocker = submission_consent_blocker(report)
        assert (blocker is not None) is required
        browser.close()


def test_submission_guard_stops_when_submit_copy_accepts_terms():
    scope = Scope(
        frame=None,
        scan={"scope": 0, "text": "By submitting this form, you agree to the Terms of Use."},
    )
    report = Report(homepage="https://dealer.example/vehicle")
    assert submission_guard_reason(scope, report, accept_marketing_consent=True) == (
        "submitting this inquiry explicitly accepts Terms of Use"
    )


def test_submission_guard_stops_when_submit_copy_grants_marketing_consent():
    scope = Scope(
        frame=None,
        scan={"scope": 0, "text": "By clicking Submit, you consent to recurring automated marketing calls and texts."},
    )
    report = Report(homepage="https://dealer.example/vehicle", dry_run=True)
    assert submission_guard_reason(scope, report) == (
        "submitting this inquiry explicitly consents to recurring marketing communications"
    )
    assert submission_guard_reason(scope, report, accept_marketing_consent=True) is None


@pytest.mark.parametrize("required", [False, True])
def test_explicit_marketing_consent_checks_marketing_box(tmp_path, required):
    required_attr = "required" if required else ""
    html = f"""<html><body><form>
      <label>First Name <input name='firstName'></label>
      <label>Last Name <input name='lastName'></label>
      <label>Email <input name='email' type='email'></label>
      <label><input type='checkbox' name='marketing' {required_attr}>
        I agree to receive marketing and promotional SMS messages</label>
      <button type='submit'>Submit</button>
    </form></body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        selectors = ["input[name=firstName]", "input[name=lastName]", "input[name=email]", "input[name=marketing]"]
        fields = [
            {"idx": i, "tag": "input", "type": typ, "name": name, "label": label, "placeholder": "",
             "aria_label": "", "id": "", "required": req, "value": "", "checked": False, "visible": True}
            for i, (typ, name, label, req) in enumerate([
                ("text", "firstName", "First Name", False),
                ("text", "lastName", "Last Name", False),
                ("email", "email", "Email", False),
                ("checkbox", "marketing", "I agree to receive marketing and promotional SMS messages", required),
            ])
        ]
        for i, selector in enumerate(selectors):
            page.locator(selector).evaluate("(el, index) => el.setAttribute('data-di-field', String(index))", i)
        scope = Scope(frame=page.main_frame, scan={"fields": fields, "scope": 0, "kind": "form"})
        report = Report(homepage="https://dealer.example/vehicle")
        fill_form(scope, Contact(), report, accept_marketing_consent=True)
        assert page.locator("input[name=marketing]").is_checked()
        assert submission_consent_blocker(report) is None
        assert any("explicit marketing consent" in field["action"] for field in report.fields)
        browser.close()


def test_marketing_checkbox_with_terms_link_is_not_a_terms_acceptance():
    label = (
        "By checking this box, you agree to receive customer care and marketing text messages. "
        "For more information, please review our Privacy Policy and Terms of Service."
    )
    assert heuristics.is_marketing_opt_in(label)
    assert not heuristics.is_terms_acceptance(label)


def test_marketing_consent_flag_does_not_accept_terms_checkbox():
    html = """<html><body><form>
      <label><input type='checkbox' name='terms' required>
        I accept the Terms of Use and agree to receive marketing messages</label>
    </form></body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        page.locator("input[name=terms]").evaluate("el => el.setAttribute('data-di-field', '0')")
        scope = Scope(
            frame=page.main_frame,
            scan={"fields": [{
                "idx": 0, "tag": "input", "type": "checkbox", "name": "terms",
                "label": "I accept the Terms of Use and agree to receive marketing messages",
                "placeholder": "", "aria_label": "", "id": "", "required": True,
                "value": "", "checked": False, "visible": True,
            }], "scope": 0, "kind": "form"},
        )
        report = Report(homepage="https://dealer.example/vehicle")
        fill_form(scope, Contact(), report, accept_marketing_consent=True)
        assert not page.locator("input[name=terms]").is_checked()
        assert submission_consent_blocker(report) is not None
        browser.close()


def test_form_opening_anchor_survives_unrelated_nearby_widget_field():
    trigger = {
        "idx": 0,
        "text": "Open Unlock Price & Speak with Expert form",
        "tag": "a",
        "href": "https://widget.example/vehicle?form=speak-with-dealer",
        "visible": True,
        "near_fields": True,
    }
    ranked = heuristics.rank_triggers([trigger], "https://widget.example/vehicle")
    assert ranked == [(13, 0, trigger["text"])]


def test_text_entry_widget_opens_vehicle_specific_embedded_form(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Corolla.htm"
    html = """<html><body>
      <a href='/contact.htm'>Contact Us</a>
      <button aria-label='text-entry' onclick="document.querySelector('#text-form').hidden=false">Text us</button>
      <div id='text-form' role='dialog' hidden>
        <h2>Get in Touch via Text</h2>
        <form>
          <label>Full Name <input name='full_name'></label>
          <label>Phone number <input name='phone' type='tel'></label>
          <label>Message <textarea name='message'></textarea></label>
          <label><input name='sms_opt_in' type='checkbox' checked>
            By submitting, you agree to receive text messages from our AI-powered service.</label>
          <button type='submit'>Submit</button>
        </form>
      </div>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto(vehicle_url)
        report = Report(homepage="https://dealer.example/", dry_run=True)
        settings = Settings(out_dir=tmp_path, dry_run=True)
        scope = open_inquiry_form(page, "https://dealer.example/", settings, Budget(20), report)
        assert scope is not None
        assert page.url == vehicle_url
        assert "text-entry" in report.stages[-1].detail
        fill_form(scope, Contact(), report, accept_marketing_consent=False)
        assert scope.frame.locator("input[name=full_name]").input_value() == "Test Lead"
        assert scope.frame.locator("input[name=phone]").input_value() == Contact().phone
        assert scope.frame.locator("textarea[name=message]").input_value() == Contact().message
        assert not page.locator("input[name=sms_opt_in]").is_checked()
        assert not page.evaluate("Boolean(window.submitted)")
        browser.close()


def test_impel_sms_launcher_opens_vehicle_specific_form_without_submitting(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Tacoma.htm"
    html = """<html><body>
      <button aria-label='chat-entry' data-chat-entry='chat'>Open chat</button>
      <button aria-label='chat-entry' data-chat-entry='sms'
        onclick="document.querySelector('#impel-form').hidden=false">Open text inquiry</button>
      <div id='impel-form' role='dialog' hidden>
        <h2>Get in Touch via Text</h2>
        <form onsubmit="window.submitted=true; return false">
          <label>Full Name <input id='impel-chat-field-name' name='full_name'></label>
          <label>Phone number <input id='impel-chat-field-phone_number' name='phone' type='tel'></label>
          <label>Message <textarea id='impel-chat-field-message' name='message'></textarea></label>
          <label><input id='impel-chat-field-sms_opt_in' name='sms_opt_in' type='checkbox' checked
            style='opacity:0; width:1px; height:1px; position:absolute'>
            By submitting, you agree to receive text messages from our AI-powered service.</label>
        </form>
        <button id='external-submit' type='button' disabled>Submit</button>
        <script>
          const form = document.querySelector('#impel-form form');
          const submit = document.querySelector('#external-submit');
          form.addEventListener('input', () => {
            submit.disabled = !form.querySelector('[name=full_name]').value ||
              !form.querySelector('[name=phone]').value || !form.querySelector('[name=message]').value;
          });
          submit.addEventListener('click', () => { window.submitted = true; });
        </script>
      </div>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto(vehicle_url)

        triggers = page.evaluate(js.TRIGGERS)
        ranked = heuristics.rank_triggers(triggers, "https://dealer.example/")
        assert len(ranked) == 1
        assert ranked[0][0] == 11 and ranked[0][2] == "text-entry"

        report = Report(homepage="https://dealer.example/", dry_run=True)
        settings = Settings(out_dir=tmp_path, dry_run=True)
        scope = open_inquiry_form(page, "https://dealer.example/", settings, Budget(20), report)
        assert scope is not None
        assert page.url == vehicle_url
        assert 'clicked "text-entry"' in report.stages[-1].detail
        fill_form(scope, Contact(), report, accept_marketing_consent=False)
        assert scope.frame.locator("input[name=full_name]").input_value() == "Test Lead"
        assert scope.frame.locator("input[name=phone]").input_value() == Contact().phone
        assert scope.frame.locator("textarea[name=message]").input_value() == Contact().message
        assert not page.locator("input[name=sms_opt_in]").is_checked()
        scope = best_form(page) or scope
        submit = choose_submit(scope)
        assert submit is not None and submit["text"] == "Submit"
        assert page.locator("#external-submit").is_enabled()
        assert not page.evaluate("Boolean(window.submitted)")
        browser.close()


def test_open_shadow_dom_inquiry_widget_is_discovered_and_filled_without_submit(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Corolla.htm"
    html = """<html><body>
      <dealer-lead-widget id="lead-widget"></dealer-lead-widget>
      <script>
        const host = document.querySelector('#lead-widget');
        const root = host.attachShadow({mode: 'open'});
        root.innerHTML = `
          <button id="open">Request information</button>
          <section id="dialog" role="dialog" hidden>
            <h2>Get information about this vehicle</h2>
            <form onsubmit="window.leadSubmitted=true; return false">
              <label for="lead-name">Name</label>
              <input id="lead-name" name="full_name" autocomplete="name">
              <label for="lead-email">Email</label>
              <input id="lead-email" name="email" type="email" autocomplete="email">
              <label for="lead-message">Message</label>
              <textarea id="lead-message" name="message"></textarea>
              <button type="submit">Send Request</button>
            </form>
          </section>`;
        root.querySelector('#open').addEventListener('click', () => {
          root.querySelector('#dialog').hidden = false;
        });
      </script>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto(vehicle_url)

        triggers = page.evaluate(js.TRIGGERS)
        ranked = heuristics.rank_triggers(triggers, "https://dealer.example/")
        assert len(ranked) == 1

        report = Report(homepage="https://dealer.example/", dry_run=True)
        settings = Settings(out_dir=tmp_path, dry_run=True)
        scope = open_inquiry_form(page, "https://dealer.example/", settings, Budget(20), report)
        assert scope is not None
        assert page.url == vehicle_url
        assert 'clicked "Request information"' in report.stages[-1].detail
        fill_form(scope, Contact(), report, accept_marketing_consent=False)

        assert scope.frame.locator("input[name=full_name]").input_value() == "Test Lead"
        assert scope.frame.locator("input[name=email]").input_value() == Contact().email
        assert scope.frame.locator("textarea[name=message]").input_value() == Contact().message
        rescanned = best_form(page)
        assert rescanned is not None
        submit = choose_submit(rescanned)
        assert submit is not None and submit["text"] == "Send Request"
        assert page.evaluate("Boolean(window.leadSubmitted)") is False
        browser.close()


def test_inert_javascript_anchor_opens_vehicle_inquiry_without_submitting(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Corolla.htm"
    html = """<html><body>
      <a role="button" href="javascript:void(0);"
         onclick="document.querySelector('#lead').style.display='block'">GET TODAY'S PRICE</a>
      <form id="lead" role="dialog" style="display:none"
            onsubmit="event.preventDefault();window.submitted=true">
        <h2>Get a price for this vehicle</h2>
        <label>First name <input name="first_name"></label>
        <label>Last name <input name="last_name"></label>
        <label>Email <input name="email" type="email"></label>
        <button type="submit">Get quote</button>
      </form>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto(vehicle_url)
        report = Report(homepage="https://dealer.example/", dry_run=True)
        scope = open_inquiry_form(page, "https://dealer.example/", Settings(out_dir=tmp_path, dry_run=True), Budget(20), report)
        assert scope is not None
        fill_form(scope, Contact(), report)
        assert page.locator('input[name="email"]').input_value() == Contact().email
        assert page.evaluate("Boolean(window.submitted)") is False
        browser.close()


def test_vehicle_inquiry_accepts_cookie_notice_when_accept_is_the_only_choice(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Corolla.htm"
    html = """<html><body>
      <div id='cookie-banner'>We use cookies to improve your visit.
        <button onclick=\"document.querySelector('#cookie-banner').remove();
          document.querySelector('#inquiry').hidden=false; window.cookieAccepted=true\">I accept</button>
      </div>
      <section id='inquiry' hidden><h2>Request information about this vehicle</h2><form>
        <label>Name <input name='full_name'></label>
        <label>Email <input name='email' type='email'></label>
        <button type='submit'>Send Request</button>
      </form></section>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto(vehicle_url)
        report = Report(homepage="https://dealer.example/")
        scope = open_inquiry_form(page, "https://dealer.example/", Settings(out_dir=tmp_path), Budget(20), report)
        assert scope is not None
        assert page.url == vehicle_url
        assert page.evaluate("window.cookieAccepted") is True
        assert any(stage.name == "cookie_consent" and stage.ok for stage in report.stages)
        browser.close()


def test_delayed_vehicle_widget_is_found_before_generic_contact_navigation(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Corolla.htm"
    html = """<html><body>
      <a href='/contact.htm'>Contact Us</a>
      <script>
        setTimeout(() => {
          const trigger = document.createElement('button');
          trigger.setAttribute('aria-label', 'text-entry');
          trigger.onclick = () => document.querySelector('#inquiry').hidden = false;
          document.body.appendChild(trigger);
        }, 1500);
      </script>
      <section id='inquiry' hidden><h2>Request information about this vehicle</h2><form>
        <label>Name <input name='full_name'></label>
        <label>Email <input name='email' type='email'></label>
        <button type='submit'>Send Request</button>
      </form></section>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto(vehicle_url)
        report = Report(homepage="https://dealer.example/")
        scope = open_inquiry_form(page, "https://dealer.example/", Settings(out_dir=tmp_path), Budget(20), report)
        assert scope is not None
        assert page.url == vehicle_url
        assert 'clicked "text-entry"' in report.stages[-1].detail
        browser.close()


@pytest.mark.parametrize("alternate", ["Reject All", "Manage preferences"])
def test_cookie_notice_is_not_accepted_when_another_choice_is_available(tmp_path, alternate):
    html = f"""<html><body>
      <div>We use cookies to improve your visit.
        <button onclick=\"window.cookieAccepted=true\">I accept</button>
        <button>{alternate}</button>
      </div>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html)
        report = Report(homepage="https://dealer.example/")
        assert not accept_cookie_notice_if_only_choice(page, report)
        assert page.evaluate("Boolean(window.cookieAccepted)") is False
        assert report.stages == []
        browser.close()


def test_generic_contact_page_form_is_not_treated_as_vehicle_inquiry(tmp_path):
    vehicle_url = "https://dealer.example/new/Toyota/2026-Corolla.htm"
    contact_url = "https://dealer.example/contact.htm"
    vehicle_html = "<html><body><a href='/contact.htm'>Contact Us</a></body></html>"
    contact_html = """<html><body><h1>Contact Us</h1><form>
      <label>Email <input type='email' name='email'></label>
      <label>Phone <input name='phone' type='tel'></label>
      <label>Message <textarea name='message'></textarea></label>
      <button type='submit'>Send Message</button>
    </form></body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(vehicle_url, lambda route: route.fulfill(body=vehicle_html, content_type="text/html"))
        page.route(contact_url, lambda route: route.fulfill(body=contact_html, content_type="text/html"))
        page.goto(vehicle_url)
        report = Report(homepage="https://dealer.example/")
        scope = open_inquiry_form(page, "https://dealer.example/", Settings(out_dir=tmp_path), Budget(20), report)
        assert scope is None
        assert page.url == vehicle_url
        assert "skipped generic contact navigation away" in report.stages[-1].detail
        browser.close()


def test_button_near_editable_fields_is_still_rejected_as_trigger():
    trigger = {
        "idx": 0,
        "text": "Unlock Price",
        "tag": "button",
        "href": "",
        "visible": True,
        "near_fields": True,
    }
    assert heuristics.rank_triggers([trigger], "https://dealer.example") == []


def test_floating_text_widget_is_opened_but_direct_sms_link_is_not():
    button = {"idx": 0, "text": "Text", "tag": "button", "visible": True, "href": ""}
    sms_link = {"idx": 1, "text": "Text Us", "tag": "a", "visible": True, "href": "sms:+17739064188"}
    assert heuristics.rank_triggers([button, sms_link], "https://dealer.example/vehicle") == [(6, 0, "Text")]


def test_explicit_form_route_ranks_ahead_of_generic_unlock_price_link():
    triggers = [
        {
            "idx": 0,
            "text": "Unlock Price",
            "tag": "a",
            "href": "https://dealer.example/inventory/details?unlockSavings=true",
            "visible": True,
        },
        {
            "idx": 1,
            "text": "Open Unlock Price & Speak with Expert form",
            "tag": "a",
            "href": "https://dealer.example/vehicle?form=speak-with-dealer",
            "visible": True,
            "near_fields": True,
        },
    ]
    ranked = heuristics.rank_triggers(triggers, "https://dealer.example/vehicle")
    assert [idx for _, idx, _ in ranked] == [1, 0]
