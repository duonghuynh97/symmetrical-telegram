# Deployment (cloud server, 24/7)

Status: the server package is **built and tested** (image builds, container healthy, non-root, Chromium works,
compose file + Caddy config validated, 2026-11-30). **No server has been rented yet**; that needs the owner's approval.
Nothing below costs money until you sign up for it.

## What you need (owner)
| Item | Approx. cost | Notes |
|---|---|---|
| Small Linux cloud server: 2 vCPU, 4 GB RAM, 40 GB disk, Ubuntu 24.04 | ~$12–30/month (to be verified) | Any provider with a fixed IP |
| A web address (subdomain) | free if you own a domain | e.g. `reception.yoursalon.com` pointing to the server IP |
| OpenAI API account + project | usage only (docs/COSTS.md) | Set a monthly budget in OpenAI |
| SIP phone provider + test number | ~$1/month + ~$0.003/min | Twilio or Telnyx |

## Steps (developer / AI assistant does these with the owner)
1. **Server:** create the server; allow inbound ports 80 and 443 only (plus SSH for admin, restricted).
2. **DNS:** point `reception.<your domain>` to the server IP.
3. **Install Docker:** `curl -fsSL https://get.docker.com | sh` (on the server).
4. **Code:** `git clone` this repository to `/opt/receptionist` (read-only deploy key).
5. **Settings:** `cp .env.example .env` and fill in (never commit it):
   `DOMAIN`, `SALONS_FILE=config/salons.magicnails.json`, `BOOKING_BACKEND=galaxy_request`,
   `BOOKING_SECRET` and `DASHBOARD_SECRET` (two different random 64-character values),
   `DASHBOARD_SECURE_COOKIES=true`, `VAPID_CONTACT=mailto:<owner email>`. Keep `ENABLE_PHONE=false` for now.
   `chmod 600 .env`.
6. **Start:** `docker compose up -d --build`. Caddy gets the HTTPS certificate automatically.
   Create the owner login: `docker compose exec app python -m app.admin create-user OWNER_EMAIL --role owner`
   ("Add a staff account": same command with `--role staff`.)
7. **Check:** open `https://reception.<domain>/dashboard`, sign in, turn on phone notifications, **Send test**.
   `docker compose ps` should show `healthy`.

## Phone (only after owner approval of the test number)
Verified against OpenAI docs on 2026-11-30 (Realtime API, SIP):
1. OpenAI: create a project for Magic Nails, set a budget, create an API key → `OPENAI_API_KEY`.
   Settings → Project → **Webhooks**: add `https://reception.<domain>/webhooks/openai`, event `realtime.call.incoming`;
   copy the signing secret → `OPENAI_WEBHOOK_SECRET`. Note the project ID (`proj_...`).
2. Phone provider: buy one local test number; create a SIP trunk whose origination URI is
   `sip:proj_XXXX@sip.api.openai.com;transport=tls` (TLS + SRTP). Configure the trunk's **failover / backup route**
   to the staff line or voicemail so calls are never dropped if the AI is down or the daily limit is reached.
3. `.env`: `ENABLE_PHONE=true`, `TRANSFER_NUMBER=+1...` (a **direct staff line that does NOT forward to the AI**).
   `docker compose up -d`.
4. Call the **test number** only. Test: greeting, EN/ES/VI, a booking request, "yes, but…", transfer, callback,
   two calls at once, Galaxy unreachable (pause the server's network briefly), daily limit.

## Using your existing Magic Nails number (later, with approval)
Current carrier: **Verizon**. Keep the number; set **conditional call forwarding** to the AI test number:
- *Unanswered* (e.g. after 20 seconds) → reception mode "Unanswered calls", or
- *After hours* schedule (if your Verizon plan supports it) → reception mode "After hours only".
Exact menu or star codes depend on the Verizon product (Business Digital Voice, One Talk, or a classic landline);
confirm with Verizon or the online portal before changing anything. Test with your cell phone first.

## Updating
```sh
cd /opt/receptionist && git pull && docker compose up -d --build
```

## Rollback (go back to the previous version, or stop the AI entirely)
- **Stop AI bookings instantly:** dashboard → **Pause now**.
- **Stop the AI answering calls:** remove the call forwarding at Verizon (calls ring the salon as before).
  Optionally set reception mode **Off**.
- **Previous software version:**
  ```sh
  cd /opt/receptionist && git log --oneline -5          # find the previous commit
  git checkout <previous-commit> && docker compose up -d --build
  ```
  The database is kept (Docker volume `app-data`); nothing is lost.
- **Restore the database from a backup** (nightly copies, 14 kept, in the volume under `backups/`):
  ```sh
  docker compose stop app
  docker compose run --rm --entrypoint sh app -c "cp /app/data/backups/reception-YYYYMMDD-HHMMSS.sqlite3 /app/data/reception.sqlite3"
  docker compose start app
  ```
  Also download a backup copy off the server regularly (or use the provider's disk snapshots).

## Monitoring
- `docker compose ps` (health), `docker compose logs --tail 100 app` (no customer data is logged).
- Dashboard alerts + phone notifications for Galaxy/AI/transfer/spending problems.
- Optional free uptime monitor on `https://reception.<domain>/healthz`.
