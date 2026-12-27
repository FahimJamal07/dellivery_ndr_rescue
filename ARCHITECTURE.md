# Architecture — Dellivery NDR Rescue

Single-origin **FastAPI + PostgreSQL (SQLAlchemy 2.0 Async) + React/Vite** service built to recover failed cash-on-delivery (COD) orders over a WhatsApp-style chat while integrating safely with a rate-limited, fault-prone TMS sandbox.

---

## 1. System Diagram

```mermaid
flowchart LR
    TMS["Dellivery TMS Sandbox (30 RPM per key, 5xx, dropped writes)"]
    POLL["Paginated Poller and Webhook (GET /v1/ndr, POST /webhooks/tms)"]
    API["FastAPI Single-Origin Service (Eval Hooks, Ops API, Static SPA)"]
    ORCH["Deterministic State Machine (Safety Gates and Brand Policy)"]
    LLM["Gemini REST API (Fallback Chain + Deterministic Rules)"]
    LEDGER["Writeback Ledger (Idempotency-Key + Read-Before-Retry)"]
    DB[("PostgreSQL / SQLite (SQLAlchemy 2.0 Async)")]
    UI["React + Vite Console (Overview, Live Demo, Ops, Brand Policy)"]

    TMS <--> POLL
    POLL --> API
    API --> ORCH
    ORCH <--> LLM
    ORCH --> LEDGER
    LEDGER <--> TMS
    API <--> DB
    UI <--> API
```

**Why single-origin?** FastAPI serves both the API (`/api/*`, `/webhooks/tms`, `/healthz`, `/readyz`) and the built React SPA (`frontend/dist`), eliminating CORS complexity in production while keeping deployment to a single Docker container (`uvicorn ... --workers 1`).

---

## 2. Conversation State Machine

Every inbound turn acquires a bounded per-conversation `asyncio.Lock` (`_conv_locks`) before mutating state or calling the TMS.

```mermaid
stateDiagram-v2
    [*] --> AWAITING_REPLY: start_conversation()
    AWAITING_REPLY --> COLLECTING_DETAILS: partial info / bad pincode / Sunday
    AWAITING_REPLY --> AWAITING_CONFIRMATION: valid proposal ready
    COLLECTING_DETAILS --> AWAITING_CONFIRMATION: all required fields valid
    AWAITING_CONFIRMATION --> RESOLVED: pure confirmation + TMS write committed
    AWAITING_CONFIRMATION --> COLLECTING_DETAILS: change request or policy block
    AWAITING_REPLY --> REMINDED: 1st reminder sent (past SLA)
    REMINDED --> HANDED_TO_OPS: max_reminders reached
    REMINDED --> COLLECTING_DETAILS: customer replies
    REMINDED --> AWAITING_CONFIRMATION: valid proposal ready
    AWAITING_REPLY --> HUMAN_TAKEOVER: ops takes over
    COLLECTING_DETAILS --> HUMAN_TAKEOVER: ops takes over
    AWAITING_CONFIRMATION --> HUMAN_TAKEOVER: ops takes over
    HUMAN_TAKEOVER --> AWAITING_REPLY: released to AI
    HUMAN_TAKEOVER --> AWAITING_CONFIRMATION: released with pending proposal
    HUMAN_TAKEOVER --> CLOSED_POLITE: released from closed thread
    AWAITING_REPLY --> OPTED_OUT: STOP detected
    COLLECTING_DETAILS --> OPTED_OUT: STOP detected
    AWAITING_CONFIRMATION --> OPTED_OUT: STOP detected
    RESOLVED --> OPTED_OUT: STOP detected
    AWAITING_REPLY --> CLOSED_POLITE: abuse detected
    COLLECTING_DETAILS --> CLOSED_POLITE: abuse detected
    AWAITING_CONFIRMATION --> CLOSED_POLITE: abuse detected
```

**Hard invariants enforced in code:**
- **`OPTED_OUT` is final:** Outbound messages, reminders, and takeover are blocked (`409` on takeover) — only `STOP` acknowledgement and the one-time TMS opt-out write run.
- **`RESOLVED` is write-locked:** Further customer messages execute **0 extra TMS writes**. Thanks, short double-checks, abuse, and discount demands run at ₹0; the first substantive follow-up gets **1** read-only guarded LLM reply (`POST_RESOLVE_LLM_REPLY`); all subsequent messages return the support-contact template (`POST_RESOLVE_SUPPORT_REDIRECT`).
- **Live policy re-check:** `_commit_proposal()` re-reads `brand_configs.allowed_actions` right before posting to the TMS so policy changes made mid-chat take effect immediately.
- **Anti-promise lock:** `allow_discounts` is forced `False` server-side across both `app_settings` and `brand_configs`, and every LLM reply passes deterministic promise, URL-allowlist, OTP-phishing, and length guardrails.

---

## 3. Data Model (8 SQLAlchemy Tables)

