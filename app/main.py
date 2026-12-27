import asyncio
import csv
import hashlib
import hmac
import io
import logging
import re
import statistics
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import desc, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent import (
    DEFAULT_ALLOWED_ACTIONS,
    NDRRescueOrchestrator,
    get_app_settings,
    get_brand_config,
    replay_failed_writebacks,
)
from app.config import get_settings
from app.db import AsyncSessionLocal, get_session, init_db
from app.llm import get_llm_service
from app.local_demo import build_local_demo_ndr, is_local_demo_conv
from app.models import (
    AppSettings,
    BrandConfig,
    Conversation,
    Message,
    TimelineEvent,
    WritebackLedger,
    utcnow,
)
from app.safety import redact_secrets, scrub_pii_for_llm
from app.schemas import (
    AppSettingsUpdate,
    BrandConfigUpdate,
    ConversationDetailOut,
    ConversationListOut,
    EvalCreateConversationRequest,
    EvalCreateConversationResponse,
    EvalMessageItem,
    EvalSendMessageRequest,
    EvalSendMessageResponse,
    OpsMessageRequest,
    SimulateNdrRequest,
    SyncRequest,
    TakeoverRequest,
)
from app.security import hash_tenant_key, mask_api_key
from app.tms_client import TMSError, classify_tms_error, explain_tms_error, get_tms_client, validate_awb

settings = get_settings()

# Lightweight runtime status for Ops Console background activity visibility
_runtime_state: dict[str, Any] = {
    "started_at": datetime.now(timezone.utc),
    "last_sync_at": None,
    "last_sync_result": None,
    "last_webhook_at": None,
    "sync_in_progress": False,
    "total_sync_runs": 0,
    "total_webhook_events": 0,
    "active_in_flight": 0,
}

_URL_KEY_PARAM_RE = re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE)


class PIIRedactingFilter(logging.Filter):
    """Ensure logs never leak raw phone numbers, emails, UPI IDs, tokens, or API key query params."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = scrub_pii_for_llm(redact_secrets(record.getMessage()))
            record.msg = _URL_KEY_PARAM_RE.sub(r"\1[REDACTED]", msg)
            record.args = ()
        except (TypeError, ValueError):
            pass
        return True


def _csv_safe(val: Any) -> Any:
    """Neutralize spreadsheet formula injection (=, +, -, @, tab, CR)."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + val
    return val


def _install_pii_log_filters() -> None:
    pii_filter = PIIRedactingFilter()
    for name in ("", "dellivery", "httpx", "httpcore", "uvicorn", "uvicorn.access", "uvicorn.error"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, PIIRedactingFilter) for f in lg.filters):
            lg.addFilter(pii_filter)
        for handler in lg.handlers:
            if not any(isinstance(f, PIIRedactingFilter) for f in handler.filters):
                handler.addFilter(pii_filter)


logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
_install_pii_log_filters()
logger = logging.getLogger("dellivery")


async def _run_tms_sync(
    session: AsyncSession,
    orch: NDRRescueOrchestrator,
    *,
    api_key: str,
    max_pages: int = 1,
    per_page: int = 20,
    create_conversations: bool = True,
) -> dict[str, Any]:
    """Fetch open NDRs and commit each created conversation independently (no all-or-nothing rollback)."""
    tenant_hash = hash_tenant_key(api_key)
    _runtime_state["sync_in_progress"] = True
    try:
        ndrs = await get_tms_client().list_ndrs(
            api_key,
            status="open",
            max_pages=max_pages,
            per_page=per_page,
            priority=False,
        )
        created = 0
        skipped = 0
        errors: list[str] = []
        for ndr in ndrs:
            awb = ndr.get("awb")
            if not awb:
                continue
            existing = (
                await session.execute(
                    select(Conversation.id).where(
                        Conversation.tenant_key_hash == tenant_hash,
                        Conversation.awb == awb,
                    )
                )
            ).first()
            if existing is not None:
                skipped += 1
                continue
            if create_conversations:
                try:
                    await orch.start_conversation(
                        session,
                        awb=awb,
                        tms_api_key=api_key,
                        is_eval=False,
                        ndr_snapshot=ndr,
                    )
                    await session.commit()
                    created += 1
                except TMSError as exc:
                    await session.rollback()
                    errors.append(f"{awb}: {exc}")
                    logger.warning("TMS sync skipped %s after error: %s", awb, exc)

        summary: dict[str, Any] = {
            "fetched": len(ndrs),
            "created": created,
            "skipped_existing": skipped,
        }
        if errors:
            summary["errors"] = errors[:10]
        _runtime_state["last_sync_at"] = datetime.now(timezone.utc)
        _runtime_state["last_sync_result"] = summary
        _runtime_state["total_sync_runs"] += 1
        return summary
    finally:
        _runtime_state["sync_in_progress"] = False


