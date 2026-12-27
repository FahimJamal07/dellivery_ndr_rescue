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

## Day 3 — Making It Feel Like Real WhatsApp & Surviving an Outage

Went back through the demo and ops views pretending I was seeing the app for the first time, and a few things immediately jumped out as stiff or dated.

The quick-reply buttons were hardcoded per scenario tab, so if you jumped into an address-fix chat from the Ops Console, the buttons could still suggest rescheduling times. I swapped those out for context-aware replies that actually react to what just happened in the chat — offering sensible next steps in the right language, avoiding Sundays automatically, and tucking the edge-case traps (discounts, abuse, opt-outs) behind a small toggle so the screen stays clean.

I also gave both chat views a proper modern WhatsApp Web facelift: light header, verified badge, subtle doodle wallpaper, speech-tail bubbles, inline timestamps and blue ticks, typing dots, and a floating pill input with the little mic-to-send button. Next to it, the live step-by-step trace and the ops event history got a connected colored rail so you can skim a thread in two seconds — intake, privacy check, decision, saved — with amber for rejected inputs and red for blocked rules.

While poking around older local chats after rotating my encryption secret, I hit a nasty surprise where sending a reply crashed instead of handling it cleanly. Fixed that to fail gracefully and tell the user to start a fresh scenario. Also caught a funny calendar bug in my own test suite that only broke on Saturdays because "tomorrow" happened to be Sunday.

Then the sandbox actually started throwing server errors mid-testing, which turned out to be the best timing possible. I wired up a safe retry queue for failed writes that always checks whether the update already landed before trying again, made chat startup survive partial outages instead of blowing up, and added a clearly labeled offline demo mode built on the sample data (completely kept apart from the real grading path, so nothing is ever faked).

---

## Day 4 — Health Checks, Post-Chat Edge Cases, Security Pass & Final Polish

Spent the last stretch hunting down subtle UX rough edges and trying to break the app on purpose.

First, the connection drawer felt backwards — nobody wants to stare at an API key box before knowing if the shipping system is even up. Replaced it with a live status pill up top and in the demo bar with plain-English error messages. While the shipping system is healthy, we don't spam it with background pings; if it goes down, the demo explains why and lets you drop into offline mode, quietly checking every ten seconds so you can hop right back online the moment it recovers.

Next I thought about what happens *after* a customer confirms their delivery change. In real life, people don't just stop talking — they say "thanks", double-check "so it's confirmed, right?", or ask a follow-up question. I kept the chat open while locking the order against any extra changes: quick thanks, double-checks, and safety triggers cost nothing; the first real follow-up question gets one careful, read-only answer (keeping private address details and payment links filled in locally); and anything after that politely points them to customer support.

I also tightened the live trace animation so each stage starts colourless and lights up in real time — you actually see the local privacy scrubbing finish before the decision engine settles.

Then came a full security pass: prompt injection tricks, unsafe links, sneaky spreadsheet formulas in exports, path traversal, leaked keys or Indian phone/ID numbers in logs, weird takeover edge cases, brand rules changing mid-conversation, request size caps, webhook signatures, security headers, non-root container setup, and refusing to boot in production with a weak encryption secret.

While clicking through the brand settings, I realized a bunch of things were still hardcoded — most noticeably a fake support email and a fixed list of ten brands. Added a proper global defaults panel right above the brand cards so you can update the fallback support email or phone (allowing normal spaced phone numbers while still blocking links), ops desk label, reminder timing, and reminder cap on the fly — with a handy option that updates brands still using the old default without touching customized ones. You can also type in any brand name instead of being stuck with a short dropdown, and remove overrides whenever you want.

Last little round of browser nitpicks: long WhatsApp threads weren't scrolling nicely inside their frames on shorter or split screens, so I locked both chat panes to clean scrollable boxes with subtle scrollbars, smarter auto-scrolling that won't yank you down while reading older messages, and a tiny jump-to-latest arrow when you scroll up. Added an Active tab in the Ops Console so you can separate open chats from finished ones without ever deleting the resolved history that actually proves the system works (and clarified that Clear in the demo only wipes the screen, not the saved record). While running the full test suite, I also caught Gemini occasionally stuffing a landmark like "near SBI ATM" inside the main address line — fixed the app to pull that out automatically instead of nagging the customer for something they already typed, and made the offline isolation test stop calling the live model. All 41 tests pass cleanly now.

Still ahead before the deadline:
- Click through the deployed app one last time to make sure the uptime pinger and background retry loop look healthy.
- Run a direct check against the exact grading endpoint and rehearse the 20-minute walkthrough.

---

## What Stuck With Me

- Looking closely at the real data and poking the sandbox early saved me from rebuilding things later.
- Simple, boring architecture is a superpower on a tight clock — way cheaper, faster to debug, and easier to trust when external APIs misbehave.
- Unit tests catch logic bugs, but pretending to be a slightly impatient person on WhatsApp catches the ones that actually make a bot feel broken.
