import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from src.data_ingestion.daily.fetch_setsmart_eod import sha256_hex
from src.data_ingestion.daily.validate_setsmart_eod import validate_run


RETRIEVED_AT = "2026-08-29T15:01:31.010845+00:00"


def record(
    trade_date: str,
    *,
    symbol: str = "KBANK",
    flag: str = "N",
    prior: float | None = 113.0,
    open_price: float = 110.0,
    high: float = 113.0,
    low: float = 110.0,
    close: float = 113.0,
    total_volume: float = 21945592,
    aom_volume: float | None = 21941800,
    tr_volume: float | None = None,
    security_type: str = "CS",
) -> dict:
    return {
        "date": trade_date,
        "symbol": symbol,
        "securityType": security_type,
        "adjustedPriceFlag": flag,
        "prior": prior,
        "open": open_price,
        "high": high,
        "low": low,
        "close": close,
        "average": 111.4873506275693,
        "aomVolume": aom_volume,
        "aomValue": 2446233150.0,
        "trVolume": tr_volume,
        "trValue": None,
        "totalVolume": total_volume,
        "totalValue": 2446655299.0,
        "pe": 10.7,
        "pbv": 0.66,
        "bvps": 172.5,
        "dividendYield": 4.43,
        "marketCap": 267734018009.0,
        "volumeTurnover": 0.94,
    }


def write_setsmart_run(
    root: Path,
    *,
    payloads: dict[str, dict[str, list[dict]]] | None = None,
) -> Path:
    """Write a minimal but structurally faithful SETSMART ingestion run."""
    if payloads is None:
        payloads = {
            symbol: {
                flag: [
                    record("2026-08-24", symbol=symbol, flag=flag),
                    record(
                        "2026-08-25",
                        symbol=symbol,
                        flag=flag,
                        prior=113.0,
                        open_price=113.0,
                        high=114.5,
                        low=111.5,
                        close=114.0,
                    ),
                ]
                for flag in ("N", "Y")
            }
            for symbol in ("KBANK", "ADVANC")
        }

    run_id = "setsmart-run-test"
    run_root = root / "raw" / "setsmart_eod" / "1d"
    symbols = []
    for symbol, by_flag in payloads.items():
        requests = []
        for flag, records in by_flag.items():
            raw_dir = run_root / symbol / run_id
            raw_dir.mkdir(parents=True, exist_ok=True)
            raw_path = raw_dir / f"eod_{flag}_2026-08-24_2026-08-25.json"
            payload = json.dumps(records, separators=(",", ":")).encode("utf-8")
            raw_path.write_bytes(payload)
            requests.append(
                {
                    "status": "ok",
                    "adjusted_price_flag": flag,
                    "is_canonical_price_basis": flag == "N",
                    "raw_file": str(raw_path),
                    "raw_sha256": sha256_hex(payload),
                }
            )
        symbols.append(
            {
                "status": "ok",
                "symbol": symbol,
                "source_symbol": symbol,
                "source": "setsmart_eod",
                "market": "SET",
                "currency": "THB",
                "timezone": "Asia/Bangkok",
                "interval": "1d",
                "run_id": run_id,
                "retrieved_at": RETRIEVED_AT,
                "requested_coverage": {
                    "start_date": "2026-08-24",
                    "end_date": "2026-08-25",
                },
                "requests": requests,
            }
        )

    manifest_dir = run_root / "_runs" / run_id
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "run_id": run_id,
                "source": "setsmart_eod",
                "interval": "1d",
                "retrieved_at": RETRIEVED_AT,
                "symbols": symbols,
            }
        ),
        encoding="utf-8",
    )
    return manifest_path


