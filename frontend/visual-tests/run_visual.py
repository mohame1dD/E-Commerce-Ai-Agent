"""Browser visual tests with Playwright (Chromium).

Opens the running app (frontend at BASE_URL, API behind it), visits every major customer and admin page at 7 viewport sizes,
saves full-page screenshots and runs automated layout checks in the page:
  * horizontal page overflow                * elements extending beyond the viewport (outside scroll containers)
  * clipped text in overflow-hidden boxes   * overlapping text elements (collisions)
  * controls without an accessible name     * chat messages hidden under the message input
Usage (backend + `npm run preview` running, database seeded, `python -m scripts.make_ui_fixture` run):
    python visual-tests/run_visual.py [--only home,shop] [--sizes 390x844]
Writes screenshots to visual-tests/screenshots/ and a JSON + Markdown report to visual-tests/report.*
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://localhost:5173")
API = BASE + "/api"
OUT = Path(__file__).parent / "screenshots"
SIZES = [(1920, 1080), (1366, 768), (1280, 800), (1024, 768), (768, 1024), (390, 844), (360, 800)]
PASSWORD = "NovaShip#2026"

CHECKS_JS = r"""
() => {
  const vw = document.documentElement.clientWidth;
  const issues = [];
  const desc = (el) => {
    const t = (el.innerText || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 60);
    return `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''}${t ? ' "' + t + '"' : ''}`;
  };
  const visible = (el) => { const s = getComputedStyle(el); const r = el.getBoundingClientRect();
    return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0 && r.width > 0 && r.height > 0; };
  const inScroller = (el) => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p); if (['auto', 'scroll', 'hidden', 'clip'].includes(s.overflowX)) return true; } return false; };
  const srOnly = (el) => { for (let p = el; p; p = p.parentElement) if (p.classList && p.classList.contains('sr-only')) return true; return false; };

  if (document.documentElement.scrollWidth > vw + 1) issues.push({type: 'horizontal_overflow', detail: `page is ${document.documentElement.scrollWidth}px wide in a ${vw}px viewport`});

  // Visible part of an element after clipping by scrolling/overflow ancestors (content scrolled out of view is not "on screen").
  const clipRect = (el) => { let r = el.getBoundingClientRect(); let x1 = r.left, y1 = r.top, x2 = r.right, y2 = r.bottom;
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.overflowY !== 'visible' || s.overflowX !== 'visible') { const q = p.getBoundingClientRect();
        x1 = Math.max(x1, q.left); y1 = Math.max(y1, q.top); x2 = Math.min(x2, q.right); y2 = Math.min(y2, q.bottom); } }
    return {left: x1, top: y1, right: x2, bottom: y2, width: Math.max(0, x2 - x1), height: Math.max(0, y2 - y1)}; };
  const hiddenFromAT = (el) => !!el.closest('[aria-hidden="true"]');
  const modal = document.querySelector('[aria-modal="true"]');
  const root = modal || document.body;   // with a modal open, only the modal is in front of the user
  const all = Array.from(root.querySelectorAll('*')).filter((el) => visible(el) && !srOnly(el));
  for (const el of all) {
    const r = el.getBoundingClientRect();
    if ((r.right > vw + 1 || r.left < -1) && !inScroller(el) && getComputedStyle(el).position !== 'fixed')
      issues.push({type: 'beyond_viewport', detail: desc(el) + ` spans ${Math.round(r.left)}..${Math.round(r.right)}`});
    const s = getComputedStyle(el);
    const clamped = el.className && typeof el.className === 'string' && /(truncate|line-clamp)/.test(el.className);
    if (!clamped && ['hidden', 'clip'].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 2 && el.innerText && el.innerText.trim()
        && !['IMG', 'SVG', 'svg'].includes(el.tagName) && s.textOverflow !== 'ellipsis' && el.clientWidth > 0)
      issues.push({type: 'clipped_text', detail: desc(el) + ` content ${el.scrollWidth}px in ${el.clientWidth}px`});
  }
  // squeezed text: a box so narrow its words get broken letter by letter
  for (const el of all) {
    const own = Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent.trim()).join(' ');
    const longest = own.split(/\s+/).reduce((m, w) => Math.max(m, w.length), 0);
    const r = el.getBoundingClientRect();
    const lineH = parseFloat(getComputedStyle(el).lineHeight) || 18;
    if (longest >= 5 && r.width > 0 && r.width < 34 && el.closest('table, nav, header, .card')
        && (el.scrollWidth > el.clientWidth + 1 || r.height > lineH * 1.6))
      issues.push({type: 'squeezed_text', detail: desc(el) + ` only ${Math.round(r.width)}px wide`});
    if (longest >= 5 && !el.closest('pre, code, .wrap-anywhere, .md')) {
      // count the rendered lines of the element's own text: more lines than words means words were split
      for (const n of Array.from(el.childNodes).filter((n) => n.nodeType === 3 && n.textContent.trim() && !/[-/_.@]/.test(n.textContent))) {
        const range = document.createRange(); range.selectNodeContents(n);
        const tops = new Set(Array.from(range.getClientRects()).filter((q) => q.width > 0).map((q) => Math.round(q.top)));
        const words = n.textContent.trim().split(/\s+/).length;
        if (tops.size > words) { issues.push({type: 'word_broken', detail: desc(el) + ` ${words} word(s) on ${tops.size} lines`}); break; }
      }
    }
  }
  // text collisions: leaf elements with their own text
  const leaves = all.filter((el) => Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim()))
    .map((el) => ({el, r: clipRect(el)})).filter(({r}) => r.width > 0 && r.height > 0).slice(0, 900);
  for (let i = 0; i < leaves.length; i++) for (let j = i + 1; j < leaves.length; j++) {
    const a = leaves[i], b = leaves[j];
    if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
    const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
    const h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
    if (w > 3 && h > 3 && w * h > 0.15 * Math.min(a.r.width * a.r.height, b.r.width * b.r.height))
      issues.push({type: 'text_overlap', detail: `${desc(a.el)} overlaps ${desc(b.el)}`});
  }
  for (const el of all.filter((e) => e.matches('button, a[href], input:not([type=hidden]), select, textarea, [role=button]') && !hiddenFromAT(e))) {
    const alt = Array.from(el.querySelectorAll('img[alt]')).map((i) => i.alt).join(' ');
    const name = (el.getAttribute('aria-label') || el.innerText || alt || el.getAttribute('title') || el.getAttribute('placeholder') || '').trim()
      || (el.id && document.querySelector(`label[for="${el.id}"]`)) || el.closest('label');
    if (!name) issues.push({type: 'unnamed_control', detail: desc(el) + ' ' + el.outerHTML.slice(0, 80)});
  }
  const input = document.querySelector('form textarea[id^="chat-input"]');
  if (input) {
    const form = input.closest('form').getBoundingClientRect();
    const scroller = document.querySelector('[aria-live="polite"]');
    if (scroller) { const sr = scroller.getBoundingClientRect(); if (sr.bottom > form.top + 1) issues.push({type: 'messages_under_input', detail: `scroller bottom ${sr.bottom} > input top ${form.top}`}); }
  }
  const seen = new Set();
  return issues.filter((x) => { const k = x.type + x.detail; if (seen.has(k)) return false; seen.add(k); return true; });
}
"""


def token(email):
    req = urllib.request.Request(API + "/auth/login", data=json.dumps({"email": email, "password": PASSWORD}).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req).read())["token"]


def first_order():
    t = token("lea@demo.novaship.io")
    req = urllib.request.Request(API + "/orders", headers={"Authorization": "Bearer " + t})
    return json.loads(urllib.request.urlopen(req).read())[0]["order_number"]


def latest_conv(t):
    req = urllib.request.Request(API + "/chat/conversations", headers={"Authorization": "Bearer " + t})
    rows = json.loads(urllib.request.urlopen(req).read())
    fx = [c for c in rows if c["title"] == "UI stress test fixture"]
    return (fx or rows or [{"id": None}])[0]["id"]


def pages():
    order = first_order()
    cust = [("home", "/", None), ("shop", "/shop", None), ("shop_filtered", "/shop?category=shoes&sort=price_asc", None),
            ("product", "/product/4", None), ("login", "/login", None), ("cart", "/cart", "lea"), ("checkout", "/checkout", "lea"),
            ("orders", "/orders", "lea"), ("order_detail", f"/orders/{order}", "lea"), ("support", "/support", "lea"),
            ("profile", "/profile", "lea"), ("notifications", "/notifications", "lea"), ("assistant_stress", "/assistant", "lea"),
            ("chat_panel", "/shop#chat", "lea"), ("home_arabic_rtl", "/", "lea-ar"), ("assistant_arabic_rtl", "/assistant", "lea-ar"),
            ("not_found", "/no-such-page", None)]
    admin = [("admin_overview", "/admin"), ("admin_products", "/admin/products"), ("admin_inventory", "/admin/inventory"),
             ("admin_customers", "/admin/customers"), ("admin_orders", "/admin/orders"), ("admin_order", f"/admin/orders/{order}"),
             ("admin_shipments", "/admin/shipments"), ("admin_slots", "/admin/slots"), ("admin_kb", "/admin/kb"),
             ("admin_agent", "/admin/agent"), ("admin_inbox", "/admin/inbox"), ("admin_ticket", "/admin/inbox/TCK-DEMO01"),
             ("admin_monitoring", "/admin/monitoring"), ("admin_audit", "/admin/audit")]
    return cust + [(n, p, "admin") for n, p in admin]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--sizes", default="")
    args = ap.parse_args()
    sizes = [tuple(map(int, s.split("x"))) for s in args.sizes.split(",") if s] or SIZES
    only = set(filter(None, args.only.split(",")))
    OUT.mkdir(parents=True, exist_ok=True)
    tokens = {"lea": token("lea@demo.novaship.io"), "admin": token("admin@novaship.io")}
    conv = latest_conv(tokens["lea"])
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, path, who in pages():
            if only and name not in only:
                continue
            for w, h in sizes:
                ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
                init = {"ns_lang": "ar" if who == "lea-ar" else "en"}
                if who:
                    init["ns_token"] = tokens["admin" if who == "admin" else "lea"]
                if conv:
                    init["ns_conv"] = str(conv)
                ctx.add_init_script("(() => {" + "".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)});" for k, v in init.items()) + "})()")
                page = ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(BASE + path.split("#")[0], wait_until="networkidle")
                if path.endswith("#chat"):
                    page.get_by_role("button", name="Ask Nova").last.click()
                    page.wait_for_timeout(1500)
                if "assistant" in name or path.endswith("#chat"):
                    page.wait_for_timeout(1200)
                    page.evaluate("() => { const s = document.querySelector('[aria-live=polite]'); if (s) s.scrollTop = s.scrollHeight; }")
                    page.wait_for_timeout(500)
                page.wait_for_timeout(400)
                issues = page.evaluate(CHECKS_JS)
                shot = OUT / f"{name}_{w}x{h}.png"
                page.screenshot(path=str(shot), full_page=not ("assistant" in name or path.endswith("#chat")))
                report.append({"page": name, "size": f"{w}x{h}", "issues": issues, "js_errors": errors, "screenshot": shot.name})
                flag = "OK " if not issues and not errors else "!! "
                print(f"{flag}{name:24} {w}x{h:<5} issues={len(issues)} js_errors={len(errors)}")
                for i in issues[:6]:
                    print(f"      {i['type']}: {i['detail'][:150]}")
                ctx.close()
        browser.close()
    (Path(__file__).parent / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    bad = [r for r in report if r["issues"] or r["js_errors"]]
    print(f"\n{len(report) - len(bad)}/{len(report)} page-size combinations clean")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
