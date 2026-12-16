# Dealership inquiry evidence — December 11, 2026

At publication, the CLI reported **7 confirmed outcomes** from nine live attempts; Toyota on Western was a headed dry-run safety stop because its form required marketing SMS opt-in. A retrospective evidence review on December 16 found that the Shop Empire report matched “No, Thank You” on a coupon popup while the inquiry form remained open, so this index supports **6** of its originally reported confirmations. Toyota on Western was later submitted once and confirmed in the [December 13 evidence folder](../evidence/toyota-on-western-impel-2026-12-13/), bringing the ten-homepage sample to **7 substantiated confirmations out of 10**. `confirmed` is the only result counted as success.

## Submissions originally reported as confirmed

| Dealership | Form screenshot | Confirmation screenshot | Report |
|---|---|---|---|
| South Shore Hyundai | [form_filled.png](live-south-shore-2/www-southshorehyundai-com-20261210-123333/form_filled.png) | [after_submit.png](live-south-shore-2/www-southshorehyundai-com-20261210-123333/after_submit.png) | [report.json](live-south-shore-2/www-southshorehyundai-com-20261210-123333/report.json) |
| Toyota of Stamford | [form_filled.png](live-approved-20261211/www-toyotaofstamford-com-20261211-181320/form_filled.png) | [after_submit.png](live-approved-20261211/www-toyotaofstamford-com-20261211-181320/after_submit.png) | [report.json](live-approved-20261211/www-toyotaofstamford-com-20261211-181320/report.json) |
| Lute Riley Honda | [form_filled.png](live-approved-20261211/www-luterileyhonda-com-20261211-181456/form_filled.png) | [after_submit.png](live-approved-20261211/www-luterileyhonda-com-20261211-181456/after_submit.png) | [report.json](live-approved-20261211/www-luterileyhonda-com-20261211-181456/report.json) |
| Eastside Subaru | [form_filled.png](live-approved-20261211/www-eastsidesubaru-com-20261211-181609/form_filled.png) | [after_submit.png](live-approved-20261211/www-eastsidesubaru-com-20261211-181609/after_submit.png) | [report.json](live-approved-20261211/www-eastsidesubaru-com-20261211-181609/report.json) |
| Hyundai of 110 | [form_filled.png](live-approved-20261211/www-hyundaiof110-com-20261211-181709/form_filled.png) | [after_submit.png](live-approved-20261211/www-hyundaiof110-com-20261211-181709/after_submit.png) | [report.json](live-approved-20261211/www-hyundaiof110-com-20261211-181709/report.json) |
| Shop Empire Hyundai of New Rochelle — **not substantiated:** the “No, Thank You” text was coupon-popup copy; the inquiry form remained open. | [form_filled.png](live-approved-20261211/www-shopempirehyundaiofnewrochelle-com-20261211-181929/form_filled.png) | [after_submit.png](live-approved-20261211/www-shopempirehyundaiofnewrochelle-com-20261211-181929/after_submit.png) | [report.json](live-approved-20261211/www-shopempirehyundaiofnewrochelle-com-20261211-181929/report.json) |
| Ed Napleton Honda | [form_filled.png](live-approved-20261211/www-ednapletonhonda-com-20261211-184541/form_filled.png) | [after_submit.png](live-approved-20261211/www-ednapletonhonda-com-20261211-184541/after_submit.png) | [report.json](live-approved-20261211/www-ednapletonhonda-com-20261211-184541/report.json) |

## Other outcomes in the sample

| Dealership | Outcome | Evidence |
|---|---|---|
| Jeff Wyler Springfield Chevrolet | `likely_submitted` — POST 200 and form closed, but no confirmation text; not counted. | [form_filled.png](live-approved-20261211/jeffwylerspringfieldchevrolet-com-20261211-172430/form_filled.png) · [after_submit.png](live-approved-20261211/jeffwylerspringfieldchevrolet-com-20261211-172430/after_submit.png) · [report.json](live-approved-20261211/jeffwylerspringfieldchevrolet-com-20261211-172430/report.json) |
| Chicago Northside Toyota | `no_inquiry_form` — no lead was sent. | [no_form.png](live-approved-20261211/www-chicagotoyota-com-20261211-182415/no_form.png) · [report.json](live-approved-20261211/www-chicagotoyota-com-20261211-182415/report.json) |
| Toyota on Western | `consent_required` — dry-run only; the prechecked marketing opt-in was cleared and the tool stopped before Submit. | [pre-fix screenshot (checked)](expanded-visible-20261211/www-toyotaonwestern-com-20261211-183209/form_filled.png) · [guarded screenshot (unchecked)](expanded-visible-20261211/www-toyotaonwestern-com-20261211-184217/form_filled.png) · [guarded report](expanded-visible-20261211/www-toyotaonwestern-com-20261211-184217/report.json) |

Other headed qualification attempts are under [`expanded-visible-20261211`](expanded-visible-20261211). Bot protection, timeouts, missing vehicle/form paths, and required marketing consent were left as no-submit outcomes.
