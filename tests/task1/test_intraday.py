import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as parquet

from src.task1.contracts import IntradaySettings
from src.task1.data import sha256_file
from src.task1.features import FeatureSet
from src.task1.intraday import (
    PredictionCutoff,
    build_intraday_features,
    combine_daily_and_intraday_features,
    load_intraday_dataset,
    validate_intraday_frame,
)


def make_intraday_frame(days: int = 3) -> pd.DataFrame:
    rows = []
    for symbol in ("KBANK", "ADVANC"):
        for day_index, trade_date in enumerate(
            pd.date_range("2024-01-02", periods=days, freq="D")
        ):
            base = 50.0 + (day_index % 4) * 0.25
            bars = (
                ("14:00:00", base, base + 0.50, base - 0.25, base + 0.25, 100),
                (
                    "15:00:00",
                    base + 0.25,
                    base + 0.75,
                    base,
                    base + 0.50,
                    200,
                ),
                # This bar ends at 16:00 and must never enter a 15:45 feature.
                ("15:30:00", 75.0, 75.50, 74.50, 75.0, 999_999),
            )
            for bar_index, (clock, open_, high, low, close, volume) in enumerate(bars):
                rows.append(
                    {
                        "timestamp": pd.Timestamp(
                            f"{trade_date.date().isoformat()}T{clock}",
                            tz="Asia/Bangkok",
                        ),
                        "trade_date": trade_date.date(),
                        "symbol": symbol,
                        "source": "approved_intraday_source",
                        "source_symbol": f"{symbol}.BK",
                        "market": "SET",
                        "currency": "THB",
                        "interval": "30m",
                        "open": open_,
                        "high": high,
                        "low": low,
                        "close": close,
                        "volume": volume,
                        "is_complete": True,
                        "retrieved_at": pd.Timestamp("2026-08-29T00:00:00Z"),
                        "raw_record_id": (
                            f"{symbol}-{trade_date.date().isoformat()}-{bar_index}"
                        ),
                    }
                )
    return pd.DataFrame(rows)


class IntradayDataTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = PredictionCutoff(
            timezone="Asia/Bangkok",
            scheduled_time=pd.Timestamp("15:45:00").time(),
        )
        self.settings = IntradaySettings(
            enabled=True,
            availability_approved=True,
            bar_minutes=30,
            timestamp_semantics="start",
            minimum_bars_per_day=2,
            include_sequence_features=True,
        )

    def test_validates_and_loads_canonical_30m_parquet(self):
        source = make_intraday_frame()
        validated = validate_intraday_frame(source, timezone="Asia/Bangkok")

        self.assertEqual(len(validated), 18)
        self.assertEqual(str(validated["timestamp"].dt.tz), "Asia/Bangkok")
        self.assertEqual(set(validated["interval"]), {"30m"})

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "intraday-with-wrong-suffix.json"
            parquet.write_table(pa.Table.from_pandas(source), path)
            checksum = sha256_file(path)
            loaded, summary = load_intraday_dataset(
                path,
                timezone="Asia/Bangkok",
                expected_sha256=checksum,
            )
            self.assertEqual(len(loaded), len(source))
            self.assertEqual(summary.sha256, checksum)
            self.assertEqual(summary.symbols, {"ADVANC": 9, "KBANK": 9})

    def test_rejects_naive_timestamps_incomplete_bars_and_duplicate_keys(self):
        naive = make_intraday_frame()
        naive["timestamp"] = naive["timestamp"].dt.tz_localize(None)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            validate_intraday_frame(naive, timezone="Asia/Bangkok")

        incomplete = make_intraday_frame()
        incomplete.loc[0, "is_complete"] = False
        with self.assertRaisesRegex(ValueError, "Incomplete intraday"):
            validate_intraday_frame(incomplete, timezone="Asia/Bangkok")

        duplicate = make_intraday_frame()
        duplicate = pd.concat([duplicate, duplicate.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "duplicate primary keys"):
            validate_intraday_frame(duplicate, timezone="Asia/Bangkok")

    def test_rejects_timestamp_trade_date_mismatch(self):
        source = make_intraday_frame()
        source.loc[0, "trade_date"] = pd.Timestamp("2024-01-03").date()
        with self.assertRaisesRegex(ValueError, "local date"):
            validate_intraday_frame(source, timezone="Asia/Bangkok")

    def test_excludes_every_bar_ending_after_cutoff(self):
        source = validate_intraday_frame(
            make_intraday_frame(), timezone="Asia/Bangkok"
        )
        original = build_intraday_features(
            source,
            settings=self.settings,
            cutoff=self.cutoff,
        )

        changed = source.copy()
        after_cutoff = changed["timestamp"].dt.time == pd.Timestamp("15:30:00").time()
        changed.loc[after_cutoff, ["open", "high", "low", "close"]] = [
            500.0,
            504.0,
            498.0,
            502.0,
        ]
        changed.loc[after_cutoff, "volume"] = 999_999_999
        rebuilt = build_intraday_features(
            changed,
            settings=self.settings,
            cutoff=self.cutoff,
        )

        np.testing.assert_allclose(
            original.frame.loc[:, original.feature_columns].to_numpy(),
            rebuilt.frame.loc[:, rebuilt.feature_columns].to_numpy(),
            rtol=0,
            atol=0,
        )
        self.assertTrue((original.audit["usable_rows"] == 2).all())
        self.assertTrue((original.audit["excluded_after_cutoff"] == 1).all())
        self.assertTrue(
            (original.audit["last_bar_end"].dt.time == pd.Timestamp("15:30:00").time()).all()
        )
        self.assertTrue(
            {
                "intraday_penultimate_tick_parity",
                "intraday_odd_tick_ratio",
                "intraday_tick_switch_ratio",
                "intraday_last_three_odd_ratio",
                "intraday_latest_parity_streak",
                "intraday_latest_vs_vwap_pct",
            }.issubset(original.feature_columns)
        )

    def test_includes_bar_ending_exactly_at_cutoff(self):
        source = make_intraday_frame(days=1)
        starts_at_1500 = (
            source["timestamp"].dt.time == pd.Timestamp("15:00:00").time()
        )
        source.loc[starts_at_1500, "timestamp"] += pd.Timedelta(minutes=15)
        source = validate_intraday_frame(source, timezone="Asia/Bangkok")

        result = build_intraday_features(
            source,
            settings=self.settings,
            cutoff=self.cutoff,
        )

        self.assertTrue((result.audit["usable_rows"] == 2).all())
        self.assertTrue(
            (
                result.audit["last_bar_end"].dt.time
                == pd.Timestamp("15:45:00").time()
            ).all()
        )

    def test_optional_overnight_gap_uses_previous_close_and_first_open(self):
        source = validate_intraday_frame(
            make_intraday_frame(), timezone="Asia/Bangkok"
        )
        intraday = build_intraday_features(
            source,
            settings=self.settings,
            cutoff=self.cutoff,
        )
        daily_frame = intraday.frame[["symbol", "trade_date"]].copy()
        daily_frame["target"] = 0
        daily_frame["previous_close"] = 49.50
        daily = FeatureSet(
            frame=daily_frame,
            feature_columns=("previous_close",),
            dropped_warmup_rows=0,
        )

        disabled, _ = combine_daily_and_intraday_features(daily, intraday)
        enabled, _ = combine_daily_and_intraday_features(
            daily,
            intraday,
            include_overnight_gap_feature=True,
        )

        self.assertNotIn("overnight_gap_pct", disabled.feature_columns)
        self.assertIn("overnight_gap_pct", enabled.feature_columns)
        expected = (
            enabled.frame["intraday_first_open"]
            / enabled.frame["previous_close"]
            - 1.0
        )
        np.testing.assert_allclose(
            enabled.frame["overnight_gap_pct"].to_numpy(),
            expected.to_numpy(),
            rtol=0,
            atol=0,
        )

    def test_rejects_unapproved_bar_contract_even_when_constructed_directly(self):
        source = validate_intraday_frame(
            make_intraday_frame(), timezone="Asia/Bangkok"
        )
        with self.assertRaisesRegex(ValueError, "30-minute"):
            build_intraday_features(
                source,
                settings=replace(self.settings, bar_minutes=15),
                cutoff=self.cutoff,
            )
        with self.assertRaisesRegex(ValueError, "start of each bar"):
            build_intraday_features(
                source,
                settings=replace(self.settings, timestamp_semantics="end"),
                cutoff=self.cutoff,
            )

    def test_refuses_unapproved_intraday_availability(self):
        source = validate_intraday_frame(
            make_intraday_frame(), timezone="Asia/Bangkok"
        )
        settings = IntradaySettings(enabled=True, availability_approved=False)
        with self.assertRaisesRegex(ValueError, "availability is not approved"):
            build_intraday_features(source, settings=settings, cutoff=self.cutoff)


if __name__ == "__main__":
    unittest.main()
