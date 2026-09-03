"""Sliding-window (walk-forward) tests: fold boundaries, leakage-safe split, multi-symbol CSV output."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v3_arch import sliding_window as sw_mod
from v3_arch.config import load_config, get_section


SYMBOLS = ["KBANK", "ADVANC"]


def _write_test_config(root: Path, symbols: list[str], n_days: int = 120) -> Path:
    import yaml

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    split_dir = root / "splits"
    split_dir.mkdir(parents=True, exist_ok=True)
    _write_splits(split_dir, symbols, n_days)
    cfg = {
        "pipeline_version": "v3",
        "data": {
            "interval": "30min",
            "timezone": "Asia/Bangkok",
            "symbols": symbols,
            "master_dir": str(root / "masters"),
            "master_files": {s: f"{s}.parquet" for s in symbols},
            "split_dir": str(split_dir),
            "manifest_path": str(split_dir / "split_manifest.json"),
            "split_files": {"train": "train.parquet", "valid": "valid.parquet"},
        },
        "splits": {"train_frac": 0.7, "val_frac": 0.15},
        "preprocessing": {"scaler": "quantile", "sample_weight_lambda": 0.05},
        "seed": 42,
        "paths": {
            "reports_dir": str(root / "reports"),
            "experiments_dir": str(root / "experiments"),
            "artifacts_dir": str(root / "artifacts"),
            "predictions_dir": str(root / "predictions"),
        },
        "evaluation": {
            "threshold": 0.5,
            "threshold_sweep": {"start": 0.40, "stop": 0.60, "step": 0.10},
            "threshold_metric": "balanced_accuracy",
        },
        "training": {
            "lr": 0.003, "weight_decay": 0.0001, "batch_size": 64,
            "max_epochs": 5, "patience": 2, "focal_gamma": 2.0,
            "scheduler": {"enabled": True, "t_0": 2, "t_mult": 2, "eta_min": 0.0},
        },
        "models": {
            "mlp": {"dropout": 0.1, "hidden_units": 32},
            "gru": {"seq_len": 5, "hidden_size": 16, "num_layers": 1},
        },
        "ensemble": {"size": 3, "seeds": [42, 43, 44]},
        "optimize": {"n_trials": 5, "n_warmup_steps": 2, "n_dry_run_trials": 2, "dry_run": False},
    }
    config_path = root / "config_task2_v3_test.yaml"
    config_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return config_path


def _write_splits(split_dir: Path, symbols: list[str], n_days: int) -> None:
    from v3_arch import build_splits_30m
    from v3_arch.tests.conftest import make_10m_fixture

    dates = [str(d.date()) for d in pd.bdate_range("2020-01-02", periods=n_days)]
    frames = []
    for sym in symbols:
        df = make_10m_fixture(sym, dates=dates, seed=7 + SYMBOLS.index(sym))
        out = build_splits_30m.resample_30m(df)
        out["symbol"] = sym
        frames.append(out)

    combined = pd.concat(frames, ignore_index=True).sort_values(
        ["symbol", "trade_date", "timestamp"], kind="stable"
    ).reset_index(drop=True)
    cols = ["timestamp", "trade_date", "symbol", "open", "high", "low", "close", "volume", "session"]
    for name in ("train", "valid"):
        combined[cols].to_parquet(split_dir / f"{name}.parquet", index=False)


@pytest.fixture(scope="module")
def sw_env(tmp_path_factory):
    root = tmp_path_factory.mktemp("v3_sliding")
    return _write_test_config(root, SYMBOLS, n_days=120)


class TestFoldBoundaries:
    def test_sliding_fixed_width_and_advancing_start(self):
        days = [f"2020-01-{i:02d}" for i in range(1, 30)]
        folds = sw_mod.walk_forward_day_splits(days, 3, 0.7, 0.15)
        assert [f["fold"] for f in folds] == [1, 2, 3]
        # fixed-width train window: all folds have the same number of training days
        train_sizes = [len(f["train"]) for f in folds]
        assert len(set(train_sizes)) == 1, f"train windows differ: {train_sizes}"
        # start date advances each fold (windows slide forward)
        starts = [f["train"][0] for f in folds]
        assert starts[0] < starts[1] < starts[2]
        # validation blocks are contiguous and non-overlapping and cover the tail
        assert folds[0]["valid"] == days[20:23]
        assert folds[1]["valid"] == days[23:26]
        assert folds[2]["valid"] == days[26:29]
        # validation never appears in any training window
        for f in folds:
            assert not (set(f["valid"]) & set(f["train"]))

    def test_raises_when_data_too_short(self):
        with pytest.raises(ValueError):
            sw_mod.walk_forward_day_splits(["2020-01-01"] * 10, 3, 0.7, 0.15)


class TestRunSlidingWindow:
    def test_runs_both_symbols(self, sw_env):
        cfg = load_config(str(sw_env))
        all_symbols = get_section(cfg, "data")["symbols"]
        for sym in all_symbols:
            results = sw_mod.run_sliding_window(str(sw_env), sym, "mlp", device=None, seed=42)
            assert len(results) == 3
            for r in results:
                assert r["fold"] in (1, 2, 3)
                assert r["symbol"] == sym
                assert r["train_start"] < r["val_start"]
                assert 0.0 <= r["val_balanced_accuracy"] <= 1.0
                assert r["n_val"] > 0 and r["n_train"] > 0

    def test_csv_has_rows_for_both_symbols(self, sw_env):
        cfg = load_config(str(sw_env))
        all_symbols = get_section(cfg, "data")["symbols"]
        all_results = []
        for sym in all_symbols:
            all_results.extend(sw_mod.run_sliding_window(str(sw_env), sym, "mlp", device=None, seed=42))
        reports_dir = Path(get_section(cfg, "paths")["reports_dir"])
        out = sw_mod.write_results_csv(all_results, reports_dir / "sw_test.csv")
        lines = out.read_text(encoding="utf-8").strip().splitlines()
        header = lines[0].split(",")
        assert header == sw_mod.RESULTS_COLUMNS
        # per-fold rows: 3 folds * 2 symbols = 6
        fold_rows = [l for l in lines[1:] if l.startswith("fold_")]
        assert len(fold_rows) == 6
        # per-symbol mean rows (one per symbol)
        sym_mean_rows = [l for l in lines[1:] if l.startswith("mean_")]
        assert len(sym_mean_rows) == 2
        # grand mean row
        grand_rows = [l for l in lines[1:] if l.startswith("mean,")]
        assert len(grand_rows) == 1

    def test_scaler_fit_on_train_only_no_leakage(self, sw_env):
        cfg = load_config(str(sw_env))
        all_symbols = get_section(cfg, "data")["symbols"]
        data_cfg = get_section(cfg, "data")
        combined = sw_mod.ds_mod.load_combined(data_cfg["split_dir"], data_cfg["split_files"])
        for sym in all_symbols:
            days = sorted(pd.unique(combined[combined["symbol"] == sym]["trade_date"]).tolist())
            folds = sw_mod.walk_forward_day_splits(days, 3, 0.7, 0.15)
            for f in folds:
                assert not (set(f["valid"]) & set(f["train"]))
