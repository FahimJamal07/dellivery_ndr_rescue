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
