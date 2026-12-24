import json
from collections import Counter

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import build_engine, init_db
from app.models import Conversation
from app.security import encrypt_secret, hash_tenant_key
from app.tms_client import TMSClient, TMSValidationError


async def _make_session():
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)
    async with sm() as s:
        s.add(
            Conversation(
                id="conv-test-1",
                tenant_key_hash=hash_tenant_key("key-1"),
                tms_api_key_enc=encrypt_secret("key-1"),
                awb="DLVTEST1",
                brand="Wakefit",
                reason_code="CUSTOMER_NOT_REACHABLE",
            )
        )
        await s.commit()
    return eng, sm


@pytest.mark.asyncio
async def test_pagination_walks_all_pages():
    pages = {
        "1": {"data": [{"awb": "A1"}, {"awb": "A2"}], "page": 1, "per_page": 2, "total": 3, "next_page": 2},
        "2": {"data": [{"awb": "A3"}], "page": 2, "per_page": 2, "total": 3, "next_page": None},
    }

    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.params.get("page", "1")
        return httpx.Response(200, json=pages[p])

    client = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler), backoff_base=0.01)
    rows = await client.list_ndrs("key-1", max_pages=5, per_page=2)
    assert [r["awb"] for r in rows] == ["A1", "A2", "A3"]
    await client.aclose()


@pytest.mark.asyncio
async def test_retry_on_429_and_500():
    calls = Counter()

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.05"}, json={"error": "rate"})
        if calls["n"] == 2:
            return httpx.Response(503, json={"error": "flaky"})
        return httpx.Response(200, json={"awb": "DLVTEST1", "status": "NDR"})

    client = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler), backoff_base=0.01)
    data = await client.get_shipment("key-1", "DLVTEST1")
    assert data["awb"] == "DLVTEST1"
    assert calls["n"] == 3
    assert client.metrics.rate_limit_hits == 1
    assert client.metrics.server_errors == 1
    await client.aclose()


@pytest.mark.asyncio
async def test_dropped_write_response_reconciles_without_double_post():
    """Simulate a TMS that applies POST /reattempt, drops the response, and must NOT receive a 2nd POST."""
    eng, sm = await _make_session()
    state = {"status": "NDR", "next_attempt": None, "post_count": 0, "idem_keys": []}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST" and req.url.path == "/v1/shipments/DLVTEST1/reattempt":
            body = json.loads(req.content)
            state["post_count"] += 1
            state["idem_keys"].append(req.headers.get("Idempotency-Key"))
            # TMS applies the change, then drops the HTTP response!
            state["status"] = "REATTEMPT_SCHEDULED"
            state["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            raise httpx.ReadTimeout("Simulated dropped response after commit")
        if req.method == "GET" and req.url.path == "/v1/shipments/DLVTEST1":
            return httpx.Response(
                200,
                json={"awb": "DLVTEST1", "status": state["status"], "next_attempt": state["next_attempt"]},
            )
        return httpx.Response(404)

    client = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler), backoff_base=0.01)
    async with sm() as s:
        res1 = await client.execute_writeback(
            s,
            conversation_id="conv-test-1",
            api_key="key-1",
            awb="DLVTEST1",
            action="reattempt",
            payload={"date": "2026-12-25", "slot": "evening", "note": "customer confirmed"},
        )
        await s.commit()

        # Re-running the same writeback must hit local ledger and send 0 extra POSTs
        res2 = await client.execute_writeback(
            s,
            conversation_id="conv-test-1",
            api_key="key-1",
            awb="DLVTEST1",
            action="reattempt",
            payload={"date": "2026-12-25", "slot": "evening", "note": "customer confirmed"},
        )
        await s.commit()

    assert res1.status == "RECONCILED"
    assert res1.reconciled is True
    assert state["post_count"] == 1  # Zero double-booking!
    assert state["idem_keys"][0] == res1.idempotency_key
    assert res2.ledger_hit is True
    assert client.metrics.double_bookings_prevented == 2
    await client.aclose()
    await eng.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action,path,payload,post_state",
    [
        (
            "address_update",
            "/v1/shipments/DLVTEST1/address",
            {"line1": "Flat 302", "landmark": "SBI ATM", "city": "Mumbai", "pincode": "400021"},
            {"status": "NDR", "address": {"line1": "Flat 302", "landmark": "SBI ATM", "city": "Mumbai", "pincode": "400021"}},
        ),
        (
            "prepaid",
            "/v1/shipments/DLVTEST1/payment-mode",
            {"mode": "prepaid"},
            {"status": "NDR", "payment_mode": "PREPAID_PENDING", "payment_link": "https://pay.dellivery.example/DLVTEST1"},
        ),
        (
            "rto",
            "/v1/shipments/DLVTEST1/rto",
            {"reason": "Customer cancelled"},
            {"status": "RTO_CONFIRMED"},
        ),
        (
            "opt_out",
            "/v1/shipments/DLVTEST1/opt-out",
            {},
            {"status": "NDR", "opted_out": True},
        ),
    ],
)
async def test_reconciliation_for_all_write_actions(action, path, payload, post_state):
    eng, sm = await _make_session()
    posts = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal posts
        if req.method == "POST" and req.url.path == path:
            posts += 1
            raise httpx.ReadTimeout("dropped")
        if req.method == "GET" and req.url.path == "/v1/shipments/DLVTEST1":
            return httpx.Response(200, json={"awb": "DLVTEST1", **post_state})
        return httpx.Response(404)

    client = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler), backoff_base=0.01)
    async with sm() as s:
        res = await client.execute_writeback(
            s, conversation_id="conv-test-1", api_key="key-1", awb="DLVTEST1", action=action, payload=payload
        )
        await s.commit()

    assert res.status == "RECONCILED"
    assert posts == 1
    await client.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_sunday_422_fails_fast_no_retry():
    eng, sm = await _make_session()
    posts = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal posts
        posts += 1
        return httpx.Response(422, json={"error": {"code": "SUNDAY", "message": "No deliveries on Sunday"}})

    client = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler), backoff_base=0.01)
    async with sm() as s:
        with pytest.raises(TMSValidationError) as exc:
            await client.execute_writeback(
                s,
                conversation_id="conv-test-1",
                api_key="key-1",
                awb="DLVTEST1",
                action="reattempt",
                payload={"date": "2026-12-27", "slot": "morning", "note": "test"},
            )
    assert exc.value.code == "SUNDAY"
    assert posts == 1
    await client.aclose()
    await eng.dispose()


@pytest.mark.asyncio
async def test_pincode_cache_and_format_short_circuit():
    eng, sm = await _make_session()
    calls = Counter()

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json={"pincode": "560038", "valid": True, "serviceable": True})

    client = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(handler), backoff_base=0.01)
    async with sm() as s:
        bad = await client.check_pincode("key-1", "41102", session=s)
        assert bad["valid"] is False and bad["serviceable"] is False
        assert calls["n"] == 0  # Short-circuited locally

        ok1 = await client.check_pincode("key-1", "560038", session=s)
        ok2 = await client.check_pincode("key-1", "560038", session=s)
        await s.commit()

    assert ok1["valid"] and ok1["serviceable"] and ok1["cached"] is False
    assert ok2["valid"] and ok2["serviceable"] and ok2["cached"] is True
    assert calls["n"] == 1
    await client.aclose()
    await eng.dispose()
