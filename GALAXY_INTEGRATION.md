# Galaxy integration

Galaxy POS has **no API** (confirmed by Galaxy). We use the salon's **public online booking website**
(`https://booking.galaxyaccess.us/magicnails`), with the owner's permission (2026-11-30), through an automated browser.
The detailed, evidence-based page map is in [docs/GALAXY_UI_MAP.md](docs/GALAXY_UI_MAP.md).

## What we do
- **Read** real open times for one service + one technician + one date (`app/galaxy.py`), 5–7 s per check.
- Verify the page shows the requested date, service and technician **before** reading times.
- If anything looks different from the mapped page (new slot styles, missing service, odd layout) → report an
  **error**, never guess. Errors make the AI offer a callback, not "no availability".
- Block every data-changing request except the two the page needs to show times (`/trace-logs/enqueue`,
  `/booking/get-time-slots`).

## What we never do
- Submit the booking form, type customer data into Galaxy, or touch the "I'm not a robot" check.
- Use Galaxy's private data server directly, bypass CAPTCHA, or evade bot detection.
- Use "Any Technician" (it showed a full day on Christmas while every technician had none).

## Why bookings are requests
Step 3 of Galaxy's form has a Google CAPTCHA before **Submit**. Automating it would be bypassing a CAPTCHA, so the
system takes **booking requests** and staff enter them in Galaxy POS (owner decision, 2026-11-30). Galaxy support
cannot provide an alternative and staff use only the Galaxy app (no web back-office), so this is the permanent design
unless Galaxy changes.

## Evidence and checks
- Live read-only checks: 34+ on 2026-11-30 (see docs/TEST_RESULTS.md). Times vary per technician; booked times show as gaps.
- One owner-approved `validate-booking` test (Lily, 2027-01-14 10:30): conflict check only; owner confirmed nothing was
  created in POS.
- Ongoing accuracy: staff mark each request "entered" or "time was already taken"; dashboard shows
  "Online times correct" (owner waived the 20 manual comparisons).

## Tools
```sh
python -m app.galaxy_inspect --url URL --steps steps.json   # map pages (never types, refuses final buttons)
python -m app.galaxy_probe menu | techs SERVICE | avail SERVICE TECH DATE | matrix ...
```
Layout change? Run the inspector, compare with docs/GALAXY_UI_MAP.md, update `app/galaxy.py` and the local replica
tests in `tests/test_galaxy_reader.py`.
