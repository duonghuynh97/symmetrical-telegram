"""Phone notifications (Web Push). Real VAPID signing + aes128gcm encryption, delivered to a LOCAL fake push
service and decrypted like a phone would. No real push service is contacted. Simulated/local fixture."""
import base64
import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.notify import Notifier, allowed_endpoint
from app.store import Store


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


@pytest.fixture
def push_server(monkeypatch):
    monkeypatch.setenv('PUSH_ALLOW_LOCAL_TEST', '1')
    state = {'bodies': [], 'status': 201, 'headers': []}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            state['bodies'].append(self.rfile.read(int(self.headers['Content-Length'])))
            state['headers'].append(dict(self.headers))
            self.send_response(state['status']); self.end_headers()

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    try:
        yield f'http://127.0.0.1:{srv.server_port}/push/device1', state
    finally:
        srv.shutdown(); srv.server_close(); t.join()


def device():
    """A pretend phone: its own key pair + auth secret, like a browser PushSubscription."""
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = secrets.token_bytes(16)
    return priv, auth, {'p256dh': b64u(pub), 'auth': b64u(auth)}


def decrypt(body, priv, auth):
    return json.loads(http_ece.decrypt(body, private_key=priv, auth_secret=auth, version='aes128gcm'))


def test_endpoint_allowlist(monkeypatch):
    monkeypatch.delenv('PUSH_ALLOW_LOCAL_TEST', raising=False)
    assert allowed_endpoint('https://fcm.googleapis.com/fcm/send/abc')
    assert allowed_endpoint('https://web.push.apple.com/QK1')
    assert allowed_endpoint('https://updates.push.services.mozilla.com/wpush/v2/x')
    assert allowed_endpoint('https://wns2-par02p.notify.windows.com/w/?token=1')
    for bad in ['http://fcm.googleapis.com/x', 'https://evil.example.com/x', 'https://fcm.googleapis.com.evil.com/x',
                'https://user:pw@fcm.googleapis.com/x', 'http://127.0.0.1/x', 'file:///etc/passwd', '']:
        assert not allowed_endpoint(bad), bad


def test_subscribe_validation(tmp_path):
    n = Notifier(Store(tmp_path / 'x.sqlite3'))
    _, _, keys = device()
    with pytest.raises(ValueError):
        n.subscribe({'endpoint': 'https://evil.example.com/x', 'keys': keys}, 'a@example.com')
    with pytest.raises(ValueError):
        n.subscribe({'endpoint': 'https://fcm.googleapis.com/x', 'keys': {'p256dh': 'x'}}, 'a@example.com')
    n.subscribe({'endpoint': 'https://fcm.googleapis.com/x', 'keys': keys}, 'a@example.com')
    assert n.store.push_sub_count('a@example.com') == 1


def test_vapid_keys_generated_once(tmp_path):
    st = Store(tmp_path / 'x.sqlite3')
    k1 = Notifier(st).public_key()
    assert len(base64.urlsafe_b64decode(k1 + '==')) == 65 and Notifier(st).public_key() == k1


def test_encrypted_delivery_and_signature(tmp_path, push_server):
    url, state = push_server
    st = Store(tmp_path / 'x.sqlite3')
    n = Notifier(st)
    priv, auth, keys = device()
    n.subscribe({'endpoint': url, 'keys': keys}, 'staff@example.com')
    n.send('New booking request', 'Builder gel · with Gigi · Sat Dec 5, 11:00 AM', 'request', wait=True)
    assert len(state['bodies']) == 1
    msg = decrypt(state['bodies'][0], priv, auth)
    assert msg['title'] == 'New booking request' and msg['url'] == '/dashboard'
    h = {k.lower(): v for k, v in state['headers'][0].items()}
    assert h['content-encoding'] == 'aes128gcm' and h['authorization'].startswith('vapid t=')
    assert n.public_key() in h['authorization']


def test_gone_device_is_removed(tmp_path, push_server):
    url, state = push_server
    st = Store(tmp_path / 'x.sqlite3'); n = Notifier(st)
    _, _, keys = device()
    n.subscribe({'endpoint': url, 'keys': keys}, 'staff@example.com')
    state['status'] = 410
    n.send('x', 'y', wait=True)
    assert st.push_sub_count() == 0


def test_call_request_notification_has_no_customer_data(tmp_path, push_server, monkeypatch):
    """A simulated phone call that creates a request notifies staff WITHOUT name or phone in the push."""
    from tests import test_phone_call as tpc
    url, state = push_server
    import copy
    from dataclasses import replace
    from app.backends import GalaxyRequestBackend
    from app.config import Settings
    from app.service import BookingService
    base = Settings.load()
    s = replace(base, backend='galaxy_request', live=False, phone=False, data_dir=tmp_path,
                salon={**base.salon, **copy.deepcopy(tpc.SALON_PATCH), 'holidays': {}})
    reader = tpc.FakeReader()
    b = BookingService(s, backend=GalaxyRequestBackend(s.salon, reader))
    b.notifier = Notifier(b.store)
    priv, auth, keys = device()
    b.notifier.subscribe({'endpoint': url, 'keys': keys}, 'staff@example.com')

    async def fake_post(settings, call_id, action, payload=None):
        return tpc.FakeResp(200)
    monkeypatch.setattr(tpc.phone, 'post_call', fake_post)
    day = tpc.wednesday(b)
    reader.times[('Lily', day)] = ['11:00']
    tpc.run_call(b, monkeypatch, tpc.booking_script(day, 'Yes please'))
    for _ in range(50):          # background delivery thread
        if state['bodies']:
            break
        threading.Event().wait(0.1)
    msg = decrypt(state['bodies'][0], priv, auth)
    assert msg['title'] == 'New booking request'
    assert 'Builder gel manicure' in msg['body'] and 'Gigi' in msg['body'] and '11:00 AM' in msg['body']
    assert 'Test Caller' not in json.dumps(msg) and '555' not in json.dumps(msg)
