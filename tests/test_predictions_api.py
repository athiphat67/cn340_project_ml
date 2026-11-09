from __future__ import annotations

import unittest
from unittest.mock import ANY, patch

from api.predictions import handler
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage


class PredictionsApiTests(unittest.TestCase):
    def test_latest_revision_and_delivery_time(self) -> None:
        class Storage:
            def prediction_rows(self, **_kwargs):
                base = {
                    "symbol": "ADVANC", "task": "task2", "source": "oanor_set",
                    "origin_trade_date": "2026-09-28", "target_trade_date": "2026-09-28",
                    "prediction_horizon": "intraday",
                    "issued_at": "2026-09-28T15:59:00+07:00",
                    "feature_cutoff_at": "2026-09-28T15:45:00+07:00",
                    "deadline_at": "2026-09-28T16:00:00+07:00",
                }
                return [
                    {**base, "revision_no": 0, "created_at": "2026-09-28T15:59:20+07:00"},
                    {**base, "revision_no": 1, "created_at": "2026-09-28T16:00:02+07:00"},
                    {**base, "task": "task1", "revision_no": 2,
                     "created_at": "2026-09-28T15:59:30+07:00"},
                ]

        request = object.__new__(handler)
        request.path = "/api/predictions?date=2026-09-28"
        with patch("api.predictions.make_storage", return_value=Storage()), \
                patch("api.predictions.observe_prediction_slots", return_value={"slot_manifest": []}), \
                patch("api.predictions.send_json") as send:
            request.do_GET()
        status, payload = send.call_args.args[1:]
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["predictions"]), 1)
        self.assertEqual(payload["predictions"][0]["revision_no"], 1)
        self.assertEqual(payload["predictions"][0]["task"], "task2")
        self.assertFalse(payload["predictions"][0]["persisted_before_deadline"])
        self.assertEqual(payload["predictions"][0]["prediction_type"], "intraday")
        self.assertIsNone(payload["slot_manifest_observed_at"])
        self.assertEqual(payload["slot_manifest"], [])

    def test_filters_origin_and_source_without_changing_legacy_target_date(self) -> None:
        class Storage:
            kwargs = None

            def prediction_rows(self, **kwargs):
                self.kwargs = kwargs
                return []

        request = object.__new__(handler)
        storage = Storage()
        request.path = "/api/predictions?date=2026-09-29&origin_date=2026-09-28&source=mt5_manual"
        with patch("api.predictions.make_storage", return_value=storage), \
                patch("api.predictions.observe_prediction_slots", return_value={"slot_manifest": []}), \
                patch("api.predictions.send_json"):
            request.do_GET()
        self.assertEqual(storage.kwargs["target_trade_date"], "2026-09-29")
        self.assertEqual(storage.kwargs["origin_trade_date"], "2026-09-28")
        self.assertEqual(storage.kwargs["source"], "mt5_manual")

    def test_default_manifest_is_oanor_only_while_prediction_rows_include_all_sources(self) -> None:
        class Storage:
            kwargs = None

            def prediction_rows(self, **kwargs):
                self.kwargs = kwargs
                return []

        storage = Storage()
        request = object.__new__(handler)
        request.path = "/api/predictions"
        observed = {
            "slot_manifest_observed_at": "2026-09-29T10:00:00+07:00",
            "slot_manifest": [{"target_trade_date": "2026-09-29", "slots": []}],
        }
        with patch("api.predictions.make_storage", return_value=storage), \
                patch("api.predictions.observe_prediction_slots", return_value=observed) as observe, \
                patch("api.predictions.send_json") as send:
            request.do_GET()

        self.assertIsNone(storage.kwargs["source"])
        observe.assert_called_once_with(storage, input_source="oanor_set")
        manifest = send.call_args.args[2]["slot_manifest"][0]
        self.assertEqual(manifest["source"], "oanor_set")
        self.assertTrue(manifest["schedule_applicable"])

    def test_manual_source_manifest_is_labeled_unscheduled(self) -> None:
        class Storage:
            def prediction_rows(self, **_kwargs):
                return []

        request = object.__new__(handler)
        request.path = "/api/predictions?source=mt5_manual"
        observed = {
            "slot_manifest": [{"target_trade_date": "2026-09-29", "slots": [
                {"origin_trade_date": "2026-09-28", "state": "UNKNOWN"},
            ], "missed_semantics": "manual recovery has no scheduled slot; absence is unknown"}],
        }
        with patch("api.predictions.make_storage", return_value=Storage()), \
                patch("api.predictions.observe_prediction_slots", return_value=observed) as observe, \
                patch("api.predictions.send_json") as send:
            request.do_GET()

        observe.assert_called_once_with(ANY, input_source="mt5_manual")
        manifest = send.call_args.args[2]["slot_manifest"][0]
        self.assertEqual(manifest["source"], "mt5_manual")
        self.assertFalse(manifest["schedule_applicable"])
        self.assertEqual(manifest["slots"][0]["state"], "UNKNOWN")

    def test_unsupported_source_filter_is_rejected(self) -> None:
        request = object.__new__(handler)
        request.path = "/api/predictions?source=mock_provider"
        with patch("api.predictions.make_storage") as make_storage, \
                patch("api.predictions.send_json") as send:
            request.do_GET()
        self.assertEqual(send.call_args.args[1], 400)
        self.assertEqual(send.call_args.args[2]["error"], "Invalid prediction source")
        make_storage.assert_not_called()

    def test_latest_revision_keeps_source_and_origin_identities_separate(self) -> None:
        rows = []
        for source, origin, revision in (
            ("oanor_set", "2026-09-28", 0),
            ("oanor_set", "2026-09-25", 0),
            ("mt5_manual", "2026-09-28", 0),
            ("mt5_manual", "2026-09-28", 1),
        ):
            rows.append({
                "source": source, "origin_trade_date": origin, "target_trade_date": "2026-09-29",
                "symbol": "ADVANC", "task": "task2", "prediction_horizon": "next_day",
                "revision_no": revision, "prediction_source": "baseline", "status": "PREDICTED",
                "issued_at": f"2026-09-28T15:{revision:02d}:00+07:00",
                "feature_cutoff_at": "2026-09-28T15:45:00+07:00",
                "deadline_at": "2026-09-29T09:30:00+07:00", "created_at": None,
                "prediction_audit": None,
            })

        class Storage:
            def prediction_rows(self, **_kwargs):
                return rows

        request = object.__new__(handler)
        request.path = "/api/predictions"
        with patch("api.predictions.make_storage", return_value=Storage()), \
                patch("api.predictions.observe_prediction_slots", return_value={"slot_manifest": []}), \
                patch("api.predictions.send_json") as send:
            request.do_GET()
        results = send.call_args.args[2]["predictions"]
        self.assertEqual(len(results), 3)
        self.assertEqual({(r["source"], r["origin_trade_date"], r["revision_no"]) for r in results}, {
            ("oanor_set", "2026-09-28", 0), ("oanor_set", "2026-09-25", 0),
            ("mt5_manual", "2026-09-28", 1),
        })
        self.assertTrue(all(r["persisted_before_deadline"] is None for r in results))
        self.assertTrue(all(r["prediction_audit"] is None for r in results))

    def test_display_kind_and_strict_eligibility_use_runner_predicate(self) -> None:
        base = {
            "source": "oanor_set", "origin_trade_date": "2026-09-28", "target_trade_date": "2026-09-28",
            "symbol": "ADVANC", "task": "task2", "prediction_horizon": "intraday", "revision_no": 0,
            "issued_at": "2026-09-28T15:59:00+07:00", "feature_cutoff_at": "2026-09-28T15:45:00+07:00",
            "deadline_at": "2026-09-28T16:00:00+07:00", "created_at": "2026-09-28T15:59:20+07:00",
            "input_quality": "healthy", "input_quality_details": {"execution_mode": "LIVE", "run_id": "r1"},
            "status": "PREDICTED", "prediction_source": "peer_model",
            "prediction_audit": {"quality_status": "PASS", "fallback_used": False, "deadline_met": True},
        }
        rows = [
            base,
            {**base, "source": "mt5_manual", "prediction_source": "baseline"},
            {**base, "origin_trade_date": "2026-09-25", "prediction_source": "fallback"},
            {**base, "source": "mt5_manual", "origin_trade_date": "2026-09-25",
             "status": "BLOCKED", "prediction_source": "fallback", "prediction_audit": None},
        ]

        class Storage:
            def prediction_rows(self, **_kwargs):
                return rows

        request = object.__new__(handler)
        request.path = "/api/predictions"
        manifests = {"slot_manifest": [{"target_trade_date": "2026-09-28", "slots": [
            {"origin_trade_date": "2026-09-28", "state": "MISSED"},
        ]}], "slot_manifest_observed_at": "2026-09-28T16:02:00+07:00"}
        with patch("api.predictions.make_storage", return_value=Storage()), \
                patch("api.predictions.observe_prediction_slots", return_value=manifests), \
                patch("api.predictions.send_json") as send:
            request.do_GET()
        payload = send.call_args.args[2]
        results = payload["predictions"]
        self.assertEqual({r["display_kind"] for r in results}, {"REAL_MODEL", "BASELINE", "FALLBACK", "BLOCKED"})
        self.assertEqual(sum(r["real_model_accuracy_eligible"] for r in results), 1)
        self.assertEqual(len(payload["slot_manifest"]), 1)
        self.assertIsNone(next(r for r in results if r["display_kind"] == "BLOCKED")["prediction_audit"])

    def test_history_view_applies_filters_pages_raw_revisions_and_skips_schedule_observation(self) -> None:
        class Storage:
            kwargs = None

            def prediction_rows(self, **kwargs):
                self.kwargs = kwargs
                rows = [
                    {"source": "oanor_set", "symbol": "ADVANC", "task": "task2",
                     "origin_trade_date": "2026-10-01", "target_trade_date": "2026-10-01",
                     "prediction_horizon": "intraday", "revision_no": index,
                     "issued_at": f"2026-10-01T10:0{index}:00+07:00", "feature_cutoff_at": None,
                     "deadline_at": None, "created_at": None, "prediction_source": "peer_model",
                     "status": "PREDICTED", "prediction_audit": None}
                    for index in range(3)
                ]
                return rows[kwargs.get("offset", 0):kwargs.get("offset", 0) + kwargs.get("limit", 120)]

        storage = Storage()
        request = object.__new__(handler)
        request.path = "/api/predictions?view=history&page=2&page_size=2&sort=asc&symbol=ADVANC&task=task2&prediction_type=intraday&model_version=model-a&issued_from=2026-10-01T00%3A00%3A00%2B07%3A00"
        with patch("api.predictions.make_storage", return_value=storage), \
                patch("api.predictions.observe_prediction_slots") as observe, \
                patch("api.predictions.send_json") as send:
            request.do_GET()
        status, payload = send.call_args.args[1:]
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["predictions"]), 1)
        self.assertEqual(payload["predictions"][0]["revision_no"], 2)
        self.assertEqual(payload["history"]["page"], 2)
        self.assertFalse(payload["history"]["has_more"])
        self.assertEqual(storage.kwargs["offset"], 2)
        self.assertEqual(storage.kwargs["filters"]["symbol"], "ADVANC")
        self.assertEqual(storage.kwargs["filters"]["model_version"], "model-a")
        self.assertEqual(storage.kwargs["filters"]["prediction_type"], "intraday")
        self.assertEqual(storage.kwargs["sort"], "asc")
        self.assertEqual(payload["history"]["sort"], "asc")
        observe.assert_not_called()

    def test_history_rejects_invalid_filters_and_bounds_page_size(self) -> None:
        request = object.__new__(handler)
        request.path = "/api/predictions?view=history&page_size=101"
        with patch("api.predictions.make_storage") as make_storage, patch("api.predictions.send_json") as send:
            request.do_GET()
        self.assertEqual(send.call_args.args[1], 400)
        make_storage.assert_not_called()

    def test_history_rejects_retired_task1_filter(self) -> None:
        request = object.__new__(handler)
        request.path = "/api/predictions?view=history&task=task1"
        with patch("api.predictions.make_storage") as make_storage, patch("api.predictions.send_json") as send:
            request.do_GET()
        self.assertEqual(send.call_args.args[1], 400)
        make_storage.assert_not_called()

    def test_storage_history_filters_precede_bounded_stable_page(self) -> None:
        storage = SupabaseStorage("https://example.invalid", "secret")
        with patch.object(storage, "_request", return_value=[]) as request:
            storage.prediction_rows(
                limit=51, offset=100, filters={
                    "symbol": "ADVANC", "task": "task2", "prediction_type": "intraday",
                    "model_version": "model-a", "prediction_source": "baseline",
                    "status": "PREDICTED", "issued_from": "2026-10-01T00:00:00+07:00",
                    "issued_to": "2026-10-01T23:59:59+07:00",
                }, include_audit=True,
            )
        args = request.call_args.kwargs
        query = dict(args["query"])
        self.assertEqual(request.call_args.args[1], "predictions")
        self.assertEqual(query["symbol"], "eq.ADVANC")
        self.assertEqual(query["task"], "eq.task2")
        self.assertEqual(query["prediction_horizon"], "eq.intraday")
        self.assertEqual(query["model_version"], "eq.model-a")
        self.assertEqual(query["and"], "(issued_at.gte.2026-10-01T00:00:00+07:00,issued_at.lte.2026-10-01T23:59:59+07:00)")
        self.assertEqual(query["order"], "issued_at.desc,prediction_id.desc")
        self.assertEqual(query["limit"], "51")
        self.assertEqual(query["offset"], "100")
        self.assertIn(("task", "in.(task2,task3)"), args["query"])

    def test_storage_history_uses_ascending_order_before_pagination(self) -> None:
        storage = SupabaseStorage("https://example.invalid", "secret")
        with patch.object(storage, "_request", return_value=[]) as request:
            storage.prediction_rows(limit=3, offset=50, sort="asc")
        query = dict(request.call_args.kwargs["query"])
        self.assertEqual(query["order"], "issued_at.asc,prediction_id.asc")
        self.assertEqual(query["offset"], "50")


if __name__ == "__main__":
    unittest.main()
