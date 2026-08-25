import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as parquet

from src.task1.data import sha256_file
from src.task1.train import run_training


def make_master_frame() -> pd.DataFrame:
    rows = []
    dates = pd.date_range("2020-01-01", periods=120, freq="D")
    for symbol in ("KBANK", "ADVANC"):
        for index, trade_date in enumerate(dates):
            close = 50.0 + (index % 2) * 0.25
            rows.append(
                {
                    "timestamp": trade_date.tz_localize("Asia/Bangkok")
                    + pd.Timedelta(hours=16, minutes=30),
                    "trade_date": trade_date.date(),
                    "symbol": symbol,
                    "source": "yahoo_chart",
                    "source_symbol": f"{symbol}.BK",
                    "market": "SET",
                    "currency": "THB",
                    "interval": "1d",
                    "open": close,
                    "high": close + 0.25,
                    "low": close - 0.25,
                    "close": close,
                    "volume": 100_000 + index,
                    "is_complete": True,
                    "retrieved_at": pd.Timestamp("2026-08-25T00:00:00Z"),
                    "raw_record_id": f"{symbol}-{trade_date.date().isoformat()}",
                }
            )
    return pd.DataFrame(rows)


def write_shared_config(path: Path) -> None:
    path.write_text(
        """data:
  evaluation_splits:
    train: {start_date: '2020-01-01', end_date_exclusive: '2020-03-01'}
    valid: {start_date: '2020-03-01', end_date_exclusive: '2020-03-31'}
    test: {start_date: '2020-03-31', end_date_exclusive: '2020-04-30'}
""",
        encoding="utf-8",
    )


def write_experiment_config(path: Path) -> None:
    path.write_text(
        """task1:
  features:
    return_lags: [1, 2]
    rolling_windows: [3]
  training:
    random_seed: 42
    cv_splits: 2
    n_jobs: 1
    search_verbose: 0
    selection_metric: balanced_accuracy
  models:
    majority:
      enabled: true
      parameters: {}
    logistic_regression:
      enabled: true
      parameters:
        C: [1.0]
        class_weight: [null]
        max_iter: [300]
""",
        encoding="utf-8",
    )


class TrainingEntryPointTests(unittest.TestCase):
    def test_writes_reproducible_artifacts_and_keeps_test_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_path = root / "master-with-wrong-suffix.json"
            parquet.write_table(pa.Table.from_pandas(make_master_frame()), master_path)
            shared_config = root / "default.yaml"
            experiment_config = root / "experiment.yaml"
            write_shared_config(shared_config)
            write_experiment_config(experiment_config)
            checksum = sha256_file(master_path)

            validation_run = run_training(
                master_path,
                shared_config_path=shared_config,
                experiment_config_path=experiment_config,
                output_root=root / "outputs",
                expected_sha256=checksum,
                run_id="validation-only",
            )
            manifest = json.loads(
                (validation_run / "run_manifest.json").read_text(encoding="utf-8")
            )

            self.assertFalse(manifest["protocol"]["test_evaluated"])
            self.assertFalse((validation_run / "test_metrics.csv").exists())
            self.assertTrue((validation_run / "validation_metrics.csv").is_file())
            self.assertTrue((validation_run / "cv_results.csv").is_file())
            self.assertTrue((validation_run / "models" / "kbank_selected.joblib").is_file())
            self.assertEqual(
                manifest["symbols"]["KBANK"]["saved_model_training_scope"],
                "train",
            )

            final_run = run_training(
                master_path,
                shared_config_path=shared_config,
                experiment_config_path=experiment_config,
                output_root=root / "outputs",
                expected_sha256=checksum,
                run_id="final-test",
                evaluate_test=True,
            )
            final_manifest = json.loads(
                (final_run / "run_manifest.json").read_text(encoding="utf-8")
            )
            self.assertTrue(final_manifest["protocol"]["test_evaluated"])
            self.assertFalse(final_manifest["protocol"]["test_used_for_selection"])
            self.assertTrue((final_run / "test_metrics.csv").is_file())
            self.assertTrue((final_run / "test_predictions.csv").is_file())
            self.assertEqual(
                final_manifest["symbols"]["KBANK"]["saved_model_training_scope"],
                "train+valid",
            )


if __name__ == "__main__":
    unittest.main()
