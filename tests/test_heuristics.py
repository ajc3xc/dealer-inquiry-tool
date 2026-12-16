"""Unit tests for the pure rules in dealer_inquiry.heuristics. No browser needed."""

from __future__ import annotations

import pytest

from dealer_inquiry import heuristics as h

BASE = "https://www.example-motors.com/"


# --- new-inventory navigation -------------------------------------------------

@pytest.mark.parametrize("text, href", [
    ("New Inventory", "https://www.example-motors.com/new-inventory/"),
    ("New Vehicles", "https://www.example-motors.com/vehicles/new/"),
    ("Shop New", "https://www.example-motors.com/inventory/new/"),
    ("New Cars", "https://www.example-motors.com/cars/new/"),
])
def test_new_inventory_links_are_accepted(text, href):
    assert h.score_inventory_link(text, href) >= h.INVENTORY_LINK_MIN


@pytest.mark.parametrize("text, href", [
    ("Used Inventory", "https://www.example-motors.com/used-inventory/"),
    ("Service", "https://www.example-motors.com/service/"),
    ("New Vehicle Specials", "https://www.example-motors.com/specials/"),
    ("Email", "mailto:sales@example-motors.com"),
    ("Top", "#"),
])
def test_other_links_are_rejected(text, href):
    assert h.score_inventory_link(text, href) < h.INVENTORY_LINK_MIN


def test_inquiry_triggers_reject_executable_javascript_urls():
    trigger = {"idx": 1, "text": "Get today's price", "tag": "a", "visible": True}
    for href in ["javascript:alert(1)", "javascript:void(alert(1))", "javascript:void(0);alert(1)"]:
        assert h.rank_triggers([{**trigger, "href": href}], "https://dealer.example/") == []


@pytest.mark.parametrize("text", ["Get Sport MVP Price", "Get Your Best Price", "Get Dealer Price"])
def test_branded_price_button_is_an_inquiry_candidate(text):
    trigger = {"idx": 1, "text": text, "tag": "button", "visible": True}
    assert h.rank_triggers([trigger], "https://dealer.example/")


@pytest.mark.parametrize("text", ["Get Trade In Price", "Get Finance Price", "Get Service Price", "Get A Very Long Dealer Branded Price"])
def test_branded_price_trigger_still_rejects_unrelated_and_excessive_labels(text):
    trigger = {"idx": 1, "text": text, "tag": "button", "visible": True}
    assert not h.rank_triggers([trigger], "https://dealer.example/")


def test_rank_inventory_links_skips_other_sites_and_root():
    links = [
        {"href": "https://elsewhere.com/new-inventory/", "text": "New Inventory"},
        {"href": BASE, "text": "New Inventory"},
        {"href": "https://www.example-motors.com/new-inventory/", "text": "New Inventory"},
    ]
    ranked = h.rank_inventory_links(links, BASE)
    assert [u for _, u, _ in ranked] == ["https://www.example-motors.com/new-inventory/"]


# --- vehicle detail pages -----------------------------------------------------

INV = "https://www.example-motors.com/new-inventory/"


def test_vin_in_path_makes_a_vehicle_link():
    url = "https://www.example-motors.com/new-inventory/2026-ford-f-150-xlt-1FTEW1EP0NFA10001/"
    assert h.score_vehicle_link(url, "View Details", INV) >= h.VEHICLE_LINK_MIN


def test_inventory_root_and_make_pages_are_not_vehicles():
    assert h.score_vehicle_link(INV, "", INV) < h.VEHICLE_LINK_MIN
    assert h.score_vehicle_link("https://www.example-motors.com/new-inventory/ford/", "", INV) < h.VEHICLE_LINK_MIN


def test_pagination_is_not_a_vehicle():
    assert h.score_vehicle_link("https://www.example-motors.com/new-inventory/?page=2", "Next", INV) < h.VEHICLE_LINK_MIN


