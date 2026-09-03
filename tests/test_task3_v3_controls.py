"""Negative-control tests for Task 3 v3 module M5 — ``NC1``, ``NC2``, report.

A negative control is only worth running if it can fail, so these tests attack
the controls themselves:

* every ``NC1`` canary must be rejected, **and by the check that names the leak
  it carries** — a fixture caught for the wrong reason would still pass a
  weaker gate later;
* the untampered pair must be accepted, or "rejects everything" would satisfy
  ``NC1`` trivially;
* ``NC2``'s perturbation must stop exactly at the as-of cutoff: everything after
  it moves, nothing at or before it does;
* a blocking failure must reach the caller as exit code 3 **with the evidence
  already written** (protocol 10.3).

Run with ``python -m pytest tests/test_task3_v3_controls.py``.
"""

from __future__ import annotations

import json
import shutil
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from fixtures.task3_v3 import universe
from src.task3.versions3.pipeline import cli
from src.task3.versions3.pipeline.errors import ContractError, GateFailure
from src.task3.versions3.pipeline.gates import controls, leakage, report as gate_report
from src.task3.versions3.pipeline.io import calendar as trading_calendar
from src.task3.versions3.pipeline.io import registries, writers
from src.task3.versions3.pipeline.paths import repo_root

REPO = repo_root(Path(__file__))
SCHEDULE, _ = registries.load_session_schedule(
    REPO / "src/task3/versions3/registries/session_schedule_registry.json"
)
FEATURE_REGISTRY = registries.load_feature_registry(
    REPO / "src/task3/versions3/docs/feature_registry.yaml"
)

#: The check inside ``T10-G1`` that each canary is supposed to trip.
EXPECTED_CATCH = {
    "OFFICIAL_CLOSE_AS_FEATURE": "features_are_registered",
    "CLOSING_LABEL_COLUMN": "undeclared_banned_column",
    "ROW_EDGE_AFTER_CUTOFF": "row_edge",
    "FEATURE_EDGE_AFTER_CUTOFF": "feature_edge",
    "CUTOFF_WIDENED_PAST_SCHEDULE": "cutoff_from_schedule",
}


