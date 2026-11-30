"""Dashboard API: auth, CSRF header, roles, request handling, emergency pause. Simulated (demo backend)."""
import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.backends import GalaxyRequestBackend
from app.config import Settings
from app.main import create_app
from app.service import BookingService, CallTools
from tests.test_requests import FakeReader, SALON_PATCH

H = {'X-Requested-With': 'dashboard'}


@pytest.fixture
def client(tmp_path):
    import copy
    base = Settings.load()
    s = replace(base, backend='galaxy_request', live=False, phone=False, data_dir=tmp_path,
                salon={**base.salon, **copy.deepcopy(SALON_PATCH), 'holidays': {}})
    app = create_app(s)
    reader = FakeReader()
    with TestClient(app) as c:
        app.state.booking.backend = GalaxyRequestBackend(s.salon, reader)
        st = app.state.booking.store
        st.create_user('owner@example.com', 'owner-password-1', 'owner')
        st.create_user('staff@example.com', 'staff-password-1', 'staff')
        yield c, app.state.booking, reader


def login(c, who='owner'):
    r = c.post('/api/login', json={'email': f'{who}@example.com', 'password': f'{who}-password-1'}, headers=H)
    assert r.status_code == 200, r.text
    return r


def make_request(b, reader):
    d = b.now().date() + timedelta(days=2)
    while d.weekday() != 2:
        d += timedelta(days=1)
    reader.times[('Lily', d.isoformat())] = ['11:00']
    t = CallTools(b)

    async def go():
        o = await t.prepare('builder-gel', 'gigi', d.isoformat(), '11:00', 'Test Caller', '2025550100')
        return await t.confirm(o['token'], True)
    return asyncio.run(go())


def test_requires_login_and_page_served(client):
    c, _, _ = client
    assert c.get('/api/overview').status_code == 401
    assert c.get('/api/requests').status_code == 401
    page = c.get('/dashboard')
    assert page.status_code == 200 and 'Salon Receptionist' in page.text
    assert "frame-ancestors 'none'" in page.headers['content-security-policy']
    assert c.get('/dashboard/static/app.js').status_code == 200
    assert c.get('/dashboard/static/..%2Fservice.py').status_code == 404


def test_login_rules(client):
    c, _, _ = client
    assert c.post('/api/login', json={'email': 'owner@example.com', 'password': 'owner-password-1'}).status_code == 403  # no header
    assert c.post('/api/login', json={'email': 'owner@example.com', 'password': 'wrong-password'}, headers=H).status_code == 401
    r = login(c)
    ck = r.headers['set-cookie'].lower()
    assert 'httponly' in ck and 'samesite=strict' in ck
    assert c.get('/api/me').json()['role'] == 'owner'


def test_login_rate_limited(client):
    c, _, _ = client
    for _ in range(5):
        c.post('/api/login', json={'email': 'staff@example.com', 'password': 'nope-nope-nope'}, headers=H)
    assert c.post('/api/login', json={'email': 'staff@example.com', 'password': 'staff-password-1'}, headers=H).status_code == 429


def test_forged_cookie_rejected(client):
    c, _, _ = client
    c.cookies.set('sid', 'eyJlbWFpbCI6ImV2aWwiLCJyb2xlIjoib3duZXIifQ.fake.sig')
    assert c.get('/api/overview').status_code == 401


def test_request_flow_in_dashboard(client):
    c, b, reader = client
    assert make_request(b, reader)['status'] == 'requested'
    login(c, 'staff')
    o = c.get('/api/overview').json()
    assert o['open_requests'] == 1 and o['booking_mode'] == 'request' and o['taking_bookings']
    reqs = c.get('/api/requests').json()
    assert reqs[0]['customer_name'] == 'Test Caller' and reqs[0]['phone'] == '+12025550100'
    assert reqs[0]['service_label'] == 'Builder gel manicure' and reqs[0]['technician_label'] == 'Gigi'
    rid = reqs[0]['id']
    assert c.post(f'/api/requests/{rid}/resolve', json={'outcome': 'entered'}).status_code == 403   # header required
    assert c.post(f'/api/requests/{rid}/resolve', json={'outcome': 'declined'}, headers=H).status_code == 400  # reason required
    assert c.post(f'/api/requests/{rid}/resolve', json={'outcome': 'entered', 'reference': 'G1'}, headers=H).status_code == 200
    assert c.post(f'/api/requests/{rid}/resolve', json={'outcome': 'entered'}, headers=H).status_code == 404   # once only
    assert c.get('/api/overview').json()['accuracy']['entered'] == 1


