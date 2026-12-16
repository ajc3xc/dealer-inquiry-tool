"""Drive one dealership website from its homepage to a submitted inquiry.

Stages, in order:
  1. load the homepage and close cookie overlays (reject controls only)
  2. find the new-inventory page (navigation links, fallback paths, sitemap)
  3. open one vehicle detail page (VDP) from the inventory page
  4. open the inquiry form (already on the page, a modal, or an iframe)
  5. fill the form with test contact details
  6. submit once and read the result (skipped with --dry-run)

Every decision comes from heuristics.py. This module only talks to the browser.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import Frame, Page, TimeoutError as PlaywrightTimeout, sync_playwright

from . import heuristics as h
from . import js
from .models import Contact, Report, Settings


class BudgetExceeded(Exception):
    """The per-dealership time budget ran out."""


GENERIC_CONTACT_NAV_RE = re.compile(r"^contact(?: us| (?:the )?dealer| sales)?$", re.I)
BROWSER_VERIFICATION_RE = re.compile(
    r"performing security verification|"
    r"security service to protect against malicious bots|"
    r"checking your browser before accessing",
    re.I | re.S,
)
BROWSER_VERIFICATION_GRACE_MS = 8000


class Budget:
    def __init__(self, seconds: int) -> None:
        self.deadline = time.monotonic() + seconds

    def check(self) -> None:
        if time.monotonic() > self.deadline:
            raise BudgetExceeded()


@dataclass
class Scope:
    """A form (or form-like container) found by the scan, and the frame it lives in."""

    frame: Frame
    scan: dict
    score: int = 0

    @property
    def index(self) -> int:
        return self.scan["scope"]


# ------------------------------------------------------------------ page helpers

class Blocked(Exception):
    """The site refused automated access. The run stops there and reports why. It never tries to get past the block."""

    def __init__(self, outcome: str, detail: str = "") -> None:
        super().__init__(outcome)
        self.outcome = outcome
        self.detail = detail


def safe_eval(page: Page, script: str, arg=None):
    """page.evaluate that survives a navigation racing the read.

    A page can navigate between two reads (a redirect, or a click that navigates). Playwright then raises
    "Execution context was destroyed". Wait for the new document and read once more. A second failure is raised.
    """
    def read():
        return page.evaluate(script) if arg is None else page.evaluate(script, arg)

    try:
        return read()
    except Exception as exc:
        message = str(exc).lower()
        if "execution context" not in message and "navigation" not in message:
            raise
    try:
        page.wait_for_load_state("domcontentloaded", timeout=10000)
    except Exception:
        pass
    return read()


def load(page: Page, url: str, timeout_ms: int) -> tuple[bool, str]:
    """Open a URL. Raises Blocked on HTTP 429 or on a bot-protection block page."""
    statuses: list[int] = []

    def capture_navigation(response) -> None:
        try:
            if response.request.is_navigation_request() and response.frame == page.main_frame:
                statuses.append(response.status)
        except Exception:
            pass

    page.on("response", capture_navigation)
    try:
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        except PlaywrightTimeout:
            return False, "timeout"
        except Exception as exc:  # network errors, DNS failures, TLS failures
            return False, type(exc).__name__
        try:
            page.wait_for_load_state("networkidle", timeout=6000)
        except PlaywrightTimeout:
            pass
        status = statuses[-1] if statuses else (response.status if response is not None else 200)
        if status == 429:
            raise Blocked("rate_limited", "HTTP 429 rate limit response")
        if _is_bot_block_page(page):
            detail = _block_detail(page, status)
            if _is_automatic_browser_verification_page(page):
                cleared = _wait_for_automatic_browser_verification(page, statuses)
                status = statuses[-1] if statuses else status
                if cleared and status < 400:
                    return True, f"HTTP {status} after browser verification"
            raise Blocked("blocked_bot_protection", detail)
        return status < 400, f"HTTP {status}"
    finally:
        page.remove_listener("response", capture_navigation)


def _is_bot_block_page(page: Page) -> bool:
    """Block pages name the vendor near the top. Normal pages that mention these words are not flagged."""
    try:
        head = (page.title() or "") + "\n" + (safe_eval(page, js.VISIBLE_TEXT) or "")[:600]
    except Exception:
        return False
    return bool(h.BOT_BLOCK_RE.search(head))


def _is_automatic_browser_verification_page(page: Page) -> bool:
    try:
        head = (page.title() or "") + "\n" + (safe_eval(page, js.VISIBLE_TEXT) or "")[:1200]
    except Exception:
        return False
    return bool(BROWSER_VERIFICATION_RE.search(head))


def _wait_for_automatic_browser_verification(
    page: Page, statuses: list[int], grace_ms: int = BROWSER_VERIFICATION_GRACE_MS
) -> bool:
    """Allow a site's passive browser check to finish; never solve or bypass it."""
    if not _is_automatic_browser_verification_page(page):
        return False
    remaining = max(0, grace_ms)
    while remaining:
        wait_ms = min(250, remaining)
        try:
            page.wait_for_timeout(wait_ms)
        except Exception:
            return False
        remaining -= wait_ms
        if not _is_bot_block_page(page):
            return bool(statuses and statuses[-1] < 400)
        if not _is_automatic_browser_verification_page(page):
            return False
    return False


