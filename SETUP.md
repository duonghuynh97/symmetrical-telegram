# Setup (development / testing on a computer)

Everything here is free and safe: no Galaxy writes, no phone calls, no AI charges.

## 1. Install
Requires Python 3.11+ (3.12 recommended).
```sh
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m playwright install chromium   # Linux may need: --with-deps
cp .env.example .env
```
If `pip` fails building `http-ece` with an `install_layout` error, run
`pip install --use-pep517 http-ece pywebpush` first (old system setuptools).

## 2. Try it
```sh
python -m app.demo          # practice booking with a fake calendar
python -m pytest -q         # all automated tests (simulated / local fixtures)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```
Open http://127.0.0.1:8000/dashboard. Create a login first:
```sh
python -m app.admin create-user you@example.com --role owner
```

## 3. Read real Galaxy times (read-only, owner-approved)
```sh
python -m app.galaxy_probe avail "Gel Manicure" "Lily" 2026-12-12
python -m app.galaxy_probe matrix --services "Gel Manicure" --techs "DAN,Lily" --dates 2026-12-12,2026-12-13
```
These never type customer data and never submit anything (see GALAXY_INTEGRATION.md).

## 4. Request mode with the real Magic Nails menu
In `.env`:
```
SALONS_FILE=config/salons.magicnails.json
BOOKING_BACKEND=galaxy_request
BOOKING_SECRET=<python -c "import secrets; print(secrets.token_hex(32))">
```
The phone stays off (`ENABLE_PHONE=false`) until the test number is approved.

## Useful commands
| Command | What it does |
|---|---|
| `python -m app.admin requests` | List open booking requests |
| `python -m app.admin resolve-request ID --entered-in-galaxy` | Mark one entered |
| `python -m app.admin callbacks` | List callbacks |
| `python -m app.admin accuracy` | How often Galaxy's online times were right |
| `python -m app.admin backup` | Copy the database now |
| `python -m app.admin purge` | Erase old customer details now |
| `python tools/cost_model.py` | Monthly cost estimate |
