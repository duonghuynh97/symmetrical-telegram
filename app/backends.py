from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

def minutes(t):
    h,m = map(int,t.split(':'))
    return h*60+m

def hhmm(n):
    return f'{n//60:02}:{n%60:02}'

class DemoBackend:
    """Synthetic slots only. No Galaxy access."""
    def __init__(self, store, sid, salon):
        self.store,self.sid,self.salon=store,sid,salon

    def hours(self, day):
        holidays=self.salon.get('holidays',{})
        if day in holidays:
            return holidays[day]
        return self.salon['hours'].get(str(datetime.fromisoformat(day).weekday()))

    async def available(self, service, tech, day):
        hours = self.hours(day)
        if not hours:
            return []
        length=self.salon['services'][service]['minutes']
        intervals=self.store.demo_intervals(self.sid,tech,day)
        now=datetime.now(ZoneInfo(self.salon['timezone']))
        return [hhmm(t) for t in range(minutes(hours[0]),minutes(hours[1])-length+1,30)
                if not any(t<end and t+length>start for start,end in intervals)
                and (day!=now.date().isoformat() or t>now.hour*60+now.minute)]

    async def book(self, service, tech, day, start, name, phone):
        if start not in await self.available(service,tech,day):
            return {'status':'unavailable'}
        ref='DEMO-'+uuid4().hex[:10].upper()
        t=minutes(start)
        if not self.store.demo_insert(ref,self.sid,tech,day,t,t+self.salon['services'][service]['minutes']):
            return {'status':'unavailable'}
        return {'status':'confirmed','reference':ref,'source':'demo'}

class CallbackBackend:
    async def available(self,*args):
        raise RuntimeError('Live calendar not connected')
    async def book(self,*args):
        return {'status':'disabled'}