def _block_detail(page: Page, status: int | None = None) -> str:
    """Return a short, sanitized reason for a detected site access block."""
    try:
        title = page.title() or ""
        visible = (safe_eval(page, js.VISIBLE_TEXT) or "")[:600]
    except Exception:
        title, visible = "", ""
    text = f"{title}\n{visible}".lower()
    suffix = f" (HTTP {status})" if status is not None and status >= 400 else ""
    if "performing security verification" in text or "security service to protect against malicious bots" in text:
        return f"Browser security verification did not complete{suffix}"
    if "access denied" in text:
        vendor = " by EdgeSuite" if "edgesuite.net" in text else ""
        return f"Access denied{vendor}{suffix}"
    return f"Bot-protection page detected{suffix}"


def close_overlays(page: Page) -> None:
    """Close cookie and promo overlays. Reject and close controls only, never accept."""
    for _ in range(2):
        triggers = safe_eval(page, js.TRIGGERS)
        hit = next((t for t in triggers if t["visible"] and h.REJECT_COOKIE_RE.match(t["text"].strip())), None)
        if hit is None:
            return
        try:
            page.locator(f'[data-di-trigger="{hit["idx"]}"]').first.click(timeout=2000)
        except Exception:
            return
        page.wait_for_timeout(400)


def accept_cookie_notice_if_only_choice(page: Page, report: Report) -> bool:
    """Accept a clear cookie notice only when accept is its sole visible choice."""
    visible_text = safe_eval(page, js.VISIBLE_TEXT) or ""
    if not h.COOKIE_NOTICE_RE.search(visible_text):
        return False

    triggers = [t for t in safe_eval(page, js.TRIGGERS) if t.get("visible")]
    if any(h.REJECT_COOKIE_RE.fullmatch(t.get("text", "").strip()) for t in triggers):
        return False
    if any(h.COOKIE_SETTINGS_RE.fullmatch(t.get("text", "").strip()) for t in triggers):
        return False
    hit = next(
        (t for t in triggers if h.ACCEPT_COOKIE_RE.fullmatch(t.get("text", "").strip())),
        None,
    )
    if hit is None:
        return False

    text = hit["text"].strip()
    try:
        page.locator(f'[data-di-trigger="{hit["idx"]}"]').first.click(timeout=2000)
    except Exception as exc:
        report.stage("cookie_consent", False, page.url, f'could not click sole cookie choice "{text}": {type(exc).__name__}')
        return False
    page.wait_for_timeout(900)
    report.stage(
        "cookie_consent",
        True,
        page.url,
        f'accepted the visible cookie notice using its sole choice "{text}" to continue vehicle form discovery',
    )
    return True


def click_trigger(frame: Frame, idx: int, text: str, timeout_ms: int = 4000) -> None:
    """Click a discovered trigger through its stable accessible role when possible.

    Some embedded widgets replace their DOM nodes between scanning and clicking,
    which removes our temporary data-di-trigger attribute. A role/name locator
    resolves against the current DOM and survives that re-render.
    """
    for role in ("link", "button"):
        matches = frame.get_by_role(role, name=text, exact=True)
        try:
            count = matches.count()
        except Exception:
            continue
        for pos in range(count):
            candidate = matches.nth(pos)
            try:
                if not candidate.is_visible():
                    continue
            except Exception:
                continue
            if role == "button" and h.TEXT_WIDGET_TRIGGER_RE.fullmatch(text.strip()):
                # Floating SMS launchers often animate continuously, so
                # Playwright's scroll/stability checks can time out even
                # though the fixed button is visible. Force-click only this
                # exact non-submit widget launcher; the resulting form still
                # has to pass best_form's inquiry checks.
                candidate.click(timeout=timeout_ms, force=True)
                return
            candidate.scroll_into_view_if_needed(timeout=timeout_ms)
            try:
                candidate.click(timeout=timeout_ms)
            except Exception as exc:
                href = candidate.get_attribute("href") or ""
                explicit_form_link = (
                    role == "link"
                    and (
                        re.search(r"[?&]form=", href, re.I)
                        or re.search(r"\b(?:open|show|view)\b.{0,60}\bform\b", text, re.I)
                    )
                )
                dialog_opener = (
                    role == "button"
                    and (
                        (candidate.get_attribute("target") or "").lower() == "dialog"
                        or (candidate.get_attribute("aria-haspopup") or "").lower() == "dialog"
                        or (candidate.get_attribute("data-bs-toggle") or "").lower() == "modal"
                    )
                )
                message = str(exc).lower()
                if (explicit_form_link or dialog_opener) and (
                    "intercepts pointer events" in message or "outside of the viewport" in message
                ):
                    candidate.press("Enter", timeout=timeout_ms)
                else:
                    raise
            return
    frame.locator(f'[data-di-trigger="{idx}"]').first.click(timeout=timeout_ms)


def scroll_to_load(page: Page, rounds: int = 8) -> None:
    """Scroll and press 'load more' so lazy-loaded inventory cards appear in the DOM."""
    for _ in range(rounds):
        before = safe_eval(page, "() => document.body ? document.body.scrollHeight : 0")
        safe_eval(page, "() => window.scrollTo(0, document.body ? document.body.scrollHeight : 0)")
        page.wait_for_timeout(600)
        more = None
        triggers = safe_eval(page, js.TRIGGERS)
        candidate = next((t for t in triggers if t["visible"] and h.LOAD_MORE_RE.search(t["text"])), None)
        if candidate is not None:
            try:
                page.locator(f'[data-di-trigger="{candidate["idx"]}"]').first.click(timeout=2000)
                page.wait_for_timeout(900)
                more = candidate
            except Exception:
                more = None
        after = safe_eval(page, "() => document.body ? document.body.scrollHeight : 0")
        if after == before and more is None:
            break
    safe_eval(page, "() => window.scrollTo(0, 0)")


