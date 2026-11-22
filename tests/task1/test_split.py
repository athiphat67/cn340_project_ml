import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.task1.split import assign_splits, load_split_windows, split_symbol_frame


def write_split_config(path: Path) -> None:
    path.write_text(
        """data:
  evaluation_splits:
    train:
      start_date: '2020-01-01'
      end_date_exclusive: '2020-01-03'
    valid:
      start_date: '2020-01-03'
      end_date_exclusive: '2020-01-05'
    test:
      start_date: '2020-01-05'
      end_date_exclusive: '2020-01-07'
""",
        encoding="utf-8",
    )


def make_modeling_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"symbol": symbol, "trade_date": trade_date, "target": index % 2}
            for symbol in ("KBANK", "ADVANC")
            for index, trade_date in enumerate(
                pd.date_range("2020-01-01", periods=6)
            )
        ]
    )


class ChronologicalSplitTests(unittest.TestCase):
    def test_assigns_approved_half_open_windows_without_shuffling(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "default.yaml"
            write_split_config(config_path)

            result = assign_splits(
                make_modeling_frame(), load_split_windows(config_path)
            )
            kbank = split_symbol_frame(result, "KBANK")

            self.assertEqual(kbank["train"]["target"].tolist(), [0, 1])
            self.assertEqual(kbank["valid"]["target"].tolist(), [0, 1])
            self.assertEqual(kbank["test"]["target"].tolist(), [0, 1])
            self.assertLess(
                kbank["train"]["trade_date"].max(),
                kbank["valid"]["trade_date"].min(),
            )
            self.assertLess(
                kbank["valid"]["trade_date"].max(),
                kbank["test"]["trade_date"].min(),
            )

    def test_rejects_overlapping_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "default.yaml"
            config_path.write_text(
                """data:
  evaluation_splits:
    train: {start_date: '2020-01-01', end_date_exclusive: '2020-01-04'}
    valid: {start_date: '2020-01-03', end_date_exclusive: '2020-01-05'}
    test: {start_date: '2020-01-05', end_date_exclusive: '2020-01-07'}
""",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "overlap"):
                load_split_windows(config_path)

    def test_rejects_a_split_with_only_one_class(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "default.yaml"
            write_split_config(config_path)
            source = make_modeling_frame()
            source.loc[source["trade_date"] < "2020-01-03", "target"] = 0
            with self.assertRaisesRegex(ValueError, "one target class"):
                assign_splits(source, load_split_windows(config_path))


if __name__ == "__main__":
    unittest.main()
