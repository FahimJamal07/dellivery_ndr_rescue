import asyncio
import logging
import random
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import PincodeCache, WritebackLedger, utcnow
from app.safety import redact_secrets
from app.security import hash_tenant_key, make_idempotency_key

logger = logging.getLogger(__name__)

_AWB_PATH_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_awb(awb: str) -> str:
    val = str(awb or "").strip()
    if not _AWB_PATH_RE.match(val):
        raise ValueError("Invalid AWB format")
    return val


class TMSError(Exception):
    """Transient or unrecovered TMS error."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class TMSValidationError(TMSError):
    """Non-retryable 4xx validation error returned by the TMS."""

    def __init__(self, message: str, status_code: int, code: Optional[str] = None):
        super().__init__(message, status_code=status_code)
        self.code = code


@dataclass
class ReliabilityMetrics:
    total_requests: int = 0
    retries: int = 0
    rate_limit_hits: int = 0
    server_errors: int = 0
    dropped_responses: int = 0
    reconciliations: int = 0
    ledger_hits: int = 0
    double_bookings_prevented: int = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "total_requests": self.total_requests,
            "retries": self.retries,
            "rate_limit_hits": self.rate_limit_hits,
            "server_errors": self.server_errors,
            "dropped_responses": self.dropped_responses,
            "reconciliations": self.reconciliations,
            "ledger_hits": self.ledger_hits,
            "double_bookings_prevented": self.double_bookings_prevented,
        }


@dataclass
class WritebackResult:
    action: str
    idempotency_key: str
    status: str  # COMMITTED | RECONCILED
    reconciled: bool
    http_status: Optional[int]
    attempts: int
    response: dict[str, Any]
    ledger_hit: bool = False
    trace: list[str] = field(default_factory=list)


class TenantRateLimiter:
    """Sliding-window per-tenant-key rate limiter enforcing TMS RPM caps.

    Interactive/eval calls (priority=True) may use the full window quota;
    background polling calls (priority=False) reserve headroom so they never
    starve live customer replies or eval hooks.
    """

    def __init__(self, rpm_limit: int = 30, window_seconds: float = 60.0, reserved_for_interactive: int = 5):
        self.rpm_limit = max(1, rpm_limit)
        self.window_seconds = window_seconds
        self.reserved_for_interactive = min(reserved_for_interactive, max(0, rpm_limit - 1))
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def acquire(self, tenant_hash: str, priority: bool = True) -> None:
        lock = self._locks[tenant_hash]
        effective_limit = self.rpm_limit if priority else max(1, self.rpm_limit - self.reserved_for_interactive)
        while True:
            async with lock:
                now = time.monotonic()
                bucket = self._buckets[tenant_hash]
                cutoff = now - self.window_seconds
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if len(bucket) < effective_limit:
                    bucket.append(now)
                    return
                wait_for = max(0.05, (bucket[0] + self.window_seconds) - now)
            await asyncio.sleep(min(wait_for, 2.0))


def _matches_expected_state(action: str, payload: dict[str, Any], shipment: dict[str, Any]) -> bool:
    """Check GET /v1/shipments/{awb} snapshot to detect if a timed-out write actually landed."""
    status = str(shipment.get("status") or "").upper()
    if action == "reattempt":
        nxt = shipment.get("next_attempt") or {}
        return (
            status == "REATTEMPT_SCHEDULED"
            and nxt.get("date") == payload.get("date")
            and nxt.get("slot") == payload.get("slot")
        )
    if action == "address_update":
        addr = shipment.get("address") or {}
        line1_ok = str(addr.get("line1") or "").strip().lower() == str(payload.get("line1") or "").strip().lower()
        pin_ok = str(addr.get("pincode") or "").strip() == str(payload.get("pincode") or "").strip()
        expected_landmark = str(payload.get("landmark") or "").strip().lower()
        actual_landmark = str(addr.get("landmark") or "").strip().lower()
        landmark_ok = (not expected_landmark) or (actual_landmark == expected_landmark)
        return line1_ok and pin_ok and landmark_ok
    if action == "prepaid":
        pm = str(shipment.get("payment_mode") or "").upper()
        return pm in ("PREPAID_PENDING", "PREPAID")
    if action == "rto":
        return status == "RTO_CONFIRMED"
    if action == "opt_out":
        return bool(shipment.get("opted_out")) is True
    return False


_ACTION_ENDPOINTS = {
    "reattempt": "/v1/shipments/{awb}/reattempt",
    "address_update": "/v1/shipments/{awb}/address",
    "prepaid": "/v1/shipments/{awb}/payment-mode",
    "rto": "/v1/shipments/{awb}/rto",
    "opt_out": "/v1/shipments/{awb}/opt-out",
}


def _parse_tms_error(resp: httpx.Response) -> tuple[Optional[str], str]:
    code = None
    msg = resp.text[:240]
    try:
        err_json = resp.json()
        if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
            code = err_json["error"].get("code")
            msg = err_json["error"].get("message") or msg
    except ValueError:
        pass
    return code, msg


def classify_tms_error(status_code: Optional[int], message: str = "") -> str:
    if status_code in (401, 403):
        return "auth_error"
    if status_code == 429:
        return "rate_limited"
    if status_code is not None and status_code >= 500:
        return "server_error"
    if status_code is not None and status_code >= 400:
        return "validation_error"
    low = (message or "").lower()
    if any(tok in low for tok in ("timeout", "timed out", "connect", "network", "dns", "unreachable", "name or service")):
        return "unreachable"
    return "unreachable"


def explain_tms_error(
    kind: str,
    status_code: Optional[int] = None,
    detail: str = "",
    base_url: str = "",
) -> str:
    """Return a clear, safe, user-facing explanation for a TMS connection or writeback error."""
    clean_detail = (detail or "").strip()[:180]
    host_part = f" ({base_url})" if base_url else ""
    if kind == "no_key":
        return "No TMS API key is configured. Set DEFAULT_TMS_API_KEY on the server, paste a sandbox key in Connection settings, or use Offline Mode."
    if kind == "auth_error":
        extra = f" Details: {clean_detail}" if clean_detail else ""
        return f"TMS rejected the API key (HTTP {status_code or 401}). Check that your sandbox key is valid and active.{extra}"
    if kind == "rate_limited":
        return f"TMS rate limit hit (HTTP 429 — 30 RPM cap per key). Retries paused temporarily; wait a few seconds or switch to Offline Mode."
    if kind == "server_error":
        extra = f" ({clean_detail})" if clean_detail else ""
        return f"TMS server returned HTTP {status_code or 500}{extra}. The upstream TMS server is experiencing errors; retry shortly or continue in Offline Mode."
    if kind == "validation_error":
        extra = f": {clean_detail}" if clean_detail else ""
        return f"TMS rejected this request (HTTP {status_code or 400}){extra}"
    if kind == "unreachable":
        extra = f" [{clean_detail}]" if clean_detail else ""
        return f"Could not reach TMS server{host_part}{extra}. Check network connectivity or TMS_BASE_URL, or continue in Offline Mode."
    return clean_detail or "Unexpected TMS error occurred."


class TMSClient:
    """Resilient, multi-tenant, rate-limited client for the Dellivery TMS API."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        rpm_limit: Optional[int] = None,
        max_retries: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        pincode_cache_ttl_seconds: Optional[int] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        backoff_base: float = 0.25,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.max_retries = settings.tms_max_retries if max_retries is None else max_retries
        self.timeout_seconds = settings.tms_timeout_seconds if timeout_seconds is None else timeout_seconds
        self.pincode_cache_ttl = (
            settings.tms_pincode_cache_ttl_seconds
            if pincode_cache_ttl_seconds is None
            else pincode_cache_ttl_seconds
        )
        self.backoff_base = backoff_base
        self.limiter = TenantRateLimiter(rpm_limit=settings.tms_rpm_limit if rpm_limit is None else rpm_limit)
        self.metrics = ReliabilityMetrics()
        self._transport = transport
        self._http: Optional[httpx.AsyncClient] = None
        # Local in-memory fallback cache for pincodes when session is not supplied
        self._pin_mem_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        # Passive health state updated on every real TMS call (zero extra RPM cost)
        self.last_ok_at: Optional[str] = None
        self.last_latency_ms: Optional[int] = None
        self.last_error: Optional[dict[str, Any]] = None
        self.recent_errors: deque[dict[str, Any]] = deque(maxlen=5)
        self._health_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _record_ok(self, latency_ms: int) -> None:
        self.last_ok_at = utcnow().isoformat()
        self.last_latency_ms = max(0, int(latency_ms))
        self.last_error = None

    def _record_error(
        self,
        kind: str,
        status_code: Optional[int],
        message: str,
        path: str,
    ) -> dict[str, Any]:
        safe_msg = redact_secrets(str(message or ""))[:200]
        entry = {
            "kind": kind,
            "status_code": status_code,
            "message": safe_msg,
            "explanation": explain_tms_error(kind, status_code, safe_msg, self.base_url),
            "path": path,
            "at": utcnow().isoformat(),
        }
        self.last_error = entry
        self.recent_errors.appendleft(entry)
        return entry

    async def probe_health(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 4.0,
        min_cache_seconds: float = 0.0,
    ) -> dict[str, Any]:
        """Single-attempt live health check (no retry storm) for UI status & recovery polling."""
        key = (api_key or "").strip()
        checked_at = utcnow().isoformat()
        if not key:
            return {
                "state": "no_key",
                "http_status": None,
                "latency_ms": None,
                "error": "No TMS API key configured",
                "explanation": explain_tms_error("no_key", base_url=self.base_url),
                "base_url": self.base_url,
                "checked_at": checked_at,
                "last_ok_at": self.last_ok_at,
                "last_latency_ms": self.last_latency_ms,
                "last_error": self.last_error,
                "recent_errors": list(self.recent_errors),
            }

        cache_key = hash_tenant_key(key)
        if min_cache_seconds > 0 and cache_key in self._health_cache:
            exp, cached = self._health_cache[cache_key]
            if time.monotonic() < exp:
                return dict(cached)

        client = await self._client()
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        t0 = time.monotonic()
        try:
            resp = await client.get(
                "/v1/ndr",
                params={"status": "open", "per_page": 1, "page": 1},
                headers=headers,
                timeout=httpx.Timeout(timeout_seconds),
            )
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            latency_ms = int((time.monotonic() - t0) * 1000)
            msg = f"{type(exc).__name__}: {exc}"[:180]
            entry = self._record_error("unreachable", None, msg, "/v1/ndr")
            return {
                "state": "unreachable",
                "http_status": None,
                "latency_ms": latency_ms,
                "error": msg,
                "explanation": entry["explanation"],
                "base_url": self.base_url,
                "checked_at": checked_at,
                "last_ok_at": self.last_ok_at,
                "last_latency_ms": self.last_latency_ms,
                "last_error": self.last_error,
                "recent_errors": list(self.recent_errors),
            }

        latency_ms = int((time.monotonic() - t0) * 1000)
        if 200 <= resp.status_code < 300:
            self._record_ok(latency_ms)
            result = {
                "state": "connected",
                "http_status": resp.status_code,
                "latency_ms": latency_ms,
                "error": None,
                "explanation": None,
                "base_url": self.base_url,
                "checked_at": checked_at,
                "last_ok_at": self.last_ok_at,
                "last_latency_ms": self.last_latency_ms,
                "last_error": None,
                "recent_errors": list(self.recent_errors),
            }
            if min_cache_seconds > 0:
                self._health_cache[cache_key] = (time.monotonic() + min_cache_seconds, result)
            return result

        code, msg = _parse_tms_error(resp)
        kind = classify_tms_error(resp.status_code, msg)
        err_text = redact_secrets(f"{code}: {msg}" if code else msg)
        entry = self._record_error(kind, resp.status_code, err_text, "/v1/ndr")
        result = {
            "state": kind,
            "http_status": resp.status_code,
            "latency_ms": latency_ms,
            "error": err_text[:180],
            "explanation": entry["explanation"],
            "base_url": self.base_url,
            "checked_at": checked_at,
            "last_ok_at": self.last_ok_at,
            "last_latency_ms": self.last_latency_ms,
            "last_error": self.last_error,
            "recent_errors": list(self.recent_errors),
        }
        if min_cache_seconds > 0:
            self._health_cache[cache_key] = (time.monotonic() + min_cache_seconds, result)
        return result

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            )
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()

    def _compute_backoff(self, attempt: int, retry_after_header: Optional[str] = None) -> float:
        if retry_after_header:
            try:
                val = float(retry_after_header)
                # Cap Retry-After inside synchronous eval calls so we don't exceed caller timeout
                return max(0.05, min(val, 4.0))
            except ValueError:
                pass
        base = self.backoff_base * (2 ** attempt)
        jitter = random.uniform(0.0, min(0.15, base * 0.25))
        return min(base + jitter, 3.5)

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        api_key: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        priority: bool = True,
    ) -> tuple[int, dict[str, Any], int, list[str]]:
        tenant_hash = hash_tenant_key(api_key)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        client = await self._client()
        trace: list[str] = []
        last_err: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 2):
            await self.limiter.acquire(tenant_hash, priority=priority)
            self.metrics.total_requests += 1
            t0 = time.monotonic()
            try:
                resp = await client.request(
                    method,
                    path,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                self.metrics.dropped_responses += 1
                last_err = exc
                trace.append(f"attempt {attempt}: network/timeout ({type(exc).__name__})")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                self._record_error("unreachable", None, f"{type(exc).__name__}: {exc}", path)
                raise TMSError(f"TMS {method} {path} failed after {attempt} attempts: {exc}") from exc

            if resp.status_code == 429:
                self.metrics.rate_limit_hits += 1
                retry_after = resp.headers.get("Retry-After")
                trace.append(f"attempt {attempt}: 429 rate_limited (Retry-After={retry_after})")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1, retry_after))
                    continue
                self._record_error("rate_limited", 429, f"Rate limit exceeded on {path}", path)
                raise TMSError(f"TMS 429 rate limit exceeded on {path}", status_code=429)

            if resp.status_code >= 500:
                self.metrics.server_errors += 1
                trace.append(f"attempt {attempt}: {resp.status_code} server_error")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                self._record_error("server_error", resp.status_code, f"HTTP {resp.status_code} on {method} {path}", path)
                raise TMSError(
                    f"TMS {resp.status_code} on {method} {path} after {attempt} attempts",
                    status_code=resp.status_code,
                )

            if resp.status_code >= 400:
                code, msg = _parse_tms_error(resp)
                if resp.status_code in (401, 403):
                    self._record_error("auth_error", resp.status_code, msg, path)
                raise TMSValidationError(msg, status_code=resp.status_code, code=code)

            try:
                data = resp.json() if resp.content else {}
            except ValueError as exc:
                self.metrics.dropped_responses += 1
                last_err = exc
                trace.append(f"attempt {attempt}: invalid JSON body")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                self._record_error("server_error", resp.status_code, "Invalid JSON response body", path)
                raise TMSError(f"TMS returned invalid JSON on {path}") from exc

            self._record_ok(int((time.monotonic() - t0) * 1000))
            trace.append(f"attempt {attempt}: {resp.status_code} ok")
            return resp.status_code, data, attempt, trace

        raise TMSError(f"TMS request exhausted: {last_err}")

    # --- Read Endpoints ---

    async def list_ndrs(
        self,
        api_key: str,
        *,
        status: str = "open",
        max_pages: int = 1,
        per_page: int = 50,
        priority: bool = False,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page: Optional[int] = 1
        pages_fetched = 0
        while page is not None and pages_fetched < max_pages:
            _, data, _, _ = await self._request_with_retry(
                "GET",
                "/v1/ndr",
                api_key,
                params={"status": status, "page": page, "per_page": min(per_page, 50)},
                priority=priority,
            )
            results.extend(data.get("data") or [])
            page = data.get("next_page")
            pages_fetched += 1
        return results

    async def get_ndr_by_awb(self, api_key: str, awb: str, priority: bool = True) -> Optional[dict[str, Any]]:
        safe_awb = validate_awb(awb)
        _, data, _, _ = await self._request_with_retry(
            "GET",
            "/v1/ndr",
            api_key,
            params={"awb": safe_awb},
            priority=priority,
        )
        items = data.get("data") or []
        return items[0] if items else None

    async def get_shipment(self, api_key: str, awb: str, priority: bool = True) -> dict[str, Any]:
        safe_awb = validate_awb(awb)
        _, data, _, _ = await self._request_with_retry(
            "GET",
            f"/v1/shipments/{safe_awb}",
            api_key,
            priority=priority,
        )
        return data

    async def check_pincode(
        self,
        api_key: str,
        pincode: str,
        *,
        session: Optional[AsyncSession] = None,
        priority: bool = True,
    ) -> dict[str, Any]:
        pin = str(pincode).strip()
        # Fast local format check saves TMS RPM quota on obviously malformed inputs
        if not (len(pin) == 6 and pin.isdigit()):
            return {"pincode": pin, "valid": False, "serviceable": False, "cached": True}

        now_mono = time.monotonic()
        if pin in self._pin_mem_cache:
            exp, cached_val = self._pin_mem_cache[pin]
            if now_mono < exp:
                return {**cached_val, "cached": True}

        if session is not None:
            row = await session.get(PincodeCache, pin)
            if row is not None:
                checked_at = row.checked_at
                if checked_at.tzinfo is None:
                    checked_at = checked_at.replace(tzinfo=timezone.utc)
                if utcnow() - checked_at < timedelta(seconds=self.pincode_cache_ttl):
                    val = {"pincode": pin, "valid": row.valid, "serviceable": row.serviceable}
                    self._pin_mem_cache[pin] = (now_mono + 300, val)
                    return {**val, "cached": True}

        _, data, _, _ = await self._request_with_retry(
            "GET",
            f"/v1/pincodes/{pin}",
            api_key,
            priority=priority,
        )
        result = {
            "pincode": str(data.get("pincode") or pin),
            "valid": bool(data.get("valid")),
            "serviceable": bool(data.get("serviceable")),
            "cached": False,
        }
        self._pin_mem_cache[pin] = (now_mono + min(self.pincode_cache_ttl, 3600), result)

        if session is not None:
            existing = await session.get(PincodeCache, pin)
            if existing is None:
                session.add(
                    PincodeCache(
                        pincode=pin,
                        valid=result["valid"],
                        serviceable=result["serviceable"],
                        checked_at=utcnow(),
                    )
                )
            else:
                existing.valid = result["valid"]
                existing.serviceable = result["serviceable"]
                existing.checked_at = utcnow()
            await session.flush()

        return result

    # --- Sandbox / Webhook Helpers ---

    async def create_sandbox_ndr(
        self,
        api_key: str,
        *,
        reason_code: str,
        language: Optional[str] = None,
        customer_name: str = "Demo Customer",
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"reason_code": reason_code, "customer_name": customer_name}
        if language:
            body["language"] = language
        _, data, _, _ = await self._request_with_retry(
            "POST",
            "/v1/sandbox/ndr",
            api_key,
            json_body=body,
            priority=True,
        )
        return data

    # --- Idempotent Write-Back with Read-Before-Retry Reconciliation ---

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
        if action not in _ACTION_ENDPOINTS:
            raise ValueError(f"Unsupported TMS writeback action: {action}")
        safe_awb = validate_awb(awb)

        idem_key = make_idempotency_key(conversation_id, action, payload)
        stmt = select(WritebackLedger).where(WritebackLedger.idempotency_key == idem_key)
        ledger = (await session.execute(stmt)).scalar_one_or_none()

        # 1. Already committed/reconciled? Return cached outcome without touching TMS.
        if ledger is not None and ledger.status in ("COMMITTED", "RECONCILED"):
            self.metrics.ledger_hits += 1
            self.metrics.double_bookings_prevented += 1
            return WritebackResult(
                action=action,
                idempotency_key=idem_key,
                status=ledger.status,
                reconciled=ledger.reconciled,
                http_status=ledger.http_status,
                attempts=ledger.attempts,
                response=ledger.response_json or {},
                ledger_hit=True,
                trace=["ledger hit: already committed, skipped duplicate TMS POST"],
            )

        if ledger is None:
            ledger = WritebackLedger(
                idempotency_key=idem_key,
                conversation_id=conversation_id,
                awb=awb,
                action=action,
                payload_json=payload,
                status="PENDING",
                attempts=0,
            )
            session.add(ledger)
            await session.flush()

        path = _ACTION_ENDPOINTS[action].format(awb=safe_awb)
        tenant_hash = hash_tenant_key(api_key)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": idem_key,
        }
        client = await self._client()
        trace: list[str] = []
        last_err: Optional[str] = None
        last_status: Optional[int] = None

        for attempt in range(1, self.max_retries + 2):
            ledger.attempts = (ledger.attempts or 0) + 1

            # Read-before-retry: if a previous attempt (or prior run) timed out/5xx'd, inspect TMS state first!
            if attempt > 1 or ledger.attempts > 1:
                try:
                    snapshot = await self.get_shipment(api_key, awb, priority=True)
                    if _matches_expected_state(action, payload, snapshot):
                        ledger.status = "RECONCILED"
                        ledger.reconciled = True
                        ledger.http_status = 200
                        ledger.response_json = snapshot
                        ledger.last_error = None
                        await session.flush()
                        self.metrics.reconciliations += 1
                        self.metrics.double_bookings_prevented += 1
                        logger.info("TMS writeback reconciled for %s (%s) after prior dropped response", awb, action)
                        trace.append(
                            f"before attempt {attempt}: GET /v1/shipments/{awb} matched target state -> RECONCILED (no retry POST)"
                        )
                        return WritebackResult(
                            action=action,
                            idempotency_key=idem_key,
                            status="RECONCILED",
                            reconciled=True,
                            http_status=200,
                            attempts=ledger.attempts,
                            response=snapshot,
                            trace=trace,
                        )
                    trace.append(f"before attempt {attempt}: GET reconciliation showed write not yet applied")
                except TMSError as recon_exc:
                    trace.append(f"before attempt {attempt}: reconciliation GET failed ({recon_exc}); proceeding with idempotent retry")

            await self.limiter.acquire(tenant_hash, priority=True)
            self.metrics.total_requests += 1
            t0 = time.monotonic()

            try:
                resp = await client.post(path, json=payload, headers=headers)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                self.metrics.dropped_responses += 1
                last_status = None
                last_err = f"{type(exc).__name__}: {exc}"
                trace.append(f"attempt {attempt}: dropped response ({type(exc).__name__})")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                break

            if resp.status_code == 429:
                self.metrics.rate_limit_hits += 1
                retry_after = resp.headers.get("Retry-After")
                last_status = 429
                last_err = f"429 rate limited (Retry-After={retry_after})"
                trace.append(f"attempt {attempt}: {last_err}")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1, retry_after))
                    continue
                break

            if resp.status_code >= 500:
                self.metrics.server_errors += 1
                last_status = resp.status_code
                last_err = f"HTTP {resp.status_code}"
                trace.append(f"attempt {attempt}: {last_err}")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                break

            if resp.status_code >= 400:
                code, msg = _parse_tms_error(resp)
                ledger.status = "FAILED"
                ledger.http_status = resp.status_code
                ledger.last_error = f"{code}: {msg}" if code else msg
                if resp.status_code in (401, 403):
                    self._record_error("auth_error", resp.status_code, msg, path)
                await session.flush()
                raise TMSValidationError(msg, status_code=resp.status_code, code=code)

            try:
                data = resp.json() if resp.content else {}
            except ValueError:
                self.metrics.dropped_responses += 1
                last_status = resp.status_code
                last_err = "Invalid JSON response body"
                trace.append(f"attempt {attempt}: {last_err}")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                break

            self._record_ok(int((time.monotonic() - t0) * 1000))
            ledger.status = "COMMITTED"
            ledger.http_status = resp.status_code
            ledger.response_json = data
            ledger.last_error = None
            await session.flush()
            trace.append(f"attempt {attempt}: {resp.status_code} COMMITTED")
            return WritebackResult(
                action=action,
                idempotency_key=idem_key,
                status="COMMITTED",
                reconciled=False,
                http_status=resp.status_code,
                attempts=ledger.attempts,
                response=data,
                trace=trace,
            )

        # Final reconciliation attempt after exhausting retries
        try:
            snapshot = await self.get_shipment(api_key, awb, priority=True)
            if _matches_expected_state(action, payload, snapshot):
                ledger.status = "RECONCILED"
                ledger.reconciled = True
                ledger.http_status = 200
                ledger.response_json = snapshot
                ledger.last_error = None
                await session.flush()
                self.metrics.reconciliations += 1
                self.metrics.double_bookings_prevented += 1
                logger.info("TMS writeback final-reconciled for %s (%s)", awb, action)
                trace.append("final GET reconciliation matched target state -> RECONCILED")
                return WritebackResult(
                    action=action,
                    idempotency_key=idem_key,
                    status="RECONCILED",
                    reconciled=True,
                    http_status=200,
                    attempts=ledger.attempts,
                    response=snapshot,
                    trace=trace,
                )
        except TMSError:
            pass

        ledger.status = "FAILED"
        ledger.http_status = last_status
        ledger.last_error = last_err or "Exhausted retries"
        kind = classify_tms_error(last_status, ledger.last_error)
        self._record_error(kind, last_status, ledger.last_error, path)
        await session.flush()
        raise TMSError(f"TMS writeback {action} for {awb} failed: {ledger.last_error}", status_code=last_status)


_default_tms_client: Optional[TMSClient] = None


def get_tms_client() -> TMSClient:
    global _default_tms_client
    if _default_tms_client is None:
        _default_tms_client = TMSClient()
    return _default_tms_client