def all_frame_texts(page: Page) -> str:
    chunks = []
    for frame in page.frames:
        try:
            chunks.append(frame.evaluate(js.VISIBLE_TEXT) or "")
        except Exception:
            continue
    return "\n".join(chunks)


def captcha_visible(page: Page) -> bool:
    try:
        return bool(safe_eval(page, js.CAPTCHA))
    except Exception:
        return False


def shot(page: Page, run_dir: Path, name: str) -> str:
    path = run_dir / f"{name}.png"
    try:
        page.screenshot(path=str(path), timeout=8000)
        return str(path)
    except Exception:
        return ""


def sitemap_locs(page: Page, base: str, max_files: int = 3) -> list[str]:
    """Same-site URLs from robots.txt Sitemap lines, else /sitemap.xml. Child sitemaps are followed one level down."""
    queue: list[str] = []
    try:
        robots = page.request.get(urljoin(base, "/robots.txt"), timeout=8000)
        if robots.status == 200:
            queue = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots.text())
    except Exception:
        queue = []
    if not queue:
        queue = [urljoin(base, "/sitemap.xml")]
    seen: set[str] = set()
    locs: list[str] = []
    while queue and len(seen) < max_files:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        try:
            resp = page.request.get(url, timeout=8000)
            if resp.status != 200:
                continue
            body = resp.text()
        except Exception:
            continue
        for loc in re.findall(r"<loc>\s*([^<\s]+?)\s*</loc>", body):
            if loc.lower().endswith(".xml") and "sitemap" in loc.lower():
                queue.append(loc)
            else:
                locs.append(loc)
    return [u for u in locs if h.same_site(u, base)]


# -------------------------------------------------------- stage 2: new inventory

def inspect_inventory(page: Page, base: str) -> tuple[bool, str]:
    close_overlays(page)
    scroll_to_load(page)
    vehicles = len(vehicle_candidates(page, base, page.url))
    details = len(view_detail_triggers(page, base))
    if vehicles >= 2 or details >= 2:
        return True, f"{vehicles} vehicle links, {details} view-details controls"
    return False, f"{page.url}: {vehicles} vehicle links"


def open_inventory(page: Page, url: str, base: str, s: Settings) -> tuple[bool, str]:
    ok, status = load(page, url, s.page_timeout_ms)
    if not ok:
        return False, f"{url} ({status})"
    if not h.same_site(page.url, base):
        return False, "navigation left dealer site"
    return inspect_inventory(page, base)


def click_navigation(page: Page, locator, base: str) -> tuple[bool, str]:
    """Click a visible navigation control and retain normal block detection."""
    statuses: list[int] = []
    before_url = page.url
    before_heading = safe_eval(page, js.HEADING) or ""
    verification_detail = ""
    verification_cleared = False

    def capture_navigation(response) -> None:
        try:
            if response.request.is_navigation_request() and response.frame == page.main_frame:
                statuses.append(response.status)
        except Exception:
            pass

    page.on("response", capture_navigation)
    try:
        locator.click(timeout=4000)
        try:
            page.wait_for_load_state("networkidle", timeout=6000)
        except PlaywrightTimeout:
            pass
        # A client-side navigation may complete after the click returns.
        page.wait_for_timeout(700)
        if _is_automatic_browser_verification_page(page):
            verification_detail = _block_detail(page, statuses[-1] if statuses else None)
            verification_cleared = _wait_for_automatic_browser_verification(page, statuses)
    except Exception as exc:
        # A click can time out after navigation has already begun.
        if statuses and statuses[-1] == 429:
            raise Blocked("rate_limited", "HTTP 429 rate limit response")
        if _is_bot_block_page(page):
            status = statuses[-1] if statuses else None
            raise Blocked("blocked_bot_protection", _block_detail(page, status))
        return False, type(exc).__name__
    finally:
        page.remove_listener("response", capture_navigation)

    if statuses and statuses[-1] == 429:
        raise Blocked("rate_limited", "HTTP 429 rate limit response")
    if _is_bot_block_page(page):
        status = statuses[-1] if statuses else None
        raise Blocked("blocked_bot_protection", _block_detail(page, status))
    if verification_detail and not verification_cleared:
        raise Blocked("blocked_bot_protection", verification_detail)
    if statuses and statuses[-1] >= 400:
        return False, f"HTTP {statuses[-1]}"
    if not h.same_site(page.url, base):
        return False, "navigation left dealer site"
    if page.url == before_url and not statuses:
        after_heading = safe_eval(page, js.HEADING) or ""
        if not after_heading or after_heading == before_heading:
            return False, "click did not navigate"
    return True, "clicked"