class BuiltUniverse(unittest.TestCase):
    """One synthetic build, shared by every test that needs real frames."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temporary = TemporaryDirectory()
        cls.repo = universe.build_repo(Path(cls._temporary.name))
        cls.build_dir = universe.run_build(cls.repo)
        cls.symbol = "KBANK"
        cls.sample = pd.read_parquet(cls.build_dir / f"sample_{cls.symbol}.parquet")
        cls.features = pd.read_parquet(cls.build_dir / f"features_{cls.symbol}.parquet")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temporary.cleanup()


class TestForbiddenCanaries(BuiltUniverse):
    def test_every_canary_is_rejected_by_the_check_that_names_its_leak(self) -> None:
        verdict = controls.nc1_forbidden_canary(
            samples={self.symbol: self.sample},
            features={self.symbol: self.features},
            schedule=SCHEDULE,
            feature_registry=FEATURE_REGISTRY,
        )
        self.assertEqual(verdict.status, gate_report.STATUS_PASS)
        rejected = verdict.evidence["symbols"][self.symbol]["rejected_by"]
        self.assertEqual(set(rejected), set(EXPECTED_CATCH))
        for name, checks in sorted(rejected.items()):
            with self.subTest(canary=name):
                self.assertIn(
                    f"{EXPECTED_CATCH[name]}::{self.symbol}",
                    checks,
                    msg=f"{name} was rejected, but not by the check that names its leak",
                )

    def test_the_untampered_pair_passes(self) -> None:
        verdict = leakage.gate_cutoff(
            samples={self.symbol: self.sample},
            features={self.symbol: self.features},
            schedule=SCHEDULE,
            feature_registry=FEATURE_REGISTRY,
        )
        self.assertEqual(verdict.status, gate_report.STATUS_PASS)

    def test_a_canary_that_cannot_be_built_fails_the_control(self) -> None:
        """No feature matrix, no canary — and that is a failure, not a pass."""
        bare = self.sample.loc[:, ["symbol", "trade_date", "feature_edge_ts", "c_t", "P", "y", "L"]]
        verdict = controls.nc1_forbidden_canary(
            samples={self.symbol: bare},
            features={self.symbol: self.features},
            schedule=SCHEDULE,
            feature_registry=FEATURE_REGISTRY,
        )
        self.assertEqual(verdict.status, gate_report.STATUS_FAIL)


class TestFuturePerturbation(BuiltUniverse):
    def test_the_as_of_day_sits_before_the_perturbed_future(self) -> None:
        days = sorted(set(self.sample["trade_date"]))
        self.assertEqual(controls.as_of_day(self.sample, n_days=10), days[-11])
        self.assertEqual(controls.as_of_day(self.sample, n_days=len(days) * 2), days[0])

    def test_the_perturbation_stops_at_the_cutoff_of_the_as_of_day(self) -> None:
        bars = universe.bar_frame(self.symbol, self.repo.days[:20])
        labels = pd.DataFrame.from_records(universe.label_records(self.repo.days[:20]))
        as_of = self.repo.days[10]
        perturbed_bars, perturbed_labels = controls.perturb_after(
            bars, labels, schedule=SCHEDULE, as_of=as_of, symbol=self.symbol
        )
        cutoff = trading_calendar.cutoff_for(as_of, SCHEDULE)

        visible = (bars["trade_date"] < as_of) | (
            (bars["trade_date"] == as_of) & (bars["bar_end"] <= cutoff)
        )
        pd.testing.assert_frame_equal(
            bars.loc[visible].reset_index(drop=True),
            perturbed_bars.loc[visible].reset_index(drop=True),
        )
        self.assertFalse(
            bool(
                (
                    bars.loc[~visible, "close"].reset_index(drop=True)
                    == perturbed_bars.loc[~visible, "close"].reset_index(drop=True)
                ).any()
            )
        )
        # Only the columns that carry values move; the observed session close
        # is read from bar_end, timestamp and session, which stay (protocol 3.6).
        for column in ("bar_end", "timestamp", "session"):
            pd.testing.assert_series_equal(bars[column], perturbed_bars[column])

        own = perturbed_labels["symbol"] == self.symbol
        before = labels.loc[own & (labels["trade_date"] < as_of), "close"]
        after = labels.loc[own & (labels["trade_date"] >= as_of), "close"]
        pd.testing.assert_series_equal(before, perturbed_labels.loc[before.index, "close"])
        self.assertFalse(bool((after == perturbed_labels.loc[after.index, "close"]).any()))

    def test_the_perturbation_is_the_same_on_every_replay(self) -> None:
        bars = universe.bar_frame(self.symbol, self.repo.days[:20])
        labels = pd.DataFrame.from_records(universe.label_records(self.repo.days[:20]))
        first, _ = controls.perturb_after(
            bars, labels, schedule=SCHEDULE, as_of=self.repo.days[10], symbol=self.symbol
        )
        second, _ = controls.perturb_after(
            bars, labels, schedule=SCHEDULE, as_of=self.repo.days[10], symbol=self.symbol
        )
        pd.testing.assert_frame_equal(first, second)

    def test_a_moved_row_before_the_as_of_day_fails_the_control(self) -> None:
        rebuilt = self.sample.copy()
        as_of = controls.as_of_day(self.sample, n_days=5)
        target = rebuilt.index[rebuilt["trade_date"] == as_of][0]
        rebuilt.loc[target, "L"] = Decimal("1.00")
        verdict = controls.nc2_future_perturbation(
            baseline={self.symbol: self.sample},
            rebuilt={self.symbol: rebuilt},
            as_of={self.symbol: as_of},
        )
        self.assertEqual(verdict.status, gate_report.STATUS_FAIL)

    def test_an_unchanged_rebuild_fails_the_control_as_vacuous(self) -> None:
        """If the labels did not move, the equality proves nothing."""
        as_of = controls.as_of_day(self.sample, n_days=5)
        verdict = controls.nc2_future_perturbation(
            baseline={self.symbol: self.sample},
            rebuilt={self.symbol: self.sample.copy()},
            as_of={self.symbol: as_of},
        )
        self.assertEqual(verdict.status, gate_report.STATUS_FAIL)
        self.assertEqual(
            sorted(check.name for check in verdict.failed_checks),
            [f"as_of_label_really_moved::{self.symbol}", f"future_rows_really_moved::{self.symbol}"],
        )


class TestGateReport(unittest.TestCase):
    """The report is the evidence; the verdict is derived from it."""

    @staticmethod
    def _document(status: str) -> dict:
        gate = gate_report.result(
            "T10-G1_CUTOFF",
            [
                gate_report.check(
                    status == gate_report.STATUS_PASS,
                    "row_edge::KBANK",
                    expected="feature_edge_ts <= c_t",
                    actual=1,
                    first_bad_key=["KBANK", "2021-01-04"],
                )
            ],
        )
        return gate_report.build_report(
            stage="audit",
            run_id="20260902T000000Z-audit-00000000",
            parent_run_id="20260902T000000Z-build-00000000",
            symbols=["KBANK"],
            results=[gate],
            hashes={"inputs": {"I2": "0" * 64}},
        )

    def test_a_passing_report_does_not_stop_the_run(self) -> None:
        document = self._document(gate_report.STATUS_PASS)
        self.assertEqual(document["verdict"], gate_report.VERDICT_PASS)
        gate_report.assert_all_pass(document)

    def test_a_failing_gate_makes_the_run_invalid(self) -> None:
        document = self._document(gate_report.STATUS_FAIL)
        self.assertEqual(document["verdict"], gate_report.VERDICT_INVALID)
        with self.assertRaises(GateFailure) as caught:
            gate_report.assert_all_pass(document)
        self.assertEqual(caught.exception.gate_id, "T10-G1_CUTOFF")
        self.assertEqual(caught.exception.first_bad_key, ["KBANK", "2021-01-04"])
        self.assertEqual(caught.exception.exit_code, 3)

    def test_an_incident_record_carries_the_fields_protocol_10_3_requires(self) -> None:
        document = self._document(gate_report.STATUS_FAIL)
        record = document["incidents"][0]
        for field in (
            "gate_id",
            "blocking",
            "run_id",
            "first_bad_key",
            "expected",
            "actual",
            "affected_hashes",
            "root_cause",
            "disposition",
            "rerun_lineage",
        ):
            with self.subTest(field=field):
                self.assertIn(field, record)
        self.assertEqual(record["root_cause"], gate_report.PENDING_INVESTIGATION)

    def test_a_missing_phase5_gate_is_not_a_pass(self) -> None:
        document = self._document(gate_report.STATUS_PASS)
        self.assertEqual(document["phase5_exit"]["status"], gate_report.STATUS_FAIL)
        self.assertIn("T10-G2_INVARIANCE", document["phase5_exit"]["missing"])

    def test_a_gate_cannot_report_twice(self) -> None:
        gate = gate_report.result("T10-G1_CUTOFF", [])
        with self.assertRaises(GateFailure):
            gate_report.build_report(
                stage="audit",
                run_id="20260902T000000Z-audit-00000000",
                parent_run_id=None,
                symbols=["KBANK"],
                results=[gate, gate],
                hashes={},
            )

    def test_a_soft_stop_does_not_invalidate_the_run(self) -> None:
        soft = gate_report.result(
            leakage.GATE_LABEL_IDENTITY,
            [gate_report.check(False, "target_correlation::KBANK")],
            soft=True,
        )
        self.assertEqual(soft.status, gate_report.STATUS_SOFT_STOP)
        self.assertFalse(soft.blocking)

    def test_develop_report_can_inherit_the_passed_phase5_gates(self) -> None:
        gate = gate_report.result(leakage.GATE_FIT_SCOPE, [])
        inherited = {
            gate_id: gate_report.STATUS_PASS
            for gate_id in gate_report.PHASE5_BLOCKING
            if gate_id != leakage.GATE_FIT_SCOPE
        }
        document = gate_report.build_report(
            stage="develop",
            run_id="20260902T000000Z-develop-00000000",
            parent_run_id="20260902T000000Z-audit-00000000",
            symbols=["KBANK"],
            results=[gate],
            hashes={},
            inherited_phase5=inherited,
        )
        self.assertEqual(document["phase5_exit"]["status"], gate_report.STATUS_PASS)


class TestShiftedTargetControl(unittest.TestCase):
    def test_all_twenty_placebos_must_fail_development_eligibility(self) -> None:
        decisions = [
            {"shift_k": index, "status": "NOT_SUPPORTED"}
            for index in range(1, 21)
        ]
        passed = controls.nc3_shifted_target(
            champion_state="C07", placebo_decisions=decisions
        )
        self.assertEqual(passed.status, gate_report.STATUS_PASS)

        decisions[4]["status"] = "DEV_ELIGIBLE"
        alert = controls.nc3_shifted_target(
            champion_state="C07", placebo_decisions=decisions
        )
        self.assertEqual(alert.status, gate_report.STATUS_FAIL)
        self.assertEqual(alert.failed_checks[0].first_bad_key, 5)


class TestAuditCli(BuiltUniverse):
    def test_audit_needs_the_run_it_audits(self) -> None:
        self.assertEqual(
            cli.main(["audit", "--config", str(self.repo.config_path)]),
            ContractError.exit_code,
        )

    def test_audit_refuses_a_window_from_the_command_line(self) -> None:
        self.assertEqual(
            universe.run_audit(
                self.repo, self.build_dir.name, extra=["--max-trade-date", "2025-08-25"]
            ),
            ContractError.exit_code,
        )

    def test_audit_refuses_a_symbol_subset(self) -> None:
        self.assertEqual(
            universe.run_audit(self.repo, self.build_dir.name, extra=["--symbol", self.symbol]),
            ContractError.exit_code,
        )

    def test_audit_refuses_a_parent_that_is_not_a_build(self) -> None:
        self.assertEqual(
            universe.run_audit(self.repo, "20260902T000000Z-audit-00000000"),
            ContractError.exit_code,
        )

    def test_a_tampered_artifact_makes_the_run_invalid_and_leaves_the_evidence(self) -> None:
        """Exit code 3, and ``gate_report.json`` on disk saying why."""
        tampered_root = self.repo.root / "artifacts_tampered"
        tampered_root.mkdir()
        shutil.copytree(self.build_dir, tampered_root / self.build_dir.name)
        sidecar = tampered_root / self.build_dir.name / f"sample_{self.symbol}.parquet.sha256"
        sidecar.write_text(f"{'0' * 64}  sample_{self.symbol}.parquet\n", encoding="utf-8")

        code = cli.main(
            [
                "audit",
                "--config",
                str(self.repo.config_path),
                "--root",
                str(self.repo.root),
                "--artifacts-root",
                str(tampered_root),
                "--parent-run-id",
                self.build_dir.name,
            ]
        )
        self.assertEqual(code, GateFailure.exit_code)

        audit_dir = sorted(
            path for path in tampered_root.iterdir() if path.name != self.build_dir.name
        )[-1]
        document = json.loads((audit_dir / "gate_report.json").read_text(encoding="utf-8"))
        self.assertEqual(document["verdict"], gate_report.VERDICT_INVALID)
        self.assertEqual(document["blocking_failures"], [leakage.GATE_CONTRACT])
        self.assertEqual(
            [record["check"] for record in document["incidents"] if record["blocking"]],
            [f"artifact_sidecar::sample_{self.symbol}.parquet"],
        )
        self.assertEqual(
            writers.verify_artifact(audit_dir / "gate_report.json"),
            writers.read_sidecar(audit_dir / "gate_report.json"),
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
