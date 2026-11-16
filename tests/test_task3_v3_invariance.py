"""T2 metamorphic tests for Task 3 v3 module M5 — ``T10-G2`` and ``T10-G6``.

The unit tests below check the two halves of the invariance gate separately,
because they fail for different reasons:

* the **perturbations** must perturb. A variant that quietly leaves the input
  alone turns the gate into a tautology, and the one that deletes bars must not
  delete a *day* — ``2021-04-01`` has no bar before its cutoff at all, and
  removing it would shift every lookback window after it (protocol 3.2, 4.2);
* the **comparison** must compare. It has to see through the representation a
  value came back in — a price read from ``decimal128(38, 15)`` is the same
  price the build produced — and it has to find a real difference on the first
  key where one exists (protocol 10.3).

The acceptance test at the end runs ``build`` and then ``audit`` on the
synthetic universe and asserts what core_structure section 10 requires of the
Phase 5 exit gate: every blocking gate ``PASS`` for both symbols, the report and
its sidecar on disk, and no metric opened.

Run with ``python -m pytest tests/test_task3_v3_invariance.py``.
"""

from __future__ import annotations

import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from fixtures.task3_v3 import universe
from src.task3.versions3.pipeline.gates import leakage
from src.task3.versions3.pipeline.gates.report import (
    STATUS_FAIL,
    STATUS_NOT_APPLICABLE,
    STATUS_PASS,
    PHASE5_BLOCKING,
)
from src.task3.versions3.pipeline.io import calendar as trading_calendar
from src.task3.versions3.pipeline.io import registries, writers
from src.task3.versions3.pipeline.paths import repo_root

SCHEDULE, _ = registries.load_session_schedule(
    repo_root(Path(__file__)) / "src/task3/versions3/registries/session_schedule_registry.json"
)


