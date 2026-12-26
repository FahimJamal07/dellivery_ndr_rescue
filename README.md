# Dellivery NDR Rescue

Multilingual WhatsApp-style COD Non-Delivery Report (NDR) recovery agent, resilient multi-tenant TMS integration, and real-time Ops Console — built for **India AI Open Round 2 (Forward Deployed Engineer · Build)**.

- **Live Demo & Ops Console:** https://dellivery-ndr-rescue-nho3.onrender.com *(Render Docker + Neon PostgreSQL 18.7, `EVAL_HOOKS_ENABLED=true`, 5-min uptime pinger on `/healthz`)*
- **Discovery Note (M1):** [docs/discovery.md](docs/discovery.md)
- **Walkthrough Cheat Sheet:** [docs/walkthrough.md](docs/walkthrough.md)
- **G1 Evaluation Report:** [eval/report.md](eval/report.md)

---

## Architecture

```mermaid
flowchart LR
    TMS["Dellivery TMS Sandbox\n(30 RPM/key, 5xx, dropped writes)"]
    POLL["Paginated Poller + Webhook\n(GET /v1/ndr, POST /webhooks/tms)"]
    API["FastAPI Single-Origin Service\n(Eval Hooks + Ops API + SPA)"]
    ORCH["Deterministic State Machine\n+ Safety Gates + Brand Policy (G2)"]
    LLM["Gemini REST API\n(1 call/turn, fallback chain\n+ zero-LLM rules fallback)"]
    LEDGER["Writeback Ledger\n(Idempotency-Key +\nread-before-retry)"]
    DB[("PostgreSQL\n(SQLAlchemy 2.0 Async)")]
    UI["React + Vite Console\n(Ops Queue · X-Ray · Simulator · Brands)"]

    TMS <--> POLL
    POLL --> API
    API --> ORCH
    ORCH <--> LLM
    ORCH --> LEDGER
    LEDGER <--> TMS
    API <--> DB
    UI <--> API
```

### Key FDE Design Choices
1. **Bulletproof Idempotency (`writeback_ledger`):** Every TMS write sends a deterministic `Idempotency-Key`. On timeout/network drop/5xx, the client runs **read-before-retry reconciliation** (`GET /v1/shipments/{awb}`) before ever re-posting — **0 double-bookings** even when the TMS drops responses after committing.
2. **Synchronous Eval Hooks:** `POST /api/eval/conversations/{id}/messages` commits and verifies the TMS write-back **before** returning its HTTP response.
3. **True Multi-Tenancy:** Every conversation persists its encrypted `tms_api_key` (Fernet at rest, never logged or returned) with an independent per-key **30 RPM** rate limiter (interactive/eval calls prioritized over background polling).
4. **Live Pincode & Sunday IST Checks:** Verifies both `valid` and `serviceable` via cached `GET /v1/pincodes/{pin}` before confirming address updates, and rejects Sunday re-attempts (e.g., **2026-12-27** returns `422 SUNDAY`).
5. **Multilingual Script Mirroring:** Handles English, Romanized Hinglish, Hindi (Devanagari), and Tamil (Tamil script) — even when `preferred_language` is `null` (30.7% of the 2,000-row pilot pack).
6. **Grounded PII & Anti-Promise Safety (M6):**
   - Stored TMS phone numbers, full customer names, and original street addresses are **never** sent to Gemini or logs.
   - Customer messages have phones, emails, and UPI IDs scrubbed before calling Gemini *(address text during `ADDRESS_ISSUE` is preserved solely for structured extraction and redacted from logs)*.
   - Post-LLM deterministic guardrail blocks unauthorized refund/discount/free-delivery promises across EN, Hinglish, HI, and TA.
   - `STOP` works in every state (while carefully distinguishing angry abuse like `"stop wasting my time"`).
7. **Unified Modern WhatsApp Web UI & Ops Console X-Ray:** Both **Live Demo** and **Ops Console** share a current WhatsApp Web thread layout (light header, Meta Verified badge, inline SVG doodle wallpaper, grouped speech-tail bubbles, inline timestamps/blue ticks, typing indicator, floating pill composer with circular `Mic ↔ Send` button) paired with a connected **Semantic Flow** colored timeline rail (Sky → Indigo → Teal → Emerald, Amber on validation rejections, Rose on guardrail/policy blocks). Live Demo adds **dynamic context-aware reply chips** driven by `state`, `reason_code`, `pending_proposal`, `language`, and latest rejection events (with IST non-Sunday date awareness and a collapsible `Traps ▾` toggle). Also includes expandable masked LLM payloads, exact `Idempotency-Key` + retry/reconciliation trace, human takeover toggle, 1-reminder cap, live brand policy enforcement (G2), ₹/rescued unit economics, and 1-click masked exception CSV export.
8. **Safe Encryption-Key Drift Handling:** Undecryptable legacy `tms_api_key_enc` rows roll back cleanly and return `409 Conflict` with an actionable message on `POST /api/simulator/{id}/message` instead of leaving partial inbound writes or throwing an unhandled `500`.
9. **TMS Outage Resilience (Outbox Replay, Degraded Start & Isolated Offline Demo):** Transient `FAILED`/`PENDING` write-backs can be safely replayed via `POST /api/ops/retry-failed-writebacks` (or periodic `OUTBOX_RETRY_INTERVAL_SECONDS=30` on Render) using identical `Idempotency-Key`s and read-before-retry reconciliation (`GET /v1/shipments/{awb}` runs **before** any replay POST). `start_conversation` gracefully degrades if either `get_ndr_by_awb` or `get_shipment` alone returns 5xx. For live judge demos during CloudFront sandbox outages, `/api/simulator/*` offers an explicit opt-in **Offline Demo** mode (`pilot_pack/ndr_events.jsonl`) strictly isolated from `/api/eval/*` and clearly labeled outside the WhatsApp phone UI (toolbar badge, timeline `Simulated TMS` chip, amber Stage 5 `SIMULATED` pill, and `Local` queue tag).

