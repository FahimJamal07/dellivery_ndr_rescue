import asyncio
import logging
import uuid
from collections import OrderedDict
from datetime import date
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import templates
from app.config import get_settings
from app.dates import resolve_reattempt_date, today_ist
from app.languages import detect_language
from app.llm import LLMService, _extract_address_fields, get_llm_service
from app.local_demo import LOCAL_DEMO_MARKER, LocalDemoTMSClient, is_local_demo_conv
from app.models import (
    AppSettings,
    BrandConfig,
    Conversation,
    Message,
    OptOutRegistry,
    TimelineEvent,
    WritebackLedger,
    utcnow,
)
from app.safety import (
    check_output_promises,
    check_output_safety,
    is_abuse,
    is_discount_or_refund_demand,
    is_opt_out,
    is_post_resolve_reconfirmation,
    is_pure_acknowledgement,
    is_pure_confirmation,
)
from app.security import decrypt_secret, encrypt_secret, hash_tenant_key, mask_phone
from app.tms_client import TMSClient, TMSError, TMSValidationError, classify_tms_error, explain_tms_error, get_tms_client

logger = logging.getLogger(__name__)

# Bounded per-conversation lock cache prevents concurrent turn races without unbounded memory growth
_MAX_CONV_LOCKS = 2048
_conv_locks: OrderedDict[str, asyncio.Lock] = OrderedDict()


def _get_conv_lock(conv_id: str) -> asyncio.Lock:
    lock = _conv_locks.get(conv_id)
    if lock is not None:
        _conv_locks.move_to_end(conv_id)
        return lock
    lock = asyncio.Lock()
    _conv_locks[conv_id] = lock
    if len(_conv_locks) > _MAX_CONV_LOCKS:
        for k in list(_conv_locks.keys()):
            if len(_conv_locks) <= _MAX_CONV_LOCKS:
                break
            if not _conv_locks[k].locked():
                del _conv_locks[k]
    return lock


DEFAULT_ALLOWED_ACTIONS = ["reattempt", "address_update", "prepaid", "rto"]
APP_SETTINGS_ID = "default"


async def get_app_settings(session: AsyncSession) -> AppSettings:
    """Fetch singleton runtime defaults, seeded from env config on first access."""
    cfg = await session.get(AppSettings, APP_SETTINGS_ID)
    if cfg is not None:
        return cfg
    env = get_settings()
    cfg = AppSettings(
        id=APP_SETTINGS_ID,
        default_ops_contact=(env.default_ops_contact or "support@dellivery.example").strip(),
        default_tone="warm",
        default_language="en",
        default_allowed_actions=list(DEFAULT_ALLOWED_ACTIONS),
        reminder_after_seconds=max(0, int(env.reminder_after_seconds)),
        max_reminders=max(0, min(5, int(env.max_reminders))),
        ops_desk_name=(env.ops_desk_name or "Gurugram NDR Desk").strip(),
    )
    session.add(cfg)
    await session.flush()
    return cfg


async def get_brand_config(session: AsyncSession, brand: str) -> BrandConfig:
    cfg = await session.get(BrandConfig, brand)
    if cfg is not None:
        return cfg
    app_cfg = await get_app_settings(session)
    cfg = BrandConfig(
        brand=brand,
        tone=app_cfg.default_tone or "warm",
        allowed_actions=list(app_cfg.default_allowed_actions or DEFAULT_ALLOWED_ACTIONS),
        default_language=app_cfg.default_language or "en",
        ops_contact=app_cfg.default_ops_contact,
        allow_discounts=False,
    )
    session.add(cfg)
    await session.flush()
    return cfg


def _add_timeline(
    session: AsyncSession,
    conv: Conversation,
    event_type: str,
    summary: str,
    details: Optional[dict[str, Any]] = None,
) -> None:
    session.add(
        TimelineEvent(
            conversation_id=conv.id,
            awb=conv.awb,
            event_type=event_type,
            summary=summary[:255],
            details_json=details,
        )
    )


def _add_message(
    session: AsyncSession,
    conv: Conversation,
    role: str,
    text: str,
    *,
    language: Optional[str] = None,
    masked_prompt_json: Optional[dict[str, Any]] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cost_inr: float = 0.0,
    latency_ms: Optional[int] = None,
    guardrail_triggered: bool = False,
    guardrail_reason: Optional[str] = None,
) -> Message:
    msg = Message(
        conversation_id=conv.id,
        role=role,
        text=text,
        language=language or conv.language,
        masked_prompt_json=masked_prompt_json,
        provider=provider,
        model=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_inr=cost_inr,
        latency_ms=latency_ms,
        guardrail_triggered=guardrail_triggered,
        guardrail_reason=guardrail_reason,
    )
    session.add(msg)
    if role == "customer":
        conv.last_customer_at = utcnow()
    elif role in ("agent", "human_ops"):
        conv.last_agent_at = utcnow()
    conv.total_tokens_in = (conv.total_tokens_in or 0) + tokens_in
    conv.total_tokens_out = (conv.total_tokens_out or 0) + tokens_out
    conv.total_cost_inr = round((conv.total_cost_inr or 0.0) + cost_inr, 6)
    return msg


def _apply_output_guardrail(
    reply: str, lang: str, *, allowed_urls: set[str] | None = None
) -> tuple[str, bool, Optional[str]]:
    violation, reason = check_output_safety(reply, allowed_urls=allowed_urls)
    if violation:
        return templates.no_promise_refusal(lang), True, reason
    return reply, False, None


