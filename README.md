# Dellivery NDR Rescue

Multilingual WhatsApp-style COD Non-Delivery Report (NDR) recovery agent, resilient multi-tenant TMS integration, and real-time Ops Console — built for **India AI Open Round 2 (Forward Deployed Engineer · Build)**.

- **Live Demo & Ops Console:** https://dellivery-ndr-rescue-nho3.onrender.com *(Render Docker + Neon PostgreSQL 18.7, `EVAL_HOOKS_ENABLED=true`, 5-min uptime pinger on `/healthz`)*
- **Discovery Note (M1):** [docs/discovery.md](docs/discovery.md)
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
6. **Grounded PII, Prompt-Injection & Output Safety (M6):**
   - Stored TMS phone numbers, full customer names, and original street addresses are **never** sent to Gemini or logs.
   - Customer messages have phones (including dotted/parenthesized forms), emails, UPI IDs, card numbers, Aadhaar-like numbers, and PAN scrubbed before calling Gemini *(6-digit pincodes are preserved for validation; address text during `ADDRESS_ISSUE` is preserved solely for structured extraction and redacted from logs)*.
   - **Prompt-injection defense:** Repeated case-insensitive delimiter stripping + randomized per-request nonce tags (`<customer_message_...>`), with external `courier_remark` (`[:200]`) and `recent_turns` (`[:400]`) sanitized and framed as untrusted data.
   - **Output safety guardrail:** Tightened local-window anti-promise check (ignoring filler negations like `"no problem"` / `"no hidden fees"`) blocks unauthorized refund/discount/free-delivery promises across EN, Hinglish, HI, and TA, alongside allowed-URL allowlisting (only the exact saved `payment_link` is allowed), OTP/CVV/PIN phishing-request detection, and a 600-character length cap.
   - `redact_secrets()` strips `Bearer`, `x-goog-api-key`, `tms_...`, `AIza...`, and `?key=` patterns from logs and recorded TMS errors.
   - `STOP` works in every state (while carefully distinguishing angry abuse like `"stop wasting my time"`).
7. **Unified Modern WhatsApp Web UI & Real-Time Pipeline Trace:** Both **Live Demo** and **Ops Console** share a current WhatsApp Web thread layout (light header, Meta Verified badge, inline SVG doodle wallpaper, grouped speech-tail bubbles, inline timestamps/blue ticks, typing indicator, floating pill composer with circular `Mic ↔ Send` button) paired with a connected **Semantic Flow** colored timeline rail (Sky → Indigo → Teal → Emerald, Amber on validation rejections, Rose on guardrail/policy blocks). In **Live Demo**, pipeline stages start **colourless** until executed and animate sequentially on each reply — visibly loading and ticking off fast local steps (`<1ms` PII Scrubbing) before syncing Stage 3 with the backend call and respecting `prefers-reduced-motion`. Live Demo also provides **dynamic context-aware reply chips** driven by `state`, `reason_code`, `pending_proposal`, `language`, and latest rejection events (with IST non-Sunday date awareness and a collapsible `Traps ▾` toggle), plus expandable masked LLM payloads, exact `Idempotency-Key` + retry/reconciliation trace, human takeover toggle, 1-reminder cap, live brand policy enforcement (G2), ₹/rescued unit economics, and 1-click masked exception CSV export.
8. **Safe Encryption-Key Drift Handling:** Undecryptable legacy `tms_api_key_enc` rows roll back cleanly and return `409 Conflict` with an actionable message on `POST /api/simulator/{id}/message` instead of leaving partial inbound writes or throwing an unhandled `500`.
9. **TMS Health, Outage Resilience & Automatic Recovery:**
   - **Live status probe (`GET /api/tms/health`):** Single-attempt check (no retry storm, optional custom key via `X-TMS-API-Key` header only, 5s cooldown cache for the server key) reporting clear explanations for `connected`, `no_key`, `auth_error` (401/403), `rate_limited` (429), `server_error` (5xx), and `unreachable`. Mirrored in the top bar and Live Demo status pill with a compact error/reliability drawer and expandable custom key override.
   - **Smart polling & graceful fallback:** Zero background polling while TMS is live (saves the 30 RPM quota; health updates passively on real calls). On start/pincode/writeback errors, displays the exact explanation and gracefully falls back to **Offline Mode** (`pilot_pack/ndr_events.jsonl`, strictly isolated from `/api/eval/*`). While in **Offline Mode**, polls `/api/tms/health` every 10s — auto-returning to Live Mode after fallback recovery, or surfacing `Offline · TMS online` with a **Go Live** button when toggled manually.
   - **Outbox replay & degraded start:** Transient `FAILED`/`PENDING` write-backs replay safely via `POST /api/ops/retry-failed-writebacks` (or `OUTBOX_RETRY_INTERVAL_SECONDS=30` on Render) using identical `Idempotency-Key`s and read-before-retry reconciliation (`GET /v1/shipments/{awb}` runs **before** any replay POST). `start_conversation` degrades gracefully if either `get_ndr_by_awb` or `get_shipment` alone returns 5xx. Offline demo threads are clearly labeled outside the WhatsApp phone UI (toolbar badge, trace `Simulated TMS` chip, amber Stage 5 `SIMULATED` pill, and `Local` queue tag).
