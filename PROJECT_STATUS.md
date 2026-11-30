# Project status

_Last updated: 2026-11-30_

## Summary
The receptionist is **built and tested on a development machine** (87 automated tests + live read-only Galaxy checks
+ server package build). Remaining: a **real phone test** (needs owner approval of a test number + OpenAI account),
the **cloud server** (needs owner approval), then the supervised pilot.

## Decisions made by the owner (2026-11-30)
- Galaxy booking link `https://booking.galaxyaccess.us/magicnails`; read-only automated inspection permitted.
- Galaxy's form has a Google CAPTCHA → **booking requests** that staff enter in Galaxy POS (never bypass the CAPTCHA).
  Galaxy support can't help; staff use only the Galaxy app (no web back-office), so this is the long-term design.
- Every technician (DAN, Jordan, KIM, Lily, Sally, THI) performs every service.
- Hours: Mon–Sat 10:00–20:00, Sun 11:00–17:00.
- Manual 20-check POS comparison waived; replaced by staff "entered / time was taken" tracking.
- Staff notifications: free phone notifications (Web Push).
- Current carrier: **Verizon**. Test number + OpenAI account: **not yet**.

## What works
| Area | Status | Tested how |
|---|---|---|
| Live Galaxy availability (read-only, mapped from the real site) | Working, 5–7 s per check | Live read-only + local replica tests |
| "No preference" search over all qualified technicians, nearest times | Working, ~6.5 s for 6 technicians | Live read-only + simulated |
| Booking requests (read-back, clear "yes", live re-check, soft hold, idempotency) | Working | Simulated + live read-only end-to-end (saved locally) |
| Real Magic Nails menu (91 services from Galaxy, 66 AI-bookable) + hours | Verified by owner | — |
| AI voice call handling (OpenAI Realtime SIP), checked against current docs | Code complete | Simulated full calls through the real handler; **no real call yet** |
| Reception modes (after hours / unanswered / all / off) + transfer-loop guard | Working | Simulated |
| Staff dashboard: requests, callbacks, calls, alerts, pause switch, reception mode | Working | Simulated + browser screenshots |
| Phone notifications (Web Push) | Working | Real encryption to local fake push service; not yet on a real phone (needs HTTPS server) |
| Call log + AI cost + daily alert/hard limit | Working | Simulated |
| Privacy: no recordings/transcripts, 90-day erase, hashed caller numbers | Working | Simulated |
| Server package: Docker + Caddy HTTPS, health check, nightly backups, rollback steps | Built and run here | Docker build + container run |
| Documentation (README, OWNER_GUIDE, SETUP, DEPLOYMENT, ARCHITECTURE, GALAXY_INTEGRATION, SECURITY, TESTING, TROUBLESHOOTING, COSTS) | Written | — |

## Not done yet
1. **Real phone test** on a separate test number (owner approval: test number ~$1.15/month + OpenAI prepaid ~$10–20).
2. **Cloud server** (owner approval: ~$12–30/month, to be priced from official pages) + web address.
3. Verizon conditional forwarding for the Magic Nails number (after test-number success; with approval).
4. Supervised pilot (10–20 test calls), then after-hours / unanswered-call forwarding.
5. Dashboard editor for services/prices/hours/AI greeting (today: edit `config/salons.magicnails.json`).
6. V Nails Boutique: its own Galaxy link, inspection, config and server instance.
7. Optional later: SMS confirmations (check whether Galaxy already texts customers first), multi-service bookings.

## Next steps (no owner action needed)
- Dashboard editors for menu/hours/greeting (owner-only, audited).
- Voice prompt polish: greeting/personality per language, spoken waiting phrases while Galaxy is checked.
- Price the cloud server from official pages for the approval request.

## Owner actions when ready
- Approve test phone number + OpenAI account → step-by-step sign-up instructions (owner pays providers directly).
- Approve a cloud server → same.

## History
Detailed change history: Git log. Test evidence: docs/TEST_RESULTS.md. Galaxy evidence: docs/GALAXY_UI_MAP.md.