def _sample(rows: list[dict[str, object]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows)


class TestPerturbations(unittest.TestCase):
    """The input transforms of ``T10-G2`` must change what they claim to."""

    def setUp(self) -> None:
        self.days = universe.trading_days(count=3)
        self.bars = universe.bar_frame("KBANK", self.days)
        self.cutoff = trading_calendar.cutoff_for(self.days[0], SCHEDULE)

    def test_perturbing_touches_every_post_cutoff_price_and_nothing_else(self) -> None:
        perturbed = leakage.perturb_post_cutoff(self.bars, SCHEDULE)
        after = perturbed["bar_end"] > pd.Series(
            [trading_calendar.cutoff_for(day, SCHEDULE) for day in perturbed["trade_date"]]
        )
        self.assertTrue(bool(after.any()))
        self.assertTrue(bool((perturbed.loc[after, "close"] == Decimal("-1.00")).all()))
        # The columns the observed session close is read from are untouched:
        # they carry the E4 verdict, whose influence is one-way (protocol 3.6).
        for column in ("bar_end", "timestamp", "session"):
            pd.testing.assert_series_equal(self.bars[column], perturbed[column])
        pd.testing.assert_frame_equal(
            self.bars.loc[~after].reset_index(drop=True),
            perturbed.loc[~after].reset_index(drop=True),
        )

    def test_deleting_removes_the_answer_bars(self) -> None:
        deleted = leakage.delete_post_cutoff(self.bars, SCHEDULE)
        self.assertLess(len(deleted), len(self.bars))
        self.assertNotIn("closing_label", set(deleted["session"]))
        cutoffs = pd.Series(
            [trading_calendar.cutoff_for(day, SCHEDULE) for day in deleted["trade_date"]]
        )
        self.assertTrue(bool((deleted["bar_end"].reset_index(drop=True) <= cutoffs).all()))

    def test_deleting_keeps_a_day_whose_bars_are_all_after_the_cutoff(self) -> None:
        """The ``2021-04-01`` shape: a day with ``n_bars_before_cutoff = 0``.

        Removing its bars would remove the day from the trading-day calendar,
        and every lookback window after it would be one row out of step — a
        different universe, not the same one with less information.
        """
        # Every bar of the day ends after 15:59, so the day has nothing the
        # cutoff would keep and nothing the deletion may take.
        late = self.bars.loc[self.bars["trade_date"] == self.days[1]].copy()
        late["bar_end"] = late["bar_end"] + pd.Timedelta(hours=8)
        late["timestamp"] = late["timestamp"] + pd.Timedelta(hours=8)
        frame = pd.concat(
            [self.bars.loc[self.bars["trade_date"] != self.days[1]], late], ignore_index=True
        )
        deleted = leakage.delete_post_cutoff(frame, SCHEDULE)
        self.assertEqual(
            sorted(set(deleted["trade_date"])), sorted(set(frame["trade_date"]))
        )
        self.assertEqual(
            int((deleted["trade_date"] == self.days[1]).sum()), int(len(late))
        )

    def test_appended_sealed_days_leave_the_real_rows_alone(self) -> None:
        boundary = self.days[-1]
        appended = leakage.append_sealed_rows(self.bars, boundary=boundary, n_days=3)
        pd.testing.assert_frame_equal(self.bars, appended.iloc[: len(self.bars)])
        new_days = sorted(set(appended["trade_date"]) - set(self.bars["trade_date"]))
        self.assertEqual(len(new_days), 3)
        for day in new_days:
            self.assertGreater(day, boundary)
            self.assertLess(day.weekday(), 5)
        self.assertEqual(
            set(appended.loc[appended["trade_date"].isin(new_days), "close"]),
            {Decimal("9999.00")},
        )


class TestComparison(unittest.TestCase):
    """The comparison must see values, not their storage representation."""

    def test_decimal_scale_is_not_a_difference(self) -> None:
        self.assertEqual(
            leakage.cell_text(Decimal("179.950000000000000")),
            leakage.cell_text(Decimal("179.9500")),
        )
        self.assertEqual(leakage.cell_text(Decimal("100")), "100")

    def test_a_float_difference_below_display_precision_is_a_difference(self) -> None:
        self.assertNotEqual(leakage.cell_text(0.1 + 0.2), leakage.cell_text(0.3))

    def test_identical_frames_have_no_first_difference(self) -> None:
        frame = _sample(
            [{"symbol": "KBANK", "trade_date": date(2021, 1, 4), "f1_ret_1b": 0.5}]
        )
        self.assertIsNone(
            leakage.first_difference(frame, frame.copy(), ["symbol", "trade_date", "f1_ret_1b"])
        )

    def test_the_first_differing_key_is_reported(self) -> None:
        rows = [
            {"symbol": "KBANK", "trade_date": date(2021, 1, 4), "f1_ret_1b": 0.5},
            {"symbol": "KBANK", "trade_date": date(2021, 1, 5), "f1_ret_1b": 0.5},
        ]
        candidate = _sample(rows).copy()
        candidate.loc[1, "f1_ret_1b"] = 0.6
        difference = leakage.first_difference(_sample(rows), candidate, ["f1_ret_1b"])
        self.assertEqual(difference["key"], ["KBANK", "2021-01-05"])
        self.assertEqual(difference["column"], "f1_ret_1b")

    def test_a_missing_row_is_a_difference(self) -> None:
        rows = [
            {"symbol": "KBANK", "trade_date": date(2021, 1, 4), "f1_ret_1b": 0.5},
            {"symbol": "KBANK", "trade_date": date(2021, 1, 5), "f1_ret_1b": 0.5},
        ]
        difference = leakage.first_difference(
            _sample(rows), _sample(rows[:1]), ["f1_ret_1b"]
        )
        self.assertEqual(difference["column"], "__row__")


class TestGateVerdicts(unittest.TestCase):
    """The gates themselves: a moved value must fail, an equal one must not."""

    def setUp(self) -> None:
        self.baseline = {
            "KBANK": _sample(
                [
                    {
                        "symbol": "KBANK",
                        "trade_date": date(2021, 1, 4),
                        "feature_edge_ts": pd.Timestamp("2021-01-04 15:50", tz=universe.BANGKOK),
                        "L": Decimal("130.00"),
                        "DATA_INCOMPLETE": False,
                        "fallback_layer": 1,
                        "f1_ret_1b": 0.25,
                    }
                ]
            )
        }

    def _variant(self, **changes: object) -> dict[str, dict[str, pd.DataFrame]]:
        frame = self.baseline["KBANK"].copy()
        for column, value in changes.items():
            frame.loc[0, column] = value
        return {leakage.VARIANT_PERTURBED: {"KBANK": frame}}

    def test_an_unchanged_variant_passes(self) -> None:
        verdict = leakage.gate_invariance(baseline=self.baseline, variants=self._variant())
        self.assertEqual(verdict.status, STATUS_PASS)

    def test_a_moved_feature_fails_the_gate(self) -> None:
        verdict = leakage.gate_invariance(
            baseline=self.baseline, variants=self._variant(f1_ret_1b=0.26)
        )
        self.assertEqual(verdict.status, STATUS_FAIL)
        self.assertEqual(verdict.failed_checks[0].first_bad_key, ["KBANK", "2021-01-04"])

    def test_a_failed_rebuild_is_reported_not_raised(self) -> None:
        verdict = leakage.gate_invariance(
            baseline=self.baseline,
            variants={leakage.VARIANT_PERTURBED: {"KBANK": {"error_type": "ContractError"}}},
        )
        self.assertEqual(verdict.status, STATUS_FAIL)

    def test_the_one_way_variant_allows_a_refused_row_but_not_a_better_one(self) -> None:
        worse = self.baseline["KBANK"].copy()
        worse.loc[0, ["DATA_INCOMPLETE", "fallback_layer"]] = [True, 3]
        allowed = leakage.gate_invariance(
            baseline=self.baseline, variants={leakage.VARIANT_DELETED: {"KBANK": worse}}
        )
        self.assertEqual(allowed.status, STATUS_PASS)

        better = self.baseline["KBANK"].copy()
        better.loc[0, "fallback_layer"] = 0
        refused = leakage.gate_invariance(
            baseline=self.baseline, variants={leakage.VARIANT_DELETED: {"KBANK": better}}
        )
        self.assertEqual(refused.status, STATUS_FAIL)

    def test_fit_scope_needs_enough_rows_to_cut_three_blocks(self) -> None:
        """A sample too small for its fit blocks fails; it is not skipped."""
        verdict = leakage.gate_fit_scope(samples=self.baseline, block_size=60)
        self.assertEqual(verdict.status, STATUS_FAIL)
        self.assertEqual(verdict.failed_checks[0].name, "sample_is_large_enough::KBANK")
        self.assertEqual(verdict.coverage, "M5_SCOPE")

    def test_fit_scope_runs_its_own_control(self) -> None:
        """The gate proves its invariance is not vacuous, on any sample."""
        rows = [
            {
                "symbol": "KBANK",
                "trade_date": date(2021, 1, 4) + pd.Timedelta(days=index).to_pytimedelta(),
                "y": Decimal("0.25"),
                "P": Decimal("130.25"),
                "f1_ret_1b": float(index % 7) / 10.0,
                "f1_loc_day": float(index % 5) / 10.0,
            }
            for index in range(12)
        ]
        verdict = leakage.gate_fit_scope(samples={"KBANK": _sample(rows)}, block_size=4)
        self.assertEqual(verdict.status, STATUS_PASS)
        self.assertEqual(
            sorted(check.name.split("::")[0] for check in verdict.checks),
            [
                "fit_rows_within_scope",
                "no_state_across_blocks",
                "pca_is_restricted_to_one_config",
                "perturbation_inside_train_is_visible",
                "perturbation_outside_train",
            ],
        )

    def test_reproducibility_compares_the_recorded_digest(self) -> None:
        replays = {"sample_KBANK.parquet": {"sha256": "a" * 64}}
        self.assertEqual(
            leakage.gate_reproducibility(
                replays=replays, recorded={"sample_KBANK.parquet": "a" * 64}
            ).status,
            STATUS_PASS,
        )
        self.assertEqual(
            leakage.gate_reproducibility(
                replays=replays, recorded={"sample_KBANK.parquet": "b" * 64}
            ).status,
            STATUS_FAIL,
        )


class TestAuditAcceptance(unittest.TestCase):
    """``build`` then ``audit`` on the synthetic universe — the Phase 5 gate."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temporary = TemporaryDirectory()
        cls.repo = universe.build_repo(Path(cls._temporary.name))
        cls.build_dir = universe.run_build(cls.repo)
        cls.exit_code = universe.run_audit(cls.repo, cls.build_dir.name)
        cls.audit_dir = sorted(
            path
            for path in (cls.repo.root / "artifacts").iterdir()
            if path.name != cls.build_dir.name
        )[-1]
        cls.report = json.loads(
            (cls.audit_dir / "gate_report.json").read_text(encoding="utf-8")
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temporary.cleanup()

    def test_the_audit_passes_and_writes_its_evidence(self) -> None:
        self.assertEqual(self.exit_code, 0)
        self.assertEqual(self.report["verdict"], "PASS")
        for name in ("gate_report.json", "run_manifest.json"):
            with self.subTest(artifact=name):
                self.assertEqual(
                    writers.verify_artifact(self.audit_dir / name),
                    writers.read_sidecar(self.audit_dir / name),
                )

    def test_every_phase5_gate_passed_for_both_symbols(self) -> None:
        for gate_id in PHASE5_BLOCKING:
            with self.subTest(gate=gate_id):
                self.assertEqual(self.report["gates"][gate_id]["status"], STATUS_PASS)
        self.assertEqual(self.report["phase5_exit"]["status"], STATUS_PASS)
        self.assertEqual(self.report["symbols"], list(universe.SYMBOLS))

    def test_the_gates_that_have_no_subject_yet_say_so(self) -> None:
        for gate_id in ("T10-G4_TIME_SPLIT", "NC3_SHIFTED_TARGET", "NC4_DOMAIN_CONTROLS"):
            with self.subTest(gate=gate_id):
                gate = self.report["gates"][gate_id]
                self.assertEqual(gate["status"], STATUS_NOT_APPLICABLE)
                self.assertTrue(gate["deferred"])
        for gate_id in ("T10-G3_FIT_SCOPE", "T10-G5_TARGET_AND_FALLBACK"):
            with self.subTest(gate=gate_id):
                gate = self.report["gates"][gate_id]
                self.assertEqual(gate["status"], STATUS_PASS)
                self.assertEqual(gate["coverage"], "M5_SCOPE")
                self.assertTrue(gate["deferred"])

    def test_the_audit_opens_no_metric(self) -> None:
        self.assertFalse(self.report["metrics_opened"])
        manifest = json.loads((self.audit_dir / "run_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["stage"], "audit")
        self.assertEqual(manifest["parent_run_id"], self.build_dir.name)
        self.assertEqual(manifest["fits"]["status"], "NO_FIT")
        self.assertNotIn("metrics", manifest["rates"])
        # No prediction, score or metric artifact may exist in an audit run.
        self.assertEqual(
            sorted(path.name for path in self.audit_dir.iterdir()),
            [
                "gate_report.json",
                "gate_report.json.sha256",
                "run_manifest.json",
                "run_manifest.json.sha256",
            ],
        )

    def test_the_replay_reproduced_the_recorded_artifacts(self) -> None:
        gate = self.report["gates"]["T10-G6_REPRODUCIBILITY"]
        self.assertEqual(gate["status"], STATUS_PASS)
        recorded = json.loads(
            (self.build_dir / "run_manifest.json").read_text(encoding="utf-8")
        )["artifacts"]
        self.assertEqual(
            {check["name"].split("::", 1)[1] for check in gate["checks"]}, set(recorded)
        )

    def test_the_invariance_gate_ran_every_variant_on_every_day(self) -> None:
        gate = self.report["gates"]["T10-G2_INVARIANCE"]
        self.assertEqual(set(gate["evidence"]["variants"]), set(leakage.VARIANT_POLICY))
        for symbol in universe.SYMBOLS:
            self.assertGreater(gate["evidence"]["n_days"][symbol], 0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
