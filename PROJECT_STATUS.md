# Project status

_Last updated: 2026-11-30_

## Where we are
**Phase 1 (foundation) in progress, Phase 2 (Galaxy) waiting on the owner.**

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
| Read-only Galaxy inspector (`app/galaxy_inspect.py`) | **New**, working | Local fixture (real Chromium) |
| Real Galaxy integration | **Not started**: needs URL and permission | — |
| OpenAI Realtime voice over SIP | Code exists, **never connected** | Not tested live |
| Phone number / carrier | Not chosen | — |
| Owner dashboard | Not built | — |
| Staff notifications / alerts | Not built (CLI only) | — |
| Multi-salon in one app | Not built (starter = one salon per instance) | — |
| SMS | Not built (optional, later) | — |
| Cloud deployment | Dockerfile only, not built/tested | — |

Test totals: **22 passed, 0 failed** (`python -m pytest -q`), all simulated or local fixture. None touch Galaxy, OpenAI or a carrier.
The starter's browser test, previously blocked by browser policy on the original machine, now **passes** here.

## Blockers (owner action needed)
1. **Galaxy booking link + permission.** The starter lists `https://booking.galaxyaccess.us/magicnails` as a candidate (unverified).
   Need: (a) the correct Magic Nails link, (b) permission to inspect it read-only with an automated browser,
   (c) whether online bookings appear as *confirmed* appointments in Galaxy POS or as *requests* staff must approve.
2. **Network access for this cloud workspace.** It currently blocks all websites. Owner approval is needed to allow
   the Galaxy booking host and OpenAI's documentation (to verify current API details and pricing).
3. **Real service menu and technician list** for Magic Nails: services, prices, durations, who does what. Current data is sample only.
4. Later: current phone carrier name (to check conditional forwarding / SIP), OpenAI account, test phone number budget.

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
2. Galaxy read-only: inspect real site → `docs/GALAXY_UI_MAP.md` → real adapter → **20+ read-only comparisons with staff**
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
