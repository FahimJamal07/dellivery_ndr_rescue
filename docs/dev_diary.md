# 3-Day Build Diary — Dellivery NDR Rescue

Just writing down how the last few days went while everything is still fresh — what I looked at first, what broke, what actually worked, and how I ended up getting this live.

---

## Day 1 — Understanding the Problem, Digging Into the Data, and Getting Something Working

Before writing any code, I forced myself to sit down and actually read the problem statement, client brief, and kickoff call notes properly. Once I did, the whole thing stopped feeling like "build a WhatsApp bot" and started feeling like a real ops problem.

Dellivery loses brands over failed cash-on-delivery orders. Their ops team in Gurugram calls people from a spreadsheet, reaches barely a third of them, and by then the courier has already sent the parcel back. Every return-to-origin eats ₹150–₹200 in freight. On top of that, their legacy shipping system is flaky, rate-limited, drops events, and worst of all — if you retry a failed write blindly, the courier ends up getting the same order twice.

The kickoff call made the human side really clear too. Customers reply in English, Hinglish, Hindi script, and Tamil script. Some are rude or frustrated. Some just say STOP. Brands will lose their minds if the bot ever promises a discount or refund. And nobody wants spam — one reminder max, then hand it over to the ops team.

Next I spent time poking through the pilot dataset (2,000 failed delivery events and 300 sample conversations) and testing the sandbox directly. That paid off almost immediately:
- Almost a third of the orders didn't even have a preferred language set. So I couldn't trust metadata — the bot had to figure out the language and script from whatever the customer actually typed.
- Over half of the cases were already on their second attempt, so getting it right quickly mattered.
- The shipment details view didn't include customer info or failure reason, so I had to pull both together when starting a chat.
- Pincode validation wasn't just "is it 6 digits" — a pincode also had to actually be serviceable.
- And the biggest trap sitting right in front of me: they don't deliver on Sundays, and Sunday literally falls inside the 3-day reschedule window during evaluation.

