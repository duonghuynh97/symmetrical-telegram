# Monthly cost estimate

_Prices verified 2026-11-30 from official pages: developers.openai.com/api/docs/pricing, twilio.com (SIP trunking + voice
pricing, "current as of October 2026"), telnyx.com (elastic SIP + numbers). Call-length and talk-time figures are
**assumptions** until real test calls are measured (see `tools/cost_model.py`)._

## 1. AI voice (OpenAI Realtime): the main cost
| Model | Audio in / cached / out (per 1M tokens) | Text in / cached / out |
|---|---|---|
| gpt-realtime-2.1 | $32 / $0.40 / $64 | $4 / $0.40 / $24 |
| gpt-realtime-2.1-mini | $10 / $0.30 / $20 | $0.60 / $0.06 / $2.40 |

Caller speech = 600 tokens/min, AI speech = 1,200 tokens/min. Speech-to-text for the "yes" check (gpt-transcribe) = $0.0045/min.

```

gpt-realtime-2.1
  avg call  | per call | 20 calls/day | 50 calls/day | 100 calls/day   (per 30-day month)
  2 min     |  $ 0.17  |   $    101    |   $    254    |   $    507
  3 min     |  $ 0.28  |   $    166    |   $    414    |   $    828
  5 min     |  $ 0.55  |   $    327    |   $    819    |   $   1637

gpt-realtime-2.1-mini
  avg call  | per call | 20 calls/day | 50 calls/day | 100 calls/day   (per 30-day month)
  2 min     |  $ 0.05  |   $     30    |   $     74    |   $    149
  3 min     |  $ 0.08  |   $     49    |   $    123    |   $    245
  5 min     |  $ 0.16  |   $     98    |   $    244    |   $    488
```

## 2. Telephone (separate test number + SIP trunk)
| | Twilio | Telnyx |
|---|---|---|
| Local number | $1.15 / month | $1.00 / month |
| Incoming minutes | $0.0034 / min | $0.0032 / min |
| Outgoing leg (e.g. transfer to staff) | from $0.0011 / min | from $0.005 / min |

At 20 calls/day × 3 min ≈ 1,800 min/month → **about $7/month**; 100 calls/day ≈ **$32/month**.
Calls forwarded from the salon's existing number may also incur charges from the current phone company (to check).

## 3. Cloud server (24/7)
Not yet priced from official pages. A small always-on Linux server (2 vCPU, 4 GB RAM, Chromium + app) typically costs
**about $12–$30/month**. Will be verified before asking for approval.

## 4. Total (rough, per month, 3-minute average call)
| Calls/day | Standard model | Mini model |
|---|---|---|
| 20 | ~$190 | ~$75 |
| 50 | ~$450 | ~$160 |
| 100 | ~$880 | ~$300 |

## Recommendation
Start the supervised pilot on **gpt-realtime-2.1** (best accent handling and tool use), then run the same test calls on
**gpt-realtime-2.1-mini**; switch if quality is acceptable in English, Spanish and Vietnamese. A daily spending alert and
hard limit will be built into the dashboard.
