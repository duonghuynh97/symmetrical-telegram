// Salon Receptionist dashboard (no external libraries).
const $ = (id) => document.getElementById(id);
let me = null;

async function api(path, opts = {}) {
  const r = await fetch(path, {
    method: opts.method || 'GET',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'dashboard' },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
    credentials: 'same-origin',
  });
  if (r.status === 401) { showLogin(); throw new Error('signed out'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || 'Request failed');
  return data;
}

function esc(s) { const d = document.createElement('div'); d.textContent = s == null ? '' : String(s); return d.innerHTML; }
function fmtDate(d, t) {
  if (!d) return '';
  const dt = new Date(d + 'T' + (t || '00:00'));
  return dt.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' }) +
    (t ? ' at ' + dt.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }) : '');
}
function ago(sec) {
  const m = Math.round((Date.now() / 1000 - sec) / 60);
  return m < 1 ? 'just now' : m < 60 ? m + ' min ago' : m < 1440 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' d ago';
}

function showLogin() { $('app').hidden = true; $('login').hidden = false; }
function showApp() { $('login').hidden = true; $('app').hidden = false; }

$('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault(); $('loginError').textContent = '';
  try {
    me = await api('/api/login', { method: 'POST', body: { email: $('email').value, password: $('password').value } });
    $('password').value = ''; showApp(); refresh();
  } catch (err) { $('loginError').textContent = err.message; }
});
$('logout').addEventListener('click', async () => { await api('/api/logout', { method: 'POST' }).catch(() => {}); showLogin(); });

document.querySelectorAll('.tabs button').forEach((b) => b.addEventListener('click', () => {
  document.querySelectorAll('.tabs button').forEach((x) => x.classList.toggle('active', x === b));
  document.querySelectorAll('.tab').forEach((t) => { t.hidden = t.id !== 'tab-' + b.dataset.tab; });
}));

$('pauseBtn').addEventListener('click', async () => {
  const pausing = $('pauseBtn').dataset.paused !== 'true';
  const msg = pausing ? 'Pause AI bookings now? Callers will be offered a callback instead.' : 'Turn AI bookings back on?';
  if (!confirm(msg)) return;
  try { await api('/api/pause', { method: 'POST', body: { paused: pausing } }); refresh(); } catch (err) { alert(err.message); }
});

async function refresh() {
  try {
    const o = await api('/api/overview');
    $('salonName').textContent = o.salon;
    $('who').textContent = me ? me.email : '';
    $('status').textContent = o.taking_bookings ? (o.booking_mode === 'request' ? 'Taking requests' : 'Taking bookings') : 'Not taking bookings';
    $('status').className = 'pill ' + (o.taking_bookings ? 'on' : 'off');
    $('pauseBtn').dataset.paused = o.bookings_paused;
    $('pauseBtn').textContent = o.bookings_paused ? 'Turn back on' : 'Pause now';
    $('pauseBtn').className = o.bookings_paused ? 'ok' : 'bad';
    $('pauseText').textContent = o.bookings_paused ? 'Paused: the AI offers callbacks instead.' : 'On: the AI can take booking requests.';
    $('nReq').textContent = o.open_requests; $('nCb').textContent = o.open_callbacks; $('nUnk').textContent = o.uncertain_bookings;
    const a = o.accuracy.availability_accuracy; $('acc').textContent = a == null ? '–' : Math.round(a * 100) + '%';
    renderRequests(await api('/api/requests'));
    renderCallbacks(await api('/api/callbacks'));
    renderUncertain(await api('/api/uncertain'));
  } catch (err) { /* signed out or offline */ }
}

