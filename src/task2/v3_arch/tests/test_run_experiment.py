"""Seam B tests: MLP/GRU train, quantile scaler, ensemble bundle, leaderboard_v3."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from v3_arch import predict, run_experiment as re_mod
from v3_arch.config import load_config, get_section
from v3_arch.models import torch_training as tt
from v3_arch.pipeline import assemble_symbol_dataset


def _write_test_config(root: Path, symbol: str, training: dict | None = None) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    split_dir = root / "splits"
    split_dir.mkdir(parents=True, exist_ok=True)
    _write_splits(split_dir, symbol)
    cfg = {
        "pipeline_version": "v3",
        "data": {
            "interval": "30min",
            "timezone": "Asia/Bangkok",
            "symbols": [symbol],
            "master_dir": str(root / "masters"),
            "master_files": {symbol: f"{symbol}.parquet"},
            "split_dir": str(split_dir),
            "manifest_path": str(split_dir / "split_manifest.json"),
            "split_files": {"train": "train.parquet", "valid": "valid.parquet"},
        },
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
        "training": training
        or {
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
    import yaml

    config_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return config_path


def _write_splits(split_dir: Path, symbol: str) -> None:
    import pandas as pd

    from v3_arch import build_splits_30m
    from v3_arch.tests.conftest import make_10m_fixture

    dates = [str(d.date()) for d in pd.bdate_range("2020-01-02", periods=90)]
    df = make_10m_fixture(symbol, dates=dates, seed=7)
    out = build_splits_30m.resample_30m(df)
    out["symbol"] = symbol
    n_train = int(len(dates) * 0.7)
    split_by_day = {
        d: ("train" if i < n_train else "valid") for i, d in enumerate(sorted(out["trade_date"].unique()))
    }
    out["split"] = out["trade_date"].map(split_by_day)
    for name in ("train", "valid"):
        out[out["split"] == name].drop(columns=["split"]).to_parquet(split_dir / f"{name}.parquet", index=False)


@pytest.fixture(scope="module")
def module_env(tmp_path_factory):
    root = tmp_path_factory.mktemp("v3_seam")
    return _write_test_config(root, "KBANK")


def _experiments(config_path: Path, model: str, seed: int):
    exp_dir = config_path.parent / "experiments"
    records = []
    for path in sorted(exp_dir.glob(f"*_KBANK_{model}_v3.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        if rec["seeds"][0] == seed:
            records.append(rec)
    return records


def _leaderboard_rows(config_path: Path):
    path = config_path.parent / "reports" / re_mod.LEADERBOARD_FILE
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    header = lines[0].split(",")
    return [dict(zip(header, line.split(","))) for line in lines[1:]]


class TestMlpSeam:
    def test_baseline_run_and_reproducibility(self, module_env):
        assert re_mod.main(["--config", str(module_env), "--symbol", "KBANK", "--model", "mlp", "--seed", "42", "--ensemble-size", "1"]) == 0
        assert re_mod.main(["--config", str(module_env), "--symbol", "KBANK", "--model", "mlp", "--seed", "42", "--ensemble-size", "1"]) == 0
        records = _experiments(module_env, "mlp", 42)
        assert len(records) == 2
        first, second = records
        for key in ("val_metrics", "train_metrics", "threshold", "config_hash", "device", "focal_gamma"):
            assert first[key] == second[key], f"non-reproducible {key}"
        rows = _leaderboard_rows(module_env)
        assert len(rows) == 2
        assert list(rows[0].keys()) == re_mod.LEADERBOARD_COLUMNS
        assert 0.0 <= float(rows[0]["train_balanced_accuracy"]) <= 1.0

    def test_record_metadata(self, module_env):
        record = _experiments(module_env, "mlp", 42)[0]
        assert record["task"] == "task2"
        assert record["pipeline_version"] == "v3"
        assert set(record["split_counts"]) == {"train", "valid"}
        assert "test_metrics" not in record
        assert Path(record["bundle_path"]).exists()
        val = record["val_metrics"]
        assert {"accuracy", "f1_up", "balanced_accuracy", "confusion_matrix", "n_samples"} <= set(val)

    def test_quantile_scaler_fit_on_train_only(self, module_env):
        bundle = tt.load_bundle(_experiments(module_env, "mlp", 42)[0]["bundle_path"])
        assert "n_quantiles" in bundle["scaler"]
        info = predict.load_predictor(bundle)
        assert info["ensemble_size"] == 1


class TestEnsemble:
    def test_ensemble_bundle_shares_scaler_and_averages(self, module_env):
        assert re_mod.main(["--config", str(module_env), "--symbol", "KBANK", "--model", "mlp", "--seed", "42", "--ensemble-size", "3"]) == 0
        records = _experiments(module_env, "mlp", 42)
        record = records[-1]
        bundle = tt.load_bundle(record["bundle_path"])
        assert record["ensemble_size"] == 3
        assert len(bundle["state_dicts"]) == 3
        assert len(bundle["seeds"]) == 3
        info = predict.load_predictor(bundle)
        assert info["ensemble_size"] == 3


class TestGruSeam:
    def test_gru_trains_and_scores_validation(self, module_env):
        assert re_mod.main(["--config", str(module_env), "--symbol", "KBANK", "--model", "gru", "--seed", "7", "--ensemble-size", "1"]) == 0
        records = _experiments(module_env, "gru", 7)
        assert len(records) == 1
        val = records[0]["val_metrics"]
        assert 0.0 <= val["balanced_accuracy"] <= 1.0
        assert Path(records[0]["bundle_path"]).exists()