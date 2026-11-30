# Testing

```sh
python -m pytest -q        # 87 tests, ~75 s, no network needed (Chromium required for browser tests)
```
Every result is labelled: **simulated** (fake calendar/phone/OpenAI), **local fixture** (real Chromium against a local
copy of a web page), or **live** (real Galaxy, read-only). Detailed history: [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md).

| Test file | Covers | Kind |
|---|---|---|
| `test_core.py` | demo booking, double booking, bad/cross-call tokens, unknown result blocks retries, webhook signature/replay, clear-yes (EN/ES/VI), session config | simulated |
| `test_hours.py` | closed days, holidays, early close; filter only removes times | simulated |
| `test_requests.py` | request mode: happy path, soft hold, idempotency, two callers, slot taken before confirm, Galaxy error, staff resolution, spoofed "confirmed", Any Technician, find_openings, accuracy, retention | simulated |
| `test_phone_call.py` | full call through the real call handler (fake OpenAI socket): request created, hedged yes refused, Galaxy outage alert, spending limits, cost math | simulated |
| `test_routing.py` | reception modes, transfer on arrival, failed transfer, transfer-loop guard, owner-only mode change | simulated |
| `test_dashboard.py` | login, CSRF header, rate limit, forged cookie, roles, requests, callbacks, pause, push endpoints, readiness, backups | simulated |
| `test_notify.py` | push allowlist, real encryption delivered to a local fake push service, no customer data in notifications | local fixture |
| `test_galaxy_reader.py` | reader against a local replica of Galaxy's page: dates, categories, no times, disabled date, unknown service/tech, mismatched details, unmapped slot styles, parallel, browser reuse, blocked writes | local fixture |
| `test_galaxy_inspect.py` | inspector never types, refuses final buttons, blocks off-site navigation and unknown writes | local fixture |
| `test_browser.py` | starter's generic browser adapter | local fixture |

## Live checks done (read-only, owner-approved)
See docs/TEST_RESULTS.md: Galaxy mapping, 34+ availability reads, one `validate-booking` test, live end-to-end
request-mode run (request saved only locally), speed measurements, Docker image build + run.

## Not yet tested (needs owner approval / infrastructure)
Real phone calls (OpenAI + SIP), real transfers, notifications on real phones (needs the HTTPS server), Verizon
forwarding, the cloud server itself.

## Rules
Never delete or weaken a legitimate test to make it pass. Fix the cause.
