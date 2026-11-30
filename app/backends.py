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


class GalaxyRequestBackend:
    """Live READ-ONLY Galaxy availability + booking REQUESTS for staff.

    Galaxy's public booking form ends with a Google CAPTCHA, which we never bypass, so this backend
    never submits to Galaxy. `book` re-checks the live time and returns a 'requested' result; the
    booking service records it and staff enter it in Galaxy POS.
    """
    def __init__(self, salon, reader):
        self.salon, self.reader = salon, reader

    def galaxy_names(self, service, tech):
        s = self.salon['services'][service]; t = self.salon['technicians'][tech]
        return s.get('galaxy_name', s['label']), t.get('galaxy_name', t['label'])

    async def available(self, service, tech, day):
        from datetime import date as _date
        svc, tch = self.galaxy_names(service, tech)
        if tch == 'Any Technician':
            raise RuntimeError('"Any Technician" is unreliable on Galaxy; check technicians individually')
        res = await self.reader.available(svc, tch, _date.fromisoformat(day))
        if res.status == 'ok':
            return res.times
        if res.status in ('no_times', 'date_unavailable'):
            return []
        # not_found / error = technical problem, never "no availability"
        raise RuntimeError(f'Galaxy check failed: {res.status}')

    async def book(self, service, tech, day, start, name, phone):
        # Fresh live re-check immediately before recording the request. Nothing is ever sent to Galaxy here,
        # so a failed re-check is safely 'not_ready' (never 'unknown').
        try:
            times = await self.available(service, tech, day)
        except Exception:
            return {'status': 'not_ready', 'message': 'Could not re-check Galaxy. Nothing was booked or requested.'}
        if start not in times:
            return {'status': 'unavailable'}
        return {'status': 'requested', 'reference': 'REQ-' + uuid4().hex[:8].upper(), 'source': 'request',
                'message': 'Booking REQUEST saved for the salon team. Not confirmed yet.'}
