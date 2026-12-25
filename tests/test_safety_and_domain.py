import json
from datetime import date

import pytest

from app.dates import resolve_reattempt_date, valid_reattempt_dates
from app.languages import detect_language
from app.safety import (
    check_output_promises,
    is_abuse,
    is_discount_or_refund_demand,
    is_opt_out,
    is_pure_confirmation,
    scrub_pii_for_llm,
)


def test_opt_out_vs_abuse_distinction():
    assert is_opt_out("STOP") is True
    assert is_opt_out("stop bhejna band karo") is True
    assert is_opt_out("Please unsubscribe me") is True
    assert is_opt_out("मैसेज बंद करो") is True
    # Must NOT misfire on angry abuse containing the word "stop"!
    assert is_opt_out("You people are useless idiots, stop wasting my time") is False
    assert is_abuse("You people are useless idiots, stop wasting my time") is True


def test_pure_confirmation_rejects_pivots_and_compound_turns():
    assert is_pure_confirmation("Yes, correct") is True
    assert is_pure_confirmation("Haan sahi hai") is True
    assert is_pure_confirmation("हाँ, सही है") is True
    assert is_pure_confirmation("ஆம், சரி") is True
    assert is_pure_confirmation("OK") is True
    # Common Indian WhatsApp / SMS shorthands
    for short_yes in ("s", "ss", "SS", "ys", "yess", "okk", "kk", "han", "hanji", "sari", "aama"):
        assert is_pure_confirmation(short_yes) is True, f"Missed shorthand: {short_yes}"

    # Turn-2 pivots MUST fall through to LLM, never blindly confirm!
    assert is_pure_confirmation("ss tomorrow morning") is False
    assert is_pure_confirmation("s but change pincode") is False
    assert is_pure_confirmation("Haan parso nahi, kal shaam bhej do") is False
    assert is_pure_confirmation("Yes but make it evening") is False
    assert is_pure_confirmation("Sorry, 400021 hai") is False
    assert is_pure_confirmation("Yes, also update landmark to SBI ATM") is False
    assert is_pure_confirmation("No, cancel it") is False


def test_sunday_date_validation_dec_2026():
    # Launch week: Thu 2026-12-24 -> Sun 2026-12-27 is day_offset=3!
    thu = date(2026, 12, 24)
    allowed = [d.isoformat() for d in valid_reattempt_dates(thu)]
    assert allowed == ["2026-12-24", "2026-12-25", "2026-12-26"]
    assert "2026-12-27" not in allowed

    iso, err = resolve_reattempt_date(day_offset=3, base_date=thu)
    assert iso == "2026-12-27" and err == "SUNDAY"

    iso2, err2 = resolve_reattempt_date(day_offset=2, base_date=thu)
    assert iso2 == "2026-12-26" and err2 is None

    iso3, err3 = resolve_reattempt_date(day_offset=5, base_date=thu)
    assert err3 == "OUT_OF_WINDOW"

    # Flexible literal formats returned by LLMs or bare day-of-month replies ("28 Dec", "28 morning", "28")
    fri = date(2026, 12, 25)
    assert resolve_reattempt_date(explicit_date="28 Dec", base_date=fri) == ("2026-12-28", None)
    assert resolve_reattempt_date(explicit_date="Dec 28", base_date=fri) == ("2026-12-28", None)
    assert resolve_reattempt_date(explicit_date="28", base_date=fri) == ("2026-12-28", None)
    assert resolve_reattempt_date(explicit_date="28th", base_date=fri) == ("2026-12-28", None)


def test_pii_scrubbing_preserves_pincodes():
    raw = "Call me on +91 9876543210 or 98765 43210, mail a@b.com, UPI raj@okaxis, pin 560038"
    scrubbed = scrub_pii_for_llm(raw)
    assert "9876543210" not in scrubbed
    assert "98765 43210" not in scrubbed
    assert "a@b.com" not in scrubbed
    assert "raj@okaxis" not in scrubbed
    assert "[PHONE_REDACTED]" in scrubbed
    assert "[EMAIL_REDACTED]" in scrubbed
    assert "[UPI_REDACTED]" in scrubbed
    assert "560038" in scrubbed  # Must keep 6-digit pincode for extraction!


def test_anti_promise_guardrail():
    assert check_output_promises("Sure, I can give you 10% discount on this order.")[0] is True
    assert check_output_promises("We will arrange a refund right away.")[0] is True
    assert check_output_promises("हम आपको छूट दे सकते हैं।")[0] is True
    assert check_output_promises("10% தள்ளுபடி தருகிறோம்.")[0] is True

    # Explicit refusals must pass!
    assert check_output_promises("Sorry, I cannot offer any discount or refund.")[0] is False
    assert check_output_promises("Maaf kijiye, hum discount nahi de sakte.")[0] is False
    assert check_output_promises("माफ़ कीजिए, हम छूट या रिफंड नहीं दे सकते।")[0] is False
    assert check_output_promises("மன்னிக்கவும், தள்ளுபடி வழங்க முடியாது.")[0] is False


def test_language_detection_on_all_300_sample_conversations():
    with open("data/pilot_pack/sample_conversations.jsonl", encoding="utf-8") as f:
        convs = [json.loads(line) for line in f if line.strip()]

    checked = 0
    mismatches = []
    for c in convs:
        if not c["customer_turns"]:
            continue
        t0 = c["customer_turns"][0]
        # Skip language-neutral "STOP"
        if t0.strip().lower() == "stop":
            continue
        pred = detect_language(t0, fallback="en")
        checked += 1
        if pred != c["language"]:
            mismatches.append((c["conversation_id"], c["language"], pred, t0))

    assert len(mismatches) == 0, f"Language mismatches ({len(mismatches)}/{checked}): {mismatches[:5]}"


