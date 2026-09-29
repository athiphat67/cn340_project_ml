"""Environment-backed runtime factories shared by web adapters."""

from __future__ import annotations

import os

from ..market_data.fetch_once import fetch_once
from ..prediction.model_adapters import build_default_providers_safely
from ..market_data.oanor_client import OanorClient
from ..market_data.source_adapters import OanorSourceAdapter
from ..prediction.prediction_runner import PredictionRunError, observe_prediction_slots as _observe_prediction_slots, run_prediction_batch
from ..prediction.prediction_schedule import THAI, due_selection
from ..market_data.supabase_storage import SupabaseStorage


def _bounded_setting(name: str, default: float, lower: float, upper: float) -> float:
    raw = os.environ.get(name)
    try:
        value = default if raw in (None, "") else float(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be numeric") from error
    if not lower <= value <= upper:
        raise ValueError(f"{name} must be between {lower} and {upper}")
    return value


REQUIRED_ENVIRONMENT = (
    "OANOR_SET_API_KEY",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "FETCH_ENDPOINT_SECRET",
)


def missing_environment(*, require_endpoint_secret: bool = True) -> list[str]:
    """Return required names that are absent or contain non-ASCII values."""
    invalid: list[str] = []
    for name in REQUIRED_ENVIRONMENT:
        if name == "FETCH_ENDPOINT_SECRET" and not require_endpoint_secret:
            continue
        value = os.environ.get(name, "")
        if not value:
            invalid.append(f"{name} is missing")
        elif not value.isascii():
            invalid.append(f"{name} must contain ASCII characters only")
    return invalid


def make_storage() -> SupabaseStorage:
    """Build the service-role Supabase client for one invocation."""
    return SupabaseStorage(
        os.environ.get("SUPABASE_URL", ""),
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
    )


def make_client() -> OanorClient:
    """Build the Oanor HTTP client for one invocation."""
    return OanorClient(
        os.environ.get("OANOR_SET_API_KEY", ""),
        base_url=os.environ.get("OANOR_SET_API_BASE_URL", "https://api.oanor.com/set-api"),
        timeout_seconds=_bounded_setting("OANOR_REQUEST_TIMEOUT_SECONDS", 10, 1, 15),
        max_retries=int(_bounded_setting("OANOR_MAX_RETRIES", 1, 0, 2)),
        retry_backoff_seconds=_bounded_setting("OANOR_RETRY_BACKOFF_SECONDS", 2, 0, 5),
        max_retry_delay_seconds=_bounded_setting("OANOR_MAX_RETRY_DELAY_SECONDS", 5, 0, 5),
    )


def make_source() -> OanorSourceAdapter:
    """Build the normalized Oanor source for live fetching."""
    return OanorSourceAdapter(make_client())


def run_fetch() -> dict:
    """Fetch one batch using fresh, invocation-scoped clients."""
    storage = make_storage()
    client = make_source()
    return fetch_once(
        client,
        storage,
        max_missing_observations=int(_bounded_setting("CANDLE_MAX_MISSING_OBSERVATIONS", 1, 0, 4)),
        minimum_coverage_ratio=_bounded_setting("CANDLE_MIN_COVERAGE_RATIO", 0.8, 0.5, 1),
    )


def run_predict(*, horizons: tuple[str, ...] | None = None, tasks: tuple[str, ...] | None = None) -> dict:
    """Run only the due slots; never create the post-close horizon early."""
    from datetime import datetime

    if horizons is None or tasks is None:
        horizons, tasks = due_selection(datetime.now(THAI))
        if not horizons or not tasks:
            raise PredictionRunError("prediction schedule is not due")
    storage = make_storage()
    return run_prediction_batch(
        storage, providers=build_default_providers_safely(), horizons=horizons, tasks=tasks,
        execution_mode="LIVE",
    )


def observe_prediction_slots(*, now=None) -> dict:
    """Return a storage-backed slot snapshot without scoring or writing rows."""
    return _observe_prediction_slots(make_storage(), now=now)
