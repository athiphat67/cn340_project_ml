from __future__ import annotations

from datetime import UTC, datetime, timedelta
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.live_fetcher import SOURCE, SYMBOLS
from src.live_fetcher.market_data.contracts import DataKind
from src.live_fetcher.market_data.fetch_once import _observation_row, fetch_once
from src.live_fetcher.market_data.oanor_client import FetchResult, OanorEntitlementError, OanorTransientError
from src.live_fetcher.market_data.source_adapters import (
    OanorSourceAdapter,
    SourceBatch,
    SourceError,
    SourceObservation,
    fetch_batch,
)


class SourceAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_time = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
        self.result = FetchResult(
            request_time=self.source_time,
            received_time=self.source_time,
            latency_ms=17,
            response_hash="a" * 64,
            source_data_time=self.source_time,
            quotes={"ADVANC": {
                "symbol": "ADVANC", "source_symbol": "ADVANC",
                "price": 210.5, "source_volume": 1200.0,
            }},
        )

    def test_oanor_adapter_returns_provider_neutral_batch(self) -> None:
        class Client:
            api_key = "secret"
            url = "https://example.invalid/feed"

            def fetch_quotes(self, symbols):
                self.symbols = symbols
                return self.result

        client = Client()
        client.result = self.result
        adapter = OanorSourceAdapter(client)  # type: ignore[arg-type]
        batch = adapter.fetch_batch(("ADVANC",))

        self.assertIsInstance(batch, SourceBatch)
        self.assertEqual(client.symbols, ("ADVANC",))
        self.assertEqual(batch.source_data_time, self.source_time)
        self.assertEqual(batch.observations["ADVANC"], SourceObservation(
            provenance="oanor_set", kind=DataKind.QUOTE_SNAPSHOT,
            source_data_time=self.source_time, symbol="ADVANC", source_symbol="ADVANC",
            price=210.5, source_volume=1200.0,
        ))
        self.assertFalse(hasattr(batch.observations["ADVANC"], "provider"))

    def test_legacy_injected_client_is_normalized_at_boundary(self) -> None:
        class LegacyClient:
            def fetch_quotes(self, symbols):
                return self.result

        client = LegacyClient()
        client.result = self.result
        batch = fetch_batch(client, ("ADVANC",))
        self.assertEqual(batch.response_hash, "a" * 64)
        self.assertEqual(batch.observations["ADVANC"].price, 210.5)

    def test_alternate_provider_metadata_flows_to_observation_row(self) -> None:
        batch = SourceBatch(
            source_id="market_feed_x", request_time=self.source_time,
            received_time=self.source_time, latency_ms=17, response_hash="b" * 64,
            source_data_time=self.source_time,
            observations={"ADVANC": SourceObservation(
                provenance="market_feed_x", kind=DataKind.QUOTE_SNAPSHOT,
                source_data_time=self.source_time, symbol="ADVANC", source_symbol="ADVANC.X",
                price=210.5, source_volume=1200.0,
            )},
        )
        row = _observation_row(batch, "batch-id", batch.observations["ADVANC"])
        self.assertEqual(row["source"], "market_feed_x")
        self.assertEqual(row["source_symbol"], "ADVANC.X")
        self.assertNotEqual(row["response_hash"], batch.response_hash)

    def test_oanor_observation_preserves_batch_response_hash(self) -> None:
        class Client:
            api_key = "secret"
            url = "https://example.invalid"

            def fetch_quotes(self, _symbols):
                return self.result

        client = Client()
        client.result = self.result
        batch = OanorSourceAdapter(client).fetch_batch(("ADVANC",))
        row = _observation_row(batch, "batch-id", batch.observations["ADVANC"])
        self.assertEqual(row["response_hash"], self.result.response_hash)

    def test_non_quote_kind_is_rejected_before_persistence(self) -> None:
        batch = SourceBatch(
            source_id="bar_feed", request_time=self.source_time, received_time=self.source_time,
            latency_ms=17, response_hash="c" * 64, source_data_time=self.source_time,
            observations={"ADVANC": SourceObservation(
                provenance="bar_feed", kind=DataKind.TRUE_1M_BAR,
                source_data_time=self.source_time, symbol="ADVANC", source_symbol="ADVANC",
                price=210.5, source_volume=1200.0,
            )},
        )
        with self.assertRaisesRegex(ValueError, "quote_snapshot required"):
            _observation_row(batch, "batch-id", batch.observations["ADVANC"])

    def test_naive_observation_source_time_is_rejected_as_contract_error(self) -> None:
        batch = SourceBatch(
            source_id="market_feed_x", request_time=self.source_time,
            received_time=self.source_time, latency_ms=1, response_hash="g" * 64,
            source_data_time=self.source_time,
            observations={"ADVANC": SourceObservation(
                provenance="market_feed_x", kind=DataKind.QUOTE_SNAPSHOT,
                source_data_time=datetime(2026, 9, 28, 9), symbol="ADVANC",
                source_symbol="ADVANC.X", price=210.5, source_volume=1200.0,
            )},
        )
        with self.assertRaisesRegex(ValueError, "source_data_time must be timezone-aware"):
            _observation_row(batch, "batch-id", batch.observations["ADVANC"])

    def test_missing_symbol_message_preserves_oanor_and_generalizes_other_sources(self) -> None:
        class Storage:
            service_role_key = "secret"

            def upsert_observations(self, rows):
                self.rows = rows

            def upsert_candles(self, _rows, **_kwargs):
                pass

        expected = {
            SOURCE: "Oanor response did not contain requested symbol",
            "market_feed_x": "source batch did not contain requested symbol",
        }
        for source_id, message in expected.items():
            with self.subTest(source=source_id):
                batch = SourceBatch(
                    source_id=source_id, request_time=self.source_time,
                    received_time=self.source_time, latency_ms=1,
                    response_hash="h" * 64, source_data_time=self.source_time,
                    observations={},
                )

                class Source:
                    def fetch_batch(self, _symbols):
                        return batch

                storage = Storage()
                result = fetch_once(Source(), storage)
                self.assertEqual(result["symbols"]["ADVANC"]["error"], message)
                self.assertEqual(storage.rows[0]["error_message"], message)

    def test_provider_errors_keep_quota_and_retry_after_categories(self) -> None:
        class Client:
            def fetch_quotes(self, _symbols):
                raise OanorEntitlementError("quota exhausted")

        with self.assertRaises(SourceError) as caught:
            OanorSourceAdapter(Client()).fetch_batch(("ADVANC",))  # type: ignore[arg-type]
        self.assertEqual(caught.exception.category, "quota")

        class TransientClient:
            def fetch_quotes(self, _symbols):
                raise OanorTransientError("temporarily unavailable", retry_after_seconds=12)

        with self.assertRaises(SourceError) as caught:
            OanorSourceAdapter(TransientClient()).fetch_batch(("ADVANC",))  # type: ignore[arg-type]
        self.assertEqual(caught.exception.category, "transient")
        self.assertEqual(caught.exception.retry_after_seconds, 12)

    def test_quota_error_does_not_request_an_automatic_retry(self) -> None:
        class QuotaSource:
            source_id = "market_feed_x"

            def fetch_batch(self, _symbols):
                raise SourceError("quota exhausted", category="quota")

        class Storage:
            service_role_key = "secret"

            def upsert_observations(self, rows):
                self.rows = rows

        storage = Storage()
        result = fetch_once(QuotaSource(), storage)
        self.assertEqual(result["recovery"]["retry"], "do_not_retry")
        self.assertTrue(all(row["source"] == "market_feed_x" for row in storage.rows))

    def test_settrade_block_is_persisted_under_its_source_without_fallback(self) -> None:
        class BlockedSource:
            source_id = "settrade_web"

            def fetch_batch(self, _symbols):
                raise SourceError("Settrade HTTP 429", category="blocked")

        class Storage:
            service_role_key = "secret"

            def upsert_observations(self, rows):
                self.rows = rows

        storage = Storage()
        result = fetch_once(BlockedSource(), storage)
        self.assertEqual(result["recovery"]["error_category"], "blocked")
        self.assertEqual({row["source"] for row in storage.rows}, {"settrade_web"})
        self.assertTrue(all(row["status"] == "ERROR" for row in storage.rows))

    def test_non_oanor_revision_hash_is_symbol_local(self) -> None:
        source_id = "future_provider_x"
        source_time = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        received = datetime(2026, 9, 29, 2, 32, tzinfo=UTC)

        def batch(response_hash: str, kbank_price: float) -> SourceBatch:
            observations = {
                symbol: SourceObservation(
                    provenance=source_id, kind=DataKind.QUOTE_SNAPSHOT,
                    source_data_time=source_time, symbol=symbol, source_symbol=symbol,
                    price=350.0 if symbol == "ADVANC" else kbank_price, source_volume=100.0,
                )
                for symbol in ("ADVANC", "KBANK")
            }
            return SourceBatch(
                source_id=source_id, request_time=source_time, received_time=received,
                latency_ms=1, response_hash=response_hash, source_data_time=source_time,
                observations=observations,
            )

        class Source:
            def __init__(self):
                self.source_id = source_id
                self.result = batch("a" * 64, 245.0)

            def fetch_batch(self, _symbols):
                return self.result

        class Storage:
            service_role_key = "secret"

            def __init__(self):
                self.rows = {}

            def upsert_observations(self, rows):
                for row in rows:
                    if row["status"] == "OK":
                        self.rows[(row["symbol"], row["observation_time"])] = row.copy()

            def observation_at(self, symbol, observation_time, **_kwargs):
                return self.rows.get((symbol, observation_time))

            def observations_between(self, *_args, **_kwargs): return []
            def previous_observation(self, *_args, **_kwargs): return None
            def upsert_candles(self, *_args, **_kwargs): pass

        source, storage = Source(), Storage()
        clock = lambda: received
        fetch_once(source, storage, clock=clock)
        source.result = batch("b" * 64, 246.0)
        second = fetch_once(source, storage, clock=clock)
        self.assertFalse(second["symbols"]["ADVANC"]["revision_detected"])
        self.assertTrue(second["symbols"]["KBANK"]["revision_detected"])
        self.assertNotEqual(
            storage.rows[("ADVANC", source_time.isoformat())]["response_hash"],
            storage.rows[("KBANK", source_time.isoformat())]["response_hash"],
        )

    def test_partial_source_batch_persists_valid_quotes_and_marks_missing_symbols(self) -> None:
        quote = SourceObservation(
            provenance="settrade_web", kind=DataKind.QUOTE_SNAPSHOT,
            source_data_time=self.source_time, symbol="ADVANC", source_symbol="ADVANC",
            price=210.5, source_volume=1200.0,
        )
        batch = SourceBatch(
            source_id="settrade_web", request_time=self.source_time, received_time=self.source_time,
            latency_ms=1, response_hash="a" * 64, source_data_time=self.source_time,
            observations={"ADVANC": quote},
        )

        class Source:
            source_id = "settrade_web"

            def fetch_batch(self, _symbols):
                return batch

        class Storage:
            service_role_key = "secret"

            def __init__(self):
                self.rows = {}

            def upsert_observations(self, rows):
                self.rows.update({row["symbol"]: row.copy() for row in rows})

            def observation_at(self, *_args, **_kwargs): return None
            def observations_between(self, *_args, **_kwargs): return []
            def previous_observation(self, *_args, **_kwargs): return None
            def upsert_candles(self, *_args, **_kwargs): pass

        storage = Storage()
        result = fetch_once(Source(), storage, clock=lambda: self.source_time)
        rows = storage.rows
        self.assertEqual(result["status"], "partial")
        self.assertEqual(rows["ADVANC"]["status"], "OK")
        self.assertEqual(rows["ADVANC"]["price"], 210.5)
        self.assertTrue(all(rows[symbol]["status"] == "NO_DATA" for symbol in SYMBOLS if symbol != "ADVANC"))

    def test_source_batch_rejects_naive_source_time(self) -> None:
        with self.assertRaisesRegex(ValueError, "source_data_time must be timezone-aware"):
            SourceBatch(
                source_id="market_feed_x", request_time=self.source_time,
                received_time=self.source_time, latency_ms=1, response_hash="d" * 64,
                source_data_time=datetime(2026, 9, 28, 9), observations={},
            )

    def test_alternate_source_provenance_reaches_derived_candles(self) -> None:
        received = datetime(2026, 9, 28, 3, 5, 30, tzinfo=UTC)
        source_time = received - timedelta(seconds=1)
        batch = SourceBatch(
            source_id="market_feed_x", request_time=received - timedelta(seconds=5),
            received_time=received, latency_ms=4, response_hash="e" * 64,
            source_data_time=source_time,
            observations={"ADVANC": SourceObservation(
                provenance="market_feed_x", kind=DataKind.QUOTE_SNAPSHOT,
                source_data_time=source_time, symbol="ADVANC", source_symbol="ADVANC.X",
                price=210.5, source_volume=1200.0,
            )},
        )

        class Storage:
            service_role_key = "secret"

            def __init__(self):
                self.rows = [
                    {
                        "symbol": "ADVANC", "source": "market_feed_x", "source_symbol": "ADVANC.X",
                        "observation_time": datetime(2026, 9, 28, 10, minute, tzinfo=ZoneInfo("Asia/Bangkok")).isoformat(),
                        "source_volume": 1190 + minute, "volume_delta": 1, "price": 210.0,
                        "response_hash": str(minute), "status": "OK",
                    }
                    for minute in range(0, 5)
                ]
                self.candles = []

            def upsert_observations(self, rows):
                for row in rows:
                    if row.get("observation_time"):
                        self.rows = [old for old in self.rows if old["observation_time"] != row["observation_time"]]
                    self.rows.append(row.copy())

            def observation_at(self, *_args, **_kwargs):
                return None

            def observations_between(self, symbol, _start, _end, **_kwargs):
                return [row.copy() for row in self.rows if row["symbol"] == symbol and row["status"] == "OK"]

            def previous_observation(self, *_args, **_kwargs):
                return None

            def upsert_candles(self, rows, **_kwargs):
                self.candles.extend(row.copy() for row in rows)

        class Source:
            source_id = "market_feed_x"

            def fetch_batch(self, _symbols):
                return batch

        storage = Storage()
        fetch_once(Source(), storage)
        candle = next(row for row in storage.candles if row["interval"] == "5m")
        self.assertEqual(candle["source"], "market_feed_x")
        self.assertEqual(candle["source_symbol"], "ADVANC.X")
        self.assertTrue(candle["raw_record_id"].startswith("market_feed_x:"))

    def test_fetch_once_uses_each_quote_source_time_for_its_candle_window(self) -> None:
        early = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        late = datetime(2026, 9, 29, 2, 31, tzinfo=UTC)
        batch = SourceBatch(
            source_id="settrade_web", request_time=early, received_time=datetime(2026, 9, 29, 2, 32, tzinfo=UTC),
            latency_ms=1, response_hash="z" * 64, source_data_time=late,
            observations={symbol: SourceObservation(
                provenance="settrade_web", kind=DataKind.QUOTE_SNAPSHOT, source_data_time=source_time,
                symbol=symbol, source_symbol=symbol, price=100.0, source_volume=10.0,
            ) for symbol, source_time in (("ADVANC", early), ("KBANK", late))},
        )

        class Source:
            source_id = "settrade_web"

            def fetch_batch(self, _symbols):
                return batch

        class Storage:
            service_role_key = "secret"

            def __init__(self):
                self.queries = []
                self.observations = {
                    "ADVANC": [{"symbol": "ADVANC", "source": "settrade_web", "status": "OK",
                                "observation_time": "2026-09-29T02:30:00+00:00", "source_volume": 10.0,
                                "volume_delta": 1.0, "price": 100.0, "response_hash": "a"}],
                    "KBANK": [
                        {"symbol": "KBANK", "source": "settrade_web", "status": "OK",
                         "observation_time": "2026-09-29T02:30:00+00:00", "source_volume": 10.0,
                         "volume_delta": 1.0, "price": 100.0, "response_hash": "a"},
                        {"symbol": "KBANK", "source": "settrade_web", "status": "OK",
                         "observation_time": "2026-09-29T02:31:00+00:00", "source_volume": 11.0,
                         "volume_delta": 1.0, "price": 101.0, "response_hash": "b"},
                    ],
                }

            def upsert_observations(self, _rows): pass
            def observation_at(self, *_args, **_kwargs): return None
            def observations_between(self, symbol, start, end, **_kwargs):
                self.queries.append((symbol, end))
                return [row.copy() for row in self.observations.get(symbol, [])
                        if start <= row["observation_time"] < end]
            def previous_observation(self, *_args, **_kwargs): return None
            def upsert_candles(self, *_args, **_kwargs): pass

        storage = Storage()
        starts = {}

        def capture_empty(_rows, *, symbol, start, **_kwargs):
            starts.setdefault(symbol, start.isoformat())
            return []

        with patch("src.live_fetcher.market_data.fetch_once.build_closed_candles", return_value=[]), \
                patch("src.live_fetcher.market_data.fetch_once.empty_closed_buckets", side_effect=capture_empty):
            fetch_once(Source(), storage)
        end_by_symbol = {symbol: end for symbol, end in storage.queries if symbol in {"ADVANC", "KBANK"}}
        self.assertEqual(end_by_symbol["ADVANC"], "2026-09-29T02:31:00+00:00")
        self.assertEqual(end_by_symbol["KBANK"], "2026-09-29T02:32:00+00:00")
        self.assertEqual(starts["ADVANC"], "2026-09-29T00:00:00+07:00")
        self.assertEqual(starts["KBANK"], "2026-09-29T09:35:00+07:00")

    def test_oanor_recovery_fields_classify_entitlement_and_transient_failures(self) -> None:
        from src.live_fetcher.market_data.fetch_once import fetch_once

        class Storage:
            service_role_key = "secret"

            def upsert_observations(self, _rows): pass
            def observation_at(self, *_args, **_kwargs): return None
            def observations_between(self, *_args, **_kwargs): return []
            def previous_observation(self, *_args, **_kwargs): return None
            def upsert_candles(self, *_args, **_kwargs): pass

        class Client:
            api_key = "secret"

            def fetch_quotes(self, _symbols):
                raise OanorEntitlementError("subscription not available")

        failure = fetch_once(OanorSourceAdapter(Client()), Storage())
        self.assertEqual(failure["status"], "error")
        self.assertTrue(all(item["status"] == "UNSUPPORTED_ENTITLEMENT" for item in failure["symbols"].values()))
        self.assertEqual(failure["recovery"]["backfill"], "unsupported_by_oanor_quote_endpoint")
        self.assertEqual(failure["recovery"]["retry"], "do_not_retry")

        class TransientClient:
            api_key = "secret"

            def fetch_quotes(self, _symbols):
                raise OanorTransientError("temporary response failure")

        transient = fetch_once(OanorSourceAdapter(TransientClient()), Storage())
        self.assertEqual(transient["status"], "error")
        self.assertEqual(transient["recovery"]["retry"], "bounded_client_retries_exhausted")

        class SuccessfulClient:
            def fetch_quotes(self, _symbols):
                return FetchResult(
                    request_time=self.source_time, received_time=self.source_time,
                    latency_ms=1, response_hash="f" * 64, source_data_time=self.source_time,
                    quotes={symbol: {"symbol": symbol, "source_symbol": symbol,
                                    "price": 10.0, "source_volume": 1.0} for symbol in SYMBOLS},
                )

        client = SuccessfulClient()
        client.source_time = self.source_time
        success = fetch_once(client, Storage())
        self.assertEqual(success["recovery"], {
            "backfill": "unsupported_by_oanor_quote_endpoint", "retry": "bounded",
        })


if __name__ == "__main__":
    unittest.main()
