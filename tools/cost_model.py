"""Estimate OpenAI Realtime cost per call and per month.

Prices verified 2026-11-30 from developers.openai.com/api/docs/pricing (USD per 1M tokens).
Token rates from the Realtime cost guide: caller audio = 1 token / 100 ms, AI audio = 1 token / 50 ms.
Assumptions (adjust after real calls are measured): a turn every ~15 s; caller talks 35% of the call,
AI talks 40%; instructions + tool definitions ~3,500 text tokens; tool results ~250 text tokens per turn;
~85% of repeated input is served from cache (best-effort per OpenAI).
"""
PRICES = {
    "gpt-realtime-2.1":      dict(a_in=32.0, a_cached=0.40, a_out=64.0, t_in=4.0, t_cached=0.40, t_out=24.0),
    "gpt-realtime-2.1-mini": dict(a_in=10.0, a_cached=0.30, a_out=20.0, t_in=0.60, t_cached=0.06, t_out=2.40),
}
TRANSCRIBE_PER_MIN = 0.0045   # gpt-transcribe, caller audio only


def call_cost(model: str, minutes: float, cache_hit: float = 0.85) -> float:
    p = PRICES[model]
    seconds = minutes * 60
    turns = max(2, round(seconds / 15))
    caller_tok_per_turn = seconds * 0.35 * 10 / turns     # 10 tokens/s caller audio
    ai_tok_per_turn = seconds * 0.40 * 20 / turns         # 20 tokens/s AI audio
    prompt_text = 3500
    tool_text_per_turn = 250
    cost = 0.0
    hist_audio = hist_text = 0.0
    for i in range(turns):
        new_audio = caller_tok_per_turn
        new_text = tool_text_per_turn + (prompt_text if i == 0 else 0)
        # repeated history: mostly cached
        rep_audio, rep_text = hist_audio, hist_text + (prompt_text if i else 0)
        cost += (new_audio * p["a_in"] + rep_audio * (cache_hit * p["a_cached"] + (1 - cache_hit) * p["a_in"])) / 1e6
        cost += (new_text * p["t_in"] + rep_text * (cache_hit * p["t_cached"] + (1 - cache_hit) * p["t_in"])) / 1e6
        cost += (ai_tok_per_turn * p["a_out"] + 40 * p["t_out"]) / 1e6     # AI speech + small text (tool args)
        hist_audio += new_audio + ai_tok_per_turn
        hist_text += tool_text_per_turn + 40
    cost += minutes * 0.35 * TRANSCRIBE_PER_MIN * (1 / 0.35)  # transcription billed on caller audio stream (~whole call)
    return cost


if __name__ == "__main__":
    for model in PRICES:
        print(f"\n{model}")
        print("  avg call  | per call | 20 calls/day | 50 calls/day | 100 calls/day   (per 30-day month)")
        for m in (2, 3, 5):
            c = call_cost(model, m)
            print(f"  {m} min     |  ${c:5.2f}  |   ${c*20*30:7.0f}    |   ${c*50*30:7.0f}    |   ${c*100*30:7.0f}")
