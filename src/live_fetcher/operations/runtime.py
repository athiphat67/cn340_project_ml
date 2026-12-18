"""Environment-backed runtime factories shared by web adapters."""

from __future__ import annotations

import os

from ..prediction.model_adapters import build_default_providers_safely
from ..prediction.prediction_runner import PredictionRunError, RoundRunState, observe_prediction_slots as _observe_prediction_slots, run_prediction_batch, run_round_batch
from ..prediction.durable_outbox import DurablePredictionOutbox, configured_outbox_path
from ..prediction.prediction_schedule import THAI, due_selection, due_rounds
from ..market_data.supabase_storage import StorageError, SupabaseStorage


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
        if os.environ.get("CN340_LOCAL_WORKBENCH") == "1" and name != "FETCH_ENDPOINT_SECRET":
            continue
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
    if os.environ.get("CN340_LOCAL_WORKBENCH") == "1":
        from .local_data import local_storage

        return local_storage()
    return SupabaseStorage(
        os.environ.get("SUPABASE_URL", ""),
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        mt5_dataset_id=os.environ.get("CN340_MT5_DATASET_ID"),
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
            from ..prediction.source_policy import configure_registry, load_source_policy, DEFAULT_PATH
            from ..prediction.prediction_schedule import load_round_policy
            policy = load_round_policy()
            registry = configure_registry(build_batch_e_registry(policy), policy,
                load_source_policy(os.environ.get("CN340_SOURCE_POLICY", DEFAULT_PATH),
                    fallback=os.environ.get("CN340_USE_YAHOO_FALLBACK") == "1"))
        if provider is None:
            provider = storage
        directory = configured_outbox_path()
        outbox = DurablePredictionOutbox(directory)
        from .dispatch import execution_owner
        with execution_owner(directory, global_storage=storage):
            return run_round_batch(rounds=selected, registry=registry, provider=provider,
                               state=round_state if round_state is not None else _ROUND_STATE, outbox=outbox,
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


def reconcile_pending_round_writes(*, on_slot=None) -> dict:
    """Retry exact durable requests after timeouts, including after a round deadline."""
    from datetime import UTC, datetime

    from ..prediction.durable_outbox import OutboxError
    from ..prediction.prediction_schedule import THAI

    try:
        outbox = DurablePredictionOutbox(configured_outbox_path())
        pending = outbox.pending()
        claims = outbox.incomplete_claims()
    except OutboxError as error:
        return {"status": "PARTIAL_FAILURE", "pending": 0, "confirmed": 0,
                "unresolved_claims": 0, "error": type(error).__name__}
    if not pending:
        return {"status": "PARTIAL_FAILURE" if claims else "ok", "pending": 0,
                "confirmed": 0, "unresolved_claims": len(claims)}
    storage = make_storage()
    confirmed = 0
    failures = 0
    for request in pending:
        try:
            from ..prediction.prediction_runner import record_round_request
            saved = record_round_request(storage, request)
            if saved.get("request_key") != request["request_key"] or not saved.get("created_at"):
                raise StorageError("round attempt RPC returned incomplete persistence evidence")
            outbox.acknowledge(request["request_key"],
                acknowledged_at=datetime.now(UTC).astimezone(THAI).isoformat(), persisted_row=saved)
            confirmed += 1
            if on_slot is not None:
                on_slot({"task": request["slot"]["task"], "symbol": request["slot"]["symbol"],
                    "round": request["slot"]["round"], "request_key": request["request_key"],
                    "generated_at": request["attempt"]["issued_at"], "persisted_at": saved["created_at"],
                    "prediction_label": request["attempt"].get("prediction_label"),
                    "predicted_close": request["attempt"].get("predicted_close"), "database_readback": True})
        except Exception:
            failures += 1
    return {"pending": len(pending),
            "confirmed": confirmed, "unresolved": failures, "unresolved_claims": len(claims),
            "status": "PARTIAL_FAILURE" if failures or claims else "ok"}
