# Delivery validation — 29 November 2026 (US Eastern)

- Local simulated booking: PASSED. Generated a DEMO reference, and overlapping time slots disappeared. No external API or customer appointment was touched.
- Core/HTTP/signature/confirmation tests and fixture safety test: 10 passed.
- Full suite: 10 passed, 1 failed. `tests/test_browser.py::test_browser_read_only_and_book` was blocked by Chromium administrator policy (`net::ERR_BLOCKED_BY_ADMINISTRATOR`) while navigating to the local fixture. It must be rerun in an approved environment; no policy was modified. The browser adapter is NOT certified by these results.
- Python compileall and JSON configuration parsing: passed.
- Real Galaxy site: not accessed successfully; public booking candidate URL not verified. No real selectors or actual appointment confirmation tested.
- Real SIP, OpenAI API, carrier, billing, transfers, Docker build, hosted deployment: not tested. No credentials or paid actions were used.
- Staff dashboard/notifications, SMS, production observability, and production hardening: not implemented in v0.1. See Claude Code handoff for next steps.

# Re-validation — 30 November 2026 (cloud dev container, Claude Code)

- `python -m app.demo`: PASSED (simulated; DEMO reference created; overlapping slots removed).
- `python -m pytest -q` on the unchanged starter: **11 passed, 0 failed**. The browser fixture test now PASSES with Chromium
  at `/opt/pw-browsers/chromium` (local fake site only, NOT Galaxy).
- `GET /healthz` → `{"status":"ok"}`; `POST /webhooks/openai` → 503 while `ENABLE_PHONE=false` (correct).
- After additions (holiday rules, read-only Galaxy inspector): **22 passed, 0 failed**.
- Still NOT tested: real Galaxy site, OpenAI Realtime/SIP, carrier, transfers, Docker build, hosted deployment.
  This workspace's network blocks OpenAI and Galaxy hosts.

# Live READ-ONLY Galaxy checks: 30 November 2026 (owner-approved)

- Site mapped (steps 1–2); see `docs/GALAXY_UI_MAP.md`. Nothing typed or submitted; unknown data-changing request blocked.
- 34 live availability reads via `app/galaxy_probe.py`: Gel Manicure × {Any, DAN, Jordan, KIM, Lily, Sally, THI} ×
  {11/30, 12/5, 12/6, 12/25} + KIM Deluxe Pedicure. 2 early failures ("service not found" under parallel load)
  fixed by waiting for rows to render; re-run passed. Latency 5.0–7.0 s per check.
- NOT yet compared with the POS calendar (needs staff), so accuracy is UNVERIFIED.
- Automated suite: **33 passed, 0 failed** (simulated + local fixture/replica; no live calls in tests).

# Request mode: 30 November 2026

- Simulated: 14 new tests (happy path, soft hold, idempotency, two callers, slot taken before confirm, Galaxy error → not_ready,
  staff resolution, spoofed 'confirmed' rejected, Any Technician never used, find_openings). Full suite **49 passed, 0 failed**.
- Live READ-ONLY end-to-end against Galaxy (request stored only in a temporary local DB, nothing sent to Galaxy):
  find_openings(Gel Manicure, 2026-12-05, 11:00) over 6 technicians = 13.0 s; prepare = 5.6 s; confirm = 5.7 s.

# Speed after browser reuse: 30 November 2026 (live, read-only)
- find_openings over 6 technicians: 7.0 s (cold), 6.7 s and 6.3 s (warm). prepare: 0.0 s (reuses check). confirm: 5.0 s. Single check: 5.4 s.
- Suite: **53 passed, 0 failed**.

# Deployment package: 30 November 2026
- `docker build` of the production Dockerfile (with a test-only proxy-certificate layer for this workspace): **success**.
  Found and fixed a real bug: Playwright's driver needs `libatomic1`, missing from `python:3.12-slim`.
- Container run: `/readyz` ready, `/dashboard` 200, runs as non-root `receptionist`, Chromium launches, Docker health **healthy**. Image 2.03 GB.
- `docker compose config`: valid. `caddy validate`: valid (after fixing a redirect line).
- Suite: **87 passed, 0 failed**.
