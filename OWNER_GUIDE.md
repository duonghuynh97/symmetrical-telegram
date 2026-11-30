# Owner guide

Everything day to day happens on the **dashboard**: `https://YOUR-ADDRESS/dashboard`, on a phone or computer.

## First time
1. Sign in with the owner account (created during setup; see DEPLOYMENT.md step 6).
2. **Phone notifications** (every staff phone):
   - **iPhone:** open the dashboard in Safari → Share → **Add to Home Screen** → open it *from the home screen* →
     sign in → **Turn on** → Allow. (iPhones only allow notifications for home-screen apps.)
   - **Android:** open in Chrome → sign in → **Turn on** → Allow. (Optionally "Add to Home screen".)
   - Tap **Send test** to check.
3. Create staff accounts (DEPLOYMENT.md, "Add a staff account"). Staff can handle requests and **pause** the AI;
   only the owner can turn it back on, change the reception mode, or resolve uncertain bookings.

## Every day: booking requests
When the AI takes a request, staff get a notification like *"New booking request: Gel Manicure with Lily · Sat Dec 5,
11:00 AM"* (no customer name or number in the notification, for privacy).
1. Open the dashboard → **Requests**. You see the name, a tap-to-call number, the service, technician and time.
2. Enter it in **Galaxy POS** and confirm with the customer (call or text).
3. Tap **Entered in Galaxy**, or choose a reason under **Not booked…**:
   - *Time was already taken*: Galaxy's website showed a time that wasn't really free. This feeds the
     **"Online times correct"** score, so you can see how reliable Galaxy's website is.
   - *Customer cancelled* / *Could not reach customer* / *Other*.
A requested time is held (not offered to other callers) until staff mark it.

## Callbacks
Callers who want a person, have a complaint, or need something the AI can't do leave a callback.
**Callbacks** tab → call them → **Done**.

## Uncertain bookings
Only possible if direct booking is ever enabled. The AI never re-books on its own. Check Galaxy POS, then tap
**Found in Galaxy** or **Not in Galaxy** (owner only).

## Emergency: stop the AI from taking bookings
Tap **Pause now** at the top. It works instantly; callers are offered a callback instead. Only the owner can
**Turn back on**. To stop the AI answering calls entirely, also remove the call forwarding at Verizon (see DEPLOYMENT.md
"Rollback").

## When the AI answers
"When the AI answers" (owner only):
- **After hours only** (default): during opening hours callers who reach the AI hear "please hold" and are
  transferred to the staff line; when closed, the AI helps them.
- **Unanswered calls**: the AI answers every call that reaches it (Verizon forwards only unanswered calls).
- **All calls**: the AI answers everything that reaches it.
- **Off**: every call is transferred to staff.
A caller who was just transferred is never bounced back and forth: the AI takes the call and offers a callback.

## Alerts
Yellow cards at the top (and phone notifications) for: Galaxy website problems, AI problems, failed transfers,
uncertain bookings, and spending. Tap **OK** after you've dealt with it.

## Costs and limits
"AI cost today" shows today's AI spend. You get an alert at **$20/day** and the AI **stops taking new calls at $50/day**
(calls then go to staff through the phone company's backup route). Change these in the server settings
(`DAILY_COST_ALERT_USD`, `DAILY_COST_HARD_LIMIT_USD`). Typical cost: see docs/COSTS.md.

## Changing services, prices, hours, technicians
They live in `config/salons.magicnails.json`. The service list came from Galaxy's online menu on 2026-11-30.
If you change your Galaxy menu, hours or staff, tell your developer (or AI assistant) to update this file;
a menu editor in the dashboard is planned.

## Privacy
- Calls are **not recorded** and no transcripts are stored.
- Customer names/numbers are erased from handled requests and callbacks after **90 days** (`RETENTION_DAYS`).
- The call history shows times, outcomes and costs only.
