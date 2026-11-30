"""Galaxy reader tests against a LOCAL REPLICA of the real page structure observed on
booking.galaxyaccess.us on 2026-11-30 (roles, class names, dialogs, data-timestamp calendar,
POST /booking/get-time-slots). No real Galaxy access, no customer data. Simulated/local fixture only.
"""
import asyncio
import json
import threading
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import pytest

from app.galaxy import GalaxyReader, GalaxySite, to_24h

TZ = ZoneInfo("America/New_York")

PAGE = r"""<!doctype html><html><head><title>Booking Online - xPOS Salon</title></head><body>
<main>
 <input id="date" placeholder="EEEE, DD MMMM YYYY" readonly>
 <input id="svc" placeholder="Service" readonly>
 <input id="tech" placeholder="Technician" readonly>
 <button id="next">Next Step</button>
 <div id="step2"></div>
</main>
<div id="dlg"></div>
<script>
const CATS = {"MANICURE & PEDICURE": [["Gel Manicure",40,42],["Spa Manicure",40,40]],
              "PEDICURE": [["Deluxe Pedicure",50,55]]};
const TECHS = ["Any Technician","DAN","Lily"];
let state = {svc:"", tech:"", date:null};
const $ = id => document.getElementById(id);
const fmt = d => d.toLocaleDateString('en-GB',{weekday:'short',day:'2-digit',month:'short',year:'numeric',timeZone:'America/New_York'}).replace(/^(\w+) /,'$1, ');
function setDate(d){ state.date=d; $('date').value = fmt(d); }
setDate(new Date(window.TODAY_TS));
function closeDlg(){ $('dlg').innerHTML=''; }
$('svc').onclick = () => {
  $('dlg').innerHTML = '<div role="dialog"><span>Select Service</span><ul>' +
    Object.keys(CATS).map(c=>`<li role="listitem" data-c="${c}">${c}</li>`).join('') + '</ul><div id="rows"></div></div>';
  document.querySelectorAll('[data-c]').forEach(li => li.onclick = () => {
    $('rows').innerHTML = CATS[li.dataset.c].map(([n,m,p]) =>
      `<div class="box-item-click"><span>${n}</span><div><span>${m} mins</span><span>|</span><span>$${p.toFixed(2)}</span></div></div>`).join('');
    document.querySelectorAll('.box-item-click').forEach(r => r.onclick = () => {
      const n = r.querySelector('span').innerText, m = CATS[li.dataset.c].find(x=>x[0]==n)[1];
      state.svc = n; $('svc').value = `${n} - ${m} mins`; closeDlg(); });
  });
};
$('tech').onclick = () => {
  $('dlg').innerHTML = '<div role="dialog"><span>Select Technician</span>' +
    TECHS.map(t=>`<div class="box-item-click-employee"><span>${t}</span></div>`).join('') + '</div>';
  document.querySelectorAll('.box-item-click-employee').forEach(c => c.onclick = () => {
    state.tech = c.innerText.trim(); $('tech').value = state.tech; closeDlg(); });
};
async function loadSlots(){
  const r = await fetch('/booking/get-time-slots', {method:'POST', body: JSON.stringify({svc:state.svc, tech:state.tech, ts: state.date.getTime()})});
  const v = await r.json();
  const shownSvc = v.wrong_details ? 'Spa Manicure' : state.svc;
  $('step2').innerHTML = '<div class="box-time-booking"><span>Morning</span><div>' +
    v.times.map((t,i)=>`<div class="MuiGrid-root MuiGrid-item ${v.odd_style && i==0 ? 'slot-disabled':''}"><span class="lbl">${t}</span></div>`).join('') +
    `</div></div><div class="card-detail-service"><span>Booking Details</span><span>${shownSvc}</span><span>${state.tech}</span></div>`;
  $('date').onclick = openCal;
}
$('next').onclick = loadSlots;
function openCal(){
  let month = new Date(state.date.getTime());
  const render = () => {
    const y = month.getFullYear(), mo = month.getMonth(), days = new Date(y, mo+1, 0).getDate();
    let cells = '';
    for (let d=1; d<=days; d++){
      const ts = Date.UTC(y, mo, d) + window.OFFSET_MS;   // local midnight in salon TZ (fixed offset in test)
      const disabled = window.CLOSED.includes(ts) ? 'disabled' : '';
      cells += `<button role="gridcell" data-timestamp="${ts}" ${disabled}>${d}</button>`;
    }
    $('dlg').innerHTML = `<div role="dialog"><button id="nm" aria-label="Next month">&gt;</button><div role="grid">${cells}</div></div>`;
    $('nm').onclick = () => { month = new Date(y, mo+1, 1); render(); };
    document.querySelectorAll('[role=gridcell]').forEach(b => b.onclick = () => { setDate(new Date(+b.dataset.timestamp)); closeDlg(); loadSlots(); });
  };
  render();
}
</script></body></html>"""


