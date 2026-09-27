"""Backward feature selection (RFE) for the v3 30-minute architecture.

Selection protocol (leakage-safe):
- The ranking proxy (LogisticRegression by default) is fitted on the **train
  split only**, optionally weighted by the dataset ``sample_weight`` (same
  recency / absolute-return weighting the torch trainers use).
- Each candidate subset is judged by the **real model** (MLP or GRU) trained
  single-seed and *unweighted* on the train split, then scored on the
  validation split with ``balanced_accuracy`` at a fixed configurable threshold
  (default 0.5). The fixed threshold keeps candidate scores comparable across
  iterations instead of letting a lucky swept threshold pick a subset.
- Elimination: start from every configured feature, drop the single
  lowest-ranked remaining feature per iteration (the proxy is refitted and
  re-ranked every iteration, classic RFE), and adopt a candidate whenever its
  validation score is >= the best so far so ties favour the smaller feature set.
  Scanning stops at ``min_features``; the adopted subset is the one whose
  best-scored subset had the highest validation balanced accuracy.
- The final production run retrains the ensemble (weighted sample weights and
  the evaluation threshold sweep) on the adopted subset.

The chosen subset is cached per (symbol, model) under a scoped config key; a
config change that can alter the selection (symbol, model config, training
settings, preprocessing, feature/selection block) invalidates the cache.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score

from .models import torch_training as tt
from .models.torch_gru import make_windows, train_gru
from .models.torch_mlp import train_mlp

METHOD = "backward_rfe"
_SUPPORTED_PROXIES = ("logistic",)


def make_proxy(proxy_name: str = "logistic", **params):
    """Build a fresh ranking estimator exposing ``coef_`` after fit.

    Only ``logistic`` is implemented; the proxy sits behind a config block so a
    non-linear proxy (e.g. a forest) can be added later without refactoring.
    """
    if proxy_name not in _SUPPORTED_PROXIES:
        raise ValueError(
            f"unknown selection proxy: '{proxy_name}' (implemented: {_SUPPORTED_PROXIES})"
        )
    return LogisticRegression(**params)


def make_ranker(
    proxy_name: str,
    proxy_params: dict,
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    sample_weight: np.ndarray | None,
):
    """Return ``rank(subset) -> subset ordered ascending importance (drop-first)``.

    A fresh proxy is fitted on the ``subset`` columns of ``X_train`` on every
    call, so rankings are recomputed from **train rows only** at each RFE
    iteration. ``sample_weight`` is applied when ``weighted_ranking`` is on.
    """

    def rank(subset: list[str]) -> list[str]:
        proxy = make_proxy(proxy_name, **proxy_params)
        X = X_train[list(subset)].to_numpy(dtype="float64")
        proxy.fit(X, y_train, sample_weight=sample_weight)
        importance = np.abs(np.asarray(proxy.coef_).ravel())
        order = np.argsort(importance, kind="stable")
        return [subset[i] for i in order]

    return rank


def make_scorer(
    model: str,
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    X_valid: pd.DataFrame,
    y_valid: np.ndarray,
    model_cfg: dict,
    training_cfg: dict,
    seed: int,
    device: str | None = None,
    seq_len: int = 20,
    threshold: float = 0.5,
):
    """Return ``score(subset) -> validation balanced_accuracy @ ``threshold````.

    The subset is judged by the real model trained single-seed and unweighted on
    the train split (the scaler is re-fitted on train each call). Predictions
    are thresholded at a fixed ``threshold`` so candidates stay comparable.
    """

    def score(subset: list[str]) -> float:
        cols = list(subset)
        Xtr = X_train[cols].to_numpy(dtype="float64")
        Xva = X_valid[cols].to_numpy(dtype="float64")
        resolved = tt.resolve_device(device)
        if model == "mlp":
            net, bundle = train_mlp(
                Xtr, y_train, None, Xva, y_valid, None,
                {"training": training_cfg, **model_cfg},
                seed, feature_names=cols, device=device,
            )
            scaler = tt.QuantileScaler.from_state(bundle["scaler"])
            proba = tt.predict_proba_up(net, scaler.transform(Xva), resolved)
            true = y_valid.astype(int)
        else:
            win_tr_X, win_tr_y, _ = make_windows(Xtr, y_train, None, seq_len)
            win_va_X, win_va_y, _ = make_windows(Xva, y_valid, None, seq_len)
            net, bundle = train_gru(
                win_tr_X, win_tr_y, None, win_va_X, win_va_y, None,
                {"training": training_cfg, **model_cfg},
                seed, feature_names=cols, device=device,
            )
            scaler = tt.QuantileScaler.from_state(bundle["scaler"])
            scaled = scaler.transform(win_va_X.reshape(-1, win_va_X.shape[-1])).reshape(win_va_X.shape)
            proba = tt.predict_proba_up(net, scaled, resolved)
            true = win_va_y.astype(int)
        pred = (proba >= threshold).astype(int)
        return float(balanced_accuracy_score(true, pred))

    return score


def backward_select(
    feature_names: list[str],
    score,
    rank,
    step: int = 1,
    min_features: int = 3,
) -> dict:
    """Backward feature elimination; returns the selection record and trace.

    Scoring is ``score(subset)``; removal order is ``rank(subset)`` (ascending
    importance, first element dropped). A candidate replaces the best subset
    whenever its score is >= the best so far, so ties favour fewer features.
    Returns ``selected_features``, ``full_set_score``, ``selected_score`` and the
    full per-iteration ``trace``.
    """
    feature_names = list(feature_names)
    if step < 1:
        raise ValueError("step must be >= 1")
    if min_features < 1:
        raise ValueError("min_features must be >= 1")
    if len(feature_names) < min_features:
        raise ValueError(
            f"min_features={min_features} exceeds feature pool size {len(feature_names)}"
        )

    current = feature_names
    trace: list[dict] = []
    best_score = score(current)
    best_features = list(current)
    trace.append(
        {
            "iteration": 0,
            "n_features": len(current),
            "removed": None,
            "selected": list(current),
            "val_balanced_accuracy": best_score,
        }
    )

    while len(current) - step >= min_features:
        dropped = rank(current)[:step]
        dropped_set = set(dropped)
        candidate = [f for f in current if f not in dropped_set]
        candidate_score = score(candidate)
        trace.append(
            {
                "iteration": len(trace),
                "n_features": len(candidate),
                "removed": dropped,
                "selected": list(candidate),
                "val_balanced_accuracy": candidate_score,
            }
        )
        if candidate_score >= best_score:
            best_score = candidate_score
            best_features = list(candidate)
        current = candidate

    return {
        "method": METHOD,
        "selected_features": best_features,
        "full_set_score": trace[0]["val_balanced_accuracy"],
        "selected_score": best_score,
        "n_features_full": len(feature_names),
        "n_features_selected": len(best_features),
        "trace": trace,
    }


def selection_config(cfg: dict) -> dict:
    return (cfg.get("features", {}) or {}).get("selection", {}) or {}


def scoped_cache_key(cfg: dict, symbol: str, model: str, device: str | None = None) -> str:
    """Stable key over the config + data aspects that change the selection outcome.

    Scope: symbol, model, the features/selection block, training settings, the
    model's own hyperparameters, preprocessing (scaler + sample-weight decay),
    the data section (split layout), the raw content of every configured split
    file (so refreshing the splits invalidates a stale selection), and the
    compute device (judge trajectories differ between cpu and gpu).
    """
    payload = {
        "symbol": symbol,
        "model": model,
        "device": device or "cpu",
        "features": cfg.get("features", {}),
        "training": cfg.get("training", {}),
        "model_cfg": (cfg.get("models", {}) or {}).get(model, {}),
        "preprocessing": cfg.get("preprocessing", {}),
        "data": cfg.get("data", {}),
        "data_files": _split_digests(cfg),
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _split_digests(cfg: dict) -> dict:
    """Streaming sha256 of every configured split file, keyed by split name."""
    data = cfg.get("data", {}) or {}
    split_dir = Path(data.get("split_dir", ""))
    split_files = data.get("split_files", {}) or {}
    digests = {}
    for name in sorted(split_files):
        path = split_dir / str(split_files[name])
        digest = hashlib.sha256()
        try:
            with open(path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 16), b""):
                    digest.update(chunk)
        except OSError:
            digest.update(b"<missing>")
        digests[name] = digest.hexdigest()
    return digests


def selection_cache_path(cfg: dict, symbol: str, model: str) -> Path:
    paths = cfg.get("paths", {}) or {}
    return Path(paths.get("reports_dir", "reports")) / f"feature_selection_{symbol}_{model}.json"


def load_selection_cache(path: str | Path, expected_key: str) -> dict | None:
    """Return the cached record only when its stored key matches ``expected_key``."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return None
    record = data.get("record")
    if data.get("key") != expected_key or not isinstance(record, dict):
        return None
    return record


