import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as parquet

from src.task1.data import sha256_file
from src.task1.train import DEFAULT_OUTPUT_ROOT, REPOSITORY_ROOT, run_training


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


def make_intraday_frame(dates: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    rows = []
    dates = dates if dates is not None else pd.date_range(
        "2020-01-01", periods=120, freq="D"
    )
    for symbol in ("KBANK", "ADVANC"):
        for index, trade_date in enumerate(dates):
            base = 50.0 + (index % 2) * 0.25
            bars = (
                (14, 0, base, base + 0.25),
                (15, 0, base + 0.25, base + 0.50),
                # Ends at 16:00; audit must exclude it from a 15:45 run.
                (15, 30, 75.0, 75.0),
            )
            for bar_index, (hour, minute, open_, close) in enumerate(bars):
                rows.append(
                    {
                        "timestamp": trade_date.tz_localize("Asia/Bangkok")
                        + pd.Timedelta(hours=hour, minutes=minute),
                        "trade_date": trade_date.date(),
                        "symbol": symbol,
                        "source": "approved_intraday_source",
                        "source_symbol": f"{symbol}.BK",
                        "market": "SET",
                        "currency": "THB",
                        "interval": "30m",
                        "open": open_,
                        "high": max(open_, close) + 0.25,
                        "low": min(open_, close) - 0.25,
                        "close": close,
                        "volume": 10_000 + index + bar_index,
                        "is_complete": True,
                        "retrieved_at": pd.Timestamp("2026-08-29T00:00:00Z"),
                        "raw_record_id": (
                            f"{symbol}-{trade_date.date().isoformat()}-{bar_index}"
                        ),
                    }
                )
    return pd.DataFrame(rows)


def write_shared_config(path: Path) -> None:
    path.write_text(
        """data:
  timezone: Asia/Bangkok
  evaluation_splits:
    train: {start_date: '2020-01-01', end_date_exclusive: '2020-03-01'}
    valid: {start_date: '2020-03-01', end_date_exclusive: '2020-03-31'}
    test: {start_date: '2020-03-31', end_date_exclusive: '2020-04-30'}
prediction:
  scheduled_time: '15:45:00'
""",
        encoding="utf-8",
    )


def write_experiment_config(path: Path, *, intraday: bool = False) -> None:
    intraday_block = """
  intraday:
    enabled: true
    availability_approved: true
    bar_minutes: 30
    timestamp_semantics: start
    minimum_bars_per_day: 2
""" if intraday else ""
    path.write_text(
        """task1:
  features:
    return_lags: [1, 2]
    rolling_windows: [3]
"""
        + intraday_block
        + """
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
    def test_defaults_to_versioned_result_directory(self):
        self.assertEqual(
            DEFAULT_OUTPUT_ROOT,
            REPOSITORY_ROOT / "result" / "task1",
        )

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

    def test_trains_with_approved_intraday_features_and_writes_cutoff_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_path = root / "master.parquet"
            intraday_path = root / "intraday.parquet"
            parquet.write_table(pa.Table.from_pandas(make_master_frame()), master_path)
            parquet.write_table(
                pa.Table.from_pandas(make_intraday_frame()), intraday_path
            )
            shared_config = root / "default.yaml"
            experiment_config = root / "experiment.yaml"
            write_shared_config(shared_config)
            write_experiment_config(experiment_config, intraday=True)

            run_directory = run_training(
                master_path,
                intraday_data_path=intraday_path,
                shared_config_path=shared_config,
                experiment_config_path=experiment_config,
                output_root=root / "outputs",
                expected_sha256=sha256_file(master_path),
                expected_intraday_sha256=sha256_file(intraday_path),
                run_id="intraday-validation",
            )
            manifest = json.loads(
                (run_directory / "run_manifest.json").read_text(encoding="utf-8")
            )
            audit = pd.read_csv(run_directory / "intraday_cutoff_audit.csv")

            self.assertEqual(manifest["features"]["mode"], "daily+30m")
            self.assertEqual(
                manifest["input"]["intraday"]["summary"]["rows"], 720
            )
            self.assertTrue(
                any(
                    column.startswith("intraday_")
                    for column in manifest["features"]["columns"]
                )
            )
            self.assertTrue((audit["usable_rows"] == 2).all())
            self.assertTrue((audit["excluded_after_cutoff"] == 1).all())
            self.assertFalse((run_directory / "test_metrics.csv").exists())

    def test_rejects_intraday_history_that_covers_only_test_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_path = root / "master.parquet"
            intraday_path = root / "intraday.parquet"
            parquet.write_table(pa.Table.from_pandas(make_master_frame()), master_path)
            test_dates = pd.date_range("2020-03-31", periods=30, freq="D")
            parquet.write_table(
                pa.Table.from_pandas(make_intraday_frame(test_dates)), intraday_path
            )
            shared_config = root / "default.yaml"
            experiment_config = root / "experiment.yaml"
            write_shared_config(shared_config)
            write_experiment_config(experiment_config, intraday=True)

            with self.assertRaisesRegex(ValueError, "Intraday coverage"):
                run_training(
                    master_path,
                    intraday_data_path=intraday_path,
                    shared_config_path=shared_config,
                    experiment_config_path=experiment_config,
                    output_root=root / "outputs",
                    run_id="insufficient-intraday",
                )


if __name__ == "__main__":
    unittest.main()