async def _background_poller(interval_seconds: int) -> None:
    """Optional periodic NDR poller enabled when AUTO_POLL_INTERVAL_SECONDS > 0."""
    logger.info("Background TMS poller started (interval=%ss)", interval_seconds)
    while True:
        await asyncio.sleep(interval_seconds)
        api_key = get_settings().default_tms_api_key.strip()
        if not api_key or _runtime_state["sync_in_progress"]:
            continue
        try:
            async with AsyncSessionLocal() as session:
                await _run_tms_sync(
                    session,
                    get_orchestrator(),
                    api_key=api_key,
                    max_pages=1,
                    per_page=10,
                    create_conversations=True,
                )
        except Exception as exc:
            logger.warning("Background TMS poll cycle failed: %s", exc)


async def _background_outbox_replayer(interval_seconds: int) -> None:
    """Periodically replay transient FAILED/PENDING TMS writebacks using identical Idempotency-Keys."""
    logger.info("Background outbox replayer started (interval=%ss)", interval_seconds)
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            async with AsyncSessionLocal() as session:
                res = await replay_failed_writebacks(session, get_tms_client(), limit=20)
                if res["committed"] or res["reconciled"]:
                    await session.commit()
                    logger.info("Outbox replay cycle: %s", res)
                else:
                    await session.rollback()
        except Exception as exc:
            logger.warning("Background outbox replay failed: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _install_pii_log_filters()
    s = get_settings()
    if s.app_env.lower() == "production" and (
        s.key_encryption_secret == "dev-insecure-change-me-in-production"
        or len(s.key_encryption_secret.strip()) < 24
    ):
        raise RuntimeError(
            "KEY_ENCRYPTION_SECRET must be set to a strong secret (>=24 chars) in production"
        )
    await init_db()
    poll_interval = s.auto_poll_interval_seconds
    replay_interval = s.outbox_retry_interval_seconds
    poller_task: Optional[asyncio.Task[None]] = None
    replay_task: Optional[asyncio.Task[None]] = None
    if poll_interval > 0:
        poller_task = asyncio.create_task(_background_poller(poll_interval))
    if replay_interval > 0:
        replay_task = asyncio.create_task(_background_outbox_replayer(replay_interval))
    logger.info(
        "Database initialized (env=%s, eval_hooks=%s, auto_poll=%ss, outbox_retry=%ss)",
        settings.app_env,
        settings.eval_hooks_enabled,
        poll_interval,
        replay_interval,
    )
    yield
    for task in (poller_task, replay_task):
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
    await get_tms_client().aclose()
    await get_llm_service().aclose()


app = FastAPI(
    title="Dellivery NDR Rescue API",
    version="1.0.0",
    lifespan=lifespan,
)

# Dev convenience only (prod serves frontend from same origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


def get_orchestrator() -> NDRRescueOrchestrator:
    return NDRRescueOrchestrator(tms_client=get_tms_client(), llm_service=get_llm_service())


def _serialize_summary(c: Conversation) -> dict[str, Any]:
    return {
        "id": c.id,
        "awb": c.awb,
        "brand": c.brand,
        "reason_code": c.reason_code,
        "courier_remark": c.courier_remark,
        "attempt_no": c.attempt_no,
        "cod_amount": c.cod_amount,
        "item_summary": c.item_summary,
        "customer_name": c.customer_name,
        "customer_phone_masked": c.customer_phone_masked,
        "city": c.city,
        "original_pincode": c.original_pincode,
        "language": c.language,
        "state": c.state,
        "outcome_action": c.outcome_action,
        "opted_out": c.opted_out,
        "reminder_count": c.reminder_count,
        "human_takeover": c.human_takeover,
        "is_eval": c.is_eval,
        "is_local_demo": is_local_demo_conv(c),
        "total_cost_inr": round(c.total_cost_inr or 0.0, 6),
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "resolved_at": c.resolved_at,
    }


def _serialize_detail(c: Conversation, ledgers: list[WritebackLedger]) -> dict[str, Any]:
    base = _serialize_summary(c)
    base.update(
        {
            "pending_proposal": c.pending_proposal,
            "outcome_payload": c.outcome_payload,
            "payment_link": c.payment_link,
            "total_tokens_in": c.total_tokens_in or 0,
            "total_tokens_out": c.total_tokens_out or 0,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "text": m.text,
                    "language": m.language,
                    "masked_prompt_json": m.masked_prompt_json,
                    "provider": m.provider,
                    "model": m.model,
                    "tokens_in": m.tokens_in,
                    "tokens_out": m.tokens_out,
                    "cost_inr": round(m.cost_inr or 0.0, 6),
                    "latency_ms": m.latency_ms,
                    "guardrail_triggered": m.guardrail_triggered,
                    "guardrail_reason": m.guardrail_reason,
                    "created_at": m.created_at,
                }
                for m in c.messages
            ],
            "timeline_events": [
                {
                    "id": e.id,
                    "awb": e.awb,
                    "event_type": e.event_type,
                    "summary": e.summary,
                    "details_json": e.details_json,
                    "created_at": e.created_at,
                }
                for e in c.timeline_events
            ],
            "writeback_ledger": [
                {
                    "idempotency_key": l.idempotency_key,
                    "action": l.action,
                    "payload_json": l.payload_json,
                    "status": l.status,
                    "http_status": l.http_status,
                    "attempts": l.attempts,
                    "reconciled": l.reconciled,
                    "last_error": l.last_error,
                    "updated_at": l.updated_at,
                }
                for l in ledgers
            ],
        }
    )
    return base


