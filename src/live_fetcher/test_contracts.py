from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.live_fetcher.market_data.contracts import (
    DataKind,
    DataQuality,
    LogicalSlotIdentity,
    RuntimeDataContract,
    worst_quality,
)
from src.live_fetcher import SOURCE
from src.live_fetcher.prediction.model_adapters import ModelAdapterError
from src.live_fetcher.prediction.prediction_runner import _context_for, _snapshot_id, _validate_model_input
from src.live_fetcher.prediction.trading_calendar import load_calendar


class RuntimeContractTests(unittest.TestCase):
    def test_quote_snapshot_cannot_satisfy_true_one_minute_bar(self) -> None:
        quote = RuntimeDataContract(
            kind=DataKind.QUOTE_SNAPSHOT,
            provenance="oanor_set",
            source_data_time=datetime.fromisoformat("2026-09-28T15:59:00+07:00"),
            quality=DataQuality.DEGRADED,
        )
        with self.assertRaisesRegex(ValueError, "true_1m_bar required"):
            quote.require(DataKind.TRUE_1M_BAR)

    def test_data_contract_requires_timezone_aware_timestamps(self) -> None:
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            RuntimeDataContract(
                kind=DataKind.TRUE_1M_BAR,
                provenance="mt5_manual",
                source_data_time=datetime(2026, 9, 28, 15, 59),
                quality=DataQuality.DEGRADED,
            )

    def test_worst_quality_does_not_upgrade_degraded_data(self) -> None:
        self.assertEqual(
            worst_quality("degraded", "healthy"),
            DataQuality.DEGRADED,
        )
        self.assertEqual(
            worst_quality("invalid", "healthy"),
            DataQuality.INVALID,
        )

    def test_logical_slot_identity_has_legacy_field_values(self) -> None:
        identity = LogicalSlotIdentity("task3", "next_day", "ADVANC", "2026-09-28")
        self.assertEqual(identity.as_dict(), {
            "task": "task3",
            "horizon": "next_day",
            "symbol": "ADVANC",
            "origin_trade_date": "2026-09-28",
        })

    def test_logical_slot_identity_can_include_source_without_changing_legacy_shape(self) -> None:
        identity = LogicalSlotIdentity(
            "task3", "next_day", "ADVANC", "2026-09-28", source="mt5_manual",
        )
        self.assertEqual(identity.as_dict(), {
            "task": "task3",
            "horizon": "next_day",
            "symbol": "ADVANC",
            "origin_trade_date": "2026-09-28",
            "source": "mt5_manual",
        })
        with self.assertRaisesRegex(ValueError, "source must be non-empty"):
            LogicalSlotIdentity("task3", "next_day", "ADVANC", "2026-09-28", source=" ")

    def test_successful_features_do_not_upgrade_quote_snapshot_or_allow_task3(self) -> None:
        class QuoteStorage:
            outcome_rows = ()
            candle_rows = ()

            def latest_observation(self, *_args, **_kwargs):
                return {
                    "symbol": "ADVANC",
                    "price": 210.5,
                    "source_data_time": "2026-09-28T15:29:00+07:00",
                    "observation_time": "2026-09-28T15:29:00+07:00",
                    "received_time": "2026-09-28T15:29:30+07:00",
                    "response_hash": "a" * 64,
                }

            def latest_prediction(self, *_args, **_kwargs):
                return None

        with patch(
            "src.live_fetcher.prediction.prediction_runner.build_task3_features",
            return_value={"feature": 1.0},
        ):
            context = _context_for(
                QuoteStorage(), task="task3", horizon="intraday", symbol="ADVANC",
                origin=date(2026, 9, 28), target=date(2026, 9, 28),
                issued=datetime(2026, 9, 28, 15, 56, tzinfo=ZoneInfo("Asia/Bangkok")),
                calendar=load_calendar(), input_source=SOURCE,
            )

        self.assertEqual(context.input_quality, "degraded")
        self.assertEqual(context.input_contract.kind, DataKind.QUOTE_SNAPSHOT)
        self.assertEqual(context.input_quality_details["feature_snapshot"], "validated")
        with self.assertRaisesRegex(ModelAdapterError, "true_1m_bar required"):
            _validate_model_input(context)

    def test_snapshot_hash_keeps_legacy_payload(self) -> None:
        class QuoteStorage:
            def latest_observation(self, *_args, **_kwargs):
                return None

            def latest_prediction(self, *_args, **_kwargs):
                return None

        context = _context_for(
            QuoteStorage(), task="task1", horizon="intraday", symbol="ADVANC",
            origin=date(2026, 9, 28), target=date(2026, 9, 28),
            issued=datetime(2026, 9, 28, 15, 56, tzinfo=ZoneInfo("Asia/Bangkok")),
            calendar=load_calendar(), input_source=SOURCE,
        )
        legacy_payload = {
            "task": context.task,
            "horizon": context.horizon,
            "symbol": context.symbol,
            "origin_trade_date": context.origin_trade_date,
            "target_trade_date": context.target_trade_date,
            "feature_cutoff_at": context.feature_cutoff_at,
            "latest_price": context.latest_price,
            "last_bar_end": context.last_bar_end,
            "latest_observation": context.latest_observation,
            "input_source": context.input_source,
            "features": dict(context.features),
            "input_quality": context.input_quality,
            "input_quality_details": dict(context.input_quality_details),
        }
        expected = hashlib.sha256(
            json.dumps(legacy_payload, sort_keys=True, default=str, separators=(",", ":")).encode()
        ).hexdigest()
        self.assertEqual(_snapshot_id(context), expected)


if __name__ == "__main__":
    unittest.main()
