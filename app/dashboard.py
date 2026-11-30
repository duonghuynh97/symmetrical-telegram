"""Staff/owner dashboard: JSON API + a small mobile-friendly web page (app/static/).

Security:
- Login with email + password (scrypt hashes in SQLite). Create accounts with
  `python -m app.admin create-user EMAIL --role owner|staff` (password typed privately).
- Signed, expiring session cookie (HttpOnly, SameSite=Strict, Secure when DASHBOARD_SECURE_COOKIES=true).
- State-changing requests must send header `X-Requested-With: dashboard` (blocks cross-site form posts).
- Login attempts are rate-limited. Strict security headers (CSP, no framing).
- Staff can handle requests/callbacks and PAUSE bookings; only the owner can resume or reconcile uncertain bookings.
"""
from __future__ import annotations

import os
import re
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.routing import DEFAULT_MODE, MODES, salon_open, transfer_target
from app.usage import limits as _limits

STATIC = Path(__file__).resolve().parent / "static"
SESSION_SECONDS = 12 * 3600
_FALLBACK_SECRET = secrets.token_hex(32)   # dev only: sessions reset on restart


def _serializer() -> URLSafeTimedSerializer:
    secret = os.getenv("DASHBOARD_SECRET") or _FALLBACK_SECRET
    return URLSafeTimedSerializer(secret, salt="dashboard-session")


class LoginLimiter:
    """At most `limit` failed attempts per key in `window` seconds."""
    def __init__(self, limit=5, window=300):
        self.limit, self.window, self.fails = limit, window, {}

    def blocked(self, key):
        now = time.time()
        self.fails[key] = [t for t in self.fails.get(key, []) if now - t < self.window]
        return len(self.fails[key]) >= self.limit

    def fail(self, key):
        self.fails.setdefault(key, []).append(time.time())


