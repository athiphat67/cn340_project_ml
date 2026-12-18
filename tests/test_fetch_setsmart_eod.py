import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import mock

from src.data_ingestion.daily.fetch_setsmart_eod import (
    SetsmartRequestError,
    chunk_date_range,
    fetch_with_retry,
    inspect_setsmart_response,
    is_retryable_http_error,
    load_setsmart_config,
    resolve_api_key,
    run_ingestion,
    setsmart_eod_url,
)


def eod_payload(symbol: str, flag: str, dates: list[str]) -> bytes:
    records = [
        {
            "date": trade_date,
            "symbol": symbol,
            "securityType": "CS",
            "adjustedPriceFlag": flag,
            "prior": 130.0,
            "open": 130.5,
            "high": 131.0,
            "low": 129.0,
            "close": 129.5,
            "average": 130.53,
            "aomVolume": 13177900.0,
            "aomValue": 1719_000_000.0,
            "trVolume": None,
            "trValue": None,
            "totalVolume": 13180400.0,
            "totalValue": 1720_460_000.0,
            "pe": 8.69,
            "pbv": 0.6,
            "bvps": 215.83,
            "dividendYield": 3.47,
            "marketCap": 306_827_920_000.0,
            "volumeTurnover": 0.56,
        }
        for trade_date in dates
    ]
    return json.dumps(records).encode("utf-8")


