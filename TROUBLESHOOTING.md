# Troubleshooting

| Problem | Likely cause | What to do |
|---|---|---|
| Alert "Galaxy problem" / AI offers callbacks instead of times | Galaxy website slow, down, or its layout changed | Open the booking link yourself. If it works, a developer runs `python -m app.galaxy_probe avail "Gel Manicure" "Lily" <date>`; if that fails, re-map with `app.galaxy_inspect` (GALAXY_INTEGRATION.md). |
| Many "time was already taken" requests ("Online times correct" dropping) | Galaxy's website showing times that are not really free | Check Galaxy online-booking settings (staff schedules, blocked times); tell your developer. |
| Online times end at 5:45 PM although you close at 8 | Galaxy online-booking cutoff | Change it in Galaxy's online booking settings if you want later slots. |
| No phone notifications | Not turned on for that phone; iPhone not opened from the home screen; notifications blocked in phone settings | Dashboard → Turn on → Send test. On iPhone add to Home Screen first. |
| "Spending limit reached" | Daily AI cost hit the hard limit | New calls go to staff via the phone provider's failover. Check the Calls tab for unusual activity; adjust `DAILY_COST_HARD_LIMIT_USD` if needed. |
| "Transfer problem" alert | Transfer number missing/wrong, or the provider refused the transfer | Check `TRANSFER_NUMBER` (direct staff line, +1 format, not forwarded to the AI). |
| Callers bounce between AI and staff | Staff line forwards back to the AI | The loop guard stops repeat transfers; fix the forwarding so the transfer line never forwards to the AI. |
| AI keeps asking "is that correct?" | Caller's answer wasn't a clear yes ("yes but…", noise) | By design. If it happens a lot with plain "yes", report examples (no recordings are kept). |
| Can't sign in: "Too many attempts" | 5 wrong passwords in 5 minutes | Wait 5 minutes. Owner can create a new account: `python -m app.admin create-user`. |
| Dashboard says "Not taking bookings" | Paused, or request mode not configured | Owner taps "Turn back on"; check `BOOKING_BACKEND=galaxy_request`. |
| Server down | Crash, disk full, server off | `docker compose ps`, `docker compose logs --tail 100 app`, `docker compose up -d`. Calls fail over to staff via the phone provider. |
| Docker build fails at `playwright install` with `libatomic.so.1` | Missing library in slim image | Already fixed in the Dockerfile (installs `libatomic1`). |
| `pip install` fails building `http-ece` (`install_layout`) | Old Debian setuptools | `pip install --use-pep517 http-ece pywebpush` |
