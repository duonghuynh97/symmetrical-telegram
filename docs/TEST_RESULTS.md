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
