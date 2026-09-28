from __future__ import annotations

from datetime import datetime
import unittest
from zoneinfo import ZoneInfo

from src.live_fetcher.prediction_runner import run_prediction_batch
from src.live_fetcher.trading_calendar import load_calendar


THAI = ZoneInfo("Asia/Bangkok")


class MemoryPredictionStorage:
    def __init__(self) -> None:
        self.observations = {
            "ADVANC": {
                "symbol": "ADVANC",
                "price": 210.5,
                "observation_time": "2026-09-18T15:29:00+07:00",
                "source_data_time": "2026-09-18T15:29:00+07:00",
                "received_time": "2026-09-18T15:29:30+07:00",
                "response_hash": "a" * 64,
            },
            "KBANK": {
                "symbol": "KBANK",
                "price": 170.25,
                "observation_time": "2026-09-18T15:29:00+07:00",
                "source_data_time": "2026-09-18T15:29:00+07:00",
                "received_time": "2026-09-18T15:29:30+07:00",
                "response_hash": "b" * 64,
            },
        }
        self.predictions: list[dict] = []
        self.audits: list[dict] = []

    def latest_observation(self, symbol: str, *, cutoff_at=None, received_before=None):
        row = self.observations.get(symbol)
        if row and cutoff_at and (datetime.fromisoformat(row["observation_time"]).timestamp() + 60
                                  > datetime.fromisoformat(cutoff_at).timestamp()):
            return None
        if row and cutoff_at and datetime.fromisoformat(row["source_data_time"]) > datetime.fromisoformat(cutoff_at):
            return None
        if row and received_before and datetime.fromisoformat(row["received_time"]) > datetime.fromisoformat(received_before):
            return None
        return row

    def latest_prediction(self, symbol: str, task: str, horizon: str, *, issued_before=None):
        rows = [
            row for row in self.predictions
            if row["symbol"] == symbol and row["task"] == task and row["prediction_horizon"] == horizon
            and (not issued_before or datetime.fromisoformat(row["issued_at"]) < datetime.fromisoformat(issued_before))
        ]
        return rows[-1] if rows else None

    def insert_prediction(self, row):
        self.predictions.append(dict(row))

    def insert_prediction_audit(self, row):
        self.audits.append(dict(row))

    def prediction_rows(self, *, target_trade_date=None, limit=120, include_audit=False):
        return [
            {**row, "prediction_audit": next(
                (audit for audit in self.audits if audit["prediction_id"] == row["prediction_id"]),
                None,
            ) if include_audit else None}
            for row in self.predictions
            if target_trade_date is None or row["target_trade_date"] == target_trade_date
        ][:limit]


class PredictionRunnerTests(unittest.TestCase):
    def test_closed_market_dry_run_builds_both_horizons_and_twelve_slots(self) -> None:
        storage = MemoryPredictionStorage()
        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
            origin_trade_date=None,
            calendar=load_calendar(),
            dry_run=True,
        )
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["expected_slots"], 12)
        self.assertEqual(result["rows_created"], 12)
        self.assertEqual(result["status_counts"], {"PREDICTED_DEGRADED": 12})
        self.assertEqual({row["prediction_horizon"] for row in result["predictions"]}, {"intraday", "next_day"})
        self.assertEqual({row["target_trade_date"] for row in result["predictions"]}, {"2026-09-28", "2026-09-29"})
        self.assertEqual(storage.predictions, [])

    def test_friday_next_day_slot_targets_monday(self) -> None:
        storage = MemoryPredictionStorage()
        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 25, 15, 56, tzinfo=THAI),
            origin_trade_date=None,
            calendar=load_calendar(),
            dry_run=True,
        )
        next_day = [row for row in result["predictions"] if row["prediction_horizon"] == "next_day"]
        self.assertEqual({row["target_trade_date"] for row in next_day}, {"2026-09-28"})
        self.assertTrue(all(row["deadline_at"] == "2026-09-28T09:30:00+07:00" for row in next_day))

    def test_real_run_persists_prediction_then_audit(self) -> None:
        storage = MemoryPredictionStorage()
        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
            calendar=load_calendar(),
            dry_run=False,
        )
        self.assertEqual(result["rows_created"], 12)
        self.assertEqual(len(storage.predictions), 12)
        self.assertEqual(len(storage.audits), 12)
        self.assertEqual(
            {row["prediction_id"] for row in storage.predictions},
            {row["prediction_id"] for row in storage.audits},
        )

    def test_retry_does_not_duplicate_and_recovers_missing_audit(self) -> None:
        storage = MemoryPredictionStorage()
        options = dict(now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
                       calendar=load_calendar(), horizons=("next_day",), tasks=("task1",))
        first = run_prediction_batch(storage, **options)
        self.assertEqual(first["rows_created"], 2)
        storage.audits.pop()
        second = run_prediction_batch(storage, **options)
        self.assertEqual(second["rows_created"], 0)
        self.assertEqual(second["slots_already_present"], 2)
        self.assertEqual(len(storage.predictions), 2)
        self.assertEqual(len(storage.audits), 2)
        self.assertIn("audit_recovered_after_partial_write", storage.audits[-1]["fallback_reason"])

    def test_configured_provider_is_called_for_a_single_task_horizon(self) -> None:
        storage = MemoryPredictionStorage()
        calls = []

        def provider(context):
            calls.append((context.task, context.horizon, context.symbol))
            if context.task == "task3":
                return {"symbol": context.symbol, "predicted_close": context.latest_price}
            if context.task == "task1":
                return {"symbol": context.symbol, "predicted_label": "Odd", "probability_odd": 0.8}
            return {"symbol": context.symbol, "label": "Up", "probability_up": 0.8}

        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
            calendar=load_calendar(),
            providers={("task1", "intraday"): provider},
            dry_run=True,
        )
        self.assertEqual(len(calls), 2)
        intraday_task1 = [
            row for row in result["predictions"]
            if row["task"] == "task1" and row["prediction_horizon"] == "intraday"
        ]
        self.assertEqual({row["status"] for row in intraday_task1}, {"PREDICTED"})


if __name__ == "__main__":
    unittest.main()
