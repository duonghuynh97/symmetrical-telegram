# Architecture

```
 Caller ──► Verizon salon number ──(conditional forwarding)──► test/AI number (SIP provider)
                                                                     │ SIP (TLS/SRTP)
                                                                     ▼
                                                      OpenAI Realtime (voice model)
                                     signed webhook │        ▲ sideband WebSocket (tools, events)
                                                    ▼        │
 Staff phones ◄─ Web Push ── FastAPI server (one process) ───┘
 Staff browser ◄─ HTTPS ──── Caddy ──► /dashboard, /api/*, /webhooks/openai
                                 │
                                 ├─ BookingService (rules, tokens, idempotency, holds)
                                 ├─ GalaxyRequestBackend ─► GalaxyReader (Playwright/Chromium, READ-ONLY)
                                 │                               └─► booking.galaxyaccess.us (public booking site)
                                 └─ SQLite (requests, callbacks, call log, users, settings, alerts) + nightly backups
```

## Main parts
| File | Role |
|---|---|
| `app/main.py` | Web app: webhook (signature check, de-duplication), dashboard, health/readiness, daily housekeeping |
| `app/phone.py` | OpenAI call handling: accept, sideband events, tool calls, the "clear yes" turn gate, transfer, usage |
| `app/routing.py` | Reception modes (after hours / overflow / all / off) and the transfer-loop guard |
| `app/service.py` | Booking rules: validation, hours/holidays, AI-bookable services, `find_openings`, draft → confirm |
| `app/backends.py` | `GalaxyRequestBackend` (live read + request), demo and callback backends |
| `app/galaxy.py` | Read-only Galaxy reader (mapped from the real site; see docs/GALAXY_UI_MAP.md) |
| `app/store.py` | SQLite: idempotent attempts/requests, callbacks, call log, alerts, users, settings, backups, retention |
| `app/dashboard.py`, `app/static/` | Staff/owner dashboard (vanilla JS, installable on phones) |
| `app/notify.py` | Web Push notifications |
| `app/usage.py` | Usage → dollars, daily limits |

## A booking, step by step
1. `find_openings(service, date, preferred_time, technician?)`: checks the named technician or **every qualified
   technician individually** (never Galaxy's "Any Technician", which proved unreliable), ≤6 browser checks in parallel.
2. `prepare_booking(...)`: validates everything, uses a check from the last 2 minutes, returns a single-use,
   call-scoped token that expires in 3 minutes. The AI reads the details back.
3. Caller says yes. The server-side **turn gate** requires a new caller turn whose transcript is clear assent only
   (EN/ES/VI), after the read-back.
4. `confirm_booking(token)`: emergency switch checked, overlapping pending requests checked, durable idempotency
   record claimed (HMAC fingerprint), **live Galaxy re-check**, then a request is saved and staff are notified.
5. Staff enter it in Galaxy POS and mark it; the soft hold is released.

## Safety rules enforced in code (not just the AI prompt)
Galaxy is the only calendar; the hours filter can only remove times; no "confirmed" without Galaxy evidence;
any post-submit uncertainty = `unknown`, never retried; the read-only reader blocks every unknown data-changing request;
the salon is fixed per server (the AI cannot pick another salon); tool inputs are validated.

## Scaling and multiple salons
One process per salon (separate server or container, database, OpenAI project, phone route). SQLite + in-process
locks mean **one worker**. V Nails Boutique = second instance with its own config and verified Galaxy mapping.
A shared multi-salon deployment would need PostgreSQL and shared locks.
