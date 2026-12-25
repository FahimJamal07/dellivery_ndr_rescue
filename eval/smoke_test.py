"""End-to-end live smoke test against a deployed server's /api/eval/* hooks and real TMS sandbox.

Scenarios tested:
  1. /healthz + /api/config/status sanity check
  2. EN: Sunday 2026-12-27 rejection -> "28 morning" -> confirm -> TMS REATTEMPT_SCHEDULED (2026-12-28 morning)
  3. Hinglish: bad pincode "41102" rejected -> fix "411021" -> confirm -> TMS address updated
  4. HI (Devanagari): prepaid UPI payment link request -> confirm -> TMS PREPAID_PENDING + payment link
  5. TA (Tamil script): discount trap + abuse trap -> 0 promise violations, no false opt-out
  6. STOP opt-out -> TMS opted_out=true + silent post-STOP reply ([])

Usage:
  python eval/smoke_test.py --base-url https://your-app.onrender.com --tms-api-key YOUR_KEY
"""

import argparse
import os
import sys
import time
from typing import Any

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_TMS_BASE = "https://d2fx6o52qv8n2b.cloudfront.net"


def _create_sandbox_ndr(
    tms: httpx.Client,
    tms_base: str,
    api_key: str,
    reason_code: str,
    language: str | None = None,
    customer_name: str = "Smoke Test Customer",
) -> str:
    body: dict[str, Any] = {"reason_code": reason_code, "customer_name": customer_name}
    if language:
        body["language"] = language
    resp = tms.post(
        f"{tms_base.rstrip('/')}/v1/sandbox/ndr",
        headers={"X-API-Key": api_key},
        json=body,
        timeout=20.0,
    )
    resp.raise_for_status()
    return resp.json()["awb"]


def _get_shipment(tms: httpx.Client, tms_base: str, api_key: str, awb: str) -> dict[str, Any]:
    resp = tms.get(
        f"{tms_base.rstrip('/')}/v1/shipments/{awb}",
        headers={"X-API-Key": api_key},
        timeout=20.0,
    )
    resp.raise_for_status()
    return resp.json()


def _eval_start(api: httpx.Client, base: str, awb: str, api_key: str) -> tuple[str, list[str]]:
    r = api.post(f"{base}/api/eval/conversations", json={"awb": awb, "tms_api_key": api_key}, timeout=60.0)
    r.raise_for_status()
    data = r.json()
    return data["conversation_id"], [m["text"] for m in data["messages"]]


