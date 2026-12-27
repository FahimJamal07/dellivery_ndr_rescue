from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_key_hash: Mapped[str] = mapped_column(String(64), index=True)
    # Encrypted per-tenant TMS API key (never returned in API responses or logs)
    tms_api_key_enc: Mapped[str] = mapped_column(Text)

    awb: Mapped[str] = mapped_column(String(64), index=True)
    ndr_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    brand: Mapped[str] = mapped_column(String(120), index=True)
    reason_code: Mapped[str] = mapped_column(String(64), index=True)
    courier_remark: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1)
    cod_amount: Mapped[int] = mapped_column(Integer, default=0)
    item_summary: Mapped[str] = mapped_column(String(255), default="your order")

    customer_name: Mapped[str] = mapped_column(String(120), default="Customer")
    # Only masked phone stored (M6 safety: zero raw phone persisted or logged)
    customer_phone_masked: Mapped[str] = mapped_column(String(32), default="**********")
    city: Mapped[str] = mapped_column(String(100), default="")
    original_pincode: Mapped[str] = mapped_column(String(12), default="")

    language: Mapped[str] = mapped_column(String(16), default="en", index=True)
    state: Mapped[str] = mapped_column(String(40), default="AWAITING_REPLY", index=True)

    # Pending action awaiting customer confirmation turn
    pending_proposal: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    # Final committed outcome
    outcome_action: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    outcome_payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    payment_link: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_count: Mapped[int] = mapped_column(Integer, default=0)
    human_takeover: Mapped[bool] = mapped_column(Boolean, default=False)
    is_eval: Mapped[bool] = mapped_column(Boolean, default=False)

    # Unit economics (G1)
    total_tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    total_cost_inr: Mapped[float] = mapped_column(Float, default=0.0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_customer_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_agent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.id"
    )
    timeline_events: Mapped[list["TimelineEvent"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="TimelineEvent.id"
    )

    __table_args__ = (
        Index("ix_conv_tenant_awb", "tenant_key_hash", "awb"),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(24))  # customer | agent | human_ops | system
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # X-ray metadata for Ops Console inspector
    masked_prompt_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    provider: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_inr: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    guardrail_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    awb: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    summary: Mapped[str] = mapped_column(String(255))
    details_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped["Conversation"] = relationship(back_populates="timeline_events")


class WritebackLedger(Base):
    __tablename__ = "writeback_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    awb: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(40))
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON)

    # PENDING | COMMITTED | RECONCILED | FAILED
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False)
    response_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AppSettings(Base):
    __tablename__ = "app_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    default_ops_contact: Mapped[str] = mapped_column(String(120), default="support@dellivery.example")
    default_tone: Mapped[str] = mapped_column(String(40), default="warm")  # warm | concise | formal
    default_language: Mapped[str] = mapped_column(String(16), default="en")
    default_allowed_actions: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["reattempt", "address_update", "prepaid", "rto"]
    )
    reminder_after_seconds: Mapped[int] = mapped_column(Integer, default=7200)
    max_reminders: Mapped[int] = mapped_column(Integer, default=1)
    ops_desk_name: Mapped[str] = mapped_column(String(80), default="Gurugram NDR Desk")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class BrandConfig(Base):
    __tablename__ = "brand_configs"

    brand: Mapped[str] = mapped_column(String(120), primary_key=True)
    tone: Mapped[str] = mapped_column(String(40), default="warm")  # warm | concise | formal
    allowed_actions: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["reattempt", "address_update", "prepaid", "rto"]
    )
    default_language: Mapped[str] = mapped_column(String(16), default="en")
    ops_contact: Mapped[str] = mapped_column(String(120), default="support@dellivery.example")
    allow_discounts: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class OptOutRegistry(Base):
    __tablename__ = "opt_outs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_key_hash: Mapped[str] = mapped_column(String(64), index=True)
    awb: Mapped[str] = mapped_column(String(64), index=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    opted_out_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("tenant_key_hash", "awb", name="uq_optout_tenant_awb"),
    )


class PincodeCache(Base):
    __tablename__ = "pincode_cache"

    pincode: Mapped[str] = mapped_column(String(16), primary_key=True)
    valid: Mapped[bool] = mapped_column(Boolean, default=False)
    serviceable: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
