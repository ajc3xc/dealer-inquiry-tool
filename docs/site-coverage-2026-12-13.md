# Dealership site coverage review — December 13, 2026

## Scope and counting rules

The challenge posting does not specify its ten evaluation sites. The live sample below is the ten distinct homepages in [`examples/tested-homepages.txt`](../examples/tested-homepages.txt), selected by us. Only the tool's `confirmed` outcome counts as a successful submission; `likely_submitted`, dry-run readiness, and a form discovered without a submission do not count.

At the time of this December 13 report, the tool reported **8 confirmed sites out of 10**. A retrospective review on December 16 found that Shop Empire Hyundai's report matched “No, Thank You” on a coupon popup while its inquiry form remained open. Excluding that false positive leaves **7 substantiated confirmations out of 10**. Toyota on Western's confirmation is supported by its screenshot and is now recognized by the stricter detector. See the [December 16 stress report](stress-test-coverage-2026-12-16.md) for the full audit. The extra December 13 Hyundai of 110 live run used a site already in this sample and does not increase the unique-site count. The earlier evidence snapshot is in the [December 11 evidence index](../runs/evidence-index-20261211.md).

## Results for the ten-homepage sample

| Homepage | Latest counted sample result | Detail |
|---|---|---|
| [South Shore Hyundai](https://www.southshorehyundai.com/) | `confirmed` | Thank-you message appeared; a separate earlier attempt had a validation error. |
| [Toyota of Stamford](https://www.toyotaofstamford.com/) | `confirmed` | Visible confirmation message. |
| [Lute Riley Honda](https://www.luterileyhonda.com/) | `confirmed` | Visible confirmation message. |
| [Eastside Subaru](https://www.eastsidesubaru.com/) | `confirmed` | Visible confirmation message. |
| [Hyundai of 110](https://www.hyundaiof110.com/) | `confirmed` | Visible thank-you message. A separate December 13 rerun also confirmed. |
| [Shop Empire Hyundai of New Rochelle](https://www.shopempirehyundaiofnewrochelle.com/) | not substantiated | The old report matched “No, Thank You” on a coupon popup while the inquiry form remained open; excluded from the confirmed count. |
| [Ed Napleton Honda](https://www.ednapletonhonda.com/) | `confirmed` | Visible confirmation message. |
| [Jeff Wyler Springfield Chevrolet](https://jeffwylerspringfieldchevrolet.com/) | `likely_submitted` | POST returned 200 and the form closed, but no confirmation text or confirmation URL appeared. Not counted. |
| [Chicago Northside Toyota](https://www.chicagotoyota.com/) | `no_inquiry_form` in the earlier live attempt | A later dry-run found its floating Text widget and filled it, then stopped at the site's recurring-marketing consent guard. No later live submission is counted. |
| [Toyota on Western](https://www.toyotaonwestern.com/) | `confirmed` | December 13 live run found the Impel SMS widget, submitted once, received HTTP 200, closed the form, and showed a thank-you message. See [dry-run and live evidence](../evidence/toyota-on-western-impel-2026-12-13/). |

## Interaction patterns exercised

| Pattern | Observed example and result | What the tool checks |
|---|---|---|
| Homepage navigation to new inventory, then a vehicle detail page | All ten sample runs reached a new inventory page and selected a VDP when the site allowed access. | Follows on-page navigation and vehicle links; does not hard-code an inventory or VDP URL. |
| Inline or page-level inquiry form | South Shore Hyundai and several other confirmed sample sites. | Fills labeled contact fields and evaluates page confirmation after one submit. |
| VDP call-to-action that opens a modal | Hyundai of 110: `Confirm Availability` opened a dialog and the submission was confirmed. | Searches the opened dialog for a vehicle-related form. |
| Embedded form inside an iframe | Toyota of Greensboro headed dry-run: found a Lectrium form and filled its contact fields. | Scans frames and does not count dry-run readiness as a submission. |
| Floating text/SMS widget with an icon-only launcher | Toyota on Western, a Dealer.com VDP with an Impel widget: headed dry-run became `dry_run_ready`; a separate live run was `confirmed`. | Recognizes the explicit `data-chat-entry="sms"` launcher, finds the form's Submit button even though it is outside the `<form>`, and rescans after fields are filled. The dry-run clears the prechecked SMS opt-in and leaves Submit disabled; the live default applies the assignment's Test Lead consent assumption. |
| Cookies, checkbox consent, selects, and custom validation | South Shore's required contact-method select; optional SMS opt-in on Shop Empire; required marketing copy on Chicago Toyota. | Accepts only a clear sole-choice cookie notice, selects a valid dropdown value, and reports consent/validation stops instead of guessing. |
| No form, bot protection, or challenge | Chicago Toyota's earlier live attempt did not find its widget; several earlier headless candidates showed Akamai or Cloudflare blocks; the fixture suite includes captcha and no-form cases. | Reports the stop and does not solve CAPTCHA or evade bot protection. |

## What the platform research does and does not establish

Dealer websites are built from both site platforms and add-on widgets. Vendor documentation reviewed includes [Dealer.com](https://www.dealer.com/solutions/websites/experience/), [DealerOn](https://www.dealeron.com/car-dealer-websites/), [Dealer Inspire](https://business.cars.com/dealer-inspire/), [DealerFire](https://www.dealerfire.com/), [Dealer eProcess](https://www.dealereprocess.com/), and [Impel](https://impel.ai/oem-programs/). These pages show examples of dealer storefronts, inventory/VDP experiences, digital retailing, and chat/SMS products. They do **not** establish market share or tell us which platform the evaluator's URLs use.

For that reason, the tested matrix records observable navigation and form behavior. We identified the Toyota on Western site's Dealer.com footer and its Impel widget directly. We did not infer a vendor label for the other dealerships from URL shape alone.

## Code and verification changes from this review

- Normalizes the Impel SMS launcher's icon-only `data-chat-entry="sms"` control to the existing text-entry path.
- Associates a form with suitable Submit controls in its own dialog, including a control outside the `<form>`, while excluding controls owned by a different form.
- Allows an otherwise suitable form to be discovered when its Submit control starts disabled, then rescans after filling. Live submission still requires an enabled Submit control.
- Sets and verifies the SMS marketing checkbox state. Dry-run leaves the checkbox unchecked and never clicks Submit; live mode applies the configured consent assumption.
- Adds a regression fixture for the icon-only launcher, external disabled Submit control, and styled opt-in checkbox.
- Full offline suite: **134 passed** with `pixi run test` on December 13, 2026.

## Remaining limits

- The evaluator's actual ten URLs are unknown. The original report said 8/10; the December 16 evidence audit supports 7/10 on these sites, not a guarantee for another set or network.
- Some dealerships block automation or require a human CAPTCHA. The tool reports these cases without bypassing them.
- A site may require consent, a specific value the tool cannot infer, an unsupported multi-step flow, or a phone number accepted by its validator. Those cases can still stop a run.
- A `POST 200` without recognized success text or a confirmation URL is `likely_submitted`, not `confirmed`.
- Live mode uses one submission attempt per site and does not retry.
