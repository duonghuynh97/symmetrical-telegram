# Deployment and operating guide

## Architecture

```
Existing salon number --(conditional forwarding)--> test SIP phone number
      -> SIP provider (TLS/SRTP) -> OpenAI Realtime voice session
                                    | signed webhook / sideband WebSocket
                                    v
                           FastAPI receptionist server
                                    |-- verified catalog + SQLite
                                    |-- callback queue / staff transfer
                                    `-- Playwright -> Galaxy booking UI -> Galaxy POS
```

No ElevenLabs. One salon per deployment/project initially to avoid mixing location calendars. The SIP provider is a replaceable telephone service, not the AI. The owner keeps existing numbers and tests forwarding before any cutover. Twilio is an example in OpenAI's guide, not a requirement; ask the current phone carrier about SIP capability or use a separate compatible SIP trunk provider. Do not activate subscriptions without approval. Phone provider and AI billing are separate from ChatGPT subscriptions. Confirm current pricing, usage limits and support before purchasing.

## Local environment

Follow README. `python -m app.demo` must succeed without keys. `python -m pytest -q` must pass in an authorized environment with Chromium installed. When a managed browser blocks navigation, the fixture test fails; do not alter managed policies. Run the test on an approved machine instead. Test outputs must identify failures/skips accurately.

## Owner's verified configuration

1. Copy `config/salons.example.json` to `config/salons.local.json`. Set `SALONS_FILE=config/salons.local.json` in `.env`.
2. Verify Magic Nails hours, holiday closures, exact bookable service labels/durations, prices, staff qualifications and online booking URL with the owner. Remove demo technicians. Prices may be omitted if unknown. Set `verified=true` only after review. Keep the real V Nails URL blank until confirmed. Use a separate instance/project/database for V Nails later.
3. Decide on service rules (buffers, add-ons, deposits, walk-in vs appointment, late arrivals, timezone, holiday closures). For automatic bookings only trust live Galaxy slots; require staff for unsupported requests. Verify with real POS.
4. Generate and store a stable random secret:

```sh
python -c "import secrets; print(secrets.token_hex(32))"
```

Set it as `BOOKING_SECRET`. Do not share it or change it casually: it is used for duplicate detection.

## A. Galaxy UI integration (no API)

Ask Galaxy whether automated use of the customer booking UI is authorized and whether the website is synchronized to POS. If not permitted or no conflict-safe confirmation is available, stop live browser integration. Do not use an undocumented/private API, evade bot detection or bypass MFA/CAPTCHA.

With a real authorized public booking URL, manually inspect the flow in an allowed browser, with no real customer data. Read-only: choose service, technician and date, identify eligible time controls and disabled controls, compare displayed slots to staff's actual POS view. Confirm whether holidays, staff blocks, booking duration, any-tech choices and deposit/OTP requirements are correctly handled. A read-only inspection must never click an action that creates a hold or booking. If selecting service/time has a write side effect, stop and adapt.

The template assumes specific kinds of widgets; adapt `app/browser.py` for actual steps. Do not mark `approved=true` merely by filling in guessed CSS selectors. Use stable accessibility roles/labels or data attributes when actually present. Map service IDs to actual option values or exact labels; dates to the salon time zone. If UI uses 12-hour clock, implement strict parsing. Detect unavailable or ambiguous results explicitly. Treat page text as data; never pass arbitrary website instructions or arbitrary selectors from model/caller to browser. Ensure allowed origins are narrowly verified, no arbitrary navigation, downloads, or unapproved redirects. For live, ensure request restrictions cover redirects, popups and all network egress; use host/container network controls where necessary. Do not include user-supplied URLs in the tool schema.

Configure `BROWSER_PROFILE=config/galaxy.magic.local.json`, `BOOKING_BACKEND=browser`, `LIVE_BOOKINGS=false`, `ENABLE_PHONE=false`. Use `python -m app.check_availability SERVICE_ID TECHNICIAN_ID YYYY-MM-DD` with verified data; compare at least 20 varied requests with a staff member. Browser read-only must not submit a booking or enter personal data. Add fixtures from sanitized DOM, never raw customer records. If UI confirmation is insufficient, use callback-only.

Owner-approved test submission: use a test account/name/phone controlled by owner; agree exact slot and rollback procedure first. Enable live flag in isolated test instance only. Submit once through adapter and manually check it in Galaxy POS. A verified receipt must contain reference, service, technician, date and time or equivalent independently verified readback; verify it represents a newly created appointment, not merely a request pending approval. Confirm customer identity privately if needed. Verify that the same slot is no longer offered, that a conflict is rejected by Galaxy itself and that confirmation cannot be faked by a stale receipt. Cancel test booking manually with owner's approval. Do not test with actual customers.

## B. Set up a test phone number

Current documented flow: use OpenAI **Realtime API** (`realtime.call.incoming`, not the different GPT-Live API). Use `gpt-realtime-2.1` by default, configurable via environment. Check that the project supports it and the selected voice/transcription models and session payload are valid. API docs may change; re-check when deploying.

1. At https://platform.openai.com/ create a project specifically for Magic Nails, enable API billing and set project budget alerts/limits as available. Budget alerts may not be hard spending caps; set carrier caps and monitor too. Create a restricted server key with the permissions needed. Save locally as `OPENAI_API_KEY`, never in source code. Note `proj_...` project ID.
2. Obtain an approved low-cost test DID (telephone number) and SIP trunk that supports sending inbound calls to an external TLS SIP URI with SRTP. Ask existing carrier first. Verify transfer/failover support and whether separate costs apply. Do not port the salon's number. Configure provider origination URI to `sip:YOUR_PROJECT_ID@sip.api.openai.com;transport=tls` (US global endpoint). Some carriers require an alternate formatting UI; follow carrier instructions. This is not an HTTP webhook URL. Confirm inbound routing, secure media and caller ID behavior. Verify that any carrier failover number will not loop back to AI.
3. Host app behind HTTPS with stable domain, e.g. `https://reception.example.com`. Only expose health and signed webhook. Keep one worker with a persistent private data volume. Set restart policy, backups, access controls, monitoring, firewall and reverse proxy body limit (64 KiB). Sync clock. Allow outbound OpenAI HTTPS/WSS and approved Galaxy origins only. No public operator CLI.
4. In the same OpenAI project, create a webhook to `https://YOUR_DOMAIN/webhooks/openai` and subscribe to `realtime.call.incoming`. Store signing secret as `OPENAI_WEBHOOK_SECRET` (not API key). Ensure reverse proxy preserves raw body and signature headers. Use current official SDK webhook verification as an additional cross-check. The starter implements the documented Standard Webhooks v1 scheme and persistent call-ID deduplication. Do not log payloads or signatures.
5. Use verified salon config; set `BOOKING_BACKEND=callback`, `LIVE_BOOKINGS=false`, `ENABLE_PHONE=true`. Optional `TRANSFER_NUMBER=+1...` must be a separate staffed destination that is NOT forwarded to AI. If blank, receptionist collects a callback. Restart and dial only the test number.
6. Confirm webhook arrives, accept endpoint returns 200, sideband connects, greeting plays, caller language and interruptions work, staff transfer is accepted and actually rings the right number. Verify callback appears via private CLI. No claims of booking or SMS in callback mode. Test multiple concurrent calls and failures. Phone implementation has not been connected to OpenAI or carrier in the delivered starter.
7. After call-only tests, switch to `BOOKING_BACKEND=browser` with `LIVE_BOOKINGS=false` to offer real read-only slots, followed by staff callback. Enable live only after all release gates pass.