def test_json_ld_entries_are_boosted_into_candidates():
    links = [{"href": "https://www.example-motors.com/cars/new/2025-jeep-wrangler-sport/", "text": "", "source": "jsonld"}]
    ranked = h.rank_vehicle_links(links, BASE, "https://www.example-motors.com/cars/new/")
    assert ranked and ranked[0][1].endswith("2025-jeep-wrangler-sport/")


def test_vehicle_page_detection():
    assert h.looks_like_vehicle_page("", "VIN: 1FTEW1EP0NFA10001")
    assert h.looks_like_vehicle_page("", "Stock #: F1234 Price $54,995")
    assert not h.looks_like_vehicle_page("New Inventory", "Shop all new trucks")
    # A year in the heading alone is a promo page, not a vehicle page.
    assert not h.looks_like_vehicle_page("2024 Model Sell Down", "Save big on last year's trucks")
    # A listing that shows several vehicles is not a vehicle detail page.
    listing = "VIN: 1FTEW1EP0NFA10001 VIN: 1FMSK8DH0NGA20002 VIN: 3FMCF0BB0NRA30003"
    assert not h.looks_like_vehicle_page("2024 Model Sell Down", listing)
    # One vehicle, with its VIN repeated, is a detail page.
    single = "VIN: 1FTEW1EP0NFA10001 ... Vehicle VIN 1FTEW1EP0NFA10001"
    assert h.looks_like_vehicle_page("", single)
    # A detail page whose URL carries its VIN is accepted even with a "similar vehicles" carousel.
    carousel = "Vehicle Information VIN: KMHRB8A35TU503721 Stock #: 262297 Similar: VIN: KMHRB8A3XTU503603 VIN: KMHRB8A32TU503644 VIN: KMHRB8A38TU503583"
    url = "https://www.example-motors.com/new-Valley+Stream-2026-Hyundai-Venue-SE-KMHRB8A35TU503721"
    assert h.looks_like_vehicle_page("", carousel, url)
    # A listing whose URL has no VIN is still rejected, even if the first VIN matches the listing text.
    assert not h.looks_like_vehicle_page("", listing, "https://www.example-motors.com/2024-model-sell-down.html")


# --- form reading -------------------------------------------------------------

@pytest.mark.parametrize("field, kind", [
    ({"tag": "input", "type": "email", "name": "x"}, "email"),
    ({"tag": "input", "type": "text", "name": "email_address"}, "email"),
    ({"tag": "input", "type": "tel", "name": "phone"}, "phone"),
    ({"tag": "input", "type": "text", "name": "fname"}, "first_name"),
    ({"tag": "input", "type": "text", "name": "last_name"}, "last_name"),
    ({"tag": "input", "type": "text", "placeholder": "Your Name"}, "full_name"),
    ({"tag": "input", "type": "text", "placeholder": "Company Name"}, "unknown"),
    ({"tag": "textarea", "name": "comments"}, "message"),
    ({"tag": "select", "name": "state"}, "state"),
    ({"tag": "input", "type": "checkbox", "name": "consent"}, "checkbox"),
    ({"tag": "input", "type": "password", "name": "pw"}, "skip"),
])
def test_field_kinds(field, kind):
    assert h.field_kind(field) == kind


def test_pick_option_skips_placeholders_and_prefers_new():
    options = [
        {"value": "", "text": "Select one..."},
        {"value": "used", "text": "Used Vehicle"},
        {"value": "new-purchase", "text": "New Vehicle Purchase"},
    ]
    assert h.pick_option(options) == "new-purchase"


def test_consent_boxes_are_ticked_but_marketing_is_not():
    assert h.should_check(False, "I agree to the Privacy Policy")
    assert not h.should_check(False, "Send me special offers by text message")
    assert not h.should_check(True, "Send me special offers")
    assert not h.should_check(True, "I agree to the Terms of Use")
    assert h.is_terms_acceptance("I agree to the Terms of Use")
    assert not h.is_terms_acceptance(
        "Agree to marketing messages; review our Privacy Policy and Terms of Service for more information"
    )
    assert h.submission_accepts_terms(
        "By submitting this form you are expressly consenting to the Terms of Use."
    )
    assert not h.submission_accepts_terms("Please review our Terms of Use for more information.")


