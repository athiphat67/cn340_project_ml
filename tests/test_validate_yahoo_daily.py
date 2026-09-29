import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.data_ingestion.daily.validate_yahoo_daily import validate_run


def write_phase3_run(root: Path) -> Path:
    run_id = "phase3-test"
    timestamps = [1787533200, 1787619600]
    symbol_manifests = []
    values = {
        "KBANK": {
            "source_symbol": "KBANK.BK",
            "open": [143.5, 144.0],
            "high": [144.5, 145.0],
            "low": [142.0, 143.0],
            "close": [141.5, 144.5],
            "volume": [100, 0],
        },
        "ADVANC": {
            "source_symbol": "ADVANC.BK",
            "open": [300.0, 301.0],
            "high": [302.0, 303.0],
            "low": [299.0, 300.0],
            "close": [301.0, 302.0],
            "volume": [200, 300],
        },
    }

    for symbol, rows in values.items():
        raw_path = root / symbol / "response.json"
        raw_path.parent.mkdir(parents=True)
        payload = {
            "chart": {
                "error": None,
                "result": [
                    {
                        "meta": {
                            "symbol": rows["source_symbol"],
                            "exchangeName": "SET",
                            "instrumentType": "EQUITY",
                            "currency": "THB",
                            "exchangeTimezoneName": "Asia/Bangkok",
                            "dataGranularity": "1d",
                        },
                        "timestamp": timestamps,
                        "indicators": {
                            "quote": [
                                {
                                    "open": rows["open"],
                                    "high": rows["high"],
                                    "low": rows["low"],
                                    "close": rows["close"],
                                    "volume": rows["volume"],
                                }
                            ],
                            "adjclose": [{"adjclose": rows["close"]}],
                        },
                    }
                ],
            }
        }
        raw_bytes = json.dumps(payload).encode("utf-8")
        raw_path.write_bytes(raw_bytes)
        symbol_manifests.append(
            {
                "status": "ok",
                "symbol": symbol,
                "source_symbol": rows["source_symbol"],
                "source": "yahoo_chart",
                "market": "SET",
                "currency": "THB",
                "timezone": "Asia/Bangkok",
                "interval": "1d",
                "run_id": run_id,
                "retrieved_at": "2026-08-25T12:19:09+00:00",
                "raw_file": str(raw_path),
                "raw_sha256": hashlib.sha256(raw_bytes).hexdigest(),
                "requested_coverage": {
                    "start_date": "2026-08-24",
                    "end_date": "2026-08-25",
                },
                "adjustment_policy": {"raw_quote_ohlc_retained": True},
            }
        )

    run_manifest = {
        "status": "ok",
        "phase": "Phase 3 - Raw ingestion",
        "contract_version": "1.0",
        "run_id": run_id,
        "source": "yahoo_chart",
        "interval": "1d",
        "symbols": symbol_manifests,
    }
    manifest_path = root / "run_manifest.json"
    manifest_path.write_text(json.dumps(run_manifest), encoding="utf-8")
    return manifest_path


class ValidateYahooDailyTests(unittest.TestCase):
    def test_run_reports_and_quarantines_row_level_anomalies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_manifest = write_phase3_run(root)
            output_dir, report = validate_run(
                run_manifest,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["total_rows"], 4)
            self.assertEqual(report["summary"]["quarantined_rows"], 1)
            self.assertEqual(report["summary"]["warning_rows"], 1)
            self.assertTrue((output_dir / "validation_report.json").is_file())
            coverage = json.loads((output_dir / "coverage_matrix.json").read_text())
            self.assertEqual(coverage["KBANK"]["zero_volume_rows"], 1)
            self.assertEqual(coverage["ADVANC"]["actual_end_date"], "2026-08-25")
            statistics = json.loads((output_dir / "summary_statistics.json").read_text())
            self.assertEqual(statistics["KBANK"]["close"]["minimum"], "141.5")

            anomalies = [
                json.loads(line)
                for line in (output_dir / "anomaly_ledger.jsonl").read_text().splitlines()
            ]
            self.assertEqual(
                {(item["rule"], item["severity"]) for item in anomalies},
                {("OHLC_RANGE", "FAIL"), ("ZERO_VOLUME", "WARN")},
            )
            quarantined = [
                json.loads(line)
                for line in (output_dir / "quarantine.jsonl").read_text().splitlines()
            ]
            self.assertEqual(len(quarantined), 1)
            self.assertEqual(quarantined[0]["trade_date"], "2026-08-24")

    def test_checksum_mismatch_produces_blocking_validation_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_manifest = write_phase3_run(root)
            manifest = json.loads(run_manifest.read_text())
            Path(manifest["symbols"][0]["raw_file"]).write_bytes(b"changed after ingestion")

            output_dir, report = validate_run(
                run_manifest,
                output_root=root / "validation",
                validation_id="checksum-test",
            )

            self.assertEqual(report["status"], "FAIL")
            anomalies = [
                json.loads(line)
                for line in (output_dir / "anomaly_ledger.jsonl").read_text().splitlines()
            ]
            self.assertIn(
                ("CHECKSUM_MISMATCH", "FAIL"),
                {(item["rule"], item["severity"]) for item in anomalies},
            )

    def test_identity_and_duplicate_timestamp_fail_the_source_dataset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_manifest = write_phase3_run(root)
            manifest = json.loads(run_manifest.read_text())
            raw_path = Path(manifest["symbols"][0]["raw_file"])
            payload = json.loads(raw_path.read_text())
            result = payload["chart"]["result"][0]
            result["meta"]["currency"] = "USD"
            result["timestamp"][1] = result["timestamp"][0]
            raw_bytes = json.dumps(payload).encode("utf-8")
            raw_path.write_bytes(raw_bytes)
            manifest["symbols"][0]["raw_sha256"] = hashlib.sha256(raw_bytes).hexdigest()
            run_manifest.write_text(json.dumps(manifest), encoding="utf-8")

            output_dir, report = validate_run(
                run_manifest,
                output_root=root / "validation",
                validation_id="structure-test",
            )

            self.assertEqual(report["status"], "FAIL")
            anomalies = [
                json.loads(line)
                for line in (output_dir / "anomaly_ledger.jsonl").read_text().splitlines()
            ]
            rules = {item["rule"] for item in anomalies}
            self.assertIn("IDENTITY_MISMATCH", rules)
            self.assertIn("DUPLICATE_TIMESTAMP", rules)

    def test_current_daily_row_retrieved_before_close_is_quarantined(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_manifest = write_phase3_run(root)
            manifest = json.loads(run_manifest.read_text())
            for symbol_manifest in manifest["symbols"]:
                symbol_manifest["retrieved_at"] = "2026-08-25T08:00:00+00:00"
            run_manifest.write_text(json.dumps(manifest), encoding="utf-8")

            output_dir, report = validate_run(
                run_manifest,
                output_root=root / "validation",
                validation_id="incomplete-test",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            anomalies = [
                json.loads(line)
                for line in (output_dir / "anomaly_ledger.jsonl").read_text().splitlines()
            ]
            self.assertIn("INCOMPLETE_CURRENT_BAR", {item["rule"] for item in anomalies})


if __name__ == "__main__":
    unittest.main()
