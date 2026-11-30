"""Booking REQUEST mode (Galaxy read-only + staff requests). Simulated: a fake reader stands in for Galaxy."""
import asyncio
import copy
from dataclasses import replace
from datetime import timedelta

import pytest

from app.backends import GalaxyRequestBackend
from app.config import Settings
from app.galaxy import AvailabilityResult
from app.service import BookingService, CallTools, Invalid


class FakeReader:
    """Behaves like GalaxyReader.available. times[(galaxy_tech, date)] = list of HH:MM."""
    def __init__(self):
        self.times, self.errors, self.calls = {}, set(), []

    async def available(self, service, tech, day):
        self.calls.append((service, tech, day.isoformat()))
        if tech in self.errors:
            return AvailabilityResult('error', service, tech, day.isoformat(), message='boom')
        t = self.times.get((tech, day.isoformat()), [])
        return AvailabilityResult('ok' if t else 'no_times', service, tech, day.isoformat(), list(t))


SALON_PATCH = {
    'services': {'builder-gel': {'label': 'Builder gel manicure', 'galaxy_name': 'Builder Gel FS', 'minutes': 60},
                 'gel-mani': {'label': 'Gel manicure', 'galaxy_name': 'Gel Manicure', 'minutes': 40},
                 'lashes': {'label': 'Volume lashes', 'galaxy_name': 'Volume Lashes', 'minutes': 100}},
    'technicians': {'gigi': {'label': 'Gigi', 'galaxy_name': 'Lily', 'services': ['builder-gel', 'gel-mani']},
                    'dan': {'label': 'Dan', 'galaxy_name': 'DAN', 'services': ['gel-mani']},
                    'kim': {'label': 'Kim', 'galaxy_name': 'KIM', 'services': ['lashes']}},
}


@pytest.fixture
def env(tmp_path):
    base = Settings.load()
    s = replace(base, backend='galaxy_request', live=False, phone=False, data_dir=tmp_path,
                salon={**base.salon, **copy.deepcopy(SALON_PATCH), 'holidays': {}})
    reader = FakeReader()
    b = BookingService(s, backend=GalaxyRequestBackend(s.salon, reader))
    return b, reader


def run(c):
    return asyncio.run(c)


def weekday(b, wd=2):
    d = b.now().date() + timedelta(days=2)
    while d.weekday() != wd:
        d += timedelta(days=1)
    return d.isoformat()


