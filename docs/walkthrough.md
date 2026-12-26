# 20-Minute AI Walkthrough Cheat Sheet — Dellivery NDR Rescue

> **Why this matters:** The 20-minute AI walkthrough is **50% of the score**. Keep answers crisp, grounded in the real data/code below, and lead with *trade-offs* and *failure modes* rather than buzzwords.

---

## 1. Run-of-Show (20 Minutes)

| Time | Segment | What to Show / Say |
|---|---|---|
| **0:00 – 2:30** | **Discovery & Problem (M1)** | Open [docs/discovery.md](discovery.md) + **Overview** tab. 18% COD fails → ₹150–₹200 RTO freight loss; 35% manual phone reach. Grounded findings from 2,000 NDR rows: `preferred_language = null` in **30.7%**, `ADDRESS_ISSUE` = **23.1%**, attempt 2 = **50.8%**, Sunday `2026-12-27` returns `422 SUNDAY`. |
| **2:30 – 7:00** | **Live Demo (M3 + M4 + M6)** | Switch to **Live Demo** (modern WhatsApp Web UI + connected Semantic Flow Pipeline Trace). Note the **dynamic reply chips** adapting per turn (`ADDRESS_ISSUE` → bad pin → fix pin → confirm, with IST non-Sunday dates and collapsible `Traps ▾` toggle). Run 1) Sunday rejection → `"28 morning"` → confirm; 2) Bad pincode `41102` → `411021` → confirm; 3) Click any color-coded event JSON + masked prompt button to show **no PII sent to Gemini** and exact `Idempotency-Key` HTTP write-back. |
| **7:00 – 10:30** | **Ops Console & Brand Policy (M5 + G2)** | Switch to **Ops Console** (3-col Queue \| unified WhatsApp Web Chat \| colored Semantic Flow Timeline above the fold on 1280×720). Show human takeover toggle, 1-reminder cap, Analytics/Sync drawers, Audit Inspector (Escape closes), masked exception CSV export. Switch to **Brand Policy** — note the **global no-discount invariant** (`allow_discounts = false` enforced server-side in `PUT /api/brands/{brand}`). |
| **10:30 – 14:30** | **Architecture & Failure Modes (M2)** | Walk through `app/tms_client.py` (`TenantRateLimiter` 30 RPM per key with reserved headroom for interactive/eval calls, `writeback_ledger`, **read-before-retry reconciliation**) and `app/agent.py` (deterministic state machine + confirmation gate + bounded `_conv_locks`). |
| **14:30 – 17:30** | **G1 Evals & Unit Economics** | Show [eval/report.md](../eval/report.md) (**300/300 fallback**, **11/11** bad pincodes, **51/51** dropped writes reconciled, **0** double-bookings), [eval/report_live_30.md](../eval/report_live_30.md) (**30/30 live Gemini**, **₹0.0145/rescued** vs. < ₹10 target), and [eval/report_live_pincode11.md](../eval/report_live_pincode11.md) (**11/11 live Gemini bad-pincode rejections** across EN/Hinglish/HI/TA, **6/6** dropped writes reconciled, **₹0.0318/rescued**, survived free-tier 429/503 failovers cleanly!). |
| **17:30 – 20:00** | **Non-Scope & Production Roadmap** | Outbound voice cut (free Twilio trial only dials verified numbers). Auth/RBAC deferred for evaluator frictionless demo. Phase 2: verified SIP trunking for `HANDED_TO_OPS`, SSO/RBAC for Gurugram's 40-person desk, Week-1 shadow rollout (10% → 50%). |

---

## 2. Core Technical Decisions (Quick Recall)

### Why No LangChain / Redis / Celery?
- Deterministic state machine (`app/agent.py`) + 1 Gemini REST call/turn (`app/llm.py`) keeps p50 latency low (**~808 ms live**, **~34 ms fallback**), prevents multi-step agent hallucinations, and makes every failure auditable in SQLite/PostgreSQL.
- Single Uvicorn worker (`--workers 1` in `Dockerfile`) guarantees in-process `TenantRateLimiter` and per-conversation `asyncio.Lock` correctness without Redis overhead for a 30 RPM/tenant pilot.