With all of that mapped out, I wrote a quick discovery note and kept my plan intentionally simple. No heavy agent frameworks, no Redis, no microservices — just a clean state machine, one LLM call per turn, a solid database-backed retry/idempotency layer so we never double-book, and a single backend serving both the API and the React console. I also consciously skipped outbound voice calls (a free Twilio trial only calls verified numbers, so it wouldn't help real customers anyway) and left out login screens so evaluators can explore the console right away.

I built the first full end-to-end slice on Day 1: resilient shipping client with rate limiting and idempotent write-backs, multilingual replies, Sunday-safe dates, PII masking, anti-discount guardrails, a FastAPI backend, an automated eval harness with fake server errors and dropped responses, and a basic ops console. In fallback mode, it cleared all 300 sample conversations with zero double-bookings right out of the gate.

Of course, the moment I switched to live Gemini and actually clicked around in the browser, things got messy:
- A couple of older Gemini model names just started failing with 404s and dragging response times down. I had to test what was actually live, set up a fallback chain, cache dead models so we stop wasting time on them, and tighten the timeout.
- I caught a sneaky date drift bug during testing where relative dates like "tomorrow" slid off by a day. Once I fixed that, the first 30 live Gemini chats passed 30/30 at barely a couple of paisa per rescued order (way below the ₹10 target).
- Opening it in a real browser exposed all the little things tests miss — refreshing wiped the demo chat, closed chats stayed editable, a dropdown was getting clipped, and one of the queue counts looked off.
- And honestly, testing like an actual Indian WhatsApp user cracked me up and broke my matcher immediately. Nobody politely types "Yes, I confirm." People send `"s"`, `"ss"`, `"okk"`, `"hanji"`, `"sari"`, `"aama"`. So I taught the bot to understand those without accidentally treating `"yes but change the address"` as a confirmation.

Went to bed with a working end-to-end app and a long mental list of things to tighten up.

---

## Day 2 — Cleaning House, Redesigning the UI, Weird Edge Cases, and Going Live

Came back on Day 2 with fresh eyes and tried to break my own work.

First I did a proper security and reliability pass. Caught one embarrassing thing right away: my Gemini key was being sent in the URL instead of a header. Moved it straight to a header and added a test so it never regresses. Also added log scrubbing so phone numbers, emails, and keys can't leak into logs, made syncing commit one order at a time instead of rolling back the whole batch on one hiccup, and made sure background polling leaves breathing room so it never starves live chats.

I also split my eval reports clearly between the full 300-chat fallback run and the live Gemini run so there's zero confusion about what came from where.

Then I looked at the UI and felt it still looked too much like a generic admin page. So I rebuilt it into four clean tabs: an Overview that tells the whole story in one screen, a Live Demo styled like WhatsApp Web next to a live trace panel showing masked prompts and cost per turn, an Ops Console that fits properly on a laptop screen with drawers and an audit inspector, and a Brand Policy screen with a clear no-discount rule locked on the backend. While testing the UI I also noticed every timestamp was showing in UTC instead of IST — small thing, huge difference in feel once fixed.

Testing the Sunday rejection flow manually caught another super human edge case. When the bot said "we don't deliver on Sunday, pick another date," I naturally typed `"28 morning"` instead of a full ISO date — and my strict parser choked on it. So I made date parsing handle normal human formats like `"28 Dec"`, `"Dec 28"`, `"28 morning"`, and just `"28"`, and gave Gemini today's IST date explicitly.

One thing that had been bugging me was that my earlier live Gemini batch happened to have *zero* bad-pincode cases (all 11 were further down in the 300-row sample). I didn't want to just hope Gemini handled them, so I ran all 11 live. Every single one passed — across English, Hinglish, Hindi, and Tamil — with zero promise violations and zero double-bookings. Even better: Gemini's free tier actually threw rate limits, timeouts, and a 503 right in the middle of the run, and the fallback chain caught every single one without dropping a single conversation. It made that run slower, sure, but seeing the resilience actually work in real life was weirdly satisfying.

Deployment went smoother than expected because I caught a Postgres compatibility quirk right before pushing (the connection string options cloud providers give you often don't play nicely with async Python drivers or connection poolers). Once I handled that, I linked Neon Postgres, deployed the Docker image on Render, set up a lightweight 5-minute uptime pinger so the free tier stays warm, and ran a live smoke test straight through the deployed app against the real sandbox.

All six scenarios worked on the first shot — Sunday rejection into `"28 morning"`, Hinglish bad pincode into valid fix, Hindi prepaid payment link, Tamil confirmation plus discount/abuse traps, and STOP opt-out shutting up completely afterwards.

---

## Day 3 — UI Polish, Dynamic Replies, Key-Mismatch Hardening & Final Checks

Went back through the Live Demo and Ops Console from a demo viewer's perspective and tightened the parts that still felt static or slightly dated:
- **Dynamic reply suggestions (`frontend/src/suggestions.ts`):** Previously quick-reply chips were hardcoded per scenario tab, so opening an `ADDRESS_ISSUE` thread from Ops Console could still show reschedule chips. Replaced them with a pure client-side suggestion engine keyed off live `state`, `reason_code`, `pending_proposal`, `language`, and latest rejection events — with IST non-Sunday dates built in and edge traps tucked behind a collapsible `Traps ▾` toggle.
- **Modern WhatsApp Web parity:** Updated both **Live Demo** and **Ops Console** to match current WhatsApp Web — light header, Meta Verified blue check, inline SVG doodle wallpaper, grouped bubbles with curved speech tails and inline timestamps/blue ticks, typing indicator, and a floating pill composer with a circular `Mic ↔ Send` button. Also locked `.page-demo` with flex sizing so the composer and chips bar never clip below the fold when the Connection drawer or error toast is open.
- **Semantic Flow colored timeline (`frontend/src/format.ts`):** Connected the 5-stage pipeline trace and the Ops Console event rail with a continuous gradient vertical rail, circular node badges, status pills, and soft left-accent tints (Sky intake → Indigo privacy/reconciled → Teal decision → Emerald saved, Amber warnings, Rose blocks).
- **Hardening & edge catches:** While testing against older local DB rows after a `KEY_ENCRYPTION_SECRET` change, caught an unhandled `500` on `decrypt_secret()` — updated `POST /api/simulator/{id}/message` to roll back cleanly and return `409 Conflict` with a clear explanation. Also fixed `tests/test_api.py` so it picks a non-Sunday IST date instead of failing every Saturday when `"Tomorrow"` is Sunday.
- **TMS outage resilience & clean offline demo:** When the CloudFront sandbox started returning 500s on `POST /v1/sandbox/ndr`, implemented the full outage resilience plan:
  - Outbox replay (`POST /api/ops/retry-failed-writebacks` + optional 30s background worker on Render) and fixed read-before-retry so `ledger.attempts > 1` checks `GET /v1/shipments/{awb}` **before** the very first replay POST (zero duplicate POSTs verified in tests).
  - Graceful `start_conversation` degradation if either `get_ndr_by_awb` or `get_shipment` alone fails with 5xx.
  - Explicit opt-in **Offline Demo** mode (`app/local_demo.py`) strictly isolated from `/api/eval/*`, keeping the WhatsApp phone view 100% realistic while clearly labeling simulation status outside the chat (toolbar badge, trace `Simulated TMS` chip, amber Stage 5 `SIMULATED` pill, and Ops `Local` tag + `Retry Failed Writes` button).

---

## Day 4 — Live Health UX, One-Time Post-Resolve Q&A & Security Audit

Did a sharp final UX and defensive security pass before wrap-up:
- **TMS health pill & automatic offline recovery:** Replaced the raw key-first Connection drawer with a live status pill (mirrored in the top bar) backed by `GET /api/tms/health` (optional header-only `X-TMS-API-Key`, clear error explanations, 5s cooldown cache). No polling runs while TMS is live; on start/pincode/writeback errors the UI explains what happened and falls back to **Offline Mode**, where a 10s recovery poller watches until TMS comes back (auto-returning live after fallback recovery, or offering a **Go Live** button when toggled manually).
- **Double-write check fix & 1-time dynamic post-resolve replies:** Fixed the `Say thanks` chip guard after `RESOLVED`, left the composer open, kept thanks / short reconfirmations (`"Is it confirmed?"`, `"confirm ho gaya?"`) / guardrails at ₹0 without consuming the budget, allowed exactly **1** read-only guarded LLM Q&A (`POST_RESOLVE_LLM_REPLY`, keeping raw `line1` and payment links rendered locally), and redirected every subsequent query straight to the customer-service template (`POST_RESOLVE_SUPPORT_REDIRECT`, ₹0, 0 extra writes).
- **Colourless → coloured real-time pipeline trace:** Made unreached stages genuinely colourless and paced each reply's animation so `<1ms` local **PII Scrubbing** visibly loads and ticks off before the decision engine settles.
- **Security compliance hardening:** Audited prompt injection, SQLi (clean — parameterized ORM), DOM XSS (clean), path traversal, URL injection, state-machine integrity, CSV export, secrets, and container setup. Fixed `serve_spa` path containment, added repeated case-insensitive delimiter stripping + randomized nonce tags, framed `courier_remark` and `recent_turns` as untrusted data, tightened local-window anti-promise checks plus phishing-URL/OTP/length checks, expanded Indian PII & token log redaction, added `validate_awb()`, locked `send_reminder()` and `replay_failed_writebacks()` (skipping `OPTED_OUT` / `CLOSED_POLITE`), re-checked brand policy at confirm time, fixed `toggle_takeover` restoration, neutralized CSV formulas, enforced request bounds & optional webhook HMAC verification, added security headers + non-root `Dockerfile` user, and required a strong `KEY_ENCRYPTION_SECRET` (≥ 24 chars) whenever `APP_ENV=production`. Added `tests/test_security_compliance.py`.
- **Global defaults & flexible brand policy:** Added an `app_settings` singleton table (`GET/PUT /api/settings`, seeded from `DEFAULT_OPS_CONTACT`, `REMINDER_AFTER_SECONDS`, `MAX_REMINDERS`, `OPS_DESK_NAME`), a **Global Defaults** panel inside **Brand Policy & Defaults** with safe propagation to brands still using the previous default contact, free-text brand override creation backed by live `known_brands`, `DELETE /api/brands/{brand}` to revert overrides, dynamic ops desk naming across UI/handoffs, and support contact validation allowing spaced phone numbers while still blocking URLs/HTML/control chars.
- **Scrollable chats, `Active` pill, landmark backfill & test stability:** Locked both **Live Demo** and **Ops Console** chat frames to scrollable bounded panes (with thin scrollbars, container-scoped auto-scroll, and a floating `↓` jump-to-latest button), added the **`Active`** filter pill (`GET /api/conversations?state=ACTIVE`), clarified Live Demo's **Clear** button tooltip (view-only, keeps DB proof intact), added deterministic `_extract_address_fields()` backfill in `app/agent.py` when live Gemini omits `landmark` (plus cleaning duplicated suffixes from `line1`), and made `test_local_demo_is_isolated_from_eval_hooks` deterministic with a fallback-only LLM stub plus a dedicated landmark-backfill regression test. Full suite now at **41/41 passing**.

Still ahead before the Sunday night deadline:
- Click through the live Render app once deployed and confirm the uptime pinger + `OUTBOX_RETRY_INTERVAL_SECONDS=30` are healthy.
- Do one direct check against the exact automated grading hook with my sandbox key and practice the 20-minute walkthrough.

---

## What Stuck With Me

- Looking closely at the real data and poking the sandbox early saved me from rebuilding things later.
- Simple, boring architecture is a superpower on a tight clock — way cheaper, faster to debug, and easier to trust when external APIs misbehave.
- Unit tests catch logic bugs, but pretending to be a slightly impatient person on WhatsApp catches the ones that actually make a bot feel broken.
