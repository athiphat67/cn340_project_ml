import json
import tempfile
import unittest
from pathlib import Path

from src.data_ingestion.daily.normalize_yahoo_daily import normalize_run
from src.data_ingestion.daily.reconcile_phase6 import (
    adjusted_price_parity,
    classify_zero_volume,
    reconcile_run,
)
from src.data_ingestion.daily.validate_setsmart_eod import validate_run as validate_setsmart_run
from src.data_ingestion.daily.validate_yahoo_daily import validate_run
from tests.test_validate_setsmart_eod import record, write_setsmart_run
from tests.test_validate_yahoo_daily import write_phase3_run


class ReconcilePhase6Tests(unittest.TestCase):
    def test_reconciliation_records_zero_volume_and_quarantine_without_mutating_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            phase3_manifest = write_phase3_run(root)
            validation_dir, _ = validate_run(
                phase3_manifest,
                output_root=root / "validation",
                validation_id="validation-test",
            )
            normalized_dir, _ = normalize_run(
                phase3_manifest,
                validation_dir=validation_dir,
                output_root=root / "processed",
                normalization_id="normalization-test",
            )

            comparison_dir = root / "comparison" / "set"
            comparison_dir.mkdir(parents=True)
            (comparison_dir / "KBANK_1d.json").write_text(
                json.dumps([{"date": "2026-08-25T00:00:00+07:00", "close": 144.5}]),
                encoding="utf-8",
            )
            (comparison_dir / "ADVANC_1d.json").write_text("[]", encoding="utf-8")

            output_dir, report = reconcile_run(
                normalized_dir,
                phase3_manifest_path=phase3_manifest,
                validation_dir=validation_dir,
                comparison_dir=comparison_dir.parent,
                output_root=root / "reconciliation",
                reconciliation_id="reconciliation-test",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["quarantined_ohlc_rows"], 1)
            self.assertEqual(report["summary"]["zero_volume_rows"], 1)
            source = json.loads((output_dir / "source_reconciliation.json").read_text())
            self.assertEqual(source["symbols"]["KBANK"]["different_close_rows"], 0)
            ledger = (output_dir / "anomaly_resolution.jsonl").read_text().splitlines()
            self.assertEqual(len(ledger), 2)
            self.assertTrue((output_dir / "corporate_action_ledger.json").is_file())


class SetsmartCalendarAwareReconciliationTests(unittest.TestCase):
    def test_zero_volume_on_an_official_session_is_resolved_not_unresolved(self):
        # SETSMART only returns a row for a real session, so zero volume there is an
        # observed no-trade fact. V1 treated the same shape as an unresolved defect.
        calendar = {"2026-08-25"}
        self.assertEqual(
            classify_zero_volume("2026-08-25", calendar),
            ("official_set_trading_day_without_matched_volume", "RESOLVED"),
        )
        self.assertEqual(
            classify_zero_volume("2026-08-25", None),
            ("provider_zero_volume_with_observed_price", "UNRESOLVED"),
        )
        self.assertEqual(
            classify_zero_volume("2026-05-01", None),
            ("official_set_holiday_candidate", "RESOLVED"),
        )

    def test_adjusted_price_divergence_stops_the_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    "N": [record("2026-08-24", symbol=symbol, flag="N", close=113.0)],
                    "Y": [record("2026-08-24", symbol=symbol, flag="Y", close=56.5)],
                }
                for symbol in ("KBANK", "ADVANC")
            }
            manifest_path = write_setsmart_run(root, payloads=payloads)
            validation_dir, report = validate_setsmart_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            self.assertEqual(report["status"], "FAIL")
            with self.assertRaises(ValueError):
                adjusted_price_parity(validation_dir)

    def test_matching_adjusted_prices_are_accepted_as_no_capital_change(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = write_setsmart_run(root)
            validation_dir, _ = validate_setsmart_run(
                manifest_path,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            parity = adjusted_price_parity(validation_dir)
            self.assertEqual(parity["KBANK"]["status"], "PASS")
            self.assertEqual(parity["ADVANC"]["difference_rows"], 0)


if __name__ == "__main__":
    unittest.main()
