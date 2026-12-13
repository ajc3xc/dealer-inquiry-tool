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
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .models import Contact, Settings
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
    for option, value in (
        ("--name", args.name),
        ("--email", args.email),
        ("--phone", args.phone),
        ("--address", args.address),
        ("--city", args.city),
        ("--state", args.state),
        ("--zip-code", args.zip_code),
        ("--message", args.message),
    ):
        cmd.extend([option, value])
    if args.dry_run:
        cmd.append("--dry-run")
    if args.no_marketing_consent:
        cmd.append("--no-marketing-consent")
    if args.headed:
        cmd.append("--headed")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    started_at = time.monotonic()
    timeout_seconds = args.budget + HARD_LIMIT_MARGIN_SECONDS
    while True:
        remaining = timeout_seconds - (time.monotonic() - started_at)
        try:
            out, err = proc.communicate(timeout=max(0.1, min(20.0, remaining)))
            break
        except subprocess.TimeoutExpired:
            elapsed = int(time.monotonic() - started_at)
            if elapsed >= timeout_seconds:
                _stop_process_tree(proc)
                proc.communicate()
                return {"homepage": url, "outcome": "timeout",
                        "error": "hard time limit reached; browser process stopped"}
            print(f"   still running ({elapsed}s elapsed): {url}", flush=True)
    for line in out.splitlines():
        if line.startswith(REPORT_PREFIX):
            return json.loads(line[len(REPORT_PREFIX):])
    last_error = (err.strip().splitlines() or ["no output from the run"])[-1]
    return {"homepage": url, "outcome": "error", "error": last_error[:300]}


def _report_line(report: dict) -> str:
    line = f"outcome: {report['outcome']}"
    if report.get("inventory_url"):
        line += f" | inventory: {report['inventory_url']}"
    if report.get("vehicle_url"):
        line += f" | vehicle: {report['vehicle_url']}"
    if report.get("error"):
        line += f" | error: {report['error']}"
    evidence = next((path for path in report.get("screenshots", []) if path), "")
    if evidence:
        line += f" | evidence: {evidence}"
    return line


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dealer_inquiry",
        description="Submit a new-vehicle inquiry on a dealership website. Makes no LLM calls.",
    )
    parser.add_argument("url", nargs="?", help="dealership homepage URL")
    parser.add_argument("--batch", type=Path, help="text file with one homepage URL per line")
    parser.add_argument("--dry-run", action="store_true", help="fill the form but do not submit it")
    parser.add_argument(
        "--no-marketing-consent",
        action="store_true",
        help="leave dealership marketing opt-ins unchecked (live runs assume consent by default)",
    )
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--out", type=Path, default=Path("runs"), help="folder for reports and screenshots")
    parser.add_argument("--workers", type=int, default=1,
                        help="parallel headless dry-run batch sites (1-4; default 1)")
    parser.add_argument("--budget", type=int, default=240, help="seconds allowed per dealership (default 240)")
    parser.add_argument("--confirm-seconds", type=int, default=15, help="seconds to wait for a confirmation (default 15)")
    defaults = Contact()
    parser.add_argument("--name", default=defaults.full_name, help="lead name (default: Test Lead)")
    parser.add_argument("--email", default=defaults.email, help="lead email (default: test.lead@example.com)")
    parser.add_argument("--phone", default=defaults.phone, help="lead phone (default: test number)")
    parser.add_argument("--address", default=defaults.address, help="lead street address")
    parser.add_argument("--city", default=defaults.city, help="lead city")
    parser.add_argument("--state", default=defaults.state, help="lead state or province")
    parser.add_argument("--zip-code", dest="zip_code", default=defaults.zip_code, help="lead postal code")
    parser.add_argument("--message", default=defaults.message, help="inquiry message")
    parser.add_argument("--single-json", action="store_true", help=argparse.SUPPRESS)
    return parser


def _contact_from_args(args: argparse.Namespace) -> Contact:
    name = " ".join(args.name.split())
    if not name:
        raise ValueError("--name must not be empty")
    name_parts = name.rsplit(" ", maxsplit=1)
    first_name = name_parts[0]
    last_name = name_parts[1] if len(name_parts) == 2 else ""
    return Contact(
        first_name=first_name,
        last_name=last_name,
        email=args.email,
        phone=args.phone,
        address=args.address,
        city=args.city,
        state=args.state,
        zip_code=args.zip_code,
        message=args.message,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.url and not args.batch:
        parser.error("give a homepage URL, or --batch FILE")
    try:
        contact = _contact_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))
    if not 1 <= args.workers <= 4:
        parser.error("--workers must be between 1 and 4")
    if args.workers > 1:
        if not args.batch or args.url:
            parser.error("--workers > 1 requires --batch and no positional homepage URL")
        if not args.dry_run:
            parser.error("parallel workers are only allowed with --dry-run")
        if args.headed:
            parser.error("parallel workers cannot be combined with --headed; visible runs are sequential")

    if args.single_json:
        # Child mode: run one site in this process and print the report as one JSON line.
        settings = Settings(
            out_dir=args.out,
            dry_run=args.dry_run,
            accept_marketing_consent=not args.dry_run and not args.no_marketing_consent,
            headless=not args.headed,
            budget_seconds=args.budget,
            confirm_seconds=args.confirm_seconds,
            contact=contact,
        )
        report = run_site(normalize(args.url), settings)
        print(REPORT_PREFIX + json.dumps(report.to_dict()), flush=True)
        return 0

    urls = [normalize(args.url)] if args.url else [normalize(u) for u in read_urls(args.batch)]
    if args.workers == 1:
        reports = []
        for index, url in enumerate(urls, start=1):
            print(f"[{index}/{len(urls)}] -> {url}", flush=True)
            report = run_isolated(url, args)
            reports.append(report)
            print(f"[{index}/{len(urls)}] {_report_line(report)}", flush=True)
    else:
        print(f"Running {len(urls)} sites with {args.workers} parallel workers (headless dry-run).",
              flush=True)
        ordered_reports: list[dict | None] = [None] * len(urls)
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            future_to_site = {}
            for index, url in enumerate(urls):
                print(f"queued [{index + 1}/{len(urls)}]: {url}", flush=True)
                future_to_site[executor.submit(run_isolated, url, args)] = (index, url)
            for completed, future in enumerate(as_completed(future_to_site), start=1):
                index, url = future_to_site[future]
                try:
                    report = future.result()
                except Exception as exc:
                    report = {"homepage": url, "outcome": "error", "error": str(exc)[:300]}
                ordered_reports[index] = report
                print(f"[{completed}/{len(urls)} complete] {url} | {_report_line(report)}", flush=True)
        reports = [report for report in ordered_reports if report is not None]

    if args.batch or len(urls) > 1:
        write_summary(args.out, reports)
        confirmed = sum(1 for r in reports if r["outcome"] in PASSING_OUTCOMES)
        print(f"confirmed {confirmed} of {len(reports)}; see {args.out / 'summary.csv'}")

    passing = PASSING_OUTCOMES | (DRY_RUN_PASSING if args.dry_run else set())
    return 0 if all(r["outcome"] in passing for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
