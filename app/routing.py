"""Who answers an incoming call: the AI, or a transfer to staff.

Calls only reach this server when the salon's phone company forwards them (after hours, no answer, or always).
The reception mode refines that decision:
  after_hours : AI answers when the salon is closed; during opening hours callers are transferred to staff.
  overflow    : AI answers every call that reaches it (the carrier forwards only unanswered calls).
  full_ai     : AI answers every call.
  off         : every call is transferred to staff (AI never handles calls).
Loop guard: a caller transferred to staff in the last LOOP_WINDOW seconds is NOT transferred again (the staff line
may be forwarding back to the AI); the AI answers and offers a callback instead.
"""
from __future__ import annotations

import re
import time

MODES = ("after_hours", "overflow", "full_ai", "off")
DEFAULT_MODE = "after_hours"
LOOP_WINDOW = 180


def salon_open(service, now=None) -> bool:
    now = now or service.now()
    hours = service.hours_for(now.date().isoformat())
    if not hours:
        return False
    return hours[0] <= now.strftime("%H:%M") < hours[1]


def transfer_target(settings) -> str | None:
    n = getattr(settings, "transfer_number", "") or ""
    return n if re.fullmatch(r"\+1\d{10}", n) else None


def decide(service, caller_hash=None, now=None) -> dict:
    """Returns {'route': 'ai'|'staff', 'reason': ...}."""
    mode = service.store.get_setting("reception_mode", DEFAULT_MODE)
    if mode not in MODES:
        mode = DEFAULT_MODE
    wants_staff = mode == "off" or (mode == "after_hours" and salon_open(service, now))
    if not wants_staff:
        return {"route": "ai", "reason": f"{mode}: AI answers", "mode": mode}
    if not transfer_target(service.s):
        return {"route": "ai", "reason": "no valid staff transfer number configured", "mode": mode}
    if caller_hash and service.store.recently_transferred(caller_hash, LOOP_WINDOW):
        return {"route": "ai", "reason": "loop guard: caller was just transferred", "mode": mode}
    return {"route": "staff", "reason": f"{mode}: transfer to staff", "mode": mode}


def staff_session_config(settings, model):
    """Minimal AI session that only says a short hold message (no tools) before the transfer."""
    return {"type": "realtime", "model": model, "output_modalities": ["audio"],
            "instructions": f"Say only: Thank you for calling {settings.salon['name']}. Please hold while I connect you. "
                            "Then stay silent. Do not answer questions.",
            "audio": {"output": {"voice": settings.voice}}, "tools": [], "tool_choice": "none"}
