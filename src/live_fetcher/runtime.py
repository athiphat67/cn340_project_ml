"""Environment-backed runtime factories shared by web adapters."""

from __future__ import annotations

import os

from .fetch_once import fetch_once
from .model_adapters import build_default_providers
from .oanor_client import OanorClient
from .prediction_runner import run_prediction_batch
from .supabase_storage import SupabaseStorage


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
    """Build the Oanor client for one invocation."""
    return OanorClient(
        os.environ.get("OANOR_SET_API_KEY", ""),
        base_url=os.environ.get("OANOR_SET_API_BASE_URL", "https://api.oanor.com/set-api"),
    )


def run_fetch() -> dict:
    """Fetch one batch using fresh, invocation-scoped clients."""
    storage = make_storage()
    client = make_client()
    return fetch_once(client, storage)


def run_predict(*, horizons: tuple[str, ...] | None = None, tasks: tuple[str, ...] | None = None) -> dict:
    """Run only the due slots; never create the post-close horizon early."""
    from datetime import datetime, time
    from zoneinfo import ZoneInfo
    from .prediction_runner import PredictionRunError

    current = datetime.now(ZoneInfo("Asia/Bangkok")).time()
    if horizons is None or tasks is None:
        if time(15, 46) <= current < time(16):
            horizons = ("intraday",)
            tasks = tuple(task for task, due in (("task1", time(15, 46)),
                                                  ("task2", time(15, 55)),
                                                  ("task3", time(15, 59))) if current >= due)
        elif current >= time(17):
            horizons, tasks = ("next_day",), ("task1", "task2", "task3")
        else:
            raise PredictionRunError("prediction schedule is not due")
    storage = make_storage()
    return run_prediction_batch(storage, providers=build_default_providers(), horizons=horizons, tasks=tasks)