function renderRequests(list) {
  const el = $('requests');
  if (!list.length) { el.innerHTML = '<div class="empty">No open booking requests</div>'; return; }
  el.innerHTML = list.map((r) => `
    <div class="item" data-id="${esc(r.id)}">
      <h3>${esc(r.customer_name)} · <a class="tel" href="tel:${esc(r.phone)}">${esc(r.phone)}</a></h3>
      <div>${esc(r.service_label)} with <strong>${esc(r.technician_label)}</strong></div>
      <div><strong>${esc(fmtDate(r.date, r.time))}</strong> <span class="muted small">· requested ${esc(ago(r.created))}</span></div>
      <div class="row">
        <button class="ok" data-act="entered">Entered in Galaxy</button>
        <select data-reason><option value="">Not booked…</option>
          <option value="slot_taken">Time was already taken</option>
          <option value="customer_cancelled">Customer cancelled</option>
          <option value="could_not_reach_customer">Could not reach customer</option>
          <option value="other">Other</option></select>
      </div>
    </div>`).join('');
  el.querySelectorAll('.item').forEach((item) => {
    const id = item.dataset.id;
    item.querySelector('[data-act=entered]').onclick = () => resolveReq(id, { outcome: 'entered' });
    item.querySelector('[data-reason]').onchange = (e) => { if (e.target.value) resolveReq(id, { outcome: 'declined', reason: e.target.value }); };
  });
}
async function resolveReq(id, body) {
  try { await api(`/api/requests/${encodeURIComponent(id)}/resolve`, { method: 'POST', body }); refresh(); } catch (err) { alert(err.message); }
}

function renderCallbacks(list) {
  const el = $('callbacks');
  if (!list.length) { el.innerHTML = '<div class="empty">No callbacks waiting</div>'; return; }
  el.innerHTML = list.map((c) => `
    <div class="item"><h3>${esc(c.name)} · <a class="tel" href="tel:${esc(c.phone)}">${esc(c.phone)}</a></h3>
      <div>${esc(c.reason)}</div><div class="muted small">${esc(ago(c.created))}</div>
      <div class="row"><button class="ok" data-id="${esc(c.id)}">Done</button></div></div>`).join('');
  el.querySelectorAll('button[data-id]').forEach((b) => b.onclick = async () => {
    try { await api(`/api/callbacks/${b.dataset.id}/done`, { method: 'POST' }); refresh(); } catch (err) { alert(err.message); }
  });
}

function renderUncertain(list) {
  const el = $('uncertain');
  if (!list.length) { el.innerHTML = '<div class="empty">Nothing uncertain</div>'; return; }
  el.innerHTML = list.map((u) => {
    let d = {}; try { d = JSON.parse(u.result || '{}'); } catch (e) {}
    return `<div class="item"><h3>${esc(d.service || '')} · ${esc(d.time_local || '')}</h3>
      <div class="muted small">Technician/day: ${esc(u.slot_key)} · phone ending ${esc(d.phone_last4 || '')}</div>
      ${me && me.role === 'owner' ? `<div class="row"><button class="ok" data-fp="${esc(u.fingerprint)}" data-found="1">Found in Galaxy</button>
      <button data-fp="${esc(u.fingerprint)}" data-found="0">Not in Galaxy</button></div>` : '<div class="muted small">Owner must resolve.</div>'}
    </div>`;
  }).join('');
  el.querySelectorAll('button[data-fp]').forEach((b) => b.onclick = async () => {
    const found = b.dataset.found === '1';
    const ref = found ? prompt('Galaxy reference (optional):') || 'verified' : null;
    if (!confirm(found ? 'Confirm you saw this appointment in Galaxy POS?' : 'Confirm it is NOT in Galaxy POS?')) return;
    try { await api(`/api/uncertain/${encodeURIComponent(b.dataset.fp)}/resolve`, { method: 'POST', body: { verified_in_galaxy: true, reference: ref } }); refresh(); }
    catch (err) { alert(err.message); }
  });
}

(async () => {
  try { me = await api('/api/me'); showApp(); refresh(); } catch (e) { showLogin(); }
  setInterval(() => { if (!$('app').hidden) refresh(); }, 20000);
})();
