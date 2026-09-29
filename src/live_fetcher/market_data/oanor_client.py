"""Small synchronous client for the Oanor SET snapshot endpoint."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import math
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class OanorError(RuntimeError):
    """A non-retryable provider or response error."""


class OanorMalformedResponseError(OanorError):
    """A successful HTTP response did not match the provider response contract."""


class OanorTransientError(OanorError):
    """A provider error that may succeed on a bounded retry."""

    def __init__(self, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class OanorEntitlementError(OanorError):
    """Authentication, billing, or subscription access is unavailable."""


class OanorQuotaError(OanorEntitlementError):
    """Provider quota is exhausted and should not be retried in this invocation."""


@dataclass(frozen=True)
class FetchResult:
    request_time: datetime
    received_time: datetime
    latency_ms: int
    response_hash: str
    source_data_time: datetime
    quotes: dict[str, dict[str, Any]]


Opener = Callable[..., Any]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def parse_source_time(value: Any) -> datetime:
    """Parse a provider timestamp without guessing a missing timezone."""
    if value in (None, ""):
        raise OanorMalformedResponseError("Oanor response is missing meta.timestamp")
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as error:
        raise OanorMalformedResponseError("Oanor meta.timestamp is invalid") from error
    if parsed.tzinfo is None:
        raise OanorMalformedResponseError("Oanor meta.timestamp has no timezone")
    return parsed


def extract_quotes(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if isinstance(data, list):
        if any(not isinstance(quote, dict) for quote in data):
            raise OanorMalformedResponseError("Oanor response contains a malformed quote")
        return data
    if isinstance(data, dict) and isinstance(data.get("quotes"), list):
        if any(not isinstance(quote, dict) for quote in data["quotes"]):
            raise OanorMalformedResponseError("Oanor response contains a malformed quote")
        return data["quotes"]
    raise OanorMalformedResponseError("Oanor response has an invalid data shape")


def normalize_response(payload: dict[str, Any]) -> tuple[datetime, dict[str, dict[str, Any]]]:
    """Map Oanor ticker/price/volume/meta.timestamp to canonical snapshots."""
    meta = payload.get("meta")
    source_time = parse_source_time(meta.get("timestamp") if isinstance(meta, dict) else None)
    normalized: dict[str, dict[str, Any]] = {}
    for quote in extract_quotes(payload):
        symbol = str(quote.get("ticker", "")).upper()
        if not symbol:
            raise OanorMalformedResponseError("Oanor quote is missing ticker")
        if symbol in normalized:
            raise OanorMalformedResponseError(f"Oanor response contains duplicate quote for {symbol}")
        try:
            price = float(quote["price"])
            volume = float(quote["volume"])
        except (KeyError, TypeError, ValueError) as error:
            raise OanorMalformedResponseError(f"Oanor quote for {symbol} has invalid price or volume") from error
        if (isinstance(quote["price"], bool) or isinstance(quote["volume"], bool)
                or not math.isfinite(price) or not math.isfinite(volume)
                or price <= 0 or volume < 0):
            raise OanorMalformedResponseError(f"Oanor quote for {symbol} has invalid price or volume")
        normalized[symbol] = {
            "symbol": symbol,
            "source_symbol": symbol,
            "price": price,
            "source_volume": volume,
        }
    if not normalized:
        raise OanorMalformedResponseError("Oanor response has no usable quotes")
    return source_time, normalized


def _provider_error(payload: dict[str, Any]) -> OanorError | None:
    if payload.get("success") is not False and payload.get("status") != "error":
        return None
    raw = payload.get("error") or payload.get("message") or "provider error"
    lowered = str(raw).lower()
    if "quota" in lowered or "daily limit" in lowered or "usage limit" in lowered:
        return OanorQuotaError("Oanor provider quota is exhausted")
    if "subscription" in lowered or "entitlement" in lowered:
        return OanorEntitlementError("Oanor subscription or entitlement error")
    return OanorError("Oanor provider error")


class OanorClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.oanor.com/set-api",
        timeout_seconds: float = 10,
        max_retries: int = 1,
        retry_backoff_seconds: float = 2,
        max_retry_delay_seconds: float = 5,
        opener: Opener = urlopen,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if not api_key:
            raise OanorEntitlementError("OANOR_SET_API_KEY is missing")
        if max_retries < 0 or timeout_seconds <= 0 or retry_backoff_seconds < 0 or max_retry_delay_seconds < 0:
            raise ValueError("invalid Oanor retry policy")
        self.api_key = api_key
        self.url = f"{base_url.rstrip('/')}/v1/quote"
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.max_retry_delay_seconds = max_retry_delay_seconds
        self.opener = opener
        self.sleep = sleep
        self.clock = clock

    def fetch_quotes(self, symbols: tuple[str, ...]) -> FetchResult:
        for attempt in range(self.max_retries + 1):
            try:
                return self._fetch_once(symbols)
            except OanorTransientError as error:
                if attempt == self.max_retries:
                    raise
                backoff = self.retry_backoff_seconds * (2**attempt)
                delay = error.retry_after_seconds if error.retry_after_seconds is not None else backoff
                self.sleep(min(delay, self.max_retry_delay_seconds))
        raise AssertionError("unreachable")

    def _fetch_once(self, symbols: tuple[str, ...]) -> FetchResult:
        request_time = self.clock()
        request = Request(
            f"{self.url}?{urlencode({'codes': ','.join(symbols)})}",
            headers={"Accept": "application/json", "x-oanor-key": self.api_key},
        )
        started = time.perf_counter()
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:
                body = response.read()
        except HTTPError as error:
            if error.code in (401, 402, 403):
                raise OanorEntitlementError(f"Oanor request rejected with HTTP {error.code}") from error
            if error.code == 429 or error.code >= 500:
                retry_after = None
                if error.code == 429 and error.headers:
                    try:
                        retry_after = max(0.0, float(error.headers.get("Retry-After", "")))
                    except (TypeError, ValueError):
                        pass
                raise OanorTransientError(
                    f"Oanor temporary HTTP {error.code}", retry_after_seconds=retry_after,
                ) from error
            raise OanorError(f"Oanor request failed with HTTP {error.code}") from error
        except (TimeoutError, URLError) as error:
            raise OanorTransientError(f"Oanor network error: {type(error).__name__}") from error

        latency_ms = round((time.perf_counter() - started) * 1000)
        received_time = self.clock()
        response_hash = hashlib.sha256(body).hexdigest()
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OanorTransientError("Oanor returned invalid JSON") from error
        if not isinstance(payload, dict):
            raise OanorMalformedResponseError("Oanor JSON response is not an object")
        provider_error = _provider_error(payload)
        if provider_error:
            raise provider_error
        source_time, quotes = normalize_response(payload)
        if source_time > received_time:
            raise OanorMalformedResponseError("Oanor source timestamp is in the future")
        return FetchResult(
            request_time=request_time,
            received_time=received_time,
            latency_ms=latency_ms,
            response_hash=response_hash,
            source_data_time=source_time,
            quotes=quotes,
        )
