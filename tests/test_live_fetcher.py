from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from src.live_fetcher import SOURCE, SYMBOLS
from src.live_fetcher.market_data.contracts import DataKind
from src.live_fetcher.market_data.fetch_once import build_closed_candles, fetch_once, recalculate_volume_deltas
from src.live_fetcher.market_data.oanor_client import (
    FetchResult,
    OanorClient,
    OanorEntitlementError,
    OanorTransientError,
    normalize_response,
)
from src.live_fetcher.operations.server import Application, build_health, main
from src.live_fetcher.market_data.source_adapters import OanorSourceAdapter, SourceBatch, SourceError, SourceObservation
from src.live_fetcher.market_data.supabase_storage import IncompleteStorageRead, StorageError, SupabaseStorage


THAI = ZoneInfo("Asia/Bangkok")


class FakeResponse:
    def __init__(self, payload: dict | bytes, headers: dict[str, str] | None = None) -> None:
        self.body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.headers = headers or {}

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


class MemoryStorage:
    service_role_key = "supabase-secret"

    def __init__(self) -> None:
        self.observations: list[dict] = []
        self.candles: list[dict] = []
        self.candles_5m: list[dict] = []
        self.candles_30m: list[dict] = []

    def upsert_observations(self, rows: list[dict]) -> None:
        for row in rows:
            match = next(
                (
                    old
                    for old in self.observations
                    if row.get("observation_time") is not None
                    and old.get("source", SOURCE) == row.get("source", SOURCE)
                    and old.get("symbol") == row.get("symbol")
                    and old.get("observation_time") == row.get("observation_time")
                ),
                None,
            )
            if match:
                match.clear()
                match.update(row.copy())
            else:
                self.observations.append(row.copy())

    def upsert_candles(self, rows: list[dict], *, table: str = "candles_10m") -> None:
        target = {
            "candles_5m": self.candles_5m,
            "candles_10m": self.candles,
            "candles_30m": self.candles_30m,
        }[table]
        for row in rows:
            key = (row.get("source", SOURCE), row["symbol"], row["interval"], row["timestamp"])
            target[:] = [
                old
                for old in target
                if (old.get("source", SOURCE), old["symbol"], old["interval"], old["timestamp"]) != key
            ]
            target.append(row.copy())

    def observation_at(self, symbol: str, observation_time: str, *, source: str = SOURCE) -> dict | None:
        return next(
            (
                row.copy()
                for row in self.observations
                if row["symbol"] == symbol and row.get("source", SOURCE) == source
                and row.get("observation_time") == observation_time
            ),
            None,
        )

    def observations_between(self, symbol: str, start: str, end: str, *, source: str = SOURCE) -> list[dict]:
        left = datetime.fromisoformat(start)
        right = datetime.fromisoformat(end)
        return [
            row.copy()
            for row in self.observations
            if row["symbol"] == symbol
            and row.get("source", SOURCE) == source
            and row["status"] == "OK"
            and left <= datetime.fromisoformat(row["observation_time"]) < right
        ]

    def previous_observation(self, symbol: str, start: str, day_start: str, *, source: str = SOURCE) -> dict | None:
        left = datetime.fromisoformat(day_start)
        right = datetime.fromisoformat(start)
        rows = [
            row
            for row in self.observations
            if row["symbol"] == symbol
            and row.get("source", SOURCE) == source
            and row["status"] == "OK"
            and left <= datetime.fromisoformat(row["observation_time"]) < right
        ]
        return max(rows, key=lambda row: row["observation_time"]).copy() if rows else None

    def health_rows(self, **_kwargs) -> tuple[list[dict], dict[str, list[dict]]]:
        return self.observations.copy(), {
            "5m": self.candles_5m.copy(),
            "10m": self.candles.copy(),
            "30m": self.candles_30m.copy(),
        }

    def candle_rows(
        self, symbol: str, interval: str, limit: int = 120, trade_date: str | None = None,
        received_before: str | None = None, source: str = SOURCE,
    ) -> list[dict]:
        source_rows = {
            "5m": self.candles_5m,
            "10m": self.candles,
            "30m": self.candles_30m,
        }
        rows = [row.copy() for row in source_rows[interval] if row["symbol"] == symbol
                and (trade_date is None or row.get("trade_date") == trade_date)
                and row.get("source", SOURCE) == source]
        return sorted(rows, key=lambda row: row["timestamp"], reverse=True)[:limit]


class ScriptedClient:
    api_key = "oanor-secret"

    def __init__(self, results: list[FetchResult]) -> None:
        self.results = iter(results)

    def fetch_quotes(self, symbols: tuple[str, ...]) -> FetchResult:
        self.symbols = symbols
        return next(self.results)