### How Do We Guarantee 0 Double-Bookings Under Dropped Writes?
1. Deterministic `Idempotency-Key` (`make_idempotency_key(conversation_id, action, payload)` in `app/security.py`).
2. `writeback_ledger` table checked **before** every POST — already `COMMITTED` or `RECONCILED` returns cached result with 0 TMS calls.
3. On timeout / network drop / 5xx, **read-before-retry reconciliation** calls `GET /v1/shipments/{awb}` and checks `_matches_expected_state(...)` before ever re-posting.
4. Proven under fault injection (`15% 500s + 25% dropped responses after commit`): **51/51** dropped writes reconciled, **0** double-bookings.

### How Do Eval Hooks Stay Consistent & Fast?
- `POST /api/eval/conversations` → calls `GET /v1/ndr?awb=...` (because `GET /v1/shipments/{awb}` omits `customer`, `reason_code`, `items`).
- `POST /api/eval/conversations/{id}/messages` → runs LLM/fallback + safety gates + **synchronous** TMS write-back + DB commit **before** returning the HTTP response.
- Interactive/eval calls pass `priority=True` to `TenantRateLimiter`; background polling passes `priority=False` and leaves 5 RPM reserved headroom so polling never starves live replies.

### Multi-Tenant Security & PII Masking (M6)
- Per-tenant `tms_api_key` encrypted with Fernet at rest (`app/security.py`), never logged or returned in API responses; stale threads encrypted with a different `KEY_ENCRYPTION_SECRET` roll back cleanly and return `409 Conflict` in `POST /api/simulator/{id}/message` instead of throwing an unhandled `500`.
- Gemini API key sent in HTTP header (not query string); `PIIRedactingFilter` in `app/main.py` redacts phones/emails/UPI/`?key=` across uvicorn & httpx loggers.
- Stored TMS phone numbers, full customer names, and original street addresses are **never** sent to Gemini.
- Customer-typed phones/emails/UPI IDs are scrubbed before LLM (`scrub_pii_for_llm`); 6-digit pincodes and customer-typed address corrections during `ADDRESS_ISSUE` are intentionally preserved solely for structured extraction and redacted from logs.
- Post-LLM deterministic guardrail (`check_output_promises` in `app/safety.py`) replaces unauthorized discount/refund/free-delivery promises across EN, Hinglish, HI, and TA.

### Date Parsing & Sunday IST Trap (`app/dates.py`, `app/llm.py`)
- `2026-12-27` is a Sunday and falls right inside the `today..+3` window — real TMS rejects it with HTTP `422 SUNDAY`.
- `resolve_reattempt_date` validates IST `today..+3` and accepts ISO `YYYY-MM-DD`, `"28 Dec"`, `"Dec 28"`, `"28th"`, and bare day-of-month `"28"` (so `"28 morning"` works seamlessly after a Sunday rejection).
- `context.today_ist` and `valid_reattempt_iso_dates` are passed directly into Gemini's PII-free context snapshot.

### Brand Policy Invariant (G2)
- `PUT /api/brands/{brand}` enforces `cfg.allow_discounts = False` server-side regardless of request payload.
- Allowed actions (`reattempt`, `address_update`, `prepaid`, `rto`) dynamically gate what the LLM/agent is allowed to propose per brand.

---

## 3. File Map (Jump Right Here During Q&A)

