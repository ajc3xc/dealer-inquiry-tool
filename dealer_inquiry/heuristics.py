"""Decision rules for the dealership inquiry tool.

Everything in this module is pure: no browser, no network. The pipeline asks
these functions what to open, what to click, what to fill and how to read the
result. Keeping the rules here means each one can be unit-tested on its own.

The tool makes no LLM calls. Each rule is a regular expression or a small
score, and the thresholds are named constants below so they are easy to audit.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional, Sequence
from urllib.parse import urlsplit

# ----------------------------------------------------------------- URL helpers

SKIP_HREF_RE = re.compile(r"^(?:mailto:|tel:|sms:|javascript:|data:)", re.IGNORECASE)
TWO_LEVEL_SUFFIXES = frozenset({"co", "com", "net", "org", "gov", "edu", "ac"})

# A VIN is 17 characters with no I, O or Q. Require at least one digit so that
# long plain words are not mistaken for VINs.
VIN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?=[A-HJ-NPR-Z0-9]*\d)[A-HJ-NPR-Z0-9]{17}(?![A-Za-z0-9])",
    re.IGNORECASE,
)
YEAR_LEAD_RE = re.compile(r"^(?:19[89]\d|20[0-3]\d)[-_]")
YEAR_INSIDE_RE = re.compile(r"[-_](?:19[89]\d|20[0-3]\d)[-_]")


def path_and_query(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + (f"?{parts.query}" if parts.query else "")


def strip_fragment(url: str) -> str:
    return url.split("#", 1)[0]


def registrable_domain(host: str) -> str:
    """Approximate eTLD+1: 'inventory.dealer.com' -> 'dealer.com'."""
    labels = (host or "").lower().strip(".").split(".")
    if len(labels) >= 3 and labels[-2] in TWO_LEVEL_SUFFIXES and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def same_site(url: str, base_url: str) -> bool:
    """True when both URLs share a registrable domain."""
    a = registrable_domain(urlsplit(url).hostname or "")
    b = registrable_domain(urlsplit(base_url).hostname or "")
    return bool(a) and a == b


def is_root_path(url: str) -> bool:
    return urlsplit(url).path in ("", "/")


def dealer_location_links(links: Iterable[dict], base_url: str) -> list[str]:
    """Identify explicit external location-homepage links on a group landing page.

    Require multiple distinct locations to distinguish a location selector from
    ordinary external advertising, and return at most two destinations.
    """
    destinations: list[str] = []
    for link in links:
        if link.get("source") != "a" or not re.fullmatch(r"visit (?:this|our) location", link.get("text", "").strip(), re.I):
            continue
        url = strip_fragment(link.get("href", ""))
        try:
            parts = urlsplit(url)
            host = parts.hostname or ""
            if (parts.scheme != "https" or not host or "." not in host or parts.username or parts.password
                    or parts.port not in (None, 443) or not is_root_path(url) or parts.query
                    or same_site(url, base_url) or re.fullmatch(r"[\d.]+", host)
                    or host.lower().endswith((".local", ".localhost", ".internal"))):
                continue
        except ValueError:
            continue
        if url not in destinations:
            destinations.append(url)
    distinct = {registrable_domain(urlsplit(url).hostname or "") for url in destinations}
    return destinations[:2] if len(distinct) >= 2 else []


# ------------------------------------------------- new-inventory navigation link

INVENTORY_LINK_MIN = 6

NEW_TEXT_RULES = (
    (re.compile(r"\bnew\s+(?:vehicles?|cars?|trucks?|suvs?|models?|inventory|vehicle inventory)\b", re.I), 6),
    (re.compile(r"\bshop\s+new\b", re.I), 5),
    (re.compile(r"\bnew\b", re.I), 2),
    (re.compile(r"\binventory\b", re.I), 1),
)
NEW_HREF_RULES = (
    (re.compile(r"/new[-_]?(?:inventory|vehicles?|cars?|trucks?|suvs?|models?)(?=[/?#]|$)", re.I), 6),
    (re.compile(r"/inventory/new(?=[/?#]|$)", re.I), 6),
    (re.compile(r"/vehicles?/new(?=[/?#]|$)", re.I), 5),
    (re.compile(r"/searchnew(?=[.?#/]|$)", re.I), 6),
    (re.compile(r"/new(?=[/?#]|$)", re.I), 4),
    (re.compile(r"[?&](?:condition|type|stocktype|stock_type|vehicle_type)=new(?=[&#]|$)", re.I), 5),
)
USED_RE = re.compile(
    r"\b(?:used|pre-?owned|certified|cpo)\b|/(?:used|pre-?owned|certified|cpo)(?=[/?#-]|$)",
    re.I,
)
NON_INVENTORY_RE = re.compile(
    r"\b(?:service|parts|accessories|finance|financing|apply|careers?|jobs?|about|contact|"
    r"blog|reviews?|sell|trade|schedule|specials?|offers?|privacy|terms)\b",
    re.I,
)

# Tried, in order, only when no navigation link scores well enough.
NEW_INVENTORY_FALLBACK_PATHS = (
    "/new-inventory/",
    "/new-vehicles/",
    "/new-cars/",
    "/new-trucks/",
    "/new-suvs/",
    "/new/",
    "/inventory/new/",
    "/vehicles/new/",
    "/new-vehicle-inventory/",
    "/inventory/?type=new",
    "/inventory?condition=new",
)


def score_inventory_link(text: str, href: str) -> int:
    """Score a link as a path to the new-vehicle inventory. Higher is better."""
    if not href or href.startswith("#") or SKIP_HREF_RE.match(href):
        return -100
    text = text or ""
    target = path_and_query(href)
    text_score = max((w for rx, w in NEW_TEXT_RULES if rx.search(text)), default=0)
    href_score = max((w for rx, w in NEW_HREF_RULES if rx.search(target)), default=0)
    new_signal = text_score + href_score
    score = new_signal
    if USED_RE.search(text) or USED_RE.search(target):
        score -= 3 if new_signal else 10
    if NON_INVENTORY_RE.search(text) or NON_INVENTORY_RE.search(target):
        score -= 4
    return score


def rank_inventory_links(links: Iterable[dict], base_url: str) -> list[tuple[int, str, str]]:
    """Return (score, url, text) for same-site links that look like new inventory, best first."""
    best: dict[str, tuple[int, str]] = {}
    for link in links:
        url = strip_fragment(link.get("href", ""))
        if not url or is_root_path(url) or not same_site(url, base_url):
            continue
        text = link.get("text", "")
        score = score_inventory_link(text, url)
        if score < INVENTORY_LINK_MIN:
            continue
        if url not in best or score > best[url][0]:
            best[url] = (score, text)
    ranked = [(score, url, text) for url, (score, text) in best.items()]
    ranked.sort(key=lambda item: (-item[0], len(item[1])))
    return ranked


# ---------------------------------------------------- vehicle detail page links

VEHICLE_LINK_MIN = 4
VEHICLE_EXCLUDE_RE = re.compile(
    r"/(?:contact|service|parts|finance|financing|apply|about|careers?|jobs?|blog|reviews?|"
    r"sell|trade|schedule|specials?|offers?|privacy|terms|sitemap|cart|login|account|compare|"
    r"search|tags?|categories|category|news|events?|locations?|hours|staff|team|accessories|"
    r"pages?|lease|e-?price|shop)(?=[-/.]|$)",
    re.I,
)
VEHICLE_WORD_RE = re.compile(
    r"(?:^|[/-])(?:vehicles?|vdp|details?|listings?|inventory|for-sale|cars?|trucks?)(?:$|[/-])",
    re.I,
)
FILTER_QUERY_RE = re.compile(
    r"(?:^|&)(?:page|pg|p|offset|start|paged|sort|order|price|make|model|body|year|keyword|q|filter|lot)=",
    re.I,
)


def score_vehicle_link(url: str, text: str, inventory_url: str) -> int:
    """Score a link as a vehicle detail page (VDP). A VIN, a model year and a slug are the strongest signals."""
    parts = urlsplit(url)
    if SKIP_HREF_RE.match(url) or not parts.path or parts.path == "/":
        return -100
    path = parts.path.rstrip("/")
    if path == urlsplit(inventory_url).path.rstrip("/"):
        return -100
    if VEHICLE_EXCLUDE_RE.search(parts.path):
        return -100
    segments = [s for s in path.split("/") if s]
    last = segments[-1]
    score = 0
    if VIN_RE.search(parts.path):
        score += 6
    if YEAR_LEAD_RE.match(last + "-") or YEAR_INSIDE_RE.search("-" + last + "-"):
        score += 4
    if len(segments) >= 2 and VEHICLE_WORD_RE.search(path):
        score += 2
    if last.count("-") >= 3:
        score += 1
    if re.search(r"view|details?|see more|more info|learn more", text or "", re.I):
        score += 1
    if FILTER_QUERY_RE.search(parts.query or ""):
        score -= 3
    return score


def rank_vehicle_links(links: Iterable[dict], base_url: str, inventory_url: str) -> list[tuple[int, str, str]]:
    """Return (score, url, text) for same-site vehicle links, best first. JSON-LD entries get a boost."""
    best: dict[str, tuple[int, str]] = {}
    for link in links:
        url = strip_fragment(link.get("href", ""))
        if not url or not same_site(url, base_url):
            continue
        score = score_vehicle_link(url, link.get("text", ""), inventory_url)
        if link.get("source") == "jsonld" and score > -50:
            score = max(score, VEHICLE_LINK_MIN) + 2
        if score < VEHICLE_LINK_MIN:
            continue
        if url not in best or score > best[url][0]:
            best[url] = (score, link.get("text", ""))
    ranked = [(score, url, text) for url, (score, text) in best.items()]
    ranked.sort(key=lambda item: (-item[0], len(item[1])))
    return ranked


STOCK_OR_VIN_RE = re.compile(r"\bvin\b|\bstock\s*(?:#|no\.?|number)", re.I)


STOCK_NUMBER_RE = re.compile(r"\bstock\s*(?:#|no\.?|number)", re.I)


def looks_like_vehicle_page(heading: str, body_text: str, url: str = "") -> bool:
    """Decide whether a page is one vehicle's detail page.

    1. If the URL carries a VIN, the page is that vehicle's page when the same VIN appears on it. Detail pages
       often show a "similar vehicles" carousel with other VINs, so the count below would wrongly reject them
       (South Shore Hyundai's vehicle page shows four VINs).
    2. Otherwise a detail page shows one VIN or one stock number. A listing shows many. More than two distinct
       VINs or more than two stock numbers means a listing. (Riverhead Hyundai's '2024 Model Sell Down' page lists
       three vehicles.) A year in the heading alone is not enough, since promo pages carry years too.

    `heading` is accepted for the call sites but not used.
    """
    del heading
    body = body_text or ""
    url_vins = {m.group(0).upper() for m in VIN_RE.finditer(urlsplit(url).path)} if url else set()
    if url_vins:
        return any(re.search(re.escape(v), body, re.I) for v in url_vins)
    vins = {m.group(0).upper() for m in VIN_RE.finditer(body)}
    if len(vins) > 2 or len(STOCK_NUMBER_RE.findall(body)) > 2:
        return False
    return bool(vins or STOCK_OR_VIN_RE.search(body))


VIEW_DETAILS_RULES = (
    (re.compile(r"^view (?:details|vehicle|inventory)\b", re.I), 9),
    (re.compile(r"\bsee details\b|\bmore details\b", re.I), 8),
    (re.compile(r"^details$", re.I), 7),
    (re.compile(r"\bview\b", re.I), 5),
)


# ------------------------------------------------------------- inquiry triggers

TRIGGER_RULES = (
    (re.compile(r"unlock (?:the )?(?:best )?price|speak with (?:an? )?(?:expert|dealer)", re.I), 10),
    (re.compile(r"get (?:the )?(?:e-?price|price|pricing|a quote|quote|more info|info|today'?s price)\b", re.I), 10),
    # Dealers often insert their own branded program between Get and Price.
    (re.compile(r"^get (?:[\w'-]+ ){1,3}price$", re.I), 9),
    (re.compile(r"e-?price", re.I), 9),
    (re.compile(r"check availability|availability", re.I), 9),
    (re.compile(r"email (?:us|dealer|sales|this|a salesperson)|send (?:an? )?email", re.I), 9),
    (re.compile(r"request (?:info|information|pricing|a quote|details|more)", re.I), 9),
    (re.compile(r"ask (?:a question|us|about|sales|a salesperson)|^ask$", re.I), 8),
    (re.compile(r"more (?:info|information)", re.I), 8),
    (re.compile(r"i'?m interested|i am interested|interested", re.I), 8),
    (re.compile(r"inquir|enquir", re.I), 8),
    (re.compile(r"contact (?:us|dealer|sales|the dealer|a salesperson|seller)", re.I), 7),
    (re.compile(r"send (?:a )?message|message us|get in touch", re.I), 7),
    (re.compile(r"contact", re.I), 4),
    (re.compile(r"test drive", re.I), 3),
)
TEXT_WIDGET_TRIGGER_RE = re.compile(r"^(?:text|text-entry)$", re.I)
TRIGGER_NEG_RE = re.compile(
    r"\b(?:buy|lease|finance|financing|apply|trade|service|parts|sign in|log in|login|cart|share|"
    r"print|save|compare|favorite|chat|call|text|directions|map|credit|warranty|facebook|twitter|"
    r"instagram|youtube|linkedin|tiktok|menu|search|newsletter|subscribe|filter|sort|view all|"
    r"reset|close|next|previous|back|shop|other)\b",
    re.I,
)
LOAD_MORE_RE = re.compile(
    r"^(?:load|show|view) (?:more|additional|all)\b|^more (?:vehicles|inventory|results)$",
    re.I,
)
REJECT_COOKIE_RE = re.compile(
    r"^(?:reject(?: all)?|decline(?: all)?|deny(?: (?:targeting|marketing) cookies)?|no,? thanks|no thank you|only necessary|necessary only|"
    r"use necessary cookies|continue without accepting|not now|close|dismiss|x|×)$",
    re.I,
)
COOKIE_NOTICE_RE = re.compile(
    r"\b(?:we use|we may use|this site uses|this website uses|our site uses) cookies?\b",
    re.I,
)
ACCEPT_COOKIE_RE = re.compile(
    r"^(?:i accept|accept(?: all)?(?: cookies?)?|accept cookies?|allow all cookies?)$",
    re.I,
)
COOKIE_SETTINGS_RE = re.compile(
    r"^(?:(?:manage|change|customi[sz]e|update) (?:cookie )?(?:settings|preferences)|"
    r"cookie (?:settings|preferences)|privacy settings)$",
    re.I,
)


def rank_triggers(triggers: Sequence[dict], base_url: str, rules=TRIGGER_RULES, min_score: int = 1) -> list[tuple[int, int, str]]:
    """Return (score, index, text) for clickable elements that open an inquiry, best first."""
    ranked = []
    for t in triggers:
        if not t.get("visible"):
            continue
        href = t.get("href", "") or ""
        text = t.get("text", "")
        # Some dealer VDPs expose a floating SMS/contact widget as a button
        # named only "Text". Open it only as a candidate; the later form
        # checks still require a lead-shaped form and a suitable submit control.
        # Direct `sms:` links remain excluded by the same-site check below.
        text_widget = t.get("tag") == "button" and bool(TEXT_WIDGET_TRIGGER_RE.fullmatch(text.strip()))
        # A same-site anchor that explicitly opens a form is a navigation
        # control, even when an unrelated widget input (for example a chat
        # box) shares one of its broad iframe ancestors. Keep blocking buttons
        # beside editable fields; they may submit a formless widget.
        form_link = (
            t.get("tag") == "a"
            and bool(href)
            and (
                re.search(r"\b(?:open|show|view)\b.{0,60}\bform\b", text, re.I)
                or re.search(r"[?&]form=", href, re.I)
            )
        )
        if (
            t.get("in_nav")
            or t.get("in_form")
            or t.get("explicit_submit")
            or (t.get("near_fields") and not form_link)
        ):
            # Header, navigation and footer links lead to site-wide pages (Contact Us, Sign In), not to a vehicle.
            continue
        if not text or len(text) > 60:
            continue
        # An inert javascript:void(0) anchor is commonly used as a button by
        # dealership modal widgets. Its click handler opens the form; treat it
        # like a button, while keeping executable JavaScript URLs excluded.
        inert_href = t.get("tag") == "a" and bool(re.fullmatch(r"javascript:\s*void\s*\(\s*0\s*\)\s*;?", href, re.I))
        if href and not inert_href and (SKIP_HREF_RE.match(href) or not same_site(href, base_url)):
            continue
        if TRIGGER_NEG_RE.search(text) and not text_widget:
            continue
        # Prefer the on-vehicle text widget to generic Contact Us links that
        # navigate to a site-wide form with no vehicle context.
        text_entry_widget = text.strip().casefold() == "text-entry"
        score = (
            11 if text_entry_widget else 6 if text_widget
            else max((w for rx, w in rules if rx.search(text)), default=0)
        )
        if form_link:
            # Prefer an explicit form route over a generic price CTA that may
            # lead to a shopping or payment flow instead.
            score += 3
        if score >= min_score:
            ranked.append((score, t["idx"], text))
    ranked.sort(key=lambda item: -item[0])
    return ranked


# ----------------------------------------------------------------- form reading

EMAIL_HINT = re.compile(r"e-?mail", re.I)
PHONE_HINT = re.compile(r"phone|mobile|cell|\btel\b|telephone", re.I)
FIRST_HINT = re.compile(r"first.?name|fname|given.?name|\bfirst\b", re.I)
LAST_HINT = re.compile(r"last.?name|lname|surname|family.?name|\blast\b", re.I)
FULL_NAME_HINT = re.compile(r"full.?name|your.?name|customer.?name|contact.?name|\bname\b", re.I)
NOT_PERSON_NAME_HINT = re.compile(r"user.?name|company|business|dealer|store|brand|vehicle|product|account|nick", re.I)
MESSAGE_HINT = re.compile(r"comment|message|question|detail|note|inquir|enquir|help|tell us|additional|request|how can", re.I)
ZIP_HINT = re.compile(r"\bzip\b|postal|postcode", re.I)
CITY_HINT = re.compile(r"\bcity\b|\btown\b", re.I)
STATE_HINT = re.compile(r"\bstate\b|province", re.I)
ADDRESS_HINT = re.compile(r"address|street", re.I)
VEHICLE_HINT = re.compile(r"\bvin\b|\byear\b|\bmake\b|\bmodel\b|\btrim\b|stock|vehicle|mileage|colou?r", re.I)
EXT_HINT = re.compile(r"\bext\b|extension", re.I)

SKIP_INPUT_TYPES = frozenset({"hidden", "submit", "button", "image", "reset", "file", "password", "search"})
AUTOCOMPLETE_KIND = {
    "given-name": "first_name",
    "family-name": "last_name",
    "name": "full_name",
    "email": "email",
    "tel": "phone",
    "postal-code": "zip",
    "address-level2": "city",
    "address-level1": "state",
    "street-address": "address",
}
OVERWRITE_KINDS = frozenset({"email", "phone", "first_name", "last_name", "full_name"})
STATE_PREFERENCE = r"^(?:IL|Illinois)$"
SELECT_PREFERENCES = (r"^new\b", r"^email\b", r"^either\b", r"^yes$", r"\bany\b")
# "- Select Preferred Contact -" is a placeholder with one leading dash. A bare "-" or blank text is a placeholder too.
PLACEHOLDER_OPTION_RE = re.compile(
    r"^\s*(?:[-–—]+\s*)?(?:select|choose|please|pick|none)\b|^\s*[-–—]+\s*$|^\s*$",
    re.I,
)

CONSENT_HINT = re.compile(r"agree|consent|acknowledg|i have read|terms|privacy|accept|policy|authori[sz]e", re.I)
MARKETING_HINT = re.compile(r"marketing|newsletter|promot|offers?|sms|text messages?|sign me up|subscribe|updates|deals", re.I)
TERMS_ACCEPTANCE_HINT = re.compile(
    r"terms of use|terms of service|terms and conditions|terms & conditions",
    re.I,
)
TERMS_ACCEPTANCE_ACTION_HINT = re.compile(
    r"(?:\b(?:agree|accept|acknowledg\w*|consent to)\b.{0,35}\bterms of (?:use|service)|"
    r"\bterms of (?:use|service)\b.{0,35}\b(?:agree|accept|acknowledg\w*|consent to))",
    re.I | re.S,
)
SUBMISSION_TERMS_HINT = re.compile(
    r"\bby (?:submitting|clicking (?:submit|send)|sending)\b.{0,240}"
    r"\b(?:agree|accept|consent(?:ing)?)\b.{0,160}\bterms of (?:use|service)\b",
    re.I | re.S,
)
SUBMISSION_MARKETING_HINT = re.compile(
    r"\bby (?:clicking|pressing) (?:the )?(?:submit|send)\b.{0,260}"
    r"\bconsent\b.{0,700}\b(?:marketing|promotional)\b.{0,240}"
    r"\b(?:calls?|texts?|sms|messages?|email)\b",
    re.I | re.S,
)

SUBMIT_POSITIVE_RE = re.compile(
    r"submit|send|request|inquir|enquir|contact|email|ask|message|unlock (?:the )?(?:best )?price|get (?:e-?price|price|info|pricing)|"
    r"check availability|schedule|book|done|continue",
    re.I,
)
SUBMIT_NEGATIVE_RE = re.compile(
    r"\b(?:cancel|close|reset|clear|back|search|subscribe|sign ?up|log ?in|sign ?in|newsletter|previous|"
    r"next|share|print|save|compare|apply|lease|finance|buy|trade)\b",
    re.I,
)
INQUIRY_CONTEXT_RE = re.compile(r"inquir|enquir|request|contact|vehicle|quote|price|availability|interested|question", re.I)
NEWSLETTER_CONTEXT_RE = re.compile(r"newsletter|subscribe|sign up for|sign-up", re.I)
MIN_FORM_SCORE = 5


def value_for_field(kind: str, contact) -> Optional[str]:
    """The test value for a text-like field kind, or None when the tool has no value for it."""
    return {
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "full_name": contact.full_name,
        "email": contact.email,
        "phone": contact.phone,
        "zip": contact.zip_code,
        "city": contact.city,
        "state": contact.state,
        "address": contact.address,
        "message": contact.message,
    }.get(kind)


def field_kind(f: dict) -> str:
    """Classify a form control from its attributes. Returns a kind name or 'unknown' / 'skip'."""
    tag = (f.get("tag") or "").lower()
    typ = (f.get("type") or "").lower()
    if typ in SKIP_INPUT_TYPES:
        return "skip"
    if typ == "checkbox":
        return "checkbox"
    if typ == "radio":
        return "radio"
    hint = " ".join(str(f.get(k) or "") for k in ("name", "id", "placeholder", "aria_label", "label"))
    tokens = (f.get("autocomplete") or "").strip().lower().split()
    token = tokens[-1] if tokens else ""
    if token in AUTOCOMPLETE_KIND:
        return AUTOCOMPLETE_KIND[token]
    if tag == "select":
        return "state" if STATE_HINT.search(hint) else "select"
    if tag == "textarea":
        return "message"
    if typ == "email" or EMAIL_HINT.search(hint):
        return "email"
    if (typ == "tel" or PHONE_HINT.search(hint)) and not EXT_HINT.search(hint):
        return "phone"
    if FIRST_HINT.search(hint):
        return "first_name"
    if LAST_HINT.search(hint):
        return "last_name"
    if FULL_NAME_HINT.search(hint) and not NOT_PERSON_NAME_HINT.search(hint):
        return "full_name"
    if MESSAGE_HINT.search(hint):
        return "message"
    if ZIP_HINT.search(hint):
        return "zip"
    if CITY_HINT.search(hint):
        return "city"
    if STATE_HINT.search(hint):
        return "state"
    if ADDRESS_HINT.search(hint):
        return "address"
    if VEHICLE_HINT.search(hint):
        return "vehicle_info"
    return "unknown"


def is_placeholder_option(text: str) -> bool:
    return bool(PLACEHOLDER_OPTION_RE.match(text or ""))


GENERIC_FILL_TYPES = frozenset({"", "text", "tel", "url"})


def generic_fill_allowed(f: dict) -> bool:
    """The placeholder test value fits a text box or a textarea. Number, date and other typed inputs reject it."""
    if (f.get("tag") or "").lower() == "textarea":
        return True
    return (f.get("type") or "").lower() in GENERIC_FILL_TYPES


def pick_option(options: Sequence[dict], prefer: Sequence[str] = ()) -> Optional[str]:
    """Choose a real value from a select. Placeholders and disabled options are never chosen."""
    valid = []
    for o in options or []:
        if o.get("disabled"):
            continue
        value = (o.get("value") or "").strip()
        text = (o.get("text") or "").strip()
        if not value or is_placeholder_option(text):
            continue
        valid.append(o)
    if not valid:
        return None
    for pattern in tuple(prefer) + SELECT_PREFERENCES:
        rx = re.compile(pattern, re.I)
        for o in valid:
            if rx.search((o.get("text") or "").strip()) or rx.search((o.get("value") or "").strip()):
                return o["value"]
    return valid[0]["value"]


def is_marketing_opt_in(label_hint: str) -> bool:
    return bool(MARKETING_HINT.search(label_hint or ""))


def is_terms_acceptance(label_hint: str) -> bool:
    hint = label_hint or ""
    # A marketing checkbox may link to the Terms of Service as extra reading;
    # that mention alone does not turn its marketing opt-in into a Terms checkbox.
    if is_marketing_opt_in(hint):
        return bool(TERMS_ACCEPTANCE_ACTION_HINT.search(hint))
    return bool(TERMS_ACCEPTANCE_HINT.search(hint))


def submission_accepts_terms(text: str) -> bool:
    return bool(SUBMISSION_TERMS_HINT.search(text or ""))


def submission_accepts_marketing(text: str) -> bool:
    """True when clicking Submit explicitly grants ongoing marketing contact consent."""
    return bool(SUBMISSION_MARKETING_HINT.search(text or ""))


def should_check(required: bool, label_hint: str) -> bool:
    """Tick required or plain contact consent, but never marketing opt-ins or Terms acceptance."""
    hint = label_hint or ""
    if is_marketing_opt_in(hint) or is_terms_acceptance(hint):
        return False
    return required or bool(CONSENT_HINT.search(hint))


def score_form(scan: dict) -> int:
    """Score a lead form with email or phone-and-message fields; reject login, search and newsletter forms."""
    fields = scan.get("fields", [])
    if any((f.get("type") or "") == "password" for f in fields):
        return -100
    visible = [f for f in fields if f.get("visible")]
    if any((f.get("type") or "") == "search" or (f.get("name") or "") in ("q", "search") for f in visible):
        return -100
    kinds = [field_kind(f) for f in visible]
    # Vehicle pages sometimes use phone-only embedded messaging forms. A
    # phone and message together are sufficient, while phone-only and
    # email-only boxes still look like opt-in widgets rather than inquiries.
    if "email" not in kinds and not {"phone", "message"}.issubset(kinds):
        return -1
    text = scan.get("text", "") or ""
    score = 5
    person_fields = {"first_name", "last_name", "full_name", "phone", "message"} & set(kinds)
    if "phone" in kinds:
        score += 2
    if {"first_name", "last_name", "full_name"} & set(kinds):
        score += 2
    if "message" in kinds:
        score += 2
    submits = [b for b in scan.get("submits", []) if b.get("visible") and not b.get("disabled")]
    if any(SUBMIT_POSITIVE_RE.search(b.get("text", "")) and not SUBMIT_NEGATIVE_RE.search(b.get("text", "")) for b in submits):
        score += 2
    if NEWSLETTER_CONTEXT_RE.search(text) and not INQUIRY_CONTEXT_RE.search(text):
        score -= 6
    if INQUIRY_CONTEXT_RE.search(text):
        score += 1
    if not person_fields:
        # An email box alone, with no name, phone or message, is a newsletter or sign-up box in practice.
        score -= 4
    if scan.get("in_dialog"):
        score += 2
    if len(visible) > 15:
        score -= 3
    return score


# ------------------------------------------------------------- outcome reading

SUCCESS_RE = re.compile(
    r"\bthank(?:s| you)(?: so much)? for (?:your|the) (?:inquiry|enquiry|request|message|submission|question)\b|"
    r"\bthank(?:s| you)(?: so much)? for sharing your (?:information|details)\b|"
    r"\b(?:we(?:'ve| have)? )?received (?:your|the) (?:inquiry|enquiry|request|message|submission|question|information|details)\b|"
    r"\bsuccessfully (?:submitted|sent|received)\b|\b(?:sent|submitted|received) successfully\b|"
    r"\b(?:message|inquiry|enquiry|request|form|information|details) "
    r"(?:(?:was|were) |(?:has|have) been )?(?:sent|submitted|received)\b|"
    r"\b(?:will|we['’]ll) (?:contact|be contacting|reach out to|be in touch with|get back to) you\b|\bwe(?:['’]ll| will) be in touch\b",
    re.I,
)
ERROR_RE = re.compile(
    r"please (?:enter|provide|complete|select|check|fill|correct)|is required|are required|"
    r"required field|\binvalid\b|must be (?:a|an|at|valid|filled)|could not be|couldn'?t|unable to|"
    r"try again|something went wrong|\berror\b|did not (?:go through|submit)",
    re.I,
)
CONFIRM_URL_RE = re.compile(r"thank|thanks|confirm|success|submitted|received", re.I)
CAPTCHA_TEXT_RE = re.compile(r"i'?m not a robot|verify you are (?:a )?human|are you a robot", re.I)
# Text that a bot-protection vendor shows on a block page (Imperva, Akamai, Cloudflare). Checked only
# near the top of a page, so a normal page that mentions these words is not flagged.
BOT_BLOCK_RE = re.compile(
    r"incapsula incident id|access denied\b.*\breference #|pardon our interruption|"
    r"request unsuccessful|checking your browser before|attention required! \| cloudflare|"
    r"just a moment\.\.\.|verify you are human by completing|performing security verification|"
    r"security service to protect against malicious bots",
    re.I | re.S,
)
ANALYTICS_URL_RE = re.compile(
    r"google|doubleclick|facebook|analytics|segment|hotjar|clarity|tiktok|bing|adservice|"
    r"newrelic|datadog|sentry|mixpanel|amplitude|pixel|track|beacon|metrics",
    re.I,
)


def _windows(text: str, rx: re.Pattern, pad: int = 50) -> set[str]:
    found: set[str] = set()
    for m in rx.finditer(text or ""):
        snippet = (text or "")[max(0, m.start() - pad): m.end() + pad]
        found.add(" ".join(snippet.split()).lower())
    return found


def success_windows(text: str) -> set[str]:
    # Compare the matched claim itself. Nearby content can change when a form
    # closes, even though an unrelated confirmation phrase was already present.
    return {" ".join(m.group(0).split()).lower() for m in SUCCESS_RE.finditer(text or "")}


def error_windows(text: str) -> set[str]:
    return _windows(text, ERROR_RE)


def first_snippet(text: str, rx: re.Pattern, pad: int = 60) -> str:
    m = rx.search(text or "")
    if not m:
        return ""
    return " ".join((text or "")[max(0, m.start() - pad): m.end() + pad].split())


def url_signals_confirmation(before_url: str, after_url: str) -> bool:
    """A URL change onto a thank-you or confirmation path counts as confirmation."""
    if after_url == before_url:
        return False
    before_path = urlsplit(before_url).path
    after_path = urlsplit(after_url).path
    return after_path != before_path and bool(CONFIRM_URL_RE.search(after_path))


def last_post_status(responses: Sequence[tuple[str, int]]) -> Optional[int]:
    """Status of the last POST that is not an analytics or ad beacon."""
    statuses = [status for url, status in responses if not ANALYTICS_URL_RE.search(url)]
    return statuses[-1] if statuses else None


def classify_outcome(
    *,
    new_success: bool,
    url_confirmed: bool,
    new_error: bool,
    captcha_visible: bool,
    post_status: Optional[int],
    form_gone: bool,
) -> str:
    """Map the observed evidence to one outcome name.

    confirmed        the site showed a new thank-you or confirmation message, or moved to a confirmation URL,
                     and showed no new error message
    blocked_captcha  a visible bot challenge appeared and nothing was confirmed
    validation_error the site showed a new error message (an error always wins over a thank-you phrase)
    likely_submitted the form POST returned 2xx or 3xx and the form closed, with no text confirmation
    not_confirmed    none of the above
    """
    if (new_success or url_confirmed) and not new_error:
        return "confirmed"
    if captcha_visible:
        return "blocked_captcha"
    if new_error:
        return "validation_error"
    if post_status is not None and 200 <= post_status < 400 and form_gone:
        return "likely_submitted"
    return "not_confirmed"
