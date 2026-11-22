import unittest
from datetime import time

import pandas as pd

from src.task1.contracts import MarketContextSettings
from src.task1.intraday import PredictionCutoff
from src.task1.market_context import build_market_context_features


def _context_frame() -> pd.DataFrame:
    rows = []
    retrieved = pd.Timestamp("2026-01-04T00:00:00Z")
    for symbol_index, symbol in enumerate(("SET", "SET50", "BANK", "ICT")):
        base = 100.0 + symbol_index * 10
        for day, prices in (
            ("2026-01-02", [("09:30", base), ("15:30", base + 2)]),
            ("2026-01-05", [("09:30", base + 3), ("10:00", base + 4), ("15:30", base + 50)]),
        ):
            for row_number, (time, price) in enumerate(prices):
                timestamp = pd.Timestamp(f"{day}T{time}:00+07:00")
                rows.append(
                    {
                        "timestamp": timestamp,
                        "trade_date": pd.Timestamp(day),
                        "context_symbol": symbol,
                        "open": price,
                        "high": price + 1,
                        "low": price - 1,
                        "close": price + 0.5,
                        "is_complete": True,
                        "retrieved_at": retrieved,
                        "raw_record_id": f"{symbol}-{day}-{row_number}",
                    }
                )
    return pd.DataFrame(rows)


class MarketContextFeatureTests(unittest.TestCase):
    def test_uses_only_bars_ending_by_cutoff_and_prior_day_close(self):
        cutoff = PredictionCutoff("Asia/Bangkok", time(15, 45))
        result = build_market_context_features(
            _context_frame(),
            settings=MarketContextSettings(enabled=True, availability_approved=True),
            cutoff=cutoff,
        )

        advanc = result.frame[
            (result.frame["symbol"] == "ADVANC")
            & (result.frame["trade_date"] == pd.Timestamp("2026-01-05"))
        ].iloc[0]
        # 15:30 starts too late (bar_end 16:00), so latest usable close is 104.5.
        self.assertAlmostEqual(advanc["context_set_return_from_open"], 104.5 / 103 - 1)
        # Previous close is the completed prior session's last close: 102.5.
        self.assertAlmostEqual(advanc["context_set_overnight_gap_pct"], 103 / 102.5 - 1)
        audit = result.audit
        current_set = audit[
            (audit["context_symbol"] == "SET")
            & (audit["trade_date"] == pd.Timestamp("2026-01-05"))
        ].iloc[0]
        self.assertEqual(current_set["usable_rows"], 2)
        self.assertEqual(current_set["excluded_after_cutoff"], 1)


if __name__ == "__main__":
    unittest.main()