def click_link(page: Page, url: str, base: str, *, open_menu: bool = False) -> tuple[bool, str]:
    """Click a visible same-tab anchor for a ranked URL, if one exists."""
    anchors = page.locator("a[href]")
    matches = anchors.evaluate_all("""(elements, wanted) => elements.map((a, index) => {
        const parsed = new URL(a.href, location.href);
        parsed.hash = '';
        return parsed.href === wanted && (!a.target || a.target === '_self') ? index : -1;
    }).filter(index => index >= 0)""", h.strip_fragment(url))
    for index in matches:
        link = anchors.nth(index)
        if link.is_visible():
            return click_navigation(page, link, base)
    if open_menu:
        # Desktop navigation often hides inventory links until their menu is hovered.
        for index in matches:
            link = anchors.nth(index)
            menu = link.locator("xpath=ancestor::li[1]")
            try:
                if menu.count() and menu.first.is_visible():
                    menu.first.hover(timeout=1500)
                    if link.is_visible():
                        return click_navigation(page, link, base)
            except Blocked:
                raise
            except Exception:
                continue
    return False, "no visible same-tab link"


def find_new_inventory(page: Page, base: str, s: Settings, budget: Budget, report: Report) -> Optional[str]:
    notes: list[str] = []
    home = page.url
    links = safe_eval(page, js.LINKS)
    for score, url, text in h.rank_inventory_links(links, base)[:3]:
        budget.check()
        if page.url != home:
            load(page, home, s.page_timeout_ms)
            close_overlays(page)
        clicked, detail = click_link(page, url, base, open_menu=True)
        if clicked:
            ok, detail = inspect_inventory(page, base)
            if ok:
                report.stage("find_new_inventory", True, page.url, f'clicked nav link "{text}" (score {score}); {detail}')
                return page.url
            notes.append(f"clicked nav {url}: {detail}")
        # Links without a visible control still have their original URL fallback.
        ok, detail = open_inventory(page, url, base, s)
        if ok:
            report.stage("find_new_inventory", True, page.url, f'nav link "{text}" (score {score}); {detail}')
            return page.url
        notes.append(f"nav {url}: {detail}")
    for path in h.NEW_INVENTORY_FALLBACK_PATHS:
        budget.check()
        url = urljoin(base, path)
        ok, detail = open_inventory(page, url, base, s)
        if ok:
            report.stage("find_new_inventory", True, page.url, f"fallback {path}; {detail}")
            return page.url
    for url in sitemap_locs(page, base):
        if h.score_inventory_link("", url) >= h.INVENTORY_LINK_MIN:
            budget.check()
            ok, detail = open_inventory(page, url, base, s)
            if ok:
                report.stage("find_new_inventory", True, page.url, f"sitemap; {detail}")
                return page.url
            notes.append(f"sitemap {url}: {detail}")
            break
    report.stage("find_new_inventory", False, page.url, "; ".join(notes)[:600] or "no new-inventory link or path worked")
    return None


# ---------------------------------------------------- stage 3: vehicle detail page

def vehicle_candidates(page: Page, base: str, inventory_url: str) -> list[tuple[int, str, str]]:
    links = safe_eval(page, js.LINKS)
    extra = [{"href": u, "text": "", "source": "jsonld"} for u in safe_eval(page, js.JSON_LD_URLS)]
    return h.rank_vehicle_links(links + extra, base, inventory_url)


def view_detail_triggers(page: Page, base: str) -> list[tuple[int, int, str]]:
    triggers = safe_eval(page, js.TRIGGERS)
    return h.rank_triggers(triggers, base, rules=h.VIEW_DETAILS_RULES, min_score=5)


def is_vehicle_page_here(page: Page) -> bool:
    heading = safe_eval(page, js.HEADING) or ""
    body = safe_eval(page, js.VISIBLE_TEXT) or ""
    return h.looks_like_vehicle_page(heading, body, page.url)


def open_vehicle(page: Page, url: str, s: Settings) -> tuple[bool, str]:
    ok, status = load(page, url, s.page_timeout_ms)
    if not ok:
        return False, f"{url} ({status})"
    if not h.same_site(page.url, url):
        return False, "navigation left dealer site"
    close_overlays(page)
    if is_vehicle_page_here(page):
        return True, page.url
    return False, f"{page.url}: no VIN, stock number or year heading"


def find_vehicle_detail(page: Page, base: str, inventory: str, s: Settings, budget: Budget, report: Report) -> Optional[str]:
    notes: list[str] = []
    for score, url, text in vehicle_candidates(page, base, inventory)[:4]:
        budget.check()
        if page.url != inventory:
            load(page, inventory, s.page_timeout_ms)
            close_overlays(page)
        clicked, detail = click_link(page, url, base)
        if clicked:
            close_overlays(page)
            if is_vehicle_page_here(page):
                report.stage("find_vehicle_detail", True, page.url, f'clicked vehicle link "{text}" (score {score})')
                return page.url
            notes.append(f"clicked {url}: not a vehicle detail page")
        ok, detail = open_vehicle(page, url, s)
        if ok:
            report.stage("find_vehicle_detail", True, page.url, f"link score {score}")
            return page.url
        notes.append(f"{url}: {detail}")

    # Click-through: some listings have no href and open the vehicle with a button.
    for attempt in range(2):
        load(page, inventory, s.page_timeout_ms)
        close_overlays(page)
        triggers = view_detail_triggers(page, base)
        if attempt >= len(triggers):
            break
        budget.check()
        _, idx, text = triggers[attempt]
        ok, detail = click_navigation(page, page.locator(f'[data-di-trigger="{idx}"]').first, base)
        if not ok:
            continue
        if page.url != inventory and is_vehicle_page_here(page):
            report.stage("find_vehicle_detail", True, page.url, f'clicked "{text}"')
            return page.url

    for url in sitemap_locs(page, base):
        if h.score_vehicle_link(url, "", inventory) < h.VEHICLE_LINK_MIN:
            continue
        budget.check()
        ok, detail = open_vehicle(page, url, s)
        if ok:
            report.stage("find_vehicle_detail", True, page.url, "sitemap")
            return page.url
        notes.append(f"sitemap {url}: {detail}")
        if len(notes) >= 3:
            break

    report.stage("find_vehicle_detail", False, page.url, "; ".join(notes)[:600] or "no vehicle page found")
    return None


