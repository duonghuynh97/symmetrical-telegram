"""AI usage → dollars, and daily spending limits.

Prices verified 2026-11-30 (developers.openai.com/api/docs/pricing), USD per 1M tokens.
Usage fields verified from the Realtime server-events reference: response.done → response.usage with
input_token_details {audio_tokens, text_tokens, cached_tokens, cached_tokens_details{audio_tokens,text_tokens}}
and output_token_details {audio_tokens, text_tokens}. Input counts include the cached part.
"""
from __future__ import annotations

import os

PRICES = {
    "gpt-realtime-2.1":      dict(a_in=32.0, a_cached=0.40, a_out=64.0, t_in=4.0, t_cached=0.40, t_out=24.0),
    "gpt-realtime-2.1-mini": dict(a_in=10.0, a_cached=0.30, a_out=20.0, t_in=0.60, t_cached=0.06, t_out=2.40),
    "gpt-realtime-2":        dict(a_in=32.0, a_cached=0.40, a_out=64.0, t_in=4.0, t_cached=0.40, t_out=24.0),
    "gpt-realtime-mini":     dict(a_in=10.0, a_cached=0.30, a_out=20.0, t_in=0.60, t_cached=0.06, t_out=2.40),
}
TRANSCRIBE_PER_MINUTE = {"gpt-transcribe": 0.0045, "gpt-live-transcribe": 0.017, "gpt-4o-mini-transcribe": 0.003,
                         "gpt-4o-transcribe": 0.006, "whisper-1": 0.006}


def _n(d, *keys) -> int:
    for k in keys:
        if not isinstance(d, dict):
            return 0
        d = d.get(k)
    return int(d) if isinstance(d, (int, float)) and d >= 0 else 0


def response_cost(model: str, usage: dict | None) -> float:
    """Dollar cost of one Realtime response from its `usage` object. Unknown model → priced as the full model."""
    if not isinstance(usage, dict):
        return 0.0
    p = PRICES.get(model, PRICES["gpt-realtime-2.1"])
    a_in, t_in = _n(usage, "input_token_details", "audio_tokens"), _n(usage, "input_token_details", "text_tokens")
    a_c = _n(usage, "input_token_details", "cached_tokens_details", "audio_tokens")
    t_c = _n(usage, "input_token_details", "cached_tokens_details", "text_tokens")
    a_c, t_c = min(a_c, a_in), min(t_c, t_in)
    a_out, t_out = _n(usage, "output_token_details", "audio_tokens"), _n(usage, "output_token_details", "text_tokens")
    return ((a_in - a_c) * p["a_in"] + a_c * p["a_cached"] + (t_in - t_c) * p["t_in"] + t_c * p["t_cached"]
            + a_out * p["a_out"] + t_out * p["t_out"]) / 1e6


def transcription_cost(model: str, usage: dict | None) -> float:
    """Transcription usage is reported as {type: duration, seconds} (or tokens for some models)."""
    if isinstance(usage, dict) and usage.get("type") == "duration":
        secs = usage.get("seconds") or 0
        if isinstance(secs, (int, float)) and secs > 0:
            return secs / 60 * TRANSCRIBE_PER_MINUTE.get(model, 0.006)
    return 0.0


def limits() -> tuple[float, float]:
    """(alert, hard limit) in USD per day, from DAILY_COST_ALERT_USD / DAILY_COST_HARD_LIMIT_USD."""
    def f(name, default):
        try:
            return float(os.getenv(name, default))
        except ValueError:
            return float(default)
    return f("DAILY_COST_ALERT_USD", "20"), f("DAILY_COST_HARD_LIMIT_USD", "50")
