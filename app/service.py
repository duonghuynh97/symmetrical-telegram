import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from app.backends import DemoBackend,CallbackBackend
from app.store import Store

class Invalid(ValueError): pass

def clean_string(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or any(ord(x)<32 for x in value):
        raise Invalid('Invalid text field')
    return value.strip()

def phone_number(value):
    value=clean_string(value,30)
    if not re.fullmatch(r'[+0-9() .-]+',value): raise Invalid('Invalid phone number')
    d=re.sub(r'\D','',value)
    if len(d)==10: d='1'+d
    if len(d)!=11 or not d.startswith('1'): raise Invalid('Use a valid US/Canada phone number')
    return '+'+d

class BookingService:
    def __init__(self,settings,store=None,backend=None):
        self.s=settings; self.store=store or Store(settings.data_dir/'reception.sqlite3'); self.salon=settings.salon
        self.lock=asyncio.Lock()
        if backend is not None: self.backend=backend
        elif settings.backend=='demo': self.backend=DemoBackend(self.store,settings.salon_id,self.salon)
        elif settings.backend=='callback': self.backend=CallbackBackend()
        else:
            from app.browser import BrowserBackend
            profile=json.loads(settings.profile_path.read_text())
            if profile['url']!=self.salon['booking_url']:
                raise ValueError('Browser profile does not match configured salon')
            self.backend=BrowserBackend(profile,live=settings.live,executable=settings.executable)

    def now(self): return datetime.now(ZoneInfo(self.salon['timezone']))

    def hours_for(self,day):
        """Opening hours [open, close] for a YYYY-MM-DD date, or None when closed.
        Holiday entries override the weekly schedule: null = closed, [open, close] = special hours."""
        holidays=self.salon.get('holidays',{})
        if day in holidays:
            return holidays[day] or None
        return self.salon['hours'].get(str(date.fromisoformat(day).weekday())) or None

    def validate(self,service,tech,day):
        if not isinstance(service,str) or service not in self.salon['services']: raise Invalid('Unknown service; consult salon menu')
        if not isinstance(tech,str) or tech not in self.salon['technicians']: raise Invalid('Unknown technician')
        if service not in self.salon['technicians'][tech]['services']: raise Invalid('Technician does not offer that service')
        if not isinstance(day,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day): raise Invalid('Date must be YYYY-MM-DD')
        try: d=date.fromisoformat(day)
        except ValueError: raise Invalid('Invalid date')
        if not self.now().date()<=d<=self.now().date()+timedelta(days=90): raise Invalid('Date must be within 90 days')
        return d

    async def availability(self,service,tech,day):
        self.validate(service,tech,day)
        hours=self.hours_for(day)
        if not hours:
            note=(self.salon.get('holiday_notes') or {}).get(day,'')
            return {'status':'closed','date':day,'note':note,'message':'The salon is closed that day. Offer another date. Do not guess.'}
        try:
            async with self.lock:
                slots=await asyncio.wait_for(self.backend.available(service,tech,day),timeout=25)
            if not isinstance(slots,list) or any(not isinstance(t,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',t) for t in slots):
                raise ValueError('Bad slots')
            now=self.now()
            if day==now.date().isoformat(): slots=[t for t in slots if t>now.strftime('%H:%M')]
            # Galaxy is the source of truth; this filter can only REMOVE times outside opening hours.
            slots=[t for t in slots if hours[0]<=t<hours[1]]
            return {'status':'ok','source':self.s.backend,'service':service,'technician':tech,'date':day,'timezone':self.salon['timezone'],'times':sorted(set(slots))}
        except Exception:
            return {'status':'not_ready','message':'Calendar unavailable; offer staff callback. Do not guess.'}

    def fingerprint(self,*values):
        payload=json.dumps(values,separators=(',',':')).encode()
        return hmac.new(self.s.booking_secret.encode(),payload,hashlib.sha256).hexdigest()

class CallTools:
    """One per call. Tokens are short lived, single use and scoped to this call."""
    def __init__(self,service):
        self.b=service; self.offer=None; self.cache={}

    def catalog(self):
        return {'status':'ok','name':self.b.salon['name'],'timezone':self.b.salon['timezone'],
                'today':self.b.now().date().isoformat(),'hours_by_weekday_0_monday':self.b.salon['hours'],
                'holidays':self.b.salon.get('holidays',{}),'holiday_notes':self.b.salon.get('holiday_notes',{}),
                'services':self.b.salon['services'],'technicians':self.b.salon['technicians'],
                'booking_enabled':self.b.s.live or self.b.s.backend=='demo', 'source':self.b.s.backend}

    async def prepare(self,service,technician,date,time_local,customer_name,phone):
        self.offer=None
        name=clean_string(customer_name,80); number=phone_number(phone)
        result=await self.b.availability(service,technician,date)
        if result['status']!='ok': return result
        if time_local not in result['times']: return {'status':'unavailable'}
        if not self.b.s.live and self.b.s.backend!='demo': return {'status':'disabled','message':'Staff must finalize; no appointment has been booked.'}
        token=secrets.token_urlsafe(24)
        data=(service,technician,date,time_local,name,number)
        self.offer=(token,time.monotonic()+180,data)
        return {'status':'awaiting_confirmation','token':token,'service':service,'technician':technician,'date':date,
                'time_local':time_local,'customer_name':name,'phone_last4':number[-4:],
                'message':'Read back details and ask customer for explicit yes. This is not a reservation.'}

    async def confirm(self,token,customer_confirmed):
        if not self.offer or not isinstance(token,str) or not secrets.compare_digest(token,self.offer[0]):
            return {'status':'invalid_confirmation'}
        if customer_confirmed is not True:
            self.offer=None; return {'status':'invalid_confirmation'}
        _,expiry,data=self.offer; self.offer=None
        if time.monotonic()>expiry: return {'status':'expired'}
        if not self.b.s.live and self.b.s.backend!='demo': return {'status':'disabled'}
        service,tech,day,start,name,phone=data
        self.b.validate(service,tech,day)
        if day==self.b.now().date().isoformat() and start<=self.b.now().strftime('%H:%M'):
            return {'status':'unavailable'}
        fingerprint=self.b.fingerprint(self.b.s.salon_id,service,tech,day,start,phone)
        slot_key=f"{self.b.s.salon_id}|{tech}|{day}"
        async with self.b.lock:
            claimed,previous=self.b.store.claim_attempt(fingerprint,slot_key,{"service":service,"time_local":start,"phone_last4":phone[-4:]})
            if not claimed: return previous
            try:
                result=await asyncio.wait_for(self.b.backend.book(*data),timeout=40)
                if result.get('status') not in ('confirmed','unavailable','not_ready','disabled','unknown'):
                    result={'status':'unknown'}
                if result['status']=='confirmed' and (not result.get('reference') or result.get('source')!=('demo' if self.b.s.backend=='demo' else 'galaxy')):
                    result={'status':'unknown'}
            except Exception:
                result={'status':'unknown','message':'Do not retry. Ask staff to verify Galaxy.'}
            self.b.store.finish_attempt(fingerprint,result)
            return result

    async def execute(self,name,args,call_id):
        if call_id in self.cache: return self.cache[call_id]
        try:
            if not isinstance(args,dict): raise Invalid('Invalid arguments')
            if name=='get_salon_info' and not args: result=self.catalog()
            elif name=='check_availability': result=await self.b.availability(args['service'],args['technician'],args['date'])
            elif name=='prepare_booking': result=await self.prepare(**args)
            elif name=='confirm_booking': result=await self.confirm(**args)
            elif name=='request_callback':
                ident=self.b.store.callback(self.b.s.salon_id,clean_string(args['customer_name'],80),phone_number(args['phone']),clean_string(args['reason'],300))
                result={'status':'recorded','request_id':ident,'message':'Callback request saved. No appointment was confirmed.'}
            elif name=='discard_offer' and not args:
                self.offer=None; result={'status':'discarded'}
            else: result={'status':'invalid','message':'Unknown tool or invalid arguments'}
        except (Invalid,KeyError,TypeError,ValueError): result={'status':'invalid','message':'Check service, date, phone and other booking details.'}
        except Exception: result={'status':'not_ready','message':'Staff assistance required.'}
        self.cache[call_id]=result
        return result