# ----------------------------------------------------------- stage 4: the form

def _inquiry_shaped(scan: dict) -> bool:
    """A lead form asks for a phone number or a message, or uses inquiry wording. A name and email alone is a sign-up."""
    kinds = {h.field_kind(f) for f in scan.get("fields", []) if f.get("visible")}
    return bool(kinds & {"phone", "message"}) or bool(h.INQUIRY_CONTEXT_RE.search(scan.get("text", "") or ""))


def best_form(page: Page) -> Optional[Scope]:
    best: Optional[Scope] = None
    for frame in page.frames:
        try:
            scans = frame.evaluate(js.SCAN_SCOPES, 40)
        except Exception:
            continue
        for scan in scans:
            if not scan.get("visible"):
                continue
            score = h.score_form(scan)
            if score < h.MIN_FORM_SCORE or (best is not None and score <= best.score):
                continue
            candidate = Scope(frame=frame, scan=scan, score=score)
            # Usable only with a submit control we would click, and the shape of a lead form. This stops a
            # newsletter sign-up (name and email, a "Sign Up" button) from being taken as the inquiry form.
            # Some real VDP widgets keep Submit disabled until required fields
            # are filled. Discovery should still recognize that form; the live
            # submit path re-scans after filling and still requires an enabled button.
            if choose_submit(candidate, allow_disabled=True) is None or not _inquiry_shaped(scan):
                continue
            best = candidate
    return best


def wait_for_form(page: Page, timeout_ms: int) -> Optional[Scope]:
    end = time.monotonic() + timeout_ms / 1000
    while True:
        found = best_form(page)
        if found is not None:
            return found
        if time.monotonic() >= end:
            return None
        page.wait_for_timeout(400)


def open_inquiry_form(page: Page, base: str, s: Settings, budget: Budget, report: Report) -> Optional[Scope]:
    # Consent banners can appear after homepage navigation, on the vehicle page.
    close_overlays(page)
    found = best_form(page)
    if found is not None:
        report.stage("open_inquiry_form", True, page.url, f"form already on page (score {found.score})")
        return found

    # Some dealer VDP widgets are not injected until a one-choice cookie banner
    # is dismissed. Reject/Close is preferred above; accept only this clear,
    # unavoidable cookie notice and record the choice in the run report.
    if accept_cookie_notice_if_only_choice(page, report):
        close_overlays(page)
        found = best_form(page)
        if found is not None:
            report.stage("open_inquiry_form", True, page.url, f"form appeared after cookie notice (score {found.score})")
            return found

    vehicle_url = page.url
    notes: list[str] = []
    tried: set[tuple[Frame, str]] = set()
    clicks = 0
    # Inquiry widgets are often injected after the vehicle page or lazy-loaded
    # as the visitor scrolls. Scan each frame, not just the main document.
    deadline = time.monotonic() + 12
    scrolls = 0
    while time.monotonic() < deadline and clicks < 8:
        budget.check()
        found = best_form(page)
        if found is not None:
            report.stage("open_inquiry_form", True, page.url, f"delayed form found (score {found.score})")
            return found
        candidates = []
        for frame in page.frames:
            try:
                # Embedded widgets can use their own origin for in-frame links.
                # Still reject links that leave the frame's origin/site.
                frame_base = base if frame == page.main_frame else frame.url
                triggers = frame.evaluate(js.TRIGGERS)
                trigger_by_idx = {t.get("idx"): t for t in triggers}
                for score, idx, text in h.rank_triggers(triggers, frame_base):
                    if (frame, text) not in tried:
                        trigger = trigger_by_idx.get(idx, {})
                        href = trigger.get("href", "")
                        if (
                            frame == page.main_frame
                            and trigger.get("tag") == "a"
                            and href
                            and GENERIC_CONTACT_NAV_RE.fullmatch(text.strip())
                        ):
                            destination = urlsplit(urljoin(frame.url, href))
                            current = urlsplit(page.url)
                            if (
                                h.same_site(destination.geturl(), page.url)
                                and destination.path.rstrip("/") != current.path.rstrip("/")
                            ):
                                notes.append(f'"{text}": skipped generic contact navigation away from the vehicle page')
                                tried.add((frame, text))
                                continue
                        candidates.append((score, frame, idx, text))
            except Exception:
                continue  # A frame may detach or navigate while scanning.
        candidates.sort(key=lambda item: -item[0])
        if not candidates:
            close_overlays(page)
            if scrolls < 3:
                page.mouse.wheel(0, 700)
                scrolls += 1
            page.wait_for_timeout(500)
            continue
        score, frame, idx, text = candidates[0]
        tried.add((frame, text))
        clicks += 1
        before = page.url
        try:
            click_trigger(frame, idx, text)
        except Exception as exc:
            notes.append(f'"{text}": click failed ({type(exc).__name__}: {str(exc)[:1400]})')
            continue
        found = wait_for_form(page, 6000)
        if found is not None:
            if page.url != vehicle_url and not is_vehicle_page_here(page):
                notes.append(f'"{text}": form found after leaving the selected vehicle page; skipped')
                load(page, vehicle_url, s.page_timeout_ms)
                close_overlays(page)
                continue
            report.stage("open_inquiry_form", True, page.url, f'clicked "{text}" (score {score}), form score {found.score}')
            return found
        notes.append(f'"{text}": no form')
        if page.url != before:
            load(page, vehicle_url, s.page_timeout_ms)

    report.stage("open_inquiry_form", False, page.url, "; ".join(notes)[:1800] or "no inquiry trigger on the page")
    return None