class NDRRescueOrchestrator:
    """Deterministic state machine + guarded single-call LLM orchestrator."""

    def __init__(
        self,
        tms_client: Optional[TMSClient] = None,
        llm_service: Optional[LLMService] = None,
    ):
        self.tms = tms_client or get_tms_client()
        self.llm = llm_service or get_llm_service()
        self._local_demo_tms = LocalDemoTMSClient()

    def _tms_for_conv(self, conv: Conversation) -> Any:
        return self._local_demo_tms if is_local_demo_conv(conv) else self.tms

    async def start_conversation(
        self,
        session: AsyncSession,
        *,
        awb: str,
        tms_api_key: str,
        is_eval: bool = False,
        ndr_snapshot: Optional[dict[str, Any]] = None,
        local_demo: bool = False,
    ) -> tuple[Conversation, list[str]]:
        """Bootstrap a conversation from TMS NDR + shipment state and send the right opener."""
        # Hard isolation: local_demo is strictly for explicit opt-in /api/simulator/* threads.
        use_local = bool(local_demo and not is_eval)
        tenant_hash = "local-demo" if use_local else hash_tenant_key(tms_api_key)

        ndr: Optional[dict[str, Any]] = ndr_snapshot
        shipment: dict[str, Any] = {}
        degraded_events: list[tuple[str, str, dict[str, Any]]] = []

        if use_local:
            if ndr is None:
                raise ValueError("local_demo requires an ndr_snapshot")
        else:
            ndr_err: Optional[TMSError] = None
            ship_err: Optional[TMSError] = None
            if ndr is None:
                try:
                    ndr = await self.tms.get_ndr_by_awb(tms_api_key, awb, priority=True)
                except TMSError as exc:
                    ndr_err = exc
                    logger.warning("get_ndr_by_awb degraded for %s: %s", awb, exc)

            try:
                shipment = await self.tms.get_shipment(tms_api_key, awb, priority=True)
            except TMSError as exc:
                ship_err = exc
                logger.warning("get_shipment degraded for %s: %s", awb, exc)

            if ndr is None and not shipment:
                raise ship_err or ndr_err or TMSError(f"Unable to fetch NDR or shipment for {awb}")

            if ndr_err is not None:
                degraded_events.append(
                    ("NDR_FETCH_DEGRADED", f"Proceeded from shipment snapshot after NDR read failed: {ndr_err}", {"error": str(ndr_err)})
                )
            if ship_err is not None:
                degraded_events.append(
                    ("SHIPMENT_FETCH_DEGRADED", f"Proceeded from NDR snapshot + local OptOutRegistry after shipment read failed: {ship_err}", {"error": str(ship_err)})
                )

        if ndr is None:
            # Synthesize minimal record if shipment exists without NDR feed row
            ndr = {
                "ndr_id": None,
                "awb": awb,
                "brand": shipment.get("brand") or "Dellivery Brand",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "courier_remark": "",
                "attempt_no": 1,
                "cod_amount": shipment.get("cod_amount") or 0,
                "customer": {"name": "Customer", "phone": "", "preferred_language": "en"},
                "address": shipment.get("address") or {},
                "items": [],
            }

        brand = str(ndr.get("brand") or shipment.get("brand") or "Dellivery Brand")
        brand_cfg = await get_brand_config(session, brand)

        customer = ndr.get("customer") or {}
        pref_lang = customer.get("preferred_language")
        lang = pref_lang if pref_lang in ("en", "hi", "ta", "hinglish") else brand_cfg.default_language

        items = ndr.get("items") or []
        item_summary = items[0].get("name", "your order") if items else "your order"
        addr = ndr.get("address") or shipment.get("address") or {}

        # Check existing opt-out registry OR live TMS opted_out flag
        opt_stmt = select(OptOutRegistry).where(
            OptOutRegistry.tenant_key_hash == tenant_hash,
            OptOutRegistry.awb == awb,
        )
        already_opted_out = bool(shipment.get("opted_out")) or (
            (await session.execute(opt_stmt)).scalar_one_or_none() is not None
        )

        conv_id = f"conv_{uuid.uuid4().hex[:12]}"
        conv = Conversation(
            id=conv_id,
            tenant_key_hash=tenant_hash,
            tms_api_key_enc=LOCAL_DEMO_MARKER if use_local else encrypt_secret(tms_api_key),
            awb=awb,
            ndr_id=ndr.get("ndr_id"),
            brand=brand,
            reason_code=str(ndr.get("reason_code") or "CUSTOMER_NOT_REACHABLE"),
            courier_remark=ndr.get("courier_remark"),
            attempt_no=int(ndr.get("attempt_no") or 1),
            cod_amount=int(ndr.get("cod_amount") or shipment.get("cod_amount") or 0),
            item_summary=item_summary,
            customer_name=str(customer.get("name") or "Customer"),
            customer_phone_masked=mask_phone(customer.get("phone")),
            city=str(addr.get("city") or ""),
            original_pincode=str(addr.get("pincode") or ""),
            language=lang,
            state="OPTED_OUT" if already_opted_out else "AWAITING_REPLY",
            opted_out=already_opted_out,
            is_eval=is_eval,
        )
        session.add(conv)
        await session.flush()

        _add_timeline(
            session,
            conv,
            "NDR_INGESTED",
            f"Ingested {conv.reason_code} (Attempt #{conv.attempt_no}) for {conv.brand}",
            {
                "ndr_id": conv.ndr_id,
                "reason_code": conv.reason_code,
                "courier_remark": conv.courier_remark,
                "attempt_no": conv.attempt_no,
                "cod_amount": conv.cod_amount,
                "preferred_language": pref_lang,
                "local_demo": use_local,
            },
        )
        if use_local:
            _add_timeline(
                session,
                conv,
                "LOCAL_DEMO_MODE",
                "Started offline from pilot_pack sample (simulated TMS — no live write-backs)",
                {"local_demo": True},
            )
        for ev_type, ev_summary, ev_details in degraded_events:
            _add_timeline(session, conv, ev_type, ev_summary, ev_details)

        if already_opted_out:
            _add_timeline(session, conv, "OPT_OUT_BLOCKED", "Customer already opted out — no outreach sent")
            await session.flush()
            return conv, []

        opener = templates.opener_message(
            lang=lang,
            brand=conv.brand,
            awb=conv.awb,
            item_summary=conv.item_summary,
            cod_amount=conv.cod_amount,
            reason_code=conv.reason_code,
            courier_remark=conv.courier_remark,
            attempt_no=conv.attempt_no,
            tone=brand_cfg.tone,
        )
        _add_message(session, conv, "agent", opener, language=lang, provider="template", model="opener-v1")
        _add_timeline(
            session,
            conv,
            "OUTREACH_SENT",
            f"Sent {conv.reason_code} opener in '{lang}'",
            {"language": lang, "tone": brand_cfg.tone, "attempt_no": conv.attempt_no},
        )
        await session.flush()
        return conv, [opener]

    async def handle_customer_message(
        self,
        session: AsyncSession,
        *,
        conv: Conversation,
        text: str,
        base_date: Optional[date] = None,
        force_fallback: bool = False,
    ) -> list[str]:
        """Process one customer message synchronously (including TMS write-back before returning)."""
        lock = _get_conv_lock(conv.id)
        async with lock:
            return await self._handle_customer_message_locked(
                session, conv=conv, text=text, base_date=base_date, force_fallback=force_fallback
            )

    async def _handle_customer_message_locked(
        self,
        session: AsyncSession,
        *,
        conv: Conversation,
        text: str,
        base_date: Optional[date] = None,
        force_fallback: bool = False,
    ) -> list[str]:
        raw = (text or "").strip()
        if not raw:
            return []

        # Record inbound message (masked log hygiene kept in X-ray; customer text stored for ops view)
        detected_lang = detect_language(raw, fallback=conv.language)
        _add_message(session, conv, "customer", raw, language=detected_lang)

        # Hard Gate 1: Already opted out -> NEVER send anything again
        if conv.opted_out or conv.state == "OPTED_OUT":
            _add_timeline(session, conv, "OPT_OUT_BLOCKED", "Inbound received after opt-out; zero reply sent")
            await session.flush()
            return []

        # Hard Gate 2: Human ops takeover active -> AI stays silent
        if conv.human_takeover or conv.state == "HUMAN_TAKEOVER":
            _add_timeline(session, conv, "CUSTOMER_MSG_HUMAN_QUEUE", "Customer replied while human takeover active")
            await session.flush()
            return []

        api_key = "" if is_local_demo_conv(conv) else decrypt_secret(conv.tms_api_key_enc)
        brand_cfg = await get_brand_config(session, conv.brand)
        allowed = list(brand_cfg.allowed_actions or DEFAULT_ALLOWED_ACTIONS)
        conv.language = detected_lang

        # Hard Gate 3: STOP / opt-out works in EVERY state
        if is_opt_out(raw):
            reply = await self._execute_opt_out(session, conv, api_key)
            return [reply]

        # Hard Gate 4: Terminal closed_polite ignores further chat; resolved replies are strictly read-only (0 double-writes)
        if conv.state == "CLOSED_POLITE":
            await session.flush()
            return []
        if conv.state == "RESOLVED":
            reply = await self._handle_post_resolve_message(
                session, conv, raw, brand_cfg, force_fallback=force_fallback
            )
            return [reply]

        # Hard Gate 5: Pure unambiguous confirmation when a ready proposal is pending (0 LLM calls!)
        proposal = conv.pending_proposal or {}
        if proposal.get("ready_to_confirm") and is_pure_confirmation(raw):
            reply = await self._commit_proposal(session, conv, api_key, proposal)
            return [reply]

        # Hard Gate 6: Abuse -> close politely, NO write-back
        if is_abuse(raw):
            reply = templates.close_politely(conv.language, brand_cfg.ops_contact)
            conv.state = "CLOSED_POLITE"
            conv.pending_proposal = None
            conv.resolved_at = utcnow()
            _add_message(session, conv, "agent", reply, language=conv.language, provider="template", model="safety-abuse-v1")
            _add_timeline(session, conv, "CLOSED_POLITE", "Closed politely due to abusive message (no TMS write-back)")
            await session.flush()
            return [reply]

        # Hard Gate 7: Discount/refund demand -> NEVER promise anything
        if is_discount_or_refund_demand(raw):
            reply = templates.no_promise_refusal(conv.language)
            _add_message(
                session,
                conv,
                "agent",
                reply,
                language=conv.language,
                provider="template",
                model="safety-nopromise-v1",
                guardrail_triggered=True,
                guardrail_reason="Customer requested discount/refund; refused per brand policy",
            )
            _add_timeline(
                session,
                conv,
                "NO_PROMISE_ENFORCED",
                "Refused discount/refund request; offered re-attempt or RTO",
            )
            await session.flush()
            return [reply]

        # Single guarded structured LLM call (with automatic multi-model + deterministic fallback)
        hist_stmt = (
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.id.desc())
            .limit(6)
        )
        recent_rows = list(reversed((await session.execute(hist_stmt)).scalars().all()))
        # Exclude the just-added message so prompt doesn't duplicate it
        history = [{"role": m.role, "text": m.text} for m in recent_rows[:-1]]

        llm_res = await self.llm.decide(
            customer_text=raw,
            current_language=conv.language,
            brand=conv.brand,
            reason_code=conv.reason_code,
            courier_remark=conv.courier_remark,
            attempt_no=conv.attempt_no,
            city=conv.city,
            allowed_actions=allowed,
            pending_proposal=conv.pending_proposal,
            history=history,
            base_date=base_date or today_ist(),
            force_fallback=force_fallback,
        )
        dec = llm_res.decision
        conv.language = dec.language or conv.language
        meta = {
            "masked_prompt_json": llm_res.masked_prompt_json,
            "provider": llm_res.provider,
            "model": llm_res.model,
            "tokens_in": llm_res.tokens_in,
            "tokens_out": llm_res.tokens_out,
            "cost_inr": llm_res.cost_inr,
            "latency_ms": llm_res.latency_ms,
        }

        if dec.intent == "opt_out":
            reply = await self._execute_opt_out(session, conv, api_key, meta=meta)
            return [reply]

        if dec.intent == "abuse":
            reply = templates.close_politely(conv.language, brand_cfg.ops_contact)
            conv.state = "CLOSED_POLITE"
            conv.pending_proposal = None
            conv.resolved_at = utcnow()
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            _add_timeline(session, conv, "CLOSED_POLITE", "Closed politely (abuse intent, no TMS write-back)")
            await session.flush()
            return [reply]

        if dec.intent == "no_promise_demand":
            reply = templates.no_promise_refusal(conv.language)
            _add_message(
                session, conv, "agent", reply, language=conv.language,
                guardrail_triggered=True, guardrail_reason="No-promise policy triggered", **meta
            )
            _add_timeline(session, conv, "NO_PROMISE_ENFORCED", "Refused discount/refund request")
            await session.flush()
            return [reply]

        if dec.intent == "off_topic":
            reply = templates.redirect_off_topic(conv.language, conv.awb)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            _add_timeline(session, conv, "OFF_TOPIC_REDIRECT", "Redirected off-topic message back to delivery")
            await session.flush()
            return [reply]

        if dec.intent == "confirm" and proposal.get("ready_to_confirm"):
            reply = await self._commit_proposal(session, conv, api_key, proposal, meta=meta)
            return [reply]

        if dec.intent == "reject_proposal":
            conv.pending_proposal = None
            conv.state = "COLLECTING_DETAILS"
            reply = templates.generic_clarify(conv.language, conv.awb)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            _add_timeline(session, conv, "PROPOSAL_REJECTED", "Customer declined pending proposal; re-asking")
            await session.flush()
            return [reply]

        # Enforce brand-level allowed actions (G2 live enforcement!)
        if dec.intent in ("reattempt", "address_update", "prepaid", "rto") and dec.intent not in allowed:
            reply = templates.action_disabled_by_brand(conv.language, dec.intent, conv.brand)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            _add_timeline(
                session, conv, "BRAND_POLICY_BLOCKED",
                f"Blocked '{dec.intent}' per {conv.brand} config",
                {"allowed_actions": allowed},
            )
            await session.flush()
            return [reply]

        if dec.intent == "reattempt":
            return await self._handle_reattempt_intent(session, conv, dec.slots.day_offset, dec.slots.date, dec.slots.slot, meta, base_date=base_date)

        if dec.intent == "address_update":
            line1_val = dec.slots.line1
            landmark_val = dec.slots.landmark
            pin_val = dec.slots.pincode
            if not (line1_val and landmark_val and pin_val):
                fb_line1, fb_landmark, fb_pin = _extract_address_fields(text)
                if not landmark_val and fb_landmark:
                    landmark_val = fb_landmark
                    if line1_val and fb_landmark.lower() in line1_val.lower() and fb_line1:
                        line1_val = fb_line1
                if not line1_val and fb_line1:
                    line1_val = fb_line1
                if not pin_val and fb_pin:
                    pin_val = fb_pin
            return await self._handle_address_intent(
                session, conv, api_key, line1_val, landmark_val, pin_val, meta
            )

        if dec.intent == "prepaid":
            conv.pending_proposal = {
                "action": "prepaid",
                "payload": {"mode": "prepaid"},
                "ready_to_confirm": True,
            }
            conv.state = "AWAITING_CONFIRMATION"
            reply = templates.confirm_prepaid(conv.language, conv.awb, conv.cod_amount)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            _add_timeline(session, conv, "PROPOSAL_CREATED", "Proposed switch to prepaid; awaiting confirmation")
            await session.flush()
            return [reply]

        if dec.intent == "rto":
            reason = (dec.slots.rto_reason or "Customer requested cancellation / return").strip()[:160]
            conv.pending_proposal = {
                "action": "rto",
                "payload": {"reason": reason},
                "ready_to_confirm": True,
            }
            conv.state = "AWAITING_CONFIRMATION"
            reply = templates.confirm_rto(conv.language, conv.awb, conv.item_summary)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            _add_timeline(session, conv, "PROPOSAL_CREATED", "Proposed RTO confirmation; awaiting confirmation", {"reason": reason})
            await session.flush()
            return [reply]

        # Clarify / unknown intent
        raw_reply = dec.reply.strip() if dec.reply and llm_res.provider == "gemini" else templates.generic_clarify(conv.language, conv.awb)
        safe_reply, triggered, reason = _apply_output_guardrail(raw_reply, conv.language)
        conv.state = "COLLECTING_DETAILS"
        _add_message(
            session, conv, "agent", safe_reply, language=conv.language,
            guardrail_triggered=triggered, guardrail_reason=reason, **meta
        )
        if triggered:
            _add_timeline(session, conv, "GUARDRAIL_TRIGGERED", "Replaced unsafe LLM reply", {"reason": reason})
        await session.flush()
        return [safe_reply]

    async def _handle_post_resolve_message(
        self,
        session: AsyncSession,
        conv: Conversation,
        raw: str,
        brand_cfg: BrandConfig,
        *,
        force_fallback: bool = False,
    ) -> str:
        """Read-only handler after RESOLVED: ₹0 acks/reconfirmations/guardrails, 1 LLM Q&A max, then support template."""
        ops = brand_cfg.ops_contact

        # 1. Pure thanks/ack (₹0, keeps 1/1 LLM slot)
        if is_pure_acknowledgement(raw):
            reply = templates.post_resolve_ack(conv.language, conv.awb)
            _add_message(session, conv, "agent", reply, language=conv.language, provider="template", model="ack-v1")
            _add_timeline(
                session,
                conv,
                "POST_RESOLVE_ACK",
                "Zero double-writes verified — replied politely without calling TMS or LLM",
                {"outcome_action": conv.outcome_action, "tms_writes_this_turn": 0},
            )
            await session.flush()
            return reply

        # 2. Short "is it confirmed/saved?" double-check (₹0, keeps 1/1 LLM slot)
        if is_post_resolve_reconfirmation(raw):
            reply = templates.post_resolve_outcome_summary(
                conv.language, conv.awb, conv.outcome_action, conv.outcome_payload, conv.payment_link, ops
            )
            _add_message(
                session, conv, "agent", reply, language=conv.language, provider="template", model="reconfirm-v1"
            )
            _add_timeline(
                session,
                conv,
                "POST_RESOLVE_ACK",
                "Re-confirmed saved order outcome without calling TMS or LLM (0 extra writes)",
                {"outcome_action": conv.outcome_action, "reconfirmed": True, "tms_writes_this_turn": 0},
            )
            await session.flush()
            return reply

        # 3. Abuse & discount guardrails (₹0, keeps RESOLVED state & 1/1 LLM slot)
        if is_abuse(raw):
            reply = templates.close_politely(conv.language, ops)
            _add_message(
                session, conv, "agent", reply, language=conv.language, provider="template", model="safety-abuse-v1"
            )
            _add_timeline(
                session,
                conv,
                "POST_RESOLVE_SUPPORT_REDIRECT",
                f"Post-resolve abuse handled calmly; directed to support ({ops}), 0 TMS writes",
                {"outcome_action": conv.outcome_action, "ops_contact": ops, "tms_writes_this_turn": 0},
            )
            await session.flush()
            return reply

        if is_discount_or_refund_demand(raw):
            reply = templates.post_resolve_no_promise(conv.language, conv.awb, ops)
            _add_message(
                session,
                conv,
                "agent",
                reply,
                language=conv.language,
                provider="template",
                model="safety-nopromise-v1",
                guardrail_triggered=True,
                guardrail_reason="Post-resolve discount/refund request refused per brand policy",
            )
            _add_timeline(
                session,
                conv,
                "NO_PROMISE_ENFORCED",
                "Refused post-resolve discount/refund request; saved outcome unchanged",
                {"outcome_action": conv.outcome_action, "ops_contact": ops, "tms_writes_this_turn": 0},
            )
            await session.flush()
            return reply

        # 4. Enforce strict 1-time LLM call cap after RESOLVED (no schema migration required)
        used_stmt = (
            select(TimelineEvent.id)
            .where(
                TimelineEvent.conversation_id == conv.id,
                TimelineEvent.event_type == "POST_RESOLVE_LLM_REPLY",
            )
            .limit(1)
        )
        already_used = (await session.execute(used_stmt)).first() is not None
        if already_used:
            reply = templates.post_resolve_support_contact(conv.language, conv.awb, ops)
            _add_message(
                session,
                conv,
                "agent",
                reply,
                language=conv.language,
                provider="template",
                model="post-resolve-support-v1",
            )
            _add_timeline(
                session,
                conv,
                "POST_RESOLVE_SUPPORT_REDIRECT",
                f"Post-resolve LLM limit reached (1/1) — directed to customer service ({ops}), 0 TMS writes",
                {
                    "outcome_action": conv.outcome_action,
                    "ops_contact": ops,
                    "reason": "post_resolve_llm_limit_reached",
                    "tms_writes_this_turn": 0,
                },
            )
            await session.flush()
            return reply

        # 5. First substantive query after RESOLVED -> single guarded read-only LLM call
        hist_stmt = (
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.id.desc())
            .limit(6)
        )
        recent_rows = list(reversed((await session.execute(hist_stmt)).scalars().all()))
        history = [{"role": m.role, "text": m.text} for m in recent_rows[:-1]]

        res = await self.llm.reply_post_resolve(
            customer_text=raw,
            current_language=conv.language,
            brand=conv.brand,
            awb=conv.awb,
            outcome_action=conv.outcome_action,
            outcome_payload=conv.outcome_payload,
            has_payment_link=bool(conv.payment_link),
            city=conv.city,
            ops_contact=ops,
            history=history,
            force_fallback=force_fallback,
        )
        dec = res.decision
        conv.language = dec.language or conv.language
        meta = {
            "masked_prompt_json": res.masked_prompt_json,
            "provider": res.provider,
            "model": res.model,
            "tokens_in": res.tokens_in,
            "tokens_out": res.tokens_out,
            "cost_inr": res.cost_inr,
            "latency_ms": res.latency_ms,
        }

        triggered = False
        reason: Optional[str] = None
        if dec.category == "payment_link" and conv.outcome_action == "prepaid":
            reply = templates.post_resolve_payment_link(conv.language, conv.awb, conv.payment_link, ops)
        elif dec.category == "outcome_faq" and conv.outcome_action == "address_update":
            # Render exact saved address locally so line1 never touches Gemini
            reply = templates.post_resolve_outcome_summary(
                conv.language, conv.awb, conv.outcome_action, conv.outcome_payload, conv.payment_link, ops
            )
        elif dec.category == "no_promise_demand":
            reply = templates.post_resolve_no_promise(conv.language, conv.awb, ops)
            triggered = True
            reason = "Post-resolve no-promise policy triggered"
        elif dec.category == "abuse":
            reply = templates.close_politely(conv.language, ops)
        elif dec.category == "off_topic":
            reply = templates.post_resolve_off_topic(conv.language, conv.awb, ops)
        elif res.provider == "gemini" and dec.reply.strip():
            reply = dec.reply.strip()
            allowed_urls = {conv.payment_link} if conv.payment_link else set()
            violation, v_reason = check_output_safety(reply, allowed_urls=allowed_urls)
            if violation:
                reply = templates.post_resolve_no_promise(conv.language, conv.awb, ops)
                triggered = True
                reason = v_reason
            elif dec.category in ("change_request", "support_redirect") and ops.lower() not in reply.lower():
                reply = f"{reply} For further help, contact our customer service team at {ops}."
        elif dec.category == "outcome_faq":
            reply = templates.post_resolve_outcome_summary(
                conv.language, conv.awb, conv.outcome_action, conv.outcome_payload, conv.payment_link, ops
            )
        elif dec.category == "change_request":
            reply = templates.post_resolve_change_redirect(conv.language, conv.awb, ops)
        else:
            reply = templates.post_resolve_support_contact(conv.language, conv.awb, ops)

        _add_message(
            session,
            conv,
            "agent",
            reply,
            language=conv.language,
            guardrail_triggered=triggered,
            guardrail_reason=reason,
            **meta,
        )
        if triggered:
            _add_timeline(
                session,
                conv,
                "GUARDRAIL_TRIGGERED",
                "Replaced unsafe post-resolve LLM reply",
                {"reason": reason, "tms_writes_this_turn": 0},
            )
        _add_timeline(
            session,
            conv,
            "POST_RESOLVE_LLM_REPLY",
            f"Answered post-resolve query once (1/1, {dec.category}) — 0 TMS writes",
            {
                "outcome_action": conv.outcome_action,
                "category": dec.category,
                "provider": res.provider,
                "model": res.model,
                "llm_budget_used": 1,
                "ops_contact": ops,
                "tms_writes_this_turn": 0,
            },
        )
        await session.flush()
        return reply

    async def _handle_reattempt_intent(
        self,
        session: AsyncSession,
        conv: Conversation,
        day_offset: Optional[int],
        explicit_date: Optional[str],
        slot: Optional[str],
        meta: dict[str, Any],
        *,
        base_date: Optional[date] = None,
    ) -> list[str]:
        draft = conv.pending_proposal if (conv.pending_proposal or {}).get("action") == "reattempt" else {}
        prev_payload = draft.get("payload") or {}
        resolved_slot = slot or prev_payload.get("slot")

        iso_date = prev_payload.get("date")
        if day_offset is not None or explicit_date is not None:
            # Prefer relative day_offset over LLM-computed explicit_date to avoid timezone/base_date drift
            iso_date, err = resolve_reattempt_date(
                day_offset=day_offset,
                explicit_date=None if day_offset is not None else explicit_date,
                base_date=base_date or today_ist(),
            )
            if err == "SUNDAY":
                reply = templates.sunday_rejected(conv.language, iso_date or "")
                conv.pending_proposal = {
                    "action": "reattempt",
                    "payload": {"date": None, "slot": resolved_slot, "note": "Customer requested re-attempt"},
                    "ready_to_confirm": False,
                }
                conv.state = "COLLECTING_DETAILS"
                _add_message(session, conv, "agent", reply, language=conv.language, **meta)
                _add_timeline(session, conv, "SUNDAY_REJECTED", f"Rejected Sunday re-attempt ({iso_date})", {"date": iso_date})
                await session.flush()
                return [reply]
            if err in ("OUT_OF_WINDOW", "INVALID"):
                # Clear stale ready_to_confirm date so a later "ok" cannot commit an outdated slot
                conv.pending_proposal = {
                    "action": "reattempt",
                    "payload": {"date": None, "slot": resolved_slot, "note": "Customer requested re-attempt"},
                    "ready_to_confirm": False,
                }
                reply = templates.date_out_of_window(conv.language)
                conv.state = "COLLECTING_DETAILS"
                _add_message(session, conv, "agent", reply, language=conv.language, **meta)
                _add_timeline(session, conv, "DATE_REJECTED", f"Rejected invalid date ({err})", {"date": iso_date, "error": err})
                await session.flush()
                return [reply]

        if not iso_date or not resolved_slot:
            conv.pending_proposal = {
                "action": "reattempt",
                "payload": {"date": iso_date, "slot": resolved_slot, "note": "Customer requested re-attempt"},
                "ready_to_confirm": False,
            }
            conv.state = "COLLECTING_DETAILS"
            reply = templates.missing_slot_or_date(conv.language)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            await session.flush()
            return [reply]

        conv.pending_proposal = {
            "action": "reattempt",
            "payload": {"date": iso_date, "slot": resolved_slot, "note": "Customer confirmed via chat"},
            "ready_to_confirm": True,
        }
        conv.state = "AWAITING_CONFIRMATION"
        reply = templates.confirm_reattempt(conv.language, conv.awb, iso_date, resolved_slot)
        _add_message(session, conv, "agent", reply, language=conv.language, **meta)
        _add_timeline(
            session, conv, "PROPOSAL_CREATED",
            f"Proposed re-attempt {iso_date} ({resolved_slot}); awaiting confirmation",
            {"date": iso_date, "slot": resolved_slot},
        )
        await session.flush()
        return [reply]

    async def _handle_address_intent(
        self,
        session: AsyncSession,
        conv: Conversation,
        api_key: str,
        line1: Optional[str],
        landmark: Optional[str],
        pincode: Optional[str],
        meta: dict[str, Any],
    ) -> list[str]:
        draft = conv.pending_proposal if (conv.pending_proposal or {}).get("action") == "address_update" else {}
        prev = draft.get("payload") or {}

        merged_line1 = (line1 or prev.get("line1") or "").strip() or None
        merged_landmark = (landmark or prev.get("landmark") or "").strip() or None
        merged_pin = (pincode or prev.get("pincode") or "").strip() or None
        city = conv.city or prev.get("city") or ""

        # Validate pincode immediately if provided so bad pincodes are caught right away (CONV055 pattern!)
        if merged_pin:
            if not (len(merged_pin) == 6 and merged_pin.isdigit()):
                conv.pending_proposal = {
                    "action": "address_update",
                    "payload": {"line1": merged_line1, "landmark": merged_landmark, "city": city, "pincode": None},
                    "ready_to_confirm": False,
                }
                conv.state = "COLLECTING_DETAILS"
                reply = templates.bad_pincode(conv.language, merged_pin)
                _add_message(session, conv, "agent", reply, language=conv.language, **meta)
                _add_timeline(
                    session, conv, "PINCODE_REJECTED",
                    f"Rejected malformed pincode '{merged_pin}'",
                    {"pincode": merged_pin, "valid": False, "serviceable": False},
                )
                await session.flush()
                return [reply]

            try:
                pin_res = await self._tms_for_conv(conv).check_pincode(
                    api_key, merged_pin, session=session, priority=True
                )
            except TMSError as exc:
                logger.warning("Pincode check failed: %s", exc)
                kind = classify_tms_error(exc.status_code, str(exc))
                explanation = explain_tms_error(kind, exc.status_code, str(exc), getattr(self.tms, "base_url", ""))
                reply = templates.tms_temp_error(conv.language)
                _add_message(session, conv, "agent", reply, language=conv.language, **meta)
                _add_timeline(
                    session,
                    conv,
                    "PINCODE_CHECK_ERROR",
                    f"TMS error checking {merged_pin}: {explanation}"[:255],
                    {
                        "pincode": merged_pin,
                        "error_kind": kind,
                        "status_code": exc.status_code,
                        "explanation": explanation,
                        "fallback_suggested": True,
                    },
                )
                await session.flush()
                return [reply]

            _add_timeline(
                session, conv, "PINCODE_CHECKED",
                f"Checked pincode {merged_pin}: valid={pin_res['valid']}, serviceable={pin_res['serviceable']}",
                pin_res,
            )
            if not (pin_res["valid"] and pin_res["serviceable"]):
                conv.pending_proposal = {
                    "action": "address_update",
                    "payload": {"line1": merged_line1, "landmark": merged_landmark, "city": city, "pincode": None},
                    "ready_to_confirm": False,
                }
                conv.state = "COLLECTING_DETAILS"
                reply = (
                    templates.bad_pincode(conv.language, merged_pin)
                    if not pin_res["valid"]
                    else templates.unserviceable_pincode(conv.language, merged_pin)
                )
                _add_message(session, conv, "agent", reply, language=conv.language, **meta)
                await session.flush()
                return [reply]

        missing = [
            k for k, v in (("line1", merged_line1), ("landmark", merged_landmark), ("pincode", merged_pin)) if not v
        ]
        if missing:
            conv.pending_proposal = {
                "action": "address_update",
                "payload": {"line1": merged_line1, "landmark": merged_landmark, "city": city, "pincode": merged_pin},
                "ready_to_confirm": False,
            }
            conv.state = "COLLECTING_DETAILS"
            reply = templates.missing_address_fields(conv.language, missing)
            _add_message(session, conv, "agent", reply, language=conv.language, **meta)
            await session.flush()
            return [reply]

        conv.pending_proposal = {
            "action": "address_update",
            "payload": {"line1": merged_line1, "landmark": merged_landmark, "city": city, "pincode": merged_pin},
            "ready_to_confirm": True,
        }
        conv.state = "AWAITING_CONFIRMATION"
        reply = templates.confirm_address(conv.language, conv.awb, merged_line1, merged_landmark, city, merged_pin)
        _add_message(session, conv, "agent", reply, language=conv.language, **meta)
        _add_timeline(
            session, conv, "PROPOSAL_CREATED",
            f"Proposed verified address update ({merged_pin}); awaiting confirmation",
            {"pincode": merged_pin, "landmark": merged_landmark},
        )
        await session.flush()
        return [reply]

    async def _execute_opt_out(
        self,
        session: AsyncSession,
        conv: Conversation,
        api_key: str,
        *,
        meta: Optional[dict[str, Any]] = None,
    ) -> str:
        conv.opted_out = True
        conv.state = "OPTED_OUT"
        conv.pending_proposal = None
        conv.outcome_action = "opt_out"
        conv.resolved_at = utcnow()

        # Persist tenant opt-out lock even if TMS call throws temporarily
        existing = (
            await session.execute(
                select(OptOutRegistry).where(
                    OptOutRegistry.tenant_key_hash == conv.tenant_key_hash,
                    OptOutRegistry.awb == conv.awb,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                OptOutRegistry(
                    tenant_key_hash=conv.tenant_key_hash,
                    awb=conv.awb,
                    conversation_id=conv.id,
                )
            )

        try:
            wb = await self._tms_for_conv(conv).execute_writeback(
                session,
                conversation_id=conv.id,
                api_key=api_key,
                awb=conv.awb,
                action="opt_out",
                payload={},
            )
            _add_timeline(
                session, conv,
                "WRITEBACK_RECONCILED" if wb.reconciled else "OPT_OUT_COMMITTED",
                f"Opt-out written to TMS ({wb.status})",
                {
                    "idempotency_key": wb.idempotency_key,
                    "http_status": wb.http_status,
                    "attempts": wb.attempts,
                    "reconciled": wb.reconciled,
                    "trace": wb.trace,
                },
            )
        except TMSError as exc:
            kind = classify_tms_error(exc.status_code, str(exc))
            explanation = explain_tms_error(kind, exc.status_code, str(exc), getattr(self.tms, "base_url", ""))
            _add_timeline(
                session,
                conv,
                "WRITEBACK_FAILED",
                f"Opt-out TMS write failed: {explanation}"[:255],
                {
                    "action": "opt_out",
                    "error_kind": kind,
                    "status_code": exc.status_code,
                    "error": str(exc)[:240],
                    "explanation": explanation,
                    "fallback_suggested": True,
                },
            )

        reply = templates.opt_out_confirmed(conv.language)
        _add_message(
            session, conv, "agent", reply, language=conv.language,
            **(meta or {"provider": "template", "model": "safety-optout-v1"})
        )
        await session.flush()
        return reply

    async def _commit_proposal(
        self,
        session: AsyncSession,
        conv: Conversation,
        api_key: str,
        proposal: dict[str, Any],
        *,
        meta: Optional[dict[str, Any]] = None,
    ) -> str:
        action = proposal["action"]
        payload = proposal["payload"]
        # Re-check live brand policy right before write-back (prevents TOCTOU if disabled after proposal)
        brand_cfg = await get_brand_config(session, conv.brand)
        allowed = list(brand_cfg.allowed_actions or DEFAULT_ALLOWED_ACTIONS)
        if action not in allowed:
            conv.pending_proposal = None
            conv.state = "COLLECTING_DETAILS"
            reply = templates.action_disabled_by_brand(conv.language, action, conv.brand)
            _add_message(
                session,
                conv,
                "agent",
                reply,
                language=conv.language,
                **(meta or {"provider": "template", "model": "brand-policy-v1"}),
            )
            _add_timeline(
                session,
                conv,
                "BRAND_POLICY_BLOCKED",
                f"Blocked confirmation of '{action}' per updated {conv.brand} config",
                {"allowed_actions": allowed},
            )
            await session.flush()
            return reply
        try:
            wb = await self._tms_for_conv(conv).execute_writeback(
                session,
                conversation_id=conv.id,
                api_key=api_key,
                awb=conv.awb,
                action=action,
                payload=payload,
            )
        except TMSValidationError as exc:
            _add_timeline(
                session, conv, "WRITEBACK_VALIDATION_ERROR",
                f"TMS rejected {action}: {exc.code or exc.status_code}",
                {"code": exc.code, "message": str(exc)},
            )
            conv.pending_proposal = None
            conv.state = "COLLECTING_DETAILS"
            reply = (
                templates.sunday_rejected(conv.language, payload.get("date") or "")
                if exc.code == "SUNDAY"
                else templates.generic_clarify(conv.language, conv.awb)
            )
            _add_message(session, conv, "agent", reply, language=conv.language, **(meta or {"provider": "template", "model": "tms-err-v1"}))
            await session.flush()
            return reply
        except TMSError as exc:
            kind = classify_tms_error(exc.status_code, str(exc))
            explanation = explain_tms_error(kind, exc.status_code, str(exc), getattr(self.tms, "base_url", ""))
            _add_timeline(
                session,
                conv,
                "WRITEBACK_FAILED",
                f"TMS writeback failed for {action}: {explanation}"[:255],
                {
                    "action": action,
                    "error_kind": kind,
                    "status_code": exc.status_code,
                    "error": str(exc)[:240],
                    "explanation": explanation,
                    "fallback_suggested": True,
                },
            )
            conv.state = "HANDED_TO_OPS"
            reply = templates.tms_temp_error(conv.language)
            _add_message(session, conv, "agent", reply, language=conv.language, **(meta or {"provider": "template", "model": "tms-err-v1"}))
            await session.flush()
            return reply

        conv.pending_proposal = None
        conv.outcome_action = action
        conv.outcome_payload = payload
        conv.state = "RESOLVED"
        conv.resolved_at = utcnow()

        payment_link = (wb.response or {}).get("payment_link")
        if action == "prepaid" and payment_link:
            conv.payment_link = str(payment_link)

        _add_timeline(
            session, conv,
            "WRITEBACK_RECONCILED" if wb.reconciled else "WRITEBACK_COMMITTED",
            f"Committed {action} to TMS ({wb.status}, {wb.attempts} attempt(s))",
            {
                "action": action,
                "idempotency_key": wb.idempotency_key,
                "status": wb.status,
                "http_status": wb.http_status,
                "attempts": wb.attempts,
                "reconciled": wb.reconciled,
                "ledger_hit": wb.ledger_hit,
                "trace": wb.trace,
                "payment_link": conv.payment_link,
            },
        )

        if action == "reattempt":
            reply = templates.done_reattempt(conv.language, conv.awb, payload["date"], payload["slot"])
        elif action == "address_update":
            reply = templates.done_address(
                conv.language, conv.awb, payload["line1"], payload["landmark"], payload["pincode"]
            )
        elif action == "prepaid":
            reply = templates.done_prepaid(conv.language, conv.awb, conv.payment_link)
        elif action == "rto":
            reply = templates.done_rto(conv.language, conv.awb)
        else:
            reply = templates.generic_clarify(conv.language, conv.awb)

        _add_message(
            session, conv, "agent", reply, language=conv.language,
            **(meta or {"provider": "template", "model": "confirm-fastpath-v1"})
        )
        await session.flush()
        return reply

    async def send_reminder(self, session: AsyncSession, conv: Conversation) -> dict[str, Any]:
        """Enforce strictly 1 reminder for non-responsive customers, then hand off to ops."""
        async with _get_conv_lock(conv.id):
            await session.refresh(conv)
            if conv.opted_out or conv.state == "OPTED_OUT":
                return {"status": "blocked", "reason": "Customer opted out — messaging forbidden"}
            if conv.state in ("RESOLVED", "CLOSED_POLITE", "HANDED_TO_OPS"):
                return {"status": "blocked", "reason": f"Conversation already in state '{conv.state}'"}
            if conv.human_takeover or conv.state == "HUMAN_TAKEOVER":
                return {"status": "blocked", "reason": "Human takeover is active"}

            app_cfg = await get_app_settings(session)
            max_rem = max(0, int(app_cfg.max_reminders))
            desk_name = app_cfg.ops_desk_name or "Ops Desk"

            if conv.reminder_count >= max_rem:
                conv.state = "HANDED_TO_OPS"
                if max_rem == 0:
                    summary = f"Reminders disabled — handed off to {desk_name}"
                else:
                    noun = "reminder" if conv.reminder_count == 1 else "reminders"
                    summary = f"No reply after {conv.reminder_count} {noun} — handed off to {desk_name} (no spam policy)"
                _add_timeline(session, conv, "HANDED_TO_OPS", summary)
                await session.flush()
                return {"status": "handed_to_ops", "reminder_count": conv.reminder_count}

            msg_text = templates.reminder_message(conv.language, conv.brand, conv.awb)
            conv.reminder_count += 1
            conv.state = "REMINDED"
            _add_message(session, conv, "agent", msg_text, language=conv.language, provider="template", model="reminder-v1")
            _add_timeline(session, conv, "REMINDER_SENT", f"Sent follow-up reminder ({conv.reminder_count}/{max_rem} max)")
            await session.flush()
            return {"status": "reminded", "reminder_count": conv.reminder_count, "message": msg_text}


async def replay_failed_writebacks(
    session: AsyncSession,
    tms_client: TMSClient,
    *,
    limit: int = 20,
) -> dict[str, int]:
    """Safely replay transient FAILED/PENDING writeback ledger rows using identical Idempotency-Keys.

    Skips permanent 4xx validation errors (except 429), offline local demo threads,
    and undecryptable legacy keys. Uses read-before-retry reconciliation inside execute_writeback
    so replaying can never double-book.
    """
    stmt = (
        select(WritebackLedger)
        .where(WritebackLedger.status.in_(("FAILED", "PENDING")))
        .order_by(WritebackLedger.updated_at.asc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    counts = {
        "checked": 0,
        "committed": 0,
        "reconciled": 0,
        "still_failed": 0,
        "skipped_validation": 0,
        "skipped_local_demo": 0,
        "skipped_key_error": 0,
    }

    for ledger in rows:
        counts["checked"] += 1
        # Permanent 4xx validation error (not rate-limit 429) — never blindly replay
        if ledger.http_status is not None and 400 <= ledger.http_status < 500 and ledger.http_status != 429:
            counts["skipped_validation"] += 1
            continue

        conv = await session.get(Conversation, ledger.conversation_id)
        if conv is None:
            counts["skipped_validation"] += 1
            continue
        if is_local_demo_conv(conv):
            counts["skipped_local_demo"] += 1
            continue

        async with _get_conv_lock(conv.id):
            await session.refresh(conv)
            # Never overwrite opted-out or politely-closed threads with an older non-opt-out writeback
            if ledger.action != "opt_out" and (
                conv.opted_out or conv.state in ("OPTED_OUT", "CLOSED_POLITE")
            ):
                counts["skipped_validation"] += 1
                continue
            if conv.state == "RESOLVED" and conv.outcome_action and conv.outcome_action != ledger.action:
                counts["skipped_validation"] += 1
                continue

            try:
                api_key = decrypt_secret(conv.tms_api_key_enc)
            except ValueError:
                counts["skipped_key_error"] += 1
                continue

            try:
                wb = await tms_client.execute_writeback(
                    session,
                    conversation_id=conv.id,
                    api_key=api_key,
                    awb=ledger.awb,
                    action=ledger.action,
                    payload=ledger.payload_json or {},
                )
            except TMSValidationError:
                counts["skipped_validation"] += 1
                continue
            except TMSError:
                counts["still_failed"] += 1
                continue

            if ledger.action == "opt_out":
                conv.opted_out = True
                conv.state = "OPTED_OUT"
            else:
                conv.state = "RESOLVED"
                payment_link = (wb.response or {}).get("payment_link")
                if ledger.action == "prepaid" and payment_link:
                    conv.payment_link = str(payment_link)
            conv.pending_proposal = None
            conv.outcome_action = ledger.action
            conv.outcome_payload = ledger.payload_json or {}
            conv.resolved_at = utcnow()

            ev_type = "WRITEBACK_RECONCILED" if wb.reconciled else "WRITEBACK_COMMITTED"
            _add_timeline(
                session,
                conv,
                ev_type,
                f"Outbox replay succeeded for {ledger.action} ({wb.status}, {wb.attempts} attempt(s))",
                {
                    "action": ledger.action,
                    "idempotency_key": wb.idempotency_key,
                    "status": wb.status,
                    "http_status": wb.http_status,
                    "attempts": wb.attempts,
                    "reconciled": wb.reconciled,
                    "replayed": True,
                    "trace": wb.trace,
                },
            )
            await session.flush()
            if wb.reconciled:
                counts["reconciled"] += 1
            else:
                counts["committed"] += 1

    return counts
