from __future__ import annotations

import unittest
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from src.task3.versions5.pipeline.features import build_f0_dataset


class PointInTimeFeatureTests(unittest.TestCase):
    def test_same_day_official_close_is_label_only_and_cannot_change_features(self):
        days = [date(2020, 12, 1) + timedelta(days=i) for i in range(25)]
        daily = pd.DataFrame(
            {"symbol": "KBANK", "trade_date": days, "close": range(100, 125)}
        )
        intraday = self._intraday(days)
        before = build_f0_dataset(intraday, daily, symbol="KBANK", cutoff=time(15, 59))
        daily.loc[daily.index[-1], "close"] = 9999
        after = build_f0_dataset(intraday, daily, symbol="KBANK", cutoff=time(15, 59))

        feature_names = [name for name in before.columns if name not in {"official_close"}]
        pd.testing.assert_series_equal(
            before.iloc[-1][feature_names], after.iloc[-1][feature_names]
        )
        self.assertNotEqual(before.iloc[-1]["official_close"], after.iloc[-1]["official_close"])

    def test_forbidden_1559_bar_cannot_change_cutoff_features(self):
        days = [date(2020, 12, 1) + timedelta(days=i) for i in range(25)]
        daily = pd.DataFrame(
            {"symbol": "KBANK", "trade_date": days, "close": range(100, 125)}
        )
        intraday = self._intraday(days)
        before = build_f0_dataset(intraday, daily, symbol="KBANK", cutoff=time(15, 59))
        future = intraday.iloc[[-1]].copy()
        future["timestamp"] = future["timestamp"].dt.normalize() + pd.Timedelta(hours=15, minutes=59)
        future["bar_end"] = future["timestamp"] + pd.Timedelta(minutes=1)
        future[["open", "high", "low", "close"]] = 9999.0
        after = build_f0_dataset(
            pd.concat([intraday, future], ignore_index=True),
            daily,
            symbol="KBANK",
            cutoff=time(15, 59),
        )
        pd.testing.assert_series_equal(before.iloc[-1], after.iloc[-1])

    @staticmethod
    def _intraday(days: list[date]) -> pd.DataFrame:
        tz = ZoneInfo("Asia/Bangkok")
        rows = []
        for index, day in enumerate(days):
            start = datetime.combine(day, time(15, 57), tz)
            rows.extend(
                [
                    {
                        "symbol": "KBANK",
                        "trade_date": day,
                        "timestamp": start,
                        "bar_end": start + timedelta(minutes=1),
                        "open": 100.0 + index,
                        "high": 101.0 + index,
                        "low": 99.0 + index,
                        "close": 100.5 + index,
                        "is_complete": True,
                        "is_set_trading_window": True,
                    },
                    {
                        "symbol": "KBANK",
                        "trade_date": day,
                        "timestamp": start + timedelta(minutes=1),
                        "bar_end": start + timedelta(minutes=2),
                        "open": 100.5 + index,
                        "high": 101.5 + index,
                        "low": 100.0 + index,
                        "close": 101.0 + index,
                        "is_complete": True,
                        "is_set_trading_window": True,
                    },
                ]
            )
        return pd.DataFrame(rows)


if __name__ == "__main__":
    unittest.main()