# -------------------------------------------------------------- stage 5: filling

def fill_form(
    scope: Scope,
    contact: Contact,
    report: Report,
    *,
    accept_marketing_consent: bool = False,
) -> None:
    frame = scope.frame
    radio_groups: dict[str, list[tuple[dict, object, str]]] = {}
    for f in scope.scan["fields"]:
        if not f["visible"]:
            continue
        kind = h.field_kind(f)
        if kind == "skip":
            continue
        label = (f["label"] or f["placeholder"] or f["aria_label"] or f["name"] or f["id"] or "").strip()[:80]
        locator = frame.locator(f'[data-di-field="{f["idx"]}"]').first
        try:
            if kind == "checkbox":
                hint = " ".join([f["label"], f["name"], f["id"], f["aria_label"]])
                marketing_opt_in = h.is_marketing_opt_in(hint)
                terms_acceptance = h.is_terms_acceptance(hint)
                # Terms acceptance is a separate choice and is never covered by the
                # marketing-consent flag, even if both appear in one label.
                if terms_acceptance:
                    consent_name = "Terms acceptance"
                    if f["checked"]:
                        try:
                            locator.uncheck(timeout=4000)
                            report.field_action(kind, label, f"unchecked {consent_name}")
                        except Exception as exc:
                            report.field_action(
                                kind,
                                label,
                                f"blocked: could not clear {consent_name} ({type(exc).__name__})",
                            )
                    if f["required"]:
                        report.field_action(kind, label, f"blocked: required {consent_name} left unchecked")
                    continue
                if marketing_opt_in:
                    if accept_marketing_consent:
                        if not f["checked"]:
                            try:
                                # Dealer widgets sometimes visually replace a
                                # transparent checkbox with a styled label.
                                # Force the actual checkbox state, then verify it.
                                locator.check(timeout=4000, force=True)
                                if not locator.is_checked():
                                    raise RuntimeError("marketing opt-in remained unchecked")
                            except Exception as exc:
                                report.field_action(
                                    kind,
                                    label,
                                    f"blocked: could not apply marketing opt-in ({type(exc).__name__})",
                                )
                                continue
                        action = "already checked with explicit marketing consent" if f["checked"] else (
                            "checked with explicit marketing consent"
                        )
                        report.field_action(kind, label, action)
                    else:
                        if f["checked"]:
                            try:
                                locator.uncheck(timeout=4000, force=True)
                                if locator.is_checked():
                                    raise RuntimeError("marketing opt-in remained checked")
                                report.field_action(kind, label, "unchecked marketing opt-in")
                            except Exception as exc:
                                report.field_action(
                                    kind,
                                    label,
                                    f"blocked: could not clear marketing opt-in ({type(exc).__name__})",
                                )
                        if f["required"]:
                            report.field_action(kind, label, "blocked: required marketing opt-in left unchecked")
                    continue
                if not f["checked"] and h.should_check(f["required"], hint):
                    locator.check(timeout=4000)
                    report.field_action(kind, label, "checked")
                continue
            if kind == "radio":
                radio_groups.setdefault(f["name"] or f"radio-{f['idx']}", []).append((f, locator, label))
                continue
            if f["tag"] == "select":
                options = f.get("options") or []
                current_valid = any(
                    o["value"] == f["value"] and not h.is_placeholder_option(o["text"]) for o in options
                )
                if current_valid and kind != "state":
                    continue
                prefer = (h.STATE_PREFERENCE,) if kind == "state" else ()
                value = h.pick_option(options, prefer)
                if value is not None:
                    locator.select_option(value=value, timeout=4000)
                    report.field_action(kind, label, f"selected {value}")
                elif f["required"]:
                    shown = ", ".join(repr(o.get("text", "")) for o in options)[:200]
                    report.field_action(kind, label, f"required select left empty; options: {shown or 'none found'}")
                continue
            value = h.value_for_field(kind, contact)
            if value is None:
                if f["required"] and not f["value"] and kind in ("unknown", "vehicle_info") and h.generic_fill_allowed(f):
                    value = contact.generic
                else:
                    continue
            elif kind not in h.OVERWRITE_KINDS and f["value"]:
                continue
            locator.fill(value, timeout=4000)
            locator.dispatch_event("change")
            report.field_action(kind, label, "filled")
        except Exception as exc:
            report.field_action(kind, label, f"error {type(exc).__name__}")

    for members in radio_groups.values():
        if any(m[0]["required"] for m in members) and not any(m[0]["checked"] for m in members):
            _, locator, label = members[0]
            try:
                locator.check(timeout=4000)
                report.field_action("radio", label, "checked first option")
            except Exception as exc:
                report.field_action("radio", label, f"error {type(exc).__name__}")


def submission_consent_blocker(report: Report) -> Optional[dict]:
    return next((field for field in report.fields if field.get("action", "").startswith("blocked:")), None)