# --- Health & Config ---


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    """Fast DB-free liveness check (safe for frequent keep-alive pings)."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/api/tms/health")
async def tms_health(
    x_tms_api_key: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Single-attempt live TMS health probe (key accepted via header only, never URL)."""
    s = get_settings()
    custom_key = (x_tms_api_key or "").strip()
    default_key = s.default_tms_api_key.strip()
    api_key = custom_key or default_key
    client = get_tms_client()
    probe = await client.probe_health(
        api_key,
        min_cache_seconds=0.0 if custom_key else 5.0,
    )
    probe["using_default_key"] = bool(not custom_key and default_key)
    probe["key_configured"] = bool(api_key)
    probe["reliability"] = client.metrics.snapshot()
    return probe


@app.get("/api/config/status")
async def config_status(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    s = get_settings()
    app_cfg = await get_app_settings(session)
    uptime_s = int((datetime.now(timezone.utc) - _runtime_state["started_at"]).total_seconds())
    return {
        "eval_hooks_enabled": s.eval_hooks_enabled,
        "gemini_configured": bool(s.gemini_api_key.strip()),
        "gemini_models": s.gemini_model_list,
        "default_tms_configured": bool(s.default_tms_api_key.strip()),
        "default_tms_key_masked": mask_api_key(s.default_tms_api_key) if s.default_tms_api_key.strip() else None,
        "tms_base_url": s.tms_base_url,
        "tms_rpm_limit": s.tms_rpm_limit,
        "database_dialect": "postgresql" if "postgres" in s.async_database_url else "sqlite",
        "auto_poll_interval_seconds": s.auto_poll_interval_seconds,
        "outbox_retry_interval_seconds": s.outbox_retry_interval_seconds,
        "allow_local_demo_fallback": s.allow_local_demo_fallback,
        "default_ops_contact": app_cfg.default_ops_contact,
        "reminder_after_seconds": app_cfg.reminder_after_seconds,
        "max_reminders": app_cfg.max_reminders,
        "ops_desk_name": app_cfg.ops_desk_name,
        "background_status": {
            "uptime_seconds": uptime_s,
            "sync_in_progress": _runtime_state["sync_in_progress"],
            "last_sync_at": _runtime_state["last_sync_at"].isoformat() if _runtime_state["last_sync_at"] else None,
            "last_sync_result": _runtime_state["last_sync_result"],
            "total_sync_runs": _runtime_state["total_sync_runs"],
            "last_webhook_at": _runtime_state["last_webhook_at"].isoformat() if _runtime_state["last_webhook_at"] else None,
            "total_webhook_events": _runtime_state["total_webhook_events"],
            "active_in_flight": _runtime_state["active_in_flight"],
        },
    }


# --- EXACT Automated Eval Hooks (gated by EVAL_HOOKS_ENABLED) ---


def _require_eval_hooks() -> None:
    if not get_settings().eval_hooks_enabled:
        raise HTTPException(status_code=403, detail="Eval hooks are disabled (EVAL_HOOKS_ENABLED=false)")


@app.post("/api/eval/conversations", response_model=EvalCreateConversationResponse)
async def eval_create_conversation(
    body: EvalCreateConversationRequest,
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> EvalCreateConversationResponse:
    _require_eval_hooks()
    _runtime_state["active_in_flight"] += 1
    try:
        conv, replies = await orch.start_conversation(
            session,
            awb=body.awb.strip(),
            tms_api_key=body.tms_api_key.strip(),
            is_eval=True,
        )
        await session.commit()
    except TMSError as exc:
        await session.rollback()
        raise HTTPException(status_code=502, detail=f"TMS error while starting conversation: {exc}") from exc
    finally:
        _runtime_state["active_in_flight"] = max(0, _runtime_state["active_in_flight"] - 1)

    return EvalCreateConversationResponse(
        conversation_id=conv.id,
        messages=[EvalMessageItem(text=t) for t in replies],
    )


@app.post("/api/eval/conversations/{conversation_id}/messages", response_model=EvalSendMessageResponse)
async def eval_send_message(
    conversation_id: str,
    body: EvalSendMessageRequest,
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> EvalSendMessageResponse:
    _require_eval_hooks()
    conv = await session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    _runtime_state["active_in_flight"] += 1
    try:
        replies = await orch.handle_customer_message(session, conv=conv, text=body.text)
        await session.commit()
    finally:
        _runtime_state["active_in_flight"] = max(0, _runtime_state["active_in_flight"] - 1)
    return EvalSendMessageResponse(messages=[EvalMessageItem(text=t) for t in replies])


# --- Simulator Endpoints (works regardless of EVAL_HOOKS_ENABLED) ---


@app.post("/api/simulator/start")
async def simulator_start(
    body: SimulateNdrRequest,
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    settings_now = get_settings()
    if body.local_demo:
        if not settings_now.allow_local_demo_fallback:
            raise HTTPException(status_code=403, detail="Offline local demo mode is disabled")
        ndr = build_local_demo_ndr(
            reason_code=body.reason_code,
            language=body.language,
            customer_name=body.customer_name,
        )
        conv, replies = await orch.start_conversation(
            session,
            awb=ndr["awb"],
            tms_api_key="",
            is_eval=False,
            ndr_snapshot=ndr,
            local_demo=True,
        )
        await session.commit()
        return {
            "conversation_id": conv.id,
            "awb": conv.awb,
            "reason_code": conv.reason_code,
            "brand": conv.brand,
            "is_local_demo": True,
            "messages": [{"text": t} for t in replies],
        }

    api_key = (body.tms_api_key or settings_now.default_tms_api_key).strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Provide tms_api_key or set DEFAULT_TMS_API_KEY")

    try:
        ndr = await get_tms_client().create_sandbox_ndr(
            api_key,
            reason_code=body.reason_code,
            language=body.language,
            customer_name=body.customer_name,
        )
        conv, replies = await orch.start_conversation(
            session,
            awb=ndr["awb"],
            tms_api_key=api_key,
            is_eval=False,
            ndr_snapshot=ndr,
        )
        await session.commit()
    except TMSError as exc:
        await session.rollback()
        kind = classify_tms_error(exc.status_code, str(exc))
        explanation = explain_tms_error(kind, exc.status_code, str(exc), get_tms_client().base_url)
        raise HTTPException(status_code=502, detail=explanation) from exc

    return {
        "conversation_id": conv.id,
        "awb": conv.awb,
        "reason_code": conv.reason_code,
        "brand": conv.brand,
        "is_local_demo": False,
        "messages": [{"text": t} for t in replies],
    }


@app.post("/api/simulator/{conversation_id}/message")
async def simulator_message(
    conversation_id: str,
    body: EvalSendMessageRequest,
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    conv = await session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    try:
        replies = await orch.handle_customer_message(session, conv=conv, text=body.text)
        await session.commit()
    except ValueError as exc:
        if "Unable to decrypt stored TMS API key" in str(exc):
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail="This older thread was encrypted with a different KEY_ENCRYPTION_SECRET. Restore that secret or start a fresh scenario above.",
            ) from exc
        raise
    return {
        "conversation_id": conv.id,
        "state": conv.state,
        "outcome_action": conv.outcome_action,
        "opted_out": conv.opted_out,
        "messages": [{"text": t} for t in replies],
    }


# --- TMS Polling Sync & Webhook Ingestion ---


@app.post("/api/tms/sync")
async def tms_sync(
    body: SyncRequest,
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    api_key = (body.tms_api_key or get_settings().default_tms_api_key).strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Provide tms_api_key or set DEFAULT_TMS_API_KEY")

    try:
        return await _run_tms_sync(
            session,
            orch,
            api_key=api_key,
            max_pages=body.max_pages,
            per_page=body.per_page,
            create_conversations=body.create_conversations,
        )
    except TMSError as exc:
        raise HTTPException(status_code=502, detail=f"TMS sync failed: {exc}") from exc


@app.post("/webhooks/tms")
async def tms_webhook(
    request: Request,
    x_tms_api_key: Optional[str] = Header(default=None),
    x_tms_signature: Optional[str] = Header(default=None),
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Receive ndr.created webhook events idempotently (supplements polling)."""
    raw_body = await request.body()
    if len(raw_body) > 256_000:
        raise HTTPException(status_code=413, detail="Webhook payload too large")
    webhook_secret = get_settings().tms_webhook_secret.strip()
    if webhook_secret:
        expected = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        provided = (x_tms_signature or "").strip()
        if not provided or not hmac.compare_digest(expected, provided):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")
    try:
        import json as _json
        payload = _json.loads(raw_body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
    ndr = payload.get("data") if isinstance(payload, dict) and isinstance(payload.get("data"), dict) else payload
    awb_raw = (ndr or {}).get("awb") if isinstance(ndr, dict) else None
    if not awb_raw:
        return {"accepted": False, "reason": "No awb in payload"}
    try:
        awb = validate_awb(awb_raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid awb format") from exc

    api_key = (x_tms_api_key or get_settings().default_tms_api_key).strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="Missing X-TMS-API-Key or DEFAULT_TMS_API_KEY")

    tenant_hash = hash_tenant_key(api_key)
    existing = (
        await session.execute(
            select(Conversation.id).where(
                Conversation.tenant_key_hash == tenant_hash,
                Conversation.awb == awb,
            )
        )
    ).first()
    if existing is not None:
        return {"accepted": True, "deduped": True, "conversation_id": existing[0]}

    try:
        conv, _ = await orch.start_conversation(session, awb=awb, tms_api_key=api_key, is_eval=False, ndr_snapshot=ndr)
        await session.commit()
    except TMSError as exc:
        await session.rollback()
        raise HTTPException(status_code=502, detail=f"TMS webhook error: {exc}") from exc
    _runtime_state["last_webhook_at"] = datetime.now(timezone.utc)
    _runtime_state["total_webhook_events"] += 1
    return {"accepted": True, "deduped": False, "conversation_id": conv.id}


# --- Ops Console Endpoints (M5) ---


@app.get("/api/conversations", response_model=ConversationListOut)
async def list_conversations(
    state: Optional[str] = None,
    brand: Optional[str] = None,
    reason_code: Optional[str] = None,
    language: Optional[str] = None,
    outcome_action: Optional[str] = None,
    q: Optional[str] = Query(default=None, max_length=100),
    include_eval: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    stmt = select(Conversation).order_by(desc(Conversation.updated_at)).limit(limit)
    if state:
        if state.upper() == "ACTIVE":
            stmt = stmt.where(
                Conversation.state.in_(
                    ["AWAITING_REPLY", "COLLECTING_DETAILS", "AWAITING_CONFIRMATION", "REMINDED"]
                )
            )
        else:
            stmt = stmt.where(Conversation.state == state)
    if brand:
        stmt = stmt.where(Conversation.brand == brand)
    if reason_code:
        stmt = stmt.where(Conversation.reason_code == reason_code)
    if language:
        stmt = stmt.where(Conversation.language == language)
    if outcome_action:
        stmt = stmt.where(Conversation.outcome_action == outcome_action)
    if not include_eval:
        stmt = stmt.where(Conversation.is_eval.is_(False))
    if q:
        esc = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{esc}%"
        stmt = stmt.where(
            or_(
                Conversation.awb.ilike(like, escape="\\"),
                Conversation.customer_name.ilike(like, escape="\\"),
                Conversation.brand.ilike(like, escape="\\"),
                Conversation.city.ilike(like, escape="\\"),
            )
        )

    rows = (await session.execute(stmt)).scalars().all()
    return {"items": [_serialize_summary(c) for c in rows], "count": len(rows)}


@app.get("/api/conversations/{conversation_id}", response_model=ConversationDetailOut)
async def get_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages), selectinload(Conversation.timeline_events))
        .where(Conversation.id == conversation_id)
    )
    conv = (await session.execute(stmt)).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    ledgers = (
        await session.execute(
            select(WritebackLedger)
            .where(WritebackLedger.conversation_id == conversation_id)
            .order_by(WritebackLedger.id)
        )
    ).scalars().all()
    return _serialize_detail(conv, list(ledgers))


@app.post("/api/conversations/{conversation_id}/takeover")
async def toggle_takeover(
    conversation_id: str,
    body: TakeoverRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    conv = await session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if body.enabled:
        if conv.opted_out or conv.state == "OPTED_OUT":
            raise HTTPException(
                status_code=409,
                detail="Customer opted out — conversation cannot enter human takeover",
            )
        conv.human_takeover = True
        conv.state = "HUMAN_TAKEOVER"
        summary = "Human ops agent took over conversation (AI paused)"
    else:
        conv.human_takeover = False
        if conv.opted_out:
            conv.state = "OPTED_OUT"
        elif conv.outcome_action:
            conv.state = "RESOLVED"
        else:
            closed_ev = (
                await session.execute(
                    select(TimelineEvent.id)
                    .where(
                        TimelineEvent.conversation_id == conv.id,
                        TimelineEvent.event_type == "CLOSED_POLITE",
                    )
                    .limit(1)
                )
            ).first()
            if closed_ev is not None:
                conv.state = "CLOSED_POLITE"
            elif (conv.pending_proposal or {}).get("ready_to_confirm"):
                conv.state = "AWAITING_CONFIRMATION"
            else:
                conv.state = "AWAITING_REPLY"
        summary = "Conversation returned to AI orchestrator"

    session.add(
        TimelineEvent(
            conversation_id=conv.id,
            awb=conv.awb,
            event_type="HUMAN_TAKEOVER_ON" if body.enabled else "HUMAN_TAKEOVER_OFF",
            summary=summary,
        )
    )
    await session.commit()
    return {"id": conv.id, "human_takeover": conv.human_takeover, "state": conv.state}


@app.post("/api/conversations/{conversation_id}/ops-message")
async def send_ops_message(
    conversation_id: str,
    body: OpsMessageRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    conv = await session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.opted_out or conv.state == "OPTED_OUT":
        raise HTTPException(status_code=409, detail="Customer opted out — outbound messaging is legally blocked")

    app_cfg = await get_app_settings(session)
    desk_slug = re.sub(r"[^a-z0-9]+", "-", (app_cfg.ops_desk_name or "ops-desk").lower()).strip("-") or "ops-desk"
    conv.human_takeover = True
    conv.state = "HUMAN_TAKEOVER"
    msg = Message(
        conversation_id=conv.id,
        role="human_ops",
        text=body.text.strip(),
        language=conv.language,
        provider="human_ops",
        model=desk_slug[:80],
    )
    session.add(msg)
    conv.last_agent_at = utcnow()
    session.add(
        TimelineEvent(
            conversation_id=conv.id,
            awb=conv.awb,
            event_type="HUMAN_OPS_REPLY",
            summary="Ops agent sent manual reply",
        )
    )
    await session.commit()
    return {"status": "sent", "conversation_id": conv.id, "message_id": msg.id}


@app.post("/api/conversations/{conversation_id}/reminder")
async def trigger_reminder(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    conv = await session.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    res = await orch.send_reminder(session, conv)
    await session.commit()
    return res


@app.post("/api/ops/sweep-reminders")
async def sweep_reminders(
    min_idle_seconds: Optional[int] = Query(default=None, ge=0),
    session: AsyncSession = Depends(get_session),
    orch: NDRRescueOrchestrator = Depends(get_orchestrator),
) -> dict[str, Any]:
    """Check idle AWAITING_REPLY / REMINDED conversations against reminder SLA.

    - AWAITING_REPLY past SLA -> sends single reminder (1/1 max).
    - REMINDED past SLA -> hands off to Gurugram NDR desk (never spams a 2nd reminder).
    - OPTED_OUT / RESOLVED / HUMAN_TAKEOVER / CLOSED_POLITE are strictly skipped.
    """
    app_cfg = await get_app_settings(session)
    cutoff_seconds = (
        app_cfg.reminder_after_seconds
        if min_idle_seconds is None
        else min_idle_seconds
    )
    now = datetime.now(timezone.utc)
    stmt = select(Conversation).where(
        Conversation.state.in_(["AWAITING_REPLY", "REMINDED"]),
        Conversation.opted_out.is_(False),
        Conversation.human_takeover.is_(False),
    )
    candidates = (await session.execute(stmt)).scalars().all()
    reminded = 0
    handed_off = 0
    skipped_within_sla = 0
    for c in candidates:
        ref_time = c.last_agent_at or c.created_at
        if ref_time.tzinfo is None:
            ref_time = ref_time.replace(tzinfo=timezone.utc)
        idle_s = (now - ref_time).total_seconds()
        if idle_s < cutoff_seconds:
            skipped_within_sla += 1
            continue
        res = await orch.send_reminder(session, c)
        if res.get("status") == "reminded":
            reminded += 1
        elif res.get("status") == "handed_to_ops":
            handed_off += 1
    await session.commit()
    return {
        "checked": len(candidates),
        "reminded": reminded,
        "handed_to_ops": handed_off,
        "skipped_within_sla": skipped_within_sla,
        "sla_seconds": cutoff_seconds,
    }


@app.post("/api/ops/retry-failed-writebacks")
async def retry_failed_writebacks(
    limit: int = Query(default=20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """Replay transient FAILED/PENDING writeback ledger entries safely with identical Idempotency-Keys."""
    res = await replay_failed_writebacks(session, get_tms_client(), limit=limit)
    await session.commit()
    return res


@app.get("/api/metrics")
async def ops_metrics(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    convs = (await session.execute(select(Conversation))).scalars().all()
    guardrail_blocks = (
        await session.execute(select(Message.id).where(Message.guardrail_triggered.is_(True)))
    ).all()

    total = len(convs)
    rescued_actions = {"reattempt", "address_update", "prepaid"}
    rescued = [c for c in convs if c.outcome_action in rescued_actions]
    rto_confirmed = [c for c in convs if c.outcome_action == "rto"]
    opted_out = [c for c in convs if c.opted_out or c.state == "OPTED_OUT"]
    handed_to_ops = [c for c in convs if c.state == "HANDED_TO_OPS"]
    human_takeover = [c for c in convs if c.human_takeover or c.state == "HUMAN_TAKEOVER"]
    closed_polite = [c for c in convs if c.state == "CLOSED_POLITE"]
    resolved = [c for c in convs if c.state == "RESOLVED"]
    ops_queue_ids = {c.id for c in handed_to_ops} | {c.id for c in human_takeover}
    resolved_ids = {c.id for c in resolved}
    opted_out_ids = {c.id for c in opted_out}
    closed_ids = {c.id for c in closed_polite}
    active_count = sum(
        1 for c in convs
        if c.id not in (ops_queue_ids | resolved_ids | opted_out_ids | closed_ids)
    )

    ttr_minutes = []
    for c in resolved:
        if c.resolved_at and c.created_at:
            dt = (c.resolved_at - c.created_at).total_seconds() / 60.0
            if dt >= 0:
                ttr_minutes.append(dt)

    total_cost_inr = sum(c.total_cost_inr or 0.0 for c in convs)
    cost_per_rescued = (total_cost_inr / len(rescued)) if rescued else 0.0

    by_reason: dict[str, int] = {}
    by_language: dict[str, int] = {}
    by_state: dict[str, int] = {}
    by_brand: dict[str, dict[str, int]] = {}
    for c in convs:
        by_reason[c.reason_code] = by_reason.get(c.reason_code, 0) + 1
        by_language[c.language] = by_language.get(c.language, 0) + 1
        by_state[c.state] = by_state.get(c.state, 0) + 1
        b = by_brand.setdefault(c.brand, {"total": 0, "rescued": 0, "rto": 0})
        b["total"] += 1
        if c.outcome_action in rescued_actions:
            b["rescued"] += 1
        elif c.outcome_action == "rto":
            b["rto"] += 1

    return {
        "contacted": total,
        "resolved": len(resolved),
        "rescued": len(rescued),
        "rescued_pct": round((len(rescued) / total) * 100, 1) if total else 0.0,
        "rto_confirmed": len(rto_confirmed),
        "opted_out": len(opted_out),
        "handed_to_ops": len(handed_to_ops),
        "human_takeover": len(human_takeover),
        "ops_queue": len(ops_queue_ids),
        "closed_polite": len(closed_polite),
        "active": active_count,
        "median_ttr_minutes": round(statistics.median(ttr_minutes), 2) if ttr_minutes else 0.0,
        "total_cost_inr": round(total_cost_inr, 4),
        "cost_per_rescued_inr": round(cost_per_rescued, 4),
        "cost_target_inr": 10.0,
        "est_freight_saved_low_inr": len(rescued) * 150,
        "est_freight_saved_high_inr": len(rescued) * 200,
        "guardrail_blocks": len(guardrail_blocks),
        "by_reason": by_reason,
        "by_language": by_language,
        "by_state": by_state,
        "by_brand": by_brand,
        "tms_reliability": get_tms_client().metrics.snapshot(),
        "background_status": {
            "uptime_seconds": int((datetime.now(timezone.utc) - _runtime_state["started_at"]).total_seconds()),
            "sync_in_progress": _runtime_state["sync_in_progress"],
            "last_sync_at": _runtime_state["last_sync_at"].isoformat() if _runtime_state["last_sync_at"] else None,
            "last_sync_result": _runtime_state["last_sync_result"],
            "total_sync_runs": _runtime_state["total_sync_runs"],
            "last_webhook_at": _runtime_state["last_webhook_at"].isoformat() if _runtime_state["last_webhook_at"] else None,
            "total_webhook_events": _runtime_state["total_webhook_events"],
            "auto_poll_interval_seconds": get_settings().auto_poll_interval_seconds,
        },
        "server_time": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/ops/exceptions.csv")
async def export_exceptions_csv(session: AsyncSession = Depends(get_session)) -> StreamingResponse:
    """Spreadsheet bridge for the 40-person Gurugram NDR desk (masked phones only)."""
    stmt = (
        select(Conversation)
        .where(
            or_(
                Conversation.state == "HANDED_TO_OPS",
                Conversation.state == "HUMAN_TAKEOVER",
                Conversation.state == "REMINDED",
            )
        )
        .order_by(desc(Conversation.updated_at))
    )
    rows = (await session.execute(stmt)).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["conversation_id", "awb", "brand", "reason_code", "attempt_no", "cod_amount", "city", "language", "state", "reminder_count", "phone_masked", "updated_at"])
    for c in rows:
        writer.writerow([
            _csv_safe(c.id), _csv_safe(c.awb), _csv_safe(c.brand), _csv_safe(c.reason_code),
            c.attempt_no, c.cod_amount, _csv_safe(c.city), _csv_safe(c.language),
            _csv_safe(c.state), c.reminder_count, _csv_safe(c.customer_phone_masked),
            c.updated_at.isoformat() if c.updated_at else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="dellivery_ndr_exceptions.csv"'},
    )


# --- Global Defaults & Brand Policy Config Endpoints (G2) ---


def _serialize_app_settings(cfg: AppSettings) -> dict[str, Any]:
    return {
        "default_ops_contact": cfg.default_ops_contact,
        "default_tone": cfg.default_tone,
        "default_language": cfg.default_language,
        "default_allowed_actions": cfg.default_allowed_actions or list(DEFAULT_ALLOWED_ACTIONS),
        "reminder_after_seconds": cfg.reminder_after_seconds,
        "max_reminders": cfg.max_reminders,
        "ops_desk_name": cfg.ops_desk_name,
        "allow_discounts": False,  # Hard policy invariant
        "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None,
    }


@app.get("/api/settings")
async def get_global_settings(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    cfg = await get_app_settings(session)
    await session.commit()
    return _serialize_app_settings(cfg)


@app.put("/api/settings")
async def update_global_settings(
    body: AppSettingsUpdate,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    cfg = await get_app_settings(session)
    old_contact = cfg.default_ops_contact
    if body.default_ops_contact is not None:
        cfg.default_ops_contact = body.default_ops_contact
    if body.default_tone is not None:
        cfg.default_tone = body.default_tone
    if body.default_language is not None:
        cfg.default_language = body.default_language
    if body.default_allowed_actions is not None:
        cfg.default_allowed_actions = list(body.default_allowed_actions) or list(DEFAULT_ALLOWED_ACTIONS)
    if body.reminder_after_seconds is not None:
        cfg.reminder_after_seconds = body.reminder_after_seconds
    if body.max_reminders is not None:
        cfg.max_reminders = body.max_reminders
    if body.ops_desk_name is not None:
        cfg.ops_desk_name = body.ops_desk_name

    updated_brands_count = 0
    if (
        body.default_ops_contact is not None
        and body.propagate_default_contact
        and old_contact != cfg.default_ops_contact
    ):
        matching = (
            await session.execute(
                select(BrandConfig).where(BrandConfig.ops_contact == old_contact)
            )
        ).scalars().all()
        for b in matching:
            b.ops_contact = cfg.default_ops_contact
            updated_brands_count += 1

    await session.commit()
    res = _serialize_app_settings(cfg)
    res["updated_brands_count"] = updated_brands_count
    return res


@app.get("/api/brands")
async def list_brands(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    rows = (await session.execute(select(BrandConfig).order_by(BrandConfig.brand))).scalars().all()
    conv_brands = (
        await session.execute(select(Conversation.brand).distinct())
    ).scalars().all()
    known = sorted({b for b in conv_brands if b} | {b.brand for b in rows if b.brand})
    return {
        "brands": [
            {
                "brand": b.brand,
                "tone": b.tone,
                "allowed_actions": b.allowed_actions,
                "default_language": b.default_language,
                "ops_contact": b.ops_contact,
                "allow_discounts": False,  # Hard policy invariant
            }
            for b in rows
        ],
        "known_brands": known,
    }


@app.put("/api/brands/{brand}")
async def update_brand(
    brand: str,
    body: BrandConfigUpdate,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    clean_brand = brand.strip()
    if not clean_brand or len(clean_brand) > 120 or any(ch in clean_brand for ch in ("\n", "\r", "<", ">")):
        raise HTTPException(status_code=422, detail="Invalid brand name")
    cfg = await get_brand_config(session, clean_brand)
    if body.tone is not None:
        cfg.tone = body.tone
    if body.allowed_actions is not None:
        cfg.allowed_actions = list(body.allowed_actions) or list(DEFAULT_ALLOWED_ACTIONS)
    if body.default_language is not None:
        cfg.default_language = body.default_language
    if body.ops_contact is not None:
        cfg.ops_contact = body.ops_contact.strip()
    cfg.allow_discounts = False  # Never allow discounts via config
    await session.commit()
    return {
        "brand": cfg.brand,
        "tone": cfg.tone,
        "allowed_actions": cfg.allowed_actions,
        "default_language": cfg.default_language,
        "ops_contact": cfg.ops_contact,
        "allow_discounts": False,
    }


@app.delete("/api/brands/{brand}")
async def delete_brand(
    brand: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    clean_brand = brand.strip()
    cfg = await session.get(BrandConfig, clean_brand)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Brand policy not found")
    await session.delete(cfg)
    await session.commit()
    return {"deleted": True, "brand": clean_brand}


# --- Serve React Static Bundle (single-origin production deploy) ---

_DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
_DIST_ROOT = _DIST_DIR.resolve()
if _DIST_ROOT.exists():
    assets_dir = _DIST_ROOT / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("webhooks/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        if full_path:
            candidate = (_DIST_ROOT / full_path).resolve()
            if candidate.is_relative_to(_DIST_ROOT) and candidate.is_file():
                return FileResponse(str(candidate))
        return FileResponse(str(_DIST_ROOT / "index.html"))
