# Salon AI Receptionist

A phone receptionist for **Magic Nails (Dumfries, VA)**, later **V Nails Boutique (Woodbridge, VA)**, that you own.
It answers calls with a natural voice in English, Spanish and Vietnamese, answers questions about services, prices and
hours, checks **real appointment times in Galaxy**, and takes booking requests that your staff enter in Galaxy POS.

No ElevenLabs, no receptionist subscription. The voice comes from the OpenAI Realtime API; calls arrive through a SIP
phone provider (Twilio or Telnyx); Galaxy is read through its public booking website.

## How it works (plain English)
1. A customer calls. Your phone company forwards the call (after hours, when nobody answers, or always) to the AI number.
2. The AI greets the caller as a **virtual receptionist** and finds out what they want.
3. To check times, our server opens Galaxy's booking website in an automated browser and reads the **real** open times
   for that service and technician (about 5–7 seconds; ~6.5 s to check all six technicians).
4. The AI offers real times, reads the details back, and waits for a clear "yes".
5. The server checks Galaxy **again**, then saves a **booking request**. Staff get a phone notification, enter it in
   Galaxy POS, and confirm with the customer. The AI tells the caller the request is **not confirmed yet**.

Why requests instead of instant booking? Galaxy's booking form ends with a Google "I'm not a robot" check. We never get
around that, so a person makes the final entry. See [GALAXY_INTEGRATION.md](GALAXY_INTEGRATION.md).

## Where things are
| You want to… | Read |
|---|---|
| Use the system day to day | [OWNER_GUIDE.md](OWNER_GUIDE.md) |
| See what's done and what's next | [PROJECT_STATUS.md](PROJECT_STATUS.md) |
| Know the monthly cost | [docs/COSTS.md](docs/COSTS.md) |
| Install it on a computer | [SETUP.md](SETUP.md) |
| Put it on a cloud server | [DEPLOYMENT.md](DEPLOYMENT.md) |
| Understand the design | [ARCHITECTURE.md](ARCHITECTURE.md) |
| See how Galaxy is read | [GALAXY_INTEGRATION.md](GALAXY_INTEGRATION.md), [docs/GALAXY_UI_MAP.md](docs/GALAXY_UI_MAP.md) |
| Privacy & security | [SECURITY.md](SECURITY.md) |
| Tests and results | [TESTING.md](TESTING.md), [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) |
| Fix a problem | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| Rules for developers / AI assistants | [CLAUDE.md](CLAUDE.md) |

## Current status (short)
Working and tested on a development computer: live read-only Galaxy availability, booking requests, the staff
dashboard with phone notifications, the emergency pause switch, spending limits, call history and the cloud server package.
**Not yet done:** a real phone call (needs your approval for a test number + OpenAI account) and the cloud server.
