import json
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WritebackLedger
from app.security import make_idempotency_key
from app.tms_client import WritebackResult

# Unmistakable sentinel stored in Conversation.tms_api_key_enc ONLY for explicit
# opt-in offline Live Demo conversations started via /api/simulator/start?local_demo=true.
# Real conversations and /api/eval/* NEVER use this marker.
LOCAL_DEMO_MARKER = "__LOCAL_DEMO_MODE__"

_PILOT_NDR_PATH = Path(__file__).resolve().parent.parent / "data" / "pilot_pack" / "ndr_events.jsonl"
_UNSERVICEABLE_DEMO_PINS = {"000000", "111111", "999999"}


def is_local_demo_conv(conv: Any) -> bool:
    return getattr(conv, "tms_api_key_enc", None) == LOCAL_DEMO_MARKER


@lru_cache(maxsize=1)
def _load_pilot_ndrs_by_reason() -> dict[str, list[dict[str, Any]]]:
    by_reason: dict[str, list[dict[str, Any]]] = {}
    if not _PILOT_NDR_PATH.exists():
        return by_reason
    try:
        with _PILOT_NDR_PATH.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                rc = str(row.get("reason_code") or "CUSTOMER_NOT_REACHABLE")
                bucket = by_reason.setdefault(rc, [])
                if len(bucket) < 12:
                    bucket.append(row)
    except Exception:
        return {}
    return by_reason


def build_local_demo_ndr(
    *,
    reason_code: str,
    language: Optional[str] = None,
    customer_name: str = "Asha Rao",
) -> dict[str, Any]:
    """Sample a realistic NDR event from pilot_pack ndr_events.jsonl for offline demo mode."""
    samples = _load_pilot_ndrs_by_reason().get(reason_code) or []
    base = dict(samples[0]) if samples else {
        "brand": "Wakefit",
        "reason_code": reason_code,
        "courier_remark": "Incomplete address (house/flat number missing)" if reason_code == "ADDRESS_ISSUE" else "",
        "attempt_no": 2,
        "cod_amount": 799,
        "items": [{"name": "Ergonomic Cushion"}],
        "address": {"city": "Bengaluru", "pincode": "560001"},
        "customer": {"name": customer_name, "phone": "9800000021", "preferred_language": language or "en"},
    }
    short_id = uuid.uuid4().hex[:6].upper()
    customer = dict(base.get("customer") or {})
    customer["name"] = customer_name or customer.get("name") or "Asha Rao"
    if language:
        customer["preferred_language"] = language
    elif customer.get("preferred_language") not in ("en", "hi", "ta", "hinglish"):
        customer["preferred_language"] = "en"
    return {
        **base,
        "ndr_id": f"LOCAL-{short_id}",
        "awb": f"LOCAL{short_id}",
        "reason_code": reason_code,
        "customer": customer,
        "address": dict(base.get("address") or {"city": "Bengaluru", "pincode": "560001"}),
        "items": list(base.get("items") or [{"name": "Demo Order"}]),
    }


class LocalDemoTMSClient:
    """Strictly isolated mock TMS client used ONLY for explicit offline Live Demo threads."""

    async def check_pincode(
        self,
        _api_key: str,
        pincode: str,
        *,
        session: Optional[AsyncSession] = None,
        priority: bool = True,
    ) -> dict[str, Any]:
        _ = (session, priority)
        pin = str(pincode).strip()
        if not (len(pin) == 6 and pin.isdigit()):
            return {"pincode": pin, "valid": False, "serviceable": False, "cached": True}
        serviceable = pin not in _UNSERVICEABLE_DEMO_PINS
        return {"pincode": pin, "valid": True, "serviceable": serviceable, "cached": False}

    async def execute_writeback(
        self,
        session: AsyncSession,
        *,
        conversation_id: str,
        api_key: str,
        awb: str,
        action: str,
        payload: dict[str, Any],
    ) -> WritebackResult:
        _ = api_key
        idem_key = make_idempotency_key(conversation_id, action, payload)
        stmt = select(WritebackLedger).where(WritebackLedger.idempotency_key == idem_key)
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is not None and existing.status in ("COMMITTED", "RECONCILED"):
            return WritebackResult(
                action=action,
                idempotency_key=idem_key,
                status=existing.status,
                reconciled=existing.reconciled,
                http_status=existing.http_status,
                attempts=existing.attempts,
                response=existing.response_json or {},
                ledger_hit=True,
                trace=["LOCAL DEMO MODE: ledger hit (skipped duplicate simulated write)"],
            )

        fake_response: dict[str, Any] = {"local_demo": True, "action": action, "awb": awb}
        if action == "prepaid":
            fake_response["payment_link"] = f"https://pay.local-demo.invalid/{awb}"

        if existing is None:
            existing = WritebackLedger(
                idempotency_key=idem_key,
                conversation_id=conversation_id,
                awb=awb,
                action=action,
                payload_json=payload,
                status="COMMITTED",
                http_status=200,
                attempts=1,
                reconciled=False,
                response_json=fake_response,
            )
            session.add(existing)
        else:
            existing.status = "COMMITTED"
            existing.http_status = 200
            existing.attempts = (existing.attempts or 0) + 1
            existing.response_json = fake_response
            existing.last_error = None
        await session.flush()

        return WritebackResult(
            action=action,
            idempotency_key=idem_key,
            status="COMMITTED",
            reconciled=False,
            http_status=200,
            attempts=existing.attempts,
            response=fake_response,
            trace=["LOCAL DEMO MODE: simulated commit (not sent to live TMS)"],
        )
