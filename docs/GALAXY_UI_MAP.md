# Galaxy online booking: verified UI map (Magic Nails)

**Inspected:** 2026-11-30, read-only, with owner permission. URL: `https://booking.galaxyaccess.us/magicnails`
(page title "Booking Online - xPOS Salon"). No customer data was entered and nothing was submitted.
Tools: `python -m app.galaxy_inspect` (mapping), `python -m app.galaxy_probe` (read-only checks).
Evidence (screenshots, DOM structure, request logs) is in `data/galaxy_inspection/` on the dev machine (not committed).

## Hosts
| Host | Purpose | Needed |
|---|---|---|
| `booking.galaxyaccess.us` | The booking web app (React + Material UI) | yes |
| `galaxybooking.azurewebsites.net` | Galaxy's data server used by the page | yes |
| `media.galaxyaccess.us` | Technician photos | no (blocked by the reader for speed) |

## Login / CAPTCHA
None on steps 1–2. **Step 3 has an "I'm not a robot" control** (`input[name=googleCaptcha]`, a Google CAPTCHA switch)
before **Submit**. Our rules forbid bypassing or automating a CAPTCHA, so **the robot cannot submit bookings through
this public form.** See "Booking path decision" below.

## Workflow
Three-step wizard: **1 Service → 2 Time → 3 Information**. A "Group Appointment" checkbox exists (out of scope: groups go to staff).

| Step | Control | How it is found (stable selectors) | Notes |
|---|---|---|---|
| any | Booking date | textbox with accessible name `EEEE, DD MMMM YYYY`; value like `Sat, 05 Dec 2026` | The default date varies with the time of day; **always set and verify**. |
| any | Calendar | Click the date textbox → `dialog` with `grid`; days are `button[role=gridcell][data-timestamp=<epoch ms of local midnight>]`; `button "Next month"` | Past and unavailable days are `disabled`. The calendar icon button is covered by an icon; click the textbox instead. |
| 1 | Service | textbox `Service` → dialog "Select Service"; categories are `listitem`s; rows are `.box-item-click` with `<span>{name}</span>` + `{N} mins \| ${price}` | Hidden duplicate rows exist; use `:visible`. After selection the textbox shows `{name} - {N} mins`. |
| 1 | Technician | textbox `Technician` → dialog "Select Technician"; cards are `.box-item-click-employee` with `<span>{name}</span>` | First card is "Any Technician". **The same 6 technicians are listed for every service** (no qualification filter). |
| 1 | Notes | textbox `Notes` | Not used. |
| 1→2 | Next | `button "Next Step"` | Triggers the page's own read request `POST /booking/get-time-slots`. |
| 2 | Times | `.box-time-booking` with "Morning"/"Afternoon" headers; each time is `.MuiGrid-item > span` such as `10:15 AM` | 15-minute grid. **Taken times are omitted (gaps), not shown greyed out.** The reader refuses to answer if slot styles ever differ. |
| 2 | Summary | `.card-detail-service`: "Booking Details", service, price, technician, minutes, chosen time or "Please select time" | Used to verify the page matches the request. |
| 2 | Pick time | `.box-time-booking .MuiGrid-item:visible` with exact text e.g. `10:30 AM` | Summary then shows the time instead of "Please select time". |
| 2 | Buttons | `button "Back"`, `button "Continue"` (disabled until a time is picked) | Continue sends `POST /online-appt/validate-booking` (see below). |
| 3 | Information | Heading "How do we say hello?"; inputs `name=phone` ("Phone *"), `name=firstName` ("First Name *"), `name=lastName`, `name=email` | Phone and first name required. |
| 3 | CAPTCHA | switch `input[name=googleCaptcha]` labelled "I'm not a robot" | **Must not be automated.** |
| 3 | Submit | `button "Submit"` | Never clicked. |

## Requests the page sends (method + path only; bodies never recorded)
| Request | When | Effect | Status in our tools |
|---|---|---|---|
| `POST /trace-logs/enqueue` | Steps 1–2 | Galaxy's own activity logging | allowed |
| `POST /booking/get-time-slots` | Next Step, date change | Fetches times (read) | allowed; used only as a loading signal |
| `POST /online-appt/validate-booking` | Continue (step 2→3) | Conflict check. One owner-approved test (Lily, Thu 2027-01-14 10:30) returned `{"result":true,"statusCode":200,"errorMsg":"","conflictItems":[]}`; the slot was **still offered** afterwards (no visible hold). POS check by staff pending. | blocked by default; allowed once with owner approval |

## Behaviour observed (read-only sample, 2026-11-30)
- Per-technician schedules differ (e.g. DAN starts 12:30 on Mon 11/30; Jordan has no times on Sunday 12/6).
- Gaps inside a day (DAN Sat 12/5 12:15→15:30; THI Mon 11/30 13:45→16:00) are consistent with existing appointments. **To be confirmed against the POS calendar.**
- Service duration is respected (last start 17:45 for a 40-min service vs 17:30 for 50-min).
- Sunday 12/6: 11:00–15:15 starts.
- **"Any Technician" is unreliable:** on 12/25 every individual technician had no times, but "Any Technician" showed a full day. **The system never uses "Any Technician"**; for "no preference" it checks each qualified technician individually.
- Galaxy's category labels are off: "PEDICURE" contains eyelash services.
- Speed: 5–7 s per check (fresh browser each time); 4 checks in parallel worked.

## Booking path decision (needs owner)
Automatic booking through the public form is **blocked by the CAPTCHA**. Options:
1. **Booking requests (works now, safe):** the AI checks real availability, collects name + phone, reads back, and creates a
   *request* that staff enter in Galaxy POS; the caller is told it is pending until the salon confirms.
2. **Authorized staff access:** if Galaxy offers a web back-office / staff login where appointments can be created without a
   CAPTCHA, automate that with the salon's own staff account, **only if Galaxy confirms it is permitted**.
3. **Ask Galaxy** to allow the salon's own server to book (e.g. CAPTCHA exemption for one IP, or a partner integration).

## Open questions (owner / staff)
1. Staff: confirm nothing was created/held in POS for Lily, Thu 2027-01-14 10:30 AM (validate-booking test, 2026-11-30 ~22:40 EST).
2. Do online bookings appear in POS as confirmed appointments or as requests needing approval?
3. Which technicians can perform which services (Galaxy does not enforce this online)?
4. Is the last online start time (5:45 PM weekdays) the salon's intended online cutoff?
5. At least 20 read-only checks must be compared with the POS calendar by staff before relying on them.
