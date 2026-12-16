# Dealership new-vehicle inquiry tool

A command-line tool that takes a car dealership's homepage URL, finds the new-vehicle
inventory, opens one vehicle detail page, fills the inquiry form with test contact
details (name **Test Lead**), submits it once, and reports whether the site confirmed it.

- **No LLM calls.** Every decision is a fixed rule: a regular expression, a score, or a
  threshold. The rules live in [`dealer_inquiry/heuristics.py`](dealer_inquiry/heuristics.py)
  and are unit-tested without a browser.
- **No hard-coded URLs.** The tool starts from the homepage and follows links, the sitemap
  and structured data. Fallback paths such as `/new-inventory/` are tried only after the
  links fail.
- **Browser:** Python 3.10+ with Playwright and Chromium. Headless is the default;
  pass `--headed` to watch a run.

## Get the source

To make a fresh checkout, run this in a terminal. The repository is public:

```powershell
git clone https://github.com/ajc3xc/dealer-inquiry-tool.git
cd dealer-inquiry-tool
```

If you already have the project, open a terminal in the folder containing `pixi.toml`.
Pixi installs the project's Python and packages; you do not need to install Python separately.

## Install Pixi

Install Pixi once using the [official installation guide](https://pixi.prefix.dev/latest/installation/).

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -c "irm -useb https://pixi.sh/install.ps1 | iex"
```

macOS or Linux:

```sh
curl -fsSL https://pixi.sh/install.sh | sh
```

Restart the terminal after installation so `pixi` is available on your `PATH`.

## Install project dependencies

From the repository root, install the versions recorded in `pixi.lock` and then install
Playwright's Chromium browser:

```powershell
pixi install --locked
pixi run install-browser
```

## Run

To see the browser while trying a real homepage without clicking Submit:

```powershell
pixi run inquiry https://www.southshorehyundai.com/ --headed --dry-run
```

South Shore Hyundai was tested in the recorded sample. A live run on it previously
created a test lead, so use `--dry-run` for your first try. Without `--headed`, the browser
runs invisibly in headless mode.

Contact fields default to reserved test values, including the name `Test Lead`. Override
them when needed with `--name`, `--email`, `--phone`, `--address`, `--city`, `--state`,
`--zip-code`, and `--message`. For example:

```powershell
pixi run inquiry https://www.southshorehyundai.com/ --headed --dry-run --name "Test Lead" --email test.lead@example.com --phone "(312) 555-0199"
```

Screenshots can show the values entered in the form, so use test details for evaluation and
choose an `--out` folder where you want that evidence saved.

To make a live submission to one homepage, omit `--dry-run`:

```powershell
pixi run inquiry https://www.southshorehyundai.com/ --headed
```

This attempts to submit one real inquiry using the test contact details. The dealership
may receive it and follow up; only run this when you intend to create a lead.

For this assignment's synthetic `Test Lead`, live runs assume marketing consent so the
tool can attempt the inquiry. To leave marketing opt-ins unchecked and stop on a form that
requires consent, add `--no-marketing-consent`:

```powershell
pixi run inquiry https://www.toyotaonwestern.com/ --headed --no-marketing-consent
```

Live runs check visible dealership marketing opt-ins and allow marketing-consent wording
on the Submit action for the supplied contact. Terms of Use acceptance remains blocked.
Dry runs always fill fields without checking marketing consent or clicking Submit.

In `--dry-run` mode, the tool fills the discovered form and saves a screenshot, then
stops before clicking Submit. It may report `consent_required` after filling if the
site makes Submit itself grant marketing consent or accept Terms of Use.

To let embedded dealership widgets initialize, dry-run permits page and widget
requests while navigating and opening the form. After the form is discovered, it
blocks non-read HTTP methods (POST, PUT, PATCH and DELETE) while filling, disables
service workers, and never clicks Submit. The report records how many requests
were blocked. This is a no-submit mode rather than a no-network mode: page scripts
can make background requests before form discovery, GET requests may change state,
and transports such as WebSocket messages are not covered by HTTP routing.

For a faster no-submit batch check, put homepages in `urls.txt` (one per line, `#` for comments):

```powershell
pixi run inquiry --batch urls.txt --out runs --dry-run --workers 3
```

`--workers 3` checks up to three sites at once. Choose 1–4 workers; parallel mode is
headless dry-run only. Live submissions remain one at a time, and parallel mode cannot be
combined with `--headed`. The CLI prints queued sites, each completed result, and a “still
running” message every 20 seconds for slow pages. For a visible batch, use `--headed` and
omit `--workers`; it will run one site at a time.

For the ten sample sites, headed mode reached `dry_run_ready` on 8/10 (one site had no
inquiry form and one required marketing consent, which the tool correctly left unchecked).
The faster headless `--workers 3` check reached 3/10 and received bot-protection blocks on
the other seven. Use `--headed` when you want the sample site's higher-coverage path; use
workers for a faster initial check.

Put one homepage URL per line in the input file; blank lines and lines starting with `#` are
ignored. By default, the batch runs sites one by one in a single command, without asking for
manual steps between them. Use `--workers 2` through `--workers 4` for parallel headless
dry-run checks as described above.

Here are the exact ten homepages used in the recorded sample (also saved in
[`examples/tested-homepages.txt`](examples/tested-homepages.txt)):

```text
https://www.southshorehyundai.com/
https://www.toyotaofstamford.com/
https://www.luterileyhonda.com/
https://www.eastsidesubaru.com/
https://www.hyundaiof110.com/
https://www.shopempirehyundaiofnewrochelle.com/
https://www.ednapletonhonda.com/
https://jeffwylerspringfieldchevrolet.com/
https://www.chicagotoyota.com/
https://www.toyotaonwestern.com/
```

To recheck navigation and fill these forms without submitting inquiries using the higher-
coverage visible path, run:

```powershell
pixi run inquiry --batch examples/tested-homepages.txt --out runs/tested-homepages-headed --dry-run --headed
```

For a live batch, use your approved URL list and omit `--dry-run`:

```powershell
pixi run inquiry --batch urls.txt --out runs/evaluation
```

The tool makes one submission attempt per homepage; each attempt can create a real lead and
prompt dealership follow-up. A batch writes `summary.csv`, `summary.json`, and a report with
screenshots for each homepage under the chosen `--out` folder. The command exits 0 only if
every site reaches the goal for that mode (`confirmed` for live runs; `dry_run_ready` or
`confirmed` for dry runs).

Show the browser window while checking every sample site (this is sequential and slower):

```powershell
pixi run inquiry --batch examples/tested-homepages.txt --out runs/tested-homepages-visible --dry-run --headed
```

Each run writes `report.json` and screenshots to a folder under `--out`. A batch also
writes `summary.csv` and `summary.json`. The exit code is 0 when the run reached its
goal (`confirmed`, or `dry_run_ready` with `--dry-run`) and 1 otherwise.

Time limits: `--budget` (default 240 seconds) is the time allowed per dealership. A site
that runs past the budget plus 90 seconds has its browser stopped and reports `timeout`.
`--confirm-seconds` (default 15) is how long the tool waits for a confirmation after Send.

## What the tool does

| Stage | What it does | Outcome if it fails |
|---|---|---|
| 1. Load homepage | Opens the URL, closes cookie banners by choosing *Reject* or *Close* only | `load_failed` |
| 2. New inventory | Scores links for new-vehicle wording and paths, drops used, service and finance links, and tries clicking suitable links, including links in dropdowns. It then tries common paths and `sitemap.xml`. If that fails and the homepage has at least two external HTTPS links labeled “Visit This Location” or “Visit Our Location,” it tries at most two dealership homepages. Scrolls and presses *Load more* on the listing. | `no_new_inventory_page` |
| 3. Vehicle page | Scores and clicks suitable vehicle links by VIN, model-year slug, and path, then falls back to URLs, schema.org `Car`/`Vehicle` JSON-LD and `data-href` cards. Accepts a page whose URL carries a VIN when that VIN appears on the page. Otherwise the page must show no more than two different VINs and no more than two stock numbers. Listing pages with more are rejected. | `no_vehicle_detail_page` |
| 4. Inquiry form | Searches the vehicle page and its frames for a visible lead form or inquiry trigger, including controls that appear after a delay. It accepts an email field or a phone-and-message pair, and requires a suitable action button and inquiry context; it excludes login, search, newsletter and sign-up forms. It prefers on-vehicle widgets to generic Contact Us links and rejects forms reached only by leaving the selected vehicle page. If a visible cookie notice has no Reject, Close or preferences choice and its sole choice is Accept, the tool accepts it on the vehicle page and records that step; this can reveal an embedded inquiry widget. | `no_inquiry_form` |
| 5. Fill | Classifies each field by name, id, label, placeholder and autocomplete. Fills test values into text boxes and textareas only. Live runs assume marketing consent for the synthetic Test Lead by default; `--no-marketing-consent` leaves those boxes unchecked. Dry runs never opt in. Terms boxes stay unchecked. A required select gets its first real option, with *Email* preferred. Leaves hidden honeypot fields empty. | (recorded per field) |
| 6. Submit and confirm | Clicks the one submit button it chose. If it has no submit button it would click, it stops and sends nothing. Then it watches for new submission or follow-up confirmation text, a confirmation URL, a new error message, a visible captcha, and the POST response. | see outcomes below |

### Outcomes

- `confirmed`: the site showed new wording indicating the inquiry was received, sent, or will receive a follow-up, or moved to a confirmation URL, and showed no new error. **This is the only outcome counted as a success.** Generic wording such as “Thank you for visiting” is not treated as a confirmation.
- `likely_submitted`: a POST returned 2xx or 3xx and the form closed, but no recognizable confirmation was observed. Reported separately because this does not prove the dealership received the inquiry.
- `blocked_captcha`: a visible bot challenge (reCAPTCHA, hCaptcha, Turnstile) appeared and the site did not confirm during the wait. The tool reports it and does **not** try to solve or bypass it.
- `validation_error`: the site showed an error after submitting, for example a required field left empty. The message is in `error_text`.
- `not_confirmed`: the submit click happened, but none of the signals above were seen.
- `no_submit_button`: the form had no submit control the tool would click, so nothing was sent.
- `consent_required`: the form requires marketing/telemarketing opt-in that could not be applied, the Submit text explicitly grants recurring marketing consent while `--no-marketing-consent` is set, or submission accepts Terms of Use. The tool does not click Submit. Dry runs can still fill the form before reporting this outcome.
- `dry_run_ready`: the form was filled without an intended submit click (`--dry-run` only); see the dry-run network guard limitations above.
- `blocked_bot_protection`, `rate_limited`: the site or its CDN denied automated access,
  or returned HTTP 429. The run stops there; the report records a sanitized reason, and the
  CLI prints the saved `blocked.png` evidence path. The tool does not retry or try to get past
  the block.
- `no_new_inventory_page`, `no_vehicle_detail_page`, `no_inquiry_form`, `load_failed`, `timeout`, `error`: the flow stopped earlier. `report.json` has each stage with its detail.

## Test contact details

The tool uses clearly fake values, so a real person is never contacted by mistake:

| Field | Value |
|---|---|
| Name | Test Lead (first *Test*, last *Lead*) |
| Email | test.lead@example.com (reserved for documentation) |
| Phone | (312) 555-0199 (the 555-0100 to 555-0199 range is reserved for fiction) |
| ZIP / city / state | 60601 / Chicago / IL |
| Message | "This is an automated test inquiry for form testing. Please disregard. There is no purchase intent." |

Change them in [`dealer_inquiry/models.py`](dealer_inquiry/models.py) (`Contact`).

## Tests

Offline (no internet needed). The fixture sites are small dealership websites in
[`tests/fixtures`](tests/fixtures), built from [`tests/fixtures/SPEC.md`](tests/fixtures/SPEC.md).
The original layouts include two negative cases:

```powershell
pixi run test
```

| Fixture | Layout | Expected outcome |
|---|---|---|
| `a-inline-redirect` | Inline form on the vehicle page, cookie banner, redirect to a thank-you page | `confirmed` |
| `b-modal-get-eprice` | Dropdown navigation, *Get E-Price* opens a modal form, success inside the modal | `confirmed` |
| `c-iframe-check-availability` | Form inside an iframe opened by *Check Availability* | `confirmed` |
| `d-lazy-cards-ask-question` | Cards with `data-href` and no links, *Load more*, JSON-LD, *Ask a Question* panel, a `mailto:` trap | `confirmed` |
| `e-captcha` | Visible reCAPTCHA-style challenge above the submit button | `blocked_captcha` |
| `f-validation-consent` | Required consent box, optional marketing box, honeypot field, select menus | `confirmed` |
| `g-no-new-inventory` | Homepage with no new-vehicle link | `no_new_inventory_page` |
| `h-no-inquiry-form` | Vehicle page with only a newsletter form | `no_inquiry_form` |

Rule tests run in under a second: `tests/test_heuristics.py`. Regression tests for the
problems found in the pre-send review and the live attempt: `tests/test_pre_send_fixes.py`.
`tests/test_click_path.py` checks that click handlers run, dry runs do not submit the
fixture inquiry, and blocked navigation is reported. `tests/test_embedded_form.py` covers
delayed embedded forms, submit controls that must not be clicked as openers, and forms inside open Shadow DOM. The generic scanner follows open shadow roots during trigger discovery, field labeling, form fill, and confirmation-scope checks; closed shadow roots and widget-specific APIs are outside this path. `tests/test_confirmation_evidence.py` checks that generic dealer copy is not reported as a submission confirmation when a form closes after a successful POST.

## Results so far

**Offline suite:** 162 tests passed in the Pixi environment on December 16, 2026.
Run it with `pixi run test`.

**Independent code review before the live attempt.** A read-only review of the code, the README and the repo found 14 confirmed problems. The ones that could report a wrong result were fixed first, each with a test:
- A newsletter sign-up form could be submitted as the inquiry form.
- A header "Contact Us" link could be clicked as the inquiry trigger.
- An error message could be counted as a confirmation when it appeared with a thank-you phrase.
- A confirmation that arrived late, under a captcha, could be reported as blocked.
- Confirmation wording such as "sent successfully" was not recognised.
- A container's first button, such as Share or Subscribe, could be clicked.
- A required number field was filled with text, which the browser rejects.

Documentation claims the code did not support were corrected at the same time.

**Live runs: three real form attempts.**
- *First run* (`runs/live-south-shore`): outcome `validation_error`. The tool clicked Submit once. A required "Preferred Contact" dropdown was still on its placeholder, because the tool did not recognise "- Select Preferred Contact -" as a placeholder. The page showed "This field is required" and the form stayed open, so the lead most likely was not sent. The fix is in place.
- *Second run* (`runs/live-south-shore-2`): outcome `confirmed`. The site showed "Thank You! An experienced Appointment Coordinator will contact you shortly." The form closed, the POST returned 200, and no error was recorded. The contact details were test values, so the dealership may try to reach the fake phone number and email address.
- *Third run* (`runs/live-approved-20261211/jeffwylerspringfieldchevrolet-com-20261211-172430`): outcome `likely_submitted`. The POST returned 200 and the form closed, but the page showed no confirmation text or URL, so this does not count as a confirmed success. This was one of the research candidates, not a known member of the reviewer's 10-site set. No retry was made.

**Original ten-homepage sample: seven confirmations substantiated after evidence review.** The challenge posting does not name specific sites, so this is a self-selected sample. All ten distinct sample homepages had a live attempt. Rechecking saved screenshots and reports under the stricter confirmation rule supports seven confirmed inquiries, one `likely_submitted`, one `no_inquiry_form`, and one prior false-positive confirmation. See the [systematic site-coverage matrix](docs/site-coverage-2026-12-13.md), the [December 16 stress report](docs/stress-test-coverage-2026-12-16.md), and [Toyota on Western evidence](evidence/toyota-on-western-impel-2026-12-13/).

| Tested homepage | Outcome | Notes |
|---|---|---|
| [South Shore Hyundai](https://www.southshorehyundai.com/) | `confirmed` | Visible thank-you message; a prior separate run on this site returned `validation_error`. |
| [Toyota of Stamford](https://www.toyotaofstamford.com/) | `confirmed` | Visible “We have received your information” message. |
| [Lute Riley Honda](https://www.luterileyhonda.com/) | `confirmed` | Visible confirmation message. |
| [Eastside Subaru](https://www.eastsidesubaru.com/) | `confirmed` | Visible confirmation message. |
| [Hyundai of 110](https://www.hyundaiof110.com/) | `confirmed` | Visible thank-you message. |
| [Shop Empire Hyundai of New Rochelle](https://www.shopempirehyundaiofnewrochelle.com/) | not substantiated | Old report matched “No, Thank You” on a coupon popup while the inquiry form stayed open; excluded from the confirmed count. |
| [Ed Napleton Honda](https://www.ednapletonhonda.com/) | `confirmed` | Visible “We have received your information” message. |
| [Jeff Wyler Springfield Chevrolet](https://jeffwylerspringfieldchevrolet.com/) | `likely_submitted` | POST returned 200 and form closed, but no confirmation text; not counted. |
| [Chicago Northside Toyota](https://www.chicagotoyota.com/) | `no_inquiry_form` | Historical live run: it reached a vehicle page but missed the floating Text widget; no lead sent. The follow-up dry run below now finds and fills that form, then stops for marketing consent. |
| [Toyota on Western](https://www.toyotaonwestern.com/) | `confirmed` | The December 13 live run found the Impel SMS widget, submitted once, and received a thank-you message. Its headed dry run filled the widget and left SMS opt-in unchecked. |

The earlier Toyota on Western dry run exposed an unlabeled SMS launcher, a Submit
button outside the `<form>`, and a prechecked opt-in that a normal click could not
clear. The tool now finds this widget, includes dialog-level Submit controls, and
verifies checkbox state. Dry-run leaves SMS consent unchecked and never submits;
live mode applies the configured Test Lead consent assumption. Regression tests
cover the launcher, external disabled Submit button, and styled checkbox.

**Follow-up headed dry runs: Chicago Toyota and Toyota on Western.** Both runs used
`--dry-run`, filled the page's visible form with test contact details, and stopped
before Submit. These are evidence of form discovery and the consent guard; they are
not new confirmed submissions.

| Site | Outcome | Evidence |
|---|---|---|
| [Chicago Northside Toyota](https://www.chicagotoyota.com/) | `consent_required` | Opened the vehicle page's floating Text widget and filled name, phone and message. The widget's Submit text grants recurring marketing communications; it also rejected the reserved `555` test phone prefix. [Screenshot](evidence/chicago-northside-toyota-20261212-dry-run-form.png) · [Report](evidence/chicago-northside-toyota-20261212-dry-run-report.json) |
| [Toyota on Western](https://www.toyotaonwestern.com/) | `consent_required` | Historical December 12 result before the widget fixes. The latest December 13 dry-run is `dry_run_ready`, and its live run is `confirmed`; see the new [evidence folder](evidence/toyota-on-western-impel-2026-12-13/). |

Additional headed qualification runs are recorded under
[`runs/expanded-visible-20261211`](runs/expanded-visible-20261211). Sites that
were bot-protected, timed out, lacked a vehicle/form path, or required consent
were not submitted.

**Earlier headless dry runs: 11 candidate homepages.** Each run attempted to load the homepage, find new inventory, open a vehicle and fill a form, stopping before the intended submit click. These runs used headless Chromium from one network before the click-through changes. The candidates came from the research step, not from the reviewer.

| Outcome | Count | Sites |
|---|---|---|
| `dry_run_ready`: reached a filled form in a dialog | 3 | South Shore Hyundai (re-run on the final code), Hyundai of 110 (Farmingdale) and Shop Empire Hyundai of New Rochelle (last run before the review fixes) |
| `blocked_bot_protection`: Akamai "Access Denied" (6) or Cloudflare challenge (1) | 7 | Toyota of Greensboro, Toyota of Stamford, Jeff Wyler Springfield Chevrolet, Luteri Honda, Honda of Tomball, East Side Subaru, Nissan of Bradenton |
| `no_vehicle_detail_page` | 1 | Riverhead Hyundai |
| `validation_error`: first live run | 1 | South Shore Hyundai (see above) |
| `confirmed`: second live run | 1 | South Shore Hyundai (see above) |

The 7 blocks come from a run made before the last vehicle-page rule change. That change does not touch block detection. Two of the 7 blocks were checked by reading the screenshots (Jeff Wyler and Nissan of Bradenton). The other five were classified by the same detection and were not checked by eye. A plain HTTP request with no browser gets the same 403 from the six Akamai sites and the Cloudflare site, so the block is not only about the browser. The four Hyundai sites return HTTP 200 from the same connection.

**Visible dry runs on the previously blocked sites, December 11, 2026.** These
headed checks exercise click-through navigation and embedded form discovery,
not submission. They are from one network and use the candidates above, not the
reviewer's test set. The runs use the dry-run HTTP guard described above; it can
prevent pages that depend on POST requests from loading or functioning. Reports
and screenshots are recorded in [`runs/visible-final-pass-20261211`](runs/visible-final-pass-20261211),
with the seven-site summary in [`summary.csv`](runs/visible-final-pass-20261211/summary.csv).

| Site | Final guarded outcome | Observation |
|---|---|---|
| Toyota of Greensboro | `dry_run_ready` | Clicked the Lectrium form link in its iframe; found First Name, Last Name, Email and optional Phone. |
| Toyota of Stamford | `dry_run_ready` | Reached and filled a form in the visible browser. |
| Jeff Wyler Springfield Chevrolet | `dry_run_ready` | Opened the Confirm Availability dialog and found its form. The chat iframe intercepted pointer clicks, so the tool activated this dialog-marked button with Enter. |
| Lute Riley Honda | `dry_run_ready` | Reached and filled a form in the visible browser. |
| Honda of Tomball | `blocked_bot_protection` | Stopped at a bot-protection page. |
| Eastside Subaru | `dry_run_ready` | Reached and filled a form in the visible browser. |
| Nissan of Bradenton | `dry_run_ready` | Reached and filled a form in the visible browser. |

The Toyota failure was diagnosed by comparing the headed run with manual visible
browsing: the “Open Unlock Price & Speak with Expert form” link was present in
the Lectrium iframe, but a dealership page layer intercepted pointer hit-testing.
The tool now prefers that explicit form route over the separate SmartPath price
link, re-resolves controls after widget re-renders, and uses keyboard activation
only for explicit form links or dialog-marked buttons when the pointer target is
covered. The final seven-site dry run reached filled forms on six sites; it
confirmed zero leads because submission was disabled.

**What this means for the 7-of-10 bar:** the saved evidence supports 7 confirmed outcomes from 10 distinct homepages after removing the Shop Empire false positive. The reviewer may choose different sites, so this demonstrates the tool on the tested sample rather than guaranteeing performance on unknown domains. Dry-run readiness, `likely_submitted`, and an unsubstantiated historical report are not confirmed successes.

Two bugs found during the dry runs are fixed. First, a promo listing page was accepted as a vehicle page, so the page check now rejects listing pages. Second, a vehicle page with a "similar vehicles" carousel was rejected, so the check now uses the VIN in the URL when there is one. A third bug, where a page navigation interrupted a read, is handled by a retry.
**Additional platform stress checks, December 16, 2026.** The dated [stress coverage report](docs/stress-test-coverage-2026-12-16.md) records new dry runs and two live DealerOn attempts. Hyundai of Cumming's tool result was `confirmed`, but its saved confirmation excerpt is generic site copy, so that run is qualified and is not used as clear proof. Ken Ganley Kia's redirected run has an explicit follow-up message and remains confirmed. These checks do not show that all sites on a named platform behave alike.

Later checks added explicit confirmation screenshots from Southern California Chevy, Team Honda, San Francisco Toyota, Karma Westfield, Sport Honda, Sunrise Ford, and Mechanicsville Honda. Together with the earlier reviewed evidence, **15 distinct dealerships have explicit confirmation evidence across multiple self-selected runs**. The tool initially missed two of these confirmation phrases; the detector has since been updated and the original reports retain their original outcomes. A separately selected six-site headless dry-run batch reached one form and encountered five bot-protection blocks; a visible retry reached more pages with mixed outcomes. Follow-up headed runs found Sport Honda's dealer-specific “Get Sport MVP Price” form and Sunrise Ford's location-based inventory; those live submissions were confirmed. Mechanicsville Honda's dry run left an explicit opt-in unchecked, while its live run applied the configured consent assumption and confirmed. These results do not establish 10/10 on a predetermined batch or guarantee performance on another set of sites. See the [stress report](docs/stress-test-coverage-2026-12-16.md) for the full denominator and screenshots.

## Known limitations

- **Access varies by site and run.** Earlier headless tests encountered seven bot-protection blocks. The tool reports a detected block or challenge; it does not solve a challenge. The same site can behave differently between a headless run and a visible browser run, so results are observations rather than a guarantee for another network or session.
- **The ten-site evidence audit supports seven confirmed, one `likely_submitted`, one `no_inquiry_form`, and one unsubstantiated historical confirmation.** Toyota on Western's first headed dry run missed its SMS widget; the December 13 fix now discovers it, and the live screenshot shows a clear confirmation. A live test can create a real lead in a dealership system and prompt follow-up, so use only authorized test data. The tool makes one attempt per site and never retries.
- **Required fields it cannot fill block the submit.** The tool fills the fields it can classify. A required field it cannot classify, or one that needs a specific value such as a VIN, a price or a date, leaves the form blocked. The run then reports `validation_error` or `not_confirmed`.
- **Platform coverage is limited.** The fixtures are small hand-built pages, not copies of dealer platforms. The real-site sample now includes DealerOn and Fox Dealer dry runs, an Impel SMS widget, and Dealer eProcess/Dealer Inspire sites that stopped at bot protection. It still does not establish coverage of every vendor or dealership layout. See the [December 13 coverage matrix](docs/site-coverage-2026-12-13.md) and [December 16 stress report](docs/stress-test-coverage-2026-12-16.md).
- **Vehicle pages without links.** If a listing has no vehicle links, the tool tries click-through and then sitemap vehicle URLs. On Riverhead Hyundai's listing no vehicle page was found, so the run stops with `no_vehicle_detail_page`.
- **Listing and vehicle pages are told apart by VIN and stock count.** A detail page with three or more VINs is accepted only when its URL carries that vehicle's own VIN. Otherwise a page with more than two VINs or stock numbers is treated as a listing, and the tool tries the next candidate.
- **Confirmation is read from text and URLs.** A site that confirms only by email, or by a page the tool does not recognise, is reported as `not_confirmed`. `likely_submitted` (a 2xx or 3xx POST with the form closing) is not counted as a confirmation.
- **Test values are untested against real validators.** Some dealer forms may reject example.com addresses or 555-01XX numbers. Chicago Toyota's SMS widget rejected the reserved `555` test phone prefix; use `--phone` to supply a site-accepted value when appropriate. For the synthetic assignment test lead, live runs assume marketing consent; use `--no-marketing-consent` to opt out.
- **Forms that need more than one step fail.** Phone-only forms without a message field, multi-step wizards, login walls and forms that require a VIN, price or appointment time are out of scope.
- **Time limit.** Each site runs in its own process and is stopped at `--budget` plus 90 seconds, which closes the browser. A run that hits the limit reports `timeout`.
- **Headed and headless runs can differ.** Visible runs are useful for observing navigation; a successful visible dry run does not establish that a headless run or a live submission will succeed.

### Latest end-to-end checks (December 13, 2026)

| Site and mode | Result | Evidence |
|---|---|---|
| Hyundai of 110, headed live | `confirmed`; the tool observed the thank-you message and an HTTP 200 form POST. | [Run report](evidence/hyundai-of-110-live-2026-12-13/report.json), [filled form](evidence/hyundai-of-110-live-2026-12-13/form_filled.png), [after submit](evidence/hyundai-of-110-live-2026-12-13/after_submit.png) |
| South Shore Hyundai, headed dry run | `dry_run_ready`; synthetic fields were filled and the marketing opt-in stayed unchecked. No submission was made. | [Run report](evidence/southshore-hyundai-dry-run-2026-12-13/report.json), [filled form](evidence/southshore-hyundai-dry-run-2026-12-13/form_filled.png) |
| Toyota on Western, headed dry run | `dry_run_ready` in 28.66 seconds; the SMS form was filled, the opt-in was cleared, and Submit stayed disabled. | [Run report](evidence/toyota-on-western-impel-2026-12-13/dry-run-report.json), [filled form](evidence/toyota-on-western-impel-2026-12-13/dry-run-form-filled.png) |
| Toyota on Western, headed live | `confirmed` in 30.33 seconds; HTTP 200 POST, form closed, and a thank-you message appeared. | [Run report](evidence/toyota-on-western-impel-2026-12-13/live-report.json), [filled form](evidence/toyota-on-western-impel-2026-12-13/live-form-filled.png), [after submit](evidence/toyota-on-western-impel-2026-12-13/live-after-submit.png) |

The Hyundai of 110 confirmation message was “Shopper Assurance Hope On Wheels Thank You! An experienced Internet Manager will contact you shortly.” The saved after-submit screenshot still shows the form dialog open; the run report records the new confirmation text and the HTTP 200 POST response. The Toyota on Western follow-up resolved the earlier widget-discovery gap: the CLI now opens and fills the Impel SMS form in dry-run and records a confirmed live submission. The screenshot and report are linked in the table above.
