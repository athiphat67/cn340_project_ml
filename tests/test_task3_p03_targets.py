import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from src.task3.versions1 import p03_targets as targets
from src.task3.versions1.p00_config import load_task3_config


def make_frame() -> pd.DataFrame:
    """Two symbols with overlapping dates to expose cross-symbol lag bugs."""
    rows = []
    for symbol, closes in (("KBANK", [100.0, 102.0, 101.0]), ("ADVANC", [200.0, 199.0, 203.0])):
        for trade_date, close in zip(
            [date(2023, 8, 25), date(2023, 8, 28), date(2023, 8, 29)],
            closes,
            strict=True,
        ):
            rows.append({"symbol": symbol, "trade_date": trade_date, "close": close})
    return pd.DataFrame(rows)


class TargetFormulaTests(unittest.TestCase):
    def test_level_is_the_raw_close(self):
        frame = make_frame()

        level = targets.build_target_level(frame)

        pd.testing.assert_series_equal(
            level.reset_index(drop=True),
            frame["close"].rename("target_level"),
            check_names=True,
        )

    def test_delta_does_not_cross_symbol_boundary(self):
        result = targets.add_targets(make_frame())

        first_rows = result.groupby("symbol", observed=True).head(1)
        self.assertTrue(first_rows["close_prev"].isna().all())
        kbank = result[result["symbol"] == "KBANK"].reset_index(drop=True)
        advanc = result[result["symbol"] == "ADVANC"].reset_index(drop=True)
        self.assertEqual(kbank.loc[1, "close_prev"], 100.0)
        self.assertEqual(advanc.loc[1, "close_prev"], 200.0)
        self.assertEqual(kbank.loc[1, "target_delta"], 2.0)
        self.assertEqual(advanc.loc[1, "target_delta"], -1.0)

    def test_reconstruct_returns_the_original_close(self):
        result = targets.add_targets(make_frame()).dropna(subset=["target_delta"])

        reconstructed = targets.reconstruct_from_delta(
            result["close_prev"], result["target_delta"]
        )

        pd.testing.assert_series_equal(
            reconstructed.reset_index(drop=True),
            result["close"].reset_index(drop=True).rename("reconstructed_close"),
        )

    def test_reconstruct_rejects_different_lengths(self):
        with self.assertRaises(ValueError):
            targets.reconstruct_from_delta(pd.Series([1.0]), pd.Series([1.0, 2.0]))


class SplitOrderTests(unittest.TestCase):
    def test_split_is_applied_after_target_creation(self):
        frame = make_frame()
        built = targets.add_targets(frame)
        windows = {
            "train": {"start_date": date(2023, 8, 25), "end_date_exclusive": date(2023, 8, 29)},
            "valid": {"start_date": date(2023, 8, 29), "end_date_exclusive": date(2023, 8, 30)},
            "test": {"start_date": date(2023, 8, 30), "end_date_exclusive": date(2023, 8, 31)},
        }

        split_frames = targets.apply_split_boundaries(built, windows)

        self.assertEqual(len(split_frames["train"]), 4)
        self.assertEqual(len(split_frames["valid"]), 2)
        self.assertEqual(len(split_frames["test"]), 0)
        self.assertTrue(split_frames["valid"]["close_prev"].notna().all())

    def test_rows_outside_windows_are_rejected(self):
        built = targets.add_targets(make_frame())
        windows = {
            "train": {"start_date": date(2023, 8, 25), "end_date_exclusive": date(2023, 8, 29)},
            "valid": {"start_date": date(2023, 8, 29), "end_date_exclusive": date(2023, 8, 29)},
            "test": {"start_date": date(2023, 8, 30), "end_date_exclusive": date(2023, 8, 30)},
        }

        with self.assertRaises(targets.TargetDefinitionError):
            targets.apply_split_boundaries(built, windows)


class ReleaseIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master_dir = Path("data/final_data/master-prices-v1")
        cls.available = all(
            (cls.master_dir / filename).is_file()
            for filename in (
                targets.FINAL_MASTER_FILENAME,
                targets.MASTER_MANIFEST_FILENAME,
                targets.MASTER_CHECKSUMS_FILENAME,
            )
        )

    def test_released_master_has_verified_checksum(self):
        if not self.available:
            self.skipTest("Released Master V1 files are not present in this checkout")

        frame, report = targets.load_master(self.master_dir / targets.FINAL_MASTER_FILENAME)

        self.assertEqual(len(frame), 4721)
        self.assertTrue(report["manifest_matches"])
        self.assertTrue(report["checksums_matches"])

    def test_released_master_keeps_boundary_previous_close(self):
        if not self.available:
            self.skipTest("Released Master V1 files are not present in this checkout")
        config = load_task3_config()
        frame, _ = targets.load_master(self.master_dir / targets.FINAL_MASTER_FILENAME)
        built = targets.add_targets(frame)
        split_frames = targets.apply_split_boundaries(built, config.evaluation_splits)
        validation = targets.validate_targets(built, split_frames)
        stats = targets.target_stats(split_frames)

        self.assertTrue(validation["all_checks_pass"], validation)
        self.assertTrue(split_frames["valid"]["close_prev"].notna().all())
        self.assertTrue(split_frames["test"]["close_prev"].notna().all())
        self.assertEqual(validation["rows_dropped"], 2)
        self.assertNotIn("target_delta", stats["by_split"]["test"]["by_symbol"]["KBANK"])

    def test_run_writes_target_artifacts(self):
        if not self.available:
            self.skipTest("Released Master V1 files are not present in this checkout")
        config = load_task3_config(
            output_root=Path(tempfile.mkdtemp()), run_id="20260826T150000000000Z"
        )
        logger = targets.logging.getLogger("test_task3_p03_targets")

        result = targets.run_target_definition(config, logger)

        self.assertEqual(result, 0)
        output_dir = config.output_dir(targets.TARGET_PHASE)
        self.assertTrue((output_dir / targets.TARGET_SPEC_FILENAME).is_file())
        self.assertTrue((output_dir / targets.TARGET_STATS_FILENAME).is_file())
        self.assertTrue((output_dir / "run_manifest.json").is_file())
        spec = json.loads((output_dir / targets.TARGET_SPEC_FILENAME).read_text())
        self.assertEqual(spec["dropped_rows"]["count"], 2)
        self.assertIsNone(spec["modeling_parameterizations"]["selected"])


if __name__ == "__main__":
    unittest.main()
