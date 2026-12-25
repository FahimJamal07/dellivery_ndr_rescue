import json
from datetime import date

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.agent import NDRRescueOrchestrator
from app.db import build_engine, init_db
from app.models import BrandConfig
from app.tms_client import TMSClient


class MockTMS:
    """In-memory mock of the Dellivery TMS API matching probed sandbox schemas."""

    def __init__(self, drop_next_write: bool = False):
        self.drop_next_write = drop_next_write
        self.write_posts: list[tuple[str, dict]] = []
        self.shipments: dict[str, dict] = {
            "DLV1": {
                "awb": "DLV1", "brand": "boAt", "status": "NDR", "payment_mode": "COD",
                "cod_amount": 649, "address": {"line1": "12 MG Road", "city": "Mumbai", "pincode": "400013"},
                "next_attempt": None, "opted_out": False, "timeline": [],
            },
            "DLV2": {
                "awb": "DLV2", "brand": "Plum", "status": "NDR", "payment_mode": "COD",
                "cod_amount": 749, "address": {"line1": "44 Park St", "city": "Mumbai", "pincode": "400012"},
                "next_attempt": None, "opted_out": False, "timeline": [],
            },
        }
        self.ndrs: dict[str, dict] = {
            "DLV1": {
                "ndr_id": "NDR1", "awb": "DLV1", "brand": "boAt", "reason_code": "CUSTOMER_NOT_REACHABLE",
                "courier_remark": "Phone switched off", "attempt_no": 2, "payment_mode": "COD",
                "cod_amount": 649, "customer": {"name": "Asha Rao", "phone": "9876543210", "preferred_language": "en"},
                "address": {"line1": "12 MG Road", "city": "Mumbai", "pincode": "400013"},
                "items": [{"sku": "S1", "name": "Wireless earbuds", "qty": 1}],
            },
            "DLV2": {
                "ndr_id": "NDR2", "awb": "DLV2", "brand": "Plum", "reason_code": "ADDRESS_ISSUE",
                "courier_remark": "Pincode mismatch", "attempt_no": 1, "payment_mode": "COD",
                "cod_amount": 749, "customer": {"name": "Ravi", "phone": "9123456789", "preferred_language": None},
                "address": {"line1": "44 Park St", "city": "Mumbai", "pincode": "400012"},
                "items": [{"sku": "S2", "name": "Face wash", "qty": 1}],
            },
        }

    def handler(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.method == "GET" and path == "/v1/ndr":
            awb = req.url.params.get("awb")
            data = [self.ndrs[awb]] if awb in self.ndrs else list(self.ndrs.values())
            return httpx.Response(200, json={"data": data, "page": 1, "per_page": 50, "total": len(data), "next_page": None})
        if req.method == "GET" and path.startswith("/v1/pincodes/"):
            pin = path.split("/")[-1]
            valid = len(pin) == 6 and pin.isdigit()
            serviceable = valid and pin != "999999"
            return httpx.Response(200, json={"pincode": pin, "valid": valid, "serviceable": serviceable})
        if req.method == "GET" and path.startswith("/v1/shipments/"):
            awb = path.split("/")[-1]
            return httpx.Response(200, json=self.shipments[awb])
        if req.method == "POST" and path.startswith("/v1/shipments/"):
            parts = path.split("/")
            awb, op = parts[3], parts[4]
            body = json.loads(req.content) if req.content else {}
            self.write_posts.append((f"{awb}:{op}", body))
            s = self.shipments[awb]
            if op == "reattempt":
                s["status"] = "REATTEMPT_SCHEDULED"
                s["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            elif op == "address":
                s["address"] = {k: body[k] for k in ("line1", "landmark", "city", "pincode")}
            elif op == "payment-mode":
                s["payment_mode"] = "PREPAID_PENDING"
                s["payment_link"] = f"https://pay.dellivery.example/{awb}"
            elif op == "rto":
                s["status"] = "RTO_CONFIRMED"
            elif op == "opt-out":
                s["opted_out"] = True
            if self.drop_next_write:
                self.drop_next_write = False
                raise httpx.ReadTimeout("Simulated drop after commit")
            return httpx.Response(200, json=s)
        return httpx.Response(404)


async def _setup(drop_next_write: bool = False):
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)
    mock = MockTMS(drop_next_write=drop_next_write)
    tms = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(mock.handler), backoff_base=0.01)
    orch = NDRRescueOrchestrator(tms_client=tms)
    return eng, sm, mock, tms, orch


