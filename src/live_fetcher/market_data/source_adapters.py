"""Provider boundary for normalized live quote observations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .. import SOURCE
from .contracts import DataKind
from .oanor_client import (
    FetchResult,
    OanorClient,
    OanorEntitlementError,
    OanorError,
    OanorMalformedResponseError,
    OanorQuotaError,
    OanorTransientError,
)


class SourceError(RuntimeError):
    """A source request failed with no usable batch."""

    def __init__(self, message: str, *, category: str = "error", retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.category = category
        self.retry_after_seconds = retry_after_seconds


def _entitlement_category(error: OanorEntitlementError) -> str:
    # Older injected clients used the entitlement exception for quota text.
    return "quota" if "quota" in str(error).lower() else "entitlement"


@dataclass(frozen=True)
class SourceObservation:
    provenance: str
    kind: DataKind
    source_data_time: datetime
    symbol: str
    source_symbol: str
    price: float
    source_volume: float


@dataclass(frozen=True)
class SourceBatch:
    source_id: str
    request_time: datetime
    received_time: datetime
    latency_ms: int
    response_hash: str
    source_data_time: datetime
    observations: dict[str, SourceObservation]

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise ValueError("source_id must be non-empty")
        for name, value in (
            ("request_time", self.request_time),
            ("received_time", self.received_time),
            ("source_data_time", self.source_data_time),
        ):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        if self.request_time > self.received_time:
            raise ValueError("request_time cannot be after received_time")


def _from_oanor(result: FetchResult, source_id: str = SOURCE) -> SourceBatch:
    return SourceBatch(
        source_id=source_id,
        request_time=result.request_time,
        received_time=result.received_time,
        latency_ms=result.latency_ms,
        response_hash=result.response_hash,
        source_data_time=result.source_data_time,
        observations={
            symbol: SourceObservation(
                provenance=source_id, kind=DataKind.QUOTE_SNAPSHOT,
                source_data_time=result.source_data_time,
                symbol=quote["symbol"], source_symbol=quote["source_symbol"],
                price=quote["price"], source_volume=quote["source_volume"],
            )
            for symbol, quote in result.quotes.items()
        },
    )


class OanorSourceAdapter:
    """Normalize the existing Oanor client at the live-fetch boundary."""

    def __init__(self, client: OanorClient) -> None:
        self._client = client

    @property
    def source_id(self) -> str:
        return SOURCE

    @property
    def api_key(self) -> str:
        return self._client.api_key

    @property
    def url(self) -> str:
        return self._client.url

    def fetch_batch(self, symbols: tuple[str, ...]) -> SourceBatch:
        try:
            return _from_oanor(self._client.fetch_quotes(symbols))
        except OanorQuotaError as error:
            raise SourceError(str(error), category="quota") from error
        except OanorEntitlementError as error:
            raise SourceError(str(error), category=_entitlement_category(error)) from error
        except OanorTransientError as error:
            raise SourceError(
                str(error), category="transient", retry_after_seconds=error.retry_after_seconds,
            ) from error
        except OanorMalformedResponseError as error:
            raise SourceError(str(error), category="malformed") from error
        except OanorError as error:
            raise SourceError(str(error), category="provider") from error


def fetch_batch(source: Any, symbols: tuple[str, ...]) -> SourceBatch:
    """Fetch normalized observations, accepting the historic fake-client API."""
    method = getattr(source, "fetch_batch", None)
    if method is not None:
        return method(symbols)
    # Existing injected clients expose FetchResult.fetch_quotes; normalize it
    # at this boundary so the persistence path only handles SourceBatch.
    try:
        legacy = source.fetch_quotes(symbols)
        return _from_oanor(legacy, getattr(source, "source_id", SOURCE))
    except OanorQuotaError as error:
        raise SourceError(str(error), category="quota") from error
    except OanorEntitlementError as error:
        raise SourceError(str(error), category=_entitlement_category(error)) from error
    except OanorTransientError as error:
        raise SourceError(
            str(error), category="transient", retry_after_seconds=error.retry_after_seconds,
        ) from error
    except OanorMalformedResponseError as error:
        raise SourceError(str(error), category="malformed") from error
    except OanorError as error:
        raise SourceError(str(error), category="provider") from error