def local_midnight_ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp() * 1000)


@pytest.fixture
def galaxy_replica():
    today = datetime.now(TZ).date()
    # Fixed UTC offset for the replica's calendar (EST, -5h). Pick dates in winter to keep it exact.
    state = {"times": {}, "closed": [], "wrong_details": False, "odd_style": False, "slot_requests": 0}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            html = PAGE.replace("window.TODAY_TS", str(local_midnight_ms(today)))
            html = html.replace("window.OFFSET_MS", str(5 * 3600 * 1000))
            html = html.replace("window.CLOSED", json.dumps(state["closed"]))
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            self.wfile.write(html.encode())

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["slot_requests"] += 1
            day = datetime.fromtimestamp(body["ts"] / 1000, TZ).date().isoformat()
            times = state["times"].get((body["tech"], day), [])
            out = {"times": times, "wrong_details": state["wrong_details"], "odd_style": state["odd_style"]}
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps(out).encode())

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    url = f"http://127.0.0.1:{srv.server_port}/magicnails"
    import os
    reader = GalaxyReader(GalaxySite(url, allowed_hosts=("127.0.0.1",)), executable=os.getenv("BROWSER_EXECUTABLE", ""),
                          _local_fixture=True)
    try:
        yield reader, state
    finally:
        srv.shutdown(); srv.server_close(); t.join()


def winter_day(offset_weeks=1):
    """A future date in Dec-Feb (fixed EST offset) at least a few days out."""
    d = datetime.now(TZ).date() + timedelta(days=3)
    while d.month not in (12, 1, 2):
        d += timedelta(days=1)
    return d + timedelta(weeks=offset_weeks - 1)


def run(c):
    return asyncio.run(c)


def test_to_24h():
    assert to_24h("10:15 AM") == "10:15" and to_24h("12:00 PM") == "12:00"
    assert to_24h("12:30 AM") == "00:30" and to_24h("05:45 PM") == "17:45" and to_24h("1:05 pm") == "13:05"
    for bad in ["13:00 PM", "10:61 AM", "noon", "10:15"]:
        with pytest.raises(ValueError):
            to_24h(bad)


def test_real_site_rules():
    with pytest.raises(ValueError):
        GalaxyReader(GalaxySite("http://booking.galaxyaccess.us/magicnails"))
    with pytest.raises(ValueError):
        GalaxyReader(GalaxySite("https://evil.example.com/magicnails"))
    with pytest.raises(ValueError):
        GalaxyReader(GalaxySite("https://example.com/x", allowed_hosts=("example.com",)), _local_fixture=True)


def test_reads_times_for_requested_date(galaxy_replica):
    reader, st = galaxy_replica
    day = winter_day()
    st["times"][("Lily", day.isoformat())] = ["10:00 AM", "10:15 AM", "02:30 PM"]
    st["times"][("DAN", day.isoformat())] = ["11:00 AM"]
    r = run(reader.available("Gel Manicure", "Lily", day))
    assert r.status == "ok", r.message
    assert r.times == ["10:00", "10:15", "14:30"] and r.date == day.isoformat()


