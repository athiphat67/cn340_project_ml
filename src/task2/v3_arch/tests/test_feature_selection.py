"""T: backward feature selection (RFE) seam for the v3 pipeline.

Covers the pure elimination driver, the train-only weighted-ranking proxy, the
single-seed/unweighted real-model scoring seam, subset restriction, and the
run_experiment integration with scoped, reusable selection caches.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from conftest import make_10m_fixture
from v3_arch import build_splits_30m, feature_selection as fsel, features as feats, pipeline
from v3_arch import run_experiment as re_mod
from v3_arch.config import load_config
from v3_arch.models import torch_training as tt

DAYS = [str(d.date()) for d in pd.bdate_range("2022-01-03", periods=90)]

_SELECTION = {
    "enabled": True,
    "proxy": "logistic",
    "proxy_params": {"max_iter": 1000},
    "step": 1,
    "min_features": 3,
    "threshold": 0.5,
    "seed": 42,
    "weighted_ranking": True,
    "cache": True,
}

_TRAINING = {
    "lr": 0.003,
    "weight_decay": 0.0001,
    "batch_size": 16,
    "max_epochs": 2,
    "patience": 1,
    "focal_gamma": 2.0,
    "scheduler": {"enabled": False, "t_0": 2, "t_mult": 2, "eta_min": 0.0},
}


def _combined_fixture(symbol: str = "KBANK", dates: list[str] | None = None, seed: int = 7) -> pd.DataFrame:
    dates = dates or DAYS
    df = make_10m_fixture(symbol, dates=dates, seed=seed)
    out = build_splits_30m.resample_30m(df)
    out["symbol"] = symbol
    n_train = int(len(dates) * 0.7)
    lookup = {
        d: ("train" if i < n_train else "valid")
        for i, d in enumerate(sorted(out["trade_date"].unique()))
    }
    out["split"] = out["trade_date"].map(lookup)
    return out


def _write_config(root: Path, symbol: str = "KBANK", with_selection: bool = True, selection_overrides: dict | None = None) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    split_dir = root / "splits"
    split_dir.mkdir(parents=True, exist_ok=True)
    combined = _combined_fixture(symbol)
    for name in ("train", "valid"):
        combined[combined["split"] == name].drop(columns=["split"]).to_parquet(
            split_dir / f"{name}.parquet", index=False
        )
    selection = dict(_SELECTION)
    if selection_overrides:
        selection.update(selection_overrides)
    cfg = {
        "pipeline_version": "v3",
        "data": {
            "interval": "30min",
            "timezone": "Asia/Bangkok",
            "symbols": [symbol],
            "split_dir": str(split_dir),
            "split_files": {"train": "train.parquet", "valid": "valid.parquet"},
        },
        "preprocessing": {"scaler": "quantile", "sample_weight_lambda": 0.05},
        "features": {"selection": selection} if with_selection else {},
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
        "training": dict(_TRAINING),
        "models": {
            "mlp": {"dropout": 0.1, "hidden_units": 16},
            "gru": {"seq_len": 5, "hidden_size": 8, "num_layers": 1},
        },
        "ensemble": {"size": 3, "seeds": [42, 43, 44]},
    }
    path = root / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def module_env(tmp_path_factory):
    return _write_config(tmp_path_factory.mktemp("v3_feat_sel"))


@pytest.fixture()
def assembled(module_env):
    cfg = load_config(module_env)
    return pipeline.assemble_symbol_dataset(cfg, "KBANK"), cfg


def _records_from(config_path: Path, symbol: str = "KBANK", model: str = "mlp") -> list[dict]:
    exp_dir = config_path.parent / "experiments"
    records = []
    for path in sorted(exp_dir.glob(f"*_{symbol}_{model}_v3.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
    return records


def _leaderboard_rows(config_path: Path):
    path = config_path.parent / "reports" / re_mod.LEADERBOARD_FILE
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    header = lines[0].split(",")
    return [dict(zip(header, line.split(","))) for line in lines[1:]]


class TestBackwardSelect:
    def test_full_pool_scored_first_and_stepwise(self):
        pool = ["a", "b", "c", "d", "e"]

        def score(subset):
            return float(50 - len(subset))

        def rank(subset):
            return list(subset)

        result = fsel.backward_select(pool, score, rank, step=1, min_features=1)
        assert [t["n_features"] for t in result["trace"]] == [5, 4, 3, 2, 1]
        assert result["trace"][0]["removed"] is None
        assert result["full_set_score"] == 45.0
        assert result["selected_score"] == 49.0
        assert result["selected_features"] == ["e"]

    def test_removes_lowest_ranked_feature(self):
        pool = ["a", "b", "c", "d"]
        order = {"a": 0, "b": 1, "c": 2, "d": 3}

        def score(subset):
            return 1.0

        def rank(subset):
            return sorted(subset, key=lambda f: order[f])

        result = fsel.backward_select(pool, score, rank, step=1, min_features=1)
        assert [t["removed"] for t in result["trace"][1:]] == [["a"], ["b"], ["c"]]

    def test_ties_favour_smaller_subset(self):
        pool = ["a", "b", "c"]

        def score(subset):
            return 0.9

        def rank(subset):
            return list(subset)

        result = fsel.backward_select(pool, score, rank, step=1, min_features=1)
        assert result["selected_features"] == ["c"]
        assert result["full_set_score"] == 0.9
        assert result["selected_score"] == 0.9

    def test_min_features_floor_respected(self):
        pool = ["a", "b", "c", "d", "e"]

        def score(subset):
            return -len(subset)

        def rank(subset):
            return list(subset)

        result = fsel.backward_select(pool, score, rank, step=1, min_features=3)
        assert [t["n_features"] for t in result["trace"]] == [5, 4, 3]
        assert result["selected_features"] == ["c", "d", "e"]

    def test_configuration_errors(self):
        def rank(subset):
            return list(subset)

        def score(subset):
            return 1.0

        with pytest.raises(ValueError):
            fsel.backward_select(["a", "b"], score, rank, min_features=3)
        with pytest.raises(ValueError):
            fsel.backward_select(["a", "b", "c"], score, rank, step=0)


class TestRanker:
    def test_ranker_order_matches_direct_train_fit(self):
        rng = np.random.default_rng(0)
        n = 40
        feat = pd.DataFrame(
            {
                "x": rng.normal(size=n),
                "noise": rng.normal(size=n),
                "weak": rng.normal(size=n) * 0.1,
            }
        )
        y = (feat["x"] + 0.05 * feat["weak"] > 0).astype(float)
        weights = np.ones(n)
        subset = list(feat.columns)

        for sample_weight in (weights, None):
            rank = fsel.make_ranker("logistic", {"max_iter": 1000}, feat, y, sample_weight)
            order = rank(subset)
            proxy = fsel.make_proxy("logistic", max_iter=1000).fit(
                feat.to_numpy(), y, sample_weight=sample_weight
            )
            ref = np.argsort(np.abs(proxy.coef_).ravel(), kind="stable")
            assert order == [subset[i] for i in ref]
        assert fsel.make_ranker("logistic", {"max_iter": 1000}, feat, y, weights)(subset)[0] in {"noise", "weak"}
        assert fsel.make_ranker("logistic", {"max_iter": 1000}, feat, y, weights)(subset)[-1] == "x"

    def test_weighted_ranking_reflects_weights(self):
        rng = np.random.default_rng(1)
        n = 80
        age = np.arange(n)
        recent_mask = age >= 40
        x_recent = rng.normal(size=n)
        x_old = rng.normal(size=n)
        y = np.where(recent_mask, (x_recent > 0).astype(float), (5 * x_old > 0).astype(float))
        feat = pd.DataFrame({"recent": x_recent, "old": x_old})
        weights = np.where(recent_mask, 1.0, 1e-9)

        order_w = fsel.make_ranker("logistic", {"max_iter": 2000}, feat, y, weights)(["recent", "old"])
        order_u = fsel.make_ranker("logistic", {"max_iter": 2000}, feat, y, None)(["recent", "old"])
        assert order_w[-1] == "recent"
        assert order_u[-1] == "old"
        assert order_w != order_u

    def test_unknown_proxy_raises(self):
        with pytest.raises(ValueError):
            fsel.make_proxy("random_forest")


class TestScoring:
    def test_mlp_scorer_returns_balanced_accuracy(self, assembled):
        built, cfg = assembled
        train = built["combine"].view("train")
        valid = built["combine"].view("valid")
        scorer = fsel.make_scorer(
            "mlp", train["X"], np.asarray(train["y"], dtype="float64"),
            valid["X"], np.asarray(valid["y"], dtype="float64"),
            cfg["models"]["mlp"], cfg["training"], seed=42, device="cpu",
        )
        bal = scorer(feats.enabled_features()[:6])
        assert 0.0 <= bal <= 1.0

    def test_gru_scorer_returns_balanced_accuracy(self, assembled):
        built, cfg = assembled
        train = built["combine"].view("train")
        valid = built["combine"].view("valid")
        scorer = fsel.make_scorer(
            "gru", train["X"], np.asarray(train["y"], dtype="float64"),
            valid["X"], np.asarray(valid["y"], dtype="float64"),
            cfg["models"]["gru"], cfg["training"], seed=42, device="cpu", seq_len=5,
        )
        bal = scorer(feats.enabled_features()[:6])
        assert 0.0 <= bal <= 1.0

    def test_threshold_cutoff_is_honored(self, assembled):
        # A threshold above the sigmoid range (>= 1.0) forces every prediction
        # to 0, giving balanced_accuracy exactly 0.5 for any two-class valid set.
        built, cfg = assembled
        train = built["combine"].view("train")
        valid = built["combine"].view("valid")
        scorer = fsel.make_scorer(
            "mlp", train["X"], np.asarray(train["y"], dtype="float64"),
            valid["X"], np.asarray(valid["y"], dtype="float64"),
            cfg["models"]["mlp"], cfg["training"], seed=42, device="cpu", threshold=1.0,
        )
        assert scorer(feats.enabled_features()[:6]) == pytest.approx(0.5)

    def test_gru_threshold_cutoff_is_honored(self, assembled):
        # Same invariant as the MLP judge: a threshold >= 1.0 forces all
        # predictions to 0, so balanced_accuracy is exactly 0.5.
        built, cfg = assembled
        train = built["combine"].view("train")
        valid = built["combine"].view("valid")
        scorer = fsel.make_scorer(
            "gru", train["X"], np.asarray(train["y"], dtype="float64"),
            valid["X"], np.asarray(valid["y"], dtype="float64"),
            cfg["models"]["gru"], cfg["training"], seed=42, device="cpu",
            seq_len=5, threshold=1.0,
        )
        assert scorer(feats.enabled_features()[:6]) == pytest.approx(0.5)

    def test_removal_order_is_invariant_to_validation(self, assembled):
        built, cfg = assembled
        removal_a = [t["removed"] for t in fsel.run_selection(cfg, built, "KBANK", "mlp", device="cpu")["trace"][1:]]
        combine = built["combine"]
        for idx in combine.splits["valid"]:
            combine.target.loc[idx] = 1.0 - combine.target.loc[idx]
        record_b = fsel.run_selection(cfg, built, "KBANK", "mlp", device="cpu")
        removal_b = [t["removed"] for t in record_b["trace"][1:]]
        assert removal_a == removal_b
        assert record_b["method"] == "backward_rfe"
        assert record_b["n_features_full"] == len(feats.enabled_features())

    def test_run_selection_record_metadata(self, assembled):
        built, cfg = assembled
        record = fsel.run_selection(cfg, built, "KBANK", "mlp", device="cpu")
        assert record["symbol"] == "KBANK"
        assert record["model"] == "mlp"
        assert record["proxy"] == "logistic"
        assert set(record["selected_features"]) <= set(feats.enabled_features())
        assert len(record["trace"]) == len(feats.enabled_features()) - record["min_features"] + 1
        assert record["metric"] == "balanced_accuracy"
        assert record["threshold"] == 0.5
        assert record["scoring_protocol"] == {"weighted": False, "ensemble_size": 1, "threshold": 0.5}
        assert "created_at" in record


class TestRestrictFeatureSubset:
    def test_restrict_shrinks_matrix_and_views(self, assembled):
        built, _ = assembled
        out = pipeline.restrict_feature_subset(built, ["r1", "r5", "gap"])
        assert out["feature_names"] == ["r1", "r5", "gap"]
        assert list(out["X"].columns) == ["r1", "r5", "gap"]
        for split in ("train", "valid"):
            assert out[split]["X"].shape[1] == 3
            assert out[split]["y"].shape[0] == out[split]["X"].shape[0]
            assert out[split]["weight"].shape[0] == out[split]["X"].shape[0]

    def test_unknown_feature_raises(self, assembled):
        built, _ = assembled
        with pytest.raises(ValueError):
            pipeline.restrict_feature_subset(built, ["r1", "nope"])


class TestRunExperimentSelection:
    def test_selection_run_records_and_restricts(self, module_env):
        assert re_mod.main(["--config", str(module_env), "--symbol", "KBANK", "--model", "mlp",
                            "--seed", "42", "--ensemble-size", "1"]) == 0
        record = _records_from(module_env)[0]
        sel = record["feature_selection"]
        assert sel["method"] == "backward_rfe"
        assert sel["selected_features"] == record["feature_names"]
        assert sel["n_features_selected"] == len(record["feature_names"])
        assert set(sel["selected_features"]) <= set(feats.enabled_features())
        assert len(sel["trace"]) == len(feats.enabled_features()) - sel["min_features"] + 1

        bundle = tt.load_bundle(record["bundle_path"])
        assert bundle["feature_names"] == record["feature_names"]
        scaler = tt.QuantileScaler.from_state(bundle["scaler"])
        assert scaler.transformer.n_features_in_ == len(record["feature_names"])

        rows = _leaderboard_rows(module_env)
        assert list(rows[0].keys()) == re_mod.LEADERBOARD_COLUMNS
        assert int(rows[0]["n_features"]) == len(record["feature_names"])
        assert rows[0]["selection_method"] == "backward_rfe"

    def test_cache_reuse_and_invalidation(self, tmp_path):
        config_path = _write_config(tmp_path, with_selection=True)
        args = ["--config", str(config_path), "--symbol", "KBANK", "--model", "mlp",
                "--seed", "42", "--ensemble-size", "1"]

        assert re_mod.main(args) == 0
        first = _records_from(config_path)[0]
        assert first["feature_selection"]["cache_hit"] is False

        assert re_mod.main(args) == 0
        records = _records_from(config_path)
        assert len(records) == 2
        second = records[-1]
        assert second["feature_selection"]["cache_hit"] is True
        assert second["feature_selection"]["created_at"] == first["feature_selection"]["created_at"]

        cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        cfg["training"]["lr"] = 0.005

        changed = config_path.with_name("config_changed.yaml")
        changed.write_text(yaml.safe_dump(cfg), encoding="utf-8")
        assert re_mod.main(["--config", str(changed), "--symbol", "KBANK", "--model", "mlp",
                            "--seed", "42", "--ensemble-size", "1"]) == 0
        third = _records_from(config_path)[-1]
        assert third["feature_selection"]["cache_hit"] is False
        assert third["feature_selection"]["created_at"] != first["feature_selection"]["created_at"]

    def test_cache_disabled_never_writes_or_reuses(self, tmp_path):
        config_path = _write_config(tmp_path, with_selection=True, selection_overrides={"cache": False})
        args = ["--config", str(config_path), "--symbol", "KBANK", "--model", "mlp",
                "--seed", "42", "--ensemble-size", "1"]

        assert re_mod.main(args) == 0
        assert re_mod.main(args) == 0
        records = _records_from(config_path)
        assert len(records) == 2
        assert all(rec["feature_selection"]["cache_hit"] is False for rec in records)

        cfg = load_config(config_path)
        assert not fsel.selection_cache_path(cfg, "KBANK", "mlp").is_file()

    def test_data_refresh_invalidates_cache(self, tmp_path):
        config_path = _write_config(tmp_path, with_selection=True)
        args = ["--config", str(config_path), "--symbol", "KBANK", "--model", "mlp",
                "--seed", "42", "--ensemble-size", "1"]

        assert re_mod.main(args) == 0
        first = _records_from(config_path)[0]
        assert first["feature_selection"]["cache_hit"] is False

        train_path = Path(tmp_path) / "splits" / "train.parquet"
        frame = pd.read_parquet(train_path)
        frame.at[frame.index[0], "high"] = float(frame.at[frame.index[0], "high"]) + 1.0
        frame.to_parquet(train_path, index=False)

        assert re_mod.main(args) == 0
        second = _records_from(config_path)[-1]
        assert second["feature_selection"]["cache_hit"] is False
        assert second["feature_selection"]["created_at"] != first["feature_selection"]["created_at"]

        assert re_mod.main(args) == 0
        third = _records_from(config_path)[-1]
        assert third["feature_selection"]["cache_hit"] is True

    def test_selection_disabled_preserves_full_features(self, tmp_path):
        config_path = _write_config(tmp_path, with_selection=False)
        assert re_mod.main(["--config", str(config_path), "--symbol", "KBANK", "--model", "mlp",
                            "--seed", "42", "--ensemble-size", "1"]) == 0
        record = _records_from(config_path)[0]
        assert record["feature_selection"] is None
        assert record["feature_names"] == feats.enabled_features()
        rows = _leaderboard_rows(config_path)
        assert rows[0]["selection_method"] == "none"