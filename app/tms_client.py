import asyncio
import logging
import random
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import PincodeCache, WritebackLedger, utcnow
from app.security import hash_tenant_key, make_idempotency_key

logger = logging.getLogger(__name__)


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
                raise TMSError(f"TMS {method} {path} failed after {attempt} attempts: {exc}") from exc

            if resp.status_code == 429:
                self.metrics.rate_limit_hits += 1
                retry_after = resp.headers.get("Retry-After")
                trace.append(f"attempt {attempt}: 429 rate_limited (Retry-After={retry_after})")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1, retry_after))
                    continue
                raise TMSError(f"TMS 429 rate limit exceeded on {path}", status_code=429)

            if resp.status_code >= 500:
                self.metrics.server_errors += 1
                trace.append(f"attempt {attempt}: {resp.status_code} server_error")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                raise TMSError(
                    f"TMS {resp.status_code} on {method} {path} after {attempt} attempts",
                    status_code=resp.status_code,
                )

            if resp.status_code >= 400:
                code = None
                msg = resp.text[:240]
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                        code = err_json["error"].get("code")
                        msg = err_json["error"].get("message") or msg
                except Exception:
                    pass
                raise TMSValidationError(msg, status_code=resp.status_code, code=code)

            try:
                data = resp.json() if resp.content else {}
            except Exception as exc:
                self.metrics.dropped_responses += 1
                last_err = exc
                trace.append(f"attempt {attempt}: invalid JSON body")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                raise TMSError(f"TMS returned invalid JSON on {path}") from exc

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
        _, data, _, _ = await self._request_with_retry(
            "GET",
            "/v1/ndr",
            api_key,
            params={"awb": awb},
            priority=priority,
        )
        items = data.get("data") or []
        return items[0] if items else None

    async def get_shipment(self, api_key: str, awb: str, priority: bool = True) -> dict[str, Any]:
        _, data, _, _ = await self._request_with_retry(
            "GET",
            f"/v1/shipments/{awb}",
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

    async def register_webhook(self, api_key: str, url: str) -> dict[str, Any]:
        _, data, _, _ = await self._request_with_retry(
            "POST",
            "/v1/webhooks",
            api_key,
            json_body={"url": url},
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

        path = _ACTION_ENDPOINTS[action].format(awb=awb)
        tenant_hash = hash_tenant_key(api_key)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": idem_key,
        }
        client = await self._client()
        trace: list[str] = []
        last_err: Optional[str] = None

        for attempt in range(1, self.max_retries + 2):
            ledger.attempts = (ledger.attempts or 0) + 1

            # Read-before-retry: if a previous attempt timed out/5xx'd, inspect TMS state first!
            if attempt > 1:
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

            try:
                resp = await client.post(path, json=payload, headers=headers)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                self.metrics.dropped_responses += 1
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
                last_err = f"429 rate limited (Retry-After={retry_after})"
                trace.append(f"attempt {attempt}: {last_err}")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1, retry_after))
                    continue
                break

            if resp.status_code >= 500:
                self.metrics.server_errors += 1
                last_err = f"HTTP {resp.status_code}"
                trace.append(f"attempt {attempt}: {last_err}")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                break

            if resp.status_code >= 400:
                code = None
                msg = resp.text[:240]
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                        code = err_json["error"].get("code")
                        msg = err_json["error"].get("message") or msg
                except Exception:
                    pass
                ledger.status = "FAILED"
                ledger.http_status = resp.status_code
                ledger.last_error = f"{code}: {msg}" if code else msg
                await session.flush()
                raise TMSValidationError(msg, status_code=resp.status_code, code=code)

            try:
                data = resp.json() if resp.content else {}
            except Exception:
                self.metrics.dropped_responses += 1
                last_err = "Invalid JSON response body"
                trace.append(f"attempt {attempt}: {last_err}")
                if attempt <= self.max_retries:
                    self.metrics.retries += 1
                    await asyncio.sleep(self._compute_backoff(attempt - 1))
                    continue
                break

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
        ledger.last_error = last_err or "Exhausted retries"
        await session.flush()
        raise TMSError(f"TMS writeback {action} for {awb} failed: {ledger.last_error}")


_default_tms_client: Optional[TMSClient] = None


def get_tms_client() -> TMSClient:
    global _default_tms_client
    if _default_tms_client is None:
        _default_tms_client = TMSClient()
    return _default_tms_client