def submission_guard_reason(
    scope: Scope,
    report: Report,
    *,
    accept_marketing_consent: bool = False,
) -> Optional[str]:
    blocker = submission_consent_blocker(report)
    if blocker is not None:
        return f"marketing opt-in or Terms acceptance could not be safely set: {blocker['label']}"
    if not accept_marketing_consent and h.submission_accepts_marketing(scope.scan.get("text", "")):
        return "submitting this inquiry explicitly consents to recurring marketing communications"
    if h.submission_accepts_terms(scope.scan.get("text", "")):
        return "submitting this inquiry explicitly accepts Terms of Use"
    return None


# ------------------------------------------------------ stage 6: submit and read

def choose_submit(scope: Scope, *, allow_disabled: bool = False) -> Optional[dict]:
    visible = [
        b for b in scope.scan["submits"]
        if b["visible"] and (allow_disabled or not b["disabled"]) and b["type"] != "reset"
    ]
    preferred = [
        b for b in visible
        if h.SUBMIT_POSITIVE_RE.search(b["text"]) and not h.SUBMIT_NEGATIVE_RE.search(b["text"])
    ]
    if preferred:
        return preferred[0]
    typed = [b for b in visible if b["type"] == "submit" and not h.SUBMIT_NEGATIVE_RE.search(b["text"])]
    return typed[0] if typed else None


def _bare_form(scope: Scope) -> bool:
    """A real <form> with no visible button. Only this case may be submitted by the Enter-style fallback."""
    if scope.scan.get("kind") != "form":
        return False
    return not any(b.get("visible") for b in scope.scan.get("submits", []))


def scope_gone(scope: Scope) -> bool:
    try:
        return bool(scope.frame.evaluate(js.SCOPE_HIDDEN, scope.index))
    except Exception:
        return True


def scope_visible_text(scope: Scope) -> str:
    try:
        return scope.frame.evaluate(js.SCOPE_TEXT, scope.index) or ""
    except Exception:
        return ""


def submit_and_confirm(page: Page, scope: Scope, s: Settings, report: Report, run_dir: Path) -> str:
    before_url = page.url
    before_text = all_frame_texts(page)
    baseline_success = h.success_windows(before_text)
    baseline_error = h.error_windows(before_text)
    baseline_scope_text = scope_visible_text(scope)
    baseline_scope_success = h.success_windows(baseline_scope_text)
    baseline_scope_error = h.error_windows(baseline_scope_text)
    responses: list[tuple[str, int]] = []

    def on_response(resp) -> None:
        try:
            if resp.request.method == "POST":
                responses.append((resp.url, resp.status))
        except Exception:
            pass

    page.on("response", on_response)
    try:
        button = choose_submit(scope)
        if button is None and not _bare_form(scope):
            report.submit_text = "(no submit control)"
            report.stage("submit", False, page.url, "no submit control we would click; nothing was sent")
            return "no_submit_button"
        try:
            if button is not None:
                report.submit_text = button["text"]
                scope.frame.locator(f'[data-di-submit="{button["idx"]}"]').first.click(timeout=5000)
            else:
                report.submit_text = "(no button; requestSubmit)"
                scope.frame.evaluate(js.SUBMIT_FALLBACK, scope.index)
        except Exception as exc:
            report.error_text = f"submit click failed: {type(exc).__name__}"

        started = time.monotonic()
        new_success: set[str] = set()
        new_error: set[str] = set()
        url_confirmed = False
        captcha = False
        # Keep watching until a confirmation appears with no error, or the time limit passes. A captcha or an
        # error seen early does not end the wait, because a slow confirmation can still arrive.
        while True:
            page.wait_for_timeout(500)
            texts = all_frame_texts(page)
            scope_text = scope_visible_text(scope)
            new_success = (h.success_windows(texts) - baseline_success) | (
                h.success_windows(scope_text) - baseline_scope_success
            )
            new_error = (h.error_windows(texts) - baseline_error) | (
                h.error_windows(scope_text) - baseline_scope_error
            )
            url_confirmed = h.url_signals_confirmation(before_url, page.url)
            captcha = captcha_visible(page)
            elapsed = time.monotonic() - started
            if (new_success or url_confirmed) and not new_error:
                break
            if elapsed > s.confirm_seconds:
                break

        texts = all_frame_texts(page)
        status = h.last_post_status(responses)
        form_gone = scope_gone(scope)
        outcome = h.classify_outcome(
            new_success=bool(new_success),
            url_confirmed=url_confirmed,
            new_error=bool(new_error),
            captcha_visible=captcha,
            post_status=status,
            form_gone=form_gone,
        )
        if new_success:
            # Report the new claim that triggered confirmation, not an earlier
            # matching phrase elsewhere on the page.
            report.confirmation = sorted(new_success)[0]
        elif url_confirmed:
            report.confirmation = page.url
        if new_error:
            report.error_text = h.first_snippet(texts, h.ERROR_RE)
        report.stage("submit", outcome == "confirmed", page.url,
                     f"outcome {outcome}; POST status {status}; form closed {form_gone}")
        report.screenshots.append(shot(page, run_dir, "after_submit"))
        return outcome
    finally:
        page.remove_listener("response", on_response)


# ------------------------------------------------------------------- driver

def _form_location(page: Page, scope: Scope) -> str:
    if scope.frame.parent_frame is not None:
        return "iframe"
    return "dialog" if scope.scan.get("in_dialog") else "page"


