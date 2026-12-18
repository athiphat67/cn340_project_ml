import hashlib
import json
import tempfile
import unittest
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path

from src.data_ingestion.daily.fetch_yahoo_daily import (
    inspect_yahoo_response,
    load_ingestion_config,
    run_ingestion,
    yahoo_daily_url,
)


def yahoo_payload(source_symbol: str) -> bytes:
    payload = {
        "chart": {
            "error": None,
            "result": [
                {
                    "meta": {
                        "symbol": source_symbol,
                        "exchangeName": "SET",
                        "instrumentType": "EQUITY",
                        "currency": "THB",
                        "exchangeTimezoneName": "Asia/Bangkok",
                        "dataGranularity": "1d",
                    },
                    "timestamp": [1472094000, 1787626800],
                    "indicators": {
                        "quote": [
                            {
                                "open": [10.0, 11.0],
                                "high": [11.0, 12.0],
                                "low": [9.0, 10.0],
                                "close": [10.5, 11.5],
                                "volume": [100, 200],
                            }
                        ],
                        "adjclose": [{"adjclose": [8.0, 11.5]}],
                    },
                }
            ],
        }
    }
    return json.dumps(payload).encode("utf-8")


class FetchYahooDailyTests(unittest.TestCase):
    def test_loads_approved_repository_config(self):
        config = load_ingestion_config(
            Path("configs/default.yaml"), Path("configs/symbols.yaml")
        )
        self.assertEqual(config["start_date"], date(2016, 8, 25))
        self.assertEqual(config["end_date"], date(2026, 8, 25))
        self.assertEqual(
            {item["source_symbol"] for item in config["symbols"]},
            {"KBANK.BK", "ADVANC.BK"},
        )

    def test_daily_url_uses_exclusive_period2_after_requested_end(self):
        url, parameters = yahoo_daily_url(
            "https://example.test/{source_symbol}",
            "KBANK.BK",
            date(2016, 8, 25),
            date(2026, 8, 25),
            ["div", "splits"],
        )
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(query["interval"], ["1d"])
        self.assertEqual(query["events"], ["div,splits"])
        self.assertEqual(query["period1"], [str(parameters["period1"])])
        self.assertEqual(query["period2"], [str(parameters["period2"])])
        self.assertGreater(int(query["period2"][0]), int(query["period1"][0]))

    def test_inspection_flags_mismatched_arrays_as_partial(self):
        payload = json.loads(yahoo_payload("KBANK.BK"))
        payload["chart"]["result"][0]["indicators"]["quote"][0]["volume"] = [100]
        inspection = inspect_yahoo_response(
            json.dumps(payload).encode("utf-8"),
            expected_source_symbol="KBANK.BK",
            requested_start=date(2016, 8, 25),
            requested_end=date(2026, 8, 25),
        )
        self.assertEqual(inspection["status"], "partial")
        self.assertTrue(any("volume array length" in item for item in inspection["problems"]))

    def test_run_writes_immutable_raw_manifests_checksums_and_log(self):
        config = load_ingestion_config(
            Path("configs/default.yaml"), Path("configs/symbols.yaml")
        )

        def fake_fetcher(url: str, timeout: int, attempts: int, backoff: float):
            source_symbol = urllib.parse.unquote(url.split("/chart/")[1].split("?")[0])
            return yahoo_payload(source_symbol), 1

        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory) / "yahoo_chart"
            run_dir, manifest = run_ingestion(
                config,
                output_root=output_root,
                run_id="test-run",
                timeout=30,
                attempts=3,
                backoff_seconds=0,
                fetcher=fake_fetcher,
                retrieved_at=datetime(2026, 8, 25, tzinfo=UTC),
            )

            self.assertEqual(manifest["status"], "ok")
            self.assertTrue((run_dir / "manifest.json").is_file())
            self.assertTrue((run_dir / "retrieval_log.jsonl").is_file())
            for symbol in ("KBANK", "ADVANC"):
                symbol_dir = output_root / "1d" / symbol / "test-run"
                raw = (symbol_dir / "response.json").read_bytes()
                symbol_manifest = json.loads((symbol_dir / "manifest.json").read_text())
                self.assertEqual(symbol_manifest["raw_sha256"], hashlib.sha256(raw).hexdigest())
                self.assertTrue(symbol_manifest["raw_payload_unmodified"])

            with self.assertRaises(FileExistsError):
                run_ingestion(
                    config,
                    output_root=output_root,
                    run_id="test-run",
                    timeout=30,
                    attempts=3,
                    backoff_seconds=0,
                    fetcher=fake_fetcher,
                )


if __name__ == "__main__":
    unittest.main()
