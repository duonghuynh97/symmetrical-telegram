import asyncio,base64,hashlib,hmac,json,time
from dataclasses import replace
from datetime import timedelta
from fastapi.testclient import TestClient
from app.config import Settings
from app.service import BookingService,CallTools,Invalid
from app.phone import verify_webhook,TurnGate,session_config
from app.main import create_app
import pytest

@pytest.fixture
def svc(tmp_path):
    return BookingService(replace(Settings.load(),backend='demo',live=False,phone=False,data_dir=tmp_path))

def run(coro): return asyncio.run(coro)

def future(b):
    day=b.now().date()+timedelta(days=1)
    while day.weekday()!=0: day+=timedelta(days=1)
    return day.isoformat()

def test_demo_booking(svc):
    async def scenario():
        day=future(svc); t=CallTools(svc)
        avail=await svc.availability('builder-gel','gigi',day); assert '11:00' in avail['times']
        offer=await t.prepare('builder-gel','gigi',day,'11:00','Demo Customer','2025550100')
        assert offer['status']=='awaiting_confirmation'
        assert (await t.confirm('wrong',True))['status']=='invalid_confirmation'
        assert (await t.confirm(offer['token'],True))['status']=='confirmed'
        assert (await t.confirm(offer['token'],True))['status']=='invalid_confirmation'
        times=(await svc.availability('builder-gel','gigi',day))['times']
        assert '11:00' not in times and '11:30' not in times and '12:00' in times
    run(scenario())

def test_double_booking(svc):
    async def scenario():
        day=future(svc); a,b=CallTools(svc),CallTools(svc)
        x=await a.prepare('builder-gel','gigi',day,'11:00','Demo A','2025550101')
        y=await b.prepare('builder-gel','gigi',day,'11:00','Demo B','2025550102')
        results=await asyncio.gather(a.confirm(x['token'],True),b.confirm(y['token'],True))
        assert {r['status'] for r in results}=={'confirmed','unavailable'}
    run(scenario())

def test_reject_bad_and_cross_call(svc):
    async def scenario():
        day=future(svc); a,b=CallTools(svc),CallTools(svc)
        with pytest.raises(Invalid): await svc.availability('made-up','gigi',day)
        with pytest.raises(Invalid): await a.prepare('builder-gel','gigi',day,'11:00','Demo','not a number')
        x=await a.prepare('builder-gel','gigi',day,'11:00','Demo A','2025550101')
        assert (await b.confirm(x['token'],True))['status']=='invalid_confirmation'
        assert (await a.confirm(x['token'],False))['status']=='invalid_confirmation'
        assert (await a.confirm(x['token'],True))['status']=='invalid_confirmation'
    run(scenario())

def test_disabled_callback(svc):
    async def scenario():
        b=BookingService(replace(svc.s,backend='callback')); t=CallTools(b)
        assert (await b.availability('builder-gel','gigi',future(b)))['status']=='not_ready'
        r=await t.execute('request_callback',{'customer_name':'Test','phone':'2025550100','reason':'Booking request'},'tool1')
        assert r['status']=='recorded'
        assert await t.execute('request_callback',{},'tool1')==r
        assert len(b.store.pending_callbacks())==1
    run(scenario())

def test_unknown_blocks_and_reconcile(svc):
    class Broken:
        async def available(self,*args):return ['11:00','11:30']
        async def book(self,*args): raise RuntimeError('lost response')
    async def scenario():
        b=BookingService(svc.s,store=svc.store,backend=Broken()); day=future(b); t=CallTools(b)
        x=await t.prepare('builder-gel','gigi',day,'11:00','Demo','2025550100')
        assert (await t.confirm(x['token'],True))['status']=='unknown'
        y=await t.prepare('builder-gel','gigi',day,'11:30','Demo 2','2025550101')
        assert (await t.confirm(y['token'],True))['status']=='unknown'
        rows=b.store.unresolved_attempts(); assert len(rows)==1
        assert b.store.resolve_attempt(rows[0]['fingerprint'])
        assert not b.store.unresolved_attempts()
    run(scenario())

def test_webhook_signature_and_replay(svc):
    key=b'a'*32; secret='whsec_'+base64.b64encode(key).decode(); ts=str(int(time.time())); raw=b'{"type":"test"}'
    signature=base64.b64encode(hmac.new(key,b'wh_test.'+ts.encode()+b'.'+raw,hashlib.sha256).digest()).decode()
    headers={'webhook-id':'wh_test','webhook-timestamp':ts,'webhook-signature':'v1,'+signature}
    assert verify_webhook(raw,headers,secret)
    assert not verify_webhook(raw+b' ',headers,secret)
    assert not verify_webhook(raw,headers,secret,now=int(ts)+301)
    assert svc.store.claim_call('call-a') and not svc.store.claim_call('call-a')

def test_phone_confirmation_gate():
    async def scenario():
        g=TurnGate();g.observe({'type':'input_audio_buffer.committed','item_id':'a'});g.offer_turn='a'
        g.observe({'type':'conversation.item.input_audio_transcription.completed','item_id':'a','transcript':'yes'})
        assert not await g.confirmed('a')
        g.observe({'type':'input_audio_buffer.committed','item_id':'b'});g.observe({'type':'conversation.item.input_audio_transcription.completed','item_id':'b','transcript':'Yes, but change it.'})
        assert not await g.confirmed('b')
        g.observe({'type':'input_audio_buffer.committed','item_id':'c'});g.observe({'type':'conversation.item.input_audio_transcription.completed','item_id':'c','transcript':'Sí.'})
        assert await g.confirmed('c')
        g.observe({'type':'input_audio_buffer.speech_started'})
        assert not await g.confirmed('c')
    run(scenario())

def test_http_disabled(svc):
    with TestClient(create_app(svc.s)) as c:
        assert c.get('/healthz').json()=={'status':'ok'}
        assert c.post('/webhooks/openai',json={}).status_code==503

def test_phone_config(svc):
    config=session_config(svc.s)
    assert config['type']=='realtime' and config['audio']['output']['voice']
    assert 'confirm_booking' in [t['name'] for t in config['tools']]


def test_clear_yes_accepts_natural_assent_only():
    from app.phone import clear_yes
    for t in ["Yes.", "yeah that's right", "Yep!", "Correct", "okay", "Sí, claro", "sí por favor", "está bien",
              "Dạ được", "Vâng ạ", "đúng rồi", "dạ đúng rồi ạ", "Yes please, thank you", "Sure, book it"]:
        assert clear_yes(t), t
    for t in ["Yes, but change it.", "no", "No, that's wrong", "yes at 3 instead", "wait", "hmm", "Thank you",
              "sí pero a las tres", "không", "Không đúng", "maybe", "I think so", "", None, "okay what about Tuesday",
              "yes " * 12]:
        assert not clear_yes(t), t


def test_session_config_matches_verified_docs(svc):
    c = session_config(svc.s)
    tr = c['audio']['input']['transcription']
    assert tr['model'] == 'gpt-transcribe' and tr['languages'] == ['en', 'es', 'vi']
    assert 'Gigi' in tr['keywords'] and len(tr['keywords']) <= 60
    assert c['audio']['input']['noise_reduction'] == {'type': 'near_field'}
    assert 'find_openings' in [t['name'] for t in c['tools']]
