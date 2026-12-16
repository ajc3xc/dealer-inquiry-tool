"""Small JavaScript snippets run inside the page.

Each snippet returns plain JSON. Snippets that mark elements write a
data-di-* attribute, so Python can address the same element again with a
Playwright locator. The indices are only valid until the next scan of the
same document, so always use the most recent result.
"""

# Every link on the page, including links in hidden menus. Hidden menu links are
# still in the DOM, and the tool navigates to hrefs rather than clicking menus.
LINKS = r"""
() => {
  const out = [];
  const seen = new Set();
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim().slice(0, 160);
  const push = (href, text, source) => {
    if (!href) return;
    const key = href + '\u0001' + source;
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ href: href, text: clean(text), source: source });
  };
  document.querySelectorAll('a[href]').forEach((a) => {
    push(a.href, a.innerText || a.getAttribute('aria-label') || a.title || a.textContent, 'a');
  });
  document.querySelectorAll('[data-href],[data-url],[data-link],[data-vdp],[data-vdp-url],[data-detail-url]').forEach((el) => {
    const raw = el.getAttribute('data-href') || el.getAttribute('data-url') || el.getAttribute('data-link') ||
                el.getAttribute('data-vdp') || el.getAttribute('data-vdp-url') || el.getAttribute('data-detail-url');
    if (!raw) return;
    try { push(new URL(raw, location.href).href, el.innerText || el.textContent, 'data'); } catch (e) {}
  });
  document.querySelectorAll('[onclick]').forEach((el) => {
    const m = (el.getAttribute('onclick') || '').match(/['"](\/[^'"\s]+|https?:\/\/[^'"\s]+)['"]/);
    if (!m) return;
    try { push(new URL(m[1], location.href).href, el.innerText || el.textContent, 'onclick'); } catch (e) {}
  });
  return out;
}
"""

# Vehicle URLs declared in schema.org JSON-LD (Vehicle, Car, Product, ItemList).
JSON_LD_URLS = r"""
() => {
  const urls = [];
  const types = /^(Vehicle|Car|Product|IndividualProduct|ListItem)$/;
  const walk = (node) => {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) { node.forEach(walk); return; }
    const t = node['@type'];
    const list = Array.isArray(t) ? t : [t];
    if (list.some((x) => typeof x === 'string' && types.test(x)) && typeof node.url === 'string') urls.push(node.url);
    if (typeof node.item === 'string') urls.push(node.item);
    Object.values(node).forEach(walk);
  };
  document.querySelectorAll('script[type="application/ld+json"]').forEach((s) => {
    try { walk(JSON.parse(s.textContent)); } catch (e) {}
  });
  const out = [];
  urls.forEach((u) => { try { out.push(new URL(u, location.href).href); } catch (e) {} });
  return out;
}
"""

