from __future__ import annotations

from datetime import UTC, datetime
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.live_fetcher.prediction.prediction_runner import (
    PredictionRunError,
    observe_prediction_slots,
    real_model_accuracy_eligible,
    run_prediction_batch,
)
from src.live_fetcher.prediction.prediction_schedule import due_selection, due_jobs
from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher.manual.mt5_import import MT5_SOURCE
from src.live_fetcher.prediction.model_adapters import (
    ModelProviderInitializationError,
    build_default_providers_safely,
)
from src.live_fetcher.prediction.trading_calendar import load_calendar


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

    def latest_observation(self, symbol: str, *, cutoff_at=None, received_before=None, source="oanor_set"):
        row = self.observations.get(symbol)
        if row and cutoff_at and (datetime.fromisoformat(row["observation_time"]).timestamp() + 60
                                  > datetime.fromisoformat(cutoff_at).timestamp()):
            return None
        if row and cutoff_at and datetime.fromisoformat(row["source_data_time"]) > datetime.fromisoformat(cutoff_at):
            return None
        if row and received_before and datetime.fromisoformat(row["received_time"]) > datetime.fromisoformat(received_before):
            return None
        return row

    def latest_manual_mt5_bar(self, *_args, **_kwargs):
        return None

    def latest_prediction(self, symbol: str, task: str, horizon: str, *, issued_before=None):
        rows = [
            row for row in self.predictions
            if row["symbol"] == symbol and row["task"] == task and row["prediction_horizon"] == horizon
            and (not issued_before or datetime.fromisoformat(row["issued_at"]) < datetime.fromisoformat(issued_before))
        ]
        return rows[-1] if rows else None

    def insert_prediction(self, row):
        self.predictions.append(dict(row))

    def insert_prediction_audit(self, row, *, task):
        self.audits.append(dict(row))

    def prediction_rows(self, *, target_trade_date=None, origin_trade_date=None, source=None, limit=120, include_audit=False):
        return [
            {**row, "prediction_audit": next(
                (audit for audit in self.audits if audit["prediction_id"] == row["prediction_id"]),
                None,
            ) if include_audit else None}
            for row in self.predictions
            if target_trade_date is None or row["target_trade_date"] == target_trade_date
            if source is None or row.get("source", "oanor_set") == source
            if origin_trade_date is None or row.get("origin_trade_date") in {None, origin_trade_date}
        ][:limit]


