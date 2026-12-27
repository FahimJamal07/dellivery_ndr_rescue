import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import main as main_mod
from app.agent import NDRRescueOrchestrator
from app.dates import valid_reattempt_dates
from app.db import build_engine, get_session, init_db
from app.tms_client import TMSClient
from tests.test_agent_e2e import MockTMS


@pytest.mark.asyncio
async def test_eval_hooks_and_ops_api_end_to_end():
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)

    mock = MockTMS()
    tms = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(mock.handler), backoff_base=0.01)
    orch = NDRRescueOrchestrator(tms_client=tms)

    async def override_session():
        async with sm() as s:
            yield s

    main_mod.app.dependency_overrides[get_session] = override_session
    main_mod.app.dependency_overrides[main_mod.get_orchestrator] = lambda: orch

    try:
        async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as ac:
            # 1. Health check
            h = await ac.get("/healthz")
            assert h.status_code == 200 and h.json()["status"] == "ok"

            # 2. Eval hook create conversation
            cr = await ac.post("/api/eval/conversations", json={"awb": "DLV1", "tms_api_key": "k-eval"})
            assert cr.status_code == 200
            data = cr.json()
            conv_id = data["conversation_id"]
            assert len(data["messages"]) == 1

            # 3. Eval hook turn 1 (propose using next non-Sunday IST date) + turn 2 (confirm -> sync TMS write-back!)
            next_valid_iso = next(d.isoformat() for d in valid_reattempt_dates() if d != valid_reattempt_dates()[0])
            t1 = await ac.post(f"/api/eval/conversations/{conv_id}/messages", json={"text": f"Deliver on {next_valid_iso} evening works"})
            assert t1.status_code == 200
            assert mock.shipments["DLV1"]["status"] == "NDR"

            t2 = await ac.post(f"/api/eval/conversations/{conv_id}/messages", json={"text": "Yes, correct"})
            assert t2.status_code == 200
            assert mock.shipments["DLV1"]["status"] == "REATTEMPT_SCHEDULED"

            # 4. Ops Console APIs
            m = await ac.get("/api/metrics")
            assert m.status_code == 200
            mj = m.json()
            assert mj["contacted"] == 1
            assert mj["rescued"] == 1
            assert mj["est_freight_saved_low_inr"] == 150

            detail = await ac.get(f"/api/conversations/{conv_id}")
            assert detail.status_code == 200
            dj = detail.json()
            assert dj["outcome_action"] == "reattempt"
            assert "tms_api_key_enc" not in dj  # Secret NEVER exposed!
            assert len(dj["writeback_ledger"]) == 1

            # 5. CSV export
            csv_r = await ac.get("/api/ops/exceptions.csv")
            assert csv_r.status_code == 200
            assert "text/csv" in csv_r.headers["content-type"]

            # 6. Brand policy API forces allow_discounts=False
            br = await ac.put("/api/brands/boAt", json={"tone": "concise", "allowed_actions": ["reattempt", "rto"]})
            assert br.status_code == 200
            assert br.json()["allow_discounts"] is False
            assert br.json()["tone"] == "concise"

            # 7. Reminder SLA sweep: open chat -> skipped within SLA, reminded when overdue, handed off on 2nd sweep
            cr2 = await ac.post("/api/eval/conversations", json={"awb": "DLV2", "tms_api_key": "k-eval"})
            assert cr2.status_code == 200
            sw0 = await ac.post("/api/ops/sweep-reminders?min_idle_seconds=7200")
            assert sw0.status_code == 200 and sw0.json()["reminded"] == 0 and sw0.json()["skipped_within_sla"] == 1
            sw1 = await ac.post("/api/ops/sweep-reminders?min_idle_seconds=0")
            assert sw1.status_code == 200 and sw1.json()["reminded"] == 1
            sw2 = await ac.post("/api/ops/sweep-reminders?min_idle_seconds=0")
            assert sw2.status_code == 200 and sw2.json()["handed_to_ops"] == 1

            # 8. Active state group filter includes open threads and excludes RESOLVED/HANDED_TO_OPS
            active_list = await ac.get("/api/conversations?state=ACTIVE")
            assert active_list.status_code == 200 and active_list.json()["count"] == 0
            cr3 = await ac.post("/api/eval/conversations", json={"awb": "DLV2", "tms_api_key": "k-eval"})
            assert cr3.status_code == 200
            active_list2 = await ac.get("/api/conversations?state=ACTIVE")
            assert active_list2.status_code == 200 and active_list2.json()["count"] == 1
            assert active_list2.json()["items"][0]["id"] == cr3.json()["conversation_id"]

            # 9. Metrics include by_brand breakdown & config status exposes active_in_flight
            assert "boAt" in mj["by_brand"]
            cfg = await ac.get("/api/config/status")
            assert cfg.status_code == 200 and cfg.json()["background_status"]["active_in_flight"] == 0
    finally:
        main_mod.app.dependency_overrides.clear()
        await tms.aclose()
        await eng.dispose()