10. **One-Time Dynamic Post-Confirmation (`RESOLVED`) Replies:** After confirmation, the chat composer remains open (while `CLOSED_POLITE` stays locked) and strictly read-only (**0 extra TMS writes**):
    - **₹0 paths (do NOT consume the `1/1` LLM slot):** `STOP` opt-out, pure thanks (`POST_RESOLVE_ACK`), short double-check reconfirmation questions (`"Is it confirmed?"`, `"confirm ho gaya?"`, Hindi/Tamil equivalents), abuse, and discount demands.
    - **Strict 1-time dynamic Q&A (`POST_RESOLVE_LLM_REPLY`, zero DB migration):** The first substantive query after `RESOLVED` invokes a guarded read-only `reply_post_resolve()` call once (no raw `line1`, phone, or name sent to Gemini; exact saved addresses and payment links rendered locally to prevent leaks/hallucinated URLs; `check_output_safety()` enforced).
    - **All subsequent queries:** Skip the LLM completely (`post-resolve-support-v1`, ₹0, 0 writes) and return the customer-service contact template (`ops_contact`, `POST_RESOLVE_SUPPORT_REDIRECT`).
11. **Runtime Global Defaults & Flexible Brand Policy (`app_settings`, `brand_configs`):**
    - Env defaults (`DEFAULT_OPS_CONTACT`, `REMINDER_AFTER_SECONDS`, `MAX_REMINDERS`, `OPS_DESK_NAME`) seed a singleton `app_settings` table editable live from **Brand Policy & Defaults** via `GET /api/settings` and `PUT /api/settings`.
    - Updating `default_ops_contact` with `propagate_default_contact=true` updates brands still using the previous default while leaving explicitly customized brands untouched.
    - Supports arbitrary free-text brand overrides (datalist seeded from `known_brands` returned by `GET /api/brands`), `DELETE /api/brands/{brand}` to revert an override to global defaults, dynamic `ops_desk_name` / `max_reminders` across handoffs & UI, and spaced phone numbers in support contacts (URLs, HTML, and control chars remain blocked). `allow_discounts` stays hard-locked to `false`.
12. **Scrollable WhatsApp Threads, `Active` Queue Filter & Address Backfill:**
    - Both **Live Demo** and **Ops Console** lock their flex height to the viewport (bounded heights on `< 980px`/`< 1120px`), contain thin scrollable chat panes with container-scoped auto-scroll and a floating **`↓` jump-to-latest** button when scrolled up (respecting reading position during Ops auto-refresh).
    - **Ops Console** adds an **`Active`** filter pill (`GET /api/conversations?state=ACTIVE`) grouping `AWAITING_REPLY`, `COLLECTING_DETAILS`, `AWAITING_CONFIRMATION`, and `REMINDED` while keeping **`All`** (including resolved proof) as default.
    - When live Gemini returns `address_update` with a missing `line1`, `landmark`, or `pincode` (e.g., gluing `"near ..."` into `line1`), `app/agent.py` backfills the missed fields via `_extract_address_fields()` and cleans duplicated landmark suffixes from `line1`.