class PredictionRunnerTests(unittest.TestCase):
    def test_retired_task1_cannot_be_requested(self) -> None:
        with self.assertRaisesRegex(PredictionRunError, "unsupported prediction task selection"):
            run_prediction_batch(
                MemoryPredictionStorage(), now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
                calendar=load_calendar(), horizons=("next_day",), tasks=("task1",),
            )

    def test_schedule_boundaries_use_bangkok_policy(self) -> None:
        def when(hour: int, minute: int, second: int = 0) -> datetime:
            return datetime(2026, 9, 28, hour, minute, second, tzinfo=THAI)

        self.assertEqual(due_selection(when(15, 45, 59)), ((), ()))
        self.assertEqual(due_selection(when(15, 46)), ((), ()))
        self.assertEqual(due_selection(when(15, 55)), (("intraday",), ("task2",)))
        self.assertEqual(due_selection(when(15, 59)), (("intraday",), ("task2", "task3")))
        self.assertEqual(due_selection(when(16, 0)), ((), ()))
        self.assertEqual(due_selection(when(17, 0)), (("next_day",), ("task2", "task3")))
        self.assertEqual(due_jobs(when(15, 45, 59)), ())
        self.assertEqual(
            due_jobs(when(15, 46)),
            (),
        )
        self.assertEqual(due_jobs(when(16, 0)), ())
        self.assertEqual(
            due_jobs(when(17, 0)),
            (("next-day", ("next_day",), ("task2", "task3")),),
        )
        self.assertEqual(
            due_jobs(when(15, 59)),
            (("intraday-task2", ("intraday",), ("task2",)),
             ("intraday-task3", ("intraday",), ("task3",))),
        )

    def test_closed_market_dry_run_builds_both_horizons_and_eight_slots(self) -> None:
        storage = MemoryPredictionStorage()
        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
            origin_trade_date=None,
            calendar=load_calendar(),
            dry_run=True,
        )
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["expected_slots"], 8)
        self.assertEqual(result["rows_created"], 8)
        self.assertEqual(result["status_counts"], {"BLOCKED": 8})
        self.assertEqual(result["execution_mode"], "REPLAY")
        self.assertEqual({row["input_quality_details"]["execution_mode"] for row in result["predictions"]}, {"REPLAY"})
        self.assertTrue(all(row["input_quality_details"]["run_id"] == result["run_id"]
                            for row in result["predictions"]))
        self.assertTrue(all(item["execution_mode"] == "REPLAY" and item["run_id"] == result["run_id"]
                            for item in result["slot_manifest"]))
        self.assertEqual({row["prediction_horizon"] for row in result["predictions"]}, {"intraday", "next_day"})
        self.assertEqual({row["target_trade_date"] for row in result["predictions"]}, {"2026-09-28", "2026-09-29"})
        self.assertEqual(storage.predictions, [])
        self.assertTrue(all(row["prediction_source"] == "fallback" for row in result["predictions"]))
        self.assertTrue(all(row["prediction_value"] is None for row in result["predictions"]))
        self.assertTrue(all("input_quality" in row for row in result["predictions"]))
        task3_next = next(row for row in result["predictions"] if row["task"] == "task3" and row["prediction_horizon"] == "next_day")
        # A configured cutoff is an upper bound; a 15:56 run cannot claim
        # feature data through 15:59, so the effective cutoff is clamped to now.
        self.assertEqual(task3_next["feature_cutoff_at"], "2026-09-28T15:56:00+07:00")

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

    def test_manifest_reconciles_all_eight_target_date_slots_including_null_blocked_rows(self) -> None:
        storage = MemoryPredictionStorage()
        run_prediction_batch(
            storage,
            now=datetime(2026, 9, 25, 17, 5, tzinfo=THAI),
            calendar=load_calendar(), horizons=("next_day",),
        )
        monday = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 59, tzinfo=THAI),
            calendar=load_calendar(), horizons=("intraday",),
        )
        manifest = next(
            item for item in monday["slot_manifest"]
            if item["target_trade_date"] == "2026-09-28"
        )
        self.assertEqual(manifest["expected_slots"], 8)
        self.assertEqual(manifest["state_counts"], {"PRESENT": 8})
        self.assertEqual(len({
            (item["source"], item["task"], item["prediction_horizon"], item["symbol"],
             item["origin_trade_date"])
            for item in manifest["slots"]
        }), 8)
        self.assertTrue(all(
            row["status"] == "BLOCKED" and row["prediction_value"] is None
            for row in storage.predictions
        ))

    def test_manifest_is_pending_then_missed_without_placeholder_rows(self) -> None:
        storage = MemoryPredictionStorage()
        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 45, 59, tzinfo=THAI),
            calendar=load_calendar(), horizons=("intraday",), tasks=("task2",),
            dry_run=True,
        )
        manifest = next(
            item for item in result["slot_manifest"]
            if item["target_trade_date"] == "2026-09-28"
        )
        self.assertEqual(manifest["expected_slots"], 8)
        self.assertEqual(manifest["state_counts"], {
            "SIMULATED": 2, "PENDING": 2, "MISSED": 4,
        })
        self.assertEqual(storage.predictions, [])
        self.assertTrue(all(item["observation_only"] for item in result["slot_manifest"]))

    def test_read_only_manifest_uses_bangkok_calendar_date_at_utc_rollover(self) -> None:
        result = observe_prediction_slots(
            MemoryPredictionStorage(),
            now=datetime(2026, 9, 28, 17, 30, tzinfo=UTC),
            calendar=load_calendar(),
        )

        self.assertEqual(result["slot_manifest_observed_at"], "2026-09-29T00:30:00+07:00")
        self.assertIn("2026-09-29", {item["target_trade_date"] for item in result["slot_manifest"]})
        today = next(item for item in result["slot_manifest"] if item["target_trade_date"] == "2026-09-29")
        self.assertTrue(any(slot["origin_trade_date"] == "2026-09-29" for slot in today["slots"]))

    def test_manual_recovery_manifest_never_marks_absence_missed(self) -> None:
        result = observe_prediction_slots(
            MemoryPredictionStorage(),
            now=datetime(2026, 9, 28, 17, 1, tzinfo=THAI),
            calendar=load_calendar(),
            input_source=MT5_SOURCE,
        )

        states = [slot["state"] for item in result["slot_manifest"] for slot in item["slots"]]
        self.assertNotIn("MISSED", states)
        self.assertTrue(states)
        self.assertTrue(set(states) <= {"PRESENT", "UNKNOWN"})
        self.assertTrue(all(
            "manual recovery has no scheduled slot" in item["missed_semantics"]
            for item in result["slot_manifest"]
        ))

    def test_live_attempt_is_unknown_when_insert_is_not_visible_to_storage_read(self) -> None:
        class InvisibleStorage(MemoryPredictionStorage):
            def prediction_rows(self, **kwargs):
                return [] if self.predictions else super().prediction_rows(**kwargs)

        storage = InvisibleStorage()
        result = run_prediction_batch(
            storage, now=datetime(2026, 9, 28, 15, 59, tzinfo=THAI),
            calendar=load_calendar(), horizons=("intraday",), tasks=("task2",),
        )
        self.assertEqual(result["rows_created"], 2)
        self.assertEqual(len(storage.predictions), 2)
        target = next(item for item in result["slot_manifest"] if item["target_trade_date"] == "2026-09-28")
        self.assertEqual(target["state_counts"], {"UNKNOWN": 2, "MISSED": 4, "PENDING": 2})
        self.assertFalse(any(item["state"] == "PRESENT" for item in target["slots"]))

    def test_manifest_storage_read_error_is_unknown_even_after_inserts(self) -> None:
        class ReadErrorStorage(MemoryPredictionStorage):
            def prediction_rows(self, **kwargs):
                if self.predictions:
                    raise RuntimeError("read failed")
                return super().prediction_rows(**kwargs)

        storage = ReadErrorStorage()
        result = run_prediction_batch(
            storage, now=datetime(2026, 9, 28, 15, 59, tzinfo=THAI),
            calendar=load_calendar(), horizons=("intraday",), tasks=("task2",),
        )
        target = next(item for item in result["slot_manifest"] if item["target_trade_date"] == "2026-09-28")
        self.assertEqual(len(storage.predictions), 2)
        self.assertEqual(target["status"], "STORAGE_UNAVAILABLE")
        self.assertEqual(target["state_counts"], {"UNKNOWN": 8})
        self.assertFalse(any(item["state"] == "PRESENT" for item in target["slots"]))

    def test_task3_next_day_keeps_exact_1559_manual_anchor_gate(self) -> None:
        class ManualStorage:
            def __init__(self, bar_end: str) -> None:
                self.bar_end = bar_end

            def latest_manual_mt5_bar(self, *_args, **_kwargs):
                return {
                    "symbol": "ADVANC", "close": 210.5, "bar_end": self.bar_end,
                    "is_complete": True, "timezone_verified": True,
                    "is_set_trading_window": True, "raw_sha256": "a" * 64,
                }

            def latest_prediction(self, *_args, **_kwargs):
                return None

        from src.live_fetcher.prediction.prediction_runner import _context_for

        good = _context_for(
            ManualStorage("2026-09-28T15:59:00+07:00"),
            task="task3", horizon="next_day", symbol="ADVANC",
            origin=datetime(2026, 9, 28).date(), target=datetime(2026, 9, 29).date(),
            issued=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
            calendar=load_calendar(), input_source="mt5_manual",
        )
        stale = _context_for(
            ManualStorage("2026-09-28T15:58:00+07:00"),
            task="task3", horizon="next_day", symbol="ADVANC",
            origin=datetime(2026, 9, 28).date(), target=datetime(2026, 9, 29).date(),
            issued=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
            calendar=load_calendar(), input_source="mt5_manual",
        )
        self.assertTrue(good.last_bar_complete)
        self.assertEqual(good.feature_cutoff_at, "2026-09-28T15:59:00+07:00")
        self.assertFalse(stale.last_bar_complete)
        self.assertIn("task3_next_day_anchor_not_at_15_59", stale.input_quality_details["reason"])

    def test_real_run_persists_prediction_then_audit(self) -> None:
        storage = MemoryPredictionStorage()
        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
            calendar=load_calendar(),
            dry_run=False,
        )
        self.assertEqual(result["rows_created"], 8)
        self.assertEqual(len(storage.predictions), 8)
        self.assertEqual(len(storage.audits), 8)
        self.assertEqual(result["execution_mode"], "LIVE")
        self.assertTrue(all(row["input_quality_details"]["execution_mode"] == "LIVE"
                            for row in storage.predictions))
        self.assertTrue(all(row["status"] == "BLOCKED" for row in storage.predictions))
        self.assertEqual(
            {row["prediction_id"] for row in storage.predictions},
            {row["prediction_id"] for row in storage.audits},
        )

    def test_retry_does_not_duplicate_and_recovers_missing_audit(self) -> None:
        storage = MemoryPredictionStorage()
        options = dict(now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
                       calendar=load_calendar(), horizons=("next_day",), tasks=("task2",))
        first = run_prediction_batch(storage, **options)
        self.assertEqual(first["rows_created"], 2)
        storage.audits.pop()
        second = run_prediction_batch(storage, **options)
        self.assertEqual(second["rows_created"], 0)
        self.assertEqual(second["slots_already_present"], 2)
        self.assertEqual(len(storage.predictions), 2)
        self.assertEqual(len(storage.audits), 2)
        self.assertIn("audit_recovered_after_partial_write", storage.audits[-1]["fallback_reason"])

    def test_missing_audit_recovery_is_ineligible_and_flags_unknown_legacy_provenance(self) -> None:
        storage = MemoryPredictionStorage()
        options = dict(
            now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI), calendar=load_calendar(),
            horizons=("next_day",), tasks=("task2",),
        )
        run_prediction_batch(storage, **options)
        successful, legacy = storage.predictions
        successful.update({
            "status": "PREDICTED", "prediction_source": "peer_model",
            "input_quality": "healthy", "model_version": "task2-v3",
            "created_at": "2026-09-28T17:05:00+07:00",
        })
        legacy.update({
            "status": "PREDICTED", "prediction_source": "legacy_unknown",
            "input_quality": "unknown", "model_version": "legacy-v0",
        })
        storage.audits.clear()

        run_prediction_batch(storage, **options)

        by_id = {audit["prediction_id"]: audit for audit in storage.audits}
        recovered = by_id[successful["prediction_id"]]
        uncertain = by_id[legacy["prediction_id"]]
        self.assertEqual((recovered["quality_status"], recovered["fallback_used"]), ("DEGRADED", False))
        self.assertTrue(by_id[successful["prediction_id"]]["deadline_met"])
        self.assertFalse(real_model_accuracy_eligible(successful, recovered))
        self.assertEqual(uncertain["quality_status"], "DEGRADED")
        self.assertFalse(uncertain["fallback_used"])
        self.assertIn("prediction_provenance_unknown", uncertain["fallback_reason"])
        self.assertIn("provenance is unknown", uncertain["error_message"])

    def test_same_logical_prediction_slot_is_idempotent_per_source(self) -> None:
        storage = MemoryPredictionStorage()
        common = dict(
            now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI), calendar=load_calendar(),
            horizons=("next_day",), tasks=("task2",),
        )
        run_prediction_batch(storage, input_source="oanor_set", **common)
        run_prediction_batch(storage, input_source="mt5_manual", **common)
        run_prediction_batch(storage, input_source="oanor_set", **common)
        run_prediction_batch(storage, input_source="mt5_manual", **common)
        self.assertEqual(len(storage.predictions), 4)
        self.assertEqual({row["source"] for row in storage.predictions}, {"oanor_set", "mt5_manual"})
        self.assertEqual(
            {row["input_quality_details"]["execution_mode"] for row in storage.predictions
             if row["source"] == "oanor_set"},
            {"LIVE"},
        )
        self.assertEqual(
            {row["input_quality_details"]["execution_mode"] for row in storage.predictions
             if row["source"] == "mt5_manual"},
            {"MANUAL_RECOVERY"},
        )
        self.assertEqual({row["origin_trade_date"] for row in storage.predictions}, {"2026-09-28"})
        self.assertTrue(all(row["revision_no"] == 0 for row in storage.predictions))

    def test_configured_provider_is_not_called_without_verified_features(self) -> None:
        storage = MemoryPredictionStorage()
        calls = []

        def provider(context):
            calls.append((context.task, context.horizon, context.symbol))
            if context.task == "task3":
                return {"symbol": context.symbol, "predicted_close": context.latest_price}
            return {"symbol": context.symbol, "label": "Up", "probability_up": 0.8}

        result = run_prediction_batch(
            storage,
            now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
            calendar=load_calendar(),
            providers={("task2", "intraday"): provider},
            dry_run=True,
        )
        self.assertEqual(calls, [])
        intraday_task2 = [
            row for row in result["predictions"]
            if row["task"] == "task2" and row["prediction_horizon"] == "intraday"
        ]
        self.assertEqual({row["status"] for row in intraday_task2}, {"BLOCKED"})
        self.assertEqual({row["prediction_source"] for row in intraday_task2}, {"fallback"})
        self.assertTrue(all(row["input_quality"] == "degraded" for row in intraday_task2))
        self.assertTrue(all("feature_snapshot" in row["input_quality_details"] for row in intraday_task2))
        self.assertTrue(all(row["input_quality_details"].get("feature_snapshot_reason")
                            for row in intraday_task2))
        self.assertTrue(all(not audit["fallback_used"] for audit in result["audits"]
                            if audit["prediction_id"] in {row["prediction_id"] for row in intraday_task2}))

    def test_accuracy_gate_excludes_non_live_or_non_peer_results(self) -> None:
        prediction = {
            "status": "PREDICTED", "prediction_source": "peer_model", "input_quality": "healthy",
            "input_quality_details": {"execution_mode": "LIVE"},
        }
        audit = {"quality_status": "PASS", "fallback_used": False, "deadline_met": True}
        self.assertTrue(real_model_accuracy_eligible(prediction, audit))
        for changed in (
            {**prediction, "prediction_source": "baseline"},
            {**prediction, "prediction_source": "fallback"},
            {**prediction, "status": "LATE"},
            {**prediction, "status": "PREDICTED_DEGRADED"},
            {**prediction, "input_quality": "degraded"},
            {**prediction, "input_quality_details": {"execution_mode": "REPLAY"}},
            {**prediction, "input_quality_details": {"execution_mode": "MANUAL_RECOVERY"}},
        ):
            self.assertFalse(real_model_accuracy_eligible(changed, audit))
        self.assertFalse(real_model_accuracy_eligible(prediction, {**audit, "fallback_used": True}))
        self.assertFalse(real_model_accuracy_eligible(prediction, {**audit, "deadline_met": False}))

    def test_database_lookup_failure_is_unknown_and_does_not_fabricate_rows(self) -> None:
        class BrokenLookup(MemoryPredictionStorage):
            def prediction_rows(self, **_kwargs):
                raise StorageError("unavailable")

        storage = BrokenLookup()
        result = run_prediction_batch(
            storage, now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI), calendar=load_calendar(),
            horizons=("next_day",), tasks=("task2",),
        )
        self.assertEqual(result["rows_created"], 0)
        self.assertTrue(result["errors"])
        self.assertEqual(storage.predictions, [])
        target = next(item for item in result["slot_manifest"] if item["target_trade_date"] == "2026-09-29")
        self.assertEqual(target["state_counts"], {"UNKNOWN": 8})

    def test_database_insert_and_audit_failures_recover_on_retry(self) -> None:
        class FlakyWrites(MemoryPredictionStorage):
            fail_prediction_once = True
            fail_audit_once = True

            def insert_prediction(self, row):
                if self.fail_prediction_once:
                    self.fail_prediction_once = False
                    raise StorageError("insert outcome unknown")
                super().insert_prediction(row)

            def insert_prediction_audit(self, row, *, task):
                if self.fail_audit_once:
                    self.fail_audit_once = False
                    raise StorageError("audit outcome unknown")
                super().insert_prediction_audit(row, task=task)

        storage = FlakyWrites()
        options = dict(
            now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI), calendar=load_calendar(),
            horizons=("next_day",), tasks=("task2",),
        )
        first = run_prediction_batch(storage, **options)
        self.assertEqual(first["rows_created"], 0)
        self.assertEqual(len(first["errors"]), 2)
        self.assertEqual(len(storage.predictions), 1)
        self.assertEqual(storage.audits, [])

        second = run_prediction_batch(storage, **options)
        self.assertEqual(second["errors"], [])
        self.assertEqual(second["rows_created"], 1)
        self.assertEqual(second["slots_already_present"], 1)
        self.assertEqual(len(storage.predictions), 2)
        self.assertEqual(len(storage.audits), 2)

    def test_provider_factory_failure_is_deferred_to_per_slot_boundary(self) -> None:
        with patch("src.live_fetcher.prediction.model_adapters.build_default_providers", side_effect=OSError):
            providers = build_default_providers_safely()
        self.assertEqual(len(providers), 4)
        with self.assertRaises(ModelProviderInitializationError) as raised:
            providers[("task2", "intraday")].predict(None)
        self.assertEqual(raised.exception.failure_category, "provider_factory_failure")


if __name__ == "__main__":
    unittest.main()
