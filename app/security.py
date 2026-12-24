import base64
import hashlib
import json
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


def hash_tenant_key(api_key: str) -> str:
    """Stable SHA-256 hash used to key multi-tenant lookups without exposing raw keys."""
    return hashlib.sha256(api_key.strip().encode("utf-8")).hexdigest()


def mask_api_key(api_key: str) -> str:
    """Safe display form for logs/UI."""
    k = api_key.strip()
    if len(k) <= 8:
        return "***"
    return f"{k[:4]}...{k[-4:]}"


def mask_phone(phone: str | None) -> str:
    """Mask phone numbers so raw digits never land in DB, logs, or LLM prompts."""
    if not phone:
        return "**********"
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    if len(digits) < 4:
        return "**********"
    return f"{'*' * (len(digits) - 2)}{digits[-2:]}"


def make_idempotency_key(conversation_id: str, action: str, payload: dict[str, Any]) -> str:
    """Deterministic idempotency key for a specific action + canonical payload."""
    canonical = json.dumps(
        {"conversation_id": conversation_id, "action": action, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"ndr-{action}-{digest}"


@lru_cache(maxsize=4)
def _fernet_for_secret(secret: str) -> Fernet:
    try:
        return Fernet(secret.encode("utf-8"))
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
        return Fernet(derived)


def encrypt_secret(plain: str) -> str:
    secret = get_settings().key_encryption_secret
    return _fernet_for_secret(secret).encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    secret = get_settings().key_encryption_secret
    try:
        return _fernet_for_secret(secret).decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored TMS API key (check KEY_ENCRYPTION_SECRET)") from exc
