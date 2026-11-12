from __future__ import annotations

import json
import shutil
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.task3.versions5.pipeline.evaluation import regression_metrics
from src.task3.versions5.pipeline.models import OrdinaryLeastSquares
from src.task3.versions5.pipeline.phase1 import BASELINES, _fit_predict, run_phase1


CONFIG = Path("src/task3/versions5/configs/phase0.yaml")


def frame(rows: int, seed: int = 0) -> pd.DataFrame:
    generator = np.random.default_rng(seed)
    cutoff = 100.0 + generator.normal(0, 2, rows).cumsum()
    data = {"cutoff_price": cutoff, "official_close": cutoff + generator.normal(0, 0.5, rows)}
    for name in ("previous_official_close", "previous_day_return", "return_5d",
                 "volatility_20d", "open_to_cutoff_return", "intraday_range",
                 "realized_volatility"):
        data[name] = generator.normal(0, 1, rows)
    return pd.DataFrame(data)


class BaselineContractTests(unittest.TestCase):
    def test_every_baseline_predicts_one_price_per_validation_row(self):
        train, valid = frame(200), frame(40, seed=1)

        predictions, timing = _fit_predict("T1_GAP", train, valid)

        self.assertEqual(sorted(predictions), sorted(BASELINES))
        for name, values in predictions.items():
            self.assertEqual(len(values), len(valid), name)
            self.assertTrue(np.isfinite(values).all(), name)
        self.assertEqual(sorted(timing), sorted(BASELINES))

    def test_no_change_baseline_is_exactly_the_cutoff_price(self):
        train, valid = frame(200), frame(40, seed=1)

        predictions, _ = _fit_predict("T1_GAP", train, valid)

        np.testing.assert_array_equal(
            predictions["B0_NO_CHANGE"], valid["cutoff_price"].to_numpy()
        )

    def test_training_mean_baseline_never_reads_validation_rows(self):
        train, valid = frame(200), frame(40, seed=1)
        moved = valid.copy()
        moved["official_close"] = moved["official_close"] + 50.0

        original, _ = _fit_predict("T1_GAP", train, valid)
        shifted, _ = _fit_predict("T1_GAP", train, moved)

        np.testing.assert_array_equal(original["B1_TRAIN_MEAN"], shifted["B1_TRAIN_MEAN"])
        np.testing.assert_array_equal(original["B2_OLS_F0"], shifted["B2_OLS_F0"])


class FailurePathTests(unittest.TestCase):
    def test_a_non_finite_prediction_is_a_technical_failure_not_a_score(self):
        with self.assertRaises(ValueError):
            regression_metrics([1.0, 2.0], [1.0, np.nan], [1.0, 2.0])

    def test_metrics_refuse_mismatched_or_empty_populations(self):
        with self.assertRaises(ValueError):
            regression_metrics([1.0, 2.0], [1.0], [1.0, 2.0])
        with self.assertRaises(ValueError):
            regression_metrics([], [], [])

    def test_predicting_before_fitting_raises(self):
        with self.assertRaises(RuntimeError):
            OrdinaryLeastSquares().predict(np.zeros((3, 8)))

    def test_an_unfrozen_target_manifest_stops_the_run(self):
        config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        snapshot = Path(config["data"]["snapshot_root"])
        if not (snapshot / "development" / "intraday_KBANK.parquet").is_file():
            self.skipTest("Task 3 v5 development snapshot is not present in this checkout")
        manifest_path = Path(config["target"]["manifest_path"])
        original = manifest_path.read_text(encoding="utf-8")
        thawed = json.loads(original)
        thawed["status"] = "AWAITING_OWNER_FREEZE"
        output = Path("artifacts/task3/v5/phase1/_test_unfrozen_target")
        shutil.rmtree(output, ignore_errors=True)
        try:
            manifest_path.write_text(json.dumps(thawed, indent=2), encoding="utf-8")
            with self.assertRaises(ValueError):
                run_phase1(CONFIG, output_dir=output)
        finally:
            manifest_path.write_text(original, encoding="utf-8")
            shutil.rmtree(output, ignore_errors=True)

    def test_an_existing_output_directory_is_never_overwritten(self):
        output = Path("artifacts/task3/v5/phase1/_test_existing_output")
        output.mkdir(parents=True, exist_ok=True)
        try:
            with self.assertRaises(FileExistsError):
                run_phase1(CONFIG, output_dir=output)
        finally:
            shutil.rmtree(output, ignore_errors=True)


class FoldBoundaryTests(unittest.TestCase):
    def test_validation_rows_never_appear_in_their_own_training_fit(self):
        train, valid = frame(200), frame(40, seed=1)
        poisoned_train = pd.concat([train, valid], ignore_index=True)

        clean, _ = _fit_predict("T1_GAP", train, valid)
        leaked, _ = _fit_predict("T1_GAP", poisoned_train, valid)

        # If the fit had silently included validation rows the two would agree.
        self.assertFalse(np.allclose(clean["B2_OLS_F0"], leaked["B2_OLS_F0"]))


if __name__ == "__main__":
    unittest.main()
