"""Environment-backed runtime factories shared by web adapters."""

from __future__ import annotations

import os

from ..prediction.model_adapters import build_default_providers_safely
from ..prediction.prediction_runner import PredictionRunError, observe_prediction_slots as _observe_prediction_slots, run_prediction_batch
from ..prediction.prediction_schedule import THAI, due_selection
from ..market_data.supabase_storage import SupabaseStorage


REQUIRED_ENVIRONMENT = (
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
