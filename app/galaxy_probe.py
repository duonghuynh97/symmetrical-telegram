"""Operator CLI for READ-ONLY Galaxy checks (never books, never types customer data).

  python -m app.galaxy_probe menu
  python -m app.galaxy_probe techs "Gel Manicure"
  python -m app.galaxy_probe avail "Gel Manicure" "Lily" 2026-12-05
  python -m app.galaxy_probe matrix --services "Gel Manicure" --techs "Lily,KIM" --dates 2026-12-01,2026-12-05

Results are appended to data/galaxy_checks.jsonl for later comparison with the POS calendar.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

from app.galaxy import GalaxyReader, GalaxySite

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "https://booking.galaxyaccess.us/magicnails"


def reader(url: str) -> GalaxyReader:
    return GalaxyReader(GalaxySite(url), executable=os.getenv("BROWSER_EXECUTABLE", ""),
                        proxy=os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or "", reuse_browser=True)


def log(entry: dict) -> None:
    p = ROOT / "data" / "galaxy_checks.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write(json.dumps({"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}) + "\n")


def write_compare_sheet() -> None:
    """Latest result per (service, technician, date) as a CSV that staff compare with the POS calendar."""
    import csv
    src = ROOT / "data" / "galaxy_checks.jsonl"
    latest: dict = {}
    for line in src.read_text().splitlines():
        r = json.loads(line)
        if r["status"] in ("ok", "no_times", "date_unavailable"):
            latest[(r["date"], r["technician"], r["service"])] = r
    out = ROOT / "data" / "pos_comparison.csv"
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "technician", "service", "checked_at_utc", "online_result", "first_time", "last_time",
                    "gaps (no online times)", "POS agrees? (Y/N)", "staff notes"])
        for (d, t, s_), r in sorted(latest.items()):
            if t == "Any Technician":
                continue
            ts = r["times"]
            mins = [int(x[:2]) * 60 + int(x[3:]) for x in ts]
            gaps = "; ".join(f"{a // 60:02}:{a % 60:02}-{b // 60:02}:{b % 60:02}" for a, b in zip(mins, mins[1:]) if b - a > 15)
            w.writerow([d, t, s_, r["checked_at"], r["status"], ts[0] if ts else "", ts[-1] if ts else "", gaps, "", ""])
    print(f"Wrote {out} ({len(latest)} rows)")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=DEFAULT_URL)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("menu")
    t = sub.add_parser("techs"); t.add_argument("service")
    a = sub.add_parser("avail"); a.add_argument("service"); a.add_argument("tech"); a.add_argument("date")
    m = sub.add_parser("matrix"); m.add_argument("--services", required=True); m.add_argument("--techs", required=True)
    m.add_argument("--dates", required=True); m.add_argument("--parallel", type=int, default=2)
    sub.add_parser("compare-sheet", help="write data/pos_comparison.csv from logged checks for staff review")
    args = ap.parse_args()
    if args.cmd == "compare-sheet":
        write_compare_sheet()
        return
    r = reader(args.url)

    if args.cmd == "menu":
        async with r.page() as page:
            print(json.dumps(await r.read_menu(page), indent=1))
    elif args.cmd == "techs":
        async with r.page() as page:
            await r.choose_service(page, args.service)
            print(json.dumps(await r.list_technicians(page)))
    elif args.cmd == "avail":
        res = await r.available(args.service, args.tech, date.fromisoformat(args.date))
        log(asdict(res)); print(json.dumps(asdict(res), indent=1))
    else:
        sem = asyncio.Semaphore(args.parallel)
        jobs = [(s, t, d) for s in args.services.split(",") for t in args.techs.split(",") for d in args.dates.split(",")]

        async def one(s, t, d):
            async with sem:
                res = await r.available(s.strip(), t.strip(), date.fromisoformat(d.strip()))
                log(asdict(res))
                print(f"{res.service:<20} {res.technician:<14} {res.date} {res.status:<16} {res.elapsed_ms:>6}ms "
                      f"{len(res.times):>3} times {res.times[:3]}..{res.times[-2:] if res.times else ''} {res.message[:80]}", flush=True)
                return res
        await asyncio.gather(*(one(*j) for j in jobs))
    await r.close()


if __name__ == "__main__":
    asyncio.run(main())
