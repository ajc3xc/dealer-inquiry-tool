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
