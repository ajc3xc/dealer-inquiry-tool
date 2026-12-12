"""End-to-end tests: run the full tool against the eight offline fixture dealerships.

Each fixture is a small site with one known layout, served on localhost. The
expected outcome is the one the tool should reach. The positive cases must
also show a real POST that carries the test contact details.
"""

from __future__ import annotations

import pytest

from dealer_inquiry.models import Contact, Settings
from dealer_inquiry.pipeline import run_site
from fixture_server import FixtureSite, parse_fields

CASES = [
    ("a-inline-redirect", "confirmed"),
    ("b-modal-get-eprice", "confirmed"),
    ("c-iframe-check-availability", "confirmed"),
    ("d-lazy-cards-ask-question", "confirmed"),
    ("e-captcha", "blocked_captcha"),
    ("f-validation-consent", "confirmed"),
    ("g-no-new-inventory", "no_new_inventory_page"),
    ("h-no-inquiry-form", "no_inquiry_form"),
]


def _settings(tmp_path, **overrides) -> Settings:
    base = dict(out_dir=tmp_path, headless=True, budget_seconds=150, confirm_seconds=6, contact=Contact())
    base.update(overrides)
    return Settings(**base)


@pytest.mark.parametrize("folder, expected", CASES)
def test_fixture_outcome(folder, expected, tmp_path):
    with FixtureSite(folder) as site:
        report = run_site(site.url, _settings(tmp_path))
        assert report.outcome == expected, report.to_dict()
        if expected == "confirmed":
            assert site.posts, "a confirmed outcome must be backed by a real POST"


@pytest.mark.parametrize("folder", [c[0] for c in CASES if c[1] == "confirmed"])
def test_submission_carries_test_contact(folder, tmp_path):
    with FixtureSite(folder) as site:
        report = run_site(site.url, _settings(tmp_path))
        assert report.outcome == "confirmed", report.to_dict()
        fields = parse_fields(site.posts[-1])
        values = " | ".join(fields.values())
        assert "Test" in values and "Lead" in values, fields
        assert "test.lead@example.com" in values, fields


def test_honeypot_stays_empty_and_consent_is_ticked(tmp_path):
    # Variant F has a hidden honeypot and a required consent box. The tool must leave the
    # honeypot empty, tick the consent box, and leave the optional offers box unticked.
    with FixtureSite("f-validation-consent") as site:
        report = run_site(site.url, _settings(tmp_path))
        assert report.outcome == "confirmed", report.to_dict()
        fields = parse_fields(site.posts[-1])
        assert fields.get("company_url", "") == "", fields
        assert fields.get("consent") == "on", fields
        assert "offers" not in fields, fields
        assert fields.get("interest") == "new-purchase", fields
        assert fields.get("contact_method") == "email", fields


def test_dry_run_fills_but_never_posts(tmp_path):
    with FixtureSite("a-inline-redirect") as site:
        report = run_site(site.url, _settings(tmp_path, dry_run=True))
        assert report.outcome == "dry_run_ready", report.to_dict()
        assert site.posts == []


def test_report_json_is_written(tmp_path):
    with FixtureSite("b-modal-get-eprice") as site:
        report = run_site(site.url, _settings(tmp_path))
        assert report.outcome == "confirmed", report.to_dict()
        report_file = tmp_path / next(p.name for p in tmp_path.iterdir() if p.is_dir()) / "report.json"
        assert report_file.exists()
        assert any(s.name == "submit" and s.ok for s in report.stages)
