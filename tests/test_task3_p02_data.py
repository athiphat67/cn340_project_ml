import json
import tempfile
import unittest
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

from src.task3.versions1 import p00_config as task3_config
from src.task3.versions1 import p02_data as task3_data
from src.task3.versions1.p00_config import load_task3_config
from src.task3.versions1.p02_data import (
    BLIND_TEST_START,
    CHECKSUMS_FILENAME,
    EXPECTED_ROW_COUNTS,
    EXPECTED_SCHEMA,
    GAP_FILENAME,
    READINESS_FILENAME,
    TRAIN_SUMMARY_FILENAME,
    ReadinessError,
    SealedSplitError,
    assert_schema,
    compute_gaps,
    gap_distribution,
    load_split,
    price_ranges,
    schema_report,
    to_numeric,
    valid_row_asymmetry,
    value_checks,
    verify_checksums,
)


def artifacts_available() -> bool:
    """The released split files are gitignored, so a fresh clone may not have them."""
    split_dir = task3_config.DEFAULT_SPLIT_DIR
    return all(
        split_dir.joinpath(name).is_file()
        for name in ("train.parquet", "valid.parquet", "test.parquet", CHECKSUMS_FILENAME)
    )


NEEDS_ARTIFACTS = unittest.skipUnless(
    artifacts_available(), "Released split artifacts are not present in this checkout"
)


def make_rows(symbol: str, days: list[date], closes: list[float]) -> list[dict]:
    """Build rows carrying the full released schema so schema checks stay meaningful."""
    return [
        {
            "timestamp": datetime(day.year, day.month, day.day, 10, tzinfo=UTC),
            "trade_date": day,
            "symbol": symbol,
            "source": "yahoo_chart",
            "source_symbol": f"{symbol}.BK",
            "market": "SET",
            "currency": "THB",
            "interval": "1d",
            "open": Decimal(str(close)),
            "high": Decimal(str(close + 1)),
            "low": Decimal(str(close - 1)),
            "close": Decimal(str(close)),
            "volume": Decimal("1000000"),
            "is_complete": True,
            "retrieved_at": datetime(2026, 8, 25, tzinfo=UTC),
            "raw_record_id": f"{symbol}:{day}",
            "raw_file": f"data/raw/{symbol}.json",
            "raw_sha256": "0" * 64,
        }
        for day, close in zip(days, closes, strict=True)
    ]


def make_frame() -> pd.DataFrame:
    """Two symbols, four trading rows each, with a weekend gap in the middle."""
    days = [date(2016, 8, 25), date(2016, 8, 26), date(2016, 8, 29), date(2016, 8, 30)]
    rows = make_rows("KBANK", days, [100.0, 102.0, 101.0, 105.0])
    rows += make_rows("ADVANC", days, [200.0, 199.0, 203.0, 202.0])
    return pd.DataFrame(rows, columns=list(EXPECTED_SCHEMA))


class SchemaAssertionTests(unittest.TestCase):
    def test_the_released_schema_passes(self):
        assert_schema(list(EXPECTED_SCHEMA), source="train.parquet")

    def test_a_missing_column_is_rejected(self):
        fields = [name for name in EXPECTED_SCHEMA if name != "is_complete"]

        with self.assertRaises(ReadinessError) as raised:
            assert_schema(fields, source="train.parquet")

        self.assertIn("is_complete", str(raised.exception))

    def test_an_extra_column_is_rejected(self):
        fields = [*EXPECTED_SCHEMA, "momentum_5d"]

        with self.assertRaises(ReadinessError) as raised:
            assert_schema(fields, source="train.parquet")

        self.assertIn("momentum_5d", str(raised.exception))

    def test_reordered_columns_are_rejected(self):
        fields = [EXPECTED_SCHEMA[1], EXPECTED_SCHEMA[0], *EXPECTED_SCHEMA[2:]]

        with self.assertRaises(ReadinessError) as raised:
            assert_schema(fields, source="train.parquet")

        self.assertIn("wrong order", str(raised.exception))

    def test_every_forbidden_column_is_rejected_by_name(self):
        for forbidden in task3_data.FORBIDDEN_COLUMNS:
            with self.subTest(column=forbidden):
                fields = [*EXPECTED_SCHEMA, forbidden]

                with self.assertRaises(ReadinessError) as raised:
                    assert_schema(fields, source="train.parquet")

                self.assertIn(forbidden, str(raised.exception))

    def test_schema_report_names_what_is_wrong(self):
        report = schema_report([*EXPECTED_SCHEMA[:-1], "target"])

        self.assertEqual(report["missing"], ["raw_sha256"])
        self.assertEqual(report["unexpected"], ["target"])
        self.assertEqual(report["forbidden_present"], ["target"])
        self.assertFalse(report["matches_expected_order"])


