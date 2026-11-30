"""No keys, no phone, no Galaxy. A complete local simulated booking."""
import asyncio
import json
from datetime import timedelta
from app.config import Settings
from app.service import BookingService,CallTools

async def main():
    s=Settings.load()
    if s.backend!='demo' or s.phone or s.live: raise SystemExit('Demo requires demo mode, phone=false, live=false')
    b=BookingService(s); tools=CallTools(b)
    service='builder-gel'; tech=next(t for t,v in s.salon['technicians'].items() if service in v['services'])
    day=(b.now().date()+timedelta(days=1)).isoformat()
    for i in range(7):
        day=(b.now().date()+timedelta(days=i+1)).isoformat()
        slots=await b.availability(service,tech,day)
        if slots.get('times'): break
    else: raise SystemExit('No synthetic slots found')
    print('DEMO ONLY — no real booking or phone charges')
    print('Caller: I would like a builder gel appointment.')
    print('Receptionist: Here are synthetic times:',', '.join(slots['times']))
    selected=slots['times'][0]
    offer=await tools.prepare(service,tech,day,selected,'Demo Customer','2025550100')
    print('Receptionist: Please confirm',day,selected,tech,'for Demo Customer.')
    print('Caller: Yes.')
    result=await tools.confirm(offer['token'],True)
    print('Result:',json.dumps(result,ensure_ascii=False))
    print('Remaining synthetic slots:',(await b.availability(service,tech,day))['times'])

if __name__=='__main__': asyncio.run(main())