def test_text_entry_widget_beats_generic_contact_navigation():
    triggers = [
        {"idx": 0, "text": "Contact Us", "tag": "a", "href": "https://dealer.example/contact.htm",
         "visible": True, "in_nav": False, "in_form": False, "explicit_submit": False, "near_fields": False},
        {"idx": 1, "text": "text-entry", "tag": "button", "href": "", "visible": True,
         "in_nav": False, "in_form": False, "explicit_submit": False, "near_fields": False},
    ]

    assert h.rank_triggers(triggers, "https://dealer.example/") == [
        (11, 1, "text-entry"), (7, 0, "Contact Us")
    ]


def test_newsletter_only_form_is_not_an_inquiry_form():
    scan = {
        "fields": [{"tag": "input", "type": "email", "name": "newsletter_email", "visible": True}],
        "submits": [{"text": "Sign Up", "visible": True, "disabled": False, "type": "button"}],
        "text": "Subscribe to our newsletter",
        "in_dialog": False,
    }
    assert h.score_form(scan) < h.MIN_FORM_SCORE


def test_login_form_is_rejected():
    scan = {
        "fields": [
            {"tag": "input", "type": "email", "name": "email", "visible": True},
            {"tag": "input", "type": "password", "name": "pw", "visible": True},
        ],
        "submits": [], "text": "Sign in", "in_dialog": False,
    }
    assert h.score_form(scan) < 0


# --- trigger and outcome reading ----------------------------------------------

def test_triggers_prefer_price_and_avoid_buy():
    triggers = [
        {"idx": 1, "text": "Buy Now", "visible": True, "href": ""},
        {"idx": 2, "text": "Get E-Price", "visible": True, "href": ""},
        {"idx": 3, "text": "Email Us", "visible": True, "href": "mailto:sales@example.com"},
    ]
    ranked = h.rank_triggers(triggers, BASE)
    assert [idx for _, idx, _ in ranked] == [2]


def test_thank_you_text_is_success_and_error_text_is_error():
    assert h.success_windows("Thank you! Your inquiry has been sent.")
    assert h.error_windows("Please enter a valid phone number.")


@pytest.mark.parametrize("kwargs, outcome", [
    (dict(new_success=True, url_confirmed=False, new_error=False, captcha_visible=False, post_status=204, form_gone=True), "confirmed"),
    (dict(new_success=False, url_confirmed=True, new_error=False, captcha_visible=False, post_status=None, form_gone=False), "confirmed"),
    (dict(new_success=False, url_confirmed=False, new_error=False, captcha_visible=True, post_status=None, form_gone=False), "blocked_captcha"),
    (dict(new_success=False, url_confirmed=False, new_error=True, captcha_visible=False, post_status=200, form_gone=False), "validation_error"),
    (dict(new_success=False, url_confirmed=False, new_error=False, captcha_visible=False, post_status=200, form_gone=True), "likely_submitted"),
    (dict(new_success=False, url_confirmed=False, new_error=False, captcha_visible=False, post_status=None, form_gone=False), "not_confirmed"),
])
def test_outcome_classification(kwargs, outcome):
    assert h.classify_outcome(**kwargs) == outcome


def test_url_confirmation_needs_a_path_change_onto_a_thank_you_page():
    assert h.url_signals_confirmation("https://x.com/vdp/", "https://x.com/thank-you/")
    assert not h.url_signals_confirmation("https://x.com/thank-you/", "https://x.com/thank-you/")
    assert not h.url_signals_confirmation("https://x.com/vdp/", "https://x.com/vdp/?ok=1")
