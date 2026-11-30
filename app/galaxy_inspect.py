"""READ-ONLY inspector for the Galaxy online booking website (Phase B).

Purpose: build an evidence-based map of the real booking page (buttons, fields, time
slots, loading states) so the real adapter uses observed selectors, never guessed ones.

Safety rules enforced in code:
- Only the approved booking origin may be loaded as a page; popups and navigation to
  any other site are blocked. Every host the page contacts is recorded for review.
- It NEVER types into any field (no names, phone numbers or other customer data).
- It refuses to click anything whose visible text/label looks like a final action
  (book, confirm, submit, reserve, pay ... in English, Spanish and Vietnamese).
- Steps are given by a human operator in a JSON file; nothing comes from callers.
- Output stays in a private local folder (data/ is git-ignored).

Usage (owner permission required first):
  python -m app.galaxy_inspect --url https://booking.example.com/salon \
      [--steps steps.json] [--headed] [--out data/galaxy_inspection]

steps.json example (each step is applied, then the page is captured again):
  [{"click_text": "Manicure"}, {"click_role": "button", "name": "Gigi"}, {"wait_ms": 1500}]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]

# Words that indicate a final/committing action. Clicking these is refused.
FORBIDDEN = re.compile(
    r"\b(book|booking now|book now|confirm|submit|reserve|schedule it|complete|finish|pay|checkout|"
    r"place order|request appointment|send request|"
    r"reservar|confirmar|enviar|agendar|pagar|"
    r"đặt|đặt lịch|xác nhận|gửi|thanh toán|hoàn tất)\b",
    re.IGNORECASE,
)

# JS run in every frame: describe interactive / slot-like elements without reading field values.
DESCRIBE_JS = r"""
() => {
  const pick = el => {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    const data = {};
    for (const a of el.attributes) if (a.name.startsWith('data-') || a.name.startsWith('aria-')) data[a.name] = a.value.slice(0, 80);
    const label = (el.labels && el.labels[0] && el.labels[0].innerText) || '';
    return {
      tag: el.tagName.toLowerCase(),
      role: el.getAttribute('role') || '',
      id: el.id || '',
      name_attr: el.getAttribute('name') || '',
      type: el.getAttribute('type') || '',
      text: (el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().replace(/\s+/g, ' ').slice(0, 100),
      label: label.trim().slice(0, 80),
      classes: (typeof el.className === 'string' ? el.className : '').slice(0, 120),
      disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
      visible: r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none',
      attrs: data,
      options: el.tagName === 'SELECT' ? [...el.options].map(o => ({value: o.value, text: o.text.trim().slice(0, 80), disabled: o.disabled})) : undefined,
    };
  };
  const sel = 'a,button,input,select,textarea,[role=button],[role=option],[role=radio],[role=checkbox],[role=tab],[role=gridcell],[role=listbox],[onclick],[tabindex]:not([tabindex="-1"])';
  return [...document.querySelectorAll(sel)].slice(0, 600).map(pick);
}
"""


def origin(url: str) -> str:
    u = urlsplit(url)
    if u.username or u.password or not u.netloc:
        return ""
    return f"{u.scheme}://{u.netloc}"


class Inspector:
    def __init__(self, url: str, out: Path, headed: bool = False, executable: str = "", allow_local: bool = False,
                 timezone: str = "America/New_York", allow_once: tuple[str, ...] = ()):
        self.timezone = timezone
        # Owner-approved paths that may pass EXACTLY ONCE in this run (e.g. validate-booking test).
        self.allow_once_remaining = {p: 1 for p in allow_once}
        self.once_results: list[dict] = []
        # Non-GET requests observed to be read-only/telemetry on the real site (2026-11-30).
        # Anything else is BLOCKED during inspection.
        self.allowed_write_paths = {"/trace-logs/enqueue", "/booking/get-time-slots"}
        u = urlsplit(url)
        if u.scheme != "https" and not (allow_local and u.hostname in ("127.0.0.1", "localhost")):
            raise ValueError("Only HTTPS booking URLs are allowed")
        self.url, self.origin = url, origin(url)
        self.out, self.headed, self.executable = out, headed, executable
        self.hosts: dict[str, int] = {}
        self.blocked: list[str] = []
        self.captures: list[dict] = []
        self.refused: list[str] = []
        self.responses: dict[str, dict[str, int]] = {}   # host -> {status: count}
        self.failed: dict[str, int] = {}                 # host -> failed request count
        self.writes: list[dict] = []                     # non-GET requests (possible side effects)

    async def _route(self, route):
        req = route.request
        host = urlsplit(req.url).netloc
        self.hosts[host] = self.hosts.get(host, 0) + 1
        if req.method not in ("GET", "HEAD", "OPTIONS"):
            # Record method + path only (no body: it could contain personal data).
            path = urlsplit(req.url).path
            allowed = path in self.allowed_write_paths
            if not allowed and self.allow_once_remaining.get(path, 0) > 0:
                self.allow_once_remaining[path] -= 1
                allowed = True
            self.writes.append({"method": req.method, "host": host, "path": path,
                                "during": len(self.captures), "blocked": not allowed})
            if not allowed:
                # Unknown data-changing request: block it. Could be a hold or a booking.
                await route.abort()
                return
        # Block top-level / frame navigations to other sites. Sub-resources are allowed but recorded.
        if req.is_navigation_request() and origin(req.url) != self.origin:
            self.blocked.append(host)
            await route.abort()
        else:
            await route.continue_()

    async def capture(self, page, label: str) -> dict:
        idx = len(self.captures)
        frames = []
        for f in page.frames:
            try:
                elements = await f.evaluate(DESCRIBE_JS)
            except Exception as e:  # frame detached / cross-origin restrictions
                elements = [{"error": type(e).__name__}]
            frames.append({"url_origin": origin(f.url), "path": urlsplit(f.url).path, "elements": elements})
        try:
            aria = await page.locator("body").aria_snapshot()
        except Exception:
            aria = ""
        shot = self.out / f"{idx:02d}_{re.sub(r'[^a-z0-9]+', '_', label.lower())[:40]}.png"
        await page.screenshot(path=str(shot), full_page=True)
        c = {"index": idx, "label": label, "title": await page.title(), "url_path": urlsplit(page.url).path,
             "main_origin_ok": origin(page.url) == self.origin, "frames": frames, "aria_snapshot": aria,
             "screenshot": shot.name}
        self.captures.append(c)
        return c

    async def _target(self, page, step: dict):
        if "click_text" in step:
            return page.get_by_text(step["click_text"], exact=step.get("exact", True)).nth(int(step.get("nth", 0))), step["click_text"]
        if "click_role" in step:
            return page.get_by_role(step["click_role"], name=step["name"], exact=step.get("exact", True)).first, step["name"]
        if "click_selector" in step:
            return page.locator(step["click_selector"]).first, step["click_selector"]
        raise ValueError(f"Unsupported step: {sorted(step)}")

    ALLOWED_KEYS = {"click_text", "click_role", "click_selector", "name", "exact", "wait_ms", "dump_html", "nth"}

    @classmethod
    def validate_steps(cls, steps: list[dict]) -> None:
        """Reject unsafe or unknown steps BEFORE a browser is opened."""
        for i, step in enumerate(steps):
            if not isinstance(step, dict):
                raise ValueError(f"Step {i} must be an object")
            if set(step) & {"fill", "type", "press", "fill_text", "input"}:
                raise ValueError("Typing is never allowed in read-only inspection")
            if set(step) - cls.ALLOWED_KEYS:
                raise ValueError(f"Step {i} has unsupported keys: {sorted(set(step) - cls.ALLOWED_KEYS)}")

    async def apply(self, page, step: dict) -> None:
        self.validate_steps([step])
        if "wait_ms" in step:
            await page.wait_for_timeout(min(int(step["wait_ms"]), 15000))
            return
        if "dump_html" in step:
            # Structure only: values of form fields are removed before saving.
            html = await page.locator(step["dump_html"]).first.evaluate(
                "el => { const c = el.cloneNode(true);"
                " c.querySelectorAll('input,textarea').forEach(i => { i.removeAttribute('value'); i.textContent=''; });"
                " c.querySelectorAll('script,style,svg').forEach(x => x.replaceWith(document.createComment(x.tagName)));"
                " return c.outerHTML; }")
            name = f"dom_{len(self.captures):02d}.html"
            (self.out / name).write_text(html[:300000])
            self.dumps = getattr(self, "dumps", []) + [name]
            return
        loc, described = await self._target(page, step)
        visible_text = ""
        try:
            visible_text = (await loc.inner_text(timeout=3000)) or ""
        except Exception:
            pass
        aria = (await loc.get_attribute("aria-label", timeout=3000)) or ""
        for candidate in (described, visible_text, aria):
            if FORBIDDEN.search(candidate or ""):
                self.refused.append(candidate.strip()[:80])
                raise PermissionError(f"Refusing to click a possible final action: {candidate.strip()[:60]!r}")
        await loc.click(timeout=8000)
        await page.wait_for_load_state("networkidle", timeout=15000)
        if origin(page.url) != self.origin:
            raise RuntimeError("Page left the approved booking site; stopping")

    async def run(self, steps: list[dict]) -> dict:
        self.validate_steps(steps)
        self.out.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as pw:
            kw = {"headless": not self.headed}
            if self.executable:
                kw["executable_path"] = self.executable
            proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
            if proxy and not urlsplit(self.url).hostname in ("127.0.0.1", "localhost"):
                kw["proxy"] = {"server": proxy}
            browser = await pw.chromium.launch(**kw)
            try:
                ctx = await browser.new_context(service_workers="block", accept_downloads=False,
                                                viewport={"width": 1280, "height": 900},
                                                timezone_id=self.timezone, locale="en-US")
                await ctx.route("**/*", self._route)
                page = await ctx.new_page()

                def _resp(r):
                    h = urlsplit(r.url).netloc
                    d = self.responses.setdefault(h, {})
                    d[str(r.status)] = d.get(str(r.status), 0) + 1

                def _fail(r):
                    h = urlsplit(r.url).netloc
                    self.failed[h] = self.failed.get(h, 0) + 1

                page.on("response", _resp)

                async def _once_resp(r):
                    if urlsplit(r.url).path in self.allow_once_remaining and r.request.method != "GET":
                        try:
                            body = (await r.text())[:3000]
                        except Exception:
                            body = ""
                        # Defensive redaction (no customer data is ever typed, but be safe).
                        body = re.sub(r"\+?\d[\d\s().-]{8,}\d", "[number]", body)
                        body = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", body)
                        self.once_results.append({"path": urlsplit(r.url).path, "status": r.status, "body": body})

                page.on("response", lambda r: asyncio.ensure_future(_once_resp(r)))
                page.on("requestfailed", _fail)
                page.on("popup", lambda p: asyncio.ensure_future(p.close()))
                page.set_default_timeout(10000)
                await page.goto(self.url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_load_state("networkidle", timeout=20000)
                if origin(page.url) != self.origin:
                    raise RuntimeError("Booking URL redirected to a different site; stopping")
                await self.capture(page, "start")
                for i, step in enumerate(steps):
                    try:
                        await self.apply(page, step)
                        await self.capture(page, f"after_step_{i}")
                    except PermissionError as e:
                        self.captures.append({"index": len(self.captures), "label": f"step_{i}_refused", "error": str(e)})
                        break
                    except Exception as e:  # stop safely, but keep evidence of where it failed
                        msg = f"{type(e).__name__}: {str(e)[:2000]}"
                        if "left the approved booking site" in msg:
                            raise
                        try:
                            await self.capture(page, f"step_{i}_failed")
                            self.captures[-1]["error"] = msg
                        except Exception:
                            self.captures.append({"index": len(self.captures), "label": f"step_{i}_failed", "error": msg})
                        break
            finally:
                await browser.close()
        report = {"inspected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "booking_origin": self.origin, "hosts_contacted": self.hosts,
                  "blocked_navigations": self.blocked,
                  "response_statuses": self.responses, "failed_requests": self.failed,
                  "non_get_requests": self.writes,
                  "allowed_once_results": self.once_results, "refused_clicks": self.refused,
                  "captures": self.captures}
        (self.out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
        return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True)
    ap.add_argument("--steps", help="JSON file with operator-defined read-only steps")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--out", default=None)
    ap.add_argument("--allow-once", action="append", default=[],
                    help="OWNER-APPROVED request path allowed exactly once (e.g. /online-appt/validate-booking)")
    a = ap.parse_args()
    out = Path(a.out) if a.out else ROOT / "data" / "galaxy_inspection" / datetime.now().strftime("%Y%m%d_%H%M%S")
    steps = json.loads(Path(a.steps).read_text()) if a.steps else []
    r = asyncio.run(Inspector(a.url, out, a.headed, os.getenv("BROWSER_EXECUTABLE", ""), allow_once=tuple(a.allow_once)).run(steps))
    print(f"Saved {len(r['captures'])} captures to {out}")
    print("Hosts contacted:", ", ".join(sorted(r["hosts_contacted"])))
    if r["refused_clicks"]:
        print("Refused (possible final actions):", r["refused_clicks"])


if __name__ == "__main__":
    main()
