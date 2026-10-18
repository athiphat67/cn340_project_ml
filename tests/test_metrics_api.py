from __future__ import annotations

from datetime import date, timedelta
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
import unittest

from api.metrics import read_metrics
from src.live_fetcher.prediction.prediction_schedule import slot_for
from src.live_fetcher.prediction.trading_calendar import load_calendar
from src.live_fetcher.market_data.supabase_storage import (
    IncompleteStorageRead,
    StorageError,
    SupabaseStorage,
)


def prediction(task, value, *, revision=1, model="model-v1", revision_no=None, source="settrade_web", target="2026-10-16", origin="2026-10-16", horizon="intraday", created=None, status="PREDICTED", quality="healthy", method="peer_model", fallback=False, audit_status="PASS", execution="LIVE"):
    slot = slot_for(source=source, task=task, horizon=horizon, symbol="ADVANC", origin=date.fromisoformat(origin), calendar=load_calendar())
    issued = slot.scheduled_at + timedelta(seconds=revision % 20)
    created_at = issued + timedelta(seconds=20)
    return {
        "prediction_id": f"{task}-{revision}", "symbol": "ADVANC", "task": task,
        "source": source, "origin_trade_date": origin, "target_trade_date": target, "prediction_horizon": horizon,
        "deadline_at": slot.deadline_at.isoformat(), "feature_cutoff_at": slot.feature_cutoff_at.isoformat(),
        "revision_no": revision if revision_no is None else revision_no, "issued_at": issued.isoformat(),
        "created_at": created or created_at.isoformat(),
        "model_version": model, "prediction_source": method, "status": status,
        "input_quality": quality, "input_quality_details": {"execution_mode": execution},
        "prediction_label": value if task in {"task1", "task2"} else None,
        "prediction_value": value if task == "task3" else None,
        "fallback_reason": None,
        "prediction_audit": {"quality_status": audit_status, "fallback_used": fallback, "deadline_met": True},
    }


class Storage:
    def __init__(self, outcomes=None, predictions=None):
        self.outcomes = outcomes if outcomes is not None else []
        self.predictions = predictions if predictions is not None else []

    def outcome_rows(self, symbol, *, limit, source):
        return [row for row in self.outcomes if row["symbol"] == symbol and row["source"] == source]

    def prediction_rows(self, **kwargs):
        self.query = kwargs
        return self.predictions

    def complete_outcome_rows(self, symbol, *, source, trade_from, trade_to):
        self.outcome_queries = getattr(self, "outcome_queries", [])
        self.outcome_queries.append((symbol, source, trade_from, trade_to))
        return [row for row in self.outcomes if row["symbol"] == symbol and row["source"] == source
                and (trade_from is None or trade_from <= row["trade_date"])
                and trade_to >= row["trade_date"]]

    def complete_prediction_rows(self, *, target_from, target_to):
        self.query = {"target_from": target_from, "target_to": target_to}
        return [row for row in self.predictions
                if (target_from is None or target_from <= row["target_trade_date"])
                and (target_to is None or target_to >= row["target_trade_date"])]


