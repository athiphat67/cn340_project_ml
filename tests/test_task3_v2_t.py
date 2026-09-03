import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd

from src.task3.versions2.v2_12_evaluate import (
    FORBIDDEN_PREDICTION_COLUMNS,
    REQUIRED_LIMITATIONS,
    SLICE_ORDER,
    Released,
    SealError,
    assert_strict_order,
    batch_metrics,
    prediction_actual_key_parity,
    prediction_only_frame,
    render_final_report,
    slice_analysis,
)


def sample_rows(days: int = 12) -> pd.DataFrame:
    rows = []
    for symbol, base in (("ADVANC", 200.0), ("KBANK", 100.0)):
        for index in range(days):
            anchor = base + float(index % 3)
            gap = [0.0, 0.5, -0.5][index % 3]
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": date(2026, 5, 20) + timedelta(days=index),
                    "last_eligible_close": anchor,
                    "pre_cutoff_realized_vol": 0.001 * (index + 1),
                    "n_eligible_bars": 9 + index % 3,
                    "has_bar_1330": index % 2,
                    "prev_gap_days": 1 + index % 4,
                    "last_bar_move_ticks": float(index % 4),
                    "n_flat_bars_pre_cutoff": float(index % 7),
                    "official_close": anchor + gap,
                    "target_gap": gap,
                }
            )
    return pd.DataFrame(rows)


def manifest() -> dict:
    return {
        "primary": {
            "ADVANC": {"feature_bundle": "BUNDLE_F0"},
            "KBANK": {"feature_bundle": "BUNDLE_FOCUS"},
        }
    }


def definitions() -> dict:
    terciles = {"ADVANC": [0.004, 0.008], "KBANK": [0.004, 0.008]}
    p90 = {"ADVANC": 1.0, "KBANK": 1.0}
    return {
        "by_symbol": {"column": "symbol", "kind": "categorical"},
        "by_period": {"column": "trade_date", "kind": "month"},
        "by_volatility": {
            "column": "pre_cutoff_realized_vol",
            "kind": "tercile",
            "thresholds_per_symbol": terciles,
        },
        "by_n_bars": {"column": "n_eligible_bars", "kind": "categorical"},
        "by_missing_label": {"column": "has_bar_1330", "kind": "categorical"},
        "by_prev_gap": {"column": "prev_gap_days", "kind": "bins"},
        "by_gap_sign": {"column": "target_gap", "kind": "sign"},
        "by_large_gap": {
            "column": "target_gap",
            "kind": "abs_over_threshold",
            "thresholds_per_symbol": p90,
        },
        "by_last_bar_move": {"column": "last_bar_move_ticks", "kind": "abs_ticks"},
        "by_quiet_day": {
            "column": "n_flat_bars_pre_cutoff",
            "kind": "at_or_above_median",
            "thresholds_per_symbol": {"ADVANC": 4.0, "KBANK": 4.0},
        },
        "by_index_event": {"column": None, "kind": "unavailable", "note": "not pinned"},
    }


class SealOrderingTests(unittest.TestCase):
    def test_strict_order_accepts_s_before_h_before_a(self):
        assert_strict_order(
            "2026-08-30T10:00:00.000001Z",
            "2026-08-30T10:00:00.000002Z",
            "2026-08-30T10:00:00.000003Z",
        )

    def test_equal_timestamp_is_a_protocol_error(self):
        with self.assertRaises(SealError):
            assert_strict_order(
                "2026-08-30T10:00:00Z",
                "2026-08-30T10:00:00Z",
                "2026-08-30T10:00:01Z",
            )