def test_service_in_another_category(galaxy_replica):
    reader, st = galaxy_replica
    day = winter_day()
    st["times"][("DAN", day.isoformat())] = ["11:00 AM"]
    r = run(reader.available("Deluxe Pedicure", "DAN", day))
    assert r.status == "ok" and r.times == ["11:00"], r.message


def test_no_times_is_not_an_error(galaxy_replica):
    reader, _ = galaxy_replica
    r = run(reader.available("Gel Manicure", "Lily", winter_day()))
    assert r.status == "no_times" and r.times == []


def test_disabled_calendar_date(galaxy_replica):
    reader, st = galaxy_replica
    day = winter_day(2)
    st["closed"].append(local_midnight_ms(day))
    r = run(reader.available("Gel Manicure", "Lily", day))
    assert r.status == "date_unavailable"


def test_unknown_service_and_technician(galaxy_replica):
    reader, _ = galaxy_replica
    assert run(reader.available("Mystery Service", "Lily", winter_day())).status == "not_found"
    assert run(reader.available("Gel Manicure", "Nobody", winter_day())).status == "not_found"


def test_mismatched_booking_details_is_error_not_times(galaxy_replica):
    reader, st = galaxy_replica
    day = winter_day()
    st["times"][("Lily", day.isoformat())] = ["10:00 AM"]
    st["wrong_details"] = True
    r = run(reader.available("Gel Manicure", "Lily", day))
    assert r.status == "error" and r.times == []


def test_unmapped_slot_style_is_error_not_guess(galaxy_replica):
    """If some slots look different (maybe 'unavailable'), refuse to guess."""
    reader, st = galaxy_replica
    day = winter_day()
    st["times"][("Lily", day.isoformat())] = ["10:00 AM", "10:15 AM"]
    st["odd_style"] = True
    r = run(reader.available("Gel Manicure", "Lily", day))
    assert r.status == "error" and "Unmapped slot styles" in r.message and r.times == []


def test_parallel_checks(galaxy_replica):
    reader, st = galaxy_replica
    day = winter_day()
    for t in ("Lily", "DAN"):
        st["times"][(t, day.isoformat())] = ["10:00 AM"]

    async def both():
        return await asyncio.gather(reader.available("Gel Manicure", "Lily", day),
                                    reader.available("Gel Manicure", "DAN", day))
    a, b = run(both())
    assert a.status == b.status == "ok"


def test_reader_blocks_unknown_write_requests(galaxy_replica):
    """The reader may only send the page's known read requests; anything else is blocked."""
    reader, st = galaxy_replica
    reader.allowed_write_paths = set()          # pretend get-time-slots is unknown
    day = winter_day()
    st["times"][("Lily", day.isoformat())] = ["10:00 AM"]
    r = run(reader.available("Gel Manicure", "Lily", day))
    assert r.status == "error" and st["slot_requests"] == 0
    assert reader.write_log and all(w["blocked"] for w in reader.write_log)


def test_browser_reuse_isolated_sessions(galaxy_replica):
    """One shared browser, several checks (sequential and parallel), then a clean shutdown."""
    reader, st = galaxy_replica
    reader.reuse_browser = True
    day = winter_day()
    st["times"][("Lily", day.isoformat())] = ["10:00 AM"]
    st["times"][("DAN", day.isoformat())] = ["11:00 AM"]

    async def scenario():
        try:
            a = await reader.available("Gel Manicure", "Lily", day)
            b, c = await asyncio.gather(reader.available("Gel Manicure", "DAN", day),
                                        reader.available("Gel Manicure", "Lily", day))
            first_browser = reader._br
            d = await reader.available("Gel Manicure", "DAN", day)
            return a, b, c, d, first_browser is reader._br
        finally:
            await reader.close()
    a, b, c, d, same = run(scenario())
    assert [x.times for x in (a, b, c, d)] == [["10:00"], ["11:00"], ["10:00"], ["11:00"]] and same