class MetricsApiTests(unittest.TestCase):
    def setUp(self):
        self.outcomes = [{
            "symbol": "ADVANC", "trade_date": "2026-10-16", "close": "10.10",
            "previous_close": "10.00", "source": "set_web_daily",
        }]
        self.predictions = [prediction("task1", "Odd"), prediction("task2", "Up"), prediction("task3", 9.5)]

    def test_metrics_match_verified_outcomes_and_report_task_specific_metrics(self):
        storage = Storage(self.outcomes, self.predictions)
        status, payload = read_metrics(storage, {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "available")
        self.assertEqual(payload["matched_slots"], 3)
        self.assertEqual(storage.query, {"target_from": None, "target_to": None})
        self.assertEqual(payload["window"]["days"], 30)
        self.assertTrue(payload["complete"])
        by_task = {row["task"]: row for row in payload["groups"]}
        self.assertEqual(by_task["task1"]["accuracy"], 1.0)
        self.assertEqual(by_task["task2"]["accuracy"], 1.0)
        self.assertIsNone(by_task["task1"]["f1_macro"])
        self.assertEqual(by_task["task1"]["f1_by_class"], {"Even": None, "Odd": 1.0})
        self.assertEqual(by_task["task1"]["support_by_class"], {"Even": 0, "Odd": 1})
        self.assertEqual(by_task["task1"]["confusion_matrix"], {
            "labels": ["Even", "Odd"], "rows_are": "actual", "columns_are": "predicted", "values": [[0, 0], [0, 1]],
        })
        self.assertAlmostEqual(by_task["task3"]["mae"], 0.6)
        self.assertAlmostEqual(by_task["task3"]["rmse"], 0.6)
        self.assertEqual(by_task["task3"]["actual_source"], "set_web_daily")
        self.assertEqual(by_task["task3"]["input_source"], "settrade_web")
        self.assertEqual(by_task["task3"]["prediction_method"], "peer_model")
        json.dumps(payload, allow_nan=False)

    def test_original_recorded_revision_counts_once(self):
        old = prediction("task1", "Even", revision=1)
        latest = prediction("task1", "Odd", revision=2)
        status, payload = read_metrics(Storage(self.outcomes, [old, latest]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["matched_slots"], 1)
        self.assertEqual(payload["groups"][0]["accuracy"], 0.0)

    def test_healthy_later_revision_cannot_rescue_ineligible_original(self):
        old = prediction("task1", "Odd", revision=1, status="PREDICTED_DEGRADED", quality="degraded", audit_status="DEGRADED")
        latest = prediction("task1", "Odd", revision=2)
        status, payload = read_metrics(Storage(self.outcomes, [old, latest]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["groups"], [])

    def test_origin_date_is_part_of_prediction_revision_identity(self):
        first = prediction("task1", "Odd", target="2026-10-15", origin="2026-10-15")
        second = prediction("task1", "Odd", target="2026-10-16", origin="2026-10-16")
        outcomes = [*self.outcomes, {**self.outcomes[0], "trade_date": "2026-10-15"}]
        status, payload = read_metrics(Storage(outcomes, [first, second]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["matched_slots"], 2)

    def test_custom_range_cannot_hide_original_with_wrong_stored_target(self):
        original = prediction("task1", "Odd", revision=1, target="2026-10-15")
        correction = prediction("task1", "Odd", revision=2, target="2026-10-16",
                                created="2026-10-16T15:50:00+07:00", model="different-model")
        status, payload = read_metrics(
            Storage(self.outcomes, [correction, original]),
            {"from": ["2026-10-16"], "to": ["2026-10-16"]}, today=date(2026, 10, 17),
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["matched_slots"], 0)
        self.assertEqual(payload["groups"], [])

    def test_corrupt_nonpositive_actual_prices_are_not_scored(self):
        outcomes = [{**self.outcomes[0], "close": "0", "previous_close": "10"}]
        status, payload = read_metrics(Storage(outcomes, [prediction("task2", "Not Up")]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        outcomes[0]["close"] = "10"
        outcomes[0]["previous_close"] = "0"
        status, payload = read_metrics(Storage(outcomes, [prediction("task2", "Up")]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(payload["matched_slots"], 0)

    def test_missing_actuals_and_ineligible_predictions_stay_unavailable(self):
        blocked = prediction("task1", "Odd")
        blocked["status"] = "BLOCKED"
        status, payload = read_metrics(Storage(self.outcomes, [blocked]), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["reason"], "no_matched_eligible_predictions")
        status, payload = read_metrics(Storage([], self.predictions), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(payload["reason"], "verified_set_closes_unavailable")

    def test_close_without_verified_previous_session_scores_non_directional_tasks_only(self):
        outcome = {**self.outcomes[0], "previous_close": None}
        status, payload = read_metrics(
            Storage([outcome], self.predictions), {"days": ["30"]}, today=date(2026, 10, 17),
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["matched_slots"], 2)
        self.assertEqual({group["task"] for group in payload["groups"]}, {"task1", "task3"})

    def test_paged_canonical_detail_is_stable_and_reconciles_with_aggregates(self):
        rows = [prediction("task1", "Odd"), prediction("task2", "Up"), prediction("task3", 9.5)]
        storage = Storage(self.outcomes, rows)
        _, first = read_metrics(storage, {"page_size": ["2"]}, today=date(2026, 10, 17))
        _, second = read_metrics(storage, {"page": ["2"], "page_size": ["2"]}, today=date(2026, 10, 17))
        self.assertEqual(first["detail_ledger_total"], 3)
        self.assertEqual(first["detail_scored_total"], first["matched_slots"])
        self.assertEqual(sum(group["n"] for group in first["groups"]), first["matched_slots"])
        first_ids = [row.get("prediction_id") for row in first["detail_pagination"]["rows"]]
        second_ids = [row.get("prediction_id") for row in second["detail_pagination"]["rows"]]
        self.assertEqual(len(first_ids), 2)
        self.assertEqual(len(second_ids), 1)
        self.assertFalse(set(first_ids) & set(second_ids))
        self.assertTrue(first["delivery_verified"] is False)
        self.assertEqual(first["persistence_evidence"], "on_time_persisted_record_only")
        self.assertEqual(first["read_counts"], {"prediction_rows": 3, "outcome_rows": 1})
        self.assertEqual(len(first["groups"][0]["scored_samples"]), first["groups"][0]["n"])
        self.assertEqual(first["groups"][0]["series"][-1]["n"], first["groups"][0]["n"])
        self.assertIn("model-v1", first["filter_options"]["models"])
        self.assertIn("settrade_web", first["filter_options"]["sources"])
        evidence = next(row["prediction_evidence"] for row in first["detail_pagination"]["rows"]
                        if row.get("prediction_id"))
        self.assertEqual(evidence["execution_mode"], "LIVE")
        self.assertIsNotNone(evidence["created_at"])
        json.dumps(first, allow_nan=False)

    def test_detail_pagination_rejects_duplicate_and_out_of_range_parameters(self):
        for query in (
            {"page": ["1", "2"]},
            {"page": ["0"]},
            {"page_size": ["501"]},
            {"page_size": ["1.5"]},
        ):
            with self.subTest(query=query):
                status, payload = read_metrics(Storage(self.outcomes, self.predictions), query,
                                               today=date(2026, 10, 17))
                self.assertEqual(status, 400)
                self.assertEqual(payload["status"], "error")

    def test_storage_failure_and_invalid_window_are_explicit(self):
        class Broken(Storage):
            def complete_outcome_rows(self, *_args, **_kwargs):
                raise StorageError("private details")

        status, payload = read_metrics(Broken(), {"days": ["30"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 503)
        self.assertEqual(payload["reason"], "database_unavailable")
        self.assertNotIn("private details", str(payload))
        status, payload = read_metrics(Storage(), {"days": ["31"]}, today=date(2026, 10, 17))
        self.assertEqual(status, 400)
        self.assertEqual(payload["status"], "error")

    def test_all_time_default_and_custom_date_range(self):
        storage = Storage(self.outcomes, self.predictions)
        status, payload = read_metrics(storage, {}, today=date(2026, 10, 17))
        self.assertEqual(status, 200)
        self.assertEqual(payload["window"], {
            "from": None, "to": "2026-10-17", "mode": "all_time", "days": None,
        })
        self.assertEqual(storage.query, {"target_from": None, "target_to": None})

        status, payload = read_metrics(
            storage, {"from": ["2026-10-01"], "to": ["2026-10-16"]}, today=date(2026, 10, 17),
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["window"], {
            "from": "2026-10-01", "to": "2026-10-16", "mode": "custom", "days": None,
        })
        self.assertEqual(storage.query, {"target_from": None, "target_to": None})
        for query in (
            {"from": ["2026-10-01"]},
            {"to": ["2026-10-16"]},
            {"from": ["2026-10-18"], "to": ["2026-10-19"]},
            {"from": ["2026-10-01"], "to": ["2026-10-17"], "days": ["30"]},
            {"from": ["20261001"], "to": ["2026-10-17"]},
            {"from": ["2026-W40-4"], "to": ["2026-10-17"]},
            {"from": ["2026-10-01", "2026-10-02"], "to": ["2026-10-17"]},
            {"days": ["7", "30"]},
            {"scope": ["model", "system"]},
            {"include_fallback": ["true", "false"]},
            {"scope": ["unknown"]},
        ):
            status, payload = read_metrics(storage, query, today=date(2026, 10, 17))
            self.assertEqual(status, 400)
            self.assertEqual(payload["status"], "error")

    def test_incomplete_reads_never_return_partial_scores(self):
        class Incomplete(Storage):
            def complete_prediction_rows(self, **_kwargs):
                raise IncompleteStorageRead("private pagination details")

        status, payload = read_metrics(
            Incomplete(self.outcomes, self.predictions), {}, today=date(2026, 10, 17),
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "incomplete")
        self.assertEqual(payload["reason"], "history_read_incomplete")
        self.assertFalse(payload["complete"])
        self.assertEqual(payload["groups"], [])
        self.assertEqual(payload["matched_slots"], 0)
        self.assertNotIn("private pagination details", str(payload))


class _PageResponse:
    def __init__(self, payload, headers):
        self._body = json.dumps(payload).encode()
        self.headers = headers

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return self._body


class SupabasePaginationTests(unittest.TestCase):
    def _storage(self, tables, *, cap=137, fault=None):
        requests = []

        def opener(request, timeout):
            url = urlsplit(request.full_url)
            table = url.path.rsplit("/", 1)[-1]
            query = parse_qs(url.query)
            offset, requested = int(query.get("offset", ["0"])[0]), int(query["limit"][0])
            requests.append((table, offset, requested))
            rows = list(tables[table])
            for field in ("symbol", "source"):
                value = query.get(field, [None])[0]
                if value and value.startswith("eq."):
                    rows = [row for row in rows if str(row.get(field)) == value[3:]]
            for field in ("trade_date", "target_trade_date"):
                for value in query.get(field, []):
                    if "." not in value:
                        continue
                    comparison, boundary = value.split(".", 1)
                    if comparison == "gte":
                        rows = [row for row in rows if row.get(field, "") >= boundary]
                    elif comparison == "lte":
                        rows = [row for row in rows if row.get(field, "") <= boundary]
            order = query.get("order", [""])[0]
            if table == "daily_outcomes":
                rows.sort(key=lambda row: row.get("trade_date", ""), reverse=order.endswith("desc"))
            elif table == "predictions":
                reverse = order.endswith("desc")
                rows.sort(key=lambda row: (row.get("issued_at", ""), row.get("prediction_id", "")), reverse=reverse)
            if fault:
                result = fault(table, offset, rows)
                if isinstance(result, BaseException):
                    raise result
                if result is not None:
                    return _PageResponse(*result)
            page = rows[offset:offset + min(requested, cap)]
            content_range = (
                f"{offset}-{offset + len(page) - 1}/{len(rows)}" if page else f"*/{len(rows)}"
            )
            return _PageResponse(page, {"Content-Range": content_range})

        return SupabaseStorage("https://example.invalid", "secret", opener=opener), requests

    def test_pages_over_500_predictions_and_actuals_when_server_caps_responses(self):
        predictions = [{"prediction_id": f"p-{index}"} for index in range(1207)]
        first_day = date(2022, 1, 1)
        outcomes = [
            {"symbol": "ADVANC", "trade_date": (first_day + timedelta(days=index)).isoformat(), "source": "set_web_daily"}
            for index in range(1207)
        ]
        storage, requests = self._storage({"predictions": predictions, "daily_outcomes": outcomes})
        rows = storage.complete_prediction_rows(target_from=None, target_to="2026-10-17")
        actuals = storage.complete_outcome_rows(
            "ADVANC", source="set_web_daily", trade_from=None, trade_to="2026-10-17",
        )
        self.assertEqual(len(rows), 1207)
        self.assertEqual(len(actuals), 1207)
        expected_offsets = [0, 137, 274, 411, 548, 685, 822, 959, 1096]
        self.assertEqual([offset for table, offset, _ in requests if table == "predictions"], expected_offsets)
        self.assertEqual([offset for table, offset, _ in requests if table == "daily_outcomes"], expected_offsets)

    def test_metrics_aggregate_real_multi_page_history_without_truncation(self):
        today = date(2026, 10, 17)
        first_day = today - timedelta(days=1)
        calendar = load_calendar()
        trading_dates = []
        while len(trading_dates) < 102:
            if calendar.is_trading_day(first_day):
                trading_dates.append(first_day)
            first_day -= timedelta(days=1)
        trading_dates.reverse()
        actuals, predictions = [], []
        unique_actuals = set()
        for index in range(601):
            origin_day = trading_dates[index // 6]
            task = ("task1", "task2", "task3")[(index % 6) // 2]
            horizon = ("intraday", "next_day")[index % 2]
            slot = slot_for(source="settrade_web", task=task, horizon=horizon, symbol="ADVANC",
                            origin=origin_day, calendar=calendar)
            trade_date = slot.target_trade_date.isoformat()
            if trade_date not in unique_actuals:
                actuals.append({"symbol": "ADVANC", "trade_date": trade_date, "close": "10.10",
                                "previous_close": "10.00", "source": "set_web_daily"})
                unique_actuals.add(trade_date)
            predictions.append(prediction(task, "Odd" if task == "task1" else "Up" if task == "task2" else 9.5,
                                          revision=index, target=trade_date, origin=origin_day.isoformat(),
                                          horizon=horizon))
        storage, _ = self._storage({"predictions": predictions, "daily_outcomes": actuals}, cap=97)
        status, payload = read_metrics(storage, {}, today=today)
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "available")
        self.assertTrue(payload["complete"])
        self.assertEqual(payload["matched_slots"], 601)
        self.assertEqual(sum(group["n"] for group in payload["groups"]), 601)
        self.assertTrue(all(group["accuracy"] == 1.0 for group in payload["groups"] if "accuracy" in group))

    def test_missing_total_inconsistent_total_and_duplicate_page_fail_closed(self):
        rows = [{"prediction_id": f"p-{index}"} for index in range(200)]

        def missing_total(table, offset, table_rows):
            if table == "predictions":
                page = table_rows[offset:offset + 100]
                return page, {"Content-Range": f"{offset}-{offset + len(page) - 1}/*"}
            return None

        storage, _ = self._storage({"predictions": rows}, cap=100, fault=missing_total)
        with self.assertRaises(IncompleteStorageRead):
            storage.complete_prediction_rows(target_from=None, target_to="2026-10-17")

        def inconsistent_total(table, offset, table_rows):
            if table == "predictions" and offset == 100:
                return table_rows[100:200], {"Content-Range": "100-199/201"}
            return None

        storage, _ = self._storage({"predictions": rows}, cap=100, fault=inconsistent_total)
        with self.assertRaises(IncompleteStorageRead):
            storage.complete_prediction_rows(target_from=None, target_to="2026-10-17")

        def duplicate_page(table, offset, table_rows):
            if table == "predictions" and offset == 100:
                return table_rows[0:100], {"Content-Range": "100-199/200"}
            return None

        storage, _ = self._storage({"predictions": rows}, cap=100, fault=duplicate_page)
        with self.assertRaises(IncompleteStorageRead):
            storage.complete_prediction_rows(target_from=None, target_to="2026-10-17")

    def test_empty_exact_total_is_complete(self):
        storage, _ = self._storage({"predictions": []})
        self.assertEqual(storage.complete_prediction_rows(target_from=None, target_to="2026-10-17"), [])

    def test_no_progress_and_second_page_failure_do_not_return_partial_rows(self):
        rows = [{"prediction_id": f"p-{index}"} for index in range(200)]

        def no_progress(table, offset, _table_rows):
            if table == "predictions" and offset == 100:
                return [], {"Content-Range": "*/200"}
            return None

        storage, _ = self._storage({"predictions": rows}, cap=100, fault=no_progress)
        with self.assertRaises(IncompleteStorageRead):
            storage.complete_prediction_rows(target_from=None, target_to="2026-10-17")

        def page_two_failure(table, offset, _table_rows):
            if table == "predictions" and offset == 100:
                return HTTPError("https://example.invalid", 503, "unavailable", {}, None)
            return None

        storage, _ = self._storage({"predictions": rows}, cap=100, fault=page_two_failure)
        with self.assertRaises(StorageError):
            storage.complete_prediction_rows(target_from=None, target_to="2026-10-17")

        class ApiStorage:
            def complete_outcome_rows(self, *_args, **_kwargs):
                return []

            def complete_prediction_rows(self, **kwargs):
                return storage.complete_prediction_rows(**kwargs)

        status, payload = read_metrics(ApiStorage(), {}, today=date(2026, 10, 17))
        self.assertEqual(status, 503)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["groups"], [])
        self.assertEqual(payload["matched_slots"], 0)
        self.assertNotIn("page failure", str(payload))


if __name__ == "__main__":
    unittest.main()
