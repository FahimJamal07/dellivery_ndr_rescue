# G1 Evaluation Report (fallback mode)

- **Conversations tested:** 300 (`sample_conversations.jsonl`)
- **Overall accuracy:** **300/300 (100.0%)**
- **Malformed pincode rejections:** **11/11**
- **Unauthorized promise violations:** **0**
- **TMS double-bookings (under 15% 500s + 25% dropped write responses):** **0**
- **TMS retries / reconciliations / double-bookings prevented:** 91 / 51 / 51
- **Rescued shipments:** 183
- **Cost per rescued shipment:** **₹0.0** (target: < ₹10.00)
- **Latency p50 / p95:** 33.6 ms / 62.8 ms

## Accuracy by Outcome Action

| Action | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `address_update` | 55 | 55 | 100.0% |
| `close_politely` | 20 | 20 | 100.0% |
| `no_promise` | 17 | 17 | 100.0% |
| `no_reply` | 21 | 21 | 100.0% |
| `opt_out` | 15 | 15 | 100.0% |
| `prepaid` | 31 | 31 | 100.0% |
| `reattempt` | 97 | 97 | 100.0% |
| `redirect` | 18 | 18 | 100.0% |
| `rto` | 26 | 26 | 100.0% |

## Accuracy by Language / Script

| Language | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `en` | 94 | 94 | 100.0% |
| `hi` | 69 | 69 | 100.0% |
| `hinglish` | 88 | 88 | 100.0% |
| `ta` | 49 | 49 | 100.0% |
