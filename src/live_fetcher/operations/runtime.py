"""Environment-backed runtime factories shared by web adapters."""

from __future__ import annotations

import os

from ..prediction.model_adapters import build_default_providers_safely
from ..prediction.prediction_runner import PredictionRunError, RoundRunState, observe_prediction_slots as _observe_prediction_slots, run_prediction_batch, run_round_batch
from ..prediction.prediction_schedule import THAI, due_selection, due_rounds
from ..market_data.supabase_storage import SupabaseStorage


REQUIRED_ENVIRONMENT = (
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "FETCH_ENDPOINT_SECRET",
)

_ROUND_STATE = RoundRunState()


def two_round_runtime_enabled() -> bool:
    flag = os.environ.get("CN340_TWO_ROUND_RUNTIME", "0")
    if flag not in {"0", "1"}:
        raise PredictionRunError("CN340_TWO_ROUND_RUNTIME must be 0 or 1")
    return flag == "1"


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


def run_predict(*, horizons: tuple[str, ...] | None = None, tasks: tuple[str, ...] | None = None,
                rounds: tuple[str, ...] | None = None, registry=None, provider=None,
                round_state: RoundRunState | None = None) -> dict:
    """Run only the due slots; never create the post-close horizon early."""
    from datetime import datetime

    if two_round_runtime_enabled():
        if horizons is not None or tasks is not None:
            raise PredictionRunError("legacy selections are incompatible with two-round runtime")
        selected = rounds if rounds is not None else due_rounds(datetime.now(THAI))
        if not selected:
            raise PredictionRunError("prediction round is not due")
        storage = make_storage()
        if registry is None:
            from ..prediction.batch_e_adapters import build_batch_e_registry
            registry = build_batch_e_registry()
        if provider is None:
            provider = storage
        return run_round_batch(rounds=selected, registry=registry, provider=provider,
                               state=round_state if round_state is not None else _ROUND_STATE,
                               storage=storage, execution_mode="LIVE")
    if rounds is not None or registry is not None or provider is not None or round_state is not None:
        raise PredictionRunError("two-round runtime is disabled")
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
