"""READ-ONLY Galaxy (xPOS Salon) online-booking reader.

Built from the real Magic Nails booking site inspected on 2026-11-30 (see docs/GALAXY_UI_MAP.md).
This module can only READ available times. It has no booking/submit capability and never
types into the page. Booking will be a separate, owner-approved module (Phase 3).

Observed workflow (step 1 "Service" -> step 2 "Time" -> step 3 "Information"):
  1. Click textbox "Service" -> dialog "Select Service": category list items, service rows
     `.box-item-click` containing `<span>{Service name}</span>` and "{N} mins | ${price}".
  2. Click textbox "Technician" -> dialog "Select Technician": cards `.box-item-click-employee`
     with `<span>{Name}</span>`, first card "Any Technician".
  3. Click button "Next Step" -> time grid `.box-time-booking` with "Morning"/"Afternoon" headers,
     each time is `.MuiGrid-item > span` with text like "10:15 AM". The page fetches times with its
     own request to `/booking/get-time-slots` (we only WATCH it as a loading signal).
  4. Date: click textbox "EEEE, DD MMMM YYYY" -> calendar dialog; day buttons are
     `button[role=gridcell][data-timestamp=<epoch ms of local midnight>]`; "Next month" button.
"""
from __future__ import annotations

import asyncio
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from playwright.async_api import async_playwright

TIME_12H = re.compile(r"^(0?[1-9]|1[0-2]):([0-5]\d)\s*([AP]M)$", re.IGNORECASE)


def to_24h(label: str) -> str:
    m = TIME_12H.match(label.strip())
    if not m:
        raise ValueError(f"Unrecognized time label: {label!r}")
    h, mnt, ap = int(m.group(1)), m.group(2), m.group(3).upper()
    if ap == "AM":
        h = 0 if h == 12 else h
    else:
        h = 12 if h == 12 else h + 12
    return f"{h:02d}:{mnt}"


def origin(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}" if u.netloc and not (u.username or u.password) else ""


class GalaxyError(RuntimeError):
    """Technical failure: page did not behave as mapped. Never means 'no availability'."""


@dataclass
class AvailabilityResult:
    status: str                      # ok | no_times | date_unavailable | not_found | error
    service: str
    technician: str
    date: str
    times: list[str] = field(default_factory=list)
    message: str = ""
    elapsed_ms: int = 0
    evidence: dict = field(default_factory=dict)


@dataclass
class GalaxySite:
    url: str                                   # e.g. https://booking.galaxyaccess.us/magicnails
    allowed_hosts: tuple[str, ...] = ("booking.galaxyaccess.us", "galaxybooking.azurewebsites.net")
    timezone: str = "America/New_York"


