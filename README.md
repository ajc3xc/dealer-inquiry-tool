# Dealership new vehicle inquiry CLI

A Python command-line tool that starts from a dealership homepage, finds new-vehicle inventory, opens a vehicle detail page, fills its inquiry form with test contact details, and reports whether the site confirms the inquiry.

- No LLM calls. Navigation, form discovery, and confirmation checks use deterministic rules.
- The homepage, inventory URL, and vehicle URL are provided or discovered at runtime; they are not hard-coded.
- A live run makes one submission attempt. It can create a real lead in the dealership's system.
- Headless mode is the default. Use `--headed` to see the browser.

## Install

Clone the public repository and enter its directory:

```powershell
git clone https://github.com/ajc3xc/dealer-inquiry-tool.git
cd dealer-inquiry-tool
```

Install Pixi once using the [official installation guide](https://pixi.prefix.dev/latest/installation/). On Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -c "irm -useb https://pixi.sh/install.ps1 | iex"
```

Restart the terminal, then install the locked project dependencies and Playwright's Chromium browser:

```powershell
pixi install --locked
pixi run install-browser
```

Pixi manages the project's Python environment; no separate Python installation is needed.

## Run

Start with a visible dry run. It opens the supplied homepage, follows the inventory and vehicle path, fills the inquiry form, saves a screenshot, and stops before Submit:

```powershell
pixi run inquiry https://www.southshorehyundai.com/ --headed --dry-run
```

This example dealership has previously received a test inquiry from this tool. Keep `--dry-run` on when exploring it.

Test contact details are used by default, with the customer name `Test Lead`. Set other values with `--name`, `--email`, `--phone`, `--address`, `--city`, `--state`, `--zip-code`, and `--message`:

```powershell
pixi run inquiry https://www.southshorehyundai.com/ --headed --dry-run --name "Test Lead" --email test.lead@example.com --phone "(312) 555-0199"
```

To make a live submission, omit `--dry-run`:

```powershell
pixi run inquiry https://www.southshorehyundai.com/
```

Only run live mode when you intend to create a lead and the target site is authorized for testing. The tool does not retry submissions. Live mode assumes marketing consent for the synthetic Test Lead unless `--no-marketing-consent` is set; Terms of Use acceptance is never selected. Dry runs fill the form without checking consent or clicking Submit.

For a batch, put one homepage URL per line in a text file, then run:

```powershell
pixi run inquiry --batch urls.txt --out runs/check --dry-run --workers 3
```

Parallel workers are available only for headless dry runs. Use `--headed` without `--workers` to watch sites one at a time. A batch writes a CSV and JSON summary plus a report and screenshots for each site under `--out`.

## Outcomes

- `confirmed`: the site displayed new wording that the inquiry was received or that the dealership would follow up, or navigated to a confirmation page, with no new error. This is the only automatically counted success.
- `likely_submitted`: the form closed after a successful HTTP response, but there was no recognizable confirmation.
- `dry_run_ready`: the form was filled without an intended submit click.
- `blocked_bot_protection` or `blocked_captcha`: access was blocked or a challenge appeared. The tool reports it and does not solve or bypass it.
- `validation_error`, `consent_required`, `no_inquiry_form`, `no_new_inventory_page`, `no_vehicle_detail_page`, `load_failed`, `timeout`, and `not_confirmed` describe other stopping points. The report includes stage details and screenshots.

The dry-run network guard blocks non-read HTTP methods after the form is discovered and never clicks Submit. It is not a no-network mode: page scripts and widgets can make requests before form discovery, and GET requests or WebSockets may still have effects.

## Verification

Run the offline fixture and regression suite:

```powershell
pixi run test
```

The suite covers click-through navigation, vehicle selection, inline/modal/iframe forms, delayed widgets, consent and validation behavior, dry-run submission safeguards, and confirmation detection.

**Recorded results:** the latest offline run passed 166 tests. In a separate self-selected live cohort of ten dealerships, the CLI reported eight confirmed submissions, one not confirmed, and one bot-protection block. Reviewing the saved after-submit evidence showed that the unconfirmed case had displayed an inline confirmation that the detector missed. A regression fix now checks for new confirmation text inside the inquiry form; the updated check is covered by the offline suite. A later live check of the blocked site could not reach its homepage because DNS resolution failed, so the fix has not been confirmed live there. The evidence supports nine confirmations in that cohort, not ten; the remaining site was blocked. This sample is not the evaluator's set and does not guarantee a result on unknown sites.

**Current CLI smoke check:** the README's example homepage completed a headless `--dry-run` through the normal `pixi run inquiry` command, reached `dry_run_ready`, and saved a filled-form screenshot. It stopped before Submit; no lead was created.

## Limitations

- Dealer websites and their embedded widgets vary. Custom multi-step forms, closed Shadow DOM, login walls, and fields requiring special values may stop a run.
- A site's anti-bot system, CAPTCHA, network, or browser state can prevent access. The tool reports blocks and does not bypass them.
- Some forms may reject reserved example email addresses or 555 test phone numbers. Use the CLI options to supply values accepted by an authorized test environment.
- `likely_submitted` is not proof that a dealership received a lead. A site that confirms only through email or an unfamiliar page may be reported as `not_confirmed`.
- A live submission can prompt follow-up to the supplied contact details. Use test values and only run against sites you are authorized to test.
