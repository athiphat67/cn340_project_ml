from datetime import datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from .market_data.candles import build_closed_candles, empty_closed_buckets, recalculate_volume_deltas
from .market_data.contracts import DataKind
from .market_data.fetch_once import fetch_once, finalize_session_candles
from .market_data.source_adapters import SourceBatch, SourceObservation


THAI = ZoneInfo("Asia/Bangkok")


def observations(start: datetime, count: int, *, missing: set[int] = frozenset()) -> list[dict]:
    return [
        {
            "symbol": "ADVANC",
            "source": "oanor_set",
            "source_symbol": "ADVANC",
            "observation_time": (start + timedelta(minutes=i)).isoformat(),
            "received_time": (start + timedelta(minutes=i, seconds=1)).isoformat(),
            "price": 100 + i,
            "source_volume": 1000 + i,
            "volume_delta": 1,
            "response_hash": f"{i:064x}",
        }
        for i in range(count) if i not in missing
    ]


class CandleTests(unittest.TestCase):
    def test_session_finalizer_upserts_closed_tail_bars_from_stored_observations(self) -> None:
        start = datetime(2026, 9, 2, 9, 30, tzinfo=THAI)
        rows = observations(start, 10)
        for row in rows:
            row["source"] = "settrade_web"

        class Storage:
            def __init__(self):
                self.writes = []

            def observations_between(self, symbol, _start, _end, *, source):
                return [row.copy() for row in rows if row["symbol"] == symbol and row["source"] == source]

            def upsert_candles(self, values, *, table):
                self.writes.append((table, [row.copy() for row in values]))

        storage = Storage()
        counts = finalize_session_candles(
            storage, "settrade_web", start, start + timedelta(minutes=10),
        )
        self.assertEqual(counts, {"5m": 2, "10m": 1, "30m": 0})
        self.assertEqual([table for table, _ in storage.writes], ["candles_5m", "candles_10m", "candles_30m"])
        tail = next(row for table, values in storage.writes if table == "candles_10m" for row in values)
        self.assertEqual((tail["source"], tail["open"], tail["close"]), ("settrade_web", 100, 109))

    def test_late_out_of_order_rows_are_sorted_and_buckets_recover_independently(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        rows = observations(start, 20, missing={3})
        candles = build_closed_candles(
            list(reversed(rows)), symbol="ADVANC", now=start + timedelta(minutes=20, seconds=1), candle_minutes=10,
        )
        self.assertEqual([row["health"] for row in candles], ["degraded", "healthy"])
        self.assertEqual(candles[0]["gap_timestamps"], ["2026-09-02T10:03:00+07:00"])
        self.assertEqual((candles[1]["open"], candles[1]["close"]), (110, 119))

    def test_duplicate_and_off_grid_samples_are_flagged_without_manufacturing_values(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        rows = observations(start, 10)
        duplicate = {**rows[2], "received_time": (start + timedelta(minutes=2, seconds=2)).isoformat(), "price": 999, "response_hash": "f" * 64}
        off_grid = {**rows[3], "observation_time": (start + timedelta(minutes=3, seconds=30)).isoformat(), "price": 888}
        candle = build_closed_candles(
            rows + [duplicate, off_grid], symbol="ADVANC", now=start + timedelta(minutes=10, seconds=1),
        )[0]
        self.assertEqual(candle["health"], "degraded")
        self.assertIn("DUPLICATE_OBSERVATION_RESOLVED", candle["quality_flags"])
        self.assertIn("OFF_GRID_OBSERVATION", candle["quality_flags"])
        self.assertEqual(candle["high"], 999)
        self.assertNotEqual(candle["high"], 888)
        self.assertIsNone(candle["volume"])
        self.assertFalse(candle["is_imputed"])

    def test_gaps_leave_ohlc_based_on_observed_rows_and_volume_null(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        rows = observations(start, 10, missing={2, 3})
        candle = build_closed_candles(
            rows, symbol="ADVANC", now=start + timedelta(minutes=10, seconds=1), max_missing_observations=1,
        )[0]
        self.assertEqual(candle["health"], "invalid")
        self.assertEqual((candle["open"], candle["close"], candle["high"], candle["low"]), (100, 109, 109, 100))
        self.assertIsNone(candle["volume"])
        self.assertFalse(candle["is_imputed"])

    def test_empty_open_lunch_and_wrong_symbol_buckets_produce_no_candle(self) -> None:
        start = datetime(2026, 9, 2, 12, 30, tzinfo=THAI)
        self.assertEqual(build_closed_candles([], symbol="ADVANC", now=start + timedelta(hours=1)), [])
        self.assertEqual(build_closed_candles(observations(start, 10), symbol="ADVANC", now=start + timedelta(minutes=11)), [])
        morning = datetime(2026, 9, 2, 12, 20, tzinfo=THAI)
        rows = observations(morning, 10)
        self.assertEqual(len(build_closed_candles(rows, symbol="ADVANC", now=morning + timedelta(minutes=11))), 1)
        self.assertEqual(build_closed_candles(observations(morning, 10), symbol="KBANK", now=morning + timedelta(minutes=11)), [])

    def test_closed_bar_boundary_and_no_candle_from_only_off_grid_rows(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        rows = observations(start, 10)
        self.assertEqual(build_closed_candles(rows, symbol="ADVANC", now=start + timedelta(minutes=10)), [])
        off_grid = [{**rows[0], "observation_time": (start + timedelta(seconds=30)).isoformat()}]
        self.assertEqual(build_closed_candles(off_grid, symbol="ADVANC", now=start + timedelta(minutes=10, seconds=1)), [])

    def test_volume_deltas_require_contiguous_same_session_observations(self) -> None:
        rows = observations(datetime(2026, 9, 2, 12, 28, tzinfo=THAI), 4)
        recalculate_volume_deltas(rows, 1000, "2026-09-02T12:27:00+07:00")
        self.assertEqual([row["volume_delta"] for row in rows], [0, 1, None, None])
        after_lunch = observations(datetime(2026, 9, 2, 13, 30, tzinfo=THAI), 2)
        recalculate_volume_deltas(after_lunch, 1000, "2026-09-02T12:29:00+07:00")
        self.assertEqual([row["volume_delta"] for row in after_lunch], [None, 1])

    def test_recalculation_preserves_duplicate_rows_for_quality_reporting(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        rows = observations(start, 2)
        rows.append({**rows[0], "received_time": (start + timedelta(minutes=1)).isoformat(), "price": 101, "response_hash": "f" * 64})
        recalculate_volume_deltas(rows, None)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2]["price"], 101)

    def test_public_candle_builder_fails_closed_on_mixed_sources(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        rows = observations(start, 10)
        rows[0]["source"] = "source_a"
        rows[1]["source"] = "source_b"
        with self.assertRaisesRegex(ValueError, "mix data sources"):
            build_closed_candles(rows, symbol="ADVANC", now=start + timedelta(minutes=10, seconds=1))

    def test_fully_empty_closed_bucket_is_diagnostic_only(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        gaps = empty_closed_buckets(
            [], symbol="ADVANC", now=start + timedelta(minutes=10, seconds=1),
            start=start, end=start + timedelta(minutes=10), candle_minutes=5, source="alternate",
        )
        self.assertEqual(len(gaps), 2)
        self.assertTrue(all((row["symbol"], row["source"]) == ("ADVANC", "alternate") for row in gaps))
        self.assertTrue(all(row["actual_observations"] == 0 for row in gaps))
        self.assertTrue(all("open" not in row and "close" not in row for row in gaps))

    def test_fetch_path_keeps_anomaly_evidence_but_upserts_only_canonical_rows(self) -> None:
        start = datetime(2026, 9, 2, 10, 30, tzinfo=THAI)
        rows = observations(start, 10)
        for row in rows:
            row["source"] = "alternate"
        duplicate = {**rows[2], "received_time": (start + timedelta(minutes=2, seconds=5)).isoformat(), "price": 999, "source_volume": 1002, "response_hash": "f" * 64}
        off_grid = {**rows[5], "observation_time": (start + timedelta(minutes=5, seconds=30)).isoformat(), "price": 888}
        rows.extend((duplicate, off_grid))
        batch_time = start + timedelta(minutes=10)
        batch = SourceBatch(
            source_id="alternate",
            request_time=batch_time - timedelta(seconds=2),
            received_time=batch_time + timedelta(seconds=2),
            latency_ms=1,
            response_hash="a" * 64,
            source_data_time=batch_time,
            observations={"ADVANC": SourceObservation(
                provenance="alternate", kind=DataKind.QUOTE_SNAPSHOT,
                source_data_time=batch_time, symbol="ADVANC", source_symbol="ADVANC",
                price=200, source_volume=1010,
            )},
        )

        class Source:
            source_id = "alternate"

            def fetch_batch(self, _symbols):
                return batch

        class Storage:
            service_role_key = ""

            def __init__(self, window_rows):
                self.window_rows = window_rows
                self.observation_writes = []
                self.candle_writes = []

            def upsert_observations(self, values):
                self.observation_writes.append([row.copy() for row in values])

            def observation_at(self, *_args, **_kwargs):
                return None

            def observations_between(self, *_args, **_kwargs):
                return [row.copy() for row in self.window_rows]

            def previous_observation(self, *_args, **_kwargs):
                # The legacy query omits source, so this anchor cannot be assigned to alternate.
                return {"source_volume": 999, "observation_time": "2026-09-02T10:29:00+07:00"}

            def upsert_candles(self, values, *, table):
                self.candle_writes.append((table, [row.copy() for row in values]))

        storage = Storage(rows)
        result = fetch_once(Source(), storage)
        candle = next(row for _, values in storage.candle_writes for row in values if row["interval"] == "10m")
        self.assertIn("DUPLICATE_OBSERVATION_RESOLVED", candle["quality_flags"])
        self.assertIn("OFF_GRID_OBSERVATION", candle["quality_flags"])
        self.assertEqual(candle["source"], "alternate")
        self.assertIsNone(candle["volume"])
        recalc_write = storage.observation_writes[1]
        self.assertEqual(len(recalc_write), 10)
        self.assertFalse(any(row["observation_time"].endswith(":30+07:00") for row in recalc_write))
        self.assertIsNone(next(row for row in recalc_write if row["observation_time"] == "2026-09-02T10:30:00+07:00")["volume_delta"])
        self.assertGreater(result["candles_upserted"], 0)

    def test_fetch_result_reports_fully_missing_closed_buckets(self) -> None:
        start = datetime(2026, 9, 2, 10, 30, tzinfo=THAI)
        batch_time = start + timedelta(minutes=10)
        batch = SourceBatch(
            source_id="alternate",
            request_time=batch_time - timedelta(seconds=2),
            received_time=batch_time + timedelta(seconds=2),
            latency_ms=1,
            response_hash="b" * 64,
            source_data_time=batch_time,
            observations={},
        )

        class Source:
            source_id = "alternate"

            def fetch_batch(self, _symbols):
                return batch

        class EmptyStorage:
            service_role_key = ""

            def upsert_observations(self, _rows):
                pass

            def observation_at(self, *_args, **_kwargs):
                return None

            def observations_between(self, *_args, **_kwargs):
                return []

            def previous_observation(self, *_args, **_kwargs):
                return None

            def upsert_candles(self, _rows, *, table):
                self.asserted_no_candle_rows.append((table, list(_rows)))

            asserted_no_candle_rows = []

        storage = EmptyStorage()
        result = fetch_once(Source(), storage)
        self.assertTrue(result["empty_candle_buckets"]["5m"])
        self.assertTrue(all(row["source"] == "alternate" for row in result["empty_candle_buckets"]["5m"]))
        self.assertTrue(all(row["symbol"] for row in result["empty_candle_buckets"]["5m"]))
        self.assertEqual(result["candles_upserted"], 0)
        self.assertEqual(storage.asserted_no_candle_rows, [
            ("candles_5m", []), ("candles_10m", []), ("candles_30m", []),
        ])

    def test_fetch_path_reports_two_hour_gap_once_then_builds_next_healthy_bucket(self) -> None:
        def batch_at(moment: datetime, volume: float) -> SourceBatch:
            return SourceBatch(
                source_id="alternate",
                request_time=moment - timedelta(seconds=2),
                received_time=moment + timedelta(seconds=2),
                latency_ms=1,
                response_hash=f"{int(moment.minute):064x}",
                source_data_time=moment,
                observations={"ADVANC": SourceObservation(
                    provenance="alternate", kind=DataKind.QUOTE_SNAPSHOT,
                    source_data_time=moment, symbol="ADVANC", source_symbol="ADVANC",
                    price=200, source_volume=volume,
                )},
            )

        class Source:
            source_id = "alternate"

            def __init__(self, batches):
                self.batches = iter(batches)

            def fetch_batch(self, _symbols):
                return next(self.batches)

        class Storage:
            service_role_key = ""

            def __init__(self, rows):
                self.rows = [row.copy() for row in rows]
                self.candle_writes = []

            def upsert_observations(self, values):
                for row in values:
                    if row.get("status") != "OK":
                        continue
                    key = (row["symbol"], row["observation_time"])
                    self.rows = [old for old in self.rows if (old["symbol"], old["observation_time"]) != key]
                    self.rows.append(row.copy())

            def observation_at(self, symbol, observation_time, *, source="oanor_set"):
                return next((row for row in self.rows if row["symbol"] == symbol and row["observation_time"] == observation_time), None)

            def observations_between(self, symbol, start, end, *, source="oanor_set"):
                left, right = datetime.fromisoformat(start), datetime.fromisoformat(end)
                return sorted(
                    [row.copy() for row in self.rows if row["symbol"] == symbol and row.get("status", "OK") == "OK"
                     and left <= datetime.fromisoformat(row["observation_time"]) < right],
                    key=lambda row: row["observation_time"],
                )

            def previous_observation(self, symbol, start, day_start, *, source="oanor_set"):
                left, right = datetime.fromisoformat(day_start), datetime.fromisoformat(start)
                rows = [row for row in self.rows if row["symbol"] == symbol and left <= datetime.fromisoformat(row["observation_time"]) < right]
                if not rows:
                    return None
                row = max(rows, key=lambda value: value["observation_time"])
                return {"source_volume": row["source_volume"], "observation_time": row["observation_time"]}

            def upsert_candles(self, values, *, table):
                self.candle_writes.append((table, [row.copy() for row in values]))

        first_time = datetime(2026, 9, 2, 12, 0, tzinfo=THAI)
        initial = observations(datetime(2026, 9, 2, 10, 0, tzinfo=THAI), 1)[0]
        initial["source"] = "alternate"
        initial["status"] = "OK"
        resumed = observations(first_time, 20)
        for row in resumed:
            row["source"] = "alternate"
            row["status"] = "OK"
        storage = Storage([initial])
        source = Source([batch_at(first_time, 1000), batch_at(first_time + timedelta(minutes=20), 1020)])

        first = fetch_once(source, storage)
        first_gaps = first["empty_candle_buckets"]["10m"]
        self.assertIn("2026-09-02T10:10:00+07:00", {row["timestamp"] for row in first_gaps if row["symbol"] == "ADVANC"})
        self.assertIn("2026-09-02T11:30:00+07:00", {row["timestamp"] for row in first_gaps if row["symbol"] == "ADVANC"})
        prior_candle = next(
            row for table, values in storage.candle_writes if table == "candles_10m"
            for row in values if row["symbol"] == "ADVANC" and row["timestamp"] == "2026-09-02T10:00:00+07:00"
        )
        self.assertEqual((prior_candle["health"], prior_candle["actual_observations"], prior_candle["missing_observations"]), ("invalid", 1, 9))
        self.assertEqual(prior_candle["gap_timestamps"], [f"2026-09-02T10:{minute:02d}:00+07:00" for minute in range(1, 10)])

        storage.rows.extend(row for row in resumed if row["observation_time"] != "2026-09-02T12:00:00+07:00")
        second = fetch_once(source, storage)
        second_gaps = second["empty_candle_buckets"]["10m"]
        self.assertNotIn("2026-09-02T10:10:00+07:00", {row["timestamp"] for row in second_gaps if row["symbol"] == "ADVANC"})
        latest_healthy = [row for table, values in storage.candle_writes if table == "candles_10m" for row in values
                          if row["symbol"] == "ADVANC" and row["timestamp"] == "2026-09-02T12:10:00+07:00"]
        self.assertTrue(latest_healthy)
        self.assertEqual(latest_healthy[-1]["health"], "healthy")


if __name__ == "__main__":
    unittest.main()