class ChecksumTests(unittest.TestCase):
    def test_a_modified_file_fails_its_declared_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            split_dir = Path(directory)
            for split in ("train", "valid", "test"):
                split_dir.joinpath(f"{split}.parquet").write_bytes(b"released bytes")
            checksums = split_dir / CHECKSUMS_FILENAME
            declared = task3_data.file_sha256(split_dir / "train.parquet")
            checksums.write_text(
                json.dumps(
                    {
                        "outputs": {
                            "train.parquet": declared,
                            "valid.parquet": declared,
                            "test.parquet": declared,
                        }
                    }
                ),
                encoding="utf-8",
            )
            split_dir.joinpath("valid.parquet").write_bytes(b"tampered bytes")

            report = verify_checksums(split_dir, checksums)

            self.assertTrue(report["train"]["matches"])
            self.assertFalse(report["valid"]["matches"])
            self.assertTrue(report["test"]["matches"])


class ValueCheckTests(unittest.TestCase):
    """The fixture has 4 rows per symbol, so it declares its own expected counts."""

    def setUp(self):
        self.frame = to_numeric(make_frame())
        self.counts = {"train": {"KBANK": 4, "ADVANC": 4}}

    def value_checks(self, frame: pd.DataFrame) -> dict:
        return value_checks(frame, split="train", expected_counts=self.counts)

    def test_a_clean_frame_passes_every_check(self):
        checks = self.value_checks(self.frame)

        self.assertTrue(all(checks.values()), checks)

    def test_the_loaded_row_count_check_has_its_own_key(self):
        """It must not collide with the footer-level count check in the readiness report."""
        checks = self.value_checks(self.frame)

        self.assertIn("rows_loaded_match_report", checks)
        self.assertNotIn("row_count_matches_report", checks)

    def test_a_short_frame_is_caught(self):
        checks = self.value_checks(self.frame.iloc[:-1])

        self.assertFalse(checks["rows_loaded_match_report"])
        self.assertFalse(checks["counts_by_symbol_match_report"])

    def test_a_blind_test_row_is_caught(self):
        frame = self.frame.copy()
        frame.loc[frame.index[0], "trade_date"] = BLIND_TEST_START

        checks = self.value_checks(frame)

        self.assertFalse(checks["no_blind_test_rows"])

    def test_the_day_before_the_blind_test_window_is_allowed(self):
        frame = self.frame.copy()
        frame.loc[frame.index[0], "trade_date"] = date(2026, 9, 25)

        checks = self.value_checks(frame)

        self.assertTrue(checks["no_blind_test_rows"])

    def test_an_incomplete_bar_is_caught(self):
        frame = self.frame.copy()
        frame.loc[frame.index[0], "is_complete"] = False

        checks = self.value_checks(frame)

        self.assertFalse(checks["all_bars_complete"])

    def test_a_non_daily_interval_is_caught(self):
        frame = self.frame.copy()
        frame.loc[frame.index[0], "interval"] = "30m"

        checks = self.value_checks(frame)

        self.assertFalse(checks["interval_is_daily_only"])

    def test_a_duplicated_primary_key_is_caught(self):
        frame = pd.concat([self.frame, self.frame.iloc[[0]]], ignore_index=True)

        checks = self.value_checks(frame)

        self.assertFalse(checks["primary_key_unique"])

    def test_a_missing_value_is_caught(self):
        frame = self.frame.copy()
        frame.loc[frame.index[0], "close"] = None

        checks = self.value_checks(frame)

        self.assertFalse(checks["no_null_values"])


