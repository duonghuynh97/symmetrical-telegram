# Project status

_Last updated: 2026-11-30 (evening)_

## Where we are
**Phase 2 (Galaxy read-only) well under way.** Owner approved the booking link and read-only inspection on 2026-11-30.

The owner's starter project (v0.1) is the base. It was imported unchanged (first commit), then extended.

| Area | Status | Tested how |
|---|---|---|
| Simulated booking (draft → read-back → confirm) | Working | Simulated |
| Duplicate protection (HMAC fingerprint, single-use token, unknown blocks retries) | Working | Simulated |
| Two calls racing for the same slot | Working | Simulated |
| Business hours, holiday closures, early-close days | **New**, working | Simulated |
| Webhook signature check + timestamp tolerance + call de-duplication | Working | Simulated |
| Caller "yes" turn gate (separate transcript allow-list, EN/ES/VI) | Working | Simulated |
| Generic Playwright booking adapter | Works on a local fake site only | Local fixture (real Chromium) |
| Read-only Galaxy inspector (`app/galaxy_inspect.py`), blocks unknown data-changing requests | Working | Local fixture + used on real site |
| **Real Galaxy availability reader** (`app/galaxy.py`, `app/galaxy_probe.py`) | **Working, read-only** | **Live, read-only** (34 checks) + local replica tests |
| Galaxy map (`docs/GALAXY_UI_MAP.md`), real menu (`config/galaxy_menu_magicnails.json`, 91 services) | Done for steps 1–2 | Live, read-only |
| Galaxy step 3 mapped; `validate-booking` = conflict check (1 approved test, no visible hold) | Done | Live, owner-approved |
| **Automatic booking via public form** | **Blocked: Google CAPTCHA on step 3** (must not be bypassed) | — |
| **Booking REQUEST mode** (`BOOKING_BACKEND=galaxy_request`): live Galaxy times → read-back → caller "yes" → live re-check → request for staff | **Working** (owner decision 2026-11-30) | Simulated (14 tests) + live read-only end-to-end (request saved only to a temp DB) |
| "No preference" search across every qualified technician + nearest alternatives (`find_openings`) | Working | Simulated + live read-only |
| Staff commands: `python -m app.admin requests` / `resolve-request` / `accuracy` | Working (dashboard later) | Simulated |
| Real Magic Nails config `config/salons.magicnails.json` (91 services from Galaxy, 66 AI-bookable, all 6 technicians do all services, hours Mon–Sat 10–8 / Sun 11–5) | **Verified by owner** | Loads with request mode |
| Speed: shared browser + 6 parallel checks + read-back reuse | 6 technicians in 6.3–7.0 s; read-back instant; final re-check 5.0 s | Live, read-only |
| Staff comparison with POS calendar (≥20 required) | **Sheet ready** (`data/pos_comparison.csv`), awaiting staff | — |
| OpenAI Realtime voice over SIP | Code **checked against current official docs** (2026-11-30): endpoints, events, model gpt-realtime-2.1, voice marin, gpt-transcribe + keywords/languages, noise reduction. **Never connected** | Not tested live |
| Phone number / carrier | Not chosen | — |
| **Staff/owner dashboard** (`/dashboard`): secure login, booking requests (Entered / Not booked + reason), callbacks, uncertain bookings (owner), **emergency pause switch** (instant, no restart), accuracy %, audit log | **Working (MVP)** | Simulated API tests (9) + browser screenshot with sample data |
| Alerts on dashboard: Galaxy failures, uncertain bookings, AI failures, spending alert/limit | Working | Simulated |
| Call log (time, length, outcome, cost; no audio/transcripts; caller number only as keyed hash) | Working | Simulated full call through real sideband handler |
| Daily spending alert + hard limit (declines new calls so carrier fails over to staff) | Working | Simulated |
| **Phone notifications for staff** (free Web Push, owner's choice): new requests, callbacks, problems; no customer data in the notice | Working | Real encryption delivered to a local fake push service + decrypted (simulated); not yet on a real phone (needs HTTPS server) |
| Multi-salon in one app | Not built (starter = one salon per instance) | — |
| SMS | Not built (optional, later) | — |
| Cloud deployment | Dockerfile only, not built/tested | — |

Test totals: **77 passed, 0 failed** (`python -m pytest -q`), all simulated or local fixture. None touch Galaxy, OpenAI or a carrier.
The starter's browser test, previously blocked by browser policy on the original machine, now **passes** here.

## Key findings (Galaxy, 2026-11-30)
- Online booking = 3-step wizard (Service → Time → Information); no login/CAPTCHA on steps 1–2.
- Real per-technician schedules; booked times appear as **gaps**. Checks take 5–7 s.
- **Galaxy lists every technician for every service**: qualifications must come from the owner and be enforced by us.
- **"Any Technician" showed a full day on Christmas while every technician showed none → never used.**
- Step 2→3 "Continue" calls `/online-appt/validate-booking`: a conflict check (owner-approved single test; slot still offered after).
- **Step 3 has a Google "I'm not a robot" CAPTCHA before Submit → the robot cannot book through the public form.**

## Blockers (owner action needed)
1. ~~Staff comparison~~ Owner waived the 20 manual comparisons (2026-11-30). Replaced by built-in tracking: staff mark each
   request "entered" or "declined: slot_taken" → `python -m app.admin accuracy`. Since staff enter every request into POS,
   any wrong time is caught before a customer is confirmed.
2. **Booking path: decided:** request mode. Owner says Galaxy support won't be able to help, so direct booking needs another
   legitimate route: owner confirmed staff only use the Galaxy app (no web login), so request mode is the path. The CAPTCHA is never bypassed. Staff confirm no hold exists in POS for Lily, Thu 2027-01-14 10:30.
3. **Confirmed vs. request:** do online bookings land in POS as confirmed appointments or as requests?
4. ~~Technician qualifications~~ Owner: every technician does every service. Opening hours confirmed by owner (Mon–Sat 10:00–20:00, Sun 11:00–17:00); config verified.
   Staff POS check for the validate-booking test: nothing was created (owner, 2026-11-30).
5. GitHub push blocked: owner must connect GitHub / install the Claude GitHub App.
6. Phone: current carrier is **Verizon** (check conditional forwarding: no-answer / after-hours). Owner said **not yet** to the
   test number + OpenAI account (2026-11-30); continue without real calls until approved.

## Gap list vs. the owner's full requirements (planned work)
- Multi-salon support in one deployment with location-separated data and access control
- Owner dashboard: overview, call history, appointment activity, callbacks, services/technicians editor, AI settings,
  reception mode (after-hours / overflow / full AI), **runtime emergency switch** (today: requires a restart)
- "Any technician" search across qualified technicians, plus nearest alternatives to a preferred time
- Call log with privacy-conscious summaries, usage and cost tracking, spending alerts and limits
- Staff alerts for callbacks, unknown bookings, Galaxy/browser failures, AI failures
- Transfer-loop protection and offline fallback routing (mostly carrier configuration plus documentation)
- Data retention/deletion job; backups
- Documentation set: README, SETUP, ARCHITECTURE, GALAXY_INTEGRATION, DEPLOYMENT, OWNER_GUIDE,
  TROUBLESHOOTING, SECURITY, TESTING (some content already in `docs/DEPLOYMENT.md` and `CLAUDE_CODE_HANDOFF.md`)

## Roadmap
1. Foundation: baseline ✅, hours/holidays ✅, inspector ✅, multi-salon, dashboard API, alerts, kill switch, any-tech search
2. Galaxy read-only: inspect real site ✅ → `docs/GALAXY_UI_MAP.md` ✅ → read-only reader ✅ → plug reader into booking service → **20+ comparisons with staff**
3. One owner-approved real test booking → verify in Galaxy POS → duplicate/conflict tests → approved cleanup
4. Voice: verify current OpenAI docs, connect Realtime, test EN/ES/VI, interruptions, corrections
5. Phone: compare carriers and prices → owner approval → separate test number → transfers, concurrency, outages
6. Dashboard UI: secure login, salon switcher, settings, activity, controls
7. Deployment: Docker, HTTPS, backups, monitoring, rollback
8. Magic Nails supervised pilot (after-hours or unanswered-call forwarding)
9. V Nails Boutique with its own verified Galaxy integration

## Change log
- 2026-11-30: Imported starter v0.1. Baseline 11/11 tests pass (incl. browser fixture). Added holiday/closed-day
  rules (+6 tests), read-only Galaxy inspector (+5 tests), CLAUDE.md, this file. Widened `websockets` to `<18`.
- 2026-11-30 (later): Owner approved link + read-only inspection. New cloud environment allows only Galaxy + OpenAI docs hosts.
  Mapped steps 1–2 of the real site, built read-only reader + probe CLI, 34 live read-only checks, saved real menu,
  inspector now blocks unknown data-changing requests (+1 test), local replica tests for the reader (+10). 33/33 pass.
- 2026-11-30 (late): Owner chose Option A. One validate-booking request allowed (Lily, 2027-01-14 10:30): conflict check, no visible hold. Step 3 mapped: phone/first/last/email + Google CAPTCHA + Submit → automatic booking via public form blocked. Reader now blocks unknown writes too (+1 test); inspector allow-once (+1 test).
- 2026-11-30 (night): Owner chose "requests now + ask Galaxy". Built GalaxyRequestBackend (live read + request), soft holds for
  pending requests, find_openings across qualified technicians, admin request commands, AI instructions for "requested" (+14 tests, 49 pass).
  Live end-to-end read-only: find_openings 6 techs 13.0 s (over 10 s target → optimize: browser reuse / higher parallelism), prepare 5.6 s, confirm 5.7 s.
- 2026-11-30 (night, later): Owner: no POS hold from validate test; skip manual comparisons; all techs do all services; Galaxy support
  not an option. Built real Magic Nails config from Galaxy menu, ai_bookable rule, staff accuracy tracking, shared browser +
  6 parallel checks + read-back reuse (live: 6 techs 6.3–7.0 s). +4 tests → 53 pass.
- 2026-11-30 (late night): GitHub connected; all commits pushed. Owner confirmed hours; config verified. No Galaxy web portal (app only).
  Note: Galaxy's last online start is ~5:45 PM though the salon closes at 8 PM. The AI only offers Galaxy's times.
- 2026-11-30: Verified OpenAI Realtime SIP docs (developers.openai.com, .md pages via curl). Starter's call flow matches.
  Added transcription keywords/languages, near-field noise reduction, broader clear-yes check (EN/ES/VI), find_openings in
  prompt. Verified prices → docs/COSTS.md + tools/cost_model.py. Phone (Twilio/Telnyx) ~\$7/month at 20 calls/day.
- 2026-11-30: Dashboard MVP (FastAPI + vanilla JS, mobile-first), users with scrypt hashes (`python -m app.admin create-user`),
  signed SameSite=Strict cookies, CSRF header, login rate limit, CSP. Emergency pause stored in DB (staff pause, owner resumes). +9 tests → 64.
  Next: call log + usage/cost tracking, staff alerts (push/SMS/email) for new requests, call routing modes, deployment.
- 2026-11-30: Usage → cost (verified usage fields + prices), call log, alerts, daily spending alert/hard limit, dashboard
  "today" stats + Calls tab + alert banner. Simulated end-to-end phone call tests through the real handler (+6) → 70 pass.
- 2026-11-30: Owner chose free phone notifications; Verizon is the current carrier; test phone line "not yet".
  Built Web Push (VAPID keys in DB, endpoint allowlist, PWA manifest + service worker, Turn on / Send test button).
  +7 tests → 77 pass. Real-phone check needs the HTTPS deployment.
