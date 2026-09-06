"""Walk-forward (sliding window) evaluation for the v3 architecture.

This module runs a leakage-safe 3-fold walk-forward test of the MLP candidate
over the full chronological per-symbol series:

- Each fold validates on a non-overlapping chronological block.
- The training window is a **fixed width** (``train_frac`` of the total series)
  that **slides forward** across folds, dropping the oldest days each time.
- Features are recomputed per fold over that fold's visible history only, the
  ``QuantileScaler`` is fit on the training subset only, and the decision
  threshold is selected on the validation subset -- preserving chronological
  ordering and never mixing validation rows into fitted preprocessing.

A CSV is written to ``reports/sliding_window_results_v3.csv`` with one row per
symbol per fold (train/val date ranges, sizes, threshold, validation and
training metrics), per-symbol mean rows, and a grand mean row.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
import pandas as pd

from . import dataset as ds_mod
from . import features as feats
from . import sample_weight as sw
from . import target as target_mod
from .config import config_hash, get_section, load_config
from .evaluate import evaluate
from .models import torch_training as tt
from .models.torch_mlp import train_mlp
from .run_experiment import _choose_threshold, git_commit

N_FOLDS = 3
RESULTS_COLUMNS = [
    "fold",
    "symbol",
    "train_start",
    "train_end",
    "val_start",
    "val_end",
    "n_train",
    "n_val",
    "threshold",
    "val_balanced_accuracy",
    "val_accuracy",
    "val_f1_up",
    "train_balanced_accuracy",
    "train_accuracy",
    "config_hash",
    "commit",
]


def walk_forward_day_splits(days: list, n_folds: int, train_frac: float, val_frac: float) -> list[dict]:
    """Chronological fixed-width sliding-train / rolling-valid fold boundaries.

    The training window is a **fixed** ``int(round(n * train_frac))`` days placed
    immediately before each fold's validation block, so it slides forward across
    folds and drops the oldest days. The tail after the first training window is
    partitioned into ``n_folds`` contiguous, non-overlapping validation chunks
    (remainder spread across the earlier folds); fold ``i`` trains on
    ``days[train_start_i : val_start_i]`` and validates on its own chunk. The
    training window never sees the fold's validation rows.
    """
    days = sorted(days)
    n = len(days)
    train_size = int(round(n * train_frac))
    if train_size <= 0 or train_size >= n:
        raise ValueError("training window must lie strictly inside the series")
    tail = n - train_size
    if tail < n_folds:
        raise ValueError(f"data too short for {n_folds} folds (only {tail} days after training window)")
    base = tail // n_folds
    rem = tail % n_folds
    chunk_sizes = [base + (1 if i < rem else 0) for i in range(n_folds)]

    folds = []
    start = train_size
    for i, size in enumerate(chunk_sizes):
        end = start + size
        train = days[start - train_size:start]
        valid = days[start:end]
        if not train or not valid or (set(train) & set(valid)):
            raise ValueError(f"invalid fold {i + 1} boundaries")
        folds.append({"train": train, "valid": valid, "fold": i + 1})
        start = end
    return folds


def build_fold_dataset(combined: pd.DataFrame, symbol: str, fold_days: dict, lam: float) -> dict:
    """Assemble leakage-safe features/target/weights for one fold's span.

    Features are computed over the whole fold span (train + valid days) so
    validation rows have defined rolling features, but the returned ``train`` /
    ``valid`` arrays are separated chronologically and the caller fits any
    learned preprocessing on ``train`` only.
    """
    span = set(fold_days["train"]) | set(fold_days["valid"])
    sub = combined[
        (combined["symbol"] == symbol) & (combined["trade_date"].isin(span))
    ].sort_values(["trade_date", "timestamp"], kind="stable").reset_index(drop=True)

    daily = feats.build_cutoff_daily(sub)
    label = feats.build_cutoff_label(sub)
    X = feats.build_features(daily)
    y = target_mod.build_target(daily, label)
    set_return = target_mod.daily_set_return(daily, label)
    weight = sw.sample_weight_from_dates(
        set_return, pd.to_datetime(daily["trade_date"]), lam=lam
    )

    valid_rows = ds_mod.feats_enabled_mask(X) & y.notna().to_numpy() & weight.notna().to_numpy()
    daily = daily.loc[valid_rows].reset_index(drop=True)
    X = X.loc[valid_rows].reset_index(drop=True)
    y = y.loc[valid_rows].reset_index(drop=True)
    weight = weight.loc[valid_rows].reset_index(drop=True)

    def _slice(day_set: set) -> dict:
        mask = daily["trade_date"].isin(day_set).to_numpy()
        idx = daily.index[mask]
        return {
            "X": X.loc[idx].to_numpy(dtype="float64"),
            "y": y.loc[idx].to_numpy(dtype="float64"),
            "weight": weight.loc[idx].to_numpy(dtype="float64"),
            "dates": daily["trade_date"].loc[idx].astype(str).to_numpy(),
        }

    return {
        "feature_names": list(X.columns),
        "train": _slice(set(fold_days["train"])),
        "valid": _slice(set(fold_days["valid"])),
    }


def run_sliding_window(
    config_path: str,
    symbol: str,
    model: str = "mlp",
    device: str | None = None,
    seed: int | None = None,
    report_step=None,
) -> list[dict]:
    """Run a 3-fold walk-forward evaluation of ``model`` for one symbol.

    Returns the list of per-fold result records. Writes the results CSV via
    ``write_results_csv``.
    """
    if model != "mlp":
        raise NotImplementedError(f"sliding window currently supports only 'mlp', got '{model}'")
    cfg = load_config(config_path)
    data_cfg = get_section(cfg, "data")
    symbols = [str(s) for s in data_cfg["symbols"]]
    if symbol not in symbols:
        raise ValueError(f"symbol '{symbol}' not in configured symbols {symbols}")

    lam = float(cfg["preprocessing"].get("sample_weight_lambda", 0.01))
    version = str(cfg.get("pipeline_version", "v3"))
    train_frac = float(get_section(cfg, "splits")["train_frac"])
    val_frac = float(get_section(cfg, "splits")["val_frac"])
    base_seed = seed if seed is not None else int(cfg.get("seed", 42))
    resolved = str(tt.resolve_device(device))

    training_cfg = dict(get_section(cfg, "training"))
    model_cfg = dict(get_section(get_section(cfg, "models"), model))

    combined = ds_mod.load_combined(data_cfg["split_dir"], data_cfg["split_files"])
    days = sorted(
        pd.unique(combined[combined["symbol"] == symbol]["trade_date"]).tolist()
    )
    folds = walk_forward_day_splits(days, N_FOLDS, train_frac, val_frac)

    results = []
    for fold in folds:
        fds = build_fold_dataset(combined, symbol, fold, lam)
        m, bundle = train_mlp(
            fds["train"]["X"], fds["train"]["y"], fds["train"]["weight"],
            fds["valid"]["X"], fds["valid"]["y"], fds["valid"]["weight"],
            {"training": training_cfg, **model_cfg},
            base_seed, feature_names=fds["feature_names"], device=device, report_step=report_step,
        )
        scaler = tt.QuantileScaler.from_state(bundle["scaler"])
        train_proba = tt.predict_proba_up(m, scaler.transform(fds["train"]["X"]), tt.resolve_device(device))
        valid_proba = tt.predict_proba_up(m, scaler.transform(fds["valid"]["X"]), tt.resolve_device(device))

        threshold, val_metrics = _choose_threshold(cfg, fds["valid"]["y"], valid_proba)
        train_metrics = evaluate(fds["train"]["y"], train_proba, threshold=threshold)

        results.append(
            {
                "fold": fold["fold"],
                "symbol": symbol,
                "model": model,
                "train_start": str(fold["train"][0]),
                "train_end": str(fold["train"][-1]),
                "val_start": str(fold["valid"][0]),
                "val_end": str(fold["valid"][-1]),
                "n_train": int(len(fds["train"]["y"])),
                "n_val": int(len(fds["valid"]["y"])),
                "threshold": float(threshold),
                "train_balanced_accuracy": train_metrics["balanced_accuracy"],
                "train_accuracy": train_metrics["accuracy"],
                "val_balanced_accuracy": val_metrics["balanced_accuracy"],
                "val_accuracy": val_metrics["accuracy"],
                "val_f1_up": val_metrics["f1_up"],
                "config_hash": config_hash(cfg),
                "commit": git_commit(),
                "pipeline_version": version,
                "seed": base_seed,
                "device": resolved,
            }
        )

    return results


def write_results_csv(results: list[dict], path: str | Path) -> Path:
    """Write per-fold rows, per-symbol mean rows, and a grand mean row to ``path``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    symbols_seen = []
    seen = set()
    for r in results:
        base = {c: r.get(c) for c in RESULTS_COLUMNS}
        base["fold"] = f"fold_{r['fold']}"
        rows.append(base)
        if r["symbol"] not in seen:
            symbols_seen.append(r["symbol"])
            seen.add(r["symbol"])

    for sym in symbols_seen:
        sym_rows = [r for r in results if r["symbol"] == sym]
        mean = {c: "" for c in RESULTS_COLUMNS}
        mean["fold"] = f"mean_{sym}"
        mean["symbol"] = sym
        for col in ("val_balanced_accuracy", "val_accuracy", "val_f1_up"):
            mean[col] = f"{np.mean([r[col] for r in sym_rows]):.6f}"
        rows.append(mean)

    grand_mean = {c: "" for c in RESULTS_COLUMNS}
    grand_mean["fold"] = "mean"
    grand_mean["symbol"] = "all"
    for col in ("val_balanced_accuracy", "val_accuracy", "val_f1_up"):
        grand_mean[col] = f"{np.mean([r[col] for r in results]):.6f}"
    rows.append(grand_mean)

    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULTS_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="v3 walk-forward sliding window test")
    parser.add_argument("--config", default=None)
    parser.add_argument("--symbol", default=None, help="symbol to run (default: all configured symbols)")
    parser.add_argument("--model", default="mlp", choices=["mlp"])
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--device", default=None)
    args = parser.parse_args(argv)

    config_path = args.config or str(Path(__file__).with_name("config_task2_v3.yaml"))
    cfg = load_config(config_path)
    reports_dir = Path(get_section(cfg, "paths")["reports_dir"])
    version = str(cfg.get("pipeline_version", "v3"))

    all_symbols = [str(s) for s in get_section(cfg, "data")["symbols"]]
    symbols = [args.symbol] if args.symbol else all_symbols
    if args.symbol and args.symbol not in all_symbols:
        raise ValueError(f"symbol '{args.symbol}' not in configured symbols {all_symbols}")

    all_results = []
    for sym in symbols:
        print(f"--- {sym} ---")
        results = run_sliding_window(config_path, sym, args.model, args.device, args.seed)
        all_results.extend(results)
        for r in results:
            print(
                f"  fold {r['fold']}: val=[{r['val_start']}..{r['val_end']}] "
                f"threshold={r['threshold']:.4f} | val_balanced_accuracy={r['val_balanced_accuracy']:.4f} "
                f"| val_accuracy={r['val_accuracy']:.4f}"
            )

    out_path = write_results_csv(all_results, reports_dir / f"sliding_window_results_{version}.csv")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