class LoadSetsmartConfigTests(unittest.TestCase):
    def test_uses_set_symbol_as_provider_symbol(self):
        config = load_setsmart_config(
            Path("configs/default.yaml"), Path("configs/symbols.yaml")
        )
        self.assertEqual(config["source"]["name"], "setsmart_eod")
        self.assertEqual(config["source"]["interval"], "1d")
        self.assertEqual(
            {item["symbol"] for item in config["symbols"]}, {"KBANK", "ADVANC"}
        )
        for item in config["symbols"]:
            self.assertEqual(item["source_symbol"], item["symbol"])
            self.assertEqual(item["market"], "SET")
            self.assertEqual(item["currency"], "THB")

    def test_default_window_comes_from_the_setsmart_coverage_block(self):
        config = load_setsmart_config(
            Path("configs/default.yaml"), Path("configs/symbols.yaml")
        )
        # Not the contract's 2016-08-25 Yahoo-era window: SETSMART cannot reach it.
        self.assertEqual(config["contract_version"], "1.1")
        self.assertEqual(config["start_date"], date(2021, 1, 1))
        self.assertEqual(config["end_date"], date(2026, 8, 25))
        self.assertEqual(config["source"]["package_history_start"], "2021-01-01")

    def test_rejects_a_start_date_before_the_package_history(self):
        with self.assertRaises(ValueError) as error:
            load_setsmart_config(
                Path("configs/default.yaml"),
                Path("configs/symbols.yaml"),
                start_date=date(2020, 12, 31),
            )
        message = str(error.exception)
        self.assertIn("2021-01-01", message)
        self.assertIn("yahoo_chart", message)

    def test_date_overrides_win_over_configured_coverage(self):
        config = load_setsmart_config(
            Path("configs/default.yaml"),
            Path("configs/symbols.yaml"),
            start_date=date(2021, 1, 1),
            end_date=date(2026, 8, 28),
        )
        self.assertEqual(config["start_date"], date(2021, 1, 1))
        self.assertEqual(config["end_date"], date(2026, 8, 28))

    def test_rejects_api_key_stored_in_yaml(self):
        with tempfile.TemporaryDirectory() as directory:
            default_path = Path(directory) / "default.yaml"
            default_path.write_text(
                "data:\n"
                "  symbols: ['KBANK']\n"
                "  historical_coverage:\n"
                "    start_date: '2021-01-01'\n"
                "    end_date: '2026-08-28'\n"
                "  setsmart_source:\n"
                "    api_key: 'leaked'\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as error:
                load_setsmart_config(default_path, Path("configs/symbols.yaml"))
        self.assertIn(".env", str(error.exception))

    def test_rejects_canonical_flag_outside_requested_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            default_path = Path(directory) / "default.yaml"
            default_path.write_text(
                "data:\n"
                "  symbols: ['KBANK']\n"
                "  historical_coverage:\n"
                "    start_date: '2021-01-01'\n"
                "    end_date: '2026-08-28'\n"
                "  setsmart_source:\n"
                "    adjusted_price_flags: ['Y']\n"
                "    canonical_adjusted_price_flag: 'N'\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_setsmart_config(default_path, Path("configs/symbols.yaml"))


class ChunkDateRangeTests(unittest.TestCase):
    def test_single_chunk_when_range_fits(self):
        chunks = chunk_date_range(date(2021, 1, 1), date(2026, 8, 28), 6)
        self.assertEqual(chunks, [(date(2021, 1, 1), date(2026, 8, 28))])

    def test_splits_range_longer_than_the_api_limit(self):
        chunks = chunk_date_range(date(2016, 8, 25), date(2026, 8, 25), 6)
        self.assertEqual(
            chunks,
            [
                (date(2016, 8, 25), date(2022, 8, 24)),
                (date(2022, 8, 25), date(2026, 8, 25)),
            ],
        )

    def test_chunks_are_contiguous_and_cover_the_whole_range(self):
        chunks = chunk_date_range(date(2010, 2, 28), date(2030, 1, 1), 6)
        self.assertEqual(chunks[0][0], date(2010, 2, 28))
        self.assertEqual(chunks[-1][1], date(2030, 1, 1))
        for earlier, later in zip(chunks, chunks[1:]):
            self.assertEqual((later[0] - earlier[1]).days, 1)


class SetsmartUrlTests(unittest.TestCase):
    def test_url_carries_every_required_parameter(self):
        url, parameters = setsmart_eod_url(
            "https://www.setsmart.com/api/listed-company-api/eod-price-by-symbol",
            "KBANK",
            date(2021, 1, 1),
            date(2026, 8, 28),
            "N",
        )
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(query["symbol"], ["KBANK"])
        self.assertEqual(query["startDate"], ["2021-01-01"])
        self.assertEqual(query["endDate"], ["2026-08-28"])
        self.assertEqual(query["adjustedPriceFlag"], ["N"])
        self.assertEqual(parameters["symbol"], "KBANK")


class ResolveApiKeyTests(unittest.TestCase):
    def test_missing_key_names_the_environment_variable(self):
        with mock.patch.dict(os.environ, {"SETSMART_API_KEY": ""}, clear=False):
            with self.assertRaises(ValueError) as error:
                resolve_api_key("SETSMART_API_KEY")
        self.assertIn("SETSMART_API_KEY", str(error.exception))

    def test_returns_the_trimmed_key(self):
        with mock.patch.dict(os.environ, {"SETSMART_API_KEY": " abc123 "}, clear=False):
            self.assertEqual(resolve_api_key("SETSMART_API_KEY"), "abc123")


class InspectSetsmartResponseTests(unittest.TestCase):
    def test_accepts_a_well_formed_response(self):
        inspection = inspect_setsmart_response(
            eod_payload("KBANK", "N", ["2021-01-04", "2021-01-05"]),
            expected_symbol="KBANK",
            expected_flag="N",
            requested_start=date(2021, 1, 1),
            requested_end=date(2021, 1, 31),
        )
        self.assertEqual(inspection["status"], "ok")
        self.assertEqual(inspection["rows"], 2)
        self.assertEqual(inspection["actual_start_date"], "2021-01-04")
        self.assertEqual(inspection["security_types"], ["CS"])

    def test_flags_records_outside_the_requested_range(self):
        inspection = inspect_setsmart_response(
            eod_payload("KBANK", "N", ["2020-12-30"]),
            expected_symbol="KBANK",
            expected_flag="N",
            requested_start=date(2021, 1, 1),
            requested_end=date(2021, 1, 31),
        )
        self.assertEqual(inspection["status"], "partial")
        self.assertIn(
            "response contains trade dates outside the requested range",
            inspection["problems"],
        )

    def test_flags_duplicate_and_foreign_symbol_records(self):
        inspection = inspect_setsmart_response(
            eod_payload("ADVANC", "N", ["2021-01-04", "2021-01-04"]),
            expected_symbol="KBANK",
            expected_flag="N",
            requested_start=date(2021, 1, 1),
            requested_end=date(2021, 1, 31),
        )
        self.assertEqual(inspection["status"], "partial")
        self.assertIn(
            "response contains 2 records for another symbol", inspection["problems"]
        )
        self.assertEqual(inspection["duplicate_trade_dates"], 1)

    def test_flags_a_mismatched_adjusted_price_flag(self):
        inspection = inspect_setsmart_response(
            eod_payload("KBANK", "Y", ["2021-01-04"]),
            expected_symbol="KBANK",
            expected_flag="N",
            requested_start=date(2021, 1, 1),
            requested_end=date(2021, 1, 31),
        )
        self.assertEqual(inspection["status"], "partial")
        self.assertIn(
            "response contains 1 records with an unexpected flag", inspection["problems"]
        )

    def test_rejects_an_error_envelope(self):
        with self.assertRaises(ValueError):
            inspect_setsmart_response(
                json.dumps({"message": "Unauthorized"}).encode("utf-8"),
                expected_symbol="KBANK",
                expected_flag="N",
                requested_start=date(2021, 1, 1),
                requested_end=date(2021, 1, 31),
            )


class RunIngestionTests(unittest.TestCase):
    def config(self) -> dict:
        return {
            "contract_version": "1.0",
            "source": {
                "name": "setsmart_eod",
                "endpoint": "https://example.invalid/eod-price-by-symbol",
                "interval": "1d",
                "adjusted_price_flags": ["N", "Y"],
                "canonical_adjusted_price_flag": "N",
                "max_years_per_request": 6,
                "api_key_env": "SETSMART_API_KEY",
                "volume_semantics": "setsmart_total_volume",
                "storage_policy": "private_coursework_repository",
                "redistribution": "prohibited_without_written_permission",
            },
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 31),
            "symbols": [
                {
                    "symbol": "KBANK",
                    "source_symbol": "KBANK",
                    "market": "SET",
                    "currency": "THB",
                    "timezone": "Asia/Bangkok",
                }
            ],
            "config_files": ["configs/default.yaml", "configs/symbols.yaml"],
        }

    def fetcher(self, calls: list[tuple[str, str]]):
        def fetch(url, api_key, timeout, attempts, backoff_seconds):
            calls.append((url, api_key))
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            flag = query["adjustedPriceFlag"][0]
            return eod_payload("KBANK", flag, ["2021-01-04", "2021-01-05"]), 1

        return fetch

    def test_writes_one_raw_file_per_price_basis_with_checksums(self):
        calls: list[tuple[str, str]] = []
        with tempfile.TemporaryDirectory() as directory:
            run_dir, manifest = run_ingestion(
                self.config(),
                output_root=Path(directory),
                run_id="RUN1",
                api_key="secret-key",
                timeout=5,
                attempts=1,
                backoff_seconds=0.0,
                fetcher=self.fetcher(calls),
                retrieved_at=datetime(2026, 8, 29, tzinfo=UTC),
            )

            self.assertEqual(manifest["status"], "ok")
            symbol_manifest = manifest["symbols"][0]
            self.assertEqual(len(symbol_manifest["requests"]), 2)
            flags = {entry["adjusted_price_flag"] for entry in symbol_manifest["requests"]}
            self.assertEqual(flags, {"N", "Y"})
            canonical = [
                entry
                for entry in symbol_manifest["requests"]
                if entry["is_canonical_price_basis"]
            ]
            self.assertEqual(len(canonical), 1)
            self.assertEqual(canonical[0]["adjusted_price_flag"], "N")

            for entry in symbol_manifest["requests"]:
                raw_path = Path(entry["raw_file"])
                self.assertTrue(raw_path.exists())
                digest = hashlib.sha256(raw_path.read_bytes()).hexdigest()
                self.assertEqual(entry["raw_sha256"], digest)

            self.assertTrue((run_dir / "manifest.json").exists())
            self.assertTrue((run_dir / "retrieval_log.jsonl").exists())

        self.assertEqual({api_key for _, api_key in calls}, {"secret-key"})

    def test_manifest_never_stores_the_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir, manifest = run_ingestion(
                self.config(),
                output_root=Path(directory),
                run_id="RUN1",
                api_key="secret-key",
                timeout=5,
                attempts=1,
                backoff_seconds=0.0,
                fetcher=self.fetcher([]),
                retrieved_at=datetime(2026, 8, 29, tzinfo=UTC),
            )
            serialized = json.dumps(manifest, ensure_ascii=False)
            self.assertNotIn("secret-key", serialized)
            self.assertNotIn("secret-key", (run_dir / "manifest.json").read_text("utf-8"))

    def test_refuses_to_overwrite_an_existing_run(self):
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            (output_root / "1d" / "_runs" / "RUN1").mkdir(parents=True)
            with self.assertRaises(FileExistsError):
                run_ingestion(
                    self.config(),
                    output_root=output_root,
                    run_id="RUN1",
                    api_key="secret-key",
                    timeout=5,
                    attempts=1,
                    backoff_seconds=0.0,
                    fetcher=self.fetcher([]),
                )

    def test_records_a_failed_request_without_aborting_the_run(self):
        def failing_fetch(url, api_key, timeout, attempts, backoff_seconds):
            raise TimeoutError("provider unavailable")

        with tempfile.TemporaryDirectory() as directory:
            _, manifest = run_ingestion(
                self.config(),
                output_root=Path(directory),
                run_id="RUN1",
                api_key="secret-key",
                timeout=5,
                attempts=1,
                backoff_seconds=0.0,
                fetcher=failing_fetch,
            )
        self.assertEqual(manifest["status"], "partial")
        for entry in manifest["symbols"][0]["requests"]:
            self.assertEqual(entry["status"], "error")
            self.assertIn("TimeoutError", entry["error"])


class RetryPolicyTests(unittest.TestCase):
    # SETSMART returns HTTP 500 with a "fail" envelope for a rejected request, such
    # as a startDate before the five years the Investor package covers.
    FAIL_BODY = (
        b'{"timestamp":"2026-08-29T14:59:48.119+00:00","status":"fail",'
        b'"message":"Invalid Date","detail":""}'
    )

    def test_client_errors_are_not_retryable(self):
        self.assertFalse(is_retryable_http_error(401, ""))
        self.assertFalse(is_retryable_http_error(403, ""))
        self.assertFalse(is_retryable_http_error(400, ""))

    def test_provider_fail_envelope_is_not_retryable(self):
        self.assertFalse(is_retryable_http_error(500, self.FAIL_BODY.decode()))

    def test_a_plain_server_error_is_retryable(self):
        self.assertTrue(is_retryable_http_error(500, "Internal Server Error"))
        self.assertTrue(is_retryable_http_error(503, ""))

    def http_error(self, code: int, body: bytes) -> urllib.error.HTTPError:
        return urllib.error.HTTPError(
            "https://example.invalid", code, "error", {}, io.BytesIO(body)
        )

    def test_out_of_window_request_fails_on_the_first_attempt(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(request)
            raise self.http_error(500, self.FAIL_BODY)

        with mock.patch("urllib.request.urlopen", urlopen):
            with self.assertRaises(SetsmartRequestError) as error:
                fetch_with_retry("https://example.invalid", "key", 5, 3, 0.0)

        self.assertEqual(len(calls), 1)
        self.assertIn("Invalid Date", str(error.exception))

    def test_a_transient_server_error_is_retried_then_reported(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(request)
            raise self.http_error(503, b"Service Unavailable")

        with mock.patch("urllib.request.urlopen", urlopen):
            with self.assertRaises(SetsmartRequestError):
                fetch_with_retry("https://example.invalid", "key", 5, 3, 0.0)

        self.assertEqual(len(calls), 3)

    def test_the_api_key_travels_in_the_header_not_the_url(self):
        captured = {}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b"[]"

        def urlopen(request, timeout):
            captured["headers"] = request.headers
            captured["url"] = request.full_url
            return Response()

        with mock.patch("urllib.request.urlopen", urlopen):
            payload, attempt = fetch_with_retry(
                "https://example.invalid/eod?symbol=KBANK", "secret-key", 5, 3, 0.0
            )

        self.assertEqual((payload, attempt), (b"[]", 1))
        self.assertEqual(captured["headers"].get("Api-key"), "secret-key")
        self.assertNotIn("secret-key", captured["url"])


if __name__ == "__main__":
    unittest.main()
