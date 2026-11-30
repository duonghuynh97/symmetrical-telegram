"""Conservative UI adapter for a verified one-page booking flow.
The real Galaxy UI has NOT been inspected. Adapt this class if its flow differs.
"""
import json
import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

TIME = re.compile(r'(?:[01]\d|2[0-3]):[0-5]\d\Z')

def origin(url):
    u=urlsplit(url)
    if u.username or u.password or not u.netloc:
        return ''
    return f'{u.scheme}://{u.netloc}'

class BrowserBackend:
    REQUIRED=('service','technician','date','load_slots','slots_ready','slots','slot_time_attribute',
              'selected_slot','name','phone','submit','success','success_reference','success_service',
              'success_technician','success_date','success_time')
    def __init__(self, profile, *, live=False, executable='', allow_fixture=False):
        self.p=profile; self.live=live; self.executable=executable
        if not profile.get('approved'):
            raise ValueError('Browser profile must be verified by the owner/developer')
        self.url=profile['url']; self.allowed=set(profile['allowed_origins']); self.s=profile['selectors']
        self.fixture=bool(profile.get('fixture'))
        if self.fixture and not allow_fixture:
            raise ValueError('Fixture profiles are only for local tests')
        if self.fixture:
            if urlsplit(self.url).hostname not in ('127.0.0.1','localhost'):
                raise ValueError('Fixtures must be local')
        elif any(not a.startswith('https://') for a in self.allowed):
            raise ValueError('Real site origins must use HTTPS')
        if origin(self.url) not in self.allowed or not all(self.s.get(k) for k in self.REQUIRED):
            raise ValueError('Profile requires approved URL and complete selectors')
        if not profile['services'] or not profile['technicians']:
            raise ValueError('Map real service and technician IDs to verified option values')

    @asynccontextmanager
    async def page(self):
        async with async_playwright() as pw:
            kwargs={'headless':True}
            if self.executable: kwargs['executable_path']=self.executable
            browser=await pw.chromium.launch(**kwargs)
            try:
                ctx=await browser.new_context(service_workers='block',accept_downloads=False)
                async def route_request(route):
                    if origin(route.request.url) not in self.allowed:
                        await route.abort()
                    else:
                        await route.continue_()
                await ctx.route('**/*',route_request)
                page=await ctx.new_page(); page.set_default_timeout(6000); page.set_default_navigation_timeout(12000)
                await page.goto(self.url,wait_until='domcontentloaded')
                self.assert_origin(page)
                yield page
            finally:
                await browser.close()

    def assert_origin(self,page):
        if origin(page.url) != origin(self.url):
            raise RuntimeError('Unexpected main page origin')

    async def load(self,page,service,tech,day):
        # These actions must be adapted to the actual observed Galaxy workflow.
        await page.locator(self.s['service']).select_option(value=self.p['services'][service])
        await page.locator(self.s['technician']).select_option(value=self.p['technicians'][tech])
        await page.locator(self.s['date']).fill(day)
        await page.locator(self.s['load_slots']).click()
        await page.locator(self.s['slots_ready']).wait_for(state='visible')
        self.assert_origin(page)
        # The ready marker MUST prove results correspond to the requested service/tech/date,
        # not merely that the page was loaded. A real adapter must implement stronger context checks.
        expected={'data-service':self.p['services'][service],'data-technician':self.p['technicians'][tech],'data-date':day}
        ready=page.locator(self.s['slots_ready'])
        for attr,value in expected.items():
            if await ready.get_attribute(attr)!=value:
                raise RuntimeError('Availability context was not verified')
        slots={}
        for loc in await page.locator(self.s['slots']).all():
            if await loc.is_visible() and await loc.is_enabled() and await loc.get_attribute('aria-disabled')!='true':
                t=await loc.get_attribute(self.s['slot_time_attribute'])
                if not t or not TIME.fullmatch(t) or t in slots:
                    raise RuntimeError('Ambiguous or invalid time element')
                slots[t]=loc
        return slots

    async def available(self,service,tech,day):
        async with self.page() as page:
            return sorted(await self.load(page,service,tech,day))

    async def book(self,service,tech,day,start,name,phone):
        if not self.live:
            return {'status':'disabled'}
        clicked=False
        try:
            async with self.page() as page:
                slots=await self.load(page,service,tech,day)
                if start not in slots:
                    return {'status':'unavailable'}
                await slots[start].click()
                if (await page.locator(self.s['selected_slot']).inner_text()).strip()!=start:
                    return {'status':'not_ready'}
                await page.locator(self.s['name']).fill(name)
                await page.locator(self.s['phone']).fill(phone)
                self.assert_origin(page)
                # Once a click is attempted, even a timeout is ambiguous. Never retry it.
                clicked=True
                await page.locator(self.s['submit']).click(timeout=6000)
                await page.locator(self.s['success']).wait_for(state='visible',timeout=10000)
                self.assert_origin(page)
                expected={'success_service':self.p['services'][service],'success_technician':self.p['technicians'][tech],
                          'success_date':day,'success_time':start}
                for key,value in expected.items():
                    if (await page.locator(self.s[key]).inner_text()).strip()!=value:
                        return {'status':'unknown','message':'Booking details could not be verified.'}
                reference=(await page.locator(self.s['success_reference']).inner_text()).strip()
                if not reference or len(reference)>120:
                    return {'status':'unknown','message':'No trustworthy confirmation reference.'}
                return {'status':'confirmed','reference':reference,'source':'fixture' if self.fixture else 'galaxy'}
        except Exception:
            return {'status':'unknown' if clicked else 'not_ready','message':'Staff verification required.'}