# Clickable elements in a document or frame. Marks each with data-di-trigger.
TRIGGERS = r"""
() => {
  const deepQuery = (root, selector) => {
    const found = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      found.push(...node.querySelectorAll(selector));
      for (const host of node.querySelectorAll('*')) {
        if (host.shadowRoot) visit(host.shadowRoot);
      }
      if (node.shadowRoot) visit(node.shadowRoot);
    };
    visit(root);
    return found;
  };
  deepQuery(document, '[data-di-trigger]').forEach((e) => e.removeAttribute('data-di-trigger'));
  const out = [];
  const fieldCache = new WeakMap();
  const hasEditableField = (parent) => {
    if (fieldCache.has(parent)) return fieldCache.get(parent);
    let found = false;
    for (const f of deepQuery(parent, 'input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=reset]):not([type=search]), textarea, select')) {
      const b = f.getBoundingClientRect();
      const hint = [f.name, f.id, f.placeholder, f.getAttribute('aria-label'), f.closest('label')?.innerText].join(' ');
      if (b.width > 0 && b.height > 0 && !f.disabled && !f.readOnly && !/search/i.test(hint)) {
        found = true;
        break;
      }
    }
    fieldCache.set(parent, found);
    return found;
  };
  // Every current inquiry and vehicle-detail ranking rule contains one of
  // these terms. Avoid expensive proximity queries for unrelated page links.
  const rankedTerm = /price|pric|quote|info|availability|email|request|ask|interested|inquir|enquir|contact|message|touch|test drive|speak|unlock|view|details/i;
  let i = 0;
  deepQuery(document, 'a, button, input[type="button"], input[type="submit"], [role="button"], [onclick]').forEach((el) => {
    // Impel labels its two floating launchers identically ("chat-entry").
    // Its explicit SMS action is a vehicle inquiry entry point even though
    // the icon button has no useful visible text.
    const smsTextEntry = el.tagName === 'BUTTON' && el.getAttribute('data-chat-entry') === 'sms';
    const text = smsTextEntry ? 'text-entry' : ((el.getAttribute('aria-label') || el.innerText || el.value || el.title || '') + '').replace(/\s+/g, ' ').trim();
    if (!text || text.length > 80) return;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    const visible = r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
    el.setAttribute('data-di-trigger', String(i));
    const in_nav = !!el.closest('header, nav, footer, [role="navigation"], [role="banner"], [role="contentinfo"]');
    const in_form = !!el.closest('form') || !!el.form;
    const explicit_submit = (el.getAttribute('type') || '').toLowerCase() === 'submit';
    let near_fields = false;
    if (visible && !in_nav && !in_form && !explicit_submit && text.length <= 60 && rankedTerm.test(text)) {
      for (let p = el.parentElement, n = 0; p && p !== document.body && n < 5; p = p.parentElement, n++) {
        if (hasEditableField(p)) { near_fields = true; break; }
      }
    }
    out.push({ idx: i, text: text, visible: visible, tag: el.tagName.toLowerCase(), href: el.tagName === 'A' ? el.href : '', in_nav: in_nav, in_form: in_form, explicit_submit: explicit_submit, near_fields: near_fields });
    i++;
  });
  return out;
}
"""