class GalaxyReader:
    def __init__(self, site: GalaxySite, executable: str = "", proxy: str = "", headless: bool = True,
                 _local_fixture: bool = False, reuse_browser: bool = False):
        self.reuse_browser = reuse_browser   # keep one Chromium running (server/CLI); call close() when done
        u = urlsplit(site.url)
        if _local_fixture:  # tests only: a local replica of the Galaxy page structure
            if u.hostname not in ("127.0.0.1", "localhost"):
                raise ValueError("Fixtures must be local")
        elif u.scheme != "https" or u.hostname not in site.allowed_hosts:
            raise ValueError("Booking URL must be HTTPS on an allowed Galaxy host")
        self.site, self.executable, self.proxy, self.headless = site, executable, proxy, headless
        self.tz = ZoneInfo(site.timezone)
        # Data-changing requests the page may send while READING (observed 2026-11-30). Everything else is blocked,
        # so the reader can never create, hold or change anything in Galaxy even if the page tried to.
        self.allowed_write_paths = {"/trace-logs/enqueue", "/booking/get-time-slots"}
        self.allow_once: dict[str, int] = {}
        self.write_log: list[dict] = []

    # ---------- browser session ----------
    # ---------- browser session ----------
    async def _browser(self):
        """One shared Chromium per event loop; each check still gets its own fresh, isolated context."""
        loop = asyncio.get_running_loop()
        if getattr(self, "_loop", None) is not loop:
            self._loop, self._launch_lock, self._br, self._pw = loop, asyncio.Lock(), None, None
        async with self._launch_lock:
            if self._br is None or not self._br.is_connected():
                kw: dict = {"headless": self.headless}
                if self.executable:
                    kw["executable_path"] = self.executable
                if self.proxy:
                    kw["proxy"] = {"server": self.proxy}
                self._pw = await async_playwright().start()
                self._br = await self._pw.chromium.launch(**kw)
        return self._br

    async def close(self):
        br, pw = getattr(self, "_br", None), getattr(self, "_pw", None)
        self._br = None
        try:
            if br:
                await br.close()
        finally:
            if pw:
                await pw.stop()

    @asynccontextmanager
    async def page(self):
        if self.reuse_browser:
            browser = await self._browser()
        else:
            kw: dict = {"headless": self.headless}
            if self.executable:
                kw["executable_path"] = self.executable
            if self.proxy:
                kw["proxy"] = {"server": self.proxy}
            own_pw = await async_playwright().start()
            browser = await own_pw.chromium.launch(**kw)
        try:
            async with self._session(browser) as page:
                yield page
        finally:
            if not self.reuse_browser:
                await browser.close()
                await own_pw.stop()

    @asynccontextmanager
    async def _session(self, browser):
        ctx = await browser.new_context(service_workers="block", accept_downloads=False,
                                        timezone_id=self.site.timezone, locale="en-US",
                                        viewport={"width": 1280, "height": 900})
        try:
            async def route(r):
                req = r.request
                host = urlsplit(req.url).hostname or ""
                # Only approved Galaxy hosts; skip images/fonts/media for speed.
                if host not in self.site.allowed_hosts or req.resource_type in ("image", "media", "font"):
                    await r.abort()
                    return
                if req.method not in ("GET", "HEAD", "OPTIONS"):
                    path = urlsplit(req.url).path
                    ok = path in self.allowed_write_paths
                    if not ok and self.allow_once.get(path, 0) > 0:
                        self.allow_once[path] -= 1
                        ok = True
                    self.write_log.append({"method": req.method, "path": path, "blocked": not ok})
                    if not ok:
                        await r.abort()
                        return
                await r.continue_()

            await ctx.route("**/*", route)
            page = await ctx.new_page()
            page.on("popup", lambda p: asyncio.ensure_future(p.close()))
            page.set_default_timeout(10000)
            await page.goto(self.site.url, wait_until="domcontentloaded", timeout=30000)
            await page.get_by_role("textbox", name="Service").wait_for(state="visible", timeout=20000)
            self._check_origin(page)
            yield page
        finally:
            await ctx.close()   # cookies/storage never shared between checks

    def _check_origin(self, page):
        if origin(page.url) != origin(self.site.url):
            raise GalaxyError("Page left the approved booking site")

    # ---------- steps ----------
    async def list_categories(self, page) -> list[str]:
        await page.get_by_role("textbox", name="Service").click()
        dlg = page.get_by_role("dialog")
        await dlg.get_by_text("Select Service").wait_for()
        items = dlg.get_by_role("listitem")
        await items.first.wait_for()
        return [t.strip() for t in await items.all_inner_texts() if t.strip()]

    async def read_menu(self, page) -> list[dict]:
        """All services shown on the booking site: category, name, minutes, price."""
        cats = await self.list_categories(page)
        out = []
        for cat in cats:
            await page.get_by_role("dialog").get_by_role("listitem").filter(has_text=re.compile(rf"^\s*{re.escape(cat)}\s*$")).click()
            await page.wait_for_timeout(600)
            for row in await page.locator(".box-item-click:visible").all():
                spans = [s.strip() for s in await row.locator("span").all_inner_texts()]
                txt = " ".join(spans)
                m = re.match(r"^(.*?)\s+(\d+)\s*mins\s*\|\s*\$([\d,.]+)$", txt)
                if not m:
                    raise GalaxyError(f"Unrecognized service row format: {txt[:80]!r}")
                out.append({"category": cat, "name": m.group(1).strip(), "minutes": int(m.group(2)),
                            "price": float(m.group(3).replace(",", ""))})
        await page.keyboard.press("Escape")
        return out

    async def choose_service(self, page, service: str) -> None:
        await page.get_by_role("textbox", name="Service").click()
        dlg = page.get_by_role("dialog")
        await dlg.get_by_text("Select Service").wait_for()
        row = page.locator(".box-item-click:visible").filter(has=page.get_by_text(service, exact=True))
        # The service may live in any category: open categories until it is visible.
        if await row.count() == 0:
            await dlg.get_by_role("listitem").first.wait_for()
            for cat in [t.strip() for t in await dlg.get_by_role("listitem").all_inner_texts()]:
                await dlg.get_by_role("listitem").filter(has_text=re.compile(rf"^\s*{re.escape(cat)}\s*$")).click()
                try:  # wait for THIS category's rows to render, then look for the service
                    await page.locator(".box-item-click:visible").first.wait_for(timeout=5000)
                    await row.first.wait_for(timeout=1200)
                    break
                except Exception:
                    continue
        n = await row.count()
        if n != 1:
            raise LookupError(f"Service {service!r} found {n} times on the booking site")
        await row.click()
        await page.wait_for_timeout(500)
        val = await page.get_by_role("textbox", name="Service").input_value()
        if not val.startswith(service):
            raise GalaxyError(f"Service field shows {val!r}, expected {service!r}")

    async def list_technicians(self, page) -> list[str]:
        await page.get_by_role("textbox", name="Technician").click()
        await page.get_by_role("dialog").get_by_text("Select Technician").wait_for()
        cards = page.locator(".box-item-click-employee:visible")
        await cards.first.wait_for()
        return [t.strip() for t in await cards.all_inner_texts()]

    async def choose_technician(self, page, tech: str) -> None:
        names = await self.list_technicians(page)
        if names.count(tech) != 1:
            await page.keyboard.press("Escape")
            raise LookupError(f"Technician {tech!r} is not offered for this service (shown: {names})")
        card = page.locator(".box-item-click-employee:visible").filter(has=page.get_by_text(tech, exact=True))
        await card.click()
        await page.wait_for_timeout(500)
        val = await page.get_by_role("textbox", name="Technician").input_value()
        if tech != "Any Technician" and tech not in val:
            raise GalaxyError(f"Technician field shows {val!r}, expected {tech!r}")

    async def choose_date(self, page, day: date) -> bool:
        """Pick a date in the calendar. Returns False when Galaxy disables that date."""
        ts = int(datetime(day.year, day.month, day.day, tzinfo=self.tz).timestamp() * 1000)
        await page.get_by_role("textbox", name="EEEE, DD MMMM YYYY").first.click()
        dlg = page.get_by_role("dialog")
        await dlg.get_by_role("grid").wait_for()
        cell = dlg.locator(f'button[role="gridcell"][data-timestamp="{ts}"]')
        for _ in range(4):
            if await cell.count():
                break
            nxt = dlg.get_by_role("button", name="Next month")
            if await nxt.is_disabled():
                break
            await nxt.click()
            await page.wait_for_timeout(400)
        if await cell.count() != 1:
            await page.keyboard.press("Escape")
            return False
        if await cell.is_disabled():
            await page.keyboard.press("Escape")
            return False
        await cell.click()
        return True

    async def read_times(self, page) -> tuple[list[str], dict]:
        grid = page.locator(".box-time-booking")
        items = grid.locator(".MuiGrid-item")
        labels, classes = [], set()
        for it in await items.all():
            if not await it.is_visible():
                continue
            span = it.locator("span")
            labels.append((await span.inner_text()).strip())
            classes.add((await it.get_attribute("class") or "") + "|" + (await span.get_attribute("class") or "")
                        + "|" + (await it.get_attribute("aria-disabled") or ""))
        times = [to_24h(x) for x in labels]
        if len(set(times)) != len(times):
            raise GalaxyError("Duplicate time labels on page")
        return sorted(times), {"slot_style_variants": sorted(classes)}

    # ---------- public API ----------
    async def available(self, service: str, technician: str, day: date) -> AvailabilityResult:
        t0 = time.monotonic()
        res = AvailabilityResult("error", service, technician, day.isoformat())
        try:
            async with self.page() as page:
                await self.choose_service(page, service)
                await self.choose_technician(page, technician)
                async with page.expect_response(lambda r: r.url.endswith("/booking/get-time-slots"), timeout=20000):
                    await page.get_by_role("button", name="Next Step").click()
                await page.get_by_text("Booking Details").wait_for()
                today = datetime.now(self.tz).date()
                shown = await page.get_by_role("textbox", name="EEEE, DD MMMM YYYY").first.input_value()
                if shown != day.strftime("%a, %d %b %Y"):
                    try:
                        async with page.expect_response(lambda r: r.url.endswith("/booking/get-time-slots"), timeout=20000):
                            ok = await self.choose_date(page, day)
                            if not ok:
                                raise _DateUnavailable()
                    except _DateUnavailable:
                        res.status, res.message = "date_unavailable", "Galaxy does not allow online booking on this date"
                        return res
                await page.wait_for_timeout(700)  # let React render the fresh slot list
                shown = await page.get_by_role("textbox", name="EEEE, DD MMMM YYYY").first.input_value()
                if shown != day.strftime("%a, %d %b %Y"):
                    raise GalaxyError(f"Date field shows {shown!r}, expected {day}")
                details = await page.locator(".card-detail-service").inner_text()
                if service not in details or (technician != "Any Technician" and technician not in details):
                    raise GalaxyError("Booking details do not match the requested service/technician")
                self._check_origin(page)
                times, ev = await self.read_times(page)
                res.evidence = ev | {"today": today.isoformat()}
                if len(ev["slot_style_variants"]) > 1:
                    # Different slot styles = some may be unavailable; not mapped yet -> do not guess.
                    raise GalaxyError(f"Unmapped slot styles: {ev['slot_style_variants']}")
                res.times = times
                res.status = "ok" if times else "no_times"
        except LookupError as e:
            res.status, res.message = "not_found", str(e)
        except Exception as e:
            res.status, res.message = "error", f"{type(e).__name__}: {str(e).splitlines()[0][:300]}"
        finally:
            res.elapsed_ms = int((time.monotonic() - t0) * 1000)
        return res


class _DateUnavailable(Exception):
    pass
