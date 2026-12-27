# Dellivery NDR Rescue

Multilingual WhatsApp-style COD Non-Delivery Report (NDR) recovery agent, resilient multi-tenant TMS integration, and real-time Ops Console — built for **India AI Open Round 2 (Forward Deployed Engineer · Build)**.

**[Live Demo & Ops Console](https://dellivery-ndr-rescue-nho3.onrender.com)** · **[Architecture](ARCHITECTURE.md)** · **[Discovery Note (M1)](docs/discovery.md)** · **[Build Diary](docs/dev_diary.md)** · **[Eval Report (G1)](eval/report.md)**

---

## At a Glance

| Metric | Result | Target / Fault Condition |
|---|---:|---|
| **Fallback Outcome Accuracy** | **300 / 300 (100.0%)** | Full `sample_conversations.jsonl` |
| **Live Gemini Accuracy** | **30 / 30** + **11 / 11** bad pincodes | EN · Hinglish · HI · TA |
| **TMS Double-Bookings** | **0** *(51/51 dropped writes reconciled)* | 15% 500s + 25% dropped writes |
| **Cost per Rescued Shipment** | **₹0.0145** *(live 30)* · **₹0.0318** *(live pin 11)* | Target: **< ₹10.00** |
| **Automated Test Suite** | **41 / 41 passed** | Unit, fault-injection, E2E & security |

---

## The Problem & What It Does

~18% of COD shipments fail on the first attempt, costing brands **₹150–₹200** per return-to-origin (RTO) while a manual phone desk reaches only ~35% of customers. **Dellivery NDR Rescue** automates recovery safely:

- **Multilingual Script Mirroring:** Detects and replies in English, Romanized Hinglish, Hindi (Devanagari), or Tamil (Tamil script) — even when `preferred_language` is `null` (30.7% of the 2,000-row pilot pack).
- **Grounded Rescue Flows:** Handles reschedule slots (IST `today..+3`, Sunday rejection), live pincode-verified address fixes (including automatic landmark backfill when the LLM omits one), prepaid/UPI switching with payment link, and RTO confirmations.
- **Zero Double-Bookings:** Every TMS write uses a deterministic `Idempotency-Key` + `writeback_ledger` with **read-before-retry reconciliation** before any retry POST.
- **Full Ops Visibility:** Real-time **Ops Console** with KPI strip, `Active` / status queue filters, human takeover, 1-reminder cap, masked prompt/ledger X-ray, CSV export, and live **Brand Policy & Global Defaults**.

---

## Architecture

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

For the full **state machine**, **8-table ER data model**, **request flows**, and **engineering trade-offs**, see **[ARCHITECTURE.md](ARCHITECTURE.md)**.

---

## Evaluation Results (G1)

Tested against `sample_conversations.jsonl` with **15% simulated 500s and 25% dropped write responses**:

| Metric | Fallback ([eval/report.md](eval/report.md)) | Live Gemini 30 ([eval/report_live_30.md](eval/report_live_30.md)) | Live Pincode 11 ([eval/report_live_pincode11.md](eval/report_live_pincode11.md)) |
|---|---:|---:|---:|
| Conversations tested | **300** | **30** | **11** |
| Outcome accuracy | **300 / 300 (100.0%)** | **30 / 30 (100.0%)** | **11 / 11 (100.0%)** |
| Languages (`en` / `hinglish` / `hi` / `ta`) | **94/94 · 88/88 · 69/69 · 49/49** | **12/12 · 6/6 · 9/9 · 3/3** | **2/2 · 6/6 · 2/2 · 1/1** |
| Malformed pincode rejections | **11 / 11 (100.0%)** | *0/0 in slice* | **11 / 11 (100.0%)** |
| Unauthorized promise violations | **0** | **0** | **0** |
| TMS double-bookings under faults | **0** *(51/51 reconciled)* | **0** *(8/8 reconciled)* | **0** *(6/6 reconciled)* |
| Cost per rescued shipment | **₹0.0000** | **₹0.0145** | **₹0.0318** |
| Latency p50 / p95 | **33.6 ms / 62.8 ms** | **808.1 ms / 1884.8 ms** | **4549.0 ms / 9244.7 ms** *(incl. 429/503 failovers)* |

Run live against your Gemini key anytime (without overwriting the 300-convo baseline):
```bash
python eval/run_eval.py --mode live --out-prefix report_live
```

---

## Automated Eval Hooks (`EVAL_HOOKS_ENABLED=true`)

Required endpoints kept verbatim. `POST /api/eval/conversations/{conversation_id}/messages` commits and verifies the TMS write-back **synchronously before returning**.

- `POST /api/eval/conversations`
  - Request: `{"awb": "...", "tms_api_key": "..."}`
  - Response: `{"conversation_id": "...", "messages": [{"text": "..."}]}`
- `POST /api/eval/conversations/{conversation_id}/messages`
  - Request: `{"text": "..."}`
  - Response: `{"messages": [{"text": "..."}]}`

---

## Test Logins & Evaluator Access

- **No login required:** The demo **Ops Console**, **Overview**, **Live Demo**, and **Brand Policy & Defaults** tabs are intentionally open without auth so evaluators can inspect live in incognito with zero friction.
- **TMS API Key options in Live Demo:**
  1. Uses the server's configured `DEFAULT_TMS_API_KEY` automatically.
  2. Click the **TMS status pill** to supply a custom session `X-TMS-API-Key` (never stored in URLs or logs).
  3. Toggle **Offline Mode** to test safely on `data/pilot_pack/ndr_events.jsonl` with zero live TMS writes (strictly isolated from `/api/eval/*`).

---

## Feature Status

| Feature | Status | Notes |
|---|---|---|
| Multilingual chat (`en`, `hinglish`, `hi`, `ta`) | **Working** | Script & Hinglish detection even when `preferred_language` is `null` |
| Reschedule (IST `today..+3`, no Sundays) | **Working** | Rejects Sunday dates (`422 SUNDAY`); parses `28 morning`, `28 Dec`, ISO |
| Address fix + live pincode validation | **Working** | Cached `valid` + `serviceable` check; automatic landmark backfill |
| Prepaid / UPI switch + payment link | **Working** | Renders exact saved payment link locally |
| RTO confirmation & `STOP` opt-out | **Working** | `STOP` works in every state; distinguishes angry abuse |
| Idempotent writeback ledger & outbox replay | **Working** | Read-before-retry reconciliation; 30s replay worker on Render |
| 1-time post-confirmation (`RESOLVED`) Q&A | **Working** | 0 extra TMS writes; ₹0 thanks/reconfirmations; 1 guarded LLM Q&A |
| TMS health probe & Offline Mode auto-recovery | **Working** | Zero polling while live; 10s recovery polling in Offline Mode |
| Ops Console (`Active` filter, takeover, CSV, X-ray) | **Working** | Scrollable WhatsApp panes, `↓` jump-to-latest, masked CSV export |
| Brand Policy & Global Defaults (`app_settings`) | **Working** | Free-text brands, contact propagation, `allow_discounts` hard-locked `false` |
| Security & PII hardening | **Working** | Fernet keys, PII/secret scrubbing, prompt-injection nonces, CSV formula safety |
| Decorative WhatsApp icons (call/video/attach/emoji/mic) | **Simulation** | Client-side toast easter eggs; zero backend/LLM calls |
| Media/audio uploads, voice/video calls | **Not Included** | Text-only build (see Non-Text Input Handling below) |
| Ops Console Auth / RBAC | **Not Included** | Omitted intentionally for frictionless evaluator access |

---

## AI Usage Log

| Layer | Model / Tool | Exact Purpose |
|---|---|---|
| **Runtime (in-product)** | Gemini REST API (`gemini-3.1-flash-lite` → `gemini-flash-lite-latest` → `gemini-2.5-flash` → `gemini-flash-latest`) | Structured intent/slot extraction (1 call/turn, PII-scrubbed) and 1-time read-only post-resolve Q&A. Always backed by a zero-LLM deterministic fallback (`300/300` accuracy). |
| **Development** | Antigravity (AI coding assistant) | Scaffolding, architecture & security audits, test drafting, UI polish, and documentation edits — reviewed, tested (`41/41`), and verified manually before commit. |

---

## Deep-Dive Details

<details>
<summary><strong>Security, Privacy & Prompt-Injection Controls (click to expand)</strong></summary>

- **PII & Secret Hygiene:** Stored TMS phones, full names, and original street addresses are never sent to Gemini or logs. Inbound phones, emails, UPI IDs, cards, Aadhaar-like numbers, and PAN are scrubbed via `scrub_pii_for_llm()` before calling Gemini *(6-digit pincodes and customer-typed address corrections during `ADDRESS_ISSUE` are preserved solely for extraction and redacted from logs)*. `redact_secrets()` strips `Bearer`, `x-goog-api-key`, `tms_...`, `AIza...`, and `?key=` patterns.
- **Prompt-Injection & Output Safety:** Repeated case-insensitive delimiter stripping + randomized nonce tags (`<customer_message_...>`); `courier_remark` (`[:200]`) and `recent_turns` (`[:400]`) framed as untrusted data. Post-LLM guardrails enforce local-window anti-promise checks (EN/Hinglish/HI/TA, ignoring fillers like `"no problem"`), URL allowlisting (only saved `payment_link`), OTP/CVV/PIN phishing checks, and a 600-character cap.
- **Web & Container Hardening:** `serve_spa` enforces `candidate.is_relative_to(_DIST_ROOT)` (path traversal safe); parameterized SQLAlchemy 2.0 ORM queries (`ilike` wildcards escaped); `validate_awb()` (`^[A-Za-z0-9_-]{1,64}$`); CSV formula injection neutralized; `/webhooks/tms` 256 KB cap + optional HMAC-SHA256 (`X-TMS-Signature`); security headers (`nosniff`, `DENY`, `Referrer-Policy`, `Permissions-Policy`); non-root `appuser` in `Dockerfile`.
- **State-Machine & Encryption Guards:** Per-conversation `_conv_locks` serialize turns, reminders, and outbox replay; `_commit_proposal()` re-checks live `brand_configs.allowed_actions`; `toggle_takeover` blocks `OPTED_OUT` (`409`); undecryptable legacy `tms_api_key_enc` rows return `409 Conflict` instead of `500`.
- **Production Requirement (`KEY_ENCRYPTION_SECRET`):** When `APP_ENV=production`, startup refuses to boot unless `KEY_ENCRYPTION_SECRET` is ≥ 24 characters (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Render generates it automatically via `render.yaml`. Keep it unchanged across redeploys.

</details>

<details>
<summary><strong>TMS Resilience, Offline Mode & 1-Time Post-Resolve Q&A (click to expand)</strong></summary>

- **Health Probe (`GET /api/tms/health`):** Single-attempt check (header-only optional `X-TMS-API-Key`, 5s cache for server key) returning plain-English explanations for `connected`, `no_key`, `auth_error`, `rate_limited`, `server_error`, and `unreachable`. Zero background polling while live.
- **Offline Mode & Recovery:** Falls back to `data/pilot_pack/ndr_events.jsonl` (strictly isolated from `/api/eval/*`) and polls `/api/tms/health` every 10s until TMS recovers. Offline rows carry clear external badges (`Local`, `Simulated TMS`, `SIMULATED`).
- **Outbox Replay & Degraded Start:** `POST /api/ops/retry-failed-writebacks` (or `OUTBOX_RETRY_INTERVAL_SECONDS=30` on Render) replays transient `FAILED`/`PENDING` writes with identical `Idempotency-Key`s and read-before-retry reconciliation. `start_conversation` degrades gracefully if either `get_ndr_by_awb` or `get_shipment` alone returns 5xx.
- **1-Time Post-Resolve Q&A:** After `RESOLVED`, the composer stays open (`CLOSED_POLITE` stays locked) with **0 extra TMS writes**. Thanks, short double-checks (`"Is it confirmed?"`, `"confirm ho gaya?"`), abuse, and discount demands run at ₹0 without consuming the budget; the first substantive query gets 1 guarded read-only LLM answer; all subsequent queries return `ops_contact` (`POST_RESOLVE_SUPPORT_REDIRECT`).

</details>

<details>
<summary><strong>Ops Console, Brand Policy & Global Defaults (click to expand)</strong></summary>

- **Scrollable WhatsApp UI:** Both **Live Demo** and **Ops Console** share a modern WhatsApp Web thread layout locked inside scrollable viewport-bounded panes with thin scrollbars, container-scoped auto-scroll (preserving reading position during Ops auto-refresh), a floating **`↓` jump-to-latest** button, dynamic context-aware reply chips (IST non-Sunday dates + collapsible `Traps ▾`), and a colourless → coloured live pipeline trace.
- **`Active` Queue Filter:** `GET /api/conversations?state=ACTIVE` groups `AWAITING_REPLY`, `COLLECTING_DETAILS`, `AWAITING_CONFIRMATION`, and `REMINDED` while keeping **`All`** (including resolved proof) as default.
- **Runtime Global Defaults (`app_settings`):** `GET/PUT /api/settings` configures `default_ops_contact` (with smart propagation to brands still using the old default), `default_tone`, `default_language`, `default_allowed_actions`, `reminder_after_seconds`, `max_reminders`, and `ops_desk_name` (seeded from `.env`).
- **Flexible Brand Policy (`brand_configs`):** Free-text brand overrides with suggestions from `known_brands`, `DELETE /api/brands/{brand}` to revert to global defaults, spaced phone numbers allowed in contacts (URLs/HTML/control chars blocked), and `allow_discounts` hard-locked `false`.

</details>

---

## Non-Text Input Handling

| Input | Current Behavior |
|---|---|
| **UI buttons** (Video, Voice, Search, Menu, Emoji, Attach/`+`, empty-input Mic) | Client-side simulation easter eggs show a brief toast — zero backend calls, zero LLM tokens, zero `STOP` risk. |
| **Images, documents & video attachments** | Not supported in this text-only build. Only `{"text": "..."}` payloads are accepted; no files are uploaded, stored, or processed. |
| **Voice notes / audio** | Not supported or transcribed. Customers reply via text (EN, Hinglish, HI, or TA). |
| **Voice / video calls** | Not included (free Twilio trial only dials verified numbers). Non-responders escalate to `HANDED_TO_OPS`. |
| **Emojis** | Pass through safely without breaking parsing or language detection (`detect_language` preserves the thread language). Pure-emoji replies go through the guarded LLM/fallback path rather than blindly committing a state change. |

---

## Quickstart & Deployment

### Local Setup (`.env.example`)
```bash
python -m venv .venv
.venv\Scripts\activate          # or: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # fill GEMINI_API_KEY, DEFAULT_TMS_API_KEY, KEY_ENCRYPTION_SECRET

# Run all 41 tests (unit, fault-injection, E2E, security compliance)
pytest -v

# Build frontend (served from FastAPI single origin)
cd frontend && npm install && npm run build && cd ..

# Start server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Key environment variables in [`.env.example`](.env.example): `DATABASE_URL`, `TMS_BASE_URL`, `DEFAULT_TMS_API_KEY`, `KEY_ENCRYPTION_SECRET`, `TMS_WEBHOOK_SECRET` (optional), `GEMINI_API_KEY`, `GEMINI_MODELS`, `EVAL_HOOKS_ENABLED`, `DEFAULT_OPS_CONTACT`, `REMINDER_AFTER_SECONDS`, `MAX_REMINDERS`, `OPS_DESK_NAME`, `AUTO_POLL_INTERVAL_SECONDS`, `OUTBOX_RETRY_INTERVAL_SECONDS`.

### Deploy Options (₹0 Free Tier)
1. **Render Docker + Neon/Supabase Postgres ([`render.yaml`](render.yaml)):** Set `DATABASE_URL` (`postgresql+asyncpg://...`), `GEMINI_API_KEY`, `DEFAULT_TMS_API_KEY` (`KEY_ENCRYPTION_SECRET` auto-generated). Ping `/healthz` every 5–10 min to prevent idle spin-down.
2. **Hugging Face Spaces (Docker) + Postgres:** Same env vars with `PORT=7860`.
3. **VM / Docker Compose ([`docker-compose.yml`](docker-compose.yml)):** Set `DOMAIN=<your-domain>` and run `docker compose up -d --build` (FastAPI + Postgres 16 + Caddy auto-HTTPS).

---

## Deliberate Non-Scope
- **Outbound voice calls:** Intentionally out of scope (free Twilio trial only dials verified numbers); non-responders escalate to `HANDED_TO_OPS`.
- **Auth/RBAC on demo Ops Console:** Omitted so evaluators can inspect live without friction.
- **No LangChain / Redis / Celery:** Keeps latency low, failure modes transparent, and every line readable.
