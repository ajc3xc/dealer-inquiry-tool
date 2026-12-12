"""Regression tests for the wrong-result risks found in the pre-send review.

Each test names the finding it guards. No browser is needed.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from dealer_inquiry import heuristics as h
from dealer_inquiry.pipeline import _bare_form, _inquiry_shaped, choose_submit

BASE = "https://www.example-motors.com/"


def _scope(scan):
    return SimpleNamespace(scan=scan)


def _button(text, typ="submit", visible=True, disabled=False, idx=0):
    return {"idx": idx, "text": text, "type": typ, "visible": visible, "disabled": disabled}


# --- confirmation wording ------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Message sent successfully!",
    "Your inquiry was submitted.",
    "Your request has been received.",
])
def test_success_wording_is_seen(text):
    assert h.success_windows(text)


@pytest.mark.parametrize("text", [
    "Your message was not sent. Please try again.",
    "Your inquiry could not be submitted.",
])
def test_failed_submit_wording_is_not_success(text):
    assert not h.success_windows(text)


def test_site_disclaimer_is_not_a_form_error():
    # Finding (live run): a footer disclaimer ("please verify information") was read as the form's error.
    assert not h.error_windows("errors do occur, so please verify information with a customer service rep.")
    assert h.error_windows("This field is required.")


def test_error_beats_thank_you():
    # Finding: a red error banner that says "Thanks for reaching out" was counted as confirmed.
    outcome = h.classify_outcome(new_success=True, url_confirmed=False, new_error=True,
                                 captcha_visible=False, post_status=200, form_gone=True)
    assert outcome == "validation_error"


def test_thank_you_under_captcha_is_still_confirmed():
    # Finding: a confirmation that arrived late, with a captcha widget on the page, was reported as blocked.
    outcome = h.classify_outcome(new_success=True, url_confirmed=False, new_error=False,
                                 captcha_visible=True, post_status=None, form_gone=False)
    assert outcome == "confirmed"


def test_captcha_without_confirmation_is_blocked():
    outcome = h.classify_outcome(new_success=False, url_confirmed=False, new_error=False,
                                 captcha_visible=True, post_status=None, form_gone=False)
    assert outcome == "blocked_captcha"


# --- which buttons and forms are used -------------------------------------------

def test_negative_labels_match_whole_words_only():
    # Finding: "Please Submit" was rejected because it contains "lease".
    assert h.SUBMIT_NEGATIVE_RE.search("Please Submit") is None
    assert h.SUBMIT_NEGATIVE_RE.search("Callback request") is None
    assert h.SUBMIT_NEGATIVE_RE.search("Subscribe") is not None
    assert h.SUBMIT_NEGATIVE_RE.search("Share") is not None


def test_real_inquiry_submit_is_chosen():
    scan = {"submits": [_button("Please Submit"), _button("Cancel", idx=1)]}
    assert choose_submit(_scope(scan))["text"] == "Please Submit"


def test_newsletter_form_with_a_name_has_no_usable_submit():
    # Finding: a first-name + email sign-up form was taken as the inquiry form, and its "Sign Up" button submitted.
    scan = {"kind": "form", "fields": [], "submits": [_button("Sign Up")], "text": "First name Email Sign Up"}
    assert choose_submit(_scope(scan)) is None


def test_name_and_email_alone_is_not_lead_shaped():
    # Finding: a first-name + email sign-up form was taken as the inquiry form.
    signup = {"fields": [
        {"tag": "input", "type": "text", "name": "first_name", "label": "First name", "visible": True},
        {"tag": "input", "type": "email", "name": "email", "label": "Email", "visible": True},
    ], "text": "First name Email Sign Up"}
    lead = signup["fields"] + [{"tag": "input", "type": "tel", "name": "phone", "label": "Phone", "visible": True}]
    assert not _inquiry_shaped(signup)
    assert _inquiry_shaped({"fields": lead, "text": "First name Email Phone Submit"})


def test_fallback_submit_only_for_a_bare_form():
    # Finding: the no-button fallback clicked the first button in any container, such as Subscribe or Share.
    assert _bare_form(_scope({"kind": "form", "submits": []}))
    assert not _bare_form(_scope({"kind": "form", "submits": [_button("Subscribe")]}))
    assert not _bare_form(_scope({"kind": "container", "submits": []}))


# --- triggers and forms ----------------------------------------------------------

def test_contact_us_header_link_is_not_a_trigger():
    # Finding: a header "Contact Us" link was clicked as the inquiry trigger, submitting a general contact form.
    header = {"idx": 1, "text": "Contact Us", "visible": True, "href": "", "in_nav": True}
    inline = {"idx": 2, "text": "Contact Us", "visible": True, "href": "", "in_nav": False}
    assert h.rank_triggers([header], BASE) == []
    assert [idx for _, idx, _ in h.rank_triggers([inline], BASE)] == [2]


def test_check_availability_in_content_is_still_a_trigger():
    button = {"idx": 3, "text": "Check Availability", "visible": True, "href": "", "in_nav": False}
    assert h.rank_triggers([button], BASE)


def test_email_only_box_with_vehicle_wording_is_not_a_form():
    # Finding: an email-only sign-up box whose wrapper mentioned vehicles or prices was accepted as the form.
    scan = {
        "fields": [{"type": "email", "name": "email", "visible": True, "label": "Email"}],
        "submits": [_button("Submit")],
        "text": "Get updates on vehicle deals and price drops",
    }
    assert h.score_form(scan) < h.MIN_FORM_SCORE


# --- filling ---------------------------------------------------------------------

@pytest.mark.parametrize("text", ["- Select Preferred Contact -", "Select one", "--", "", "Please choose"])
def test_placeholder_options_are_recognised(text):
    # Finding (live run): "- Select Preferred Contact -" was taken as a real value, so a required dropdown was skipped.
    assert h.is_placeholder_option(text)


@pytest.mark.parametrize("text", ["Email", "Phone", "Text message", "Either"])
def test_real_options_are_not_placeholders(text):
    assert not h.is_placeholder_option(text)


def test_required_dropdown_gets_a_real_option():
    options = [
        {"value": "0", "text": "- Select Preferred Contact -", "disabled": False},
        {"value": "email", "text": "Email", "disabled": False},
        {"value": "phone", "text": "Phone", "disabled": False},
    ]
    assert h.pick_option(options, ()) == "email"


def test_generic_test_value_only_goes_into_text_boxes():
    # Finding: "Test" was typed into a required type=number Year field, which Playwright rejects.
    assert h.generic_fill_allowed({"tag": "input", "type": "text"})
    assert h.generic_fill_allowed({"tag": "textarea", "type": "textarea"})
    assert not h.generic_fill_allowed({"tag": "input", "type": "number"})
    assert not h.generic_fill_allowed({"tag": "input", "type": "date"})
