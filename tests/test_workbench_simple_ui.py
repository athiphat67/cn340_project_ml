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


def _attempt(attempt_id, made, temporal="ROUND_AS_OF"):
    return {"attempt_id": attempt_id, "prediction_output_at": made, "temporal_classification": temporal,
            "output": {"label": "Up"}}


DEADLINE = "2026-12-14T09:30:00+07:00"


class AutoSelectTests(unittest.TestCase):
    def test_best_attempt_prefers_on_time_then_complete_then_newest(self):
        early = _attempt("early", "2026-12-14T09:16:00+07:00", "PRELIMINARY")
        complete = _attempt("complete", "2026-12-14T09:25:00+07:00")
        late = _attempt("late", "2026-12-14T09:40:00+07:00", "LATE_ROUND_AS_OF")
        pick = lambda *attempts: workbench.best_attempt({"deadline_at": DEADLINE, "attempts": list(attempts)})["attempt_id"]
        self.assertEqual(pick(late, complete, early), "complete")
        self.assertEqual(pick(late, early), "early")          # on time beats late, even if preliminary
        self.assertEqual(pick(late), "late")                  # every slot still gets a prediction
        newer_early = _attempt("newer_early", "2026-12-14T09:18:00+07:00", "PRELIMINARY")
        self.assertEqual(pick(early, newer_early), "newer_early")
        self.assertIsNone(workbench.best_attempt({"deadline_at": DEADLINE, "attempts": []}))

    def test_auto_select_replaces_auto_choice_and_keeps_user_choice(self):
        early = _attempt("early", "2026-12-14T09:16:00+07:00", "PRELIMINARY")
        complete = _attempt("complete", "2026-12-14T09:25:00+07:00")
        slots = [
            {"round": "morning", "task": "task2", "symbol": "ADVANC", "deadline_at": DEADLINE,
             "current": {"attempt_id": "early", "revision_no": 1, "selected_by": "auto"}, "attempts": [complete, early]},
            {"round": "morning", "task": "task2", "symbol": "KBANK", "deadline_at": DEADLINE,
             "current": {"attempt_id": "early", "revision_no": 2, "selected_by": "user"}, "attempts": [complete, early]},
            {"round": "morning", "task": "task3", "symbol": "ADVANC", "deadline_at": DEADLINE,
             "current": None, "attempts": [complete, early]},
            {"round": "morning", "task": "task3", "symbol": "KBANK", "deadline_at": DEADLINE,
             "current": {"attempt_id": "complete", "revision_no": 1, "selected_by": "auto"}, "attempts": [complete, early]},
            {"round": "morning", "task": "task2", "symbol": "ADVANC", "deadline_at": DEADLINE, "current": None, "attempts": []},
        ]
        with mock.patch.object(workbench, "candidate_choices", return_value={"slots": slots}), \
             mock.patch.object(workbench, "select_candidate", side_effect=lambda *a, **k: {"attempt_id": a[4]}) as select:
            result = workbench.auto_select_best("2026-12-14", "morning")
        self.assertEqual(result, [{"attempt_id": "complete"}, {"attempt_id": "complete"}])
        self.assertEqual(select.call_args_list, [
            mock.call("2026-12-14", "morning", "task2", "ADVANC", "complete", 1, confirm=True, selected_by="auto"),
            mock.call("2026-12-14", "morning", "task3", "ADVANC", "complete", 0, confirm=True, selected_by="auto"),
        ])

    def test_back_to_automatic_selects_the_best_attempt_as_auto(self):
        slot = {"round": "morning", "task": "task2", "symbol": "KBANK", "deadline_at": DEADLINE,
                "current": {"attempt_id": "early", "revision_no": 2, "selected_by": "user"},
                "attempts": [_attempt("complete", "2026-12-14T09:25:00+07:00"),
                             _attempt("early", "2026-12-14T09:16:00+07:00", "PRELIMINARY")]}
        with mock.patch.object(workbench, "candidate_choices", return_value={"slots": [slot]}), \
             mock.patch.object(workbench, "select_candidate", return_value={"ok": True}) as select:
            workbench.restore_automatic("2026-12-14", "morning", "task2", "KBANK")
        select.assert_called_once_with("2026-12-14", "morning", "task2", "KBANK", "complete", 2,
                                       confirm=True, selected_by="auto")

    def test_select_candidate_records_who_chose(self):
        statements = []
        event = json.dumps({"revision_no": 1, "selected_by": "user"})
        with mock.patch.object(workbench, "ensure_schema", lambda: None), \
             mock.patch.object(workbench, "_psql", lambda sql: statements.append(sql) or event):
            workbench.select_candidate("2026-12-14", "morning", "task2", "KBANK",
                                       "2e5971ea-1f78-4dee-a904-18f1307fb5ff", 0, confirm=True)
        self.assertIn("current_by is distinct from 'user'", statements[0])
        self.assertIn(",'user' from public.workbench_attempts", statements[0])
        with self.assertRaises(ValueError):
            workbench.select_candidate("2026-12-14", "morning", "task2", "KBANK",
                                       "2e5971ea-1f78-4dee-a904-18f1307fb5ff", 0, confirm=True, selected_by="bot")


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
