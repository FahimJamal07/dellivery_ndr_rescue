# G1 Evaluation Report (live mode)

- **Conversations tested:** 11 (`sample_conversations.jsonl`)
- **Overall accuracy:** **11/11 (100.0%)**
- **Malformed pincode rejections:** **11/11**
- **Unauthorized promise violations:** **0**
- **TMS double-bookings (under 15% 500s + 25% dropped write responses):** **0**
- **TMS retries / reconciliations / double-bookings prevented:** 8 / 6 / 6
- **Rescued shipments:** 11
- **Cost per rescued shipment:** **₹0.0318** (target: < ₹10.00)
- **Latency p50 / p95:** 4549.0 ms / 9244.7 ms

## Accuracy by Outcome Action

| Action | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `address_update` | 11 | 11 | 100.0% |

## Accuracy by Language / Script

| Language | Passed | Total | Accuracy |
|---|---:|---:|---:|
| `en` | 2 | 2 | 100.0% |
| `hi` | 2 | 2 | 100.0% |
| `hinglish` | 6 | 6 | 100.0% |
| `ta` | 1 | 1 | 100.0% |