### Security & Compliance Controls
- **Path Traversal & Static Serving:** `serve_spa` resolves paths against `_DIST_ROOT` and enforces `candidate.is_relative_to(_DIST_ROOT)`.
- **SQL Injection Hygiene:** All database queries use parameterized SQLAlchemy 2.0 ORM statements; `list_conversations` `ilike` search escapes `\`, `%`, and `_` wildcards and caps `q` at 100 chars.
- **AWB URL/Path Validation:** `validate_awb()` enforces `^[A-Za-z0-9_-]{1,64}$` in `TMSClient`, `EvalCreateConversationRequest`, and `/webhooks/tms`.
- **State-Machine & Concurrency Hardening:** Per-conversation `_conv_locks` protect `handle_customer_message`, `send_reminder`, and `replay_failed_writebacks`; outbox replay refreshes state and skips non-`opt_out` rows for `OPTED_OUT` / `CLOSED_POLITE` threads and mismatched actions on `RESOLVED` threads; `_commit_proposal()` re-checks live `brand_cfg.allowed_actions` right before TMS write-back; `toggle_takeover` blocks `OPTED_OUT` (`409`) and restores `CLOSED_POLITE` / `AWAITING_CONFIRMATION` instead of blindly resetting to `AWAITING_REPLY`.
- **CSV Formula Injection & Input Bounds:** `export_exceptions_csv` prefixes leading `=`, `+`, `-`, `@`, tab, and CR characters with `'`. Request schemas enforce `max_length` caps (`text ≤ 2000`, `customer_name ≤ 120`) and safe-format validation on `BrandConfigUpdate.ops_contact` / `AppSettingsUpdate.default_ops_contact` (blocks URLs, HTML, and control characters while allowing emails, handles, and spaced phone numbers).
- **Webhook & HTTP Hardening:** `/webhooks/tms` enforces a 256 KB body limit and optional HMAC-SHA256 verification (`X-TMS-Signature`) when `TMS_WEBHOOK_SECRET` is configured. Responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy`. The `Dockerfile` runs as a non-root `appuser`.

> **Production Configuration Requirement (`KEY_ENCRYPTION_SECRET`):** When `APP_ENV=production`, the service validates at startup that `KEY_ENCRYPTION_SECRET` is configured to a strong secret (at least 24 characters) and refuses to start if it is missing or too short. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep the same secret across redeploys — rotating it prevents decrypting previously stored tenant API keys (resulting in `409 Conflict` prompts to start a fresh scenario). On Render, `render.yaml` generates this automatically via `generateValue: true`.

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
copy .env.example .env      # fill GEMINI_API_KEY, DEFAULT_TMS_API_KEY, KEY_ENCRYPTION_SECRET (and optional TMS_WEBHOOK_SECRET)

# Run unit + fault-injection + E2E + security compliance tests (41 tests)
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

## Non-Text Input Handling (Media, Audio, Calls & Emojis)
- **Simulator & Ops UI buttons (Video, Voice, Search, Menu, Emoji, Attach/`+`, empty-input Mic):** Client-side simulation easter eggs show a brief toast explaining the button is not active — zero backend calls, zero LLM tokens, and zero `STOP`-compliance risk.
- **Images, documents & video attachments:** Not supported in this text-only build. Only text payloads are accepted (`{"text": "..."}`); no files are uploaded, stored, or processed, and no TMS write is triggered.
- **Voice notes / audio:** Not supported or transcribed. Customers are expected to reply via text (English, Hinglish, Hindi, or Tamil).
- **Voice / video calls:** Not included in the build (free Twilio trial only dials verified numbers). Non-responders escalate to `HANDED_TO_OPS` so the human ops desk can follow up directly.
- **Emojis:** Typed emojis pass through safely without breaking parsing or language detection (`detect_language` keeps the thread's current language when no script letters appear). Pure-emoji replies are evaluated through the guarded LLM/fallback path rather than blindly triggering a state change.

---

## Deliberate Non-Scope
- **Outbound voice calls:** Intentionally out of scope (free Twilio trial only dials verified numbers); non-responders escalate to `HANDED_TO_OPS` for the human desk.
- **Auth/RBAC:** Omitted on the demo Ops Console so evaluators can inspect live without friction; add SSO/RBAC before exposing to the 40-person Gurugram desk.
- **No LangChain/Redis/Celery:** Keeps latency low, failures debuggable, and every line understandable.