# Forms and form-like containers in one document. Marks each scope with
# data-di-scope, each control with data-di-field, and each button with data-di-submit.
SCAN_SCOPES = r"""
(maxScopes) => {
  const deepQuery = (root, selector) => {
    const found = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      found.push(...node.querySelectorAll(selector));
      for (const host of node.querySelectorAll('*')) {
        if (host.shadowRoot) visit(host.shadowRoot);
      }
      if (node.shadowRoot) visit(node.shadowRoot);
    };
    visit(root);
    return found;
  };
  const isVisible = (e) => {
    const r = e.getBoundingClientRect();
    const st = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none' &&
           r.right > -1000 && r.bottom > -1000;
  };
  ['data-di-scope', 'data-di-field', 'data-di-submit'].forEach((name) => {
    deepQuery(document, '[' + name + ']').forEach((e) => e.removeAttribute(name));
  });
  const dialogSel = '[role="dialog"], [aria-modal="true"], .modal, [class*="modal"]';
  const scopes = [];
  const add = (el, kind) => {
    if (!el || el.hasAttribute('data-di-scope') || scopes.length >= maxScopes) return;
    el.setAttribute('data-di-scope', String(scopes.length));
    scopes.push({ el: el, kind: kind });
  };
  deepQuery(document, 'form').forEach((f) => add(f, 'form'));
  deepQuery(document, 'input, textarea').forEach((inp) => {
    if (inp.closest('form')) return;
    const t = (inp.type || '').toLowerCase();
    if (t === 'hidden' || t === 'password' || t === 'checkbox' || t === 'radio') return;
    const hint = (inp.name || '') + ' ' + (inp.id || '') + ' ' + (inp.placeholder || '') + ' ' + t + ' ' + (inp.getAttribute('aria-label') || '');
    if (!/mail|phone|tel|name|message|comment|question/i.test(hint)) return;
    let c = inp;
    for (let up = 0; up < 10 && c.parentElement && c.parentElement !== document.body; up++) {
      c = c.parentElement;
      const n = deepQuery(c, 'input:not([type=hidden]), select, textarea').length;
      // A field group alone may omit the action button in a sibling container.
      if (n >= 2 && n <= 15 && deepQuery(c, 'button, input[type=submit], [role=button]').length) break;
    }
    add(c, 'container');
  });

  let fieldIdx = 0;
  let submitIdx = 0;
  const labelText = (inp) => {
    const root = inp.getRootNode();
    if (inp.id) {
      const l = root.querySelector('label[for="' + CSS.escape(inp.id) + '"]');
      if (l && l.innerText.trim()) return l.innerText.trim().slice(0, 120);
    }
    const wrap = inp.closest('label');
    if (wrap && wrap.innerText.trim()) return wrap.innerText.trim().slice(0, 120);
    const lb = inp.getAttribute('aria-labelledby');
    if (lb) {
      const t = root.getElementById ? root.getElementById(lb) : root.querySelector('#' + CSS.escape(lb));
      if (t && t.innerText.trim()) return t.innerText.trim().slice(0, 120);
    }
    let prev = inp.previousElementSibling;
    for (let k = 0; prev && k < 2; k++, prev = prev.previousElementSibling) {
      const t = (prev.innerText || '').trim();
      if (t) return t.slice(0, 120);
    }
    const parent = inp.parentElement;
    if (parent) {
      const t = (parent.innerText || '').trim().split('\n')[0];
      if (t) return t.slice(0, 120);
    }
    return '';
  };

  return scopes.map((s, si) => {
    const el = s.el;
    const fields = [];
    deepQuery(el, 'input, select, textarea').forEach((inp) => {
      if (inp.hasAttribute('data-di-field')) return;
      const r = inp.getBoundingClientRect();
      const offscreen = r.right < -200 || r.bottom < -200 || r.left > window.innerWidth + 2000;
      const tag = inp.tagName.toLowerCase();
      const f = {
        idx: fieldIdx,
        tag: tag,
        type: (inp.type || '').toLowerCase(),
        name: inp.name || '',
        id: inp.id || '',
        placeholder: inp.placeholder || '',
        aria_label: inp.getAttribute('aria-label') || '',
        autocomplete: inp.getAttribute('autocomplete') || '',
        label: labelText(inp),
        required: !!inp.required || inp.getAttribute('aria-required') === 'true',
        visible: isVisible(inp) && !offscreen && !inp.disabled && !inp.readOnly,
        value: inp.value || '',
        checked: !!inp.checked,
        in_dialog: !!inp.closest(dialogSel)
      };
      if (tag === 'select') {
        f.options = Array.from(inp.options).map((o) => ({ value: o.value, text: (o.text || '').trim(), disabled: o.disabled }));
      }
      inp.setAttribute('data-di-field', String(fieldIdx));
      fields.push(f);
      fieldIdx++;
    });
    const submits = [];
    // Some embedded chat widgets put their visible Submit button beside the
    // form in the same dialog. Include those dialog controls with this form,
    // but do not borrow a control that belongs to a different form.
    const submitRoot = s.kind === 'form' ? (el.closest(dialogSel) || el) : el;
    deepQuery(submitRoot, 'button, input[type="submit"], input[type="button"], [role="button"]').forEach((b) => {
      const ownerForm = b.form || b.closest('form');
      if (s.kind === 'form' && ownerForm && ownerForm !== el) return;
      if (b.hasAttribute('data-di-submit')) return;
      const text = ((b.innerText || b.value || b.getAttribute('aria-label') || '') + '').replace(/\s+/g, ' ').trim().slice(0, 80);
      b.setAttribute('data-di-submit', String(submitIdx));
      submits.push({ idx: submitIdx, text: text, type: (b.type || '').toLowerCase(), visible: isVisible(b), disabled: !!b.disabled });
      submitIdx++;
    });
    return {
      scope: si,
      kind: s.kind,
      in_dialog: !!el.closest(dialogSel),
      action: el.getAttribute('action') || '',
      method: (el.getAttribute('method') || 'get').toLowerCase(),
      text: (el.innerText || '').slice(0, 600),
      visible: isVisible(el),
      fields: fields,
      submits: submits
    };
  });
}
"""

