import unittest
from dataclasses import replace

import numpy as np
import pandas as pd

from src.task1.contracts import (
    ExperimentSettings,
    FeatureSettings,
    ModelSpec,
    SelectionSettings,
    TrainingSettings,
)
from src.task1.pipeline import (
    candidate_selection_review,
    refit_for_final_test,
    select_candidate,
    train_symbol_candidates,
)


def make_modeling_frame() -> pd.DataFrame:
    rows = []
    for index, trade_date in enumerate(pd.date_range("2020-01-01", periods=120)):
        if index < 70:
            split = "train"
        elif index < 95:
            split = "valid"
        else:
            split = "test"
        target = index % 2
        rows.append(
            {
                "symbol": "KBANK",
                "trade_date": trade_date,
                "target": target,
                "signal": float(target),
                "noise": float(np.sin(index)),
                "split": split,
            }
        )
    return pd.DataFrame(rows)


class ModelingPipelineTests(unittest.TestCase):
    def setUp(self):
        self.settings = ExperimentSettings(
            features=FeatureSettings(return_lags=(1,), rolling_windows=(3,)),
            training=TrainingSettings(
                random_seed=42,
                cv_splits=3,
                n_jobs=1,
                search_verbose=0,
                selection_metric="balanced_accuracy",
            ),
            selection=SelectionSettings(
                max_primary_train_validation_gap=0.15,
                minimum_cv_improvement_over_baseline=0.0,
                minimum_validation_improvement_over_baseline=0.0,
            ),
            models=(
                ModelSpec(name="majority", parameters={}),
                ModelSpec(
                    name="logistic_regression",
                    parameters={
                        "C": [1.0],
                        "class_weight": [None],
                        "max_iter": [200],
                    },
                ),
            ),
        )

    def test_tunes_on_train_and_selects_using_validation(self):
        splits, candidates = train_symbol_candidates(
            make_modeling_frame(),
            "KBANK",
            ("signal", "noise"),
            self.settings,
        )
        selected = select_candidate(
            candidates,
            primary_metric=self.settings.training.selection_metric,
            settings=self.settings.selection,
        )

        self.assertEqual(selected.model_name, "logistic_regression")
        self.assertEqual(len(selected.validation_predictions), len(splits["valid"]))
        self.assertTrue(
            ((selected.validation_probability_odd >= 0.0)
             & (selected.validation_probability_odd <= 1.0)).all()
        )
        self.assertEqual(selected.validation_metrics["accuracy"], 1.0)

    def test_refits_frozen_candidate_on_train_and_validation(self):
        splits, candidates = train_symbol_candidates(
            make_modeling_frame(),
            "KBANK",
            ("signal", "noise"),
            self.settings,
        )
        selected = select_candidate(
            candidates,
            primary_metric="balanced_accuracy",
            settings=self.settings.selection,
        )
        final_model = refit_for_final_test(
            selected,
            train=splits["train"],
            valid=splits["valid"],
            feature_columns=("signal", "noise"),
        )
        predictions = final_model.predict(splits["test"][["signal", "noise"]])
        self.assertEqual(predictions.tolist(), splits["test"]["target"].tolist())

    def test_rejects_high_validation_score_when_overfit_gap_exceeds_gate(self):
        _, candidates = train_symbol_candidates(
            make_modeling_frame(),
            "KBANK",
            ("signal", "noise"),
            self.settings,
        )
        baseline = next(item for item in candidates if item.model_name == "majority")
        logistic = next(
            item for item in candidates if item.model_name == "logistic_regression"
        )
        overfit = replace(
            logistic,
            model_name="random_forest",
            best_cv_score=float(baseline.best_cv_score) + 0.1,
            training_metrics={
                **logistic.training_metrics,
                "balanced_accuracy": 0.95,
            },
            validation_metrics={
                **logistic.validation_metrics,
                "balanced_accuracy": 0.70,
            },
            converged=True,
        )

        review = candidate_selection_review(
            overfit,
            baseline,
            primary_metric="balanced_accuracy",
            settings=self.settings.selection,
        )
        selected = select_candidate(
            [baseline, overfit],
            primary_metric="balanced_accuracy",
            settings=self.settings.selection,
        )

        self.assertFalse(review["eligible"])
        self.assertIn("train_validation_gap_exceeded", review["reasons"])
        self.assertIs(selected, baseline)


if __name__ == "__main__":
    unittest.main()