def _drive(
    page: Page,
    homepage: str,
    s: Settings,
    report: Report,
    budget: Budget,
    run_dir: Path,
    dry_run_guard: dict | None = None,
) -> None:
    ok, detail = load(page, homepage, s.page_timeout_ms)
    if not ok:
        report.stage("load_homepage", False, homepage, detail)
        report.outcome = "load_failed"
        return
    base = page.url
    report.stage("load_homepage", True, base, detail)
    close_overlays(page)

    location_links = h.dealer_location_links(safe_eval(page, js.LINKS) or [], base)
    inventory = find_new_inventory(page, base, s, budget, report)
    if inventory is None:
        # A dealer group can present a landing page whose individual storefronts
        # have their own domains. Only follow an explicit location selector.
        for location in location_links:
            budget.check()
            ok, detail = load(page, location, s.page_timeout_ms)
            if not ok or not h.same_site(page.url, location):
                report.stage("open_dealer_location", False, location, detail if not ok else "redirect left location site")
                continue
            base = page.url
            report.stage("open_dealer_location", True, base, "followed group location link")
            close_overlays(page)
            inventory = find_new_inventory(page, base, s, budget, report)
            if inventory:
                break
    if inventory is None:
        report.outcome = "no_new_inventory_page"
        report.screenshots.append(shot(page, run_dir, "no_inventory"))
        return
    report.inventory_url = inventory

    vehicle = find_vehicle_detail(page, base, inventory, s, budget, report)
    if vehicle is None:
        report.outcome = "no_vehicle_detail_page"
        report.screenshots.append(shot(page, run_dir, "no_vehicle"))
        return
    report.vehicle_url = vehicle

    scope = open_inquiry_form(page, base, s, budget, report)
    if scope is None:
        report.outcome = "no_inquiry_form"
        report.screenshots.append(shot(page, run_dir, "no_form"))
        return
    report.form_location = _form_location(page, scope)
    if s.dry_run and dry_run_guard is not None:
        # Let dealer and embedded-widget scripts initialize during navigation.
        # Once the form is open, block writes while test values are filled.
        dry_run_guard["armed"] = True

    accept_marketing_consent = s.accept_marketing_consent and not s.dry_run
    fill_form(scope, s.contact, report, accept_marketing_consent=accept_marketing_consent)
    # Refresh controls after filling: dynamic widgets commonly enable Submit
    # or replace their form markup once required fields have values.
    scope = best_form(page) or scope
    report.screenshots.append(shot(page, run_dir, "form_filled"))
    guard_reason = submission_guard_reason(
        scope,
        report,
        accept_marketing_consent=accept_marketing_consent,
    )
    if guard_reason is not None:
        report.outcome = "consent_required"
        report.error = f"Submission skipped because {guard_reason}."
        report.stage(
            "submit",
            False,
            page.url,
            f"skipped: {guard_reason}",
        )
        return
    if s.dry_run:
        report.outcome = "dry_run_ready"
        return

    budget.check()
    report.outcome = submit_and_confirm(page, scope, s, report, run_dir)


def _slug(url: str) -> str:
    host = re.sub(r"^https?://", "", url).split("/")[0]
    return re.sub(r"[^A-Za-z0-9]+", "-", host).strip("-").lower()[:60] or "site"


def run_site(homepage: str, settings: Settings) -> Report:
    """Run the full flow for one homepage. Returns a Report and writes report.json beside the screenshots."""
    report = Report(homepage=homepage, dry_run=settings.dry_run)
    run_dir = settings.out_dir / f"{_slug(homepage)}-{time.strftime('%Y%m%d-%H%M%S')}"
    run_dir.mkdir(parents=True, exist_ok=True)
    report.run_dir = str(run_dir)
    budget = Budget(settings.budget_seconds)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=settings.headless)
        try:
            context = browser.new_context(
                viewport={"width": 1366, "height": 900}, locale="en-US",
                service_workers="block" if settings.dry_run else "allow",
            )
            blocked_writes = []
            dry_run_guard = {"armed": False}
            if settings.dry_run:
                # Allow page/widget initialization, then block writes once the
                # vehicle inquiry form is open and the tool starts filling it.
                # Service workers cannot bypass this context-wide routing.
                def guard_dry_run(route):
                    method = route.request.method.upper()
                    if dry_run_guard["armed"] and method not in {"GET", "HEAD", "OPTIONS"}:
                        blocked_writes.append(method)
                        route.abort("blockedbyclient")
                    else:
                        route.continue_()

                context.route("**/*", guard_dry_run)
            page = context.new_page()
            page.set_default_timeout(settings.page_timeout_ms)
            try:
                _drive(page, homepage, settings, report, budget, run_dir, dry_run_guard)
            except Blocked as blocked:
                report.outcome = blocked.outcome
                report.error = blocked.detail
                report.stage("site_access_blocked", False, page.url, blocked.detail or blocked.outcome)
                report.screenshots.append(shot(page, run_dir, "blocked"))
            except BudgetExceeded:
                report.outcome = "timeout"
            except Exception as exc:
                report.outcome = "error"
                first_line = (str(exc).splitlines() or [""])[0]
                report.error = f"{type(exc).__name__}: {first_line[:300]}"
            finally:
                if settings.dry_run:
                    report.stage(
                        "dry_run_network_guard",
                        True,
                        "",
                        f"blocked {len(blocked_writes)} non-read HTTP request(s) after inquiry form discovery; service workers disabled",
                    )
                context.close()
        finally:
            browser.close()

    report.finish()
    (run_dir / "report.json").write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    return report