# Is the scope element hidden or gone? Used after submit to see whether the form closed.
SCOPE_HIDDEN = r"""
(i) => {
  const deepQuery = (root, selector) => {
    const found = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      found.push(...node.querySelectorAll(selector));
      for (const host of node.querySelectorAll('*')) {
        if (host.shadowRoot) visit(host.shadowRoot);
      }
      if (node.shadowRoot) visit(node.shadowRoot);
    };
    visit(root);
    return found;
  };
  const el = deepQuery(document, '[data-di-scope="' + i + '"]')[0];
  if (!el) return true;
  const r = el.getBoundingClientRect();
  const st = getComputedStyle(el);
  return !(r.width > 0 && r.height > 0 && st.display !== 'none' && st.visibility !== 'hidden');
}
"""

# Text inside a form can change to a confirmation while its container remains
# visible. Read it separately so an identical phrase elsewhere on the page does
# not hide that change from the submission classifier.
SCOPE_TEXT = r"""
(i) => {
  const deepQuery = (root, selector) => {
    const found = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      found.push(...node.querySelectorAll(selector));
      for (const host of node.querySelectorAll('*')) {
        if (host.shadowRoot) visit(host.shadowRoot);
      }
      if (node.shadowRoot) visit(node.shadowRoot);
    };
    visit(root);
    return found;
  };
  const el = deepQuery(document, '[data-di-scope="' + i + '"]')[0];
  return el ? (el.innerText || '') : '';
}
"""

# Fallback submit for a real <form> that has no visible button at all: requestSubmit validates the form first.
# A container (a div with inputs, not a form) is never submitted this way, because the first button in it
# may be a Share, Subscribe or Apply control.
SUBMIT_FALLBACK = r"""
(i) => {
  const deepQuery = (root, selector) => {
    const found = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      found.push(...node.querySelectorAll(selector));
      for (const host of node.querySelectorAll('*')) {
        if (host.shadowRoot) visit(host.shadowRoot);
      }
      if (node.shadowRoot) visit(node.shadowRoot);
    };
    visit(root);
    return found;
  };
  const el = deepQuery(document, '[data-di-scope="' + i + '"]')[0];
  if (!el || el.tagName !== 'FORM') return false;
  if (el.requestSubmit) el.requestSubmit(); else el.submit();
  return true;
}
"""

# Visible captcha challenges in the main document: visible iframes from captcha
# vendors that are not the small v3 badge, and visible captcha widgets.
CAPTCHA = r"""
() => {
  const out = [];
  document.querySelectorAll('iframe').forEach((f) => {
    const src = f.getAttribute('src') || '';
    const r = f.getBoundingClientRect();
    const st = getComputedStyle(f);
    const badge = !!f.closest('.grecaptcha-badge, [class*="badge"]');
    const visible = r.width >= 150 && r.height >= 40 && st.display !== 'none' && st.visibility !== 'hidden';
    if (/recaptcha|hcaptcha|turnstile|captcha|arkose|funcaptcha|geetest/i.test(src) && visible && !badge) {
      out.push(src.slice(0, 160));
    }
  });
  document.querySelectorAll('.g-recaptcha, .h-captcha, .cf-turnstile').forEach((w) => {
    const r = w.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) out.push('widget');
  });
  return out;
}
"""

VISIBLE_TEXT = r"""
() => (document.body ? document.body.innerText : '')
"""

HEADING = r"""
() => {
  const h = document.querySelector('h1');
  return h ? h.innerText : '';
}
"""
