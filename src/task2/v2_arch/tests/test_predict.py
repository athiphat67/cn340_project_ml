"""P5 prediction path tests: required columns, cutoff stamp, append-only CSV."""

import csv
from pathlib import Path

import pytest

from conftest import build_split_env, make_test_config
from v2_arch.config import load_config
from v2_arch.predict import PREDICTION_COLUMNS, latest_bundle, predict_latest
from v2_arch.run_experiment import main as run_main


def _prepare(tmp_path: Path, model: str) -> object:
    env = build_split_env(tmp_path, symbol="KBANK", seed=17)
    config_path = make_test_config(tmp_path, env)
    assert run_main(["--config", str(config_path), "--symbol", "KBANK", "--model", model, "--seed", "3"]) == 0
    return load_config(config_path)


class TestPredictLatest:
    @pytest.mark.parametrize("model", ["mlp", "gru"])
    def test_appends_record_with_required_columns(self, tmp_path, model):
        cfg = _prepare(tmp_path, model)
        record = predict_latest(cfg)

        assert set(record) >= set(PREDICTION_COLUMNS)
        assert record["task"] == "task2"
        assert record["symbol"] == "KBANK"
        assert record["model_name"] == f"torch_{model}"
        assert 0.0 <= float(record["proba_up"]) <= 1.0
        assert record["pred_label"] in (0, 1)
        assert record["date"] == record["cutoff_ts"][:10]

        csv_path = Path(record["csv_path"])
        with open(csv_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        assert rows[0] == PREDICTION_COLUMNS
        assert len(rows) == 2

    def test_second_call_appends_without_rewriting(self, tmp_path):
        cfg = _prepare(tmp_path, "mlp")
        first = predict_latest(cfg)
        csv_path = Path(first["csv_path"])
        before = csv_path.read_text(encoding="utf-8")

        second = predict_latest(cfg)
        after = csv_path.read_text(encoding="utf-8")

        assert after.startswith(before)
        with open(csv_path, newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        assert len(rows) == 3
        assert ",".join(rows[1]) == before.strip().splitlines()[1]

    def test_latest_bundle_picks_newest_file(self, tmp_path):
        cfg = _prepare(tmp_path, "mlp")
        bundle_path = latest_bundle(cfg["paths"]["artifacts_dir"], "KBANK")
        assert bundle_path.exists() and bundle_path.suffix == ".joblib"

    def test_predict_before_training_raises(self, tmp_path):
        env = build_split_env(tmp_path, symbol="ADVANC", seed=19)
        config_path = make_test_config(tmp_path / "cfg_advanc", env)
        cfg = load_config(config_path)
        with pytest.raises(FileNotFoundError):
            predict_latest(cfg)