def write_selection_cache(path: str | Path, key: str, record: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"key": key, "record": record}, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def run_selection(
    cfg: dict,
    built: dict,
    symbol: str,
    model: str,
    device: str | None = None,
) -> dict:
    """Run backward selection for one (symbol, model) and return its record."""
    if model not in ("mlp", "gru"):
        raise ValueError(f"unsupported model for selection: '{model}'")
    sel = selection_config(cfg)
    model_cfg = dict((cfg.get("models", {}) or {}).get(model, {}))
    training_cfg = dict(cfg.get("training", {}) or {})
    seq_len = int(model_cfg.get("seq_len", 20))
    step = int(sel.get("step", 1))
    min_features = int(sel.get("min_features", 3))
    threshold = float(sel.get("threshold", 0.5))
    proxy_name = sel.get("proxy", "logistic")
    proxy_params = dict(sel.get("proxy_params", {}) or {})
    weighted_ranking = bool(sel.get("weighted_ranking", True))
    seed = int(sel.get("seed", 42))

    train_view = built["combine"].view("train")
    valid_view = built["combine"].view("valid")
    y_train = np.asarray(train_view["y"], dtype="float64")
    y_valid = np.asarray(valid_view["y"], dtype="float64")
    w_train = np.asarray(train_view["weight"], dtype="float64")

    rank = make_ranker(
        proxy_name, proxy_params, train_view["X"], y_train,
        w_train if weighted_ranking else None,
    )
    score = make_scorer(
        model, train_view["X"], y_train, valid_view["X"], y_valid,
        model_cfg, training_cfg, seed, device=device, seq_len=seq_len, threshold=threshold,
    )

    record = backward_select(
        list(built["feature_names"]), score, rank, step=step, min_features=min_features
    )
    record.update(
        {
            "symbol": symbol,
            "model": model,
            "proxy": proxy_name,
            "proxy_params": proxy_params,
            "step": step,
            "min_features": min_features,
            "metric": "balanced_accuracy",
            "threshold": threshold,
            "seed": seed,
            "weighted_ranking": weighted_ranking,
            "scoring_protocol": {"weighted": False, "ensemble_size": 1, "threshold": threshold},
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    )
    return record