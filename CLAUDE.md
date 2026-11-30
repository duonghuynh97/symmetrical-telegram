# CLAUDE.md — persistent project rules

AI telephone receptionist for **Magic Nails (Dumfries, VA)** first, then **V Nails Boutique (Woodbridge, VA)**.
Owner is a salon owner, not a programmer: explain in plain English, do the technical work yourself.

Read `PROJECT_STATUS.md` first (current phase, blockers, next steps). The original implementation
brief is `CLAUDE_CODE_HANDOFF.md`; deployment details are in `docs/DEPLOYMENT.md`.

## Non-negotiable rules
1. **Galaxy POS is the only appointment calendar.** No API exists (Galaxy confirmed). Integrate only through
   the authorized public booking website with Playwright. Never build a separate calendar that could double-book.
2. **Never invent** prices, services, technicians, qualifications, availability or booking references.
   Never invent Galaxy selectors: map them from the real site (`python -m app.galaxy_inspect`) and document in
   `docs/GALAXY_UI_MAP.md`.
3. **No unofficial/private APIs, no CAPTCHA/MFA bypass, no bot-detection evasion**, no access-control circumvention.
4. **No real appointment, purchase, phone-number change or live-system change without the owner's explicit approval**
   in the current conversation. Never use real customers as test subjects.
5. **A booking is only "confirmed" with trustworthy evidence from Galaxy.** A request/pending page is "pending".
   Any error/timeout after the submit click = `unknown`: never retry automatically; alert staff to reconcile.
6. **Explicit caller confirmation** after an exact read-back is required, enforced by the server (turn gate +
   single-use, call-scoped, expiring token), not just by the AI prompt. Any change → read back and confirm again.
7. **Privacy:** no call recording or transcript storage by default; no customer data in logs, screenshots, traces
   or test fixtures; no card numbers ever; never reveal one customer's data to another caller.
8. **Secrets** only in `.env` / secrets manager. Never commit `.env`. Keep `.env.example` current.
9. **Tests:** never delete or weaken a legitimate test to make it pass; fix the cause. Always label results as
   *simulated*, *local fixture* or *live*. Never claim something was tested when it was not.
10. Do not use ElevenLabs/ElevenAgents or a third-party AI-receptionist subscription.

## Safe defaults (keep them)
`BOOKING_BACKEND=demo`, `LIVE_BOOKINGS=false`, `ENABLE_PHONE=false`. The demo backend is refused when the phone
is enabled. Live booking requires the browser backend with an owner-approved profile.

## Commands
```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q                 # all simulated/local-fixture tests
python -m app.demo                  # simulated booking, no external calls
python -m app.galaxy_inspect --url URL [--steps steps.json] [--headed]   # READ-ONLY site mapping
python -m app.galaxy_probe avail "Gel Manicure" "Lily" 2026-12-05       # READ-ONLY live check
python -m app.galaxy_probe matrix --services ... --techs ... --dates ...  # batch, logs to data/galaxy_checks.jsonl
python -m app.galaxy_probe compare-sheet                                  # CSV for staff vs POS
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```
In the cloud dev container, Chromium is at `/opt/pw-browsers/chromium` (tests pick it up automatically).

## Code map
- `app/service.py` booking rules, validation, hours/holidays, draft→confirm tokens, idempotent submit
- `app/phone.py` OpenAI Realtime SIP sideband, tool schemas, caller "yes" turn gate, transfer
- `app/browser.py` generic Playwright adapter (NOT yet mapped to real Galaxy)
- `app/galaxy_inspect.py` read-only site inspector (never types, refuses final-action clicks, blocks unknown POSTs)
- `app/galaxy.py` READ-ONLY reader for the real Galaxy site (map: `docs/GALAXY_UI_MAP.md`). Never use "Any Technician".
- `app/store.py` SQLite: attempts (idempotency + booking requests), calls, callbacks, users, settings (pause switch), audit
- `app/dashboard.py` + `app/static/` staff/owner dashboard at `/dashboard`
- `app/backends.py` GalaxyRequestBackend (live read + staff request), demo calendar, callback-only backend
- `app/routing.py` reception modes (after_hours/overflow/full_ai/off) + transfer-loop guard
- `app/notify.py` Web Push staff notifications (no customer data in notices)
- `app/usage.py` Realtime usage → USD, daily alert/hard limit
- Deployment: `Dockerfile`, `docker-compose.yml`, `deploy/Caddyfile` (see DEPLOYMENT.md)

## Environment notes
- Cloud environment "symmetrical-telegram" allows: booking.galaxyaccess.us, galaxybooking.azurewebsites.net,
  developers/platform.openai.com, openai.com, www.twilio.com, telnyx.com, deb.debian.org, Playwright CDNs (+ package registries).
  Docker: start `dockerd` manually; test builds need the proxy CA + `--network=host` + HTTPS_PROXY build args
  (test-only Dockerfile copy; never put that in the production Dockerfile). Use `curl`/Python for OpenAI docs (the
  WebFetch tool does not go through this proxy). Python Playwright must use `BROWSER_EXECUTABLE=/opt/pw-browsers/chromium`
  and the HTTPS_PROXY (the reader/inspector pass it automatically).
- Galaxy `/online-appt/validate-booking` (step 2→3) is a conflict check (one owner-approved test). Keep it blocked in the reader.
- Galaxy step 3 has a Google CAPTCHA (`googleCaptcha`). NEVER tick, solve or bypass it. Owner decision (2026-11-30):
  booking REQUEST mode (`BOOKING_BACKEND=galaxy_request`); staff enter requests in Galaxy POS.
- OpenAI details in `app/phone.py` were checked against official docs on 2026-11-30 (Realtime API, not the separate
  GPT-Live API). Docs: append `.md` to developers.openai.com URLs and fetch with curl. Re-check before go-live.
- Keep one uvicorn worker while state is in SQLite + in-process locks.
