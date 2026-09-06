"""Small Oanor SET API client for the deployment probe."""

from __future__ import annotations

from dataclasses import dataclass
import json
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class OanorDataError(RuntimeError):
    """A provider response that cannot be used by the probe."""


class OanorDataTransientError(OanorDataError):
    """A timeout, throttling response, or temporary upstream failure."""


@dataclass(frozen=True)
class FetchResult:
    payload: dict[str, Any]
    latency_ms: int
    raw_payload: dict[str, Any]


Opener = Callable[..., Any]


def extract_quotes(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract Oanor quote objects from the documented response wrapper."""
    data = payload.get("data")
    if isinstance(data, list):
        return [quote for quote in data if isinstance(quote, dict)]
    if isinstance(data, dict) and isinstance(data.get("quotes"), list):
        return [quote for quote in data["quotes"] if isinstance(quote, dict)]
    return []


def _timestamp(payload: dict[str, Any]) -> str | None:
    meta = payload.get("meta")
    return meta.get("timestamp") if isinstance(meta, dict) else None


def _normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    timestamp = _timestamp(payload)
    values = []
    for quote in extract_quotes(payload):
        values.append(
            {
                **quote,
                "symbol": quote.get("ticker"),
                "datetime": timestamp,
                "last": quote.get("price"),
                "totalVolume": quote.get("volume"),
            }
        )
    return {"data": values}


class OanorSETClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_seconds: float,
        min_request_interval_seconds: float = 0.0,
        opener: Opener = urlopen,
    ) -> None:
        if not api_key:
            raise OanorDataError("OANOR_SET_API_KEY is missing")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.min_request_interval_seconds = min_request_interval_seconds
        self._last_request_started = 0.0
        self._opener = opener

    def fetch_quotes(self, symbols: list[str]) -> FetchResult:
        elapsed = time.monotonic() - self._last_request_started
        if self._last_request_started and elapsed < self.min_request_interval_seconds:
            time.sleep(self.min_request_interval_seconds - elapsed)
        self._last_request_started = time.monotonic()
        query = urlencode({"codes": ",".join(symbols)})
        request = Request(
            f"{self.base_url}/v1/quote?{query}",
            headers={"Accept": "application/json", "x-oanor-key": self.api_key},
        )
        started = time.perf_counter()
        try:
            with self._opener(request, timeout=self.timeout_seconds) as response:
                body = response.read()
        except HTTPError as error:
            message = f"HTTP {error.code} from Oanor SET API"
            if error.code == 429 or error.code >= 500:
                raise OanorDataTransientError(message) from error
            raise OanorDataError(message) from error
        except (TimeoutError, URLError) as error:
            raise OanorDataTransientError(type(error).__name__) from error

        latency_ms = round((time.perf_counter() - started) * 1000)
        try:
            decoded = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OanorDataTransientError("Oanor SET API returned invalid JSON") from error
        if not isinstance(decoded, dict):
            raise OanorDataError("Oanor SET API JSON response is not an object")
        if decoded.get("success") is False or decoded.get("status") == "error":
            code = decoded.get("error") or decoded.get("message") or "provider error"
            if code == "subscription_required":
                raise OanorDataError("Oanor SET API subscription is required")
            raise OanorDataError(str(code))
        if not extract_quotes(decoded):
            raise OanorDataError("Oanor SET API response has no quote list")
        return FetchResult(
            payload=_normalize_payload(decoded),
            latency_ms=latency_ms,
            raw_payload=decoded,
        )

    def fetch_with_retry(
        self,
        symbols: list[str],
        max_retries: int,
        retry_backoff_seconds: float,
    ) -> tuple[FetchResult, int]:
        for attempt in range(max_retries + 1):
            try:
                return self.fetch_quotes(symbols), attempt
            except OanorDataTransientError:
                if attempt == max_retries:
                    raise
                time.sleep(retry_backoff_seconds * (2**attempt))
        raise AssertionError("unreachable")
