from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from src.live_fetcher.operations.server import Application


ROOT = Path(__file__).resolve().parents[1]


class DashboardTests(unittest.TestCase):
    def test_local_root_serves_the_vercel_dashboard_file(self) -> None:
        app = Application(object(), lambda: {}, "secret")
        status, content_type, body = app.handle("GET", "/", {})

        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/html; charset=utf-8")
        self.assertEqual(body, (ROOT / "public" / "index.html").read_bytes())

    def test_local_server_exposes_dashboard_api_aliases(self) -> None:
        class Storage:
            def health_rows(self):
                return [], {"5m": [], "10m": [], "30m": []}

            def prediction_rows(self, **_kwargs):
                return []

        app = Application(Storage(), lambda: {}, "secret")
        health_status, _, _ = app.handle("GET", "/api/health", {})
        with patch("api.predictions.observe_prediction_slots", return_value={"slot_manifest": []}):
            prediction_status, content_type, body = app.handle(
                "GET", "/api/predictions?origin_date=2026-09-28&source=mt5_manual", {},
            )

        self.assertEqual(health_status, 200)
        self.assertEqual(prediction_status, 200)
        self.assertEqual(content_type, "application/json; charset=utf-8")
        self.assertIn(b'"predictions":[]', body)

    def test_dashboard_renders_state_provenance_and_quality_without_verification_claim(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()

        self.assertIn("row.display_kind||'UNKNOWN'", page)
        self.assertIn("if(!slots.length)slotNode.textContent=`สถานะช่องผลลัพธ์: UNKNOWN", page)
        self.assertIn("สถานะช่องผลลัพธ์: STALE", page)
        for field in ("execution_mode", "run_id", "input_quality", "origin_trade_date", "target_trade_date",
                      "real_model_accuracy_eligible", "quality_flags", "expected_observations", "Replay dry-run"):
            self.assertIn(field, page)
        self.assertIn("ไม่ใช่การยืนยัน production", page)
        self.assertIn("quality flags unavailable", page)
        self.assertIn("quality.textContent=info.available?", page)
        self.assertNotIn("row.innerHTML=`<span>${item}</span>", page)
        self.assertIn("scheduled slots", page)
        self.assertIn("observation only · no scheduled obligation", page)
        self.assertIn("manifest.schedule_applicable", page)


if __name__ == "__main__":
    unittest.main()
