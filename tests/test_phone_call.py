"""Simulated end-to-end phone call through the real sideband handler (app.phone.accept_and_serve).
OpenAI is replaced by a scripted fake WebSocket; Galaxy by FakeReader. No network, no real calls."""
import asyncio
import copy
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta

import pytest

import app.phone as phone
from app.backends import GalaxyRequestBackend
from app.config import Settings
from app.service import BookingService
from app.usage import response_cost, transcription_cost
from tests.test_requests import FakeReader, SALON_PATCH

USAGE = {'input_token_details': {'audio_tokens': 1000, 'text_tokens': 3000,
                                 'cached_tokens_details': {'audio_tokens': 600, 'text_tokens': 2500}},
         'output_token_details': {'audio_tokens': 400, 'text_tokens': 50}}


class FakeResp:
    def __init__(self, code): self.status_code = code


class FakeWS:
    """Plays a scripted call. A step is an event dict, a callable(ws)->event, or ('wait_creates', n)."""
    def __init__(self, script):
        self.script, self.sent, self.changed = script, [], asyncio.Event()

    async def send(self, raw):
        self.sent.append(json.loads(raw)); self.changed.set()

    def creates(self):
        return sum(1 for e in self.sent if e['type'] == 'response.create')

    def output_of(self, call_id):
        for e in self.sent:
            if e['type'] == 'conversation.item.create' and e['item']['call_id'] == call_id:
                return json.loads(e['item']['output'])

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for step in self.script:
            if isinstance(step, tuple) and step[0] == 'wait_creates':
                while self.creates() < step[1]:
                    self.changed.clear()
                    await asyncio.wait_for(self.changed.wait(), 5)
                continue
            ev = step(self) if callable(step) else step
            yield json.dumps(ev)
            await asyncio.sleep(0)


def turn(item, text=None):
    out = [{'type': 'input_audio_buffer.speech_started'}, {'type': 'input_audio_buffer.committed', 'item_id': item}]
    if text is not None:
        out.append({'type': 'conversation.item.input_audio_transcription.completed', 'item_id': item, 'transcript': text,
                    'usage': {'type': 'duration', 'seconds': 4}})
    return out


def tool_response(rid, call_id, name, args):
    mk = (lambda ws: args(ws)) if callable(args) else (lambda ws: args)
    return [{'type': 'response.created', 'response': {'id': rid}},
            lambda ws: {'type': 'response.done', 'response': {'id': rid, 'status': 'completed', 'usage': USAGE,
                        'output': [{'type': 'function_call', 'call_id': call_id, 'name': name, 'arguments': json.dumps(mk(ws))}]}}]


@pytest.fixture
def env(tmp_path, monkeypatch):
    base = Settings.load()
    s = replace(base, backend='galaxy_request', live=False, phone=False, data_dir=tmp_path,
                salon={**base.salon, **copy.deepcopy(SALON_PATCH), 'holidays': {}})
    reader = FakeReader()
    b = BookingService(s, backend=GalaxyRequestBackend(s.salon, reader))
    calls = []

    async def fake_post(settings, call_id, action, payload=None):
        calls.append(action)
        return FakeResp(200)
    monkeypatch.setattr(phone, 'post_call', fake_post)
    monkeypatch.delenv('DAILY_COST_HARD_LIMIT_USD', raising=False)
    monkeypatch.delenv('DAILY_COST_ALERT_USD', raising=False)
    return b, reader, calls, monkeypatch


def wednesday(b):
    d = b.now().date() + timedelta(days=2)
    while d.weekday() != 2:
        d += timedelta(days=1)
    return d.isoformat()


def booking_script(day, final_answer):
    return ([('wait_creates', 1)]                                   # greeting sent
            + turn('u1', 'Can I get a builder gel with Gigi around eleven?')
            + tool_response('r1', 'c1', 'find_openings', {'service': 'builder-gel', 'date': day, 'preferred_time': '11:00', 'technician': 'gigi'})
            + [('wait_creates', 2)]
            + turn('u2', 'Yes 11 works. My name is Test Caller, 202 555 0100.')
            + tool_response('r2', 'c2', 'prepare_booking', {'service': 'builder-gel', 'technician': 'gigi', 'date': day, 'time_local': '11:00',
                                                            'customer_name': 'Test Caller', 'phone': '2025550100'})
            + [('wait_creates', 3)]
            + turn('u3', final_answer)
            + tool_response('r3', 'c3', 'confirm_booking', lambda ws: {'token': ws.output_of('c2')['token'], 'customer_confirmed': True})
            + [('wait_creates', 4)])


