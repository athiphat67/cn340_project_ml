"""Lazy adapters for the three peer model release formats.

The live fetcher intentionally has no numerical dependency.  These adapters
load a peer bundle only when its path and source package are explicitly
configured.  Missing artifacts or missing feature maps become a controlled
fallback in :mod:`prediction_runner`, never an import-time crash.
"""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping


class ModelAdapterError(RuntimeError):
    """A peer artifact cannot score the supplied feature snapshot."""


class ModelProviderInitializationError(ModelAdapterError):
    """The model-provider factory failed before per-slot scoring began."""

    failure_category = "provider_factory_failure"


@dataclass(frozen=True)
class FailedModelProvider:
    """Carry a factory failure into the runner's per-slot audit boundary."""

    error_type: str

    def predict(self, _context: Any) -> dict[str, Any]:
        raise ModelProviderInitializationError(
            f"model provider setup failed ({self.error_type})"
        )


def _features(context: Any) -> Mapping[str, Any]:
    values = getattr(context, "features", None)
    if not isinstance(values, Mapping) or not values:
        raise ModelAdapterError("feature snapshot is unavailable")
    return values


def _with_source_root(source_root: str | Path | None):
    class _Root:
        def __enter__(self):
            self.path = str(source_root) if source_root else None
            self.added = bool(self.path and self.path not in sys.path)
            if self.added:
                sys.path.insert(0, self.path)
            return self

        def __exit__(self, *_args: object) -> None:
            if self.added and self.path in sys.path:
                sys.path.remove(self.path)

    return _Root()


@dataclass
class Task1BundleAdapter:
    """Adapter for the Task 1 ``task1_bundle.joblib`` handoff."""

    bundle_path: Path
    source_root: Path

    def predict(self, context: Any) -> dict[str, Any]:
        features = dict(_features(context))
        try:
            import pandas as pd
            with _with_source_root(self.source_root):
                module = importlib.import_module("task1.submission.predict")
                bundle = module.load_bundle(self.bundle_path.parent)
                from .prediction_adapter import release_for
                if bundle["metadata"]["release_id"] != release_for("task1", context.horizon).model_version:
                    raise ModelAdapterError("Task 1 bundle identity differs from configured release")
                frame = pd.DataFrame([{
                    **features,
                    "symbol": context.symbol,
                    "trade_date": context.origin_trade_date,
                    "cutoff": context.feature_cutoff_at,
                    "max_used_end": context.feature_cutoff_at,
                }])
                result = module.predict_features(bundle, frame)
        except Exception as error:
            raise ModelAdapterError(f"Task 1 adapter failed: {type(error).__name__}: {error}") from error
        if result.empty:
            raise ModelAdapterError("Task 1 adapter returned no row")
        row = result.iloc[0].to_dict()
        return {
            "symbol": context.symbol,
            "predicted_label": row["predicted_label"],
            "probability_odd": float(row["probability_odd"]),
        }


@dataclass
class Task2BundleAdapter:
    """Adapter for one Task 2 handoff bundle and its frozen feature order."""

    bundle_path: Path
    source_root: Path | None = None

    def predict(self, context: Any) -> dict[str, Any]:
        features = _features(context)
        try:
            import joblib
            import numpy as np
            bundle = joblib.load(self.bundle_path)
            metadata = bundle["metadata"]
            if metadata.get("symbol") != context.symbol:
                raise ModelAdapterError("Task 2 bundle symbol differs from requested slot")
            next_session_target = "next_session_close_gt_current_session_close"
            if (context.horizon == "next_day") != (metadata.get("target") == next_session_target):
                raise ModelAdapterError("Task 2 bundle horizon differs from requested slot")
            names = list(metadata["features"])
            if not names or len(names) != len(set(names)):
                raise ModelAdapterError("Task 2 feature order is empty or duplicated")
            matrix = np.asarray([[float(features[name]) for name in names]], dtype="float64")
            if not np.isfinite(matrix).all():
                raise ModelAdapterError("Task 2 features must be finite")
            model = str(bundle.get("model", bundle["metadata"].get("model", ""))).lower()
            if model == "mlp":
                with _with_source_root(self.source_root):
                    adapter_cls = importlib.import_module("v3_arch.mlp_adapter").MLPAdapter
                adapter = adapter_cls(training={}, model={}, device="cpu")
                probabilities = [adapter.predict_proba(state, matrix) for state in bundle["states"]]
                probability = float(np.mean(probabilities, axis=0)[0])
            else:
                if model not in {"logreg", "histgb"}:
                    raise ModelAdapterError("unsupported Task 2 bundle model")
                if any(list(state.classes_) != [0, 1] for state in bundle["states"]):
                    raise ModelAdapterError("Task 2 requires class order [0, 1] for P(Up)")
                probability = float(np.mean([
                    state.predict_proba(matrix)[0, 1] for state in bundle["states"]
                ]))
            threshold = float(bundle["metadata"]["threshold"])
        except Exception as error:
            raise ModelAdapterError(f"Task 2 adapter failed: {type(error).__name__}: {error}") from error
        label = "Up" if probability >= threshold else "Not Up"
        return {"symbol": context.symbol, "label": label, "probability_up": probability}


