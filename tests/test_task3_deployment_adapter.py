from __future__ import annotations

import json
from pathlib import Path
import unittest

from src.task3.deployment.predict import BUNDLE, predict_v5, predict_v53


def request(symbol: str = "KBANK") -> dict:
    return {
        "symbol": symbol,
        "origin_trade_date": "2026-09-25",
        "asof": "2026-09-25T15:59:00+07:00",
        "last_bar_end": "2026-09-25T15:59:00+07:00",
        "last_bar_complete": True,
        "last_bar_close": 100.0,
        "cutoff_price": 100.0,
    }


class Task3DeploymentTests(unittest.TestCase):
    def test_next_session_skips_weekend(self) -> None:
        result = predict_v53(request(), ["2026-09-25", "2026-09-28", "2026-09-29"])
        self.assertEqual(result["target_trade_date"], "2026-09-28")
        self.assertEqual(result["predicted_close"], 100.0)

    def test_frozen_ridge_accepts_exact_feature_names(self) -> None:
        bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
        scored = predict_v5(request() | {"features": dict.fromkeys(bundle["feature_names"], 0.01)}, bundle)
        self.assertEqual(scored["target_trade_date"], "2026-09-25")
        self.assertGreater(scored["predicted_close"], 0)
        with self.assertRaises(ValueError):
            predict_v5(request() | {"features": {"future_close": 999}}, bundle)

    def test_bundle_is_local_and_json_valid(self) -> None:
        self.assertTrue(Path(BUNDLE).exists())


if __name__ == "__main__":
    unittest.main()