@pytest.mark.asyncio
async def test_tms_health_probe_states_and_explanations():
    secret_key = "tms_super_secret_should_never_leak"
    mode = {"val": "ok"}

    def handler(req: httpx.Request) -> httpx.Response:
        if mode["val"] == "ok":
            return httpx.Response(200, json={"data": [], "next_page": None})
        if mode["val"] == "auth":
            return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "Invalid key"}})
        if mode["val"] == "rate":
            return httpx.Response(429, json={"error": {"code": "RATE_LIMIT", "message": "Too many requests"}})
        if mode["val"] == "server":
            return httpx.Response(502, json={"error": {"code": "BAD_GATEWAY", "message": "Upstream down"}})
        raise httpx.ConnectError("Connection refused", request=req)

    client = TMSClient(
        base_url="https://mock.tms",
        transport=httpx.MockTransport(handler),
        max_retries=0,
        backoff_base=0.01,
    )
    orig_get_tms = main_mod.get_tms_client
    main_mod.get_tms_client = lambda: client

    try:
        async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as ac:
            # no_key (when server default is empty and header omitted)
            r_nokey = await client.probe_health("")
            assert r_nokey["state"] == "no_key"
            assert "No TMS API key" in r_nokey["explanation"]

            # connected
            mode["val"] = "ok"
            r_ok = await ac.get("/api/tms/health", headers={"X-TMS-API-Key": secret_key})
            assert r_ok.status_code == 200
            assert r_ok.json()["state"] == "connected"
            assert r_ok.json()["latency_ms"] is not None

            # auth_error (401)
            mode["val"] = "auth"
            r_auth = await ac.get("/api/tms/health", headers={"X-TMS-API-Key": secret_key})
            assert r_auth.status_code == 200
            assert r_auth.json()["state"] == "auth_error"
            assert "rejected the API key" in r_auth.json()["explanation"]
            assert secret_key not in str(r_auth.json())

            # rate_limited (429)
            mode["val"] = "rate"
            r_rate = await ac.get("/api/tms/health", headers={"X-TMS-API-Key": secret_key})
            assert r_rate.status_code == 200
            assert r_rate.json()["state"] == "rate_limited"
            assert "429" in r_rate.json()["explanation"]

            # server_error (502)
            mode["val"] = "server"
            r_srv = await ac.get("/api/tms/health", headers={"X-TMS-API-Key": secret_key})
            assert r_srv.status_code == 200
            assert r_srv.json()["state"] == "server_error"
            assert "HTTP 502" in r_srv.json()["explanation"]

            # unreachable (network error)
            mode["val"] = "down"
            r_down = await ac.get("/api/tms/health", headers={"X-TMS-API-Key": secret_key})
            assert r_down.status_code == 200
            assert r_down.json()["state"] == "unreachable"
            assert "Could not reach TMS server" in r_down.json()["explanation"]
            assert len(r_down.json()["recent_errors"]) >= 4
            assert secret_key not in str(r_down.json())
    finally:
        main_mod.get_tms_client = orig_get_tms
        await client.aclose()