@dataclass
class Task3JsonAdapter:
    """Adapter for the committed Task 3 standard-library deployment scorer."""

    source_root: Path

    def predict(self, context: Any) -> dict[str, Any]:
        if not getattr(context, "last_bar_complete", False):
            raise ModelAdapterError(
                "Oanor quote snapshots do not establish a complete one-minute OHLC bar"
            )
        features = dict(_features(context)) if context.horizon == "intraday" else {}
        request = {
            "symbol": context.symbol,
            "origin_trade_date": context.origin_trade_date,
            # The peer scorer's `asof` is the feature cutoff, not the later
            # next-day job execution time.
            "asof": context.feature_cutoff_at,
            "last_bar_end": context.last_bar_end,
            "last_bar_complete": True,
            "last_bar_close": context.latest_price,
            "cutoff_price": context.latest_price,
        }
        try:
            with _with_source_root(self.source_root):
                module = importlib.import_module("src.task3.deployment.predict")
                if context.horizon == "next_day":
                    result = module.predict_v53(request, context.calendar_dates)
                else:
                    result = module.predict_v5({**request, "features": features})
        except Exception as error:
            raise ModelAdapterError(f"Task 3 adapter failed: {type(error).__name__}: {error}") from error
        return {
            "symbol": context.symbol,
            "predicted_close": float(result["predicted_close"]),
            "model_version": f"{result['version']}-{result['procedure']}",
            "prediction_source": "baseline" if result["procedure"] == "B0_NO_CHANGE" else "peer_model",
        }


@dataclass
class SymbolTask2Adapter:
    """Choose the immutable Task 2 bundle by output symbol."""

    adapters: Mapping[str, Task2BundleAdapter]

    def predict(self, context: Any) -> dict[str, Any]:
        try:
            adapter = self.adapters[context.symbol]
        except KeyError as error:
            raise ModelAdapterError(f"Task 2 bundle is not configured for {context.symbol}") from error
        return adapter.predict(context)


def build_default_providers(repo_root: str | Path | None = None) -> dict[tuple[str, str], Any]:
    """Build only explicitly discoverable peer adapters.

    Artifact paths may be overridden for rehearsal. The reviewed immutable
    Task 1 coursework and Task 2 next-session bundles are shipped under
    ``src/live_fetcher/model_bundles`` for the Vercel runtime.
    """
    root = Path(repo_root or Path(__file__).resolve().parents[3])
    providers: dict[tuple[str, str], Any] = {}

    task1_bundle = Path(os.environ.get("TASK1_BUNDLE_PATH") or
                        root / "src/live_fetcher/model_bundles/task1/coursework-v1/task1_bundle.joblib")
    task1_source = Path(os.environ.get("TASK1_SOURCE_ROOT") or root / "src")
    if task1_bundle.is_file() and task1_source.is_dir():
        providers[("task1", "intraday")] = Task1BundleAdapter(task1_bundle, task1_source)

    # The same-day Task 2 bundles are development-only and explicitly require
    # a production refit. Never expose them as a real-model provider.
    for horizon, env_prefix in (("next_day", "TASK2_NEXT_DAY"),):
        per_symbol: dict[str, Task2BundleAdapter] = {}
        for symbol in ("ADVANC", "KBANK"):
            default_path = root / "src/live_fetcher/model_bundles/task2/next_session" / f"{symbol}_logreg_all_history.joblib"
            path = Path(os.environ.get(f"{env_prefix}_{symbol}_BUNDLE") or default_path)
            if path.is_file():
                per_symbol[symbol] = Task2BundleAdapter(path)
        if len(per_symbol) == 2:
            providers[("task2", horizon)] = SymbolTask2Adapter(per_symbol)

    task3_source = Path(os.environ.get("TASK3_SOURCE_ROOT") or root)
    if (task3_source / "src/task3/deployment/predict.py").exists():
        providers[("task3", "intraday")] = Task3JsonAdapter(task3_source)
        providers[("task3", "next_day")] = Task3JsonAdapter(task3_source)
    return providers


def build_default_providers_safely(repo_root: str | Path | None = None) -> dict[tuple[str, str], Any]:
    """Return per-slot failures instead of aborting the whole due prediction run."""
    try:
        return build_default_providers(repo_root)
    except Exception as error:
        failure = FailedModelProvider(type(error).__name__)
        return {
            (task, horizon): failure
            for task in ("task1", "task2", "task3")
            for horizon in ("intraday", "next_day")
        }


def load_json_features(path: str | Path) -> dict[str, Any]:
    """Load an operator-supplied feature snapshot without executing code."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ModelAdapterError("feature snapshot must be a JSON object")
    return payload