def result_at(minute: int, *, hash_suffix: str = "", include_kbank: bool = True) -> FetchResult:
    source_time = datetime(2026, 9, 2, 9, 30, 3, tzinfo=THAI) + timedelta(minutes=minute)
    digest = hashlib.sha256(f"{minute}{hash_suffix}".encode()).hexdigest()
    quotes = {
        symbol: {
            "symbol": symbol,
            "source_symbol": symbol,
            "price": 200 + index * 10 + minute,
            "source_volume": 100 + index * 100 + minute * 10,
        }
        for index, symbol in enumerate(SYMBOLS)
        if include_kbank or symbol != "KBANK"
    }
    return FetchResult(
        request_time=source_time.astimezone(UTC) - timedelta(milliseconds=500),
        received_time=source_time.astimezone(UTC) + timedelta(milliseconds=500),
        latency_ms=1000,
        response_hash=digest,
        source_data_time=source_time,
        quotes=quotes,
    )


def candle_rows(count: int, *, missing: int | None = None) -> list[dict]:
    rows = []
    for minute in range(count):
        actual_minute = minute + 1 if missing is not None and minute >= missing else minute
        observed = datetime(2026, 9, 2, 10, actual_minute, tzinfo=THAI)
        rows.append(
            {
                "symbol": "ADVANC",
                "observation_time": observed.isoformat(),
                "price": 200 + actual_minute,
                "source_volume": 1000 + actual_minute,
                "volume_delta": 1,
                "response_hash": hashlib.sha256(str(actual_minute).encode()).hexdigest(),
            }
        )
    return rows


