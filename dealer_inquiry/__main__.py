"""Command line for the dealership inquiry tool.

    python -m dealer_inquiry https://dealer.example.com
    python -m dealer_inquiry https://dealer.example.com --dry-run
    python -m dealer_inquiry --batch urls.txt --out runs

The tool makes no LLM calls. Every run writes report.json and screenshots under
--out. A batch also writes summary.json and summary.csv.

Each site in a batch runs in its own process with a hard time limit. A browser
call that hangs cannot stall the rest of the batch, because the whole browser
process tree is stopped when the limit is reached.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

from .models import Settings
from .pipeline import run_site

PASSING_OUTCOMES = {"confirmed"}
DRY_RUN_PASSING = {"dry_run_ready"}
REPORT_PREFIX = "REPORT "
HARD_LIMIT_MARGIN_SECONDS = 90


def read_urls(path: Path) -> list[str]:
    urls: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            urls.append(line)
    return urls


def normalize(url: str) -> str:
    url = url.strip()
    return url if "://" in url else f"https://{url}"


def write_summary(out_dir: Path, reports: list[dict]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
    columns = ["homepage", "outcome", "inventory_url", "vehicle_url", "form_location", "submit_text",
               "confirmation", "error", "seconds", "run_dir"]
    with (out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in reports:
            writer.writerow({k: row.get(k, "") for k in columns})


def _stop_process_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        proc.kill()


def run_isolated(url: str, args: argparse.Namespace) -> dict:
    """Run one site in a child process with a hard time limit. Returns the report as a dict."""
    cmd = [sys.executable, "-m", "dealer_inquiry", url, "--single-json",
           "--out", str(args.out), "--budget", str(args.budget),
           "--confirm-seconds", str(args.confirm_seconds)]
    if args.dry_run:
        cmd.append("--dry-run")
    if args.headed:
        cmd.append("--headed")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    try:
        out, err = proc.communicate(timeout=args.budget + HARD_LIMIT_MARGIN_SECONDS)
    except subprocess.TimeoutExpired:
        _stop_process_tree(proc)
        proc.communicate()
        return {"homepage": url, "outcome": "timeout",
                "error": "hard time limit reached; browser process stopped"}
    for line in out.splitlines():
        if line.startswith(REPORT_PREFIX):
            return json.loads(line[len(REPORT_PREFIX):])
    last_error = (err.strip().splitlines() or ["no output from the run"])[-1]
    return {"homepage": url, "outcome": "error", "error": last_error[:300]}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dealer_inquiry",
        description="Submit a new-vehicle inquiry on a dealership website. Makes no LLM calls.",
    )
    parser.add_argument("url", nargs="?", help="dealership homepage URL")
    parser.add_argument("--batch", type=Path, help="text file with one homepage URL per line")
    parser.add_argument("--dry-run", action="store_true", help="fill the form but do not submit it")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--out", type=Path, default=Path("runs"), help="folder for reports and screenshots")
    parser.add_argument("--budget", type=int, default=240, help="seconds allowed per dealership (default 240)")
    parser.add_argument("--confirm-seconds", type=int, default=15, help="seconds to wait for a confirmation (default 15)")
    parser.add_argument("--single-json", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.url and not args.batch:
        parser.error("give a homepage URL, or --batch FILE")

    if args.single_json:
        # Child mode: run one site in this process and print the report as one JSON line.
        settings = Settings(
            out_dir=args.out,
            dry_run=args.dry_run,
            headless=not args.headed,
            budget_seconds=args.budget,
            confirm_seconds=args.confirm_seconds,
        )
        report = run_site(normalize(args.url), settings)
        print(REPORT_PREFIX + json.dumps(report.to_dict()), flush=True)
        return 0

    urls = [normalize(args.url)] if args.url else [normalize(u) for u in read_urls(args.batch)]
    reports: list[dict] = []
    for url in urls:
        print(f"-> {url}", flush=True)
        report = run_isolated(url, args)
        reports.append(report)
        line = f"   outcome: {report['outcome']}"
        if report.get("inventory_url"):
            line += f" | inventory: {report['inventory_url']}"
        if report.get("vehicle_url"):
            line += f" | vehicle: {report['vehicle_url']}"
        if report.get("error"):
            line += f" | error: {report['error']}"
        print(line, flush=True)

    if args.batch or len(urls) > 1:
        write_summary(args.out, reports)
        confirmed = sum(1 for r in reports if r["outcome"] in PASSING_OUTCOMES)
        print(f"confirmed {confirmed} of {len(reports)}; see {args.out / 'summary.csv'}")

    passing = PASSING_OUTCOMES | (DRY_RUN_PASSING if args.dry_run else set())
    return 0 if all(r["outcome"] in passing for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
