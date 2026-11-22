from __future__ import annotations

import unittest

import pandas as pd

from src.task1.preopen_v1.predict import _validate_snapshot
from src.task1.pooled_flip_v3.features import SYMBOLS


class PreopenInputTests(unittest.TestCase):
    def setUp(self):
        date = pd.Timestamp("2026-09-25")
        cutoff = date.tz_localize("Asia/Bangkok") + pd.Timedelta(hours=15, minutes=45)
        self.snapshot = pd.DataFrame({
            "symbol": SYMBOLS,
            "trade_date": [date] * len(SYMBOLS),
            "cutoff": [cutoff] * len(SYMBOLS),
            "max_used_end": [cutoff - pd.Timedelta(minutes=1)] * len(SYMBOLS),
            "cutoff_parity": [0] * len(SYMBOLS),
        })

    def test_accepts_prior_completed_session(self):
        validated, feature_date = _validate_snapshot(self.snapshot, "2026-09-28")
        self.assertEqual(len(validated), 7)
        self.assertEqual(feature_date, pd.Timestamp("2026-09-25"))

    def test_rejects_same_day_feature(self):
        with self.assertRaisesRegex(ValueError, "strictly before"):
            _validate_snapshot(self.snapshot, "2026-09-25")

    def test_rejects_data_after_cutoff(self):
        self.snapshot.loc[0, "max_used_end"] = self.snapshot.loc[0, "cutoff"] + pd.Timedelta(minutes=1)
        with self.assertRaisesRegex(ValueError, "after its 15:45"):
            _validate_snapshot(self.snapshot, "2026-09-28")

    def test_rejects_missing_peer_symbol(self):
        with self.assertRaisesRegex(ValueError, "seven configured symbols"):
            _validate_snapshot(self.snapshot.iloc[:-1], "2026-09-28")


if __name__ == "__main__":
    unittest.main()
