from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse
import unittest

from src.live_fetcher.market_data.supabase_storage import SupabaseStorage


class Response:
    def __init__(self, body: bytes = b"") -> None:
        self.body = body

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


class PredictionStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.requests = []

        def opener(request, **_kwargs):
            self.requests.append(request)
            if request.method == "GET" and urlparse(request.full_url).path.endswith("/predictions"):
                return Response(b'[{"task":"task2"}]')
            return Response()

        self.storage = SupabaseStorage(
            "https://project.supabase.co",
            "service-role-key",
            opener=opener,
        )

    def test_prediction_insert_is_append_only(self) -> None:
        row = {
            "prediction_id": "00000000-0000-0000-0000-000000000001",
            "symbol": "KBANK",
            "task": "task2",
            "source": "oanor_set",
            "target_trade_date": "2026-09-28",
            "prediction_horizon": "next_day",
            "revision_no": 0,
            "issued_at": "2026-09-25T17:00:00+07:00",
            "scheduled_at": "2026-09-25T17:00:00+07:00",
            "deadline_at": "2026-09-28T09:00:00+07:00",
            "feature_cutoff_at": "2026-09-25T16:30:00+07:00",
            "model_version": "task2-v3",
            "input_interval": "30m",
            "prediction_label": "Up",
            "prediction_probability": 0.63,
            "status": "PREDICTED",
        }
        self.storage.insert_prediction(row)
        request = self.requests[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(urlparse(request.full_url).path, "/rest/v1/predictions")
        self.assertEqual(json.loads(request.data), [row])
        self.assertEqual(parse_qs(urlparse(request.full_url).query), {})

    def test_retired_task1_prediction_cannot_be_inserted(self) -> None:
        with self.assertRaisesRegex(ValueError, "unsupported active prediction task"):
            self.storage.insert_prediction({"task": "task1"})

    def test_retired_task1_outcome_label_cannot_be_inserted(self) -> None:
        with self.assertRaisesRegex(ValueError, "Task 1 outcome labels are retired"):
            self.storage.insert_outcome({"task1_label": "Odd"})

    def test_audit_and_outcome_use_dedicated_tables(self) -> None:
        self.storage.insert_prediction_audit({
            "prediction_id": "00000000-0000-0000-0000-000000000001",
            "quality_status": "DEGRADED",
            "fallback_used": True,
            "fallback_reason": "stale candle",
            "attempt_no": 2,
            "deadline_met": True,
        }, task="task2")
        self.storage.insert_outcome({
            "symbol": "KBANK",
            "trade_date": "2026-09-28",
            "close": 120.5,
            "previous_close": 119.5,
            "source": "oanor_set",
            "retrieved_at": "2026-09-28T17:00:00+07:00",
        })
        self.assertTrue(self.requests[0].full_url.endswith("/rest/v1/prediction_audit"))
        self.assertTrue(self.requests[1].full_url.endswith("/rest/v1/daily_outcomes"))

    def test_audit_cannot_be_added_to_retired_prediction(self) -> None:
        from unittest.mock import patch

        with patch.object(self.storage, "_request") as request:
            with self.assertRaisesRegex(ValueError, "unsupported active prediction audit task"):
                self.storage.insert_prediction_audit({"prediction_id": "retired"}, task="task1")
        request.assert_not_called()

    def test_daily_outcome_conflict_preflight_is_bounded_and_insert_is_append_only(self) -> None:
        self.storage.daily_outcomes_in_range(
            "ADVANC", "2026-10-01", "2026-10-31", source="set_web_daily",
        )
        query = parse_qs(urlparse(self.requests[0].full_url).query)
        self.assertEqual(query["source"], ["eq.set_web_daily"])
        self.assertEqual(query["trade_date"], ["gte.2026-10-01", "lte.2026-10-31"])
        rows = [{"symbol": "ADVANC", "trade_date": "2026-10-15", "close": "101",
                 "previous_close": None, "source": "set_web_daily",
                 "retrieved_at": "2026-10-17T00:20:00+00:00"}]
        self.storage.insert_daily_outcomes(rows)
        request = self.requests[1]
        self.assertEqual(request.method, "POST")
        self.assertEqual(urlparse(request.full_url).path, "/rest/v1/daily_outcomes")
        self.assertEqual(parse_qs(urlparse(request.full_url).query), {})
        self.assertEqual(json.loads(request.data), rows)
        self.assertEqual(request.get_header("Prefer"), "return=minimal")

    def test_prediction_reads_accept_bounded_target_date_range(self) -> None:
        self.storage.prediction_rows(target_from="2026-09-01", target_to="2026-09-30", limit=500, include_audit=True)
        query = parse_qs(urlparse(self.requests[0].full_url).query)
        self.assertEqual(query["target_trade_date"], ["gte.2026-09-01", "lte.2026-09-30"])
        self.assertEqual(query["limit"], ["500"])
        self.assertEqual(query["order"], ["issued_at.desc,prediction_id.desc"])

    def test_eight_active_slots_per_target_date_can_include_blocked_artifacts(self) -> None:
        requests = []
        for symbol in ("ADVANC", "KBANK"):
            for task in ("task2", "task3"):
                for horizon in ("intraday", "next_day"):
                    is_next_day = horizon == "next_day"
                    row = {
                        "prediction_id": f"00000000-0000-0000-0000-0000000000{len(requests) + 1:02d}",
                        "symbol": symbol,
                        "task": task,
                        "source": "oanor_set",
                        "target_trade_date": "2026-09-28",
                        "prediction_horizon": horizon,
                        "revision_no": 0,
                        "issued_at": (
                            "2026-09-25T15:56:00+07:00"
                            if is_next_day else "2026-09-28T15:57:00+07:00"
                        ),
                        "scheduled_at": (
                            "2026-09-25T15:55:00+07:00"
                            if is_next_day else "2026-09-28T15:55:00+07:00"
                        ),
                        "deadline_at": (
                            "2026-09-25T16:00:00+07:00"
                            if is_next_day else "2026-09-28T16:00:00+07:00"
                        ),
                        "feature_cutoff_at": (
                            "2026-09-25T15:30:00+07:00"
                            if is_next_day else "2026-09-28T15:50:00+07:00"
                        ),
                        "model_version": f"{task}-v1",
                        "input_interval": "10m",
                        "prediction_label": "Up" if task == "task2" else None,
                        "prediction_value": 200.0 if task == "task3" else None,
                        "prediction_probability": 0.6 if task == "task2" else None,
                        "status": "PREDICTED_DEGRADED" if task == "task2" else "PREDICTED",
                    }
                    self.storage.insert_prediction(row)
                    requests.append(row)

        self.assertEqual(len(self.requests), 8)
        self.assertEqual(
            {(row["symbol"], row["task"], row["prediction_horizon"]) for row in requests},
            {
                (symbol, task, horizon)
                for symbol in ("ADVANC", "KBANK")
                for task in ("task2", "task3")
                for horizon in ("intraday", "next_day")
            },
        )
        self.assertEqual(
            {
                horizon: sum(row["prediction_horizon"] == horizon for row in requests)
                for horizon in ("intraday", "next_day")
            },
            {"intraday": 4, "next_day": 4},
        )

        revision = dict(requests[0])
        revision.update({
            "prediction_id": "00000000-0000-0000-0000-000000000099",
            "revision_no": 1,
            "supersedes_prediction_id": requests[0]["prediction_id"],
            "issued_at": "2026-09-28T21:00:00+07:00",
        })
        self.storage.insert_prediction(revision)
        self.assertEqual(len(self.requests), 9)
        self.assertEqual(json.loads(self.requests[-1].data)[0]["revision_no"], 1)

    def test_prediction_query_supports_target_date(self) -> None:
        self.storage.prediction_rows(
            target_trade_date="2026-09-28", origin_trade_date="2026-09-25",
            source="mt5_manual", limit=10,
        )
        request = self.requests[0]
        query = parse_qs(urlparse(request.full_url).query)
        self.assertEqual(query["target_trade_date"], ["eq.2026-09-28"])
        self.assertEqual(query["origin_trade_date"], ["eq.2026-09-25"])
        self.assertEqual(query["source"], ["eq.mt5_manual"])
        self.assertEqual(query["limit"], ["10"])
        selected = query["select"][0].split(",")
        self.assertIn("prediction_horizon", selected)
        self.assertIn("target_trade_date", selected)
        self.assertIn("issued_at", selected)


if __name__ == "__main__":
    unittest.main()
