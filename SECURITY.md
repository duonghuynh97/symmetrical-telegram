# Security and privacy

## Secrets
- Only in `.env` on the server (`chmod 600`), never in Git (`.gitignore`), never pasted in chat.
  `.env.example` lists every setting without values.
- `BOOKING_SECRET` (duplicate-protection fingerprints, caller hashes) and `DASHBOARD_SECRET` (login sessions):
  random, ≥32 characters, different from each other. Request mode refuses to start without `BOOKING_SECRET`.
- Phone-notification (VAPID) keys are generated on the server and kept in the private database.

## Calls
- Incoming-call webhooks: Standard Webhooks HMAC signature verified over the raw body, 5-minute timestamp window,
  each call ID accepted once (replay protection), body size limit. SIP headers are treated as untrusted.
- **No recordings, no transcripts stored.** Speech-to-text is used live only for the "clear yes" check.
- Caller numbers are stored only as a keyed hash (for repeat-caller and loop-guard checks), erased after retention.
- The AI cannot choose the salon, a transfer number, a URL or a browser action; tools accept validated IDs only.
  Prompt instructions plus server-side rules stop callers from overriding business rules or getting other customers' data.
- No card numbers are ever requested.

## Dashboard
- Email + password (scrypt hashes, min 10 characters), signed expiring session cookie (HttpOnly, SameSite=Strict,
  Secure in production), custom-header CSRF protection, login rate limit (5 failures / 5 min), strict CSP, no framing.
- Roles: staff (requests, callbacks, pause) / owner (resume, reception mode, uncertain bookings, audit log).
- Audit log of logins and changes (kept 1 year).
- Only `/dashboard`, `/api/*`, `/webhooks/openai`, `/healthz` are public (Caddy); `/readyz` is internal.

## Galaxy automation
Approved hosts only; navigation to other sites and popups blocked; unknown data-changing requests blocked;
fresh browser session per check; never types customer data into Galaxy; never touches the CAPTCHA.
Screenshots and inspection data stay in the private `data/` folder (git-ignored) and contain no customer data.

## Notifications
Push only to official push services (Google, Apple, Mozilla, Microsoft); notification text never contains customer
names or phone numbers.

## Data retention and backups
- Names/numbers erased from handled requests and callbacks after `RETENTION_DAYS` (default 90); open work is kept.
- Nightly database backup (14 kept, mode 600). Copy backups off the server regularly.

## Spending protection
Daily alert and hard limit on AI cost; at the limit new calls are declined so the phone provider's failover sends them
to staff. Also set a monthly budget in the OpenAI project.

## Before enabling call recording, SMS or marketing
Not enabled. Requires owner approval and a legal/consent review (recording consent rules; SMS registration and opt-in).
