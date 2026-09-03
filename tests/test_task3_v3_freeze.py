"""Contract tests for Task 3 v3 champion selection and the freeze record."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.govern import freeze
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


if __name__ == "__main__":  # pragma: no cover - CLI
    unittest.main()
