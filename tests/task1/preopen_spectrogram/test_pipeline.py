from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd

from test_features import fixture
from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_spectrogram.audit import paired_comparisons, quality_report
from src.task1.preopen_spectrogram.experiment import candidates, choose, fixed_workflows, groups, load_config, run


class PipelineTests(unittest.TestCase):
    def test_registered_grid_groups_and_matched_factors(self):
        cfg = load_config()
        specs = candidates(cfg)
        self.assertEqual(len(specs), 36)
        self.assertEqual(sum(s["representation"] == "spectrogram" for s in specs), 24)
        self.assertEqual(len(groups(cfg)), 6)
        fixed = fixed_workflows(specs, cfg)
        for history in cfg["histories"]:
            a = fixed[f"fixed_sequence_{history}"]
            b = fixed[f"fixed_spectrogram_{history}"]
            for name in ["profile", "normalization", "lookback", "history"]:
                self.assertEqual(a[name], b[name])
        self.assertEqual([len(v) for v in cfg["feature_profiles"].values()], [8, 10, 12])

    def test_inner_tie_uses_registered_order(self):
        specs = candidates(load_config())
        scores = [{"candidate": s, "order": i, "accuracy": .5, "balanced_accuracy": .5} for i, s in enumerate(specs)]
        self.assertEqual(choose(scores, {"representation": "spectrogram"}), specs[1])

    def test_quality_enforces_common_outer_dates(self):
        cfg, _, packs, _, _ = fixture()
        self.assertEqual(quality_report(packs, cfg)["recent"]["ADVANC"]["eligible_labels"], 181)
        changed = copy.deepcopy(packs)
        changed["extended"]["ADVANC"].target_dates = changed["extended"]["ADVANC"].target_dates + pd.Timedelta(days=1)
        with self.assertRaisesRegex(ValueError, "identical outer"):
            quality_report(changed, cfg)

    def test_full_synthetic_run_registration_reload_metrics_and_overwrite_guard(self):
        cfg, daily, _, _, _ = fixture()
        cfg["feature_profiles"] = {"price10": cfg["feature_profiles"]["price10"]}
        cfg["normalizations"] = ["standard"]
        cfg["bootstrap_repeats"] = 20
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root/"daily.parquet"
            daily.drop(columns="available_at").to_parquet(data, index=False)
            cfg["daily_path"], cfg["daily_sha256"] = str(data), sha256(data)
            output = root/"result"
            with patch("src.task1.preopen_spectrogram.experiment.load_config", return_value=cfg):
                metadata = run(output=output)
                with self.assertRaises(FileExistsError):
                    run(output=output)
            report = json.loads((output/"verification.json").read_text())
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["metric_records_recomputed"], 30)  # 10 groups/fixed +2 seeds+3 baselines, both symbols
            self.assertFalse(metadata["sealed_prices_loaded_or_scored_by_this_experiment"])
            bundle = joblib.load(output/"research_models.joblib")
            self.assertEqual(set(bundle["models"]), {"ADVANC", "KBANK"})
            for symbol in cfg["symbols"]:
                self.assertEqual(set(bundle["models"][symbol]), {"sequence", "spectrogram"})
            self.assertTrue((output/"ADVANC_training_spectrogram.png").exists())
            predictions = pd.read_csv(output/"predictions.csv")
            broken = predictions.loc[~((predictions.symbol == "ADVANC") &
                                      (predictions.workflow == "selected_sequence") &
                                      (predictions.target_date == predictions.target_date.min()))]
            with self.assertRaisesRegex(ValueError, "Incomplete paired"):
                paired_comparisons(broken.loc[broken.symbol == "ADVANC"], cfg)


if __name__ == "__main__":
    unittest.main()