class OanorTests(unittest.TestCase):
    def test_response_normalization_preserves_source_and_floors_later(self) -> None:
        source_time, quotes = normalize_response(
            {
                "meta": {"timestamp": "2026-09-02T10:05:42+07:00"},
                "data": {"quotes": [{"ticker": "ADVANC", "price": 200, "volume": 123}]},
            }
        )
        self.assertEqual(source_time.isoformat(), "2026-09-02T10:05:42+07:00")
        self.assertEqual(quotes["ADVANC"]["source_volume"], 123)
        storage = MemoryStorage()
        fetch_once(ScriptedClient([result_at(0)]), storage)
        row = next(row for row in storage.observations if row["symbol"] == "ADVANC")
        self.assertEqual(row["source_data_time"], "2026-09-02T09:30:03+07:00")
        self.assertEqual(row["observation_time"], "2026-09-02T09:30:00+07:00")

    def test_client_requests_both_symbols_once_and_retries_network_error(self) -> None:
        requests = []
        sleeps = []
        payload = {
            "success": True,
            "meta": {"timestamp": "2026-09-02T03:00:00Z"},
            "data": {"quotes": [{"ticker": "ADVANC", "price": 200, "volume": 123}]},
        }

        def opener(request, **_kwargs):
            requests.append(request)
            if len(requests) == 1:
                raise URLError("temporary")
            return FakeResponse(payload)

        client = OanorClient("secret", opener=opener, sleep=sleeps.append, clock=lambda: datetime.now(UTC))
        client.fetch_quotes(("ADVANC", "KBANK"))
        self.assertEqual(len(requests), 2)
        self.assertEqual(parse_qs(urlparse(requests[-1].full_url).query)["codes"], ["ADVANC,KBANK"])
        self.assertEqual(sleeps, [2])
        self.assertNotIn("secret", requests[-1].full_url)

    def test_invalid_json_retries_but_entitlement_does_not(self) -> None:
        calls = []
        client = OanorClient(
            "secret",
            opener=lambda *_args, **_kwargs: (calls.append(1) or FakeResponse(b"{")),
            sleep=lambda _seconds: None,
        )
        with self.assertRaises(OanorTransientError):
            client.fetch_quotes(("ADVANC", "KBANK"))
        self.assertEqual(len(calls), 2)

        denied_calls = []

        def denied(*_args, **_kwargs):
            denied_calls.append(1)
            raise HTTPError("https://example.invalid", 403, "denied", {}, None)

        with self.assertRaises(OanorEntitlementError):
            OanorClient("secret", opener=denied, sleep=lambda _seconds: None).fetch_quotes(("ADVANC",))
        self.assertEqual(len(denied_calls), 1)

    def test_rate_limit_retry_after_is_bounded(self) -> None:
        from email.message import Message

        calls = []
        sleeps = []
        headers = Message()
        headers["Retry-After"] = "30"

        def opener(*_args, **_kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise HTTPError("https://example.invalid", 429, "rate limited", headers, None)
            return FakeResponse({
                "meta": {"timestamp": datetime.now(UTC).isoformat()},
                "data": {"quotes": [{"ticker": "ADVANC", "price": 200, "volume": 10}]},
            })

        OanorClient("key", opener=opener, sleep=sleeps.append).fetch_quotes(("ADVANC",))
        self.assertEqual(sleeps, [5])
        self.assertEqual(len(calls), 2)

    def test_quota_and_malformed_payloads_are_non_retryable_and_classified(self) -> None:
        calls = []

        def quota_opener(*_args, **_kwargs):
            calls.append(1)
            return FakeResponse({
                "success": False, "message": "daily quota exceeded",
            })

        source = OanorSourceAdapter(OanorClient("key", opener=quota_opener, sleep=lambda _: None))
        with self.assertRaises(SourceError) as raised:
            source.fetch_batch(("ADVANC", "KBANK"))
        self.assertEqual(raised.exception.category, "quota")
        self.assertEqual(len(calls), 1)

        calls.clear()
        malformed = OanorSourceAdapter(OanorClient(
            "key", opener=lambda *_args, **_kwargs: (calls.append(1) or FakeResponse({
                "meta": {"timestamp": "2026-09-02T03:00:00Z"},
                "data": {"quotes": [{"ticker": "ADVANC", "price": 200, "volume": 10}, None]},
            })), sleep=lambda _: None,
        ))
        with self.assertRaises(SourceError) as raised:
            malformed.fetch_batch(("ADVANC", "KBANK"))
        self.assertEqual(raised.exception.category, "malformed")
        self.assertEqual(len(calls), 1)

    def test_provider_failure_reports_retryability_without_claiming_backfill(self) -> None:
        class FailureClient:
            source_id = SOURCE
            api_key = "provider-secret"

            def fetch_batch(self, _symbols):
                raise SourceError("quota depleted", category="quota")

        storage = MemoryStorage()
        result = fetch_once(FailureClient(), storage)
        self.assertEqual(result["recovery"]["error_category"], "quota")
        self.assertEqual(result["recovery"]["retry"], "do_not_retry")
        self.assertEqual(result["recovery"]["backfill"], "unsupported_by_oanor_quote_endpoint")
        self.assertTrue(all(row["status"] == "UNSUPPORTED_ENTITLEMENT" for row in storage.observations))


class SupabaseStorageTests(unittest.TestCase):
    def test_batch_e_mt5_read_is_dataset_scoped_and_requires_complete_pagination(self) -> None:
        requests = []
        dataset = "a" * 64
        row = {"dataset_id": dataset, "symbol": "ADVANC", "interval": "1m", "timestamp": "2026-11-06T03:00:00Z"}

        def opener(request, **_kwargs):
            requests.append(request)
            query = parse_qs(urlparse(request.full_url).query)
            offset = int(query["offset"][0])
            return FakeResponse([row] if offset == 0 else [], {"Content-Range": "0-0/1" if offset == 0 else "*/0"})

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        result = storage.batch_e_mt5_bars(dataset, ("ADVANC",), "2026-11-06", "2026-11-06",
                                          intervals=("1m",), include_imputed=False)
        self.assertEqual(result, [row])
        query = parse_qs(urlparse(requests[0].full_url).query)
        self.assertEqual(query["dataset_id"], [f"eq.{dataset}"])
        self.assertEqual(query["symbol"], ["in.(ADVANC)"])
        self.assertEqual(query["interval"], ["in.(1m)"])
        self.assertEqual(query["is_imputed"], ["eq.false"])
        self.assertEqual(requests[0].get_header("Prefer"), "count=exact")
        with self.assertRaises(ValueError):
            storage.batch_e_mt5_bars("latest", ("ADVANC",), "2026-11-06", "2026-11-06")

    def test_batch_e_mt5_rejects_unverifiable_pagination(self) -> None:
        row = {"dataset_id": "a" * 64, "symbol": "ADVANC", "interval": "1m", "timestamp": "2026-11-06T03:00:00Z"}
        storage = SupabaseStorage("https://project.supabase.co", "db-secret",
                                  opener=lambda *_args, **_kwargs: FakeResponse([row]))
        with self.assertRaises(IncompleteStorageRead):
            storage.batch_e_mt5_bars("a" * 64, ("ADVANC",), "2026-11-06", "2026-11-06", intervals=("1m",))

    def test_pi_fetch_readback_chunks_paired_history_longer_than_single_page_window(self) -> None:
        storage = SupabaseStorage("https://project.supabase.co", "db-secret")
        requests = []
        def read(fetch_id, symbols, start, end, *, intervals, include_imputed):
            requests.append((fetch_id, symbols, start, end, intervals, include_imputed))
            return [{"trade_date": start, "interval": interval} for interval in intervals]
        storage.batch_e_mt5_bars = read
        rows = storage.read_pi_mt5_fetch("a" * 64, ("ADVANC", "KBANK"), "2026-05-13", "2026-11-09")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0][2:4], ("2026-05-13", "2026-09-10"))
        self.assertEqual(requests[1][2:4], ("2026-09-11", "2026-11-09"))
        self.assertEqual(len(rows), 4)
        with self.assertRaises(ValueError):
            storage.read_pi_mt5_fetch("a" * 64, ("ADVANC",), "2026-11-09", "2026-05-13")

    def test_yahoo_external_daily_read_is_explicit_and_date_bounded(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"[]", {"Content-Range": "*/0"})

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        self.assertEqual(storage.yahoo_external_daily_rows(("^GSPC", "THB=X"), "2026-10-01", "2026-11-06"), [])
        query = parse_qs(urlparse(requests[0].full_url).query)
        self.assertEqual(query["symbol"], ["in.(^GSPC,THB=X)"])
        self.assertEqual(query["trade_date"], ["gte.2026-10-01", "lte.2026-11-06"])
        self.assertEqual(query["order"], ["symbol.asc,trade_date.asc,retrieved_at.asc"])
        with self.assertRaises(ValueError):
            storage.yahoo_external_daily_rows(("^GSPC", "BAD"), "2026-10-01", "2026-11-06")

    def test_yahoo_external_daily_read_keeps_distinct_receipt_revisions(self) -> None:
        rows = [
            {"symbol": "^GSPC", "trade_date": "2026-11-06", "retrieved_at": "2026-11-07T00:00:00Z"},
            {"symbol": "^GSPC", "trade_date": "2026-11-06", "retrieved_at": "2026-11-08T00:00:00Z"},
        ]
        storage = SupabaseStorage("https://project.supabase.co", "db-secret",
            opener=lambda *_args, **_kwargs: FakeResponse(rows, {"Content-Range": "0-1/2"}))
        actual = storage.yahoo_external_daily_rows(("^GSPC",), "2026-11-06", "2026-11-06")
        self.assertEqual([row["retrieved_at"] for row in actual],
                         ["2026-11-07T00:00:00Z", "2026-11-08T00:00:00Z"])

    def test_daily_market_history_is_source_isolated_and_range_bounded(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"[]")

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        storage.upsert_daily_market_history([{"source": "set_web_daily", "symbol": "ADVANC"}])
        rows = storage.daily_market_rows("ADVANC", "2026-10-01", "2026-10-31", limit=90)
        self.assertEqual(rows, [])
        upsert_query = parse_qs(urlparse(requests[0].full_url).query)
        self.assertEqual(upsert_query["on_conflict"], ["source,symbol,trade_date"])
        select_query = parse_qs(urlparse(requests[1].full_url).query)
        self.assertEqual(select_query["source"], ["eq.set_web_daily"])
        self.assertEqual(select_query["trade_date"], ["gte.2026-10-01", "lte.2026-10-31"])
        self.assertEqual(select_query["limit"], ["31"])
        self.assertEqual(select_query["order"], ["trade_date.asc"])
        with self.assertRaises(ValueError):
            storage.daily_market_rows("ADVANC", "2026-10-01", "2026-11-01")
        with self.assertRaises(ValueError):
            storage.daily_market_rows("BBL", "2026-10-01", "2026-10-31")

    def test_outcome_rows_uses_explicit_source_and_preserves_default(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"[]")

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        storage.outcome_rows("ADVANC")
        storage.outcome_rows("ADVANC", source="selected_official_close")
        self.assertEqual(
            parse_qs(urlparse(requests[0].full_url).query)["source"],
            [f"eq.{SOURCE}"],
        )
        self.assertEqual(
            parse_qs(urlparse(requests[1].full_url).query)["source"],
            ["eq.selected_official_close"],
        )
        with self.assertRaises(ValueError):
            storage.outcome_rows("ADVANC", source=" ")

    def test_upsert_uses_unique_key_and_keeps_service_key_out_of_url(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"")

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        storage.upsert_observations([{"symbol": "ADVANC", "observation_time": "2026-09-02T03:00:00Z"}])
        request = requests[0]
        self.assertEqual(
            parse_qs(urlparse(request.full_url).query)["on_conflict"],
            ["source,symbol,observation_time"],
        )
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual(headers["authorization"], "Bearer db-secret")
        self.assertIn("resolution=merge-duplicates", headers["prefer"])
        self.assertNotIn("db-secret", request.full_url)

    def test_market_data_reads_and_candle_upserts_are_source_scoped(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"[]")

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        storage.upsert_candles([{
            "source": "alternate", "symbol": "ADVANC", "interval": "5m",
            "timestamp": "2026-09-02T03:00:00Z",
        }], table="candles_5m")
        storage.observation_at("ADVANC", "2026-09-02T03:00:00Z", source="alternate")
        storage.observations_between("ADVANC", "a", "b", source="alternate")
        storage.previous_observation("ADVANC", "b", "a", source="alternate")
        self.assertEqual(parse_qs(urlparse(requests[0].full_url).query)["on_conflict"],
                         ["source,symbol,interval,timestamp"])
        for request in requests[1:]:
            self.assertEqual(parse_qs(urlparse(request.full_url).query)["source"], ["eq.alternate"])
        self.assertIn("source", parse_qs(urlparse(requests[3].full_url).query)["select"][0].split(","))

    def test_health_rows_only_include_oanor_source(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"[]")

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        storage.health_rows()
        self.assertEqual(len(requests), 4)
        for request in requests:
            query = parse_qs(urlparse(request.full_url).query)
            self.assertEqual(query["source"], [f"eq.{SOURCE}"])

    def test_upsert_omits_generated_thai_time_columns(self) -> None:
        requests = []

        def opener(request, **_kwargs):
            requests.append(request)
            return FakeResponse(b"")

        storage = SupabaseStorage("https://project.supabase.co", "db-secret", opener=opener)
        storage.upsert_observations([
            {
                "symbol": "ADVANC",
                "observation_time": "2026-09-02T03:00:00Z",
                "observation_time_thaitime": "2026-09-02T10:00:00",
            }
        ])
        self.assertNotIn("observation_time_thaitime", requests[0].data.decode("utf-8"))


