"""Contract tests for Task 3 v3 M9 candidate models."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions3.pipeline.build.transforms import FitScope
from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.evaluate import folds, models, runner
from src.task3.versions3.pipeline.gates import leakage
from src.task3.versions3.pipeline.gates.report import STATUS_PASS
from src.task3.versions3.pipeline.govern import ledger
from src.task3.versions3.pipeline.io.registries import load_feature_registry
from tests.test_task3_v3_folds import eligible_dates


ROOT = Path(__file__).resolve().parents[1]
FEATURE_REGISTRY = load_feature_registry(
    ROOT / "src/task3/versions3/docs/feature_registry.yaml"
)


def training_frame(symbol: str = "ADVANC", rows: int = 80) -> pd.DataFrame:
    days = [date(2022, 1, 3) + timedelta(days=index) for index in range(rows)]
    frame = pd.DataFrame(
        {
            "symbol": pd.Series([symbol] * rows, dtype="string"),
            "trade_date": days,
        }
    )
    for index, feature in enumerate(FEATURE_REGISTRY.ids("F0") + FEATURE_REGISTRY.ids("F0C")):
        frame[feature] = np.linspace(0.0, 1.0 + index / 10.0, rows, dtype="float64")
    frame["y"] = (
        0.15
        + 0.8 * frame["f0_ret_open_L"]
        - 0.3 * frame["f0_ret_30m"]
    ).astype("float64")
    return frame


class CandidateRegistryTest(unittest.TestCase):
    def test_registry_resolves_every_pre_registered_candidate(self) -> None:
        expected = {
            "C05": ("Ridge", "FS0", "A"),
            "C06": ("Ridge", "FS0", "B"),
            "C07": ("Ridge", "FS1", "A"),
            "C08": ("Ridge", "FS1", "B"),
            "C09": ("Ridge", "FS2", "A"),
            "C10": ("Ridge", "FS2", "B"),
            "C11": ("Ridge", "FS3", "A"),
            "C12": ("Ridge", "FS3", "B"),
            "C13": ("PCA_Ridge", "FS3", "B"),
            "C14": ("SVR_RBF", "FS3", "B"),
            "C15": ("ExtraTreesRegressor", "FS3", "B"),
            "C16": ("ExtraTreesRegressor", "FS3", "B"),
            "C17": ("HistGradientBoostingRegressor", "FS3", "B"),
            "C18": ("HistGradientBoostingRegressor", "FS3", "B"),
            "C19": ("MLPRegressor", "FS3", "B"),
        }
        for config_id, identity in expected.items():
            with self.subTest(config_id=config_id):
                variant = identity[2]
                spec = models.specification(
                    config_id,
                    variant,
                    symbol="KBANK",
                    feature_registry=FEATURE_REGISTRY,
                )
                self.assertEqual(
                    (spec["algorithm"], spec["feature_set"], spec["model_variant"]),
                    identity,
                )
                self.assertEqual(spec["target"], "arithmetic_closing_gap")
                self.assertTrue(spec["features"])
                self.assertEqual(
                    len(
                        models.specification_sha256(
                            config_id,
                            variant,
                            symbol="KBANK",
                            feature_registry=FEATURE_REGISTRY,
                        )
                    ),
                    64,
                )

    def test_fs2_is_not_applicable_to_advanc(self) -> None:
        with self.assertRaisesRegex(ContractError, "KBANK"):
            models.specification(
                "C09",
                "A",
                symbol="ADVANC",
                feature_registry=FEATURE_REGISTRY,
            )

    def test_fixed_history_variant_cannot_be_changed(self) -> None:
        with self.assertRaisesRegex(ContractError, "variant"):
            models.specification(
                "C05",
                "B",
                symbol="ADVANC",
                feature_registry=FEATURE_REGISTRY,
            )

    def test_unapproved_f2_and_f3_candidates_fail_closed(self) -> None:
        runnable = models.specification(
            "C05", "A", symbol="KBANK", feature_registry=FEATURE_REGISTRY
        )
        models.assert_runnable(runnable)
        for config_id, variant, family in (
            ("C09", "A", "F2"),
            ("C11", "A", "F3"),
            ("C19", "B", "F3"),
        ):
            with self.subTest(config_id=config_id):
                spec = models.specification(
                    config_id,
                    variant,
                    symbol="KBANK",
                    feature_registry=FEATURE_REGISTRY,
                )
                with self.assertRaises(ContractError) as caught:
                    models.assert_runnable(spec)
                blockers = caught.exception.context["blockers"]
                self.assertTrue(any(family in blocker for blocker in blockers))


class CandidateFitTest(unittest.TestCase):
    def setUp(self) -> None:
        self.frame = training_frame()
        self.scope = FitScope(
            block_id="FB1.1",
            symbol="ADVANC",
            keys=frozenset(
                (str(row.symbol), row.trade_date)
                for row in self.frame.itertuples(index=False)
            ),
        )

    def test_ridge_fits_standardizer_on_the_exact_training_scope(self) -> None:
        spec = models.specification(
            "C05",
            "A",
            symbol="ADVANC",
            feature_registry=FEATURE_REGISTRY,
        )
        fitted = models.fit_candidate(
            self.frame,
            specification=spec,
            scope=self.scope,
            random_state=3403,
        )
        prediction = models.predict_gap(fitted, self.frame.tail(4))
        self.assertEqual(len(prediction), 4)
        self.assertTrue(np.isfinite(prediction).all())
        self.assertEqual(fitted.fit_scope_sha256, self.scope.sha256)
        self.assertEqual(fitted.transforms[0].name, "standardize")
        self.assertEqual(fitted.transforms[0].params["n_fit_rows"], len(self.frame))

    def test_training_rejects_a_partial_fit_scope(self) -> None:
        spec = models.specification(
            "C05",
            "A",
            symbol="ADVANC",
            feature_registry=FEATURE_REGISTRY,
        )
        with self.assertRaisesRegex(ContractError, "exact fit scope"):
            models.fit_candidate(
                self.frame.iloc[:-1],
                specification=spec,
                scope=self.scope,
                random_state=3403,
            )

    def test_candidate_artifact_round_trips(self) -> None:
        spec = models.specification(
            "C05",
            "A",
            symbol="ADVANC",
            feature_registry=FEATURE_REGISTRY,
        )
        fitted = models.fit_candidate(
            self.frame,
            specification=spec,
            scope=self.scope,
            random_state=3403,
        )
        payload = models.serialize_fitted(fitted)
        restored = models.deserialize_fitted(payload)
        np.testing.assert_allclose(
            models.predict_gap(fitted, self.frame.tail(5)),
            models.predict_gap(restored, self.frame.tail(5)),
        )


class CandidateRunnerTest(unittest.TestCase):
    def test_c05_runs_all_registered_oof_blocks_with_block_local_artifacts(self) -> None:
        s1_days = eligible_dates()["ADVANC"]
        section = folds.build_fold_section(
            {"ADVANC": s1_days},
            s0_eligible_counts={"ADVANC": 3},
            target_derived_lookbacks=(1, 5, 22),
            target_horizon_days=0,
        )
        s0_days = tuple(
            stamp.date() for stamp in pd.bdate_range(end="2020-12-30", periods=3)
        )
        days = s0_days + s1_days
        frame = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC"] * len(days), dtype="string"),
                "trade_date": days,
                "split_id": pd.Series(
                    ["S0_SILVER_TRAIN"] * len(s0_days)
                    + ["S1_GOLD_DEV"] * len(s1_days),
                    dtype="string",
                ),
                "fallback_layer": pd.Series([1] * len(days), dtype="int64"),
                "L": pd.Series(
                    [Decimal("100.00") + Decimal(index) / Decimal(100) for index in range(len(days))],
                    dtype="object",
                ),
                "P": pd.Series(
                    [Decimal("100.20") + Decimal(index) / Decimal(100) for index in range(len(days))],
                    dtype="object",
                ),
            }
        )
        for index, feature in enumerate(
            FEATURE_REGISTRY.ids("F0") + FEATURE_REGISTRY.ids("F0C")
        ):
            frame[feature] = np.linspace(
                index / 100.0, 1.0 + index / 100.0, len(days), dtype="float64"
            )
        frame["y"] = (0.2 + frame["f0_ret_open_L"] * 0.5).astype("float64")
        config_hash = models.specification_sha256(
            "C05", "A", symbol="ADVANC", feature_registry=FEATURE_REGISTRY
        )
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.append_access(
                Path(directory) / "ledger.jsonl",
                actor="owner",
                reason="M9 candidate runner fixture",
                symbol="ADVANC",
                config_id="C05",
                config_sha256=config_hash,
                model_variant="A",
                feature_set="FS0",
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T130000Z-develop-c0512345",
            )
            result = runner.run_candidate_oof_predictions(
                frame,
                section,
                feature_registry=FEATURE_REGISTRY,
                config_id="C05",
                model_variant="A",
                run_id=permit.run_id,
                permit=permit,
            )

        self.assertEqual(len(result.predictions), 510)
        self.assertEqual(len(result.fits), 24)
        self.assertEqual(len(result.model_artifacts), 24)
        self.assertEqual(len(result.transform_artifacts), 24)
        self.assertEqual(result.fits[0]["block_id"], "FB1.1")
        self.assertEqual(len(result.fits[0]["model_sha256"]), 64)
        self.assertEqual(len(result.fits[0]["transform_sha256"]), 64)
        gate = leakage.gate_m9_fit_scope(
            sample=frame, fold_section=section, runs={"C05": result}
        )
        self.assertEqual(gate.status, STATUS_PASS)
        self.assertEqual(gate.coverage, "M9_SCOPE")
        tampered_transforms = dict(result.transform_artifacts)
        tampered_transforms["FB1.1"] = b"tampered"
        tampered = runner.CandidateRun(
            predictions=result.predictions,
            fits=result.fits,
            model_artifacts=result.model_artifacts,
            transform_artifacts=tampered_transforms,
        )
        rejected = leakage.gate_m9_fit_scope(
            sample=frame, fold_section=section, runs={"C05": tampered}
        )
        self.assertEqual(rejected.status, "FAIL")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