class ValidateSetsmartEodTests(unittest.TestCase):
    def test_clean_run_passes_and_publishes_the_official_calendar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = write_setsmart_run(root)
            output_dir, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["summary"]["total_rows"], 4)
            self.assertEqual(report["summary"]["quarantined_rows"], 0)
            self.assertTrue(report["summary"]["calendar_aligned_across_symbols"])

            calendar = json.loads((output_dir / "trading_calendar.json").read_text())
            self.assertEqual(calendar["dates"], ["2026-08-24", "2026-08-25"])
            parity = json.loads((output_dir / "flag_parity_report.json").read_text())
            self.assertEqual(parity["KBANK"]["status"], "PASS")

    def test_ohlc_violation_is_quarantined_rather_than_repaired(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    flag: [
                        record("2026-08-24", symbol=symbol, flag=flag),
                        # low above close cannot be a real session.
                        record(
                            "2026-08-25",
                            symbol=symbol,
                            flag=flag,
                            low=120.0,
                            close=114.0,
                            high=121.0,
                            open_price=120.5,
                        ),
                    ]
                    for flag in ("N", "Y")
                }
                for symbol in ("KBANK", "ADVANC")
            }
            manifest_path = write_setsmart_run(root, payloads=payloads)
            output_dir, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["quarantined_rows"], 2)
            quarantine = [
                json.loads(line)
                for line in (output_dir / "quarantine.jsonl").read_text().splitlines()
                if line
            ]
            self.assertEqual({item["rule"] for item in quarantine}, {"OHLC_RANGE"})
            self.assertEqual({item["action"] for item in quarantine}, {"QUARANTINE"})

    def test_adjusted_price_divergence_blocks_the_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    "N": [record("2026-08-24", symbol=symbol, flag="N", close=113.0)],
                    # A split would make the adjusted series differ from the raw one.
                    "Y": [record("2026-08-24", symbol=symbol, flag="Y", close=56.5)],
                }
                for symbol in ("KBANK", "ADVANC")
            }
            manifest_path = write_setsmart_run(root, payloads=payloads)
            _, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["summary"]["blocked_symbols"], ["ADVANC", "KBANK"])

    def test_prior_discontinuity_is_warned_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    flag: [
                        record("2026-08-24", symbol=symbol, flag=flag, close=113.0),
                        record("2026-08-25", symbol=symbol, flag=flag, prior=110.0),
                    ]
                    for flag in ("N", "Y")
                }
                for symbol in ("KBANK", "ADVANC")
            }
            manifest_path = write_setsmart_run(root, payloads=payloads)
            output_dir, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["quarantined_rows"], 0)
            rules = {
                json.loads(line)["rule"]
                for line in (output_dir / "anomaly_ledger.jsonl").read_text().splitlines()
                if line
            }
            self.assertIn("PRIOR_DISCONTINUITY", rules)

    def test_calendar_misalignment_between_symbols_blocks_the_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                "KBANK": {
                    flag: [
                        record("2026-08-24", flag=flag),
                        record("2026-08-25", flag=flag),
                    ]
                    for flag in ("N", "Y")
                },
                "ADVANC": {
                    flag: [record("2026-08-24", symbol="ADVANC", flag=flag)]
                    for flag in ("N", "Y")
                },
            }
            manifest_path = write_setsmart_run(root, payloads=payloads)
            _, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "FAIL")
            self.assertFalse(report["summary"]["calendar_aligned_across_symbols"])

    def test_checksum_mismatch_blocks_the_symbol(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = write_setsmart_run(root)
            manifest = json.loads(manifest_path.read_text())
            raw_file = Path(manifest["symbols"][0]["requests"][0]["raw_file"])
            raw_file.write_bytes(raw_file.read_bytes() + b" ")

            _, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "FAIL")
            self.assertIn("KBANK", report["summary"]["blocked_symbols"])

    def test_prices_are_parsed_as_decimal_not_binary_float(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    flag: [
                        record(
                            "2026-08-24",
                            symbol=symbol,
                            flag=flag,
                            open_price=129.5,
                            high=129.5,
                            low=129.5,
                            close=129.5,
                        ),
                    ]
                    for flag in ("N", "Y")
                }
                for symbol in ("KBANK", "ADVANC")
            }
            manifest_path = write_setsmart_run(root, payloads=payloads)
            output_dir, report = validate_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            # The fixture's pbv does not match a 129.5 close, so the unit sanity
            # check warns; what matters here is that nothing was quarantined and
            # the price survived as an exact Decimal.
            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["quarantined_rows"], 0)
            statistics = json.loads((output_dir / "summary_statistics.json").read_text())
            self.assertEqual(
                Decimal(statistics["KBANK"]["close"]["maximum"]), Decimal("129.5")
            )


if __name__ == "__main__":
    unittest.main()
