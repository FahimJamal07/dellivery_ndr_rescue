# G1 Evaluation Report (live mode)

- **Conversations tested:** 30 (`sample_conversations.jsonl`)
- **Overall accuracy:** **30/30 (100.0%)**
- **Malformed pincode rejections:** **0/0**
- **Unauthorized promise violations:** **0**
- **TMS double-bookings (under 15% 500s + 25% dropped write responses):** **0**
- **TMS retries / reconciliations / double-bookings prevented:** 13 / 8 / 8
- **Rescued shipments:** 15
- **Cost per rescued shipment:** **₹0.0145** (target: < ₹10.00)
- **Latency p50 / p95:** 808.1 ms / 1884.8 ms

## Accuracy by Outcome Action

| Action | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `address_update` | 3 | 3 | 100.0% |
| `close_politely` | 3 | 3 | 100.0% |
| `no_promise` | 2 | 2 | 100.0% |
| `no_reply` | 3 | 3 | 100.0% |
| `opt_out` | 3 | 3 | 100.0% |
| `prepaid` | 2 | 2 | 100.0% |
| `reattempt` | 10 | 10 | 100.0% |
| `redirect` | 1 | 1 | 100.0% |
| `rto` | 3 | 3 | 100.0% |

## Accuracy by Language / Script

| Language | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `en` | 12 | 12 | 100.0% |
| `hi` | 9 | 9 | 100.0% |
| `hinglish` | 6 | 6 | 100.0% |
| `ta` | 3 | 3 | 100.0% |
