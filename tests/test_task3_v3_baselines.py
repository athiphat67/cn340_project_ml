"""T1/T2 tests for Task 3 v3 M7 baseline scoring."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from src.task3.versions3.pipeline.build.transforms import FitScope
from src.task3.versions3.pipeline.contracts import sha256_bytes
from src.task3.versions3.pipeline.errors import ContractError, LedgerError
from src.task3.versions3.pipeline.evaluate import baselines, folds, runner
from src.task3.versions3.pipeline.gates import leakage
from src.task3.versions3.pipeline.gates.report import STATUS_PASS
from src.task3.versions3.pipeline.govern import ledger
from tests.test_task3_v3_folds import eligible_dates


def baseline_access_fields(config_id: str, model_variant: str) -> dict[str, str]:
    spec = baselines.specification(config_id, model_variant)
    return {
        "config_sha256": baselines.specification_sha256(config_id, model_variant),
        "feature_set": str(spec["feature_set"]),
    }


class ValidationLedgerTest(unittest.TestCase):
    def test_access_and_outcome_are_appended_without_rewriting_history(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "validation_ledger.jsonl"
            permit = ledger.append_access(
                path,
                actor="owner",
                reason="M7 baseline fixture",
                symbol="ADVANC",
                config_id="C00",
                config_sha256="a" * 64,
                model_variant="NONE",
                feature_set="FS0",
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T120000Z-develop-abc12345",
            )
            first_line = path.read_text(encoding="utf-8")

            ledger.append_outcome(
                path,
                permit=permit,
                status="PASS",
                artifact_hashes={"predictions": "1" * 64},
                row_counts={"predictions": 510, "row_scores": 510},
                gate_results={"T10-G4_TIME_SPLIT": "PASS"},
                metrics={},
            )

            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0] + "\n", first_line)
            records = [json.loads(line) for line in lines]
            self.assertEqual([record["access_seq"] for record in records], [1, 2])
            self.assertEqual([record["record_type"] for record in records], ["ACCESS", "OUTCOME"])
            self.assertEqual(records[1]["corrects_access_seq"], 1)
            self.assertFalse(records[0]["metric_visibility_before"])
            self.assertFalse(records[0]["metric_visibility_after"])

    def test_a_forged_permit_without_a_ledger_record_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.ValidationPermit(
                ledger_path=(Path(directory) / "missing.jsonl").resolve(),
                access_seq=1,
                symbol="ADVANC",
                config_id="C00",
                config_sha256="a" * 64,
                model_variant="NONE",
                feature_set="NONE",
                run_id="20260902T120000Z-develop-abc12345",
                identity_sha256="a" * 64,
            )
            with self.assertRaises(LedgerError):
                ledger.assert_permit(
                    permit,
                    symbol="ADVANC",
                    config_id="C00",
                    model_variant="NONE",
                    run_id=permit.run_id,
                )

    def test_a_permit_is_rejected_if_its_access_record_was_changed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "validation_ledger.jsonl"
            permit = ledger.append_access(
                path,
                actor="owner",
                reason="M7 mutation fixture",
                symbol="ADVANC",
                config_id="C00",
                config_sha256="a" * 64,
                model_variant="NONE",
                feature_set="NONE",
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T120000Z-develop-abc12345",
            )
            access = json.loads(path.read_text(encoding="utf-8"))
            access["hashes"]["data"] = "0" * 64
            path.write_text(json.dumps(access) + "\n", encoding="utf-8")

            with self.assertRaises(LedgerError):
                ledger.assert_permit(
                    permit,
                    symbol="ADVANC",
                    config_id="C00",
                    model_variant="NONE",
                    run_id=permit.run_id,
                )


class BaselineDefinitionTest(unittest.TestCase):
    def test_b0_predicts_zero_gap_for_every_row(self) -> None:
        frame = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC", "ADVANC"], dtype="string"),
                "trade_date": [date(2024, 1, 2), date(2024, 1, 3)],
            }
        )
        model = baselines.fit_baseline(
            frame.iloc[:0],
            config_id="C00",
            model_variant="NONE",
            scope=None,
        )
        self.assertEqual(
            baselines.predict_gap(model, frame).tolist(),
            [0.0, 0.0],
        )

    def test_b1_returns_the_training_gap_mean(self) -> None:
        days = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
        training = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC"] * 3, dtype="string"),
                "trade_date": days,
                "y": [Decimal("0.75")] * 3,
            }
        )
        scope = FitScope(
            block_id="FB1.1",
            symbol="ADVANC",
            keys=frozenset(("ADVANC", day) for day in days),
        )
        model = baselines.fit_baseline(
            training,
            config_id="C02",
            model_variant="B",
            scope=scope,
        )
        prediction = baselines.predict_gap(model, training.iloc[:2])
        self.assertEqual(prediction.tolist(), [0.75, 0.75])
        self.assertEqual(model.fit_scope_sha256, scope.sha256)

    def test_b1_rejects_a_partial_declared_fit_scope(self) -> None:
        days = [date(2024, 1, 2), date(2024, 1, 3)]
        training = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC"] * 2, dtype="string"),
                "trade_date": days,
                "y": [Decimal("0.50"), Decimal("0.75")],
            }
        )
        scope = FitScope(
            block_id="FB1.1",
            symbol="ADVANC",
            keys=frozenset(("ADVANC", day) for day in days),
        )

        with self.assertRaisesRegex(ContractError, "exact fit scope"):
            baselines.fit_baseline(
                training.iloc[:1],
                config_id="C02",
                model_variant="B",
                scope=scope,
            )

    def test_b2_recovers_an_exact_linear_f0_system(self) -> None:
        features = list(baselines.F0_FEATURES)
        design = [
            [0.0, 0.0, 0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 0.0, 1.0],
        ]
        expected_training = [1.5, 3.5, 1.0, 2.0, 4.5, -0.5]
        days = [date(2024, 1, day) for day in range(2, 8)]
        training = pd.DataFrame(design, columns=features)
        training.insert(0, "trade_date", days)
        training.insert(0, "symbol", pd.Series(["KBANK"] * 6, dtype="string"))
        training["y"] = expected_training
        scope = FitScope(
            block_id="FB1.1",
            symbol="KBANK",
            keys=frozenset(("KBANK", day) for day in days),
        )

        model = baselines.fit_baseline(
            training,
            config_id="C04",
            model_variant="B",
            scope=scope,
        )
        validation = pd.DataFrame(
            [[1.0, 1.0, 1.0, 1.0, 1.0], [2.0, -1.0, 0.0, 0.5, 3.0]],
            columns=features,
        )
        prediction = baselines.predict_gap(model, validation)
        self.assertAlmostEqual(prediction.iloc[0], 4.5, places=12)
        self.assertAlmostEqual(prediction.iloc[1], 1.5, places=12)

    def test_fitted_baseline_joblib_is_deterministic_and_round_trips(self) -> None:
        model = baselines.FittedBaseline(
            config_id="C02",
            algorithm="B1_DRIFT",
            model_variant="B",
            block_id="FB1.1",
            fit_scope_sha256="a" * 64,
            params={"mean_gap": 0.75, "n_fit_rows": 589},
        )
        first = baselines.serialize_fitted(model)
        second = baselines.serialize_fitted(model)
        self.assertEqual(first, second)
        self.assertEqual(baselines.deserialize_fitted(first), model)


class BaselineRunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        days = eligible_dates()["ADVANC"]
        self.section = folds.build_fold_section(
            {"ADVANC": days},
            s0_eligible_counts={"ADVANC": 3},
            target_derived_lookbacks=(1, 5, 22),
            target_horizon_days=0,
        )
        s0 = tuple(stamp.date() for stamp in pd.bdate_range(end="2020-12-30", periods=3))
        all_days = s0 + days
        size = len(all_days)
        level = pd.Series(
            [Decimal("100.00") + Decimal(index) / Decimal(100) for index in range(size)],
            dtype="object",
        )
        self.frame = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC"] * size, dtype="string"),
                "trade_date": all_days,
                "split_id": pd.Series(
                    ["S0_SILVER_TRAIN"] * len(s0) + ["S1_GOLD_DEV"] * len(days),
                    dtype="string",
                ),
                "fallback_layer": pd.Series([1] * size, dtype="int64"),
                "L": level,
                "P": level + Decimal("0.50"),
                "y": pd.Series([Decimal("0.50")] * size, dtype="object"),
                "f0_ret_prev_open": pd.Series(range(size), dtype="float64") / 10_000,
                "f0_ret_open_L": pd.Series(range(size), dtype="float64") / 20_000,
                "f0_ret_30m": pd.Series(range(size), dtype="float64") / 30_000,
                "f0_range_intraday": pd.Series([0.01] * size, dtype="float64"),
                "f0_rv_intraday": pd.Series([0.02] * size, dtype="float64"),
                "session_schedule_v": pd.Series(["A"] * size, dtype="string"),
                "calendar_authority": pd.Series(
                    ["CALENDAR_OFFICIAL"] * size, dtype="string"
                ),
                "label_source": pd.Series(["setsmart_eod"] * size, dtype="string"),
                "feature_history_tier": pd.Series(["GOLD"] * size, dtype="string"),
                "tick_band": pd.Series(["TICK_0.25"] * size, dtype="string"),
                "SHORT_SESSION": pd.Series([False] * size, dtype="bool"),
                "DATA_INCOMPLETE": pd.Series([False] * size, dtype="bool"),
                "XD_OFFICIAL": pd.Series([False] * size, dtype="bool"),
                "XD_UNVERIFIED": pd.Series([False] * size, dtype="bool"),
                "XD_UNKNOWN": pd.Series([False] * size, dtype="bool"),
                "L_lag_bars": pd.Series([0] * size, dtype="int64"),
                "f0c_ca_window_open": pd.Series([0.0] * size, dtype="float64"),
            }
        )

    def test_runner_rejects_a_permit_with_the_wrong_config_hash(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.append_access(
                Path(directory) / "ledger.jsonl",
                actor="owner",
                reason="M7 wrong-config fixture",
                symbol="ADVANC",
                config_id="C00",
                config_sha256="a" * 64,
                model_variant="NONE",
                feature_set="NONE",
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T115900Z-develop-abc12340",
            )
            with self.assertRaises(LedgerError):
                runner.run_oof_predictions(
                    self.frame,
                    self.section,
                    config_id="C00",
                    model_variant="NONE",
                    run_id=permit.run_id,
                    permit=permit,
                )

    def test_row_scoring_rejects_a_permit_with_the_wrong_config_hash(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            valid = ledger.append_access(
                path,
                actor="owner",
                reason="M7 valid prediction fixture",
                symbol="ADVANC",
                config_id="C00",
                model_variant="NONE",
                **baseline_access_fields("C00", "NONE"),
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T115900Z-develop-abc12340",
            )
            predictions = runner.run_oof_predictions(
                self.frame,
                self.section,
                config_id="C00",
                model_variant="NONE",
                run_id=valid.run_id,
                permit=valid,
            ).predictions
            wrong = ledger.append_access(
                path,
                actor="owner",
                reason="M7 wrong score-config fixture",
                symbol="ADVANC",
                config_id="C00",
                config_sha256="a" * 64,
                model_variant="NONE",
                feature_set="NONE",
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T115901Z-develop-abc12341",
            )
            predictions = predictions.copy()
            predictions["run_id"] = pd.Series(
                [wrong.run_id] * len(predictions), dtype="string"
            )

            with self.assertRaises(LedgerError):
                runner.build_row_scores(
                    predictions,
                    self.frame,
                    self.section,
                    permit=wrong,
                )

    def test_c00_runner_produces_exactly_510_unique_oof_predictions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.append_access(
                Path(directory) / "ledger.jsonl",
                actor="owner",
                reason="M7 runner fixture",
                symbol="ADVANC",
                config_id="C00",
                model_variant="NONE",
                **baseline_access_fields("C00", "NONE"),
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T120000Z-develop-abc12345",
            )
            result = runner.run_oof_predictions(
                self.frame,
                self.section,
                config_id="C00",
                model_variant="NONE",
                run_id=permit.run_id,
                permit=permit,
            )

        self.assertEqual(len(result.predictions), 510)
        self.assertFalse(result.predictions.duplicated(["symbol", "trade_date"]).any())
        self.assertEqual(set(result.predictions["y_hat"]), {0.0})
        self.assertEqual(len(result.fits), 24)

    def test_c02_refits_only_model_b_training_rows_for_each_block(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.append_access(
                Path(directory) / "ledger.jsonl",
                actor="owner",
                reason="M7 learned baseline fixture",
                symbol="ADVANC",
                config_id="C02",
                model_variant="B",
                **baseline_access_fields("C02", "B"),
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T120100Z-develop-def67890",
            )
            result = runner.run_oof_predictions(
                self.frame,
                self.section,
                config_id="C02",
                model_variant="B",
                run_id=permit.run_id,
                permit=permit,
            )

        self.assertEqual(set(result.predictions["y_hat"]), {0.5})
        self.assertEqual(result.fits[0]["params"]["n_fit_rows"], 589)
        self.assertNotEqual(result.fits[0]["fit_scope_sha256"], "NOT_APPLICABLE")
        self.assertEqual(len(result.fits[0]["model_sha256"]), 64)
        self.assertEqual(len(result.fits[0]["params_sha256"]), 64)

    def test_row_scores_are_joined_after_predictions_without_dropping_oof_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.append_access(
                Path(directory) / "ledger.jsonl",
                actor="owner",
                reason="M7 score fixture",
                symbol="ADVANC",
                config_id="C00",
                model_variant="NONE",
                **baseline_access_fields("C00", "NONE"),
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T120200Z-develop-13579bdf",
            )
            run = runner.run_oof_predictions(
                self.frame,
                self.section,
                config_id="C00",
                model_variant="NONE",
                run_id=permit.run_id,
                permit=permit,
            )
            scores = runner.build_row_scores(
                run.predictions,
                self.frame,
                self.section,
                permit=permit,
            )

        self.assertEqual(len(scores), 510)
        self.assertFalse(scores.duplicated(["symbol", "trade_date"]).any())
        self.assertEqual(set(scores["error"]), {0.5})
        self.assertEqual(set(scores["squared_error"]), {0.25})
        self.assertEqual(set(scores["absolute_error"]), {0.5})
        self.assertEqual(set(scores["b0_squared_error"]), {0.25})
        self.assertEqual(set(scores["loss_diff_B0"]), {0.0})
        self.assertTrue(scores["P_hat_B0"].equals(scores["P_hat_raw"]))
        self.assertGreaterEqual(scores["staleness_days"].min(), 23)
        self.assertLessEqual(scores["staleness_days"].max(), 44)

    def test_future_validation_labels_cannot_change_b1_predictions(self) -> None:
        last = self.section["fit_blocks"][-1]
        changed = self.frame.copy()
        future = changed["trade_date"].between(
            date.fromisoformat(last["predict_start"]),
            date.fromisoformat(last["predict_end"]),
        )
        changed.loc[future, "P"] = Decimal("9999.00")
        changed.loc[future, "y"] = Decimal("9899.00")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            common = {
                "actor": "owner",
                "reason": "M7 label perturbation fixture",
                "symbol": "ADVANC",
                "config_id": "C02",
                "model_variant": "B",
                **baseline_access_fields("C02", "B"),
                "hashes": {
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                "seed_set": {"base_seed": 3403, "derived": []},
            }
            first = ledger.append_access(
                path,
                run_id="20260902T120300Z-develop-2468ace0",
                **common,
            )
            second = ledger.append_access(
                path,
                run_id="20260902T120400Z-develop-2468ace1",
                **common,
            )
            original = runner.run_oof_predictions(
                self.frame,
                self.section,
                config_id="C02",
                model_variant="B",
                run_id=first.run_id,
                permit=first,
            ).predictions
            perturbed = runner.run_oof_predictions(
                changed,
                self.section,
                config_id="C02",
                model_variant="B",
                run_id=second.run_id,
                permit=second,
            ).predictions

        compared = ["symbol", "trade_date", "y_hat", "P_hat_raw", "block_id"]
        pd.testing.assert_frame_equal(original[compared], perturbed[compared])

    def test_prediction_runner_does_not_read_official_close_without_layer3_fallback(self) -> None:
        without_close = self.frame.drop(columns=["P"])
        with tempfile.TemporaryDirectory() as directory:
            permit = ledger.append_access(
                Path(directory) / "ledger.jsonl",
                actor="owner",
                reason="M7 no-label-read fixture",
                symbol="ADVANC",
                config_id="C02",
                model_variant="B",
                **baseline_access_fields("C02", "B"),
                hashes={
                    "feature": "b" * 64,
                    "split": "c" * 64,
                    "data": "d" * 64,
                    "code": "e" * 64,
                    "environment": "f" * 64,
                },
                seed_set={"base_seed": 3403, "derived": []},
                run_id="20260902T120450Z-develop-2468ace2",
            )
            result = runner.run_oof_predictions(
                without_close,
                self.section,
                config_id="C02",
                model_variant="B",
                run_id=permit.run_id,
                permit=permit,
            )
        self.assertEqual(len(result.predictions), 510)

    def test_m7_gates_cover_fitted_scope_time_split_and_fallback_rules(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            runs = {}
            for config_id, variant, run_id in (
                ("C00", "NONE", "20260902T120500Z-develop-a1b2c3d4"),
                ("C02", "B", "20260902T120600Z-develop-a1b2c3d5"),
            ):
                permit = ledger.append_access(
                    path,
                    actor="owner",
                    reason="M7 gate fixture",
                    symbol="ADVANC",
                    config_id=config_id,
                    model_variant=variant,
                    **baseline_access_fields(config_id, variant),
                    hashes={
                        "feature": "b" * 64,
                        "split": "c" * 64,
                        "data": "d" * 64,
                        "code": "e" * 64,
                        "environment": "f" * 64,
                    },
                    seed_set={"base_seed": 3403, "derived": []},
                    run_id=run_id,
                )
                runs[config_id] = runner.run_oof_predictions(
                    self.frame,
                    self.section,
                    config_id=config_id,
                    model_variant=variant,
                    run_id=run_id,
                    permit=permit,
                )

        results = (
            leakage.gate_m7_fit_scope(
                sample=self.frame,
                fold_section=self.section,
                runs=runs,
            ),
            leakage.gate_m7_time_split(
                sample=self.frame,
                fold_section=self.section,
                runs=runs,
            ),
            leakage.gate_m7_target_and_fallback(sample=self.frame, runs=runs),
        )
        self.assertTrue(all(result.status == STATUS_PASS for result in results))
        self.assertTrue(all(result.coverage == "M7_SCOPE" for result in results))

        learned = runs["C02"]
        changed_fits = [dict(fitted) for fitted in learned.fits]
        changed_fits[0]["block_id"] = "NO_FIT"
        changed_model = baselines.FittedBaseline(
            config_id=str(changed_fits[0]["config_id"]),
            algorithm=str(changed_fits[0]["algorithm"]),
            model_variant=str(changed_fits[0]["model_variant"]),
            block_id="NO_FIT",
            fit_scope_sha256=str(changed_fits[0]["fit_scope_sha256"]),
            params=dict(changed_fits[0]["params"]),
        )
        changed_fits[0]["model_sha256"] = sha256_bytes(
            baselines.serialize_fitted(changed_model)
        )
        tampered = runner.BaselineRun(
            predictions=learned.predictions,
            fits=tuple(changed_fits),
        )
        rejected = leakage.gate_m7_fit_scope(
            sample=self.frame,
            fold_section=self.section,
            runs={"C02": tampered},
        )
        self.assertNotEqual(rejected.status, STATUS_PASS)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
