import re
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

_AWB_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAFE_CONTACT_RE = re.compile(r"^[A-Za-z0-9@._+\-() ]+$")
_FORBIDDEN_CONTACT_RE = re.compile(r"(?::\/\/|\bwww\.|\bhttps?:|\bjavascript:|\bmailto:)", re.IGNORECASE)
_SAFE_DESK_RE = re.compile(r"^[A-Za-z0-9 .&()\-_/]+$")


def validate_safe_contact(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    s = re.sub(r" +", " ", v.strip())
    if not s or any(ch in s for ch in ("\n", "\r", "\t")) or _FORBIDDEN_CONTACT_RE.search(s) or not _SAFE_CONTACT_RE.match(s):
        raise ValueError("Contact must be a valid email, phone number (spaces/()/+/- allowed), or handle — no URLs")
    return s


def validate_safe_desk_name(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    s = re.sub(r" +", " ", v.strip())
    if len(s) < 2 or _FORBIDDEN_CONTACT_RE.search(s) or not _SAFE_DESK_RE.match(s):
        raise ValueError("Ops desk name must be 2–80 plain characters (no URLs or HTML)")
    return s

# --- Exact Eval Hook Contracts (from contest brief) ---


class EvalCreateConversationRequest(BaseModel):
    awb: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    tms_api_key: str = Field(..., min_length=1, max_length=256)


class EvalMessageItem(BaseModel):
    text: str


class EvalCreateConversationResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessageItem]


class EvalSendMessageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class EvalSendMessageResponse(BaseModel):
    messages: list[EvalMessageItem]


# --- Agent Structured LLM Output Schema ---


IntentType = Literal[
    "reattempt",
    "address_update",
    "prepaid",
    "rto",
    "confirm",
    "reject_proposal",
    "opt_out",
    "abuse",
    "no_promise_demand",
    "off_topic",
    "clarify",
]


class ExtractedSlots(BaseModel):
    day_offset: Optional[int] = Field(default=None, ge=0, le=7)
    date: Optional[str] = None  # YYYY-MM-DD if explicitly stated
    slot: Optional[Literal["morning", "afternoon", "evening"]] = None
    line1: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    rto_reason: Optional[str] = None


class LLMDecision(BaseModel):
    language: Literal["en", "hinglish", "hi", "ta"] = "en"
    intent: IntentType = "clarify"
    slots: ExtractedSlots = Field(default_factory=ExtractedSlots)
    reply: str = ""
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


PostResolveCategory = Literal[
    "outcome_faq",
    "change_request",
    "payment_link",
    "off_topic",
    "support_redirect",
    "no_promise_demand",
    "abuse",
]


class PostResolveLLMReply(BaseModel):
    language: Literal["en", "hinglish", "hi", "ta"] = "en"
    category: PostResolveCategory = "support_redirect"
    reply: str = ""


# --- Ops Console & Brand Config Schemas ---


class AppSettingsUpdate(BaseModel):
    default_ops_contact: Optional[str] = Field(default=None, min_length=3, max_length=120)
    default_tone: Optional[Literal["warm", "concise", "formal"]] = None
    default_language: Optional[Literal["en", "hinglish", "hi", "ta"]] = None
    default_allowed_actions: Optional[list[Literal["reattempt", "address_update", "prepaid", "rto"]]] = None
    reminder_after_seconds: Optional[int] = Field(default=None, ge=0, le=604800)
    max_reminders: Optional[int] = Field(default=None, ge=0, le=5)
    ops_desk_name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    propagate_default_contact: bool = True

    @field_validator("default_ops_contact")
    @classmethod
    def _validate_default_ops_contact(cls, v: Optional[str]) -> Optional[str]:
        return validate_safe_contact(v)

    @field_validator("ops_desk_name")
    @classmethod
    def _validate_ops_desk_name(cls, v: Optional[str]) -> Optional[str]:
        return validate_safe_desk_name(v)


class BrandConfigUpdate(BaseModel):
    tone: Optional[Literal["warm", "concise", "formal"]] = None
    allowed_actions: Optional[list[Literal["reattempt", "address_update", "prepaid", "rto"]]] = None
    default_language: Optional[Literal["en", "hinglish", "hi", "ta"]] = None
    ops_contact: Optional[str] = Field(default=None, min_length=3, max_length=120)

    @field_validator("ops_contact")
    @classmethod
    def _validate_ops_contact(cls, v: Optional[str]) -> Optional[str]:
        return validate_safe_contact(v)


class OpsMessageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class TakeoverRequest(BaseModel):
    enabled: bool = True


class SyncRequest(BaseModel):
    tms_api_key: Optional[str] = None
    max_pages: int = Field(default=1, ge=1, le=40)
    per_page: int = Field(default=20, ge=1, le=50)
    create_conversations: bool = True


class SimulateNdrRequest(BaseModel):
    tms_api_key: Optional[str] = None
    reason_code: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ] = "CUSTOMER_NOT_REACHABLE"
    language: Optional[Literal["en", "hi", "ta"]] = None
    customer_name: str = Field(default="Demo Customer", min_length=1, max_length=120)
    local_demo: bool = False


class MessageOut(BaseModel):
    id: int
    role: str
    text: str
    language: Optional[str] = None
    masked_prompt_json: Optional[dict[str, Any]] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_inr: float = 0.0
    latency_ms: Optional[int] = None
    guardrail_triggered: bool = False
    guardrail_reason: Optional[str] = None
    created_at: datetime


class TimelineEventOut(BaseModel):
    id: int
    awb: str
    event_type: str
    summary: str
    details_json: Optional[dict[str, Any]] = None
    created_at: datetime


class ConversationSummaryOut(BaseModel):
    id: str
    awb: str
    brand: str
    reason_code: str
    courier_remark: Optional[str] = None
    attempt_no: int
    cod_amount: int
    item_summary: str
    customer_name: str
    customer_phone_masked: str
    city: str
    original_pincode: str
    language: str
    state: str
    outcome_action: Optional[str] = None
    opted_out: bool
    reminder_count: int
    human_takeover: bool
    is_eval: bool
    is_local_demo: bool = False
    total_cost_inr: float
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime] = None


class WritebackEntryOut(BaseModel):
    idempotency_key: str
    action: str
    payload_json: dict[str, Any]
    status: str
    http_status: Optional[int] = None
    attempts: int
    reconciled: bool
    last_error: Optional[str] = None
    updated_at: datetime


class ConversationListOut(BaseModel):
    items: list[ConversationSummaryOut]
    count: int


class ConversationDetailOut(ConversationSummaryOut):
    pending_proposal: Optional[dict[str, Any]] = None
    outcome_payload: Optional[dict[str, Any]] = None
    payment_link: Optional[str] = None
    total_tokens_in: int
    total_tokens_out: int
    messages: list[MessageOut]
    timeline_events: list[TimelineEventOut]
    writeback_ledger: list[WritebackEntryOut]
