"""Reception modes, transfer on arrival, and transfer-loop protection. Simulated (fake OpenAI connection)."""
import asyncio
import copy
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

import app.phone as phone
from app.backends import GalaxyRequestBackend
from app.config import Settings
from app.routing import decide, salon_open
from app.service import BookingService
from tests.test_phone_call import FakeResp, FakeWS, tool_response, turn
from tests.test_requests import FakeReader, SALON_PATCH

STAFF = '+15405550199'
ALWAYS_OPEN = {str(i): ['00:00', '23:59'] for i in range(7)}


def svc(tmp_path, hours=ALWAYS_OPEN, transfer=STAFF):
    base = Settings.load()
    s = replace(base, backend='galaxy_request', live=False, phone=False, data_dir=tmp_path, transfer_number=transfer,
                salon={**base.salon, **copy.deepcopy(SALON_PATCH), 'holidays': {}, 'hours': hours})
    return BookingService(s, backend=GalaxyRequestBackend(s.salon, FakeReader()))


def test_decide_modes(tmp_path):
    b = svc(tmp_path)
    tz = ZoneInfo(b.salon['timezone'])
    noon = datetime(2027, 1, 13, 12, 0, tzinfo=tz)
    assert salon_open(b, noon)
    assert decide(b, now=noon)['route'] == 'staff'                         # default after_hours, open
    b.store.set_setting('reception_mode', 'overflow')
    assert decide(b, now=noon)['route'] == 'ai'
    b.store.set_setting('reception_mode', 'full_ai')
    assert decide(b, now=noon)['route'] == 'ai'
    b.store.set_setting('reception_mode', 'off')
    assert decide(b, now=noon)['route'] == 'staff'
    b.store.set_setting('reception_mode', 'nonsense')
    assert decide(b, now=noon)['mode'] == 'after_hours'


def test_after_hours_closed_goes_to_ai(tmp_path):
    hours = {str(i): ['10:00', '20:00'] for i in range(7)}
    b = svc(tmp_path, hours=hours)
    tz = ZoneInfo(b.salon['timezone'])
    assert decide(b, now=datetime(2027, 1, 13, 21, 0, tzinfo=tz))['route'] == 'ai'
    assert decide(b, now=datetime(2027, 1, 13, 9, 59, tzinfo=tz))['route'] == 'ai'
    assert decide(b, now=datetime(2027, 1, 13, 10, 0, tzinfo=tz))['route'] == 'staff'
    b.salon['holidays'] = {'2027-01-13': None}
    assert decide(b, now=datetime(2027, 1, 13, 12, 0, tzinfo=tz))['route'] == 'ai'


def test_no_transfer_number_means_ai(tmp_path):
    b = svc(tmp_path, transfer='')
    b.store.set_setting('reception_mode', 'off')
    assert decide(b)['route'] == 'ai'


def test_loop_guard(tmp_path):
    b = svc(tmp_path)
    b.store.call_started('earlier', 'm', caller_hash='h1'); b.store.call_note('earlier', flag='transferred')
    assert decide(b, caller_hash='h1')['route'] == 'ai'
    assert decide(b, caller_hash='h2')['route'] == 'staff'


def run(b, monkeypatch, script, caller='h9', refer_code=200):
    actions = []

    async def fake_post(settings, call_id, action, payload=None):
        actions.append((action, payload))
        return FakeResp(refer_code if action == 'refer' else 200)
    ws = FakeWS(script)

    @asynccontextmanager
    async def fake_connect(url, **kw):
        yield ws
    monkeypatch.setattr(phone, 'post_call', fake_post)
    monkeypatch.setattr(phone, 'connect', fake_connect)
    asyncio.run(phone.accept_and_serve(b, 'rtc_route_1', caller_hash=caller))
    return actions, ws


HOLD = [('wait_creates', 1), {'type': 'response.done', 'response': {'id': 'r0', 'status': 'completed', 'output': []}}]


def test_transfer_on_arrival(tmp_path, monkeypatch):
    b = svc(tmp_path)                     # after_hours + always open → staff
    actions, ws = run(b, monkeypatch, HOLD)
    assert [a for a, _ in actions] == ['accept', 'refer']
    assert actions[0][1]['tools'] == [] and 'Please hold' in actions[0][1]['instructions']
    assert actions[1][1] == {'target_uri': 'tel:' + STAFF}
    log = b.store.recent_calls()[0]
    assert log['outcome'] == 'transferred' and log['tools'] == ['routing']


def test_failed_transfer_alerts_and_hangs_up(tmp_path, monkeypatch):
    b = svc(tmp_path)
    actions, _ = run(b, monkeypatch, HOLD, refer_code=500)
    assert [a for a, _ in actions] == ['accept', 'refer', 'hangup']
    assert [a['kind'] for a in b.store.open_alerts()] == ['transfer']
    assert 'transfer_failed' in b.store.recent_calls()[0]['flags']


def test_bounced_caller_is_answered_by_ai_and_not_transferred_again(tmp_path, monkeypatch):
    b = svc(tmp_path)
    b.store.call_started('earlier', 'm', caller_hash='h9'); b.store.call_note('earlier', flag='transferred')
    script = [('wait_creates', 1)] + turn('u1', 'Can I talk to someone?') + tool_response('r1', 'c1', 'transfer_to_staff', {}) + [('wait_creates', 2)]
    actions, ws = run(b, monkeypatch, script)
    assert [a for a, _ in actions] == ['accept']                      # full AI session, no refer
    assert 'tools' in actions[0][1] and actions[0][1]['tools']
    assert ws.output_of('c1')['status'] == 'not_ready'                # AI offers a callback instead


def test_dashboard_mode_owner_only(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    H = {'X-Requested-With': 'dashboard'}
    b = svc(tmp_path)
    app = create_app(b.s)
    with TestClient(app) as c:
        st = app.state.booking.store
        st.create_user('o@example.com', 'owner-password-1', 'owner'); st.create_user('s@example.com', 'staff-password-1', 'staff')
        c.post('/api/login', json={'email': 's@example.com', 'password': 'staff-password-1'}, headers=H)
        assert c.post('/api/reception-mode', json={'mode': 'full_ai'}, headers=H).status_code == 403
        c.post('/api/logout', headers=H)
        c.post('/api/login', json={'email': 'o@example.com', 'password': 'owner-password-1'}, headers=H)
        assert c.post('/api/reception-mode', json={'mode': 'bogus'}, headers=H).status_code == 400
        assert c.post('/api/reception-mode', json={'mode': 'full_ai'}, headers=H).json() == {'reception_mode': 'full_ai'}
        o = c.get('/api/overview').json()
        assert o['reception_mode'] == 'full_ai' and o['transfer_configured'] is True
