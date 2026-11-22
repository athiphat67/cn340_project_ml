from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
import torch

from test_features import fixture
from src.task1.preopen_cnn.model import fit_candidate as v1_fit
from src.task1.preopen_cnn.model import predict_probability
from src.task1.preopen_cnn_v2.experiment import (candidates, choose, fit_candidate, load_config,
                                               matched_workflows, paired_comparisons, run)


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, _, cls.daily, cls.audit, _, _, cls.packs = fixture()

    def test_registered_grid_and_single_factor_ablations(self):
        config = load_config()
        specs = candidates(config)
        self.assertEqual(sum(s["kind"] == "cnn" for s in specs), 48)
        self.assertEqual(sum(s["kind"] == "tabular" for s in specs), 8)
        groups = matched_workflows(specs, config)
        self.assertEqual(len(groups), 11)
        for name, spec in groups.items():
            factor = name.split("/")[0]
            for key, value in config["matched_reference"].items():
                if key != ("profile" if factor == "feature" else factor):
                    self.assertEqual(spec[key], value)

    def test_original8_reproduces_v1_weights_and_probabilities(self):
        config = self.config
        pack = next(iter(self.packs.values()))
        spec = candidates(config)[0]
        indices = np.arange(65)
        new = fit_candidate(pack, indices, spec, config)
        old = v1_fit(pack, indices, {**spec, "profile": "balanced8"}, config)
        self.assertEqual(new.diagnostics["selected_epochs"], old.diagnostics["selected_epochs"])
        for left, right in zip(new.states, old.states, strict=True):
            for name in left:
                self.assertTrue(torch.equal(left[name], right[name]))
        np.testing.assert_array_equal(predict_probability(new, pack, [65, 66], config),
                                      predict_probability(old, pack, [65, 66], config))

    def test_future_features_and_labels_cannot_change_fit_or_early_stopping(self):
        pack = next(iter(self.packs.values()))
        spec = next(s for s in candidates(self.config) if s["kind"] == "cnn" and s["profile"] == "boundary10")
        indices = np.arange(65)
        first = fit_candidate(pack, indices, spec, self.config)
        changed = copy.deepcopy(pack)
        changed.y[65:] = 1 - changed.y[65:]
        changed.observations[pack.ends[64] + 1:] = 1e6
        second = fit_candidate(changed, indices, spec, self.config)
        self.assertEqual(first.diagnostics["selected_epochs"], second.diagnostics["selected_epochs"])
        self.assertEqual(first.diagnostics["early_curves"], second.diagnostics["early_curves"])
        for left, right in zip(first.states, second.states, strict=True):
            for name in left:
                self.assertTrue(torch.equal(left[name], right[name]))

    def test_selection_is_inner_score_only_and_ties_registered_order(self):
        def row(order, accuracy, balanced, failure=None):
            return {"order": order, "accuracy": accuracy, "balanced_accuracy": balanced,
                    "failure": failure, "candidate": {"kind": "cnn", "id": str(order)}}
        scores = [row(0, .5, .5), row(1, .5, .5), row(2, .99, .99, "failed")]
        self.assertEqual(choose(scores, "cnn")["id"], "0")
        scores[1]["balanced_accuracy"] = .51
        self.assertEqual(choose(scores, "cnn")["id"], "1")

    def test_pairing_rejects_missing_dates(self):
        config = {**self.config, "outer_splits": 2, "outer_test_size": 1}
        rows = [{"symbol": "ADVANC", "fold": i, "target_date": f"2024-01-0{i+2}", "target": i,
                 "workflow": "selected_cnn", "probability_odd": .6} for i in range(2)]
        rows.append({**rows[0], "workflow": "majority"})
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            paired_comparisons(pd.DataFrame(rows), config)

    def test_existing_output_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileExistsError):
                run(output=directory)

    def test_full_synthetic_run_and_research_bundle(self):
        config = copy.deepcopy(self.config)
        def previous(symbol, frame, cfg):
            old = frame.loc[frame.workflow == "selected_cnn"].copy()
            old["workflow"] = "previous_cnn_v1"
            return old, {"synthetic": True}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "run"
            with patch("src.task1.preopen_cnn_v2.experiment.load_config", return_value=config), \
                 patch("src.task1.preopen_cnn_v2.experiment.read_development", return_value=(self.daily, {**self.audit, "input_sha256": "synthetic"})), \
                 patch("src.task1.preopen_cnn_v2.experiment.previous_predictions", side_effect=previous):
                manifest = run(output=output)
            self.assertFalse(manifest["sealed_rows_materialized_or_scored"])
            self.assertIn("NOT_LIVE", manifest["status"])
            bundle = joblib.load(output / "research_models.joblib")
            self.assertEqual(set(bundle["models"]), set(config["symbols"]))
            for symbol, model in bundle["models"].items():
                probability = predict_probability(model, self.packs[symbol], [len(self.packs[symbol]) - 1], config)
                self.assertTrue(np.isfinite(probability).all())
                self.assertEqual(len(model.states), len(config["seeds"]))
            summary = pd.read_csv(output / "summary.csv")
            self.assertTrue(summary.rows.eq(16).all())
