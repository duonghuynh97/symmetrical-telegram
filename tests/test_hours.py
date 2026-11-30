"""Business hours / holiday rules. Simulated only (no Galaxy)."""
import asyncio
from dataclasses import replace
from datetime import date, timedelta

import pytest

from app.config import Settings
from app.service import BookingService, CallTools


class FixedSlots:
    """Pretend calendar that returns whatever times we give it (like Galaxy would)."""
    def __init__(self, times):
        self.times = times
        self.booked = 0

    async def available(self, *args):
        return list(self.times)

    async def book(self, *args):
        self.booked += 1
        return {'status': 'confirmed', 'reference': 'X', 'source': 'demo'}


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.load(), backend='demo', live=False, phone=False, data_dir=tmp_path)


def svc_with(settings, salon_overrides=None, backend=None):
    s = settings
    if salon_overrides:
        s = replace(settings, salon={**settings.salon, **salon_overrides})
    return BookingService(s, backend=backend)


def run(c):
    return asyncio.run(c)


def next_weekday(b, weekday):
    d = b.now().date() + timedelta(days=1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d.isoformat()


def test_holiday_closed_returns_closed_not_error(settings):
    b = svc_with(settings)
    day = next_weekday(b, 2)
    b2 = svc_with(settings, {'holidays': {day: None}, 'holiday_notes': {day: 'Staff training'}})
    r = run(b2.availability('builder-gel', 'gigi', day))
    assert r['status'] == 'closed' and r['note'] == 'Staff training'


def test_holiday_closed_blocks_prepare(settings):
    b = svc_with(settings)
    day = next_weekday(b, 2)
    b2 = svc_with(settings, {'holidays': {day: None}}, backend=FixedSlots(['11:00']))
    r = run(CallTools(b2).prepare('builder-gel', 'gigi', day, '11:00', 'Test', '2025550100'))
    assert r['status'] == 'closed'


def test_weekly_closed_day(settings):
    b = svc_with(settings)
    day = next_weekday(b, 1)
    hours = {k: v for k, v in settings.salon['hours'].items() if k != '1'}
    b2 = svc_with(settings, {'hours': hours}, backend=FixedSlots(['11:00']))
    assert run(b2.availability('builder-gel', 'gigi', day))['status'] == 'closed'


def test_special_hours_only_remove_times_never_add(settings):
    b = svc_with(settings)
    day = next_weekday(b, 3)
    fake = FixedSlots(['09:00', '10:00', '14:30', '15:00', '16:00'])
    b2 = svc_with(settings, {'holidays': {day: ['10:00', '15:00']}}, backend=fake)
    r = run(b2.availability('builder-gel', 'gigi', day))
    assert r['status'] == 'ok'
    assert r['times'] == ['10:00', '14:30']  # 09:00 before open, 15:00+ at/after close


def test_demo_backend_respects_early_close(settings):
    b = svc_with(settings)
    day = next_weekday(b, 3)
    b2 = svc_with(settings, {'holidays': {day: ['10:00', '15:00']}})
    times = run(b2.availability('builder-gel', 'gigi', day))['times']
    assert times and max(times) <= '14:00'  # 60-min service must end by 15:00


def test_catalog_exposes_holidays(settings):
    b = svc_with(settings, {'holidays': {'2027-07-04': None}})
    assert CallTools(b).catalog()['holidays'] == {'2027-07-04': None}