class PredictionArtifactTests(unittest.TestCase):
    def test_b1_prediction_artifact_contains_no_actual_or_target(self):
        rows = sample_rows().drop(columns=["official_close", "target_gap"])
        released = {
            symbol: Released(symbol, "B1", ["last_eligible_close"])
            for symbol in ("ADVANC", "KBANK")
        }
        output = prediction_only_frame(rows, released, manifest())
        self.assertFalse(FORBIDDEN_PREDICTION_COLUMNS & set(output.columns))
        self.assertTrue(np.array_equal(output["predicted_gap"], np.zeros(len(output))))
        np.testing.assert_array_equal(
            output["predicted_close"], output["last_eligible_close"]
        )
        self.assertFalse(output.duplicated(["symbol", "trade_date"]).any())

    def test_b1_metrics_are_exactly_the_same_as_the_baseline(self):
        rows = sample_rows().query("symbol == 'KBANK'").copy()
        rows["predicted_gap"] = 0.0
        rows["predicted_close"] = rows["last_eligible_close"]
        result = batch_metrics(rows, 0.5)
        self.assertEqual(result["skill_vs_b1"], 0.0)
        self.assertEqual(result["bootstrap"]["ci_low"], 0.0)
        self.assertEqual(result["bootstrap"]["ci_high"], 0.0)

    def test_key_parity_does_not_require_all_daily_labels_to_be_predictions(self):
        predictions = sample_rows().drop(columns=["official_close", "target_gap"])
        scored = sample_rows()
        extra_daily_label = pd.DataFrame(
            [{"symbol": "KBANK", "trade_date": date(2026, 6, 20), "official_close": 99.0}]
        )
        self.assertTrue(prediction_actual_key_parity(predictions, scored))
        self.assertGreater(len(pd.concat([scored, extra_daily_label])), len(predictions))


class FrozenSliceTests(unittest.TestCase):
    def test_only_the_eleven_frozen_slices_are_reported_with_counts(self):
        rows = sample_rows()
        rows["predicted_gap"] = 0.0
        rows["predicted_close"] = rows["last_eligible_close"]
        result = slice_analysis(rows, definitions(), {"ADVANC": 1.0, "KBANK": 1.0})
        self.assertEqual(tuple(result), SLICE_ORDER)
        self.assertEqual(result["by_symbol"]["ADVANC"]["n"], 12)
        self.assertEqual(result["by_index_event"]["KBANK"]["status"], "UNAVAILABLE")
        self.assertIn("interpretation", result["by_period"]["ADVANC"]["2026-05"])

    def test_post_hoc_slice_is_rejected(self):
        rows = sample_rows()
        rows["predicted_gap"] = 0.0
        rows["predicted_close"] = rows["last_eligible_close"]
        changed = definitions()
        changed["post_hoc_slice"] = {"column": "target_gap", "kind": "sign"}
        with self.assertRaises(SealError):
            slice_analysis(rows, changed, {"ADVANC": 1.0, "KBANK": 1.0})


class ReportTests(unittest.TestCase):
    def test_final_report_carries_all_required_limitations(self):
        rows = sample_rows().query("symbol == 'ADVANC'").copy()
        rows["predicted_gap"] = 0.0
        rows["predicted_close"] = rows["last_eligible_close"]
        metric = batch_metrics(rows, 1.0)
        final = {
            "metrics": {
                symbol: {"released_model": "B1", **metric}
                for symbol in ("ADVANC", "KBANK")
            },
            "pre_test_audit": {"hard_checks_passed": 29, "hard_checks_total": 29},
            "ordering": {"sealed_at": "S", "hashed_at": "H", "accessed_at": "A"},
            "predictions_sha256": "abc",
        }
        decisions = {
            symbol: {"validation": {"skill_vs_b1": -0.1}}
            for symbol in ("ADVANC", "KBANK")
        }
        report = render_final_report(final, decisions, ["last_bar_move_ticks"])
        self.assertEqual(len(REQUIRED_LIMITATIONS), 23)
        for limitation in REQUIRED_LIMITATIONS:
            self.assertIn(limitation, report)
        self.assertIn("ไม่มีการ retune", report)


if __name__ == "__main__":
    unittest.main()