def build_router(get_booking) -> APIRouter:
    r = APIRouter()
    limiter = LoginLimiter()

    def store():
        return get_booking().store

    def current_user(request: Request) -> dict:
        tok = request.cookies.get("sid")
        if not tok:
            raise HTTPException(401, "Not signed in")
        try:
            return _serializer().loads(tok, max_age=SESSION_SECONDS)
        except (BadSignature, SignatureExpired):
            raise HTTPException(401, "Session expired")

    def csrf(request: Request):
        if request.headers.get("x-requested-with") != "dashboard":
            raise HTTPException(403, "Missing request header")

    def owner(user=Depends(current_user)):
        if user.get("role") != "owner":
            raise HTTPException(403, "Owner only")
        return user

    # ---------- page ----------
    @r.get("/dashboard")
    async def page():
        return FileResponse(STATIC / "dashboard.html")

    # Service worker, app manifest and icons must live under /dashboard (scope) for phone notifications.
    @r.get("/dashboard/sw.js")
    async def sw():
        return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Service-Worker-Allowed": "/dashboard"})

    @r.get("/dashboard/manifest.webmanifest")
    async def manifest():
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    @r.get("/dashboard/icon-{size}.png")
    async def icon(size: int):
        if size not in (192, 512):
            raise HTTPException(404)
        return FileResponse(STATIC / f"icon-{size}.png", media_type="image/png")

    @r.get("/dashboard/static/{name}")
    async def static(name: str):
        if not re.fullmatch(r"[a-z]+\.(js|css)", name) or not (STATIC / name).exists():
            raise HTTPException(404)
        return FileResponse(STATIC / name)

    # ---------- auth ----------
    @r.post("/api/login", dependencies=[Depends(csrf)])
    async def login(request: Request, response: Response):
        body = await request.json()
        email, password = str(body.get("email", ""))[:200], str(body.get("password", ""))[:200]
        key = f"{request.client.host if request.client else '?'}|{email.lower()}"
        if limiter.blocked(key):
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
        user = store().authenticate(email, password)
        if not user:
            limiter.fail(key)
            raise HTTPException(401, "Wrong email or password")
        response.set_cookie("sid", _serializer().dumps(user), max_age=SESSION_SECONDS, httponly=True,
                            samesite="strict", secure=os.getenv("DASHBOARD_SECURE_COOKIES", "false") == "true")
        store().audit(user["email"], "login")
        return {"email": user["email"], "role": user["role"]}

    @r.post("/api/logout", dependencies=[Depends(csrf)])
    async def logout(response: Response):
        response.delete_cookie("sid")
        return {"ok": True}

    @r.get("/api/me")
    async def me(user=Depends(current_user)):
        return user

    # ---------- overview ----------
    @r.get("/api/overview")
    async def overview(user=Depends(current_user)):
        b = get_booking()
        st = b.store
        return {
            "salon": b.salon["name"],
            "booking_mode": "request" if b.request_mode else ("demo" if b.s.backend == "demo" else b.s.backend),
            "phone_enabled": b.s.phone,
            "bookings_paused": b.paused,
            "taking_bookings": b.can_finalize,
            "open_requests": len(st.open_requests()),
            "open_callbacks": len(st.open_callbacks()),
            "uncertain_bookings": len(st.unresolved_attempts()),
            "accuracy": st.accuracy_report(),
            "today": st.call_stats_since(b.day_start_epoch()),
            "limits": dict(zip(("alert_usd", "hard_limit_usd"), _limits())),
            "alerts": st.open_alerts()[:20],
            "reception_mode": st.get_setting("reception_mode", DEFAULT_MODE),
            "salon_open_now": salon_open(b),
            "transfer_configured": bool(transfer_target(b.s)),
        }

    @r.post("/api/reception-mode", dependencies=[Depends(csrf)])
    async def set_mode(request: Request, user=Depends(owner)):
        mode = (await request.json()).get("mode")
        if mode not in MODES:
            raise HTTPException(400, "Unknown mode")
        store().set_setting("reception_mode", mode, actor=user["email"])
        return {"reception_mode": mode}

    @r.get("/api/calls")
    async def calls(user=Depends(current_user)):
        return store().recent_calls(200)

    @r.post("/api/alerts/{aid}/ack", dependencies=[Depends(csrf)])
    async def ack(aid: int, user=Depends(current_user)):
        if not store().ack_alert(aid):
            raise HTTPException(404, "Alert not found")
        store().audit(user["email"], "alert:ack", {"id": aid})
        return {"ok": True}

    # ---------- booking requests ----------
    @r.get("/api/requests")
    async def requests_(user=Depends(current_user)):
        out = []
        for row in store().open_requests():
            d = row["details"]
            out.append({"id": row["fingerprint"], "created": row["created"], "service": d.get("service"),
                        "technician": d.get("technician"), "date": d.get("date"), "time": d.get("time_local"),
                        "customer_name": d.get("customer_name"), "phone": d.get("phone"),
                        "reference": d.get("reference")})
        b = get_booking()
        for o in out:  # human-friendly labels
            o["service_label"] = b.salon["services"].get(o["service"] or "", {}).get("label", o["service"])
            o["technician_label"] = b.salon["technicians"].get(o["technician"] or "", {}).get("label", o["technician"])
        return out

    @r.post("/api/requests/{rid}/resolve", dependencies=[Depends(csrf)])
    async def resolve_request(rid: str, request: Request, user=Depends(current_user)):
        body = await request.json()
        outcome = body.get("outcome")
        try:
            ok = store().resolve_request(rid, outcome, body.get("reference") or None, body.get("reason") or None)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not ok:
            raise HTTPException(404, "Request not found or already handled")
        store().audit(user["email"], f"request:{outcome}", {"id": rid[:12], "reason": body.get("reason")})
        return {"ok": True}

    # ---------- callbacks ----------
    @r.get("/api/callbacks")
    async def callbacks(user=Depends(current_user)):
        return store().open_callbacks()

    @r.post("/api/callbacks/{cid}/done", dependencies=[Depends(csrf)])
    async def callback_done(cid: int, user=Depends(current_user)):
        if not store().resolve_callback(cid):
            raise HTTPException(404, "Callback not found or already done")
        store().audit(user["email"], "callback:done", {"id": cid})
        return {"ok": True}

    # ---------- uncertain bookings (owner) ----------
    @r.get("/api/uncertain")
    async def uncertain(user=Depends(current_user)):
        return store().unresolved_attempts()

    @r.post("/api/uncertain/{fp}/resolve", dependencies=[Depends(csrf)])
    async def resolve_uncertain(fp: str, request: Request, user=Depends(owner)):
        body = await request.json()
        if not body.get("verified_in_galaxy"):
            raise HTTPException(400, "Check Galaxy first, then confirm verified_in_galaxy")
        ok = store().resolve_attempt(fp, body.get("reference") or None)
        if not ok:
            raise HTTPException(404, "Not found")
        store().audit(user["email"], "uncertain:resolved", {"id": fp[:12], "reference": bool(body.get("reference"))})
        return {"ok": True}

    # ---------- emergency switch ----------
    @r.post("/api/pause", dependencies=[Depends(csrf)])
    async def pause(request: Request, user=Depends(current_user)):
        body = await request.json()
        paused = bool(body.get("paused"))
        if not paused and user.get("role") != "owner":
            raise HTTPException(403, "Only the owner can turn bookings back on")
        store().set_setting("bookings_paused", paused, actor=user["email"])
        return {"bookings_paused": paused}

    # ---------- phone notifications ----------
    def notifier():
        n = get_booking().notifier
        if n is None:
            raise HTTPException(503, "Notifications are not available")
        return n

    @r.get("/api/push/key")
    async def push_key(user=Depends(current_user)):
        return {"public_key": notifier().public_key(), "subscribed_devices": store().push_sub_count(user["email"])}

    @r.post("/api/push/subscribe", dependencies=[Depends(csrf)])
    async def push_subscribe(request: Request, user=Depends(current_user)):
        try:
            notifier().subscribe(await request.json(), user["email"])
        except ValueError as e:
            raise HTTPException(400, str(e))
        store().audit(user["email"], "push:subscribe")
        return {"ok": True}

    @r.post("/api/push/test", dependencies=[Depends(csrf)])
    async def push_test(user=Depends(current_user)):
        if not store().push_sub_count(user["email"]):
            raise HTTPException(400, "Turn on notifications on this phone first")
        notifier().send("Test notification", "Notifications are working on this device.", "test", only_email=user["email"])
        return {"ok": True}

    @r.get("/api/audit")
    async def audit(user=Depends(owner)):
        return store().recent_audit()

    return r
