import asyncio
import json
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI,Request,HTTPException
from app.config import Settings
from app.service import BookingService
from app.phone import verify_webhook,accept_and_serve
from app.dashboard import build_router
from app.notify import Notifier


def caller_hash(booking,data):
    """Keyed hash of the caller's number (from the SIP From header) so repeat callers can be counted without
    storing the number. SIP headers are untrusted metadata, used for statistics only."""
    for h in data.get('sip_headers') or []:
        if isinstance(h,dict) and str(h.get('name','')).lower()=='from':
            digits=re.sub(r'\D','',str(h.get('value','')).split('@')[0])[-10:]
            if len(digits)==10: return booking.fingerprint('caller',digits)[:24]
    return None


async def daily_housekeeping(booking):
    """Once a day: erase old customer details (RETENTION_DAYS, default 90)."""
    import os
    while True:
        try:
            booking.store.purge_personal_data(int(os.getenv('RETENTION_DAYS','90')))
        except Exception:
            booking.alert('ai','Daily privacy clean-up failed. Check the server.',dedupe='purge-'+booking.now().strftime('%Y-%m-%d'))
        try:
            booking.store.backup(booking.store.path.parent/'backups',keep=int(os.getenv('BACKUP_KEEP','14')))
        except Exception:
            booking.alert('ai','Nightly database backup failed. Check the server disk.',dedupe='backup-'+booking.now().strftime('%Y-%m-%d'))
        await asyncio.sleep(24*3600)


def create_app(settings=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.settings=settings or Settings.load()
        app.state.booking=BookingService(app.state.settings)
        app.state.booking.notifier=Notifier(app.state.booking.store)
        app.state.tasks=set()
        housekeeping=asyncio.create_task(daily_housekeeping(app.state.booking))
        yield
        housekeeping.cancel()
        for task in app.state.tasks: task.cancel()
        await asyncio.gather(*app.state.tasks,return_exceptions=True)
        reader=getattr(app.state.booking.backend,'reader',None)
        if reader is not None and hasattr(reader,'close'):
            await reader.close()

    app=FastAPI(title='Salon Receptionist',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

    @app.middleware('http')
    async def security_headers(request,call_next):
        resp=await call_next(request)
        resp.headers['Content-Security-Policy']="default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        resp.headers['X-Content-Type-Options']='nosniff'
        resp.headers['Referrer-Policy']='no-referrer'
        resp.headers['Cache-Control']='no-store'
        return resp

    app.include_router(build_router(lambda: app.state.booking))
    @app.get('/healthz')
    async def health(): return {'status':'ok'}

    @app.get('/readyz')
    async def ready():
        """Internal readiness: database reachable. Does not contact Galaxy or OpenAI. Not exposed by Caddy."""
        try:
            app.state.booking.store.ready()
        except Exception:
            raise HTTPException(503,'database unavailable')
        b=app.state.booking
        return {'status':'ready','booking_mode':b.s.backend,'phone_enabled':b.s.phone,'bookings_paused':b.paused}

    @app.post('/webhooks/openai')
    async def webhook(req:Request):
        s=app.state.settings
        if not s.phone: raise HTTPException(503,'Phone integration disabled')
        body=await req.body()
        if len(body)>65536: raise HTTPException(413,'Body too large')
        if not verify_webhook(body,req.headers,s.webhook_secret): raise HTTPException(401,'Invalid signature')
        try: event=json.loads(body)
        except ValueError: raise HTTPException(400,'Invalid JSON')
        if not isinstance(event,dict): raise HTTPException(400,'Invalid event')
        if event.get('type')!='realtime.call.incoming': return {'received':True}
        data=event.get('data')
        call_id=data.get('call_id','') if isinstance(data,dict) else ''
        if not isinstance(call_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,180}',call_id): raise HTTPException(400,'Invalid call ID')
        # Persist claim BEFORE dispatching; no duplicate call accepts. Crash before dispatch may lose a call.
        if app.state.booking.store.claim_call(call_id):
            task=asyncio.create_task(accept_and_serve(app.state.booking,call_id,caller_hash(app.state.booking,data)))
            app.state.tasks.add(task); task.add_done_callback(app.state.tasks.discard)
        return {'received':True}
    return app

app=create_app()