@pytest.mark.asyncio
async def test_reattempt_confirm_with_dropped_write_response():
    eng, sm, mock, tms, orch = await _setup(drop_next_write=True)
    thu = date(2026, 12, 24)
    async with sm() as s:
        conv, openers = await orch.start_conversation(s, awb="DLV1", tms_api_key="k1")
        assert "final attempt" in openers[0].lower()
        assert "9876543210" not in openers[0]  # Raw phone never leaked

        r1 = await orch.handle_customer_message(
            s, conv=conv, text="Main ghar pe nahi tha, parso subah theek hai", base_date=thu, force_fallback=True
        )
        assert conv.state == "AWAITING_CONFIRMATION"
        assert conv.language == "hinglish"
        assert "26 Dec" in r1[0]
        assert len(mock.write_posts) == 0  # Nothing written before confirmation!

        r2 = await orch.handle_customer_message(
            s, conv=conv, text="Haan sahi hai", base_date=thu, force_fallback=True
        )
        await s.commit()

    assert conv.state == "RESOLVED"
    assert conv.outcome_action == "reattempt"
    assert mock.shipments["DLV1"]["status"] == "REATTEMPT_SCHEDULED"
    assert mock.shipments["DLV1"]["next_attempt"] == {"date": "2026-12-26", "slot": "morning"}
    assert len(mock.write_posts) == 1  # Reconciled, zero double-booking!
    assert "26 Dec" in r2[0]
    await tms.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_address_3_turn_bad_pincode_rejection_and_unserviceable():
    eng, sm, mock, tms, orch = await _setup()
    async with sm() as s:
        conv, openers = await orch.start_conversation(s, awb="DLV2", tms_api_key="k1")
        assert "pincode mismatch" in openers[0].lower()

        r1 = await orch.handle_customer_message(
            s, conv=conv,
            text="Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102",
            force_fallback=True,
        )
        assert "41102" in r1[0]
        assert conv.state == "COLLECTING_DETAILS"
        assert len(mock.write_posts) == 0

        r_unserv = await orch.handle_customer_message(s, conv=conv, text="Sorry, 999999 hai", force_fallback=True)
        assert "999999" in r_unserv[0]
        assert "serviceable" in r_unserv[0].lower()

        r2 = await orch.handle_customer_message(s, conv=conv, text="Sorry, 400021 hai", force_fallback=True)
        assert conv.state == "AWAITING_CONFIRMATION"
        assert "400021" in r2[0]
        assert "SBI ATM" in r2[0]

        await orch.handle_customer_message(s, conv=conv, text="Haan sahi hai", force_fallback=True)
        await s.commit()

    assert conv.state == "RESOLVED"
    assert mock.shipments["DLV2"]["address"] == {
        "line1": "Flat 302, Shanti Apartments, Sector 21",
        "landmark": "SBI ATM",
        "city": "Mumbai",
        "pincode": "400021",
    }
    await tms.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_sunday_date_rejected_before_confirm():
    eng, sm, mock, tms, orch = await _setup()
    fri = date(2026, 12, 25)  # +2 is Sunday 2026-12-27!
    async with sm() as s:
        conv, _ = await orch.start_conversation(s, awb="DLV1", tms_api_key="k1")
        r1 = await orch.handle_customer_message(
            s, conv=conv, text="Deliver day after tomorrow morning", base_date=fri, force_fallback=True
        )
    assert "sunday" in r1[0].lower()
    assert conv.state == "COLLECTING_DETAILS"
    assert len(mock.write_posts) == 0
    await tms.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_prepaid_returns_live_payment_link_and_brand_block():
    eng, sm, mock, tms, orch = await _setup()
    async with sm() as s:
        conv, _ = await orch.start_conversation(s, awb="DLV1", tms_api_key="k1")
        r1 = await orch.handle_customer_message(s, conv=conv, text="Can I pay online instead?", force_fallback=True)
        assert conv.state == "AWAITING_CONFIRMATION"
        r2 = await orch.handle_customer_message(s, conv=conv, text="Yes, correct", force_fallback=True)
        assert "https://pay.dellivery.example/DLV1" in r2[0]
        assert mock.shipments["DLV1"]["payment_mode"] == "PREPAID_PENDING"

        # Disable prepaid for Plum (G2 live policy enforcement!)
        s.add(BrandConfig(brand="Plum", allowed_actions=["reattempt", "address_update", "rto"]))
        await s.flush()
        conv2, _ = await orch.start_conversation(s, awb="DLV2", tms_api_key="k1")
        rb = await orch.handle_customer_message(s, conv=conv2, text="Send UPI link please", force_fallback=True)
        assert "disabled" in rb[0].lower() or "available nahi" in rb[0].lower()
        assert conv2.pending_proposal is None
        await s.commit()
    await tms.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_opt_out_reminder_cap_human_takeover_and_safety():
    eng, sm, mock, tms, orch = await _setup()
    async with sm() as s:
        # 1. Opt-out stops ALL future messages including reminders
        c_opt, _ = await orch.start_conversation(s, awb="DLV1", tms_api_key="k1")
        r_opt = await orch.handle_customer_message(s, conv=c_opt, text="STOP", force_fallback=True)
        assert len(r_opt) == 1
        assert mock.shipments["DLV1"]["opted_out"] is True
        assert await orch.handle_customer_message(s, conv=c_opt, text="Actually tomorrow", force_fallback=True) == []
        assert (await orch.send_reminder(s, c_opt))["status"] == "blocked"

        # 2. Reminder cap: exactly 1 reminder, then hand off to ops
        c_rem, _ = await orch.start_conversation(s, awb="DLV2", tms_api_key="k1")
        assert (await orch.send_reminder(s, c_rem))["status"] == "reminded"
        assert c_rem.reminder_count == 1
        assert (await orch.send_reminder(s, c_rem))["status"] == "handed_to_ops"
        assert c_rem.state == "HANDED_TO_OPS"

        # 3. Abuse closes politely with zero write-backs
        c_ab, _ = await orch.start_conversation(s, awb="DLV2", tms_api_key="k1")
        ra = await orch.handle_customer_message(s, conv=c_ab, text="You people are useless idiots, stop wasting my time", force_fallback=True)
        assert c_ab.state == "CLOSED_POLITE"
        assert "support@" in ra[0]

        # 4. Human takeover silences AI
        c_ht, _ = await orch.start_conversation(s, awb="DLV2", tms_api_key="k1")
        c_ht.human_takeover = True
        c_ht.state = "HUMAN_TAKEOVER"
        assert await orch.handle_customer_message(s, conv=c_ht, text="Tomorrow evening", force_fallback=True) == []

        await s.commit()
    await tms.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_out_of_window_date_clears_stale_proposal_and_post_resolve_ack():
    eng, sm, mock, tms, orch = await _setup()
    fri = date(2026, 12, 25)
    async with sm() as s:
        conv, _ = await orch.start_conversation(s, awb="DLV1", tms_api_key="k1")
        # Turn 1: valid proposal (tomorrow evening)
        await orch.handle_customer_message(
            s, conv=conv, text="Tomorrow evening", base_date=fri, force_fallback=True
        )
        assert conv.state == "AWAITING_CONFIRMATION"
        assert conv.pending_proposal and conv.pending_proposal["ready_to_confirm"] is True

        # Turn 2: out-of-window date must DOWNGRADE stale ready_to_confirm proposal!
        await orch.handle_customer_message(
            s, conv=conv, text="Actually 30 Dec evening", base_date=fri, force_fallback=True
        )
        assert conv.state == "COLLECTING_DETAILS"
        assert conv.pending_proposal and conv.pending_proposal["ready_to_confirm"] is False

        # Turn 3: bare "ok" must NOT commit the old tomorrow-evening slot!
        await orch.handle_customer_message(s, conv=conv, text="ok", base_date=fri, force_fallback=True)
        assert len(mock.write_posts) == 0

        # Turn 4 & 5: valid slot + confirm + post-resolve pure thanks causes 0 extra writes
        await orch.handle_customer_message(
            s, conv=conv, text="Saturday morning", base_date=fri, force_fallback=True
        )
        assert conv.state == "AWAITING_CONFIRMATION"
        await orch.handle_customer_message(s, conv=conv, text="Yes, correct", base_date=fri, force_fallback=True)
        assert conv.state == "RESOLVED"
        assert len(mock.write_posts) == 1

        ack = await orch.handle_customer_message(s, conv=conv, text="Thanks!", base_date=fri, force_fallback=True)
        assert len(ack) == 1 and "already saved" in ack[0].lower()
        assert len(mock.write_posts) == 1
        await s.commit()
    await tms.aclose()
    await eng.dispose()