def run_call(b, monkeypatch, script):
    ws = FakeWS(script)

    @asynccontextmanager
    async def fake_connect(url, **kw):
        assert url.startswith('wss://api.openai.com/v1/realtime?call_id=')
        yield ws
    monkeypatch.setattr(phone, 'connect', fake_connect)
    asyncio.run(phone.accept_and_serve(b, 'rtc_test_1', caller_hash='abc'))
    return ws


def test_full_call_creates_request_and_logs_cost(env):
    b, reader, calls, mp = env
    day = wednesday(b)
    reader.times[('Lily', day)] = ['10:00', '11:00', '12:00']
    ws = run_call(b, mp, booking_script(day, "Yes, that's right"))
    assert calls == ['accept']
    assert ws.output_of('c1')['nearest'][0] == {'technician': 'gigi', 'time_local': '11:00'}
    assert ws.output_of('c2')['status'] == 'awaiting_confirmation'
    assert ws.output_of('c3')['status'] == 'requested'
    assert len(b.store.open_requests()) == 1
    log = b.store.recent_calls()[0]
    assert log['outcome'] == 'requested' and log['tools'] == ['find_openings', 'prepare_booking', 'confirm_booking']
    expected = 3 * response_cost('gpt-realtime-2.1', USAGE) + 3 * transcription_cost('gpt-transcribe', {'type': 'duration', 'seconds': 4})
    assert log['responses'] == 3 and abs(log['cost_usd'] - expected) < 1e-9
    assert 'caller_hash' not in log            # never shown


def test_hedged_yes_does_not_create_request(env):
    b, reader, _, mp = env
    day = wednesday(b)
    reader.times[('Lily', day)] = ['11:00']
    ws = run_call(b, mp, booking_script(day, 'Yes, but can we do twelve instead?'))
    assert ws.output_of('c3')['status'] == 'needs_clear_yes'
    assert b.store.open_requests() == []
    assert b.store.recent_calls()[0]['outcome'] == 'info_only'


def test_galaxy_outage_alerts_staff(env):
    b, reader, _, mp = env
    day = wednesday(b)
    reader.errors.add('Lily')
    script = [('wait_creates', 1)] + turn('u1', 'Gigi on Wednesday?') + tool_response(
        'r1', 'c1', 'find_openings', {'service': 'builder-gel', 'date': day, 'preferred_time': '11:00', 'technician': 'gigi'}) + [('wait_creates', 2)]
    ws = run_call(b, mp, script)
    assert ws.output_of('c1')['status'] == 'not_ready'
    assert 'galaxy_error' in b.store.recent_calls()[0]['flags']
    assert [a['kind'] for a in b.store.open_alerts()] == ['galaxy']


def test_daily_hard_limit_declines_new_calls(env):
    b, _, calls, mp = env
    mp.setenv('DAILY_COST_ALERT_USD', '1')
    mp.setenv('DAILY_COST_HARD_LIMIT_USD', '2')
    b.store.call_started('earlier', 'magic-nails'); b.store.call_add_cost('earlier', 2.5)
    run_call(b, mp, [])
    assert calls == ['reject']
    assert {a['kind'] for a in b.store.open_alerts()} == {'cost', 'cost_limit'}
    # alerts are not repeated on the next call the same day
    run_call(b, mp, [])
    assert len(b.store.open_alerts()) == 2


def test_cost_alert_below_hard_limit_still_answers(env):
    b, reader, calls, mp = env
    mp.setenv('DAILY_COST_ALERT_USD', '1')
    mp.setenv('DAILY_COST_HARD_LIMIT_USD', '5')
    b.store.call_started('earlier', 'magic-nails'); b.store.call_add_cost('earlier', 1.5)
    run_call(b, mp, [('wait_creates', 1)])
    assert calls == ['accept'] and [a['kind'] for a in b.store.open_alerts()] == ['cost']


def test_response_cost_math():
    # (1000-600)*32 + 600*0.40 + (3000-2500)*4 + 2500*0.40 + 400*64 + 50*24  per 1M
    expected = (400 * 32 + 600 * 0.40 + 500 * 4 + 2500 * 0.40 + 400 * 64 + 50 * 24) / 1e6
    assert abs(response_cost('gpt-realtime-2.1', USAGE) - expected) < 1e-12
    mini = (400 * 10 + 600 * 0.30 + 500 * 0.60 + 2500 * 0.06 + 400 * 20 + 50 * 2.40) / 1e6
    assert abs(response_cost('gpt-realtime-2.1-mini', USAGE) - mini) < 1e-12
    assert response_cost('gpt-realtime-2.1', None) == 0 and response_cost('x', {'input_token_details': {'audio_tokens': -5}}) == 0
    assert abs(transcription_cost('gpt-transcribe', {'type': 'duration', 'seconds': 60}) - 0.0045) < 1e-12