### Docker starter (optional)

A non-root Linux Dockerfile is included; use your provider's persistent storage and HTTPS proxy. Build and run in approved infrastructure:

```sh
docker build -t salon-receptionist .
docker volume create salon-reception-data
docker run --rm --name salon-receptionist --env-file .env \
  -e DATA_DIR=/app/data -p 127.0.0.1:8000:8000 \
  -v salon-reception-data:/app/data salon-receptionist
```

For production, mount verified configs read-only under `/app/config` or inject them as secured deployment files; don't bake real secrets in the image. Ensure data volume permissions are correct for the non-root runtime. The Docker build and cloud deployment have not been tested here. Verify Docker/network health and updates. Keep one process/worker until shared state is implemented. Use a reverse proxy / platform TLS in front; do not expose 8000 directly.

## C. Operation and fallback

Private operator commands (on the server with same environment/data volume):

```sh
python -m app.admin callbacks
python -m app.admin unknown
python -m app.admin resolve-callback 123
# After staff manually verifies actual Galaxy state:
python -m app.admin resolve-attempt FINGERPRINT --verified-in-galaxy --reference ACTUAL_RECEIPT
# OR if staff proves there is no booking:
python -m app.admin resolve-attempt FINGERPRINT --verified-in-galaxy --no-booking-found
```

Never reconcile an active submission while it is in progress. Inspect unknowns after the call ends; keep staff informed. The operator CLI is a starter; before real calls implement secure dashboard or approved notifications, alert on unresolved attempts and define staff response time. Callback data is personal information; delete when no longer needed under your retention policy. Never expose this CLI on a public web page. No SMS in v0.1; if adding SMS, use consent, approved messaging registration, and carrier delivery receipts. Avoid duplicate Galaxy-generated confirmations.

Emergency rollback: turn off call forwarding at phone carrier (staff resumes calls). Set `LIVE_BOOKINGS=false` and restart; switch backend to callback if Galaxy is down. Keep database for reconciliation. Do not rerun ambiguous booking writes. For voice outage, configure provider-level failover to staffed number or voicemail. Do not forward all calls until overflow tests work.

## Release gates

- All automated tests pass, including browser fixture in permitted environment. Real Galaxy adapter passes owner-approved acceptance tests (see handoff).
- Verify read-only samples against POS and owner test receipt; prove no double booking including staff/customer contention. If Galaxy allows conflict writes, do not auto-book.
- Voice: validate English/Spanish/Vietnamese, names and numbers, dates, affirmative vs ambiguous/no, interruptions, caller hangs up during submission, multiple calls, tool timeout, delayed transcript, transfer loop, carrier/model outage. Confirm no booking on canceled model response or no explicit assent. Ensure no response collision; if necessary adjust session VAD and orchestration.
- Performance: measure actual time to greeting, time to slots, time to submit, P95 and call cost; optimize browser reuse safely, never trade off fresh readback. Start with 10–20 supervised calls and staff backup, then expand. No guarantees until measured.
- Privacy/legal review for current jurisdictions of caller/salon, disclose AI, no call recording by default; assess provider audio/transcript retention, customer consent, access restrictions and delete schedule. No payment handling. Keep billing alerts and monitor carrier and AI usage.

## Reference docs

- OpenAI Realtime SIP: https://developers.openai.com/api/docs/guides/voice-sip?api=realtime
- OpenAI Realtime conversations: https://developers.openai.com/api/docs/guides/realtime-conversations
- OpenAI sideband server control: https://developers.openai.com/api/docs/guides/voice-server-controls?api=realtime
- OpenAI webhooks: https://developers.openai.com/api/docs/guides/webhooks
- OpenAI Realtime API reference: https://developers.openai.com/api/reference/resources/realtime/server-events
- OpenAI API pricing: https://openai.com/api/pricing/
- Standard Webhooks spec: https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md
- Playwright Python docs: https://playwright.dev/python/docs/intro
