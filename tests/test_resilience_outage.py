import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import main as main_mod
from app.agent import NDRRescueOrchestrator, replay_failed_writebacks
from app.dates import valid_reattempt_dates
from app.db import build_engine, get_session, init_db
from app.llm import LLMService
from app.models import Conversation, TimelineEvent, WritebackLedger
from app.security import encrypt_secret, hash_tenant_key, make_idempotency_key
from app.tms_client import TMSClient
from tests.test_agent_e2e import MockTMS


@pytest.mark.asyncio
async def test_replay_failed_writebacks_reconciles_without_double_post():
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)

    mock = MockTMS()
    post_paths: list[str] = []

    def tracking_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            post_paths.append(req.url.path)
        return mock.handler(req)

    target_date = valid_reattempt_dates()[0].isoformat()
    payload = {"date": target_date, "slot": "evening", "note": "Customer confirmed via chat"}
    # Simulate a write that actually landed on the TMS before the HTTP response dropped
    mock.shipments["DLV1"]["status"] = "REATTEMPT_SCHEDULED"
    mock.shipments["DLV1"]["next_attempt"] = {"date": target_date, "slot": "evening"}

    tms = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(tracking_handler), backoff_base=0.01)

    try:
        async with sm() as s:
            conv = Conversation(
                id="conv_replay_1",
                tenant_key_hash=hash_tenant_key("k-eval"),
                tms_api_key_enc=encrypt_secret("k-eval"),
                awb="DLV1",
                brand="boAt",
                reason_code="CUSTOMER_NOT_REACHABLE",
                state="HANDED_TO_OPS",
                language="en",
            )
            s.add(conv)
            idem_key = make_idempotency_key("conv_replay_1", "reattempt", payload)
            s.add(
                WritebackLedger(
                    idempotency_key=idem_key,
                    conversation_id="conv_replay_1",
                    awb="DLV1",
                    action="reattempt",
                    payload_json=payload,
                    status="FAILED",
                    http_status=500,
                    attempts=2,
                    last_error="HTTP 500",
                )
            )
            # Permanent 422 validation failure must be skipped
            s.add(
                WritebackLedger(
                    idempotency_key="ndr-reattempt-permanent422",
                    conversation_id="conv_replay_1",
                    awb="DLV1",
                    action="reattempt",
                    payload_json={"date": "2026-12-27", "slot": "morning"},
                    status="FAILED",
                    http_status=422,
                    attempts=1,
                    last_error="SUNDAY",
                )
            )
            await s.commit()

            res = await replay_failed_writebacks(s, tms, limit=10)
            await s.commit()

            assert res["reconciled"] == 1
            assert res["skipped_validation"] == 1
            assert res["still_failed"] == 0
            # Reconciled via GET /v1/shipments/DLV1 — zero duplicate POSTs!
            assert post_paths == []

            refreshed_conv = await s.get(Conversation, "conv_replay_1")
            assert refreshed_conv is not None and refreshed_conv.state == "RESOLVED"
            assert refreshed_conv.outcome_action == "reattempt"
            ledger = (
                await s.execute(select(WritebackLedger).where(WritebackLedger.idempotency_key == idem_key))
            ).scalar_one()
            assert ledger.status == "RECONCILED" and ledger.reconciled is True
    finally:
        await tms.aclose()
        await eng.dispose()


@pytest.mark.asyncio
async def test_start_conversation_degrades_gracefully_when_shipment_get_500s():
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)

    mock = MockTMS()

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET" and req.url.path == "/v1/shipments/DLV1":
            return httpx.Response(500, json={"error": {"code": "DOWN", "message": "boom"}})
        return mock.handler(req)

    tms = TMSClient(
        base_url="https://mock.tms",
        transport=httpx.MockTransport(handler),
        max_retries=1,
        backoff_base=0.01,
    )
    orch = NDRRescueOrchestrator(tms_client=tms)

    try:
        async with sm() as s:
            conv, replies = await orch.start_conversation(
                s, awb="DLV1", tms_api_key="k-eval", is_eval=True
            )
            await s.commit()
            assert len(replies) == 1
            assert conv.awb == "DLV1"
            evs = (
                await s.execute(select(TimelineEvent).where(TimelineEvent.conversation_id == conv.id))
            ).scalars().all()
            assert any(e.event_type == "SHIPMENT_FETCH_DEGRADED" for e in evs)
    finally:
        await tms.aclose()
        await eng.dispose()


