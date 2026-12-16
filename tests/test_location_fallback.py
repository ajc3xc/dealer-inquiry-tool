"""Coverage for group homepages with explicit dealership location links."""

from types import SimpleNamespace

from dealer_inquiry import heuristics as h, pipeline
from dealer_inquiry.models import Report, Settings


def location(href, text="Visit This Location", source="a"):
    return {"href": href, "text": text, "source": source}


def test_location_links_are_bounded_and_require_explicit_group_selector():
    links = [
        location("https://dealer-one.example/"),
        location("https://dealer-two.example/"),
        location("https://dealer-three.example/"),
        location("https://ads.example/", "Visit our sponsor"),
    ]
    assert h.dealer_location_links(links, "https://group.example/") == [
        "https://dealer-one.example/", "https://dealer-two.example/"
    ]
    assert h.dealer_location_links(links[:1], "https://group.example/") == []


def test_location_links_reject_unrelated_or_unsafe_destinations():
    links = [
        location("https://group.example/"),
        location("https://dealer.example/inventory"),
        location("https://dealer.example/?tracking=1"),
        location("https://127.0.0.1/"),
        location("https://user@dealer.example/"),
        location("http://dealer.example/"),
        location("https://ads.example/", "Visit our website"),
        location("https://foo.example/", source="onclick"),
    ]
    assert h.dealer_location_links(links, "https://group.example/") == []


def test_pipeline_uses_chosen_location_as_base_without_changing_original_homepage(monkeypatch, tmp_path):
    group = "https://group.example/"
    first = "https://dealer-one.example/"
    second = "https://dealer-two.example/"
    page = SimpleNamespace(url=group)
    calls = []

    def load(page, url, timeout):
        calls.append(("load", url))
        page.url = url
        return True, "HTTP 200"

    def inventory(page, base, settings, budget, report):
        calls.append(("inventory", base))
        return base + "new/" if base == first else None

    def vehicle(page, base, inventory_url, settings, budget, report):
        calls.append(("vehicle", base, inventory_url))
        return None

    monkeypatch.setattr(pipeline, "load", load)
    monkeypatch.setattr(pipeline, "close_overlays", lambda page: None)
    monkeypatch.setattr(pipeline, "safe_eval", lambda page, script: [location(first), location(second)])
    monkeypatch.setattr(pipeline, "find_new_inventory", inventory)
    monkeypatch.setattr(pipeline, "find_vehicle_detail", vehicle)
    monkeypatch.setattr(pipeline, "shot", lambda page, directory, name: name)
    report = Report(homepage=group, dry_run=True)
    pipeline._drive(page, group, Settings(out_dir=tmp_path, dry_run=True), report, pipeline.Budget(10), tmp_path)

    assert report.homepage == group
    assert report.outcome == "no_vehicle_detail_page"
    assert ("load", first) in calls and ("load", second) not in calls
    assert ("vehicle", first, first + "new/") in calls
