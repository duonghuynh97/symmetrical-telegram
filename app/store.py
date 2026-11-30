"""SQLite persistence. One deployment/worker, persistent private volume."""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self.db() as c:
            c.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS attempts(
                    fingerprint TEXT PRIMARY KEY, slot_key TEXT NOT NULL,
                    status TEXT NOT NULL, result TEXT, created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS callbacks(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, salon TEXT NOT NULL,
                    name TEXT NOT NULL, phone TEXT NOT NULL, reason TEXT NOT NULL,
                    created INTEGER NOT NULL, resolved INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS users(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'staff', created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, updated INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL,
                    actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT);
                CREATE TABLE IF NOT EXISTS call_log(
                    call_id TEXT PRIMARY KEY, salon TEXT NOT NULL, started INTEGER NOT NULL, ended INTEGER,
                    caller_hash TEXT, outcome TEXT, flags TEXT NOT NULL DEFAULT '[]', tools TEXT NOT NULL DEFAULT '[]',
                    responses INTEGER NOT NULL DEFAULT 0, cost_usd REAL NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS idx_call_log_started ON call_log(started);
                CREATE TABLE IF NOT EXISTS alerts(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, kind TEXT NOT NULL,
                    message TEXT NOT NULL, dedupe TEXT UNIQUE, acknowledged INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS push_subs(
                    endpoint TEXT PRIMARY KEY, keys TEXT NOT NULL, email TEXT NOT NULL,
                    created INTEGER NOT NULL, last_sent INTEGER);
                CREATE TABLE IF NOT EXISTS demo_bookings(
                    id TEXT PRIMARY KEY, salon TEXT, technician TEXT, day TEXT,
                    start INTEGER, end INTEGER);
            ''')

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=5)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def claim_call(self, call_id):
        with self.db() as c:
            return c.execute('INSERT OR IGNORE INTO calls VALUES (?,?)',(call_id,int(time.time()))).rowcount == 1

    def claim_attempt(self, fingerprint, slot_key, details=None):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT status,result FROM attempts WHERE fingerprint=?',(fingerprint,)).fetchone()
            if row:
                if row['status'] in ('confirmed', 'requested'):
                    # Same caller, same appointment: return the original outcome (idempotent), never submit twice.
                    return False, {k:v for k,v in json.loads(row['result']).items() if k in ('status','reference','source','message')}
                if row['status'] in ('entered', 'declined'):
                    return False, {'status':'requested','message':'This request was already handled by the salon team.'}
                return False, {'status':'unknown','message':'Previous attempt must be reviewed; do not retry.'}
            # An uncertain booking blocks the technician/day, including overlapping starts.
            row = c.execute("SELECT 1 FROM attempts WHERE slot_key=? AND status IN ('pending','unknown')",(slot_key,)).fetchone()
            if row:
                return False, {'status':'unknown','message':'This technician/day needs staff verification.'}
            c.execute('INSERT INTO attempts VALUES (?,?,?,?,?)',(fingerprint,slot_key,'pending',json.dumps(details or {}),int(time.time())))
            return True, None

    def finish_attempt(self, fingerprint, result):
        with self.db() as c:
            if result['status'] in ('unavailable','disabled','not_ready'):
                # Adapter explicitly proved it never submitted.
                c.execute('DELETE FROM attempts WHERE fingerprint=?',(fingerprint,))
            else:
                previous=c.execute('SELECT result FROM attempts WHERE fingerprint=?',(fingerprint,)).fetchone()
                details=json.loads(previous['result']) if previous and previous['result'] else {}
                c.execute('UPDATE attempts SET status=?,result=? WHERE fingerprint=?',
                          (result['status'],json.dumps({**details,**result}),fingerprint))


    def requested_intervals(self, slot_key):
        """Start/end minutes of booking REQUESTS not yet handled by staff for one technician/day.
        Used only to avoid offering the same time to two callers; Galaxy stays the source of truth."""
        out = []
        with self.db() as c:
            for r in c.execute("SELECT result FROM attempts WHERE slot_key=? AND status='requested'", (slot_key,)):
                d = json.loads(r['result'] or '{}')
                if 'start_min' in d and 'end_min' in d:
                    out.append((d['start_min'], d['end_min']))
        return out

    def open_requests(self):
        with self.db() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM attempts WHERE status='requested' ORDER BY created")]
        for r in rows:
            r['details'] = json.loads(r.pop('result') or '{}')
        return rows

    REQUEST_REASONS = ('slot_taken', 'customer_cancelled', 'could_not_reach_customer', 'other')

    def resolve_request(self, fingerprint, outcome, reference=None, reason=None):
        """Staff action after handling a request in Galaxy POS: outcome 'entered' or 'declined'.
        For 'declined', reason 'slot_taken' means Galaxy's website showed a time that was NOT really free;
        that feeds the accuracy report."""
        if outcome not in ('entered', 'declined'):
            raise ValueError('outcome must be entered or declined')
        if outcome == 'declined' and reason not in self.REQUEST_REASONS:
            raise ValueError(f'reason must be one of {self.REQUEST_REASONS}')
        with self.db() as c:
            row = c.execute("SELECT result FROM attempts WHERE fingerprint=? AND status='requested'", (fingerprint,)).fetchone()
            if not row:
                return False
            d = {**json.loads(row['result'] or '{}'), 'staff_outcome': outcome, 'galaxy_reference': reference,
                 'decline_reason': reason, 'resolved_at': int(time.time())}
            c.execute('UPDATE attempts SET status=?, result=? WHERE fingerprint=?', (outcome, json.dumps(d), fingerprint))
            return True

    def accuracy_report(self):
        """How often the online availability matched the real POS calendar, judged by staff when entering requests."""
        counts = {'entered': 0, 'slot_taken': 0, 'other_declined': 0, 'open': 0}
        with self.db() as c:
            for r in c.execute("SELECT status, result FROM attempts WHERE status IN ('requested','entered','declined')"):
                if r['status'] == 'requested': counts['open'] += 1
                elif r['status'] == 'entered': counts['entered'] += 1
                elif json.loads(r['result'] or '{}').get('decline_reason') == 'slot_taken': counts['slot_taken'] += 1
                else: counts['other_declined'] += 1
        judged = counts['entered'] + counts['slot_taken']
        counts['availability_accuracy'] = round(counts['entered'] / judged, 3) if judged else None
        return counts

    def resolve_attempt(self, fingerprint, reference=None):
        # Manual operator action ONLY after inspecting Galaxy.
        with self.db() as c:
            row=c.execute("SELECT result FROM attempts WHERE fingerprint=? AND status IN ('pending','unknown')",(fingerprint,)).fetchone()
            if not row: return False
            if reference:
                result={**json.loads(row['result'] or '{}'),'status':'confirmed','reference':reference,'source':'galaxy'}
                c.execute("UPDATE attempts SET status='confirmed',result=? WHERE fingerprint=?",(json.dumps(result),fingerprint))
            else:
                c.execute('DELETE FROM attempts WHERE fingerprint=?',(fingerprint,))
            return True

    # ---- staff accounts (scrypt password hashes) ----
    @staticmethod
    def hash_password(password, salt=None):
        import hashlib, secrets as _s
        if not isinstance(password, str) or len(password) < 10:
            raise ValueError('Password must be at least 10 characters')
        salt = salt or _s.token_bytes(16)
        h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return 'scrypt$' + salt.hex() + '$' + h.hex()

    @staticmethod
    def check_password(password, stored):
        import hmac as _h
        try:
            _, salt, h = stored.split('$')
            return _h.compare_digest(Store.hash_password(password, bytes.fromhex(salt)).split('$')[2], h)
        except (ValueError, AttributeError):
            return False

    def create_user(self, email, password, role='staff'):
        if role not in ('owner', 'staff'):
            raise ValueError('role must be owner or staff')
        with self.db() as c:
            c.execute('INSERT INTO users(email,password_hash,role,created) VALUES (?,?,?,?)',
                      (email.strip().lower(), self.hash_password(password), role, int(time.time())))

    def authenticate(self, email, password):
        with self.db() as c:
            row = c.execute('SELECT * FROM users WHERE email=?', ((email or '').strip().lower(),)).fetchone()
        if row and self.check_password(password, row['password_hash']):
            return {'email': row['email'], 'role': row['role']}
        Store.check_password(password or 'x' * 10, 'scrypt$' + '00' * 16 + '$' + '00' * 32)  # similar timing
        return None

    def user_count(self):
        with self.db() as c:
            return c.execute('SELECT COUNT(*) FROM users').fetchone()[0]

    # ---- runtime settings (emergency switch) and audit trail ----
    def get_setting(self, key, default=None):
        with self.db() as c:
            row = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(row['value']) if row else default

    def set_setting(self, key, value, actor='system'):
        with self.db() as c:
            c.execute('INSERT INTO settings(key,value,updated) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated',
                      (key, json.dumps(value), int(time.time())))
            c.execute('INSERT INTO audit(at,actor,action,detail) VALUES (?,?,?,?)', (int(time.time()), actor, 'set:' + key, json.dumps(value)))

    def audit(self, actor, action, detail=None):
        with self.db() as c:
            c.execute('INSERT INTO audit(at,actor,action,detail) VALUES (?,?,?,?)', (int(time.time()), actor, action, json.dumps(detail)))

    def recent_audit(self, limit=50):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT ?', (limit,))]

    # ---- call log (no audio, no transcripts) ----
    def call_started(self, call_id, salon, caller_hash=None):
        with self.db() as c:
            c.execute('INSERT OR IGNORE INTO call_log(call_id,salon,started,caller_hash) VALUES (?,?,?,?)',
                      (call_id, salon, int(time.time()), caller_hash))

    def call_add_cost(self, call_id, usd, response=True):
        with self.db() as c:
            c.execute('UPDATE call_log SET cost_usd=cost_usd+?, responses=responses+? WHERE call_id=?',
                      (max(0.0, float(usd)), 1 if response else 0, call_id))

    def call_note(self, call_id, tool=None, flag=None):
        """Record which tools ran and what happened (booked/requested/callback/transfer/...)."""
        with self.db() as c:
            row = c.execute('SELECT flags,tools FROM call_log WHERE call_id=?', (call_id,)).fetchone()
            if not row:
                return
            flags, tools = json.loads(row['flags']), json.loads(row['tools'])
            if tool and tool not in tools: tools.append(tool)
            if flag and flag not in flags: flags.append(flag)
            c.execute('UPDATE call_log SET flags=?, tools=? WHERE call_id=?', (json.dumps(flags), json.dumps(tools), call_id))

    def call_ended(self, call_id, outcome=None):
        with self.db() as c:
            row = c.execute('SELECT flags FROM call_log WHERE call_id=?', (call_id,)).fetchone()
            if not row:
                return
            flags = json.loads(row['flags'])
            if not outcome:
                for f in ('booked', 'requested', 'transferred', 'callback', 'uncertain', 'failed'):
                    if f in flags: outcome = f; break
                else:
                    outcome = 'info_only'
            c.execute('UPDATE call_log SET ended=COALESCE(ended,?), outcome=COALESCE(outcome,?) WHERE call_id=?',
                      (int(time.time()), outcome, call_id))

    def recent_calls(self, limit=100):
        with self.db() as c:
            rows = [dict(r) for r in c.execute('SELECT * FROM call_log ORDER BY started DESC LIMIT ?', (limit,))]
        for r in rows:
            r['flags'], r['tools'] = json.loads(r['flags']), json.loads(r['tools'])
            r['duration_s'] = (r['ended'] - r['started']) if r['ended'] else None
            r.pop('caller_hash', None)
        return rows

    def recently_transferred(self, caller_hash, seconds):
        """Loop guard: was this caller transferred to staff within the last `seconds`?"""
        with self.db() as c:
            for r in c.execute('SELECT flags FROM call_log WHERE caller_hash=? AND started>=?',
                               (caller_hash, int(time.time()) - seconds)):
                if 'transferred' in json.loads(r['flags']):
                    return True
        return False

    def cost_since(self, since_epoch):
        with self.db() as c:
            return float(c.execute('SELECT COALESCE(SUM(cost_usd),0) FROM call_log WHERE started>=?', (since_epoch,)).fetchone()[0])

    def call_stats_since(self, since_epoch):
        with self.db() as c:
            rows = [dict(r) for r in c.execute('SELECT * FROM call_log WHERE started>=?', (since_epoch,))]
        done = [r for r in rows if r['ended']]
        flags = [json.loads(r['flags']) for r in rows]
        return {'calls': len(rows),
                'avg_duration_s': round(sum(r['ended'] - r['started'] for r in done) / len(done)) if done else None,
                'requests': sum('requested' in f for f in flags), 'booked': sum('booked' in f for f in flags),
                'transfers': sum('transferred' in f for f in flags), 'callbacks': sum('callback' in f for f in flags),
                'failed_booking_attempts': sum(('uncertain' in f) or ('failed' in f) for f in flags),
                'cost_usd': round(sum(r['cost_usd'] for r in rows), 2)}

    # ---- alerts for staff/owner ----
    def add_alert(self, kind, message, dedupe=None):
        """Returns True if a new alert was created (dedupe key prevents repeats, e.g. one cost alert per day)."""
        with self.db() as c:
            return c.execute('INSERT OR IGNORE INTO alerts(at,kind,message,dedupe) VALUES (?,?,?,?)',
                             (int(time.time()), kind, message, dedupe)).rowcount == 1

    def open_alerts(self):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT id,at,kind,message FROM alerts WHERE acknowledged=0 ORDER BY id DESC')]

    def ack_alert(self, ident):
        with self.db() as c:
            return c.execute('UPDATE alerts SET acknowledged=1 WHERE id=? AND acknowledged=0', (ident,)).rowcount == 1

    # ---- phone notification subscriptions ----
    def save_push_sub(self, endpoint, keys, email):
        with self.db() as c:
            c.execute('INSERT INTO push_subs(endpoint,keys,email,created) VALUES (?,?,?,?) '
                      'ON CONFLICT(endpoint) DO UPDATE SET keys=excluded.keys, email=excluded.email',
                      (endpoint, json.dumps(keys), email, int(time.time())))

    def push_subs(self):
        with self.db() as c:
            rows = [dict(r) for r in c.execute('SELECT endpoint,keys,email FROM push_subs')]
        for r in rows:
            r['keys'] = json.loads(r['keys'])
        return rows

    def push_sent(self, endpoint):
        with self.db() as c:
            c.execute('UPDATE push_subs SET last_sent=? WHERE endpoint=?', (int(time.time()), endpoint))

    def delete_push_sub(self, endpoint):
        with self.db() as c:
            c.execute('DELETE FROM push_subs WHERE endpoint=?', (endpoint,))

    def push_sub_count(self, email=None):
        with self.db() as c:
            if email:
                return c.execute('SELECT COUNT(*) FROM push_subs WHERE email=?', (email,)).fetchone()[0]
            return c.execute('SELECT COUNT(*) FROM push_subs').fetchone()[0]

    # ---- backups ----
    def backup(self, folder, keep=14):
        """Consistent copy of the live database (SQLite online backup), newest `keep` copies retained."""
        import sqlite3 as _sq
        folder = Path(folder); folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest = folder / time.strftime('reception-%Y%m%d-%H%M%S.sqlite3')
        src = _sq.connect(self.path); dst = _sq.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close(); src.close()
        os.chmod(dest, 0o600)
        for old in sorted(folder.glob('reception-*.sqlite3'))[:-keep]:
            old.unlink()
        return dest

    def ready(self):
        with self.db() as c:
            c.execute('SELECT 1').fetchone()
        return True

    # ---- privacy: data retention ----
    def purge_personal_data(self, days):
        """Erase customer names/phone numbers older than `days` from HANDLED records; keep anonymous stats.
        Open requests, open callbacks and uncertain bookings are never touched (staff still need them)."""
        cutoff = int(time.time()) - int(days) * 86400
        out = {'requests': 0, 'callbacks': 0, 'calls': 0}
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            for r in c.execute("SELECT fingerprint,result FROM attempts WHERE created<? AND status IN "
                               "('entered','declined','confirmed')", (cutoff,)).fetchall():
                d = json.loads(r['result'] or '{}')
                if any(k in d for k in ('customer_name', 'phone')):
                    for k in ('customer_name', 'phone'):
                        d.pop(k, None)
                    c.execute('UPDATE attempts SET result=? WHERE fingerprint=?', (json.dumps(d), r['fingerprint']))
                    out['requests'] += 1
            out['callbacks'] = c.execute("UPDATE callbacks SET name='[removed]', phone='[removed]' "
                                         "WHERE resolved=1 AND created<? AND phone!='[removed]'", (cutoff,)).rowcount
            out['calls'] = c.execute('UPDATE call_log SET caller_hash=NULL WHERE started<? AND caller_hash IS NOT NULL',
                                     (cutoff,)).rowcount
            c.execute('DELETE FROM audit WHERE at<?', (int(time.time()) - 365 * 86400,))
        return out

    def open_callbacks(self):
        return self.pending_callbacks()

    def callback(self, salon, name, phone, reason):
        with self.db() as c:
            return c.execute('INSERT INTO callbacks(salon,name,phone,reason,created) VALUES (?,?,?,?,?)',
                             (salon,name,phone,reason,int(time.time()))).lastrowid

    def pending_callbacks(self):
        with self.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM callbacks WHERE resolved=0 ORDER BY created')]

    def unresolved_attempts(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT * FROM attempts WHERE status IN ('pending','unknown') ORDER BY created")]

    def resolve_callback(self, ident):
        with self.db() as c:
            return c.execute('UPDATE callbacks SET resolved=1 WHERE id=? AND resolved=0',(ident,)).rowcount == 1

    def demo_intervals(self, salon, tech, day):
        with self.db() as c:
            return [(r['start'],r['end']) for r in c.execute('SELECT start,end FROM demo_bookings WHERE salon=? AND technician=? AND day=?',(salon,tech,day))]

    def demo_insert(self, ref, salon, tech, day, start, end):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT 1 FROM demo_bookings WHERE salon=? AND technician=? AND day=? AND start<? AND end>?',(salon,tech,day,end,start)).fetchone():
                return False
            c.execute('INSERT INTO demo_bookings VALUES (?,?,?,?,?,?)',(ref,salon,tech,day,start,end))
            return True
