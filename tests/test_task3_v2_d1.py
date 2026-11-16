import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from src.task3.versions2.v2_05_features import (
    BUNDLES,
    PREDICTIVE_FEATURES,
    AnchorContractError,
    build_feature_frame,
    effective_bundles,
    feature_registry,
    load_hypotheses,
    tick_grid_report,
    tick_size,
    validate_hypotheses,
    validate_registry,
)

BANGKOK = ZoneInfo("Asia/Bangkok")
REPO = Path(__file__).resolve().parents[1]
LABELS = ["09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "13:30", "14:00", "14:30", "15:00"]


def day_bars(symbol: str, day: date, closes: list[float]) -> pd.DataFrame:
    """One synthetic symbol-day whose last bar_end is the 15:30 anchor."""
    rows = []
    for label, close in zip(LABELS, closes, strict=True):
        start = datetime.fromisoformat(f"{day.isoformat()}T{label}").replace(tzinfo=BANGKOK)
        rows.append({"timestamp": start, "bar_end": start + timedelta(minutes=30),
                     "trade_date": day, "symbol": symbol, "open": close, "high": close,
                     "low": close, "close": close})
    return pd.DataFrame(rows)


def synthetic_inputs(days: int = 40, symbol: str = "KBANK", drift: float = 0.5):
    bars, prev_rows, label_rows = [], [], []
    day = date(2025, 1, 1)
    previous_close = None
    for index in range(days):
        base = 150.0 + drift * index
        closes = [base + 0.5 * (position % 3) for position in range(len(LABELS))]
        bars.append(day_bars(symbol, day, closes))
        official = closes[-1] + (0.5 if index % 2 else -0.5)
        label_rows.append({"symbol": symbol, "trade_date": day, "official_close": official})
        prev_rows.append({"symbol": symbol, "trade_date": day,
                          "prev_official_close": previous_close if previous_close is not None else official,
                          "prev_gap_days": 1.0})
        previous_close = official
        day += timedelta(days=1)
    return (pd.concat(bars, ignore_index=True), pd.DataFrame(prev_rows), pd.DataFrame(label_rows))


class TickTableTests(unittest.TestCase):
    def test_every_band_boundary(self):
        for price, expected in ((1.99, 0.01), (2.0, 0.02), (4.99, 0.02), (5.0, 0.05),
                                (9.99, 0.05), (10.0, 0.10), (24.99, 0.10), (25.0, 0.25),
                                (99.99, 0.25), (100.0, 0.50), (199.99, 0.50), (200.0, 1.00),
                                (399.99, 1.00), (400.0, 2.00), (1588.22, 2.00)):
            self.assertEqual(tick_size(price), expected, price)

    def test_tick_size_rejects_impossible_prices(self):
        for bad in (0.0, -1.0, float("nan")):
            with self.assertRaises(ValueError):
                tick_size(bad)

    def test_grid_report_is_a_tripwire_for_a_wrong_table(self):
        on_grid = tick_grid_report(pd.Series([150.0, 150.5, 199.5]))
        self.assertTrue(on_grid["on_grid"])
        self.assertEqual(on_grid["off_grid_prices"], 0)
        # 150.25 is not a multiple of the 0.50 tick the table claims for that band
        off_grid = tick_grid_report(pd.Series([150.0, 150.25]))
        self.assertFalse(off_grid["on_grid"])
        self.assertEqual(off_grid["off_grid_prices"], 1)


class RegistryTests(unittest.TestCase):
    def test_repository_hypotheses_and_registry_validate(self):
        hypotheses = load_hypotheses(REPO)
        self.assertEqual(validate_hypotheses(hypotheses)["status"], "PASS")
        entries = feature_registry(REPO)
        self.assertEqual(validate_registry(entries, hypotheses)["status"], "PASS")
        self.assertEqual(sorted(entry["name"] for entry in entries), PREDICTIVE_FEATURES)

    def test_a_card_that_explains_a_correlation_is_rejected(self):
        record = dict(load_hypotheses(REPO)[0])
        record["mechanism"] = dict(record["mechanism"])
        record["mechanism"]["agent"] = "unknown, but the correlation is high on train"
        report = validate_hypotheses([record])
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("explains a correlation" in problem for problem in report["problems"]))

    def test_registry_rejects_an_oversized_f4(self):
        hypotheses = load_hypotheses(REPO)
        entries = feature_registry(REPO)
        entries.append({**entries[-1], "name": "extra_f4_feature", "bundle": "F4"})
        report = validate_registry(entries, hypotheses)
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["checks"]["f4_capped_at_four_features"])


