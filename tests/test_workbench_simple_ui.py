import json
from pathlib import Path
import unittest
from unittest import mock

from src.live_fetcher.operations import reason_text, workbench

ROOT = Path(__file__).resolve().parents[1]


class ReasonTextTests(unittest.TestCase):
    def test_known_codes_become_thai_and_unknown_stay_raw(self):
        self.assertIn("^GSPC", reason_text.describe("input_coverage_missing:^GSPC"))
        self.assertIn("under 90% real bars", reason_text.describe("outside_training_gate:too_few_observed"))
        self.assertEqual(reason_text.describe("brand_new_code:x"), "brand_new_code:x")
        self.assertIsNone(reason_text.describe(None))


class AutoSelectTests(unittest.TestCase):
    def test_selects_latest_only_for_slots_without_candidate(self):
        slots = [
            {"round": "morning", "task": "task2", "symbol": "ADVANC", "current": None,
             "attempts": [{"attempt_id": "new"}, {"attempt_id": "old"}]},
            {"round": "morning", "task": "task2", "symbol": "KBANK", "current": {"attempt_id": "kept"},
             "attempts": [{"attempt_id": "newer"}]},
            {"round": "morning", "task": "task3", "symbol": "ADVANC", "current": None, "attempts": []},
        ]
        with mock.patch.object(workbench, "candidate_choices", return_value={"slots": slots}), \
             mock.patch.object(workbench, "select_candidate", side_effect=lambda *a, **k: {"attempt_id": a[4]}) as select:
            result = workbench.auto_select_latest("2026-12-11", "morning")
        self.assertEqual(result, [{"attempt_id": "new"}])
        select.assert_called_once_with("2026-12-11", "morning", "task2", "ADVANC", "new", 0, confirm=True)


class SimplePageTests(unittest.TestCase):
    def test_predictions_page_has_one_primary_flow(self):
        page = (ROOT / "public/index.html").read_text()
        for removed in ('id="wb-fetch"', 'id="wb-one-click"', 'id="wb-run"'):
            self.assertNotIn(removed, page)
        self.assertIn('id="wb-backfill-status"', page)
        self.assertIn('>Predict</button>', page)
        self.assertIn('Developer options', page)
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn("auto_select:true", app)
        self.assertIn("/api/workbench/backfill-status", app)

    def test_backfill_status_endpoint(self):
        from src.live_fetcher.operations import auto_backfill
        from src.live_fetcher.operations.server import Application
        app = Application(object(), None, "fetch-secret")
        with mock.patch.dict(auto_backfill.STATUS, {"state": "PASS", "finished_at": "x"}, clear=True), \
             mock.patch.dict("os.environ", {"CN340_LOCAL_WORKBENCH": "1", "CN340_AUTO_BACKFILL": "1"}):
            status, _, body = app.handle("GET", "/api/workbench/backfill-status", {})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"enabled": True, "state": "PASS", "finished_at": "x"})