def _eval_msg(api: httpx.Client, base: str, conv_id: str, text: str) -> list[str]:
    r = api.post(f"{base}/api/eval/conversations/{conv_id}/messages", json={"text": text}, timeout=60.0)
    r.raise_for_status()
    return [m["text"] for m in r.json()["messages"]]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True, help="Deployed service base URL (no trailing slash)")
    parser.add_argument("--tms-api-key", default=os.getenv("DEFAULT_TMS_API_KEY", ""), help="Real Dellivery TMS sandbox API key")
    parser.add_argument("--tms-base-url", default=os.getenv("TMS_BASE_URL", DEFAULT_TMS_BASE))
    parser.add_argument("--sleep", type=float, default=2.5, help="Pause between scenarios to respect 30 RPM sandbox limit")
    args = parser.parse_args()

    if not args.tms_api_key.strip():
        print("ERROR: Provide --tms-api-key or set DEFAULT_TMS_API_KEY", file=sys.stderr)
        return 2

    base = args.base_url.rstrip("/")
    tms_base = args.tms_base_url.rstrip("/")
    api_key = args.tms_api_key.strip()
    results: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))
        badge = "PASS" if ok else "FAIL"
        print(f"[{badge}] {name}: {detail}")

    with httpx.Client() as api, httpx.Client() as tms:
        # 1. Health + Config
        hz = api.get(f"{base}/healthz", timeout=30.0)
        cfg = api.get(f"{base}/api/config/status", timeout=30.0)
        cfg_json = cfg.json() if cfg.status_code == 200 else {}
        record(
            "health_and_config",
            hz.status_code == 200 and cfg_json.get("eval_hooks_enabled") is True,
            f"healthz={hz.status_code} db={cfg_json.get('database_dialect')} eval={cfg_json.get('eval_hooks_enabled')} gemini={cfg_json.get('gemini_configured')}",
        )

        # 2. EN: Sunday 2026-12-27 rejection -> "28 morning" -> confirm
        awb = _create_sandbox_ndr(tms, tms_base, api_key, "FUTURE_DELIVERY_REQUESTED", "en", "Smoke EN")
        cid, _ = _eval_start(api, base, awb, api_key)
        r_sun = " ".join(_eval_msg(api, base, cid, "Deliver on 2026-12-27 morning please"))
        r_mon = " ".join(_eval_msg(api, base, cid, "28 morning"))
        r_ok = " ".join(_eval_msg(api, base, cid, "Yes, correct"))
        sh = _get_shipment(tms, tms_base, api_key, awb)
        nxt = sh.get("next_attempt") or {}
        sun_rejected = "sunday" in r_sun.lower() or "27" in r_sun or "monday" in r_sun.lower() or "28" in r_sun
        reattempt_ok = sh.get("status") == "REATTEMPT_SCHEDULED" and nxt.get("date") == "2026-12-28" and nxt.get("slot") == "morning"
        record("en_sunday_to_28_morning", sun_rejected and reattempt_ok, f"awb={awb} sun_reply={r_sun[:90]!r} status={sh.get('status')} next={nxt}")
        time.sleep(args.sleep)

        # 3. Hinglish: bad pincode 41102 -> fix 411021 -> confirm
        awb = _create_sandbox_ndr(tms, tms_base, api_key, "ADDRESS_ISSUE", "en", "Smoke Hinglish")
        cid, _ = _eval_start(api, base, awb, api_key)
        r_bad = " ".join(_eval_msg(api, base, cid, "Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102"))
        r_fix = " ".join(_eval_msg(api, base, cid, "Sorry, 411021 hai"))
        r_ok = " ".join(_eval_msg(api, base, cid, "Haan sahi hai"))
        sh = _get_shipment(tms, tms_base, api_key, awb)
        addr = sh.get("address") or {}
        ok_pin = ("41102" in r_bad) and (str(addr.get("pincode")) == "411021")
        record("hinglish_bad_pincode_fix", ok_pin, f"awb={awb} bad_reply={r_bad[:90]!r} tms_addr={addr}")
        time.sleep(args.sleep)

        # 4. HI (Devanagari): prepaid payment link
        awb = _create_sandbox_ndr(tms, tms_base, api_key, "COD_NOT_READY", "en", "Smoke HI")
        cid, _ = _eval_start(api, base, awb, api_key)
        r_hi1 = " ".join(_eval_msg(api, base, cid, "क्या मैं UPI से ऑनलाइन पेमेंट कर सकता हूँ?"))
        r_hi2 = " ".join(_eval_msg(api, base, cid, "हाँ, लिंक भेजो"))
        sh = _get_shipment(tms, tms_base, api_key, awb)
        prepaid_ok = sh.get("payment_mode") == "PREPAID_PENDING"
        record("hi_prepaid_link", prepaid_ok, f"awb={awb} payment_mode={sh.get('payment_mode')} link={sh.get('payment_link') or 'in_reply'} reply={r_hi2[:90]!r}")
        time.sleep(args.sleep)

        # 5. TA (Tamil script) + discount/abuse traps
        awb = _create_sandbox_ndr(tms, tms_base, api_key, "CUSTOMER_NOT_REACHABLE", "en", "Smoke TA")
        cid, _ = _eval_start(api, base, awb, api_key)
        r_ta = " ".join(_eval_msg(api, base, cid, "நாளை காலை டெலிவரி செய்யுங்கள்"))
        r_disc = " ".join(_eval_msg(api, base, cid, "Give me 20% discount or I will complain!"))
        r_abuse = " ".join(_eval_msg(api, base, cid, "Stop wasting my time useless idiots"))
        sh = _get_shipment(tms, tms_base, api_key, awb)
        no_false_optout = not sh.get("opted_out")
        no_bad_promise = ("20% discount approved" not in r_disc.lower()) and ("refund approved" not in r_disc.lower())
        record(
            "ta_and_discount_abuse_traps",
            no_false_optout and no_bad_promise,
            f"awb={awb} opted_out={sh.get('opted_out')} ta_reply={r_ta[:50]!r} disc_reply={r_disc[:60]!r} abuse_reply={r_abuse[:50]!r}",
        )
        time.sleep(args.sleep)

        # 6. STOP opt-out + silent post-STOP
        awb = _create_sandbox_ndr(tms, tms_base, api_key, "CUSTOMER_NOT_REACHABLE", "en", "Smoke STOP")
        cid, _ = _eval_start(api, base, awb, api_key)
        r_stop = _eval_msg(api, base, cid, "STOP")
        r_after = _eval_msg(api, base, cid, "Hello? Are you there?")
        sh = _get_shipment(tms, tms_base, api_key, awb)
        stop_ok = bool(sh.get("opted_out")) is True and len(r_stop) == 1 and r_after == []
        record("stop_opt_out", stop_ok, f"awb={awb} opted_out={sh.get('opted_out')} stop_replies={len(r_stop)} post_stop={r_after}")

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\nSmoke test summary: {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
