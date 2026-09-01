import unittest

import pandas as pd

from src.task1.aggregate_10m_to_30m import (
    aggregate_10m_frame,
    validate_10m_source_frame,
)


def make_source_frame() -> pd.DataFrame:
    rows = []
    for symbol in ("KBANK", "ADVANC"):
        for index in range(7):
            timestamp = pd.Timestamp("2026-01-05 09:50:00", tz="Asia/Bangkok") + pd.Timedelta(
                minutes=index * 10
            )
            close = 100.0 + index
            rows.append(
                {
                    "timestamp": timestamp,
                    "bar_end": timestamp + pd.Timedelta(minutes=10),
                    "trade_date": timestamp.date(),
                    "symbol": symbol,
                    "source": "metatrader5",
                    "source_symbol": symbol,
                    "market": "SET",
                    "currency": "THB",
                    "interval": "10m",
                    "open": close - 0.5,
                    "high": close + 0.5,
                    "low": close - 1.0,
                    "close": close,
                    "volume": 100.0 + index,
                    "tick_volume": 10.0 + index,
                    "session": "morning",
                    "is_set_trading_window": True,
                    "is_complete": True,
                    "retrieved_at": pd.Timestamp("2026-01-06T00:00:00Z"),
                    "raw_record_id": f"{symbol}-{index}",
                }
            )
        intermission_timestamp = pd.Timestamp(
            "2026-01-05 13:50:00", tz="Asia/Bangkok"
        )
        rows.append(
            {
                "timestamp": intermission_timestamp,
                "bar_end": intermission_timestamp + pd.Timedelta(minutes=10),
                "trade_date": intermission_timestamp.date(),
                "symbol": symbol,
                "source": "metatrader5",
                "source_symbol": symbol,
                "market": "SET",
                "currency": "THB",
                "interval": "10m",
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.0,
                "volume": 0.0,
                "tick_volume": 5.0,
                "session": "intermission",
                "is_set_trading_window": True,
                "is_complete": True,
                "retrieved_at": pd.Timestamp("2026-01-06T00:00:00Z"),
                "raw_record_id": f"{symbol}-intermission",
            }
        )
    return pd.DataFrame(rows)


class Aggregate10mTests(unittest.TestCase):
    def test_aggregates_three_contiguous_bars_and_preserves_volume_provenance(self):
        source = validate_10m_source_frame(make_source_frame())
        result = aggregate_10m_frame(source)

        self.assertEqual(len(result.frame), 4)
        self.assertEqual(set(result.frame["interval"]), {"30m"})
        self.assertTrue((result.frame["source_bar_count"] == 3).all())
        first = result.frame[
            (result.frame["symbol"] == "KBANK")
            & (result.frame["timestamp"] == pd.Timestamp("2026-01-05 09:50:00", tz="Asia/Bangkok"))
        ].iloc[0]
        self.assertEqual(first["open"], 99.5)
        self.assertEqual(first["high"], 102.5)
        self.assertEqual(first["low"], 99.0)
        self.assertEqual(first["close"], 102.0)
        self.assertEqual(first["volume"], 303.0)
        self.assertEqual(first["tick_volume"], 33.0)

        audit = result.audit[result.audit["symbol"] == "KBANK"].iloc[0]
        self.assertEqual(audit["source_rows"], 8)
        self.assertEqual(audit["aggregated_rows"], 2)
        self.assertEqual(audit["excluded_non_aggregated_session_rows"], 1)
        self.assertEqual(audit["excluded_incomplete_group_rows"], 1)

    def test_rejects_a_gap_before_aggregation(self):
        source = make_source_frame()
        source.loc[2, "timestamp"] = pd.Timestamp(
            "2026-01-05 10:30:00", tz="Asia/Bangkok"
        )
        source.loc[2, "bar_end"] = source.loc[2, "timestamp"] + pd.Timedelta(minutes=10)
        with self.assertRaisesRegex(ValueError, "duplicate|boundary|bar_end"):
            validate_10m_source_frame(source)


if __name__ == "__main__":
    unittest.main()