class AggregationTests(unittest.TestCase):
    def test_volume_delta_and_provider_reset(self) -> None:
        rows = [
            {"observation_time": (datetime(2026, 9, 2, 10, index, tzinfo=THAI)).isoformat(), "source_volume": volume}
            for index, volume in enumerate((100, 103, 101))
        ]
        recalculate_volume_deltas(rows, None)
        self.assertEqual([row["volume_delta"] for row in rows], [None, 3, None])

    def test_alternate_source_keeps_contiguous_persisted_volume_anchor(self) -> None:
        storage = MemoryStorage()
        start = datetime(2026, 9, 2, 9, 59, tzinfo=THAI)
        rows = []
        for offset in range(36):
            observed = start + timedelta(minutes=offset)
            rows.append({
                "batch_id": str(offset), "symbol": "ADVANC", "source": "alternate",
                "source_symbol": "ADVANC.X", "request_time": observed.isoformat(),
                "received_time": observed.isoformat(), "source_data_time": observed.isoformat(),
                "observation_time": observed.isoformat(), "price": 200 + offset,
                "source_volume": 2000 + offset, "volume_delta": None,
                "response_hash": hashlib.sha256(str(offset).encode()).hexdigest(), "status": "OK",
            })
        storage.upsert_observations(rows)
        source_time = datetime(2026, 9, 2, 10, 35, tzinfo=THAI)
        batch = SourceBatch(
            source_id="alternate", request_time=source_time - timedelta(seconds=1),
            received_time=source_time + timedelta(seconds=1), latency_ms=1,
            response_hash="f" * 64, source_data_time=source_time,
            observations={"ADVANC": SourceObservation(
                provenance="alternate", kind=DataKind.QUOTE_SNAPSHOT,
                source_data_time=source_time, symbol="ADVANC", source_symbol="ADVANC.X",
                price=236, source_volume=2036,
            )},
        )

        class Client:
            source_id = "alternate"

            def fetch_batch(self, _symbols):
                return batch

        result = fetch_once(Client(), storage)
        first_minute = next(
            row for row in storage.observations
            if row.get("source") == "alternate" and row.get("observation_time") == "2026-09-02T10:00:00+07:00"
        )
        first_candle = next(
            row for row in storage.candles
            if row.get("source") == "alternate" and row["timestamp"] == "2026-09-02T10:00:00+07:00"
        )
        self.assertEqual(first_minute["volume_delta"], 1)
        self.assertEqual((first_candle["health"], first_candle["volume"]), ("healthy", 10))
        self.assertEqual(result["symbols"]["ADVANC"]["status"], "OK")

    def test_complete_closed_candle(self) -> None:
        candles = build_closed_candles(
            candle_rows(10),
            symbol="ADVANC",
            now=datetime(2026, 9, 2, 10, 10, 1, tzinfo=THAI),
        )
        self.assertEqual(len(candles), 1)
        self.assertEqual((candles[0]["open"], candles[0]["high"], candles[0]["low"], candles[0]["close"]), (200, 209, 200, 209))
        self.assertEqual(candles[0]["volume"], 10)
        self.assertTrue(candles[0]["is_complete"])

    def test_complete_closed_five_minute_candle(self) -> None:
        candles = build_closed_candles(
            candle_rows(5),
            symbol="ADVANC",
            now=datetime(2026, 9, 2, 10, 5, 1, tzinfo=THAI),
            candle_minutes=5,
        )
        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["interval"], "5m")
        self.assertEqual(candles[0]["volume"], 5)

    def test_complete_closed_thirty_minute_candle(self) -> None:
        candles = build_closed_candles(
            candle_rows(30),
            symbol="ADVANC",
            now=datetime(2026, 9, 2, 10, 30, 1, tzinfo=THAI),
            candle_minutes=30,
        )
        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["interval"], "30m")
        self.assertEqual(candles[0]["volume"], 30)

    def test_single_gap_is_persistable_as_degraded_and_multiple_gaps_are_invalid(self) -> None:
        after_close = datetime(2026, 9, 2, 10, 10, 1, tzinfo=THAI)
        two_missing = build_closed_candles(candle_rows(8), symbol="ADVANC", now=after_close)
        self.assertEqual(two_missing[0]["health"], "invalid")
        one_gap = build_closed_candles(
            candle_rows(10, missing=5), symbol="ADVANC", now=after_close,
        )[0]
        self.assertEqual(one_gap["health"], "degraded")
        self.assertEqual((one_gap["expected_observations"], one_gap["actual_observations"]), (10, 9))
        self.assertEqual(one_gap["coverage_ratio"], 0.9)
        self.assertEqual(one_gap["missing_observations"], 1)
        self.assertEqual(one_gap["quality_flags"], ["POLLING_SNAPSHOT_APPROXIMATION", "MISSING_OBSERVATION", "PARTIAL_CANDLE", "VOLUME_UNAVAILABLE"])
        self.assertFalse(one_gap["is_imputed"])
        self.assertIsNone(one_gap["volume"])
        rows = candle_rows(10)
        rows = [row for row in rows if row["observation_time"] not in {
            datetime(2026, 9, 2, 10, 4, tzinfo=THAI).isoformat(),
            datetime(2026, 9, 2, 10, 5, tzinfo=THAI).isoformat(),
        }]
        two_gaps = build_closed_candles(
            rows, symbol="ADVANC", now=after_close, max_missing_observations=1,
        )[0]
        self.assertEqual(two_gaps["health"], "invalid")
        self.assertIn("QUALITY_THRESHOLD_EXCEEDED", two_gaps["quality_flags"])
        self.assertEqual(
            build_closed_candles(
                candle_rows(10), symbol="ADVANC",
                now=datetime(2026, 9, 2, 10, 10, tzinfo=THAI),
            ),
            [],
        )
        self.assertEqual(
            build_closed_candles(
                candle_rows(5, missing=2), symbol="ADVANC",
                now=after_close, candle_minutes=5,
            )[0]["health"],
            "degraded",
        )

    def test_next_complete_candle_recovers_health_after_prior_gap(self) -> None:
        rows = candle_rows(15)
        rows = [row for row in rows if row["observation_time"] != datetime(2026, 9, 2, 10, 3, tzinfo=THAI).isoformat()]
        candles = build_closed_candles(
            rows,
            symbol="ADVANC",
            now=datetime(2026, 9, 2, 10, 15, 1, tzinfo=THAI),
            candle_minutes=5,
        )
        self.assertEqual([row["health"] for row in candles], ["degraded", "healthy", "healthy"])

    def test_persisted_rows_build_separate_symbol_candles_after_restart(self) -> None:
        storage = MemoryStorage()
        for minute in range(31):
            fetch_once(ScriptedClient([result_at(minute)]), storage)
        self.assertEqual({row["symbol"] for row in storage.candles}, set(SYMBOLS))
        self.assertEqual(len(storage.candles), 3 * len(SYMBOLS))
        self.assertEqual(len(storage.candles_5m), 6 * len(SYMBOLS))
        self.assertEqual(len(storage.candles_30m), len(SYMBOLS))
        self.assertTrue(all(row["interval"] == "5m" for row in storage.candles_5m))
        self.assertTrue(all(row["interval"] == "30m" for row in storage.candles_30m))
        advanc = next(row for row in storage.candles if row["symbol"] == "ADVANC")
        self.assertIsNone(advanc["volume"])

    def test_duplicate_minute_is_upserted_and_hash_change_marks_revision(self) -> None:
        storage = MemoryStorage()
        first = result_at(0)
        fetch_once(ScriptedClient([first]), storage)
        repeated = fetch_once(ScriptedClient([first]), storage)
        successful = [row for row in storage.observations if row["status"] == "OK"]
        self.assertEqual(len(successful), len(SYMBOLS))
        self.assertFalse(repeated["symbols"]["ADVANC"]["revision_detected"])

        revised = fetch_once(ScriptedClient([result_at(0, hash_suffix="revision")]), storage)
        successful = [row for row in storage.observations if row["status"] == "OK"]
        self.assertEqual(len(successful), len(SYMBOLS))
        self.assertTrue(revised["symbols"]["ADVANC"]["revision_detected"])

    def test_missing_symbol_is_recorded_without_blocking_other_symbol(self) -> None:
        storage = MemoryStorage()
        response = fetch_once(ScriptedClient([result_at(0, include_kbank=False)]), storage)
        self.assertEqual(response["status"], "partial")
        self.assertEqual(response["symbols"]["ADVANC"]["status"], "OK")
        self.assertEqual(response["symbols"]["KBANK"]["status"], "NO_DATA")


