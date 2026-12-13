"""A delayed third-party vehicle widget exposes a form only after its CTA is clicked."""

import pytest
from playwright.sync_api import sync_playwright

from dealer_inquiry import heuristics, js
from dealer_inquiry.models import Contact, Report, Settings
from dealer_inquiry.pipeline import (
    Budget,
    BudgetExceeded,
    Scope,
    fill_form,
    open_inquiry_form,
    submission_consent_blocker,
    submission_guard_reason,
)


@pytest.mark.parametrize("form_tag", ["form", "div"])
def test_delayed_embedded_widget_form_is_opened_and_filled_without_submit(tmp_path, form_tag):
    homepage = "https://dealer.example/vehicle"
    widget = "https://widget.example/vehicle"
    html = """<html><body><script>
      setTimeout(() => {
        const consent = document.createElement('button');
        consent.textContent = 'Deny targeting cookies';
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
    </script></body></html>"""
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
    assert submission_guard_reason(scope, report) == "submitting this inquiry explicitly accepts Terms of Use"


def test_submission_guard_stops_when_submit_copy_grants_marketing_consent():
    scope = Scope(
        frame=None,
        scan={"scope": 0, "text": "By clicking Submit, you consent to recurring automated marketing calls and texts."},
    )
    report = Report(homepage="https://dealer.example/vehicle", dry_run=True)
    assert submission_guard_reason(scope, report) == (
        "submitting this inquiry explicitly consents to recurring marketing communications"
    )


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