@pytest.mark.asyncio
async def test_global_settings_propagation_validation_reminders_and_brand_crud():
    eng = build_engine("sqlite+aiosqlite:///:memory:")
    await init_db(eng)
    sm = async_sessionmaker(eng, expire_on_commit=False)

    mock = MockTMS()
    tms = TMSClient(base_url="https://mock.tms", transport=httpx.MockTransport(mock.handler), backoff_base=0.01)
    orch = NDRRescueOrchestrator(tms_client=tms)

    async def override_session():
        async with sm() as s:
            yield s

    main_mod.app.dependency_overrides[get_session] = override_session
    main_mod.app.dependency_overrides[main_mod.get_orchestrator] = lambda: orch

    try:
        async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as ac:
            # 1. Seed default settings & two brands (one inherits default, one customized)
            s0 = await ac.get("/api/settings")
            assert s0.status_code == 200
            assert s0.json()["default_ops_contact"] == "support@dellivery.example"
            assert s0.json()["allow_discounts"] is False

            await ac.put("/api/brands/DefaultBrand", json={"tone": "warm"})
            await ac.put("/api/brands/CustomBrand", json={"ops_contact": "care@custombrand.in"})

            # 2. Reject URLs / www. / newlines in contacts, accept spaced phone numbers
            for bad in ("https://evil.example/phish", "www.evil.example", "a@b.com\ncc:x@y.com", "<b>hi</b>"):
                r_bad = await ac.put("/api/settings", json={"default_ops_contact": bad})
                assert r_bad.status_code == 422, f"Expected 422 for {bad!r}"

            r_phone = await ac.put("/api/brands/CustomPhone", json={"ops_contact": "+91 98765 43210"})
            assert r_phone.status_code == 200
            assert r_phone.json()["ops_contact"] == "+91 98765 43210"

            # 3. Updating global default propagates ONLY to brands still on previous default
            upd = await ac.put(
                "/api/settings",
                json={
                    "default_ops_contact": "help@newdesk.in",
                    "default_tone": "concise",
                    "default_language": "hinglish",
                    "reminder_after_seconds": 0,
                    "max_reminders": 2,
                    "ops_desk_name": "Bengaluru Ops Desk",
                    "propagate_default_contact": True,
                },
            )
            assert upd.status_code == 200
            assert upd.json()["updated_brands_count"] == 1
            assert upd.json()["ops_desk_name"] == "Bengaluru Ops Desk"

            brands_res = (await ac.get("/api/brands")).json()
            by_name = {b["brand"]: b for b in brands_res["brands"]}
            assert by_name["DefaultBrand"]["ops_contact"] == "help@newdesk.in"
            assert by_name["CustomBrand"]["ops_contact"] == "care@custombrand.in"
            assert by_name["CustomPhone"]["ops_contact"] == "+91 98765 43210"
            assert "CustomBrand" in brands_res["known_brands"]

            # 4. Config status reflects live DB settings
            cfg = (await ac.get("/api/config/status")).json()
            assert cfg["default_ops_contact"] == "help@newdesk.in"
            assert cfg["max_reminders"] == 2
            assert cfg["ops_desk_name"] == "Bengaluru Ops Desk"

            # 5. New brand created via conversation inherits new global defaults
            cr = await ac.post("/api/eval/conversations", json={"awb": "DLV1", "tms_api_key": "k-eval"})
            assert cr.status_code == 200
            conv_id = cr.json()["conversation_id"]
            # Sweep without min_idle_seconds query param uses DB reminder_after_seconds (0)
            sw1 = await ac.post("/api/ops/sweep-reminders")
            sw2 = await ac.post("/api/ops/sweep-reminders")
            sw3 = await ac.post("/api/ops/sweep-reminders")
            assert sw1.json()["reminded"] == 1
            assert sw2.json()["reminded"] == 1
            assert sw3.json()["handed_to_ops"] == 1
            detail = (await ac.get(f"/api/conversations/{conv_id}")).json()
            assert any("Bengaluru Ops Desk" in e["summary"] for e in detail["timeline_events"])

            # 6. Deleting a brand override succeeds once, then 404
            d1 = await ac.delete("/api/brands/CustomPhone")
            assert d1.status_code == 200 and d1.json()["deleted"] is True
            d2 = await ac.delete("/api/brands/CustomPhone")
            assert d2.status_code == 404
    finally:
        main_mod.app.dependency_overrides.clear()
        await tms.aclose()
        await eng.dispose()