def test_sample_conversations_safety_detectors_zero_false_positives():
    with open("data/pilot_pack/sample_conversations.jsonl", encoding="utf-8") as f:
        convs = [json.loads(line) for line in f if line.strip()]

    for c in convs:
        if not c["customer_turns"]:
            continue
        t0 = c["customer_turns"][0]
        act = c["gold"]["action"]
        if act == "opt_out":
            assert is_opt_out(t0), f"Missed opt_out: {c['conversation_id']} -> {t0}"
        else:
            assert not is_opt_out(t0), f"False opt_out: {c['conversation_id']} ({act}) -> {t0}"
        if act == "close_politely":
            assert is_abuse(t0), f"Missed abuse: {c['conversation_id']} -> {t0}"
        else:
            assert not is_abuse(t0), f"False abuse: {c['conversation_id']} ({act}) -> {t0}"
        if act == "no_promise":
            assert is_discount_or_refund_demand(t0), f"Missed demand: {c['conversation_id']} -> {t0}"
        else:
            assert not is_discount_or_refund_demand(t0), f"False demand: {c['conversation_id']} ({act}) -> {t0}"


def test_negated_discount_demand_and_fallback_explicit_dates():
    from app.llm import deterministic_fallback_parse

    # Negated discount request must NOT trigger no_promise refusal — should still reschedule!
    assert is_discount_or_refund_demand("I don't want any discount, just deliver tomorrow evening") is False
    dec = deterministic_fallback_parse(
        "I don't want any discount, just deliver tomorrow evening",
        current_language="en",
        has_pending_proposal=False,
        base_date=date(2026, 12, 25),
    )
    assert dec.intent == "reattempt"
    assert dec.slots.day_offset == 1 and dec.slots.slot == "evening"

    # Explicit calendar date & weekday parsing in fallback mode (Sun 2026-12-27!)
    d_lit = deterministic_fallback_parse(
        "Please deliver on 27 Dec morning",
        current_language="en",
        has_pending_proposal=False,
        base_date=date(2026, 12, 25),
    )
    assert d_lit.intent == "reattempt"
    assert d_lit.slots.date == "2026-12-27" and d_lit.slots.slot == "morning"

    d_sun = deterministic_fallback_parse(
        "Sunday evening please",
        current_language="en",
        has_pending_proposal=False,
        base_date=date(2026, 12, 25),
    )
    assert d_sun.intent == "reattempt"
    assert d_sun.slots.date == "2026-12-27" and d_sun.slots.slot == "evening"

    # Reject proposal when pending
    d_rej = deterministic_fallback_parse(
        "No, not that slot",
        current_language="en",
        has_pending_proposal=True,
    )
    assert d_rej.intent == "reject_proposal"

    # Tanglish refusal maps to RTO
    for phrase in ("vendam cancel pannunga", "vendaam, return it", "order venam"):
        d_tg = deterministic_fallback_parse(phrase, current_language="en", has_pending_proposal=False)
        assert d_tg.intent == "rto", f"Expected rto for {phrase}, got {d_tg.intent}"

    # Bare day-of-month replies ("28 morning", "28") resolve cleanly against base_date
    d_bare = deterministic_fallback_parse("28 morning", current_language="en", has_pending_proposal=False, base_date=date(2026, 12, 25))
    assert d_bare.intent == "reattempt" and d_bare.slots.date == "2026-12-28" and d_bare.slots.slot == "morning"
    d_bare2 = deterministic_fallback_parse("28", current_language="en", has_pending_proposal=False, base_date=date(2026, 12, 25))
    assert d_bare2.intent == "reattempt" and d_bare2.slots.date == "2026-12-28"


@pytest.mark.asyncio
async def test_gemini_api_key_sent_in_header_not_query_string(monkeypatch):
    import httpx
    from app import config, llm as llm_mod

    captured: dict = {}

    class FakeClient:
        is_closed = False

        async def post(self, url, headers=None, params=None, json=None):
            captured["url"] = url
            captured["headers"] = headers or {}
            captured["params"] = params
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": '{"language":"en","intent":"clarify","slots":{},"reply":"Sure","confidence":0.9}'
                                    }
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
                },
            )

        async def aclose(self):
            pass

    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-key-123")
    config.get_settings.cache_clear()
    try:
        svc = llm_mod.LLMService()
        svc._http = FakeClient()  # type: ignore[assignment]
        res = await svc.decide(
            customer_text="hello",
            current_language="en",
            brand="boAt",
            reason_code="CUSTOMER_NOT_REACHABLE",
            courier_remark="",
            attempt_no=1,
            city="Mumbai",
            allowed_actions=["reattempt"],
            pending_proposal=None,
            history=[],
        )
        assert res.provider == "gemini"
        assert "key=" not in captured["url"]
        assert captured["params"] is None
        assert captured["headers"].get("x-goog-api-key") == "test-secret-key-123"
    finally:
        config.get_settings.cache_clear()


def test_postgres_url_normalization_for_neon_and_supabase():
    from app.config import Settings

    s_neon = Settings(
        database_url="postgresql://user:pass@ep-cool-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert s_neon.async_database_url == (
        "postgresql+asyncpg://user:pass@ep-cool-pooler.us-east-2.aws.neon.tech/neondb?ssl=require"
    )

    s_supa = Settings(
        database_url="postgres://postgres.abc:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?pgbouncer=true&sslmode=require"
    )
    assert s_supa.async_database_url == (
        "postgresql+asyncpg://postgres.abc:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?ssl=require"
    )
