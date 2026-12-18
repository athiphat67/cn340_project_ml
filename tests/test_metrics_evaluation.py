from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import unittest

from src.live_fetcher.dashboard.evaluation import _oosr2, evaluate
from src.live_fetcher.prediction.prediction_schedule import slot_for
from src.live_fetcher.prediction.trading_calendar import SetTradingCalendar, load_calendar


DAY = date(2026, 10, 15)
CALENDAR = load_calendar()


def prediction(task="task2", value="Up", *, origin=DAY, horizon="intraday", source="settrade_web",
               symbol="ADVANC", model="model-v1", method="peer_model", execution="LIVE", quality="healthy",
               created_at=None, revision_no=1, prediction_id=None, **changes):
    slot = slot_for(source=source, task=task, horizon=horizon, symbol=symbol,
                    origin=origin, calendar=CALENDAR)
    issued = slot.scheduled_at + timedelta(seconds=1)
    created = issued + timedelta(seconds=1)
    row = {
        "prediction_id": prediction_id or f"{task}-{origin}-{horizon}", "symbol": symbol, "task": task,
        "source": source, "origin_trade_date": origin.isoformat(),
        "target_trade_date": slot.target_trade_date.isoformat(), "prediction_horizon": horizon,
        "deadline_at": slot.deadline_at.isoformat(), "feature_cutoff_at": slot.feature_cutoff_at.isoformat(),
        "issued_at": issued.isoformat(),
        "created_at": created_at or created.isoformat(), "revision_no": revision_no, "model_version": model,
        "prediction_source": method, "status": "PREDICTED", "input_quality": quality,
        "input_quality_details": {"execution_mode": execution},
        "prediction_label": value if task == "task2" else None,
        "prediction_value": value if task == "task3" else None,
        "prediction_audit": {"quality_status": "PASS", "fallback_used": False, "deadline_met": True},
    }
    row.update(changes)
    return row


def outcome(day=DAY, *, symbol="ADVANC", close="10.10", previous="10.00"):
    return {"symbol": symbol, "trade_date": day.isoformat(), "close": close,
            "previous_close": previous, "source": "set_web_daily"}


def run(rows, outcomes, **params):
    return evaluate(rows, outcomes, start=None, end=date(2026, 10, 20),
                    query={key: [str(value).lower() if isinstance(value, bool) else str(value)]
                           for key, value in params.items()}, calendar=CALENDAR,
                    as_of=date(2026, 10, 20))


