import json
import threading
import time

import pytest

from dealer_inquiry import __main__ as cli


def test_report_line_includes_block_reason_and_evidence_path():
    line = cli._report_line({
        "outcome": "blocked_bot_protection",
        "error": "Access denied by EdgeSuite (HTTP 403)",
        "screenshots": ["runs/dealer/blocked.png"],
    })

    assert "Access denied by EdgeSuite (HTTP 403)" in line
    assert "evidence: runs/dealer/blocked.png" in line


def test_contact_cli_options_reach_site_runner(monkeypatch, capsys):
    captured = {}

    class FakeReport:
        def to_dict(self):
            return {"outcome": "dry_run_ready"}

    def fake_run_site(url, settings):
        captured["url"] = url
        captured["contact"] = settings.contact
        captured["accept_marketing_consent"] = settings.accept_marketing_consent
        return FakeReport()

    monkeypatch.setattr(cli, "run_site", fake_run_site)
    result = cli.main([
        "https://dealer.example/", "--single-json", "--dry-run",
        "--name", "Jane Q Public", "--email", "jane@example.test",
        "--phone", "312-555-0101", "--address", "1 Main St",
        "--city", "Chicago", "--state", "IL", "--zip-code", "60601",
        "--message", "Please contact me.",
    ])

    assert result == 0
    assert captured["accept_marketing_consent"] is False  # dry-run never opts in
    contact = captured["contact"]
    assert contact.first_name == "Jane Q"
    assert contact.last_name == "Public"
    assert contact.full_name == "Jane Q Public"
    assert contact.email == "jane@example.test"
    assert contact.phone == "312-555-0101"
    assert contact.address == "1 Main St"
    assert contact.city == "Chicago"
    assert contact.state == "IL"
    assert contact.zip_code == "60601"
    assert contact.message == "Please contact me."


def test_run_isolated_forwards_contact_cli_options(monkeypatch):
    captured = {}

    class FakeProcess:
        def communicate(self, timeout):
            return f'{cli.REPORT_PREFIX}{json.dumps({"homepage": "https://dealer.example/", "outcome": "dry_run_ready"})}', ""

    def fake_popen(command, **kwargs):
        captured["command"] = command
        return FakeProcess()

    monkeypatch.setattr(cli.subprocess, "Popen", fake_popen)
    args = cli.build_parser().parse_args([
        "https://dealer.example/", "--name", "Jane Doe", "--no-marketing-consent",
        "--email", "jane@example.test", "--phone", "312-555-0101",
        "--address", "1 Main St", "--city", "Chicago", "--state", "IL",
        "--zip-code", "60601", "--message", "Please contact me.",
    ])

    report = cli.run_isolated("https://dealer.example/", args)

    assert report["outcome"] == "dry_run_ready"
    for option, value in [
        ("--name", "Jane Doe"), ("--email", "jane@example.test"),
        ("--phone", "312-555-0101"), ("--address", "1 Main St"),
        ("--city", "Chicago"), ("--state", "IL"),
        ("--zip-code", "60601"), ("--message", "Please contact me."),
    ]:
        index = captured["command"].index(option)
        assert captured["command"][index + 1] == value
    assert "--no-marketing-consent" in captured["command"]


@pytest.mark.parametrize(
    ("extra_args", "expected_marketing_consent"),
    [([], True), (["--no-marketing-consent"], False), (["--dry-run"], False)],
)
def test_live_defaults_to_marketing_consent_and_dry_run_never_opts_in(
    monkeypatch, extra_args, expected_marketing_consent
):
    captured = {}

    class FakeReport:
        def to_dict(self):
            return {"outcome": "confirmed"}

    def fake_run_site(url, settings):
        captured["marketing_consent"] = settings.accept_marketing_consent
        return FakeReport()

    monkeypatch.setattr(cli, "run_site", fake_run_site)
    assert cli.main(["https://dealer.example/", "--single-json", *extra_args]) == 0
    assert captured["marketing_consent"] is expected_marketing_consent


def test_parallel_dry_run_batch_preserves_input_order_in_summary(tmp_path, monkeypatch, capsys):
    urls = ["https://dealer-one.example/", "https://dealer-two.example/"]
    url_file = tmp_path / "urls.txt"
    url_file.write_text("\n".join(urls), encoding="utf-8")
    start_together = threading.Barrier(2)

    def fake_run_isolated(url, args):
        start_together.wait(timeout=2)
        if url == urls[0]:
            time.sleep(0.05)
        return {"homepage": url, "outcome": "dry_run_ready"}

    monkeypatch.setattr(cli, "run_isolated", fake_run_isolated)
    out_dir = tmp_path / "runs"
    result = cli.main([
        "--batch", str(url_file), "--dry-run", "--workers", "2", "--out", str(out_dir),
    ])

    assert result == 0
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    assert [row["homepage"] for row in summary] == urls
    output = capsys.readouterr().out
    assert "2 parallel workers (headless dry-run)" in output
    assert "[2/2 complete]" in output


@pytest.mark.parametrize("argv", [
    ["https://dealer.example/", "--dry-run", "--workers", "2"],
    ["--batch", "urls.txt", "--workers", "2"],
    ["--batch", "urls.txt", "--dry-run", "--headed", "--workers", "2"],
    ["--batch", "urls.txt", "--dry-run", "--workers", "5"],
])
def test_parallel_workers_require_a_bounded_headless_dry_run_batch(argv):
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)

    assert exc.value.code == 2
