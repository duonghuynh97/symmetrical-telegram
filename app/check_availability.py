"""Operator read-only check. No call or booking submission."""
import argparse,asyncio,json
from app.config import Settings
from app.service import BookingService

async def run():
    p=argparse.ArgumentParser();p.add_argument('service');p.add_argument('technician');p.add_argument('date'); args=p.parse_args()
    s=Settings.load()
    if s.live or s.phone: raise SystemExit('For inspection, turn LIVE_BOOKINGS and ENABLE_PHONE off.')
    b=BookingService(s)
    print(json.dumps(await b.availability(args.service,args.technician,args.date),indent=2,ensure_ascii=False))
if __name__=='__main__': asyncio.run(run())