def test_emergency_pause_roles_and_effect(client):
    c, b, reader = client
    login(c, 'staff')
    assert c.post('/api/pause', json={'paused': True}, headers=H).json() == {'bookings_paused': True}
    assert not b.can_finalize
    # While paused the AI cannot take a request.
    d = b.now().date() + timedelta(days=3)
    reader.times[('Lily', d.isoformat())] = ['11:00']
    r = asyncio.run(CallTools(b).prepare('builder-gel', 'gigi', d.isoformat(), '11:00', 'A', '2025550100'))
    assert r['status'] == 'disabled'
    assert c.post('/api/pause', json={'paused': False}, headers=H).status_code == 403     # staff cannot resume
    c.post('/api/logout', headers=H)
    login(c, 'owner')
    assert c.post('/api/pause', json={'paused': False}, headers=H).status_code == 200
    assert b.can_finalize
    assert any(a['action'] == 'set:bookings_paused' for a in c.get('/api/audit').json())


def test_owner_only_endpoints(client):
    c, _, _ = client
    login(c, 'staff')
    assert c.get('/api/audit').status_code == 403
    assert c.post('/api/uncertain/x/resolve', json={'verified_in_galaxy': True}, headers=H).status_code == 403


def test_callbacks(client):
    c, b, _ = client
    b.store.callback('magic-nails', 'Cb Caller', '+12025550111', 'Question about a gift card')
    login(c, 'staff')
    cbs = c.get('/api/callbacks').json()
    assert len(cbs) == 1
    assert c.post(f"/api/callbacks/{cbs[0]['id']}/done", headers=H).status_code == 200
    assert c.get('/api/callbacks').json() == []


def test_password_rules(tmp_path):
    from app.store import Store
    st = Store(tmp_path / 'x.sqlite3')
    with pytest.raises(ValueError):
        st.create_user('a@example.com', 'short', 'owner')
    with pytest.raises(ValueError):
        st.create_user('a@example.com', 'long-enough-pw', 'admin')
    st.create_user('A@Example.com', 'long-enough-pw', 'owner')
    assert st.authenticate('a@example.com', 'long-enough-pw') == {'email': 'a@example.com', 'role': 'owner'}
    assert st.authenticate('a@example.com', 'wrong-password') is None
    assert 'long-enough-pw' not in open(tmp_path / 'x.sqlite3', 'rb').read().decode('latin1')


def test_push_endpoints(client):
    c, b, _ = client
    assert c.get('/api/push/key').status_code == 401
    login(c, 'staff')
    info = c.get('/api/push/key').json()
    assert len(info['public_key']) > 80 and info['subscribed_devices'] == 0
    bad = {'endpoint': 'https://evil.example.com/x', 'keys': {'p256dh': 'B' * 87, 'auth': 'A' * 22}}
    assert c.post('/api/push/subscribe', json=bad, headers=H).status_code == 400
    assert c.post('/api/push/test', headers=H).status_code == 400          # no device yet
    good = {'endpoint': 'https://fcm.googleapis.com/fcm/send/abc', 'keys': {'p256dh': 'B' * 87, 'auth': 'A' * 22}}
    assert c.post('/api/push/subscribe', json=good).status_code == 403    # header required
    assert c.post('/api/push/subscribe', json=good, headers=H).status_code == 200
    assert c.get('/api/push/key').json()['subscribed_devices'] == 1
    for path in ('/dashboard/sw.js', '/dashboard/manifest.webmanifest', '/dashboard/icon-192.png'):
        assert c.get(path).status_code == 200, path
    assert c.get('/dashboard/icon-999.png').status_code == 404


def test_readyz_and_backup(client, tmp_path):
    import sqlite3
    c, b, _ = client
    r = c.get('/readyz').json()
    assert r['status'] == 'ready' and r['booking_mode'] == 'galaxy_request'
    b.store.callback('m', 'X', '+12025550111', 'q')
    for _ in range(3):
        dest = b.store.backup(tmp_path / 'bk', keep=2)
    assert len(list((tmp_path / 'bk').glob('*.sqlite3'))) <= 2
    with sqlite3.connect(dest) as con:
        assert con.execute('SELECT COUNT(*) FROM callbacks').fetchone()[0] == 1
    assert oct(dest.stat().st_mode)[-3:] == '600'
