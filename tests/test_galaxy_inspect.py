"""Read-only inspector safety tests: real Chromium against a LOCAL fake page (never Galaxy)."""
import asyncio
import json
import os
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.galaxy_inspect import FORBIDDEN, Inspector

PAGE = '''<!doctype html><html><head><title>Fake Booking</title></head><body>
<h1>Choose a service</h1>
<button data-service-id="s1">Gel Manicure</button>
<button data-service-id="s2">Spa Pedicure</button>
<div id="techs" hidden><button role="radio" aria-label="Gigi">Gigi</button></div>
<input id="cust_name" name="name" placeholder="Your name">
<a id="away" href="https://example.com/">Elsewhere</a>
<button id="final">Book Now</button>
<button id="cont">Continue</button>
<script>
document.querySelector('[data-service-id=s1]').onclick = () => { document.getElementById('techs').hidden = false; };
document.getElementById('final').onclick = () => fetch('/book', {method: 'POST', body: '{}'});
document.getElementById('cont').onclick = () => fetch('/online-appt/validate-booking', {method: 'POST', body: '{}'});
</script></body></html>'''


@pytest.fixture
def site():
    state = {'posts': 0}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header('Content-Type', 'text/html'); self.end_headers()
            self.wfile.write(PAGE.encode())

        def do_POST(self):
            state['posts'] += 1
            self.send_response(200); self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    try:
        yield f'http://127.0.0.1:{srv.server_port}/salon', state
    finally:
        srv.shutdown(); srv.server_close(); t.join()


def exe():
    return os.getenv('BROWSER_EXECUTABLE') or shutil.which('chromium') or ''


def test_forbidden_words():
    for w in ['Book Now', 'Confirm', 'Submit', 'Reservar', 'Confirmar', 'Đặt lịch', 'Xác nhận', 'Pay']:
        assert FORBIDDEN.search(w), w
    for w in ['Gel Manicure', 'Gigi', 'Next', 'December 3', '11:30 AM', 'Spa Pedicure']:
        assert not FORBIDDEN.search(w), w


def test_inspector_maps_page_and_refuses_final_action(site, tmp_path):
    url, state = site
    steps = [{'click_text': 'Gel Manicure'}, {'click_role': 'radio', 'name': 'Gigi'}, {'click_text': 'Book Now'}]
    ins = Inspector(url, tmp_path, executable=exe(), allow_local=True)
    r = asyncio.run(ins.run(steps))
    labels = [c['label'] for c in r['captures']]
    assert labels == ['start', 'after_step_0', 'after_step_1', 'step_2_refused']
    assert r['refused_clicks'] == ['Book Now'] and state['posts'] == 0
    start = r['captures'][0]['frames'][0]['elements']
    svc = [e for e in start if e['attrs'].get('data-service-id') == 's1'][0]
    assert svc['text'] == 'Gel Manicure' and svc['visible']
    # Hidden technician list becomes visible after choosing the service.
    gigi = lambda cap: [e for e in cap['frames'][0]['elements'] if e['attrs'].get('aria-label') == 'Gigi'][0]
    assert not gigi(r['captures'][0])['visible'] and gigi(r['captures'][1])['visible']
    report = json.loads((tmp_path / 'report.json').read_text())
    assert (tmp_path / report['captures'][0]['screenshot']).exists()


def test_inspector_never_types(site, tmp_path):
    url, state = site
    for bad in ([{'fill': 'Jane', 'click_selector': '#cust_name'}], [{'press': 'Enter'}], [{'evaluate': 'x'}]):
        with pytest.raises(ValueError):
            asyncio.run(Inspector(url, tmp_path, executable=exe(), allow_local=True).run(bad))
    assert not (tmp_path / 'report.json').exists()  # rejected before any browser was opened
    assert state['posts'] == 0


def test_inspector_blocks_offsite_navigation(site, tmp_path):
    url, _ = site
    with pytest.raises(Exception):
        asyncio.run(Inspector(url, tmp_path, executable=exe(), allow_local=True).run([{'click_selector': '#away'}]))


def test_rejects_plain_http_real_sites(tmp_path):
    with pytest.raises(ValueError):
        Inspector('http://booking.example.com/x', tmp_path)


def test_unknown_write_requests_are_blocked(site, tmp_path):
    """A harmless-looking button that sends an unknown POST must never reach the server."""
    url, state = site
    r = asyncio.run(Inspector(url, tmp_path, executable=exe(), allow_local=True).run(
        [{'click_role': 'button', 'name': 'Continue'}, {'wait_ms': 800}]))
    assert state['posts'] == 0
    assert [(w['path'], w['blocked']) for w in r['non_get_requests']] == [('/online-appt/validate-booking', True)]


def test_allow_once_passes_exactly_one_request(site, tmp_path):
    """Owner-approved path passes once; a second identical request is blocked."""
    url, state = site
    ins = Inspector(url, tmp_path, executable=exe(), allow_local=True, allow_once=('/online-appt/validate-booking',))
    r = asyncio.run(ins.run([{'click_role': 'button', 'name': 'Continue'}, {'wait_ms': 600},
                             {'click_role': 'button', 'name': 'Continue'}, {'wait_ms': 600}]))
    assert state['posts'] == 1
    assert [w['blocked'] for w in r['non_get_requests']] == [False, True]
