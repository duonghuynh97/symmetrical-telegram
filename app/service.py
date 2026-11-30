import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
from app.backends import DemoBackend,CallbackBackend,GalaxyRequestBackend,minutes,hhmm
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
        self.lock=asyncio.Lock()                 # serializes booking writes
        import os as _os
        self.read_sem=asyncio.Semaphore(int(_os.getenv('READ_PARALLELISM','6')))  # bounded parallel availability checks
        self._avail_cache={}                     # (service,tech,day) -> (monotonic time, result)
        if backend is not None: self.backend=backend
        elif settings.backend=='demo': self.backend=DemoBackend(self.store,settings.salon_id,self.salon)
        elif settings.backend=='callback': self.backend=CallbackBackend()
        elif settings.backend=='galaxy_request':
            import os
            from app.galaxy import GalaxyReader,GalaxySite
            reader=GalaxyReader(GalaxySite(self.salon['booking_url'],timezone=self.salon['timezone']),
                                executable=settings.executable,proxy=os.getenv('HTTPS_PROXY') or os.getenv('https_proxy') or '',
                                reuse_browser=True)
            self.backend=GalaxyRequestBackend(self.salon,reader)
        else:
            from app.browser import BrowserBackend
            profile=json.loads(settings.profile_path.read_text())
            if profile['url']!=self.salon['booking_url']:
                raise ValueError('Browser profile does not match configured salon')
            self.backend=BrowserBackend(profile,live=settings.live,executable=settings.executable)

    def now(self): return datetime.now(ZoneInfo(self.salon['timezone']))

    notifier=None   # set by the web app (app.notify.Notifier); None in plain tests

    def notify(self,title,body,kind='info'):
        if self.notifier is not None:
            try: self.notifier.send(title,body,kind)
            except Exception: pass

    def alert(self,kind,message,dedupe=None,title=None):
        """Dashboard alert + phone notification (only when the alert is new)."""
        if self.store.add_alert(kind,message,dedupe):
            self.notify(title or 'Salon receptionist alert',message,kind)

    def day_start_epoch(self):
        n=self.now(); return int(n.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())

    @property
    def request_mode(self):
        return self.s.backend=='galaxy_request'

    @property
    def paused(self):
        """Emergency switch set from the dashboard: no bookings or requests are taken while paused."""
        return bool(self.store.get_setting('bookings_paused',False))

    @property
    def can_finalize(self):
        """True when a confirmed caller 'yes' may produce a booking (demo), a live Galaxy booking (live browser),
        or a staff booking REQUEST (galaxy_request mode), and the emergency switch is off."""
        return (self.s.backend in ('demo','galaxy_request') or self.s.live) and not self.paused

    def slot_key(self,tech,day): return f"{self.s.salon_id}|{tech}|{day}"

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
        if not self.salon['services'][service].get('ai_bookable',True): raise Invalid('This service must be booked by staff')
        if not isinstance(day,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day): raise Invalid('Date must be YYYY-MM-DD')
        try: d=date.fromisoformat(day)
        except ValueError: raise Invalid('Invalid date')
        if not self.now().date()<=d<=self.now().date()+timedelta(days=90): raise Invalid('Date must be within 90 days')
        return d

    async def availability(self,service,tech,day,max_age=0):
        """Live availability. max_age>0 lets a very recent successful check be reused (used only before the
        read-back; the final confirmation always re-checks Galaxy live)."""
        self.validate(service,tech,day)
        if max_age:
            hit=self._avail_cache.get((service,tech,day))
            if hit and time.monotonic()-hit[0]<=max_age:
                cached=dict(hit[1])
                held=self.store.requested_intervals(self.slot_key(tech,day)); length=self.salon['services'][service]['minutes']
                cached['times']=[t for t in cached['times'] if not any(minutes(t)<e and minutes(t)+length>b for b,e in held)
                                 and (day!=self.now().date().isoformat() or t>self.now().strftime('%H:%M'))]
                return cached
        hours=self.hours_for(day)
        if not hours:
            note=(self.salon.get('holiday_notes') or {}).get(day,'')
            return {'status':'closed','date':day,'note':note,'message':'The salon is closed that day. Offer another date. Do not guess.'}
        try:
            async with self.read_sem:
                slots=await asyncio.wait_for(self.backend.available(service,tech,day),timeout=25)
            if not isinstance(slots,list) or any(not isinstance(t,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',t) for t in slots):
                raise ValueError('Bad slots')
            now=self.now()
            if day==now.date().isoformat(): slots=[t for t in slots if t>now.strftime('%H:%M')]
            # Galaxy is the source of truth; this filter can only REMOVE times outside opening hours.
            slots=[t for t in slots if hours[0]<=t<hours[1]]
            # Hide times that overlap a booking REQUEST staff have not entered in Galaxy yet (never adds times).
            length=self.salon['services'][service]['minutes']
            held=self.store.requested_intervals(self.slot_key(tech,day))
            slots=[t for t in slots if not any(minutes(t)<e and minutes(t)+length>b for b,e in held)]
            result={'status':'ok','source':self.s.backend,'service':service,'technician':tech,'date':day,'timezone':self.salon['timezone'],'times':sorted(set(slots))}
            self._avail_cache[(service,tech,day)]=(time.monotonic(),result)
            return result
        except Exception:
            return {'status':'not_ready','message':'Calendar unavailable; offer staff callback. Do not guess.'}

    async def find_openings(self,service,day,preferred_time=None,technician=None,limit=3):
        """Real openings for one service on one day: the named technician, or EVERY qualified technician
        checked individually (never Galaxy's 'Any Technician'). Returns times nearest the preferred time."""
        if technician:
            techs=[technician]
        else:
            techs=[t for t,v in self.salon['technicians'].items() if service in v['services']]
            if not techs: raise Invalid('No technician offers that service')
        if preferred_time is not None and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',str(preferred_time)):
            raise Invalid('preferred_time must be HH:MM')
        results=await asyncio.gather(*(self.availability(service,t,day) for t in techs))
        if results and all(r['status']=='closed' for r in results): return results[0]
        failed=[t for t,r in zip(techs,results) if r['status']!='ok']
        options=[]
        for t,r in zip(techs,results):
            for tm in r.get('times',[]) if r['status']=='ok' else []:
                dist=abs(minutes(tm)-minutes(preferred_time)) if preferred_time else 0
                options.append((dist,tm,t))
        options.sort()
        per_tech={t:[tm for _,tm,tt in options if tt==t][:limit] for t in techs if r_ok(results,techs,t)}
        exact=[t for _,tm,t in options if preferred_time and tm==preferred_time]
        out={'status':'ok' if options else ('not_ready' if failed and len(failed)==len(techs) else 'none_available'),
             'service':service,'date':day,'preferred_time':preferred_time,
             'exact_match_technicians':exact,
             'nearest':[{'technician':t,'time_local':tm} for _,tm,t in options[:limit*2]],
             'by_technician':per_tech,
             'could_not_check':failed,
             'message':'Offer only these times. Do not guess other times.'}
        if failed and options: out['message']+=' Some technicians could not be checked right now.'
        return out

    def fingerprint(self,*values):
        payload=json.dumps(values,separators=(',',':')).encode()
        return hmac.new(self.s.booking_secret.encode(),payload,hashlib.sha256).hexdigest()

def r_ok(results,techs,t):
    return results[techs.index(t)]['status']=='ok'

class CallTools:
    """One per call. Tokens are short lived, single use and scoped to this call."""
    def __init__(self,service):
        self.b=service; self.offer=None; self.cache={}; self.last_request=None

    def catalog(self):
        return {'status':'ok','name':self.b.salon['name'],'timezone':self.b.salon['timezone'],
                'today':self.b.now().date().isoformat(),'hours_by_weekday_0_monday':self.b.salon['hours'],
                'holidays':self.b.salon.get('holidays',{}),'holiday_notes':self.b.salon.get('holiday_notes',{}),
                'services':self.b.salon['services'],'technicians':self.b.salon['technicians'],
                'booking_enabled':self.b.can_finalize, 'source':self.b.s.backend,
                'booking_mode':'request' if self.b.request_mode else ('demo' if self.b.s.backend=='demo' else 'direct')}

    async def prepare(self,service,technician,date,time_local,customer_name,phone):
        self.offer=None
        name=clean_string(customer_name,80); number=phone_number(phone)
        result=await self.b.availability(service,technician,date,max_age=120)
        if result['status']!='ok': return result
        if time_local not in result['times']: return {'status':'unavailable'}
        if not self.b.can_finalize: return {'status':'disabled','message':'Staff must finalize; no appointment has been booked.'}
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
        if not self.b.can_finalize: return {'status':'disabled'}
        service,tech,day,start,name,phone=data
        self.b.validate(service,tech,day)
        if day==self.b.now().date().isoformat() and start<=self.b.now().strftime('%H:%M'):
            return {'status':'unavailable'}
        fingerprint=self.b.fingerprint(self.b.s.salon_id,service,tech,day,start,phone)
        slot_key=self.b.slot_key(tech,day)
        length=self.b.salon['services'][service]['minutes']
        details={"service":service,"technician":tech,"date":day,"time_local":start,"phone_last4":phone[-4:],
                 "start_min":minutes(start),"end_min":minutes(start)+length}
        if self.b.request_mode:
            # Staff need these to enter the request in Galaxy POS. Covered by the retention policy.
            details.update(customer_name=name,phone=phone)
        async with self.b.lock:
            # A request from another caller for an overlapping time may have arrived since prepare().
            if any(details['start_min']<e and details['end_min']>b for b,e in self.b.store.requested_intervals(slot_key)):
                return {'status':'unavailable','message':'That time was just requested by another caller. Offer other times.'}
            claimed,previous=self.b.store.claim_attempt(fingerprint,slot_key,details)
            if not claimed: return previous
            try:
                result=await asyncio.wait_for(self.b.backend.book(*data),timeout=40)
                if result.get('status') not in ('confirmed','requested','unavailable','not_ready','disabled','unknown'):
                    result={'status':'unknown'}
                if result['status']=='confirmed' and (self.b.request_mode or not result.get('reference') or result.get('source')!=('demo' if self.b.s.backend=='demo' else 'galaxy')):
                    result={'status':'unknown'}
                if result['status']=='requested' and (not self.b.request_mode or result.get('source')!='request' or not result.get('reference')):
                    result={'status':'unknown'}
            except Exception:
                result={'status':'unknown','message':'Do not retry. Ask staff to verify Galaxy.'}
            self.b.store.finish_attempt(fingerprint,result)
            if result.get('status') in ('requested','confirmed'):
                self.last_request={'service':service,'technician':tech,'date':day,'time_local':start}
            return result

    async def execute(self,name,args,call_id):
        if call_id in self.cache: return self.cache[call_id]
        try:
            if not isinstance(args,dict): raise Invalid('Invalid arguments')
            if name=='get_salon_info' and not args: result=self.catalog()
            elif name=='check_availability': result=await self.b.availability(args['service'],args['technician'],args['date'])
            elif name=='find_openings':
                result=await self.b.find_openings(args['service'],args['date'],args.get('preferred_time') or None,args.get('technician') or None)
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
