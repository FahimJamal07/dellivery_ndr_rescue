# Dellivery NDR Rescue — Discovery Note (M1)

**Prepared by:** Forward Deployed Engineer (5-day placement) · **Client:** Ritu Malhotra, Head of Last-Mile Operations, Dellivery  
**Pilot Scope:** COD Non-Delivery Report (NDR) recovery via multilingual WhatsApp-style chat with TMS write-back & ops console.

---

## 1. Problem & Users

About **18% of COD shipments** fail on the first delivery attempt. Each failure that converts to Return-to-Origin (**RTO**) costs the D2C brand **₹150–₹200** in two-way freight, driving brand churn across Dellivery's 2,000 brand accounts.

| User | Need | Pain Today |
|---|---|---|
| **Ritu (Head of Last-Mile Ops)** | Cut RTO rate, keep cost/rescued **< ₹10**, audit exceptions | No visibility into call reach, unit cost, or bad reschedule root causes |
| **Fatima & 40-person Gurugram NDR desk** | Handle abusive, non-responsive, or complex exceptions only | Calls from a spreadsheet; reaches only **~35%** of customers, often too late |
| **COD Customers (pan-India)** | Quick reschedule, address fix, or UPI link in **their own script/language** | Missed calls; friction across English, Hinglish, Hindi (Devanagari), and Tamil |
| **D2C Brands (10 in pilot)** | Lower RTO without unauthorized discounts or spam | Past manual discount promise (10% off) caused brand chargebacks |
| **Karan (TMS Engineer)** | Reliable, rate-limited integration without duplicate courier runs | Legacy TMS: 30 RPM/key, random 5xx, dropped webhooks & write responses |

## 2. Today's Process vs. Target Workflow

- **Today:** Failed attempt → spreadsheet export → manual outbound phone calls (35% reach) → late updates after courier already triggers RTO → no audit trail, no idempotency, occasional double reschedules.
- **Target:** `TMS Poll (paginated GET /v1/ndr) + Webhook` → `Deterministic Policy & State Machine` → `Multilingual Chat Agent (EN / Hinglish / HI / TA)` → `Confirmation Gate` → `Pincode / Date Validation` → `Idempotent TMS Write-Back (writeback_ledger + read-before-retry)` → `Ops Console (live takeover, timeline X-ray, metrics)`.

## 3. Pilot Data & Sandbox Findings (Grounded Discovery)

Profiling the 2,000 seeded NDR events (`ndr_events.jsonl`), 300 sample conversations, and live TMS sandbox revealed key operational realities:
- **NDR Mix (2,000 COD orders, ₹199–₹1,649, avg ₹926, 10 brands, 10 cities):** `CUSTOMER_NOT_REACHABLE` (37.9%), `ADDRESS_ISSUE` (23.1% — pincode mismatch 176, missing house no. 151, missing landmark 135), `FUTURE_DELIVERY_REQUESTED` (13.5%), `CUSTOMER_REFUSED` (13.3% — refused 136, "not ordered" 130), `COD_NOT_READY` (12.3%). Attempt 2 accounts for **50.8%** (final attempt urgency).
- **Language Gap:** **30.7%** of NDRs have `preferred_language = null` (613/2,000). The agent must detect script/language directly from customer replies (Devanagari, Tamil, Romanized Hinglish, English) and mirror it.
- **TMS Contract Quirks (probed live):**
  - `GET /v1/shipments/{awb}` omits `customer`, `reason_code`, and `items` — conversation bootstrap must call `GET /v1/ndr?awb={awb}` too.
  - `GET /v1/pincodes/{pincode}` separates format validity from serviceability (`valid` and `serviceable` must both be `true`).
  - `POST .../payment-mode` returns `payment_mode: "PREPAID_PENDING"` and a live `payment_link` to share back.
  - `POST .../reattempt` rejects Sundays with HTTP `422` (`SUNDAY`) — critical because **2026-12-27** falls inside the `+3 day` window during launch.
  - `Idempotency-Key` header prevents duplicate timeline entries on replay; without it, dropped write responses cause double reschedules.