def test_request_happy_path_and_soft_hold(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['10:00', '10:30', '11:00', '11:30', '12:00']
    t = CallTools(b)
    offer = run(t.prepare('builder-gel', 'gigi', day, '11:00', 'Test Caller', '2025550100'))
    assert offer['status'] == 'awaiting_confirmation'
    r = run(t.confirm(offer['token'], True))
    assert r['status'] == 'requested' and r['reference'].startswith('REQ-') and r['source'] == 'request'
    reqs = b.store.open_requests()
    assert len(reqs) == 1 and reqs[0]['details']['customer_name'] == 'Test Caller' and reqs[0]['details']['phone'] == '+12025550100'
    # Galaxy was used with the mapped names, and only read.
    assert all(c[:2] == ('Builder Gel FS', 'Lily') for c in reader.calls)
    # Overlapping times are no longer offered to other callers (60-min service at 11:00 blocks 10:30..11:30).
    times = run(b.availability('builder-gel', 'gigi', day))['times']
    assert times == ['10:00', '12:00']


def test_same_caller_repeat_is_idempotent(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00']
    t = CallTools(b)
    first = run(t.confirm(run(t.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550100'))['token'], True))
    # Staff haven't entered it yet; the same request again (e.g. network retry) must not create a second one.
    fp = b.fingerprint(b.s.salon_id, 'builder-gel', 'gigi', day, '11:00', '+12025550100')
    claimed, prev = b.store.claim_attempt(fp, b.slot_key('gigi', day), {})
    assert not claimed and prev['status'] == 'requested' and prev['reference'] == first['reference']
    assert len(b.store.open_requests()) == 1


def test_two_callers_same_slot(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00']
    a, c = CallTools(b), CallTools(b)
    x = run(a.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550101'))
    y = run(c.prepare('builder-gel', 'gigi', day, '11:00', 'B', '2025550102'))

    async def both():
        return await asyncio.gather(a.confirm(x['token'], True), c.confirm(y['token'], True))
    results = run(both())
    assert sorted(r['status'] for r in results) == ['requested', 'unavailable']
    assert len(b.store.open_requests()) == 1


def test_slot_taken_in_galaxy_before_confirm(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00', '12:00']
    t = CallTools(b)
    offer = run(t.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550100'))
    reader.times[('Lily', day)] = ['12:00']        # someone booked 11:00 at the front desk
    assert run(t.confirm(offer['token'], True))['status'] == 'unavailable'
    assert b.store.open_requests() == [] and b.store.unresolved_attempts() == []


def test_galaxy_error_is_not_ready_never_unknown_or_empty(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00']
    t = CallTools(b)
    offer = run(t.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550100'))
    reader.errors.add('Lily')
    assert run(t.confirm(offer['token'], True))['status'] == 'not_ready'
    assert b.store.unresolved_attempts() == [] and b.store.open_requests() == []
    assert run(b.availability('builder-gel', 'gigi', day))['status'] == 'not_ready'


def test_staff_resolution_releases_soft_hold(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00', '12:00']
    t = CallTools(b)
    run(t.confirm(run(t.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550100'))['token'], True))
    assert '11:00' not in run(b.availability('builder-gel', 'gigi', day))['times']
    fp = b.store.open_requests()[0]['fingerprint']
    with pytest.raises(ValueError):
        b.store.resolve_request(fp, 'declined')            # a reason is required
    assert b.store.resolve_request(fp, 'declined', reason='customer_cancelled')
    assert b.store.open_requests() == []
    assert '11:00' in run(b.availability('builder-gel', 'gigi', day))['times']
    with pytest.raises(ValueError):
        b.store.resolve_request(fp, 'whatever')


def test_request_backend_cannot_claim_confirmed(env):
    """Even if a backend said 'confirmed', request mode must never report a confirmed appointment."""
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00']

    class Liar(GalaxyRequestBackend):
        async def book(self, *a):
            return {'status': 'confirmed', 'reference': 'X', 'source': 'galaxy'}
    b.backend = Liar(b.salon, reader)
    t = CallTools(b)
    r = run(t.confirm(run(t.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550100'))['token'], True))
    assert r['status'] == 'unknown'


def test_any_technician_never_used(env):
    b, reader = env
    b.salon['technicians']['any'] = {'label': 'Any', 'galaxy_name': 'Any Technician', 'services': ['gel-mani']}
    day = weekday(b)
    assert run(b.availability('gel-mani', 'any', day))['status'] == 'not_ready'
    assert not any(c[1] == 'Any Technician' for c in reader.calls)


def test_find_openings_checks_only_qualified_technicians(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['10:00', '11:30', '15:00']
    reader.times[('DAN', day)] = ['11:15', '13:00']
    reader.times[('KIM', day)] = ['11:00']           # KIM does not do gel manicures
    r = run(b.find_openings('gel-mani', day, '11:00'))
    assert r['status'] == 'ok'
    assert {c[1] for c in reader.calls} == {'Lily', 'DAN'}
    assert r['nearest'][:2] == [{'technician': 'dan', 'time_local': '11:15'}, {'technician': 'gigi', 'time_local': '11:30'}]
    assert r['exact_match_technicians'] == [] and r['could_not_check'] == []


def test_find_openings_partial_and_total_failure(env):
    b, reader = env
    day = weekday(b)
    reader.times[('DAN', day)] = ['13:00']
    reader.errors.add('Lily')
    r = run(b.find_openings('gel-mani', day, '11:00'))
    assert r['status'] == 'ok' and r['could_not_check'] == ['gigi'] and 'could not be checked' in r['message']
    reader.errors.add('DAN')
    assert run(b.find_openings('gel-mani', day, '11:00'))['status'] == 'not_ready'


def test_find_openings_none_and_validation(env):
    b, reader = env
    day = weekday(b)
    assert run(b.find_openings('gel-mani', day, '11:00'))['status'] == 'none_available'
    with pytest.raises(Invalid):
        run(b.find_openings('gel-mani', day, '11am'))
    with pytest.raises(Invalid):
        run(b.find_openings('nope', day))


def test_find_openings_via_tool_dispatch(env):
    b, reader = env
    day = weekday(b)
    reader.times[('DAN', day)] = ['13:00']
    r = run(CallTools(b).execute('find_openings', {'service': 'gel-mani', 'date': day, 'preferred_time': '', 'technician': ''}, 't1'))
    assert r['status'] == 'ok' and r['nearest'] == [{'technician': 'dan', 'time_local': '13:00'}]


def test_catalog_reports_request_mode(env):
    b, _ = env
    c = CallTools(b).catalog()
    assert c['booking_mode'] == 'request' and c['booking_enabled'] is True


def test_config_requires_verified_salon_for_request_mode(monkeypatch):
    monkeypatch.setenv('BOOKING_BACKEND', 'galaxy_request')
    with pytest.raises(ValueError):
        Settings.load()


def test_accuracy_report_from_staff_outcomes(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['10:00', '12:00', '14:00']
    fps = []
    for i, tm in enumerate(['10:00', '12:00', '14:00']):
        t = CallTools(b)
        run(t.confirm(run(t.prepare('builder-gel', 'gigi', day, tm, f'C{i}', f'202555010{i}'))['token'], True))
    fps = [r['fingerprint'] for r in b.store.open_requests()]
    b.store.resolve_request(fps[0], 'entered', 'G-1')
    b.store.resolve_request(fps[1], 'declined', reason='slot_taken')
    rep = b.store.accuracy_report()
    assert rep == {'entered': 1, 'slot_taken': 1, 'other_declined': 0, 'open': 1, 'availability_accuracy': 0.5}


def test_staff_only_services_refused(env):
    b, reader = env
    b.salon['services']['custom'] = {'label': 'Custom Design', 'minutes': 15, 'ai_bookable': False}
    b.salon['technicians']['gigi']['services'].append('custom')
    with pytest.raises(Invalid):
        run(b.availability('custom', 'gigi', weekday(b)))


def test_prepare_reuses_recent_check_but_confirm_rechecks_live(env):
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['11:00']
    run(b.find_openings('builder-gel', day, '11:00', technician='gigi'))
    n = len(reader.calls)
    t = CallTools(b)
    offer = run(t.prepare('builder-gel', 'gigi', day, '11:00', 'A', '2025550100'))
    assert offer['status'] == 'awaiting_confirmation' and len(reader.calls) == n      # reused (fast read-back)
    run(t.confirm(offer['token'], True))
    assert len(reader.calls) == n + 1                                                 # live re-check before request


def test_retention_purge_keeps_open_work_and_stats(env):
    import time as _t
    b, reader = env
    day = weekday(b)
    reader.times[('Lily', day)] = ['10:00', '12:00']
    for tm, ph in (('10:00', '2025550101'), ('12:00', '2025550102')):
        t = CallTools(b)
        run(t.confirm(run(t.prepare('builder-gel', 'gigi', day, tm, 'Name ' + tm, ph))['token'], True))
    old, still_open = b.store.open_requests()
    b.store.resolve_request(old['fingerprint'], 'entered', 'G1')
    b.store.callback('m', 'Old Caller', '+12025550111', 'question'); b.store.resolve_callback(1)
    b.store.callback('m', 'Open Caller', '+12025550112', 'question')
    with b.store.db() as c:          # make everything look 100 days old
        c.execute('UPDATE attempts SET created=?', (int(_t.time()) - 100 * 86400,))
        c.execute('UPDATE callbacks SET created=?', (int(_t.time()) - 100 * 86400,))
    out = b.store.purge_personal_data(90)
    assert out['requests'] == 1 and out['callbacks'] == 1
    with b.store.db() as c:
        rows = {r['fingerprint']: r for r in c.execute('SELECT * FROM attempts')}
    assert 'customer_name' not in rows[old['fingerprint']]['result'] and '+1202555' not in rows[old['fingerprint']]['result']
    assert b.store.open_requests()[0]['details']['customer_name'] == 'Name 12:00'      # open work untouched
    assert b.store.open_callbacks()[0]['name'] == 'Open Caller'
    assert b.store.accuracy_report()['entered'] == 1                                   # stats kept
    assert b.store.purge_personal_data(90)['requests'] == 0                            # idempotent