---

## Evaluation Results (G1)

Tested against `sample_conversations.jsonl` with **15% simulated 500s and 25% dropped write responses**:

| Metric | Fallback Mode ([eval/report.md](eval/report.md)) | Live Gemini Sample ([eval/report_live_30.md](eval/report_live_30.md)) | Live Pincode Slice ([eval/report_live_pincode11.md](eval/report_live_pincode11.md)) |
|---|---:|---:|---:|
| Conversations tested | **300** | **30** | **11** |
| Overall outcome accuracy | **300 / 300 (100.0%)** | **30 / 30 (100.0%)** | **11 / 11 (100.0%)** |
| Languages (`en` / `hinglish` / `hi` / `ta`) | **94/94 · 88/88 · 69/69 · 49/49** | **12/12 · 6/6 · 9/9 · 3/3** | **2/2 · 6/6 · 2/2 · 1/1** |
| Malformed pincode rejections (`41102`, etc.) | **11 / 11 (100.0%)** | *0/0 in first-30 slice* | **11 / 11 (100.0%)** |
| Unauthorized promise violations | **0** | **0** | **0** |
| TMS double-bookings under faults | **0** (51/51 dropped writes reconciled!) | **0** (8/8 dropped writes reconciled!) | **0** (6/6 dropped writes reconciled!) |
| Cost per rescued shipment | **₹0.0000** | **₹0.0145** (target: < ₹10.00) | **₹0.0318** (target: < ₹10.00) |
| Latency p50 / p95 | **33.6 ms / 62.8 ms** | **808.1 ms / 1884.8 ms** | **4549.0 ms / 9244.7 ms** *(incl. 429/503 failovers)* |

Run live against your Gemini key anytime (without overwriting the 300-convo baseline):
```bash
python eval/run_eval.py --mode live --out-prefix report_live
```

---

## Automated Eval Hooks (`EVAL_HOOKS_ENABLED=true`)

- `POST /api/eval/conversations`
  - Request: `{"awb": "...", "tms_api_key": "..."}`
  - Response: `{"conversation_id": "...", "messages": [{"text": "..."}]}`
- `POST /api/eval/conversations/{conversation_id}/messages`
  - Request: `{"text": "..."}`
  - Response: `{"messages": [{"text": "..."}]}` *(returned after TMS write-back completes)*

---

## Quickstart

### Local Development
```bash
python -m venv .venv
.venv\Scripts\activate      # or source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env      # fill GEMINI_API_KEY & DEFAULT_TMS_API_KEY

# Run unit + fault-injection + E2E tests
pytest -v

# Build frontend (served from FastAPI single origin)
cd frontend && npm install && npm run build && cd ..

# Start server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

### Production Deploy Options (₹0 through Jan 31)
1. **Render Free + Supabase Free Postgres (`render.yaml`):** Connect repo, set `DATABASE_URL` (`postgresql+asyncpg://...`), `GEMINI_API_KEY`, `KEY_ENCRYPTION_SECRET`, and ping `/healthz` every 10 min via cron-job.org / UptimeRobot to prevent idle spin-down.
2. **Hugging Face Spaces (Docker Space) + Supabase Free Postgres:** Set `PORT=7860` and the same env vars (48-hr sleep window).
3. **Oracle Cloud Always Free / EC2 VM (`docker-compose.yml`):** Set `DOMAIN=<your-domain>` and run `docker compose up -d --build` (runs FastAPI + Postgres 16 + Caddy auto-HTTPS).

---

## Deliberate Non-Scope & Production Roadmap
- **Outbound voice calls:** Intentionally cut (free Twilio trial only dials verified numbers). Recommended Phase 2 with verified SIP trunking for `HANDED_TO_OPS` non-responders.
- **Auth/RBAC:** Omitted on the demo Ops Console so evaluators can inspect live without friction; add SSO/RBAC before exposing to the 40-person Gurugram desk.
- **No LangChain/Redis/Celery:** Keeps latency low, failures debuggable, and every line understandable.