## 4. Success Metrics & 4-Week Targets

| Metric | Current Baseline | 4-Week Target | How We Measure |
|---|---|---|---|
| **RTO Rate (pilot brands)** | 31% | **< 24%** | `RTO_CONFIRMED / total resolved` |
| **Re-attempt Success** | ~35% reach | **> 70%** | Rescued outcomes delivered on next attempt (Week-1+ TMS sync) |
| **Median Time to Resolve** | Hours / missed | **< 2 hours** | `resolved_at - created_at` in Ops Console |
| **Time to First Outreach** | Manual lag | **< 30 minutes** | Poller + immediate opener timestamp |
| **Cost per Rescued Shipment** | Manual ops labor | **< ₹10** (target < ₹1) | Tracked per turn via token usage & INR rate |
| **Safety & Integrity** | Manual errors | **0** double-bookings / **0** promises / **0** post-STOP msgs | `writeback_ledger` + guardrail events + eval suite |

## 5. Scope & Deliberate Non-Scope

- **In Scope (5-day pilot):** M1 discovery note; M2 resilient multi-tenant TMS client (30 RPM limiter, 429/5xx backoff, pagination, `Idempotency-Key`, read-before-retry ledger); M3 multilingual agent (4 scripts, remark-specific openers, confirmation gate, 1-reminder cap, polite close); M4 synchronous write-back + per-shipment X-ray timeline; M5 Ops Console (filters, human takeover, metrics, exception CSV export); M6 safety (PII masking, anti-promise guardrail, `STOP` opt-out); G1 300-convo eval harness + ₹ cost; G2 live per-brand policy config; Bonus native Hindi/Tamil script + live pincode check.
- **Explicitly Out of Scope (Phase 2):** Outbound voice calls (Twilio free tier only dials verified numbers — unusable for real customers), payment gateway checkout (handled by TMS payment link), SSO/RBAC login screen on pilot console, Kafka/Redis/microservices (overkill for 30 RPM pilot volume).

## 6. Key Risks & Mitigations

| Risk | Mitigation |
|---|---|
| **Dropped write response → double reschedule** | Deterministic `Idempotency-Key` + `writeback_ledger` + **read-before-retry** (`GET /v1/shipments/{awb}`) before re-sending |
| **Webhook drops / TMS 5xx & 30 RPM cap** | Poll `GET /v1/ndr` idempotently; prioritize interactive/eval calls over polling; honor `Retry-After` |
| **PII leakage to LLM or logs** | Never send stored phone, full name, or TMS street address to LLM. Regex-scrub phones/emails/UPI from chat turns before LLM (nuance: customer-typed address text is passed solely to extract `line1`/`landmark`/`pincode` and is redacted from all logs) |
| **False discount/refund promise** | Hard system rules + deterministic post-LLM guardrail in EN/HI/Hinglish/TA replacing unsafe output with safe template |
| **LLM 429s / outages** | Max 1 LLM call/turn, safe deterministic fast-paths (opener, pure confirms, `STOP`), multi-model Gemini fallback + safe template fallback |
| **Sunday / invalid pincode write failure** | IST `today..+3` validator rejecting Sundays + live cached `GET /v1/pincodes/{pin}` check before confirming |

## 7. Week-1 Real Rollout Plan

Shadow 10% of 2 pilot brands (Days 1–2) → verify `0` double-bookings and desk takeover latency → expand to 50% (Days 3–5). **Track daily:** first-outreach SLA (`<30m`), confirmation-to-TMS accuracy, guardrail hit rate, human takeover reasons, `HANDED_TO_OPS` backlog, opt-out compliance, and actual ₹/rescued vs. courier re-attempt delivery rate.