class SealedSplitTests(unittest.TestCase):
    def test_loading_the_sealed_split_is_refused(self):
        config = load_task3_config(run_id="20260826T090000000000Z")

        for split in task3_data.SEALED_SPLITS:
            with self.subTest(split=split), self.assertRaises(SealedSplitError):
                load_split(config, split)

    def test_the_inspectable_splits_are_not_sealed(self):
        self.assertNotIn("train", task3_data.SEALED_SPLITS)
        self.assertNotIn("valid", task3_data.SEALED_SPLITS)
        self.assertEqual(task3_data.SEALED_SPLITS, ("test",))

    def test_valid_rows_above_the_train_maximum_are_counted(self):
        train = to_numeric(make_frame())
        valid = to_numeric(make_frame())
        valid["close"] = valid["close"] + 1000.0

        coverage = price_ranges({"train": train, "valid": valid})["valid_outside_train_range"]

        self.assertEqual(coverage["KBANK"]["rows_above_train_max"], 4)
        self.assertEqual(coverage["KBANK"]["rows_below_train_min"], 0)
        self.assertEqual(coverage["KBANK"]["share_outside_train_range"], 1.0)

    def test_range_coverage_needs_both_splits(self):
        train = to_numeric(make_frame())

        self.assertEqual(price_ranges({"train": train})["valid_outside_train_range"], {})

    def test_price_ranges_never_describe_a_sealed_split(self):
        frame = to_numeric(make_frame())

        ranges = price_ranges({"train": frame, "valid": frame})

        self.assertEqual(ranges["inspected_splits"], ["train", "valid"])
        for sealed in task3_data.SEALED_SPLITS:
            self.assertNotIn(sealed, ranges["by_split"])

    def test_price_ranges_reject_a_sealed_split_even_when_passed_directly(self):
        frame = to_numeric(make_frame())

        with self.assertRaises(SealedSplitError):
            price_ranges({"train": frame, "test": frame})

    def test_valid_price_diagnostic_exposes_only_pre_registered_range_fields(self):
        frame = to_numeric(make_frame())

        valid_ranges = price_ranges({"train": frame, "valid": frame})["by_split"]["valid"]

        for symbol, diagnostic in valid_ranges.items():
            with self.subTest(symbol=symbol):
                self.assertEqual(set(diagnostic), {"min", "max"})


class GapTests(unittest.TestCase):
    def test_gaps_never_cross_a_symbol_boundary(self):
        frame = to_numeric(make_frame())

        with_gaps = compute_gaps(frame)

        first_rows = with_gaps.groupby("symbol", observed=True).head(1)
        self.assertTrue(first_rows["prev_gap_days"].isna().all())
        self.assertEqual(int(with_gaps["prev_gap_days"].notna().sum()), 6)

    def test_a_weekend_is_reported_as_a_three_day_gap(self):
        frame = to_numeric(make_frame())

        distribution = gap_distribution(frame)

        kbank = distribution["by_symbol"]["KBANK"]
        self.assertEqual(kbank["counts_by_gap_days"], {"1": 2, "3": 1})
        self.assertEqual(kbank["max_gap_days"], 3)

    def test_unsorted_input_produces_the_same_gaps(self):
        frame = to_numeric(make_frame())

        shuffled = gap_distribution(frame.iloc[::-1].reset_index(drop=True))

        self.assertEqual(shuffled, gap_distribution(frame))