class ServerTests(unittest.TestCase):
    def test_workbench_health_and_export_are_read_only_get_routes(self) -> None:
        app = Application(MemoryStorage(), None, "fetch-secret")
        for route in ("/api/workbench/health", "/api/workbench/export?format=json"):
            status, _, body = app.handle("POST", route, {})
            self.assertEqual(status, 405)
            self.assertIn(b"Method not allowed", body)

    def test_local_candle_api_reads_daily_history_without_using_polling_candles(self) -> None:
        class DailyStorage(MemoryStorage):
            def daily_market_rows(self, symbol, start_date, end_date, **kwargs):
                self.daily_request = (symbol, start_date, end_date, kwargs)
                return [{"source": "set_web_daily", "trade_date": "2026-10-01", "close": 102}]

        storage = DailyStorage()
        app = Application(storage, None, "fetch-secret")
        status, _, body = app.handle(
            "GET", "/api/candles?symbol=ADVANC&interval=1d&source=set_web_daily&from=2026-10-01&to=2026-10-31", {},
        )
        payload = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "set_web_daily")
        self.assertEqual(payload["candles"][0]["close"], 102)
        self.assertEqual(storage.daily_request[:3], ("ADVANC", "2026-10-01", "2026-10-31"))
        self.assertEqual(storage.candles, [])

    def test_vercel_candle_api_selects_the_daily_source_and_range(self) -> None:
        from api.candles import read_candles

        class DailyStorage:
            def daily_market_rows(self, symbol, start_date, end_date, **kwargs):
                self.request = (symbol, start_date, end_date, kwargs)
                return [{"source": "set_web_daily", "trade_date": "2026-10-01"}]

            def candle_rows(self, *_args, **_kwargs):
                raise AssertionError("daily requests must not read Settrade polling candles")

        storage = DailyStorage()
        status, payload = read_candles(storage, {
            "symbol": ["ADVANC"], "interval": ["1d"], "source": ["set_web_daily"],
            "from": ["2026-10-01"], "to": ["2026-10-31"],
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "set_web_daily")
        self.assertEqual(storage.request[:3], ("ADVANC", "2026-10-01", "2026-10-31"))
        status, error = read_candles(storage, {
            "symbol": ["ADVANC"], "interval": ["1d"], "source": ["settrade_web"],
        })
        self.assertEqual(status, 400)
        self.assertEqual(error["error"], "Invalid candle query")

    def test_prediction_route_requires_secret_and_calls_action(self) -> None:
        calls = []
        app = Application(
            MemoryStorage(),
            lambda: {"status": "ok"},
            "fetch-secret",
            lambda: (calls.append(1) or {"status": "degraded", "rows_created": 12}),
        )
        status, _, _ = app.handle("POST", "/predict", {})
        self.assertEqual(status, 401)
        status, _, body = app.handle("POST", "/predict", {"x-fetch-secret": "fetch-secret"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["rows_created"], 12)
        self.assertEqual(calls, [1])

    def test_candle_api_returns_selected_symbol_and_interval(self) -> None:
        storage = MemoryStorage()
        storage.candles_5m.append({
            "symbol": "ADVANC",
            "source": "settrade_web",
            "timestamp": "2026-09-02T10:00:00+07:00",
            "bar_end": "2026-09-02T10:05:00+07:00",
            "open": 200,
            "high": 201,
            "low": 199,
            "close": 200.5,
            "volume": 10,
            "health": "degraded",
            "expected_observations": 5,
            "actual_observations": 4,
            "missing_observations": 1,
            "coverage_ratio": 0.8,
            "gap_timestamps": ["2026-09-02T10:02:00+07:00"],
            "is_imputed": False,
            "imputation_method": None,
            "quality_flags": ["MISSING_OBSERVATION", "PARTIAL_CANDLE"],
        })
        app = Application(storage, lambda: {"status": "ok"}, "fetch-secret")
        status, _, body = app.handle("GET", "/api/candles?symbol=ADVANC&interval=5m&limit=10", {})
        payload = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(payload["symbol"], "ADVANC")
        self.assertEqual(payload["interval"], "5m")
        self.assertEqual(len(payload["candles"]), 1)
        self.assertEqual(payload["candles"][0]["health"], "degraded")
        self.assertEqual(payload["candles"][0]["coverage_ratio"], 0.8)

    def test_candle_api_rejects_unknown_interval(self) -> None:
        app = Application(MemoryStorage(), lambda: {"status": "ok"}, "fetch-secret")
        status, _, body = app.handle("GET", "/api/candles?symbol=ADVANC&interval=1h", {})
        self.assertEqual(status, 400)
        self.assertIn("Invalid candle query", body.decode())

    def test_runtime_configuration_rejects_non_ascii_secret(self) -> None:
        import os

        names = (
            "OANOR_SET_API_KEY",
            "SUPABASE_URL",
            "SUPABASE_SERVICE_ROLE_KEY",
            "FETCH_ENDPOINT_SECRET",
        )
        old = {name: os.environ.get(name) for name in names}
        try:
            os.environ.update({name: "ascii-value" for name in names})
            os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "ภาษาไทย"
            with self.assertRaises(SystemExit) as raised:
                main()
            self.assertIn("SUPABASE_SERVICE_ROLE_KEY must contain ASCII characters only", str(raised.exception))
        finally:
            for name, value in old.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_fetch_endpoint_requires_secret(self) -> None:
        called = []
        app = Application(MemoryStorage(), lambda: (called.append(True) or {"status": "ok"}), "fetch-secret")
        status, _, _ = app.handle("POST", "/fetch", {})
        self.assertEqual(status, 401)
        self.assertFalse(called)
        status, _, _ = app.handle("POST", "/fetch", {"x-fetch-secret": "fetch-secret"})
        self.assertEqual(status, 200)
        self.assertTrue(called)

    def test_health_is_separate_per_symbol(self) -> None:
        storage = MemoryStorage()
        now = datetime(2026, 9, 2, 10, 6, tzinfo=THAI)
        success = {
            "batch_id": "batch",
            "symbol": "ADVANC",
            "status": "OK",
            "error_message": None,
            "request_time": (now - timedelta(seconds=61)).isoformat(),
            "received_time": (now - timedelta(seconds=60)).isoformat(),
            "source_data_time": (now - timedelta(seconds=61)).isoformat(),
            "observation_time": datetime(2026, 9, 2, 10, 5, tzinfo=THAI).isoformat(),
            "latency_ms": 500,
            "data_delay_seconds": 1,
        }
        storage.observations.append(success)
        storage.candles.append({"symbol": "ADVANC", "bar_end": datetime(2026, 9, 2, 10, 0, tzinfo=THAI).isoformat()})
        health = build_health(storage, now=now)
        self.assertEqual(health["symbols"]["ADVANC"]["status"], "HEALTHY")
        self.assertTrue(health["symbols"]["ADVANC"]["candle_ready"])
        self.assertTrue(health["symbols"]["ADVANC"]["candles"]["10m"]["available"])
        self.assertFalse(health["symbols"]["ADVANC"]["candles"]["30m"]["available"])
        self.assertEqual(health["symbols"]["KBANK"]["status"], "NO_DATA")
        self.assertEqual(health["database"], "ok")

        weekend = build_health(storage, now=datetime(2026, 9, 5, 10, 6, tzinfo=THAI))
        self.assertEqual(weekend["symbols"]["ADVANC"]["status"], "MARKET_CLOSED")

    def test_database_failure_never_returns_secret(self) -> None:
        class BrokenStorage(MemoryStorage):
            def health_rows(self, **_kwargs):
                raise StorageError("failed with supabase-secret")

        app = Application(BrokenStorage(), lambda: (_ for _ in ()).throw(StorageError("supabase-secret")), "fetch-secret")
        status, _, body = app.handle("POST", "/fetch", {"x-fetch-secret": "fetch-secret"})
        self.assertEqual(status, 503)
        self.assertNotIn(b"supabase-secret", body)
        health = build_health(BrokenStorage())
        self.assertNotIn("supabase-secret", json.dumps(health))
        self.assertEqual(health["database"], "error")
        status, _, body = app.handle("GET", "/health", {})
        self.assertEqual(status, 503)
        self.assertNotIn(b"supabase-secret", body)


if __name__ == "__main__":
    unittest.main()