@pytest.mark.asyncio
async def test_local_demo_is_isolated_from_eval_hooks():
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)

    # Mock TMS always returns 500 — offline simulator must still work, eval must NOT fake it!
    def always_500(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"code": "DOWN", "message": "outage"}})

    tms = TMSClient(
        base_url="https://mock.tms",
        transport=httpx.MockTransport(always_500),
        max_retries=0,
        backoff_base=0.01,
    )
    class _FallbackOnlyLLM(LLMService):
        async def decide(self, **kwargs):
            kwargs["force_fallback"] = True
            return await super().decide(**kwargs)

    llm = _FallbackOnlyLLM()
    orch = NDRRescueOrchestrator(tms_client=tms, llm_service=llm)

    async def override_session():
        async with sm() as s:
            yield s

    main_mod.app.dependency_overrides[get_session] = override_session
    main_mod.app.dependency_overrides[main_mod.get_orchestrator] = lambda: orch

    try:
        async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as ac:
            # 1. Offline local demo works cleanly and is explicitly tagged is_local_demo=True
            sim = await ac.post(
                "/api/simulator/start",
                json={"reason_code": "ADDRESS_ISSUE", "customer_name": "Asha Rao", "local_demo": True},
            )
            assert sim.status_code == 200
            sim_json = sim.json()
            assert sim_json["is_local_demo"] is True
            conv_id = sim_json["conversation_id"]

            # Full address + confirm succeeds locally without touching failing TMS
            r1 = await ac.post(
                f"/api/simulator/{conv_id}/message",
                json={"text": "Flat 302, Shanti Apartments, near SBI ATM, pincode 400021"},
            )
            assert r1.status_code == 200
            r2 = await ac.post(f"/api/simulator/{conv_id}/message", json={"text": "Yes, correct"})
            assert r2.status_code == 200
            assert r2.json()["state"] == "RESOLVED"

            detail = await ac.get(f"/api/conversations/{conv_id}")
            assert detail.status_code == 200 and detail.json()["is_local_demo"] is True

            # 2. Eval hook strictly uses the real TMS client and fails honestly with 502 (NEVER mocks!)
            ev = await ac.post("/api/eval/conversations", json={"awb": "DLV1", "tms_api_key": "k-eval"})
            assert ev.status_code == 502
    finally:
        main_mod.app.dependency_overrides.clear()
        await tms.aclose()
        await llm.aclose()
        await eng.dispose()


@pytest.mark.asyncio
async def test_address_update_backfills_landmark_when_llm_omits_it():
    from app.llm import LLMResult
    from app.schemas import ExtractedSlots, LLMDecision

    class _DropsLandmarkLLM(LLMService):
        async def decide(self, **_kwargs):
            return LLMResult(
                decision=LLMDecision(
                    language="en",
                    intent="address_update",
                    slots=ExtractedSlots(
                        line1="Flat 302, Shanti Apartments, near SBI ATM",
                        landmark=None,
                        pincode="400021",
                    ),
                    confidence=0.9,
                ),
                provider="gemini",
                model="mock-drops-landmark",
                tokens_in=0,
                tokens_out=0,
                cost_inr=0.0,
                latency_ms=1,
                masked_prompt_json={},
            )

    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)
    llm = _DropsLandmarkLLM()
    orch = NDRRescueOrchestrator(llm_service=llm)

    try:
        async with sm() as s:
            conv, _ = await orch.start_conversation(
                s,
                awb="DLV_DEMO_LM",
                tms_api_key="",
                is_eval=False,
                ndr_snapshot={
                    "awb": "DLV_DEMO_LM",
                    "brand": "Wakefit",
                    "reason_code": "ADDRESS_ISSUE",
                    "attempt_no": 1,
                    "cod_amount": 999,
                    "items": [{"name": "Pillow", "qty": 1}],
                    "customer": {"name": "Asha Rao", "phone": "9876543210", "city": "Mumbai", "pincode": "400021"},
                },
                local_demo=True,
            )
            await orch.handle_customer_message(
                s,
                conv=conv,
                text="Flat 302, Shanti Apartments, near SBI ATM, pincode 400021",
            )
            assert conv.state == "AWAITING_CONFIRMATION"
            payload = conv.pending_proposal["payload"]
            assert payload["landmark"] == "SBI ATM"
            assert payload["line1"] == "Flat 302, Shanti Apartments"
            assert payload["pincode"] == "400021"
    finally:
        await llm.aclose()
        await eng.dispose()