Defined in [app/models.py](app/models.py). Tables are auto-created on startup via `Base.metadata.create_all`; works on both **PostgreSQL** (production, `postgresql+asyncpg://`) and **SQLite** (local dev/tests).

```mermaid
erDiagram
    conversations ||--o{ messages : contains
    conversations ||--o{ timeline_events : logs
    conversations ||--o{ writeback_ledger : tracks

    conversations {
        string id PK
        string tenant_key_hash
        text tms_api_key_enc
        string awb
        string brand
        string reason_code
        int attempt_no
        int cod_amount
        string customer_phone_masked
        string language
        string state
        json pending_proposal
        string outcome_action
        json outcome_payload
        string payment_link
        bool opted_out
        int reminder_count
        bool human_takeover
        bool is_eval
        float total_cost_inr
        datetime resolved_at
    }

    messages {
        int id PK
        string conversation_id FK
        string role
        text text
        string language
        json masked_prompt_json
        string provider
        string model
        int tokens_in
        int tokens_out
        float cost_inr
        int latency_ms
        bool guardrail_triggered
        string guardrail_reason
    }

    timeline_events {
        int id PK
        string conversation_id FK
        string awb
        string event_type
        string summary
        json details_json
    }

    writeback_ledger {
        int id PK
        string idempotency_key UK
        string conversation_id FK
        string awb
        string action
        json payload_json
        string status
        int http_status
        int attempts
        bool reconciled
        json response_json
        text last_error
    }

    app_settings {
        string id PK
        string default_ops_contact
        string default_tone
        string default_language
        json default_allowed_actions
        int reminder_after_seconds
        int max_reminders
        string ops_desk_name
    }

    brand_configs {
        string brand PK
        string tone
        json allowed_actions
        string default_language
        string ops_contact
        bool allow_discounts
    }

    opt_outs {
        int id PK
        string tenant_key_hash
        string awb
        string conversation_id
        datetime opted_out_at
    }

    pincode_cache {
        string pincode PK
        bool valid
        bool serviceable
        datetime checked_at
    }
```

### Table Responsibilities
| Table | Key Design Detail |
|---|---|
| `conversations` | Stores **masked phone only** (`customer_phone_masked`) and **Fernet-encrypted** per-tenant TMS API key (`tms_api_key_enc`, or `__LOCAL_DEMO_MODE__` sentinel for explicit offline demo threads). Indexed on `(tenant_key_hash, awb)`. |
| `messages` | Full thread transcript plus X-ray audit fields (`masked_prompt_json`, provider/model, tokens, INR cost, latency, guardrail triggers). |
| `timeline_events` | Ordered event rail powering both the Live Demo pipeline trace and Ops Console history (`POST_RESOLVE_LLM_REPLY`, `PINCODE_REJECTED`, `BRAND_POLICY_BLOCKED`, etc.). |
| `writeback_ledger` | Unique deterministic `idempotency_key` (`PENDING` / `COMMITTED` / `RECONCILED` / `FAILED`) guaranteeing 0 duplicate TMS bookings across retries, dropped responses, and background outbox replay. |
| `app_settings` | Singleton row (`id="default"`) seeded from env vars (`DEFAULT_OPS_CONTACT`, `REMINDER_AFTER_SECONDS`, `MAX_REMINDERS`, `OPS_DESK_NAME`), editable live via `PUT /api/settings`. |
| `brand_configs` | Per-brand overrides (`tone`, `allowed_actions`, `default_language`, `ops_contact`); `allow_discounts` is hard-locked `False`. |
| `opt_outs` | Unique constraint on `(tenant_key_hash, awb)` so opt-outs persist per tenant even if a new NDR event arrives for the same AWB. |
| `pincode_cache` | TTL-cached results from `GET /v1/pincodes/{pin}` (`valid` + `serviceable`) to conserve the 30 RPM quota. |

---

## 4. Key Request Flows

### A. Automated Eval Hook (`POST /api/eval/conversations/{conversation_id}/messages`)
1. Acquire per-conversation lock; load conversation, decrypt tenant TMS key, and load live `brand_configs`.
2. Run deterministic hard gates (`OPTED_OUT`, `HUMAN_TAKEOVER`, `STOP`, `CLOSED_POLITE`, `RESOLVED`) and ₹0 fast-paths (pure confirmation, abuse, discount demand).
3. Scrub PII (`scrub_pii_for_llm`) and wrap untrusted customer text in randomized delimiter tags before calling Gemini (1 call/turn, multi-model fallback chain, deterministic rules fallback on timeout/429/5xx).
4. Validate slots (live cached pincode `valid + serviceable`, IST `today..+3` excluding Sundays, deterministic `_extract_address_fields` backfill when Gemini omits `landmark`).
5. On confirmation, run `execute_writeback()` **synchronously** with `Idempotency-Key` and read-before-retry reconciliation, persist `writeback_ledger` + `timeline_events`, commit DB transaction, and **only then** return HTTP `200`.

