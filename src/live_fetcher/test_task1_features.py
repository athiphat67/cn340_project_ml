from __future__ import annotations

from datetime import date, datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

import pandas as pd

from src.live_fetcher.prediction.task1_features import Task1FeatureError, build_task1_features


THAI = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")
DAY = date(2026, 9, 28)


def _inputs():
    bars = []
    for symbol_index, symbol in enumerate(SYMBOLS):
        base = 150.0 + symbol_index
        for minute in range(14 * 60 + 44, 15 * 60 + 45):
            end = datetime.combine(DAY, datetime.min.time(), tzinfo=THAI) + timedelta(minutes=minute + 1)
            close = base + (0.5 if minute % 2 else 0.0)
            bars.append({
                "symbol": symbol, "bar_end": end, "timestamp": end - timedelta(minutes=1),
                "last_source_end": end, "bar_minutes": 1, "is_complete": True,
                "timezone_verified": True, "open": close, "high": close + 0.5,
                "low": close - 0.5, "close": close, "source": "verified-bars",
                "data_kind": "true_1m_bar", "data_quality": "healthy",
            })
    history = []
    daily = []
    for symbol_index, symbol in enumerate(SYMBOLS):
        base = 150.0 + symbol_index
        for offset in (3, 4, 5, 6, 7):
            prior = DAY - timedelta(days=offset)
            history.append({
                "symbol": symbol, "trade_date": prior.isoformat(), "cutoff_parity": offset % 2,
                "target": (offset + 1) % 2, "source": "frozen-history", "data_quality": "healthy",
            })
        daily.append({
            "symbol": symbol, "trade_date": (DAY - timedelta(days=3)).isoformat(),
            "close": base, "source": "trusted-close", "data_quality": "healthy",
        })
    return pd.DataFrame(bars), pd.DataFrame(history), pd.DataFrame(daily)


class Task1FeatureTests(unittest.TestCase):
    def _build(self, bars=None, history=None, daily=None):
        source_bars, source_history, source_daily = _inputs()
        return build_task1_features(
            bars if bars is not None else source_bars,
            history if history is not None else source_history,
            daily if daily is not None else source_daily,
            symbol="ADVANC", trade_date=DAY,
            cutoff_at=datetime(2026, 9, 28, 15, 45, tzinfo=THAI),
            bar_source="verified-bars", history_source="frozen-history",
            outcome_source="trusted-close",
        )

    def test_builds_frozen_47_feature_snapshot_from_valid_inputs(self) -> None:
        features = self._build()
        self.assertEqual(len(features), 47)
        self.assertTrue(all(pd.notna(value) for value in features.values()))

    def test_rejects_quote_snapshots_and_degraded_bars(self) -> None:
        bars, _, _ = _inputs()
        bars.loc[0, "data_kind"] = "quote_snapshot"
        with self.assertRaisesRegex(Task1FeatureError, "data kind"):
            self._build(bars=bars)
        bars, _, _ = _inputs()
        bars.loc[0, "data_quality"] = "degraded"
        with self.assertRaisesRegex(Task1FeatureError, "quality"):
            self._build(bars=bars)

    def test_rejects_incomplete_cross_section_mixed_provenance_and_after_cutoff(self) -> None:
        bars, _, _ = _inputs()
        with self.assertRaisesRegex(Task1FeatureError, "seven-symbol"):
            self._build(bars=bars.loc[bars.symbol != "TTB"])
        bars, _, _ = _inputs()
        bars.loc[0, "source"] = "other-source"
        with self.assertRaisesRegex(Task1FeatureError, "mixed or unexpected"):
            self._build(bars=bars)
        bars, _, _ = _inputs()
        bars.loc[0, "bar_end"] = datetime(2026, 9, 28, 15, 46, tzinfo=THAI)
        with self.assertRaisesRegex(Task1FeatureError, "outside"):
            self._build(bars=bars)

    def test_rejects_nonexplicit_or_mixed_outcome_source(self) -> None:
        _, _, daily = _inputs()
        daily.loc[0, "source"] = "unselected-provider"
        with self.assertRaisesRegex(Task1FeatureError, "mixed or unexpected"):
            self._build(daily=daily)

    def test_rejects_stale_daily_close_and_parity_history(self) -> None:
        _, _, daily = _inputs()
        daily["trade_date"] = "2026-09-18"
        with self.assertRaisesRegex(Task1FeatureError, "immediately preceding SET session"):
            self._build(daily=daily)
        _, history, _ = _inputs()
        history.loc[history.trade_date == "2026-09-25", "trade_date"] = "2026-09-18"
        with self.assertRaisesRegex(Task1FeatureError, "immediately preceding SET session"):
            self._build(history=history)


if __name__ == "__main__":
    unittest.main()