class FeatureBuildTests(unittest.TestCase):
    def test_gap_state_uses_only_past_gaps(self):
        bars, prev_close, labels = synthetic_inputs()
        frame = build_feature_frame(bars, prev_close, labels, sample_start=date(2025, 1, 1))
        mutated = labels.copy()
        target = frame["trade_date"].iloc[-1]
        mutated.loc[mutated["trade_date"] == target, "official_close"] += 25.0
        after = build_feature_frame(bars, prev_close, mutated, sample_start=date(2025, 1, 1))
        row_before = frame[frame["trade_date"] == target].iloc[0]
        row_after = after[after["trade_date"] == target].iloc[0]
        for name in PREDICTIVE_FEATURES:
            self.assertAlmostEqual(row_before[name], row_after[name], places=12, msg=name)
        # the same mutation does move the target it is supposed to move
        self.assertNotAlmostEqual(row_before["target_gap"], row_after["target_gap"])

    def test_zero_span_day_follows_the_division_by_zero_policy(self):
        flat = [150.0] * len(LABELS)
        bars = day_bars("KBANK", date(2025, 1, 1), flat)
        prev_close = pd.DataFrame([{"symbol": "KBANK", "trade_date": date(2025, 1, 1),
                                    "prev_official_close": 149.5, "prev_gap_days": 1.0}])
        labels = pd.DataFrame([{"symbol": "KBANK", "trade_date": date(2025, 1, 1),
                                "official_close": 150.0}])
        frame = build_feature_frame(bars, prev_close, labels, sample_start=date(2025, 1, 1),
                                    drop_incomplete=False)
        row = frame.iloc[0]
        self.assertEqual(row["pre_cutoff_range_pct"], 0.0)
        self.assertEqual(row["anchor_pos_in_range"], 0.5)
        self.assertEqual(row["range_ticks"], 0.0)
        self.assertEqual(row["last_bar_move_ticks"], 0.0)
        self.assertEqual(row["n_flat_bars_pre_cutoff"], len(LABELS) - 1)

    def test_anchor_contract_is_enforced_on_sample_days(self):
        bars, prev_close, labels = synthetic_inputs(days=3)
        truncated = bars[bars["timestamp"].dt.time != pd.Timestamp("15:00").time()]
        with self.assertRaises(AnchorContractError):
            build_feature_frame(truncated, prev_close, labels, sample_start=date(2025, 1, 1))

    def test_tick_denominated_features_follow_the_price_band(self):
        low = build_feature_frame(*synthetic_inputs(days=3, drift=0.0), sample_start=date(2025, 1, 1),
                                  drop_incomplete=False)
        bars, prev_close, labels = synthetic_inputs(days=3, drift=0.0)
        for column in ("open", "high", "low", "close"):
            bars[column] = bars[column] + 150.0          # 150 -> 300 crosses into the 1.00 band
        high = build_feature_frame(bars, prev_close, labels, sample_start=date(2025, 1, 1),
                                   drop_incomplete=False)
        self.assertEqual(low["tick_size_used"].iloc[0], 0.50)
        self.assertEqual(high["tick_size_used"].iloc[0], 1.00)
        self.assertAlmostEqual(high["range_ticks"].iloc[0], low["range_ticks"].iloc[0] / 2)


class DemotionTests(unittest.TestCase):
    def test_a_demoted_feature_leaves_every_bundle(self):
        bundles = effective_bundles(["range_ticks", "n_flat_bars_pre_cutoff"])
        for name, columns in bundles.items():
            self.assertNotIn("range_ticks", columns, name)
            self.assertNotIn("n_flat_bars_pre_cutoff", columns, name)
        self.assertEqual(len(bundles["BUNDLE_F4"]), len(BUNDLES["BUNDLE_F4"]) - 2)
        self.assertEqual(len(bundles["BUNDLE_FOCUS"]), len(BUNDLES["BUNDLE_FOCUS"]) - 2)
        # bundles that never held the feature are untouched
        self.assertEqual(bundles["BUNDLE_F3"], BUNDLES["BUNDLE_F3"])


if __name__ == "__main__":
    unittest.main()
