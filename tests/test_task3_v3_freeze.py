"""Contract tests for Task 3 v3 champion selection and the freeze record."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.task3.versions3.pipeline.errors import ContractError, LedgerError
from src.task3.versions3.pipeline.evaluate import runner
from src.task3.versions3.pipeline.gates import controls
from src.task3.versions3.pipeline.govern import freeze, ledger
from src.task3.versions3.pipeline.io import writers


ROOT = Path(__file__).resolve().parents[1]

#: Every config the KBANK ladder must have run before selection is allowed.
FULL_LADDER = tuple(freeze.SELECTABLE_CONFIGS)


def result(
    config_id: str,
    *,
    variant: str = "A",
    status: str = "INCONCLUSIVE",
    rmse: float = 1.0,
    r2: float = 0.01,
    run_id: str | None = None,
    rows: int = freeze.OOF_ROWS,
) -> dict:
    return {
        "config_id": config_id,
        "model_variant": variant,
        "status": status,
        "rmse_raw": rmse,
        "r2_os": r2,
        "run_id": run_id or f"run-{config_id}",
        "access_seq": int(config_id[1:]),
        "artifact_hashes": {},
        "row_counts": {"predictions": rows, "row_scores": rows},
    }


def full_ladder(**overrides: dict) -> list[dict]:
    """A complete KBANK ladder; ``overrides`` replaces individual configs."""
    rows = [result(config_id, rmse=2.0 + index) for index, config_id in enumerate(FULL_LADDER)]
    by_id = {row["config_id"]: row for row in rows}
    by_id.update(overrides)
    return list(by_id.values())


class SelectionRuleTests(unittest.TestCase):
    def test_lowest_rmse_among_eligible_wins(self) -> None:
        ladder = full_ladder(
            C13=result("C13", status="DEV_ELIGIBLE", rmse=0.9),
            C15=result("C15", status="DEV_ELIGIBLE", rmse=0.8),
        )
        decision = freeze.select("KBANK", ladder)
        self.assertEqual(decision["outcome"], "DEV_CHAMPION")
        self.assertEqual(decision["config_id"], "C15")
        self.assertEqual(decision["n_eligible"], 2)
        self.assertAlmostEqual(decision["margin_over_runner_up"], 0.1)
        self.assertFalse(decision["tie_break_used"])

    def test_a_lower_rmse_that_is_not_eligible_never_wins(self) -> None:
        """Ranking is over eligible candidates only, not over the whole ladder."""
        ladder = full_ladder(
            C05=result("C05", status="INCONCLUSIVE", rmse=0.1),
            C15=result("C15", status="DEV_ELIGIBLE", rmse=0.8),
        )
        decision = freeze.select("KBANK", ladder)
        self.assertEqual(decision["config_id"], "C15")
        self.assertEqual(decision["ranking"][0]["config_id"], "C05")

    def test_tie_inside_tolerance_takes_the_earlier_ladder_entry(self) -> None:
        ladder = full_ladder(
            C09=result("C09", status="DEV_ELIGIBLE", rmse=0.8),
            C15=result("C15", status="DEV_ELIGIBLE", rmse=0.8 - 1e-9),
        )
        decision = freeze.select("KBANK", ladder)
        self.assertEqual(decision["config_id"], "C09")
        self.assertTrue(decision["tie_break_used"])

    def test_no_eligible_candidate_falls_back_to_b0(self) -> None:
        decision = freeze.select("KBANK", full_ladder())
        self.assertEqual(decision["outcome"], "FALLBACK_B0_RW")
        self.assertEqual(decision["config_id"], "C00")
        self.assertEqual(decision["n_eligible"], 0)

    def test_baselines_are_not_selectable(self) -> None:
        for config_id in ("C00", "C01", "C02", "C03", "C04"):
            self.assertNotIn(config_id, freeze.SELECTABLE_CONFIGS)


class LadderCompletenessTests(unittest.TestCase):
    def test_missing_config_stops_selection(self) -> None:
        ladder = [row for row in full_ladder() if row["config_id"] != "C17"]
        with self.assertRaises(ContractError) as caught:
            freeze.select("KBANK", ladder)
        self.assertEqual(caught.exception.first_bad_key, ["KBANK", "C17"])

    def test_advanc_may_skip_the_kbank_only_fs2_pair(self) -> None:
        ladder = [row for row in full_ladder() if row["config_id"] not in {"C09", "C10"}]
        freeze.assert_ladder_complete("ADVANC", ladder)
        with self.assertRaises(ContractError):
            freeze.assert_ladder_complete("KBANK", ladder)

    def test_wrong_oof_row_count_stops_selection(self) -> None:
        ladder = full_ladder(C15=result("C15", status="DEV_ELIGIBLE", rmse=0.8, rows=509))
        with self.assertRaises(ContractError) as caught:
            freeze.select("KBANK", ladder)
        self.assertEqual(caught.exception.expected, freeze.OOF_ROWS)


class QuarantineTests(unittest.TestCase):
    def test_undisposed_quarantine_stops_the_freeze(self) -> None:
        incidents = [
            {"run_id": "run-a", "impact": {"governance_eligibility": "QUARANTINED"}},
        ]
        with self.assertRaises(ContractError) as caught:
            freeze.assert_quarantines_disposed(incidents)
        self.assertEqual(caught.exception.first_bad_key, "run-a")

    def test_disposition_that_names_the_run_clears_it(self) -> None:
        incidents = [
            {"run_id": "run-a", "impact": {"governance_eligibility": "QUARANTINED"}},
            {"supersedes_interim_disposition_for": ["run-a"]},
        ]
        summary = freeze.assert_quarantines_disposed(incidents)
        self.assertEqual(summary["status"], "ALL_DISPOSED")
        self.assertEqual(summary["disposed_runs"], ["run-a"])

    def test_the_committed_incident_ledger_is_fully_disposed(self) -> None:
        incidents = freeze.load_jsonl(
            ROOT / "src/task3/versions3/records/incident_ledger.jsonl"
        )
        summary = freeze.assert_quarantines_disposed(incidents)
        self.assertEqual(summary["status"], "ALL_DISPOSED")
        self.assertEqual(len(summary["quarantined_runs"]), 7)


class ArtifactVerificationTests(unittest.TestCase):
    def test_tampered_artifact_stops_the_freeze(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            run_dir = root / "run-1"
            run_dir.mkdir()
            written = writers.write_json(run_dir / "metrics.json", {"a": 1})
            freeze.verify_run_artifacts(root, "run-1", {"metrics.json": written.sha256})
            (run_dir / "metrics.json").write_text('{"a": 2}', encoding="utf-8")
            with self.assertRaises(ContractError):
                freeze.verify_run_artifacts(root, "run-1", {"metrics.json": written.sha256})

    def test_missing_artifact_stops_the_freeze(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "run-1").mkdir()
            with self.assertRaises(ContractError) as caught:
                freeze.verify_run_artifacts(root, "run-1", {"metrics.json": "0" * 64})
            self.assertEqual(caught.exception.actual, "missing")


class RecordWriteTests(unittest.TestCase):
    def test_an_existing_record_is_never_replaced(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            target = Path(name) / "freeze_record.yaml"
            freeze.write_record(target, {"record_version": freeze.RECORD_VERSION})
            with self.assertRaises(ContractError) as caught:
                freeze.write_record(target, {"record_version": "other"})
            self.assertEqual(caught.exception.actual, "present")

    def test_record_round_trips_through_yaml(self) -> None:
        import yaml

        with tempfile.TemporaryDirectory() as name:
            target = Path(name) / "freeze_record.yaml"
            payload = {"champions": {"KBANK": {"config_id": "C15"}}, "n": 510}
            written = freeze.write_record(target, payload)
            self.assertEqual(yaml.safe_load(target.read_text(encoding="utf-8")), payload)
            self.assertEqual(writers.read_sidecar(target), written.sha256)


class CandidateResultsTests(unittest.TestCase):
    def test_invalid_outcomes_and_baselines_are_dropped(self) -> None:
        records = [
            {
                "record_type": "OUTCOME",
                "symbol": "KBANK",
                "config_id": "C04",
                "model_variant": "B",
                "status": "PASS",
                "access_seq": 1,
                "run_id": "r1",
                "metrics": {"rmse_raw": 0.5, "r2_os": 0.03},
            },
            {
                "record_type": "OUTCOME",
                "symbol": "KBANK",
                "config_id": "C15",
                "model_variant": "A",
                "status": "INVALID",
                "access_seq": 2,
                "run_id": "r2",
                "metrics": {"rmse_raw": 0.1, "r2_os": 0.9},
            },
            {
                "record_type": "ACCESS",
                "symbol": "KBANK",
                "config_id": "C15",
                "access_seq": 3,
            },
            {
                "record_type": "OUTCOME",
                "symbol": "KBANK",
                "config_id": "C15",
                "model_variant": "A",
                "status": "DEV_ELIGIBLE",
                "access_seq": 4,
                "run_id": "r3",
                "metrics": {"rmse_raw": 0.48, "r2_os": 0.13},
            },
        ]
        collected = freeze.candidate_results(records)
        self.assertEqual([row["run_id"] for row in collected["KBANK"]], ["r3"])

    def test_malformed_ledger_line_is_reported_with_its_number(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "ledger.jsonl"
            path.write_text('{"a": 1}\nnot json\n', encoding="utf-8")
            with self.assertRaises(ContractError) as caught:
                freeze.load_jsonl(path)
            self.assertEqual(caught.exception.first_bad_key, [str(path), 2])


class CommittedLedgerSelectionTests(unittest.TestCase):
    """The rule applied to the real ledger, without writing anything."""

    def setUp(self) -> None:
        self.records = freeze.load_jsonl(
            ROOT / "src/task3/versions3/records/validation_ledger.jsonl"
        )
        self.by_symbol = freeze.candidate_results(self.records)

    def test_both_symbols_have_a_complete_applicable_ladder(self) -> None:
        for symbol, results in sorted(self.by_symbol.items()):
            with self.subTest(symbol=symbol):
                freeze.assert_ladder_complete(symbol, results)
                freeze.assert_oof_rows(symbol, results)

    def test_selection_is_deterministic_and_needs_no_tie_break(self) -> None:
        expected = {"ADVANC": ("C08", "B"), "KBANK": ("C15", "A")}
        for symbol, results in sorted(self.by_symbol.items()):
            with self.subTest(symbol=symbol):
                decision = freeze.select(symbol, results)
                self.assertEqual(decision["outcome"], "DEV_CHAMPION")
                self.assertEqual(
                    (decision["config_id"], decision["model_variant"]), expected[symbol]
                )
                self.assertFalse(decision["tie_break_used"])
                self.assertGreater(decision["margin_over_runner_up"], 0.0)

    def test_the_champion_is_the_lowest_rmse_eligible_row(self) -> None:
        for symbol, results in sorted(self.by_symbol.items()):
            with self.subTest(symbol=symbol):
                decision = freeze.select(symbol, results)
                eligible = [row for row in results if row["status"] == "DEV_ELIGIBLE"]
                self.assertEqual(
                    decision["rmse_raw"], min(row["rmse_raw"] for row in eligible)
                )


class RunRoleTests(unittest.TestCase):
    """Protocol 10.2 labels negative controls so they can never be selected."""

    def _access(self, path: Path, **overrides):
        payload = {
            "actor": "test",
            "reason": "test",
            "symbol": "KBANK",
            "config_id": "C15",
            "config_sha256": "a" * 64,
            "model_variant": "A",
            "feature_set": "FS3",
            "hashes": {name: "b" * 64 for name in ledger.REQUIRED_HASHES},
            "seed_set": {"base_seed": 3403},
            "run_id": "20260903T000000Z-develop-abcdef12",
        }
        payload.update(overrides)
        return ledger.append_access(path, **payload)

    def test_unregistered_role_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "ledger.jsonl"
            with self.assertRaises(LedgerError) as caught:
                self._access(path, run_role="whatever")
            self.assertEqual(caught.exception.first_bad_key, "run_role")

    def test_role_reaches_both_records_and_defaults_to_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "ledger.jsonl"
            permit = self._access(path, run_role=ledger.RUN_ROLE_NEGATIVE_CONTROL)
            self.assertEqual(permit.run_role, "negative_control")
            ledger.append_outcome(
                path,
                permit=permit,
                status="NOT_SUPPORTED",
                artifact_hashes={},
                row_counts={"row_scores": 510},
                gate_results={},
                metrics={"r2_os": -0.05},
            )
            records = freeze.load_jsonl(path)
            self.assertEqual([r["run_role"] for r in records], ["negative_control"] * 2)

            default_permit = self._access(
                path, run_id="20260903T000001Z-develop-abcdef12"
            )
            self.assertEqual(default_permit.run_role, "candidate")

    def test_role_stays_out_of_the_identity_digest(self) -> None:
        """Existing records predate run_role; their identity must still verify."""
        with tempfile.TemporaryDirectory() as name:
            first = self._access(Path(name) / "a.jsonl")
            second = self._access(
                Path(name) / "b.jsonl", run_role=ledger.RUN_ROLE_NEGATIVE_CONTROL
            )
            self.assertEqual(first.identity_sha256, second.identity_sha256)

    def test_negative_controls_are_dropped_from_selection(self) -> None:
        base = {
            "record_type": "OUTCOME",
            "symbol": "KBANK",
            "config_id": "C15",
            "model_variant": "A",
            "status": "DEV_ELIGIBLE",
            "metrics": {"rmse_raw": 0.48, "r2_os": 0.13},
        }
        records = [
            {**base, "access_seq": 1, "run_id": "champion"},
            {
                **base,
                "access_seq": 2,
                "run_id": "placebo",
                "run_role": "negative_control",
                "metrics": {"rmse_raw": 0.01, "r2_os": 0.99},
            },
        ]
        collected = freeze.candidate_results(records)
        self.assertEqual([row["run_id"] for row in collected["KBANK"]], ["champion"])

    def test_the_committed_ledger_has_no_unlabelled_control(self) -> None:
        records = freeze.load_jsonl(
            ROOT / "src/task3/versions3/records/validation_ledger.jsonl"
        )
        roles = {str(r.get("run_role", "candidate")) for r in records}
        self.assertTrue(roles <= set(ledger.RUN_ROLES), roles)


class ShiftedTargetTests(unittest.TestCase):
    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": ["KBANK"] * 6,
                "trade_date": list(range(6)),
                "y": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "x": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0],
            }
        )

    def test_shift_rotates_the_target_and_leaves_everything_else(self) -> None:
        original = self.frame()
        shifted = runner._shift_training_target(original, 2)
        self.assertEqual(list(shifted["y"]), [5.0, 6.0, 1.0, 2.0, 3.0, 4.0])
        self.assertEqual(list(shifted["x"]), list(original["x"]))
        self.assertEqual(list(shifted["trade_date"]), list(original["trade_date"]))
        # the target's own values survive; only the pairing is broken
        self.assertEqual(sorted(shifted["y"]), sorted(original["y"]))
        self.assertEqual(list(original["y"]), [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])

    def test_zero_shift_is_the_identity(self) -> None:
        original = self.frame()
        self.assertIs(runner._shift_training_target(original, 0), original)

    def test_shift_wraps_around_a_short_block(self) -> None:
        original = self.frame()
        self.assertEqual(
            list(runner._shift_training_target(original, 8)["y"]),
            list(runner._shift_training_target(original, 2)["y"]),
        )

    def test_registered_shift_set_is_22k_for_k_1_to_20(self) -> None:
        self.assertEqual(runner.NC3_SHIFT_UNIT, 22)
        self.assertEqual(runner.NC3_SHIFTS, tuple(range(1, 21)))


class PlaceboGuardTests(unittest.TestCase):
    def permit(self, role: str) -> ledger.ValidationPermit:
        return ledger.ValidationPermit(
            ledger_path=Path("/tmp/x.jsonl"),
            access_seq=1,
            symbol="KBANK",
            config_id="C15",
            config_sha256="a" * 64,
            model_variant="A",
            feature_set="FS3",
            run_id="20260903T000000Z-develop-abcdef12",
            identity_sha256="c" * 64,
            run_role=role,
        )

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame({"symbol": ["KBANK"], "trade_date": [0], "y": [1.0]})

    def test_unregistered_shift_is_refused(self) -> None:
        with self.assertRaises(ContractError) as caught:
            runner.run_nc3_placebo(
                self.frame(),
                {},
                feature_registry=None,
                config_id="C15",
                model_variant="A",
                shift_k=21,
                run_id="20260903T000000Z-develop-abcdef12",
                permit=self.permit("negative_control"),
            )
        self.assertEqual(caught.exception.first_bad_key, "shift_k")

    def test_a_candidate_permit_may_not_run_a_placebo(self) -> None:
        with self.assertRaises(LedgerError) as caught:
            runner.run_nc3_placebo(
                self.frame(),
                {},
                feature_registry=None,
                config_id="C15",
                model_variant="A",
                shift_k=1,
                run_id="20260903T000000Z-develop-abcdef12",
                permit=self.permit("candidate"),
            )
        self.assertEqual(caught.exception.first_bad_key, "run_role")


class Nc3GateTests(unittest.TestCase):
    def decisions(self, **overrides) -> list[dict]:
        rows = [
            {"shift_k": k, "status": "NOT_SUPPORTED"} for k in range(1, 21)
        ]
        for index, value in overrides.items():
            rows[int(index[1:]) - 1]["status"] = value
        return rows

    def test_twenty_failing_placebos_pass_the_control(self) -> None:
        gate = controls.nc3_shifted_target(
            champion_state="DEV_CHAMPION_FROZEN", placebo_decisions=self.decisions()
        )
        self.assertEqual(gate.status, "PASS")
        self.assertEqual(gate.evidence["alert_status"], "PASS")

    def test_one_eligible_placebo_raises_the_alert(self) -> None:
        gate = controls.nc3_shifted_target(
            champion_state="DEV_CHAMPION_FROZEN",
            placebo_decisions=self.decisions(k7="DEV_ELIGIBLE"),
        )
        self.assertNotEqual(gate.status, "PASS")
        self.assertEqual(gate.evidence["alert_status"], "NEGATIVE_CONTROL_ALERT")

    def test_a_partial_run_cannot_pass(self) -> None:
        gate = controls.nc3_shifted_target(
            champion_state="DEV_CHAMPION_FROZEN",
            placebo_decisions=self.decisions()[:5],
        )
        self.assertNotEqual(gate.status, "PASS")


if __name__ == "__main__":  # pragma: no cover - CLI
    unittest.main()
