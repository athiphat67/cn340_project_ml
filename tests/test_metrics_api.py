from __future__ import annotations

from datetime import date
import unittest

from api.metrics import read_metrics
from src.live_fetcher.market_data.supabase_storage import StorageError


def prediction(task, value, *, revision=1, model="model-v1", source="settrade_web", target="2026-10-16", origin="2026-10-15"):
    return {
        "prediction_id": f"{task}-{revision}", "symbol": "ADVANC", "task": task,
        "source": source, "origin_trade_date": origin, "target_trade_date": target, "prediction_horizon": "intraday",
        "revision_no": revision, "issued_at": f"2026-10-16T10:0{revision}:00+07:00",
        "model_version": model, "prediction_source": "peer_model", "status": "PREDICTED",
        "input_quality": "healthy", "input_quality_details": {"execution_mode": "LIVE"},
        "prediction_label": value if task in {"task1", "task2"} else None,
        "prediction_value": value if task == "task3" else None,
        "prediction_audit": {"quality_status": "PASS", "fallback_used": False, "deadline_met": True},
    }


class Storage:
    def __init__(self, outcomes=None, predictions=None):
        self.outcomes = outcomes if outcomes is not None else []
        self.predictions = predictions if predictions is not None else []

    def outcome_rows(self, symbol, *, limit, source):
        return [row for row in self.outcomes if row["symbol"] == symbol and row["source"] == source]

    def prediction_rows(self, **kwargs):
        self.query = kwargs
        return self.predictions


class MetricsApiTests(unittest.TestCase):
    def setUp(self):
        self.outcomes = [{
            "symbol": "ADVANC", "trade_date": "2026-10-16", "close": "10.10",
            "previous_close": "10.00", "source": "set_web_daily",
        }]
        self.predictions = [prediction("task1", "Odd"), prediction("task2", "Up"), prediction("task3", 9.5)]

    def test_metrics_match_verified_outcomes_and_report_task_specific_metrics(self):
        storage = Storage(self.outcomes, self.predictions)
        status, payload = read_metrics(storage, {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "available")
        self.assertEqual(payload["matched_slots"], 3)
        self.assertEqual(storage.query["target_from"], "2026-09-18")
        by_task = {row["task"]: row for row in payload["groups"]}
        self.assertEqual(by_task["task1"]["accuracy"], 1.0)
        self.assertEqual(by_task["task2"]["accuracy"], 1.0)
        self.assertIsNone(by_task["task1"]["f1_macro"])
        self.assertEqual(by_task["task1"]["f1_by_class"], {"Even": None, "Odd": 1.0})
        self.assertEqual(by_task["task1"]["support_by_class"], {"Even": 0, "Odd": 1})
        self.assertEqual(by_task["task1"]["confusion_matrix"], {
            "labels": ["Even", "Odd"], "rows_are": "actual", "columns_are": "predicted", "values": [[0, 0], [0, 1]],
        })
        self.assertAlmostEqual(by_task["task3"]["mae"], 0.6)
        self.assertAlmostEqual(by_task["task3"]["rmse"], 0.6)
        self.assertEqual(by_task["task3"]["actual_source"], "set_web_daily")
        self.assertEqual(by_task["task3"]["input_source"], "settrade_web")
        self.assertEqual(by_task["task3"]["prediction_method"], "peer_model")

    def test_only_latest_eligible_revision_counts_once(self):
        old = prediction("task1", "Even", revision=1)
        latest = prediction("task1", "Odd", revision=2)
        status, payload = read_metrics(Storage(self.outcomes, [old, latest]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["matched_slots"], 1)
        self.assertEqual(payload["groups"][0]["accuracy"], 1.0)

    def test_ineligible_latest_revision_does_not_fall_back_to_old_score(self):
        old = prediction("task1", "Odd", revision=1)
        latest = prediction("task1", "Odd", revision=2)
        latest["status"] = "PREDICTED_DEGRADED"
        status, payload = read_metrics(Storage(self.outcomes, [old, latest]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["groups"], [])

    def test_origin_date_is_part_of_prediction_revision_identity(self):
        first = prediction("task1", "Odd", origin="2026-10-14")
        second = prediction("task1", "Odd", origin="2026-10-15")
        status, payload = read_metrics(Storage(self.outcomes, [first, second]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["matched_slots"], 2)

    def test_corrupt_nonpositive_actual_prices_are_not_scored(self):
        outcomes = [{**self.outcomes[0], "close": "0", "previous_close": "10"}]
        status, payload = read_metrics(Storage(outcomes, [prediction("task2", "Not Up")]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        outcomes[0]["close"] = "10"
        outcomes[0]["previous_close"] = "0"
        status, payload = read_metrics(Storage(outcomes, [prediction("task2", "Up")]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(payload["matched_slots"], 0)

    def test_missing_actuals_and_ineligible_predictions_stay_unavailable(self):
        blocked = prediction("task1", "Odd")
        blocked["status"] = "BLOCKED"
        status, payload = read_metrics(Storage(self.outcomes, [blocked]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["reason"], "no_matched_eligible_predictions")
        status, payload = read_metrics(Storage([], self.predictions), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(payload["reason"], "verified_set_closes_unavailable")

    def test_storage_failure_and_invalid_window_are_explicit(self):
        class Broken(Storage):
            def outcome_rows(self, *_args, **_kwargs):
                raise StorageError("private details")

        status, payload = read_metrics(Broken(), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 503)
        self.assertEqual(payload["reason"], "database_unavailable")
        self.assertNotIn("private details", str(payload))
        status, payload = read_metrics(Storage(), {"days": ["31"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 400)
        self.assertEqual(payload["status"], "error")


if __name__ == "__main__":
    unittest.main()
