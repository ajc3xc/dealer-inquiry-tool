# Fixture dealer sites: build spec

Eight tiny static dealership websites. The test server serves each folder as the
root of its own site (http://127.0.0.1:PORT/). So a path such as `/new-inventory/`
maps to `new-inventory/index.html` inside the variant folder.

## Rules for every file

- Plain HTML5 with inline `<style>` and inline `<script>`. No external URLs, CDNs, fonts, images or iframes except where a variant says so.
- Every link uses the exact href given in this spec, as a normal `<a href="...">`.
- Forms submit with JavaScript: `preventDefault()`, then `fetch(PATH, {method: 'POST', body: new FormData(form)})`. The test server answers the POST with 204 and logs the fields. Do not use a native form submit.
- VINs: exactly 17 characters, uppercase letters and digits, no I, O or Q, at least one digit. Use the VINs given in the variant below. Use the same VIN in the card link and on that vehicle's page.
- Every vehicle card must link to a real page that you create (all of them), using the same template.
- Vehicle page template: `<h1>` with "YEAR MAKE MODEL TRIM", a line `VIN: <VIN>`, a line `Stock #: <stock>`, a line `Price: $<number>`, then the variant-specific controls.
- Write only inside your assigned variant folders. Do not run servers, tests or Python. Do not touch other folders.
- When you are done, reply with the list of file paths you wrote, one per line, and nothing else.

## Variant A: `a-inline-redirect`

Homepage `/` (`index.html`):
- A fixed bottom cookie banner `<div id="cookie-banner">` with the text "We use cookies to improve your visit." and two buttons: "Accept All" and "Reject All". "Reject All" removes the banner. "Accept All" also removes it.
- Nav links in this order: "Home" `/`, "Used Inventory" `/inventory/used/`, "New Inventory" `/new-inventory/`, "Service" `/service/`.
- Hero text: "Welcome to Lakeside Motors".

`/new-inventory/` (`new-inventory/index.html`): `<h1>New Inventory</h1>` and six cards. Each card is `<div class="card"><h3>TITLE</h3><a class="details" href="VDP">View Details</a></div>`.
1. 2026 Ford F-150 XLT, VIN `1FTEW1EP0NFA10001`, VDP `/new-inventory/2026-ford-f-150-xlt-1FTEW1EP0NFA10001/`
2. 2026 Ford Explorer ST, VIN `1FMSK8DH0NGA20002`, VDP `/new-inventory/2026-ford-explorer-st-1FMSK8DH0NGA20002/`
3. 2025 Ford Bronco Sport, VIN `3FMCF0BB0NRA30003`, VDP `/new-inventory/2025-ford-bronco-sport-3FMCF0BB0NRA30003/`
4. 2026 Ford Maverick XLT, VIN `3FTTW8E30NRA40004`, VDP `/new-inventory/2026-ford-maverick-xlt-3FTTW8E30NRA40004/`
5. 2026 Ford Escape Active, VIN `1FMCU9GD0NUA50005`, VDP `/new-inventory/2026-ford-escape-active-1FMCU9GD0NUA50005/`
6. 2025 Ford Ranger Lariat, VIN `1FTER4FH0NLA60006`, VDP `/new-inventory/2025-ford-ranger-lariat-1FTER4FH0NLA60006/`

Each VDP is `new-inventory/<slug>-<VIN>/index.html`, where slug is the lowercase title with spaces as hyphens. The VDP has an inline form, with no button to open it:
- `<form id="inquiry-form">` containing:
  - label "First Name", `<input name="first_name" required>`
  - label "Last Name", `<input name="last_name" required>`
  - label "Email", `<input type="email" name="email" required>`
  - label "Phone", `<input type="tel" name="phone">`
  - label "Comments", `<textarea name="comments">` prefilled with "I'm interested in this vehicle."
  - a honeypot `<input type="text" name="website" style="display:none" tabindex="-1" autocomplete="off">`
  - `<button type="submit">Send Inquiry</button>`
- On submit, POST the form to `/submit`, then set `window.location.href = '/thank-you/'`.
- After the form, a newsletter form `<form id="newsletter">` with `<input type="email" name="newsletter_email" placeholder="Email address">` and `<button type="button">Subscribe</button>`. It does nothing.

`/thank-you/` (`thank-you/index.html`): `<h1>Thank you!</h1>` and the paragraph "Thank you! Your inquiry has been submitted. A sales representative will contact you shortly."

## Variant B: `b-modal-get-eprice`

Homepage `/`:
- Nav with a dropdown. A `<button class="dropdown-toggle">Inventory</button>` is followed by `<div class="submenu" style="display:none">` containing `<a href="/inventory/used/">Shop Used</a>` and `<a href="/inventory/new/">Shop New</a>`. A small script shows the submenu on mouseover of the toggle.
- Other nav links: "Finance" `/finance/`, "Contact" `/contact/`.

`/inventory/new/`: `<h1>New Vehicles</h1>`, eight article cards. Each card is `<article class="vehicle"><a class="title" href="VDP">TITLE</a><a class="btn" href="VDP">View Details</a></article>`. Below the cards, `<a href="/inventory/new/?page=2">Next</a>`.
1. 2026 Chevrolet Silverado 1500 LT, VIN `3GCUYDED0NG100010`
2. 2026 Chevrolet Silverado 2500HD High Country, VIN `1GC4YTEY0NF200020`
3. 2026 Chevrolet Equinox LT, VIN `3GNAXUEG0NL300030`
4. 2025 Chevrolet Traverse RS, VIN `1GNEVHKW0SJ400040`
5. 2026 Chevrolet Trax LT, VIN `KL77LKEP0NB500050`
6. 2026 Chevrolet Colorado Z71, VIN `1GCPTEEK0NZ600060`
7. 2026 Chevrolet Tahoe Premier, VIN `1GNSKFED0NR700070`
8. 2026 Chevrolet Blazer EV RS, VIN `3GNKBKRS0NS800080`

VDP URL: `/vehicle/<slug>-<VIN>/`, file `vehicle/<slug>-<VIN>/index.html`. The page has:
- buttons: `<button id="get-eprice">Get E-Price</button>`, `<a href="tel:+13125550100">Call Us</a>`, `<button>Share</button>`
- a modal `<div id="lead-modal" role="dialog" aria-modal="true" aria-labelledby="lead-title" style="display:none">` with `<h2 id="lead-title">Get Your E-Price</h2>`, a `<button class="close" aria-label="Close">×</button>`, and `<form id="lead-form">` containing:
  - label "First Name", `<input name="first_name" required>`
  - label "Last Name", `<input name="last_name" required>`
  - label "Email", `<input type="email" name="email" required>`
  - label "Phone", `<input type="tel" name="phone">`
  - label "ZIP Code", `<input name="zip">`
  - label "Comments", `<textarea name="comments"></textarea>`
  - `<button type="submit">Submit Request</button>`
  - and `<div id="lead-result"></div>`
- "Get E-Price" sets the modal to display:block. The close button hides it.
- On submit: preventDefault, POST the form to `/lead`, then put "Thanks! Your request has been received. We'll be in touch." into `#lead-result` and hide the form. The URL does not change.

Also create `contact/index.html` and `finance/index.html`: a heading and one paragraph each, no forms.

## Variant C: `c-iframe-check-availability`

Homepage `/`: nav "Home" `/`, "New Vehicles" `/new-vehicles/`, "Used Vehicles" `/used-vehicles/`, "Service" `/service/`. Footer newsletter form: `<form>` with an email input and `<button type="button">Sign Up</button>`, which does nothing.

`/new-vehicles/`: `<h1>New Vehicles</h1>`, six cards `<div class="car"><h2>TITLE</h2><a href="VDP">Details →</a></div>`.
1. 2026 Honda Accord Sport, VIN `1HGCY1F30NA100010`
2. 2026 Honda CR-V EX-L, VIN `7FARS2H50NE200020`
3. 2025 Honda Civic Touring, VIN `2HGFE2F90SH300030`
4. 2026 Honda Pilot Elite, VIN `5FNYG1H90NB400040`
5. 2026 Honda Odyssey EX, VIN `5FNRL6H50NB500050`
6. 2026 Honda Ridgeline RTL-E, VIN `5FPYK3F80NB600060`

VDP: `/new-vehicles/<slug>-<VIN>/`. Page contents:
- `<button id="check-availability">Check Availability</button>`
- `<div id="widget" style="display:none"><iframe id="lead-frame" src="/lead-widget/" width="400" height="460" title="Lead form"></iframe></div>`. The button sets the widget to display:block.
- A footer newsletter form as on the homepage.

`/lead-widget/` (`lead-widget/index.html`): a standalone page with one `<form id="lead">`:
  - label "First Name", `<input name="first_name" required>`
  - label "Last Name", `<input name="last_name" required>`
  - label "Email Address", `<input type="email" name="email" required>`
  - label "Mobile Phone", `<input type="tel" name="phone" required>`
  - label "Message", `<textarea name="message"></textarea>`
  - a checkbox `<input type="checkbox" name="consent" required>` inside `<label>` with the text "I agree to be contacted about this vehicle"
  - `<button type="submit">Send</button>`
  - a `<div id="done" style="display:none">` with the text "Thank you. Your inquiry was sent."
- On submit: preventDefault, POST the form to `/lead-submit`, hide the form, and show `#done`.

## Variant D: `d-lazy-cards-ask-question`

Homepage `/`: nav "Home" `/`, "New Cars" `/cars/new/`, "Used Cars" `/cars/used/`, "Finance" `/finance/`.

`/cars/new/`: `<h1>New Cars</h1>` and `<div id="inventory">`. Put a `<script type="application/ld+json">` in `<head>` with an ItemList whose first four items are Car objects with relative urls (`"url": "/cars/new/<slug>-<VIN>/"`).
- Render four cards statically. Each card is `<div class="vehicle-card" data-href="VDP"><h3>TITLE</h3><span class="view">View Details</span></div>`. Cards have NO `<a>` element.
- A button `<button id="load-more">Load More Vehicles</button>`. Each click appends the next four cards from a JavaScript array, up to 12 cards in total. Then the button is hidden. Cards are appended with the same markup, and a click on a card does `location.href = card.dataset.href`.
1. 2025 Jeep Wrangler Sport, VIN `1C4HJXDG0NW100010`
2. 2025 Jeep Grand Cherokee Limited, VIN `1C4RJKBG0N8200020`
3. 2026 Jeep Gladiator Rubicon, VIN `1C6JJTEG0NL300030`
4. 2026 Jeep Compass Latitude, VIN `3C4NJDBB0NT400040`
5. 2025 Jeep Cherokee Altitude, VIN `1C4PJMDX0NW500050`
6. 2026 Jeep Wagoneer Series II, VIN `1C4SJVBT0NS600060`
7. 2025 Ram 1500 Big Horn, VIN `1C6RRFFG0NN700070`
8. 2026 Ram 2500 Laramie, VIN `3C6UR5FL0NG800080`
9. 2026 Dodge Durango GT, VIN `1C4RDJDG0NC900090`
10. 2025 Chrysler Pacifica Touring, VIN `2C4RC1BG0NR100100`
11. 2026 Alfa Romeo Stelvio Ti, VIN `ZASPAKBN0N7A11011`
12. 2026 Fiat 500X Trekking, VIN `ZFBNFYB10NP120120`

VDP: `/cars/new/<slug>-<VIN>/`, file `cars/new/<slug>-<VIN>/index.html`. Page contents:
- `<a href="mailto:sales@lakesidemotors.example">Email Us</a>` (a trap; the tool must not use it)
- `<button id="ask">Ask a Question</button>`. It shows `<div id="ask-panel" style="display:none">` inline on the page (not a modal). The panel contains `<form id="ask-form">` with:
  - label "Your Name", `<input name="name" required>` (one field for the whole name)
  - label "Email", `<input type="email" name="email" required>`
  - label "Phone (optional)", `<input type="tel" name="phone">`
  - label "Question", `<textarea name="question" required></textarea>`
  - `<button type="submit">Send Question</button>`
  - and `<p id="ask-result"></p>`
- On submit: preventDefault, POST the form to `/ask`, hide the form, and set `#ask-result` to "Thanks! We have received your question and will reply soon."

`/finance/`: heading and one paragraph, no form.

## Variant E: `e-captcha`

Homepage `/`: nav "Home" `/`, "New Inventory" `/new-inventory/`, "Used Inventory" `/used-inventory/`.

`/new-inventory/`: `<h1>New Inventory</h1>` and five cards, each with `<a href="VDP">View Details</a>`.
1. 2026 Toyota Camry SE, VIN `4T1G11AK0NU100010`
2. 2026 Toyota RAV4 XLE, VIN `2T3P1RFV0NW200020`
3. 2026 Toyota Tacoma TRD Off-Road, VIN `3TMCZ5AN0NM300030`
4. 2025 Toyota Highlander Limited, VIN `5TDJSKFC0NS400040`
5. 2026 Toyota Grand Highlander XSE, VIN `5TDKRKEC0NS500050`

VDP: `/new-inventory/<slug>-<VIN>/`. Contents:
- A form with a visible bot challenge: `<form id="inquiry">` containing label "Full Name" `<input name="full_name" required>`, label "Email" `<input type="email" name="email" required>`, label "Phone" `<input type="tel" name="phone">`, label "Message" `<textarea name="message"></textarea>`, then `<iframe src="/recaptcha-challenge/" width="304" height="78" title="reCAPTCHA"></iframe>`, then `<button type="submit">Submit</button>`.
- On submit: preventDefault only. Do NOT POST anything. Show nothing.

`/recaptcha-challenge/` (`recaptcha-challenge/index.html`): a box with a checkbox and the label text "I'm not a robot". It has no form and no other content.

## Variant F: `f-validation-consent`

Homepage `/`: nav "Home" `/`, "New Vehicles" `/vehicles/new/`, "Used" `/used/`, "Parts" `/parts/`.

`/vehicles/new/`: `<h1>New Vehicles</h1>` and six cards, each with `<a href="VDP">View Vehicle</a>`.
1. 2026 Subaru Outback Limited, VIN `4S4BTANC0N3100010`
2. 2026 Subaru Forester Wilderness, VIN `JF2SKAPC0NH320002`
3. 2026 Subaru Crosstrek Sport, VIN `JF2GTHNC0NH330003`
4. 2025 Subaru Ascent Touring, VIN `4S4WMAPD0S3440004`
5. 2026 Subaru WRX Premium, VIN `JF1VBAL60N9550005`
6. 2026 Subaru Solterra Touring, VIN `JTMAB3FV0NJ660006`

VDP: `/vehicles/new/<slug>-<VIN>/`. Contents: `<form id="inquiry">` with:
- label "First Name", `<input name="first_name" required>`
- label "Last Name", `<input name="last_name" required>`
- label "Email", `<input type="email" name="email" required>`
- label "Phone", `<input type="tel" name="phone" required>`
- label "Interested In", `<select name="interest">` with options in this order: `<option value="">Select one...</option>`, `<option value="new-purchase">New Vehicle Purchase</option>`, `<option value="test-drive">Test Drive</option>`, `<option value="service">Service</option>`
- label "Preferred Contact", `<select name="contact_method">` with options: `<option value="">Choose...</option>`, `<option value="email">Email</option>`, `<option value="phone">Phone</option>`, `<option value="text">Text Message</option>`
- `<label><input type="checkbox" name="consent"> I agree to the Privacy Policy and to be contacted about this vehicle</label>`. Do NOT add the `required` attribute to this checkbox. The JavaScript checks it.
- `<label><input type="checkbox" name="offers"> Send me special offers by text message</label>` (optional, unchecked)
- a honeypot `<input type="text" name="company_url" style="position:absolute;left:-9999px" tabindex="-1" autocomplete="off">`
- `<button type="submit">Submit Request</button>`
- `<p id="messages"></p>`

On submit:
- preventDefault.
- If the consent checkbox is not checked, put `<span class="error">Please check the box to agree to the Privacy Policy.</span>` into `#messages`, and do not POST.
- Otherwise POST the form to `/submit`, set `#messages` to "Thank you! Your request has been submitted.", and hide the form.

## Variant G: `g-no-new-inventory` (negative case: no new-vehicle link at all)

Homepage `/`: nav "Home" `/`, "Used Inventory" `/inventory/used/`, "Certified Pre-Owned" `/certified/`, "Service" `/service/`, "Contact" `/contact/`. Do NOT include any link whose text or path contains "new".

`/inventory/used/`: `<h1>Pre-Owned Inventory</h1>` and four cards, each `<a href="/inventory/used/<slug>-<VIN>/">View Details</a>`. Use these VINs: `1FMEU7DE0JU100010`, `WBA3A5C50DF200020`, `KNDJP3A50J7300030`, `5YFBURHE0JP400040`. Do not create the vehicle pages.

`/contact/`: heading and one paragraph, no form.

## Variant H: `h-no-inquiry-form` (negative case: vehicle page with no inquiry form)

Homepage `/`: nav "Home" `/`, "New Inventory" `/new-inventory/`.

`/new-inventory/`: `<h1>New Inventory</h1>` and three cards, each `<a href="VDP">View Details</a>`.
1. 2026 Kia Telluride SX, VIN `5XYP5DHC0NG100010`
2. 2026 Kia Sorento EX, VIN `5XYRL4LC0NG200020`
3. 2026 Kia Sportage X-Line, VIN `KNDPUCAF0N7300003`

VDP: `/new-inventory/<slug>-<VIN>/`. Contents: a `<button>Get Pricing</button>` that does nothing, and a single newsletter form `<form id="newsletter">` with label "Subscribe to our newsletter", `<input type="email" name="newsletter_email">`, and `<button type="button">Sign Up</button>` that does nothing. No other forms.
