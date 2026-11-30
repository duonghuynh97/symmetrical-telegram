# Salon AI Receptionist — v0.1 starter

Custom voice receptionist for Magic Nails (pilot) and later V Nails Boutique. No ElevenLabs. Own the application code; use OpenAI Realtime for speech and any compatible SIP provider for telephone routing. Galaxy remains the sole real appointment calendar. There is no Galaxy API.

**Status:** Local demo and core booking tests run. The actual Galaxy site and OpenAI/carrier call path have not been tested. The generic Playwright adapter is a starter, not a verified Galaxy integration. The browser end-to-end test was blocked by the build environment's administrator URL policy. Do not activate live bookings or forward your real phone line yet.

## What is included

- Python/FastAPI server and OpenAI Realtime SIP webhook/sideband implementation.
- SQLite persistence, duplicate call and uncertain booking protection, expiring per-call confirmation tokens, separate caller-turn transcription check.
- Three backends: `demo` (synthetic calendar), `callback` (no calendar), `browser` (owner-verified UI adapter).
- Playwright adapter with explicit origin allowlist, visible/eligible slot parsing and confirmation checks; all live writes disabled by default.
- Synthetic end-to-end booking CLI, operator callback/reconciliation CLI, tests (including local fake-site Chromium test).
- `CLAUDE_CODE_HANDOFF.md`: exact implementation brief, sequencing and acceptance criteria. `docs/DEPLOYMENT.md`: local and hosted setup.

## 1. Try it for free on your own computer

Install Python 3.11+ (3.12 recommended). Unzip, open Terminal or PowerShell in the `salon-receptionist` folder.

macOS / Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
cp .env.example .env
python -m app.demo
python -m pytest -q
```

Windows PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
Copy-Item .env.example .env
python -m app.demo
python -m pytest -q
```

On Linux, if system browser dependencies are missing, use `python -m playwright install --with-deps chromium` in an authorized environment. Do not change managed browser security policies. Use a permitted test environment. The local demo does not require browser installation or internet after Python dependencies are installed. It makes zero calls to Galaxy, OpenAI or a phone provider and never books a real appointment. Demo schedules are **not actual availability**. The example config contains unverified example prices, staff and durations; do not expose it to callers.

Sample demo outcome: availability includes 11:00; a synthetic one-hour booking is created; overlapping times disappear. The actual demo chooses the first future synthetic slot. Run repeatedly with a clean demo data directory if desired; do not delete real production data.

Run the HTTP application locally (another terminal with environment activated):

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open `http://127.0.0.1:8000/healthz`. It should return `{"status":"ok"}`. Health means process started, not that Galaxy works. The phone webhook returns 503 while disabled.

## 2. Finish with Claude Code

Open the project folder on your computer, start Claude Code there (`claude` if installed), attach or paste the full `CLAUDE_CODE_HANDOFF.md`, and tell it to start at Phase A. You need to provide the real Galaxy booking URL, owner permission to automate the website, verified service/staff menu and test phone account. Do not give Claude or ChatGPT passwords/API keys in chat; place secrets in `.env` or an authorized password manager locally. No real test booking without your express approval.

## 3. Pilot stages

A. Local simulation and tests. B. Galaxy browser read-only comparison. C. One owner-approved test appointment, verified manually in POS. D. Test phone number in callback-only mode. E. Read-only availability plus staff callbacks. F. Small opt-in overflow pilot with auto-booking after release gates pass. G. Second location after stability. Disable live booking at any time by setting `LIVE_BOOKINGS=false` and restarting; remove call forwarding at the carrier to roll back phone routing.

## Files

| File | Purpose |
|---|---|
| `app/main.py` | FastAPI webhook, verified event acceptance and background sideband handler |
| `app/phone.py` | OpenAI SIP session, function tools, caller confirmation gate, staff transfer |
| `app/service.py` | Booking business rules, input validation and confirmation state |
| `app/browser.py` | Generic Playwright UI adapter, real selectors still needed |
| `app/backends.py` | Synthetic calendar and callback-only fallback |
| `app/store.py` | SQLite persistence; call deduplication and uncertainty log |
| `app/admin.py` | Private operator CLI for callbacks and uncertain bookings |
| `app/demo.py` | Runnable demonstration without paid services |
| `config/` | Unverified example salon data and browser profile template |
| `tests/` | Core and actual browser fixture tests |
| `.env.example` | Safe configuration defaults |

## Important operating limits

- Only one service + one named technician per automatic booking in v0.1. Any-tech requires the receptionist to check individual qualified technicians. Multi-service, groups, cancellations, rescheduling, payments and complaints go to staff. SMS is not implemented. A callback record must be monitored by staff; no notification is sent yet.
- Live availability must come from Galaxy. The demo backend is forbidden when phone is enabled. The site may not expose every appointment or may require manual approval. If permission, booking rules or confirmation evidence are missing, use callback-only.
- The sample UI adapter assumes HTML selects, a date input, canonical time attributes, a loaded-results context marker, and a detailed success receipt. Galaxy may use custom widgets, different steps, login, or no receipt. Adapt based on observed authorized UI, not guessed selectors. No hidden endpoint reverse engineering, CAPTCHA bypass or access-control evasion.
- SQLite uses a persistent private volume and one application worker. Do not horizontally scale without shared locks, durable job state and database changes. The application does not guarantee against double booking by other Galaxy users; Galaxy must reject conflicting bookings itself. If a submission is ambiguous, the app blocks that technician/date until staff reconcile. A process crash after receiving a call can lose the call; carrier failover and monitoring are required.
- Voice confirmation uses a separate, limited transcription allowlist after the offer. Speech recognition can be wrong; real telephone and interruption testing is mandatory. Long tool latency, response collisions, caller disconnects and transfer routing need validation before unattended use.
- No call recordings or transcript files are written by this app. It keeps callback name/phone/reason and booking attempt metadata; use encrypted disk, minimal access, a retention policy and appropriate privacy notices. Third-party providers may retain data according to their own terms. No card details. No PII in application logs.

See `docs/DEPLOYMENT.md` and `CLAUDE_CODE_HANDOFF.md` for detailed steps and release gates.