### B. Read-Before-Retry Reconciliation (`app/tms_client.py`)
1. Check `writeback_ledger` for `idempotency_key`. If already `COMMITTED` or `RECONCILED`, return cached result with **0 TMS calls**.
2. On retry attempts (`ledger.attempts > 1`) or after a timeout / dropped response / 5xx, call `GET /v1/shipments/{awb}` **before** re-posting.
3. If shipment state already matches the target payload, mark `RECONCILED` and increment `double_bookings_prevented` — **zero duplicate POSTs**.
4. Background outbox replay (`OUTBOX_RETRY_INTERVAL_SECONDS=30` on Render or `POST /api/ops/retry-failed-writebacks`) replays transient `FAILED`/`PENDING` rows safely using the exact same ledger and locks, skipping permanent 4xx validation errors, local demo threads, and `OPTED_OUT`/`CLOSED_POLITE` threads.

### C. Multi-Tenant Rate Limiting
- Independent sliding-window **30 RPM** limiter per `tms_api_key` hash (`TenantRateLimiter` in `app/tms_client.py`).
- Interactive/eval calls pass `priority=True`; background polling passes `priority=False` and reserves headroom so polling never starves live customer turns.

---

## 5. Key Trade-Offs

| Decision | Benefit | Trade-Off / Scaling Path |
|---|---|---|
| **No LangChain / Redis / Celery** | Low latency (~808 ms live / ~34 ms fallback), zero extra infra cost, auditable deterministic state machine. | Single-process scheduling; if scaled beyond one instance (>1,000 RPM), move rate limiter & `_conv_locks` to Redis or Postgres advisory locks (`writeback_ledger` is already DB-backed). |
| **Single Uvicorn worker (`--workers 1`)** | In-process per-tenant rate limiter and conversation locks remain strictly consistent. | Vertical CPU scaling only until distributed locks are added. |
| **Synchronous eval write-backs** | Automated grader receives HTTP `200` only after TMS write-back is verified committed. | Adds TMS round-trip latency to confirmation turns (mitigated by strict timeouts & caching). |
| **Dual DB support (Postgres + SQLite)** | Zero-setup local dev & fast in-memory pytest suite alongside Neon PostgreSQL in prod. | Schema changes use additive `Base.metadata.create_all` tables (`app_settings`) rather than Alembic migrations. |
| **No auth/RBAC on demo Ops Console** | Frictionless evaluator access in incognito with zero test-login setup. | Must add SSO/RBAC before exposing to the 40-person Gurugram ops desk. |
| **Fernet-encrypted tenant keys at rest** | Zero raw TMS keys stored in DB, logs, or API responses. | Rotating `KEY_ENCRYPTION_SECRET` makes older rows undecryptable (handled gracefully with `409 Conflict` instead of `500`). |
| **Text-only pilot channel** | Keeps latency, cost (< ₹0.04/rescued), and safety auditing tight; avoids unreliable free-tier voice/media pipelines. | Images, audio notes, and calls are not processed; non-responders escalate to `HANDED_TO_OPS`. |
| **Flat module layout (`app/agent.py`, `app/main.py`, `Simulator.tsx`, `OpsConsole.tsx`)** | Fast 5-day iteration and easy end-to-end tracing. | Five files grew large (800–1,600 lines); natural follow-up is splitting FastAPI `APIRouter`s, shared parsers (`app/parsers.py`), and shared `<WhatsAppThread />` / `<TmsStatusBadge />` components. |

---

## 6. Module Map

| Layer | Files |
|---|---|
| API, middleware, workers, SPA | [app/main.py](app/main.py) |
| State machine, locks, reminders, outbox replay | [app/agent.py](app/agent.py) |
| Resilient TMS client, rate limiter, reconciliation | [app/tms_client.py](app/tms_client.py) |
| Gemini REST client, fallback parser, post-resolve Q&A | [app/llm.py](app/llm.py) |
| PII scrubbing, prompt-injection defense, output guardrails | [app/safety.py](app/safety.py) |
| IST date validation & Sunday rejection | [app/dates.py](app/dates.py) |
| Script & Hinglish detection (`en`/`hinglish`/`hi`/`ta`) | [app/languages.py](app/languages.py) |
| SQLAlchemy ORM models & async engine | [app/models.py](app/models.py), [app/db.py](app/db.py) |
| Pydantic schemas & contact/desk validators | [app/schemas.py](app/schemas.py) |
| Fernet crypto, key hashing, idempotency keys, masking | [app/security.py](app/security.py) |
| Config & Postgres URL normalizer | [app/config.py](app/config.py) |
| Isolated offline demo mock (`pilot_pack/ndr_events.jsonl`) | [app/local_demo.py](app/local_demo.py) |
| Multilingual reply templates | [app/templates.py](app/templates.py) |
| Ops Console, Live Demo, Brand Policy, Overview UI | [frontend/src/components/](frontend/src/components/) |
| G1 eval harness & live smoke test | [eval/run_eval.py](eval/run_eval.py), [eval/smoke_test.py](eval/smoke_test.py) |
