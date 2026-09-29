from __future__ import annotations

import unittest

from src.live_fetcher.prediction.prediction_adapter import (
    PredictionAdapterError,
    blocked_prediction_and_audit,
    prediction_and_audit,
    release_for,
)


TIMING = {
    "source": "oanor_set",
    "target_trade_date": "2026-09-28",
    "scheduled_at": "2026-09-28T15:55:00+07:00",
    "deadline_at": "2026-09-28T16:00:00+07:00",
    "feature_cutoff_at": "2026-09-28T15:45:00+07:00",
    "issued_at": "2026-09-28T15:56:00+07:00",
}


class PredictionAdapterTests(unittest.TestCase):
    def test_shared_release_matrix_keeps_frozen_task3_next_day_cutoff(self) -> None:
        release = release_for("task3", "next_day")
        self.assertEqual(release.feature_cutoff.isoformat(), "15:59:00")
        self.assertTrue(release.strict_before_1600)
        self.assertEqual(release.model_version, "task3-v5.3-next-day-b0")

    def test_task1_uses_probability_odd(self) -> None:
        row, audit = prediction_and_audit(
            "task1", "intraday",
            {"symbol": "KBANK", "predicted_label": "Odd", "probability_odd": 0.6},
            **TIMING,
        )
        self.assertEqual(row["prediction_label"], "Odd")
        self.assertEqual(row["prediction_probability"], 0.6)
        self.assertIsNone(row["prediction_value"])
        self.assertEqual(row["status"], "PREDICTED")
        self.assertEqual(row["prediction_source"], "peer_model")
        self.assertEqual(row["input_quality"], "healthy")
        self.assertEqual(audit["quality_status"], "PASS")

    def test_task2_pre_deadline_is_explicitly_degraded(self) -> None:
        with self.assertRaisesRegex(PredictionAdapterError, "artifact is unavailable"):
            prediction_and_audit(
                "task2", "intraday",
                {"symbol": "ADVANC", "label": "Up", "probability_up": 0.6},
                **dict(TIMING, feature_cutoff_at="2026-09-28T15:50:00+07:00"),
            )

    def test_task3_uses_prediction_value_not_probability(self) -> None:
        row, _ = prediction_and_audit(
            "task3", "next_day",
            {"symbol": "KBANK", "predicted_close": 170.5},
            **dict(
                TIMING,
                feature_cutoff_at="2026-09-28T15:59:00+07:00",
                scheduled_at="2026-09-28T15:59:00+07:00",
                issued_at="2026-09-28T15:59:20+07:00",
            ),
        )
        self.assertEqual(row["prediction_value"], 170.5)
        self.assertIsNone(row["prediction_label"])
        self.assertIsNone(row["prediction_probability"])

    def test_release_cutoff_cannot_be_changed_by_the_caller(self) -> None:
        with self.assertRaises(PredictionAdapterError):
            prediction_and_audit(
                "task3", "intraday",
                {"symbol": "KBANK", "predicted_close": 170.5},
                **TIMING,
            )

    def test_missing_task1_next_day_artifact_is_blocked(self) -> None:
        row, audit = blocked_prediction_and_audit(
            "task1", "next_day", "KBANK",
            **TIMING,
            error_message="Frozen Task 1 next-day artifact was not supplied",
        )
        self.assertEqual(row["status"], "BLOCKED")
        self.assertNotIn("prediction_label", row)
        self.assertEqual(audit["quality_status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