class AsymmetryTests(unittest.TestCase):
    def test_a_missing_ledger_is_reported_rather_than_guessed(self):
        frame = to_numeric(make_frame())

        result = valid_row_asymmetry(frame, Path("does-not-exist.jsonl"))

        self.assertFalse(result["reconciled"])
        self.assertIn("does-not-exist.jsonl", result["note"])

    def test_a_missing_date_is_matched_against_the_ledger(self):
        frame = to_numeric(make_frame())
        frame = frame[
            ~((frame["symbol"] == "KBANK") & (frame["trade_date"] == date(2016, 8, 29)))
        ]
        with tempfile.TemporaryDirectory() as directory:
            ledger = Path(directory) / "exclusions.jsonl"
            ledger.write_text(
                json.dumps(
                    {
                        "symbol": "KBANK",
                        "trade_date": "2016-08-29",
                        "reason_code": "PROVIDER_ZERO_VOLUME_UNRESOLVED",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = valid_row_asymmetry(frame, ledger)

            self.assertTrue(result["reconciled"])
            self.assertEqual(result["difference"], 1)
            self.assertEqual(result["dates_explained_by_exclusion_ledger"], 1)
            self.assertEqual(result["dates_not_in_exclusion_ledger"], [])


@NEEDS_ARTIFACTS
class RealArtifactTests(unittest.TestCase):
    """Data tests must run against the released files at least once per phase."""

    def test_the_released_files_match_their_declared_checksums(self):
        split_dir = task3_config.DEFAULT_SPLIT_DIR

        report = verify_checksums(split_dir, split_dir / CHECKSUMS_FILENAME)

        for split, entry in report.items():
            with self.subTest(split=split):
                self.assertTrue(entry["matches"], entry)

    def test_every_released_file_carries_the_approved_schema(self):
        for split in ("train", "valid", "test"):
            with self.subTest(split=split):
                path = task3_config.DEFAULT_SPLIT_DIR / f"{split}.parquet"

                fields = task3_data.read_schema_fields(path)

                assert_schema(fields, source=f"{split}.parquet")
                self.assertEqual(len(fields), 18)

    def test_every_released_row_count_matches_the_split_report(self):
        for split, expected in EXPECTED_ROW_COUNTS.items():
            with self.subTest(split=split):
                path = task3_config.DEFAULT_SPLIT_DIR / f"{split}.parquet"

                rows = task3_data.read_row_count(path)

                self.assertEqual(rows, sum(expected.values()))

    def test_the_phase_writes_every_artifact_and_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            run_id = "20260826T094500000000Z"

            exit_code = task3_data.main(
                ["--output-root", str(output_root), "--run-id", run_id, "--log-level", "ERROR"]
            )

            run_dir = output_root / task3_data.EDA_PHASE / run_id
            manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
            readiness = json.loads((run_dir / READINESS_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 0)
            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["phase"], "phase-2-eda")
            self.assertTrue(all(readiness["checks"].values()), readiness["checks"])
            self.assertTrue((run_dir / TRAIN_SUMMARY_FILENAME).is_file())
            self.assertTrue((run_dir / GAP_FILENAME).is_file())
            self.assertTrue(list((run_dir / task3_data.PLOTS_DIRNAME).glob("*.png")))
            self.assertEqual(
                readiness["inspection_policy"]["valid"]["allowed_diagnostics"],
                list(task3_data.VALID_DIAGNOSTICS),
            )
            for name in readiness["known_limitations"]:
                self.assertIsInstance(name, str)

    def test_replayed_run_id_cannot_overwrite_an_existing_plot(self):
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            run_id = "20260826T094500000002Z"
            args = [
                "--output-root",
                str(output_root),
                "--run-id",
                run_id,
                "--log-level",
                "ERROR",
            ]
            self.assertEqual(task3_data.main(args), 0)
            plot = (
                output_root
                / task3_data.EDA_PHASE
                / run_id
                / task3_data.PLOTS_DIRNAME
                / "close_history_train.png"
            )
            sentinel = b"original phase evidence"
            plot.write_bytes(sentinel)

            with self.assertRaises(FileExistsError):
                task3_data.main(args)

            self.assertEqual(plot.read_bytes(), sentinel)

    def test_the_real_valid_asymmetry_reconciles_against_the_ledger(self):
        config = load_task3_config(run_id="20260826T094500000001Z")

        result = valid_row_asymmetry(
            to_numeric(load_split(config, "valid")),
            task3_data.DEFAULT_MASTER_DIR / task3_data.EXCLUSIONS_FILENAME,
        )

        self.assertEqual(result["rows_by_symbol"], EXPECTED_ROW_COUNTS["valid"])
        self.assertTrue(result["reconciled"])
        self.assertEqual(result["difference"], 23)


if __name__ == "__main__":
    unittest.main()