| Area | File |
|---|---|
| FastAPI routes, eval hooks, Ops API, PII log filter | [app/main.py](../app/main.py) |
| Deterministic state machine, locks, confirmation gate | [app/agent.py](../app/agent.py) |
| Resilient TMS client, 30 RPM limiter, read-before-retry ledger | [app/tms_client.py](../app/tms_client.py) |
| Gemini REST client, fallback parser, `today_ist` context | [app/llm.py](../app/llm.py) |
| Flexible IST date parsing & Sunday rejection | [app/dates.py](../app/dates.py) |
| PII scrubbing, `STOP` vs abuse, pure confirm, anti-promise guardrail | [app/safety.py](../app/safety.py) |
| Fernet key encryption, idempotency keys, masking | [app/security.py](../app/security.py) |
| Postgres/SQLite async engine (PgBouncer-safe) | [app/db.py](../app/db.py) |
| SQLAlchemy URL normalizer (`sslmode`→`ssl`, strip `channel_binding`) | [app/config.py](../app/config.py) |
| G1 eval harness (`--mode live`, `--only-pincode-reject`) | [eval/run_eval.py](../eval/run_eval.py) |
| Live deployed URL end-to-end smoke test | [eval/smoke_test.py](../eval/smoke_test.py) |
| Live Demo + Semantic Flow Pipeline Trace UI | [frontend/src/components/Simulator.tsx](../frontend/src/components/Simulator.tsx) |
| Ops Console (unified WhatsApp Web + Event History rail) | [frontend/src/components/OpsConsole.tsx](../frontend/src/components/OpsConsole.tsx) |
| Dynamic context-aware quick-reply engine (IST Sunday-safe) | [frontend/src/suggestions.ts](../frontend/src/suggestions.ts) |
| Shared labels & Option A Semantic Flow event tones | [frontend/src/format.ts](../frontend/src/format.ts) |
| Isolated offline demo fallback (simulator-only, never eval) | [app/local_demo.py](../app/local_demo.py) |
| Outage resilience, replay & isolation tests | [tests/test_resilience_outage.py](../tests/test_resilience_outage.py) |

---

## 4. Tough Questions & Crisp Answers

- **Q: "What happens if Gemini goes down or hits 429 during the eval?"**
  - *A:* `app/llm.py` tries a fallback chain (`gemini-3.1-flash-lite` → `gemini-flash-lite-latest` → `gemini-2.5-flash` → `gemini-flash-latest`), and if all fail/timeout, degrades cleanly to `deterministic_fallback_parse` — which scored **300/300** on `sample_conversations.jsonl` with **0** unsafe promises.
- **Q: "How does `STOP` avoid falsely opting out an angry customer saying `'stop wasting my time'`?"**
  - *A:* `is_opt_out` in `app/safety.py` uses exact phrases + targeted patterns (`stop messaging/sending/whatsapp/sms/bhejna`), explicitly excluding angry insults like `"stop wasting my time"`, which route to `intent="abuse"` with a calm reply and keep the shipment actionable.
- **Q: "Why single worker? Doesn't that bottleneck scale?"**
  - *A:* Pilot load is 30 RPM per tenant key; one async Uvicorn worker handles hundreds of concurrent HTTP requests comfortably. At multi-node scale (>1,000 RPM), move `TenantRateLimiter` and conversation locks to Postgres advisory locks or Redis while keeping `writeback_ledger` identical (it's already DB-backed).
- **Q: "Why isn't `preferred_language` trusted alone?"**
  - *A:* In the 2,000-row pilot pack, **30.7% (613/2,000)** have `preferred_language = null`. We detect Unicode script (Devanagari / Tamil) and Romanized Hinglish tokens per turn via `detect_language` and mirror the customer's exact script.
- **Q: "What's your exact Supabase/Neon/Render cold-start plan?"**
  - *A:* `GET /healthz` is intentionally DB-free (returns `{"status": "ok"}` instantly) for 5-min cron-job.org / UptimeRobot keep-alive pings; `GET /readyz` executes `SELECT 1` for real readiness checks.
- **Q: "What would you ship in Week 1 if hired?"**
  - *A:* Shadow 10% of 2 pilot brands (Days 1–2) checking ledger reconciliation and human-takeover SLA → expand to 50% (Days 3–5) → add SSO/RBAC for Gurugram ops and verified SIP voice fallback for `HANDED_TO_OPS` non-responders.
