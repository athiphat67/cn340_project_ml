"""P4.5/P5 runner tests: leaderboard schema, experiment records, reproducibility."""

import json
from pathlib import Path

import pytest

from conftest import build_split_env, make_test_config
from v2_arch.run_experiment import LEADERBOARD_COLUMNS, LEADERBOARD_FILE, main as run_main


@pytest.fixture(scope="module")
def module_env(tmp_path_factory):
    root = tmp_path_factory.mktemp("experiments_env")
    env = build_split_env(root, symbol="KBANK", seed=11)
    return make_test_config(root, env)


def _read_leaderboard(cfg_path: Path):
    path = cfg_path.parent / "reports" / LEADERBOARD_FILE
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    header = lines[0].split(",")
    rows = [dict(zip(header, line.split(","))) for line in lines[1:]]
    return rows


def _experiment_records(cfg_path: Path, model: str, seed: int):
    exp_dir = cfg_path.parent / "experiments"
    records = []
    for path in sorted(exp_dir.glob(f"*_KBANK_{model}_v2.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["seed"] == seed:
            records.append(record)
    return records


class TestMlpRun:
    def test_reproducible_same_seed(self, module_env):
        assert run_main(["--config", str(module_env), "--symbol", "KBANK", "--model", "mlp", "--seed", "42"]) == 0
        assert run_main(["--config", str(module_env), "--symbol", "KBANK", "--model", "mlp", "--seed", "42"]) == 0
        records = _experiment_records(module_env, "mlp", 42)
        assert len(records) == 2
        first, second = records
        for key in ("val_metrics", "train_metrics", "train_up_share", "config_hash", "device", "threshold"):
            assert first[key] == second[key], f"non-reproducible {key}"

        rows = _read_leaderboard(module_env)
        assert len(rows) == 2
        assert list(rows[0].keys()) == LEADERBOARD_COLUMNS
        assert rows[0]["val_balanced_accuracy"] == rows[1]["val_balanced_accuracy"]
        assert rows[0]["train_balanced_accuracy"] == rows[1]["train_balanced_accuracy"]
        assert rows[0]["val_threshold"] == rows[1]["val_threshold"]
        assert 0.0 <= float(rows[0]["train_balanced_accuracy"]) <= 1.0

    def test_experiment_record_metadata(self, module_env):
        records = _experiment_records(module_env, "mlp", 42)
        record = records[0]
        assert record["task"] == "task2"
        assert record["pipeline_version"] == "v2"
        assert record["symbol"] == "KBANK"
        assert record["feature_groups_enabled"]
        assert set(record["split_windows"]) == {"train", "valid", "test"}
        assert set(record["split_counts"]) == {"train", "valid", "test"}
        assert Path(record["bundle_path"]).exists()
        assert len(record["git_commit"]) >= 7

        val = record["val_metrics"]
        assert {"accuracy", "f1_up", "balanced_accuracy", "confusion_matrix", "n_samples"} <= set(val)
        assert val["n_samples"] > 0

        assert "threshold" in record
        assert 0.30 <= record["threshold"] <= 0.70
        assert "pos_weight" in record

    def test_bakeoff_never_touches_test_split(self, module_env):
        records = _experiment_records(module_env, "mlp", 42)
        record = records[0]
        assert "test_metrics" not in record, "test metrics must not be recorded in the bake-off"
        assert {"train_metrics", "val_metrics"} <= set(record)
        assert "test_balanced_accuracy" not in LEADERBOARD_COLUMNS
        assert {"train_balanced_accuracy", "val_balanced_accuracy"} <= set(LEADERBOARD_COLUMNS)


class TestGruRun:
    def test_gru_trains_and_scores_validation(self, module_env):
        assert run_main(["--config", str(module_env), "--symbol", "KBANK", "--model", "gru", "--seed", "7"]) == 0
        records = _experiment_records(module_env, "gru", 7)
        assert len(records) == 1
        metrics = records[0]["val_metrics"]
        assert 0.0 <= metrics["balanced_accuracy"] <= 1.0
        assert Path(records[0]["bundle_path"]).exists()
        assert "threshold" in records[0]


class TestUnimplementedModels:
    @pytest.mark.parametrize("model", ["logreg", "majority", "lgbm"])
    def test_clean_error_for_pending_builders(self, module_env, model):
        with pytest.raises(SystemExit):
            run_main(["--config", str(module_env), "--symbol", "KBANK", "--model", model])