class MetricsEvaluationTests(unittest.TestCase):
    def test_deadline_is_exclusive_and_both_timestamps_must_precede_it(self):
        first = prediction()
        exact_issue = {**first, "prediction_id": "exact-issue", "issued_at": first["deadline_at"]}
        exact_create = {**first, "prediction_id": "exact-create", "created_at": first["deadline_at"]}
        for row in (exact_issue, exact_create):
            result = run([row], [outcome()])
            self.assertEqual(result["matched_slots"], 0)
        forward = run([first], [outcome()])
        later = prediction(created_at="2026-10-16T15:50:00+07:00", revision_no=2,
                           prediction_id="later-revision")
        reverse = run([later, first], [outcome()])
        self.assertEqual(forward["matched_slots"], 1)
        self.assertEqual(forward["groups"], reverse["groups"])

    def test_feature_cutoff_is_required_bounded_and_may_be_earlier(self):
        first = prediction()
        valid_earlier = {**first, "feature_cutoff_at": "2026-10-15T15:40:00+07:00"}
        self.assertEqual(run([valid_earlier], [outcome()])["matched_slots"], 1)
        for invalid in (
            {**first, "feature_cutoff_at": None},
            {**first, "feature_cutoff_at": "2026-10-15T15:45:00"},
            {**first, "feature_cutoff_at": "2026-10-15T15:50:01+07:00"},
        ):
            with self.subTest(cutoff=invalid["feature_cutoff_at"]):
                self.assertEqual(run([invalid], [outcome()])["matched_slots"], 0)

    def test_backdated_issue_correction_uses_earliest_record_creation(self):
        original = prediction(value="Not Up")
        correction = prediction(value="Up", created_at="2026-10-16T15:50:00+07:00", revision_no=2,
                                prediction_id="later-correction")
        correction["issued_at"] = "2026-10-16T15:46:01+07:00"
        self.assertEqual(run([original, correction], [outcome()])["groups"][0]["accuracy"], 0.0)

    def test_retrospective_rows_cannot_poison_original_even_if_issuance_is_backdated(self):
        original = prediction()
        baseline = run([original], [outcome()])
        for correction in (
            {**original, "prediction_id": "late", "created_at": "2026-10-16T16:00:00+07:00",
             "issued_at": "2026-10-16T15:46:01+07:00", "model_version": "other", "status": "BLOCKED",
             "deadline_at": "contradictory"},
            {**original, "prediction_id": "late-1", "created_at": "2026-10-16T17:00:00+07:00",
             "issued_at": "bad", "prediction_audit": None},
        ):
            result = run([original, correction], [outcome()])
            self.assertEqual(result["matched_slots"], baseline["matched_slots"])
            self.assertEqual(result["groups"], baseline["groups"])

    def test_outputless_blocked_attempt_is_skipped_and_unknown_original_blocks_slot(self):
        blocked = prediction(status="BLOCKED", prediction_label=None)
        valid = prediction()
        self.assertEqual(run([blocked, valid], [outcome()])["matched_slots"], 1)
        output_blocked = prediction(status="BLOCKED")
        later = prediction(created_at="2026-10-16T15:50:00+07:00", revision_no=2,
                           prediction_id="later-output")
        self.assertEqual(run([output_blocked, later], [outcome()])["matched_slots"], 0)
        unknown = {**valid, "created_at": None}
        self.assertEqual(run([unknown, valid], [outcome()])["matched_slots"], 0)

    def test_wrong_origin_target_mode_audit_and_recovered_audit_are_excluded(self):
        holiday = date(2026, 10, 15)
        calendar = SetTradingCalendar("SET", "Asia/Bangkok", "test", {
            **CALENDAR.holidays_by_year, 2026: frozenset({holiday}),
        })
        weekend = prediction(origin=date(2026, 10, 17))
        wrong_target = {**prediction(), "target_trade_date": "2026-10-14"}
        cases = [
            prediction(execution="REPLAY"),
            prediction(input_quality_details={}),
            prediction(prediction_audit={"quality_status": "PASS", "fallback_used": False,
                                         "deadline_met": True, "fallback_reason": "audit_recovered_after_partial_write"}),
            prediction(source="mt5_manual"),
            weekend,
            wrong_target,
        ]
        for row in cases:
            with self.subTest(row=row):
                self.assertEqual(run([row], [outcome()])["matched_slots"], 0)
        wrong_first = {**prediction(), "target_trade_date": "2026-10-14", "prediction_id": "wrong-first"}
        later_good = prediction(created_at="2026-10-16T15:50:00+07:00", revision_no=2,
                                prediction_id="later-good")
        self.assertEqual(run([wrong_first, later_good], [outcome()])["matched_slots"], 0)
        holiday_row = prediction(origin=holiday)
        self.assertEqual(evaluate([holiday_row], [outcome()], start=None, end=date(2026, 10, 18),
                                  query={}, calendar=calendar)["matched_slots"], 0)

    def test_all_four_fallback_and_degraded_switch_cells_are_independent(self):
        rows = [
            prediction(origin=date(2026, 10, 19)),
            prediction(origin=date(2026, 10, 15), status="PREDICTED_DEGRADED", quality="degraded",
                       prediction_audit={"quality_status": "DEGRADED", "fallback_used": False, "deadline_met": True}),
            prediction(origin=date(2026, 10, 14), quality="healthy", method="fallback", status="PREDICTED_DEGRADED",
                       fallback_reason="provider_timeout",
                       prediction_audit={"quality_status": "DEGRADED", "fallback_used": True, "deadline_met": True}),
            prediction(origin=date(2026, 10, 12), quality="degraded", method="fallback", status="PREDICTED_DEGRADED",
                       fallback_reason="provider_timeout",
                       prediction_audit={"quality_status": "DEGRADED", "fallback_used": True, "deadline_met": True}),
        ]
        actuals = [outcome(day=date.fromisoformat(row["target_trade_date"])) for row in rows]
        default = run(rows, actuals)
        self.assertEqual(default["matched_slots"], 1)
        self.assertEqual(default["scored_counts"], {"peer_healthy": 1, "peer_degraded": 0,
                                              "fallback_healthy": 0, "fallback_degraded": 0, "baseline": 0})
        fallback_only = run(rows, actuals, include_fallback=True)
        self.assertEqual(fallback_only["matched_slots"], 2)
        self.assertEqual(fallback_only["population_label"], "ML + operational fallback")
        degraded_only = run(rows, actuals, include_degraded=True)
        self.assertEqual(degraded_only["matched_slots"], 2)
        self.assertEqual(degraded_only["scored_counts"]["peer_degraded"], 1)
        all_enabled = run(rows, actuals, include_fallback=True, include_degraded=True)
        self.assertEqual(all_enabled["matched_slots"], 4)
        self.assertEqual(all_enabled["scored_counts"], {"peer_healthy": 1, "peer_degraded": 1,
                                                  "fallback_healthy": 1, "fallback_degraded": 1, "baseline": 0})
        self.assertEqual(all_enabled["diagnostic_cells"], all_enabled["scored_counts"])
        self.assertEqual(all_enabled["diagnostic_marginals"], {
            "fallback": 2, "degraded": 2, "fallback_and_degraded_overlap": 1,
        })

    def test_task_targets_use_direction_prior_close_and_target_date(self):
        decimal_task = prediction(value="Up")
        off_grid = outcome(close="10.11")
        self.assertEqual(run([decimal_task], [off_grid])["groups"][0]["accuracy"], 1.0)
        task2 = prediction(task="task2", value="Not Up")
        self.assertEqual(run([task2], [outcome(close="10.00", previous="10.00")])["groups"][0]["accuracy"], 1.0)
        self.assertEqual(run([task2], [outcome(previous=None)])["matched_slots"], 0)
        next_origin = date(2026, 10, 15)
        task3 = prediction(task="task3", value="10.0", origin=next_origin, horizon="next_day")
        target = date.fromisoformat(task3["target_trade_date"])
        self.assertEqual(run([task3], [outcome(target, close="10.0")])["matched_slots"], 1)
        self.assertEqual(run([task3], [outcome(next_origin, close="10.0")])["matched_slots"], 0)
        pending = evaluate([prediction()], [outcome()], start=None, end=DAY, query={},
                           calendar=CALENDAR, as_of=DAY)
        self.assertEqual(pending["closed_recorded_slots"], 0)
        self.assertEqual(pending["matched_slots"], 0)

    def test_filters_are_applied_after_canonicalization_and_scope_controls_baselines(self):
        earlier = prediction(value="Not Up", model="model-old")
        later = prediction(value="Up", model="model-new", created_at="2026-10-16T15:50:00+07:00",
                           revision_no=2, prediction_id="later-new-model")
        self.assertEqual(run([earlier, later], [outcome()], model="model-new")["matched_slots"], 0)
        baseline = prediction(method="baseline", model="previous-close")
        self.assertEqual(run([baseline], [outcome()])["matched_slots"], 0)
        system = run([baseline], [outcome()], scope="system")
        self.assertEqual(system["matched_slots"], 1)
        self.assertIn("system baselines", system["population_label"])

    def test_degraded_system_baseline_obeys_degraded_switch_and_bad_revision_is_unknown(self):
        baseline = prediction(method="baseline", model="previous-close", status="PREDICTED_DEGRADED",
                              quality="degraded",
                              prediction_audit={"quality_status": "DEGRADED", "fallback_used": False, "deadline_met": True})
        self.assertEqual(run([baseline], [outcome()], scope="system")["matched_slots"], 0)
        self.assertEqual(run([baseline], [outcome()], scope="system", include_degraded=True)["matched_slots"], 1)
        for malformed in (prediction(revision_no=1.5), prediction(revision_no=-1)):
            self.assertEqual(run([malformed], [outcome()])["matched_slots"], 0)

    def test_closed_ledger_and_exclusions_reconcile_with_selected_dimensions(self):
        valid = prediction()
        unknown_other_symbol = prediction(symbol="KBANK", input_quality_details={})
        advanc_outcome = outcome()
        kbank_outcome = outcome(symbol="KBANK")
        selected = run([valid, unknown_other_symbol], [advanc_outcome, kbank_outcome], symbol="ADVANC")
        self.assertEqual(selected["matched_slots"], 1)
        self.assertEqual(selected["closed_recorded_slots"], 1)
        self.assertEqual(selected["excluded"]["quality_or_provenance"], 0)
        self.assertEqual(selected["matched_slots"] + sum(selected["excluded"].values()),
                         selected["closed_recorded_slots"])
        self.assertEqual(len(selected["canonical_slots"]), selected["closed_recorded_slots"])

        late = {**valid, "created_at": "2026-10-16T16:00:00+07:00", "issued_at": "invalid"}
        late_only = run([late], [advanc_outcome])
        self.assertEqual(late_only["closed_recorded_slots"], 1)
        self.assertEqual(late_only["excluded"]["no_on_time_output"], 1)
        self.assertEqual(len(late_only["canonical_slots"]), 1)

    def test_extreme_finite_regression_values_never_emit_nonfinite_metrics(self):
        row = prediction(task="task3", value="1e400")
        result = run([row], [outcome(close="1")])
        self.assertEqual(result["matched_slots"], 0)

    def test_classification_metrics_have_hand_computed_support_nulls_and_prefix_series(self):
        days = [date(2026, 10, 9), date(2026, 10, 12), date(2026, 10, 14), date(2026, 10, 15)]
        rows, actuals = [], []
        for index, origin in enumerate(days):
            actual_label = "Up" if index < 3 else "Not Up"
            row = prediction(value="Up", origin=origin)
            rows.append(row)
            actuals.append(outcome(date.fromisoformat(row["target_trade_date"]),
                                   close="10.10" if actual_label == "Up" else "10.00"))
        result = run(rows, actuals)
        group = result["groups"][0]
        self.assertEqual(group["accuracy"], 0.75)
        self.assertEqual(group["balanced_accuracy"], 0.5)
        self.assertEqual(group["recall_by_class"], {"Not Up": 0.0, "Up": 1.0})
        self.assertEqual(group["f1_by_class"], {"Not Up": 0.0, "Up": 6 / 7})
        self.assertEqual(group["f1_positive"], 6 / 7)
        self.assertEqual(group["f1_macro"], 3 / 7)
        self.assertEqual(group["series"][-1]["n"], group["n"])
        self.assertEqual([point["n"] for point in group["series"]], [1, 2, 3, 4])
        self.assertEqual(len(group["scored_samples"]), group["n"])

        one_class = run([prediction(value="Up")], [outcome()])["groups"][0]
        self.assertIsNone(one_class["balanced_accuracy"])
        self.assertIsNone(one_class["f1_by_class"]["Not Up"])
        self.assertIsNone(one_class["f1_macro"])
        self.assertEqual(one_class["support_by_class"], {"Not Up": 0, "Up": 1})
        self.assertIsNone(_oosr2(Decimal(4), None)[0])
        self.assertEqual(_oosr2(Decimal(4), None)[1], "matching_b0_anchor_unavailable")
        self.assertEqual(_oosr2(Decimal(4), Decimal(8)), (0.5, None))
        self.assertEqual(_oosr2(Decimal(12), Decimal(8)), (-0.5, None))
        self.assertIsNone(_oosr2(Decimal(4), Decimal(0))[0])

    def test_regression_prefix_rmse_is_sample_weighted_and_pairwise_comparisons_match_dates(self):
        first, second = date(2026, 10, 14), date(2026, 10, 15)
        rows, actuals = [], []
        for origin, predicted, actual in ((first, "11", "10"), (second, "13", "10")):
            row = prediction(task="task3", value=predicted, origin=origin)
            rows.append(row)
            actuals.append(outcome(date.fromisoformat(row["target_trade_date"]), close=actual))
        result = run(rows, actuals)
        group = result["groups"][0]
        self.assertEqual(group["mae"], 2.0)
        self.assertAlmostEqual(group["rmse"], 5 ** 0.5)
        self.assertEqual(group["series"][-1]["rmse"], group["rmse"])
        self.assertEqual(group["oosr2_reason"], "matching_b0_anchor_unavailable")
        self.assertEqual(group["error_histogram"]["bins"][-1]["count"], 1)

        left = prediction(origin=first, model="A", source="feed-a")
        left_extra = prediction(origin=second, model="A", source="feed-a",
                                prediction_id="left-extra")
        right = prediction(origin=first, model="B", source="feed-b")
        right_extra = prediction(origin=date(2026, 10, 12), model="B", source="feed-b",
                                 prediction_id="right-extra")
        isolated = prediction(origin=date(2026, 10, 9), model="C", source="feed-c",
                              prediction_id="isolated")
        comparison_actuals_by_day = {
            row["target_trade_date"]: outcome(date.fromisoformat(row["target_trade_date"]))
            for row in (left, left_extra, right, right_extra, isolated)
        }
        comparison_actuals = list(comparison_actuals_by_day.values())
        compared = run([left, left_extra, right, right_extra, isolated], comparison_actuals)
        common = [item for item in compared["comparisons"] if item["matched_n"]]
        self.assertTrue(common)
        self.assertEqual(common[0]["matched_n"], 1)
        self.assertEqual(common[0]["target_dates"], [left["target_trade_date"]])
        self.assertTrue(any(item["status"] == "no_common_targets" for item in compared["comparisons"]))
        self.assertEqual(sum(group["n"] for group in compared["groups"]), compared["matched_slots"])

    def test_unresolved_identity_diagnostics_are_outside_slot_denominator(self):
        unresolved = {**prediction(), "origin_trade_date": "bad"}
        result = run([unresolved, prediction()], [outcome()])
        self.assertEqual(result["unresolved_record_count"], 1)
        self.assertFalse(result["coverage_identity_complete"])
        self.assertEqual(result["closed_recorded_slots"], 1)
        self.assertEqual(len(result["canonical_slots"]), 1)

    def test_retired_task1_rows_are_excluded_from_active_evaluation(self):
        retired = {**prediction(), "task": "task1", "prediction_label": "Odd"}
        result = run([retired, prediction()], [outcome()])
        self.assertEqual(result["matched_slots"], 1)
        self.assertEqual({group["task"] for group in result["groups"]}, {"task2"})


if __name__ == "__main__":
    unittest.main()
