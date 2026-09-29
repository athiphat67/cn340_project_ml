import json
import tempfile
import unittest
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from src.data_ingestion.master.merge_sources import merge_sources, resolve_source
from src.data_ingestion.daily.normalize_setsmart_eod import statistics_schema
from src.data_ingestion.daily.normalize_yahoo_daily import parquet_schema


BANGKOK = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("KBANK", "ADVANC")
CONFIG = """
contract:
  version: "1.1"
data:
  symbols:
    - "KBANK"
    - "ADVANC"
  historical_coverage:
    start_date: "2020-12-30"
    end_date: "2021-01-06"
  evaluation_splits:
    train:
      start_date: "2020-12-30"
      end_date_exclusive: "2021-01-06"
  source_precedence:
    - source: "setsmart_eod"
      start_date: "2021-01-01"
    - source: "yahoo_chart"
      start_date: "2020-12-30"
      end_date_exclusive: "2021-01-01"
"""


def canonical_row(symbol: str, trade_date: str, source: str, close: str) -> dict:
    day = date.fromisoformat(trade_date)
    price = Decimal(close)
    return {
        "timestamp": datetime.combine(day, time(10, 0), tzinfo=BANGKOK),
        "trade_date": day,
        "symbol": symbol,
        "source": source,
        "source_symbol": symbol,
        "market": "SET",
        "currency": "THB",
        "interval": "1d",
        "open": price,
        "high": price,
        "low": price,
        "close": price,
        "volume": Decimal("1000"),
        "is_complete": True,
        "retrieved_at": datetime(2026, 8, 29, tzinfo=UTC),
        "adjusted_close": price,
        "raw_record_id": f"{source}:{symbol}:1d:{trade_date}:sha",
        "raw_file": f"data/raw/{source}/{symbol}.json",
        "raw_sha256": "sha",
    }


def statistics_row(symbol: str, trade_date: str) -> dict:
    row = {
        "trade_date": date.fromisoformat(trade_date),
        "symbol": symbol,
        "source": "setsmart_eod",
        "interval": "1d",
        "adjusted_price_flag": "N",
        "raw_record_id": f"setsmart_eod:{symbol}:1d:{trade_date}:sha",
    }
    for field in statistics_schema():
        if field.name not in row:
            row[field.name] = Decimal("1")
    return row


def write_normalized(
    directory: Path, source: str, rows_by_symbol: dict[str, list[dict]]
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for symbol, rows in rows_by_symbol.items():
        parquet.write_table(
            pa.Table.from_pylist(rows, schema=parquet_schema()),
            directory / f"{symbol}.parquet",
        )
        if source == "setsmart_eod":
            parquet.write_table(
                pa.Table.from_pylist(
                    [
                        statistics_row(symbol, row["trade_date"].isoformat())
                        for row in rows
                    ],
                    schema=statistics_schema(),
                ),
                directory / f"{symbol}_statistics.parquet",
            )
    (directory / "transformation_manifest.json").write_text(
        json.dumps(
            {
                "status": "PASS",
                "source": source,
                "interval": "1d",
                "normalization_id": f"{source}-normalization",
            }
        ),
        encoding="utf-8",
    )
    return directory


class MergeSourcesTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.config_path = self.root / "default.yaml"
        self.config_path.write_text(CONFIG, encoding="utf-8")
        self.addCleanup(self._temp.cleanup)

    def build(self, *, yahoo: dict[str, list[str]], setsmart: dict[str, list[str]]):
        write_normalized(
            self.root / "yahoo",
            "yahoo_chart",
            {
                symbol: [
                    canonical_row(symbol, day, "yahoo_chart", "100")
                    for day in yahoo[symbol]
                ]
                for symbol in SYMBOLS
            },
        )
        write_normalized(
            self.root / "setsmart",
            "setsmart_eod",
            {
                symbol: [
                    canonical_row(symbol, day, "setsmart_eod", "101")
                    for day in setsmart[symbol]
                ]
                for symbol in SYMBOLS
            },
        )
        return merge_sources(
            setsmart_dir=self.root / "setsmart",
            yahoo_dir=self.root / "yahoo",
            config_path=self.config_path,
            output_root=self.root / "merged",
            merge_id="merge-test",
        )

    def test_precedence_rules_are_resolved_by_first_match(self):
        rules = [
            {
                "source": "setsmart_eod",
                "start_date": date(2021, 1, 1),
                "end_date_exclusive": None,
            },
            {
                "source": "yahoo_chart",
                "start_date": date(2016, 8, 25),
                "end_date_exclusive": date(2021, 1, 1),
            },
        ]
        self.assertEqual(resolve_source(date(2020, 12, 31), rules), "yahoo_chart")
        self.assertEqual(resolve_source(date(2021, 1, 1), rules), "setsmart_eod")
        self.assertIsNone(resolve_source(date(2016, 1, 1), rules))

    def test_authoritative_source_wins_over_the_backfill_after_the_seam(self):
        days = ["2020-12-30", "2021-01-04", "2021-01-05"]
        output_dir, manifest = self.build(
            yahoo={symbol: days for symbol in SYMBOLS},
            setsmart={symbol: ["2021-01-04", "2021-01-05"] for symbol in SYMBOLS},
        )

        self.assertEqual(manifest["summary"]["output_rows"], 6)
        rows = parquet.read_table(output_dir / "KBANK.parquet").to_pylist()
        self.assertEqual(
            [(row["trade_date"].isoformat(), row["source"]) for row in rows],
            [
                ("2020-12-30", "yahoo_chart"),
                ("2021-01-04", "setsmart_eod"),
                ("2021-01-05", "setsmart_eod"),
            ],
        )
        self.assertEqual(
            manifest["summary"]["exclusion_reason_counts"][
                "SUPERSEDED_BY_HIGHER_PRECEDENCE_SOURCE"
            ],
            4,
        )

    def test_backfill_row_on_a_non_trading_day_is_excluded_with_its_own_reason(self):
        output_dir, manifest = self.build(
            # 2021-01-01 is a SET holiday the backfill provider still reports.
            yahoo={symbol: ["2020-12-30", "2021-01-01", "2021-01-04"] for symbol in SYMBOLS},
            setsmart={symbol: ["2021-01-04"] for symbol in SYMBOLS},
        )

        self.assertEqual(
            manifest["summary"]["exclusion_reason_counts"]["NON_TRADING_DAY_PER_SET_CALENDAR"],
            2,
        )
        exclusions = [
            json.loads(line)
            for line in (output_dir / "exclusions.jsonl").read_text().splitlines()
            if line
        ]
        holiday = [
            item
            for item in exclusions
            if item["reason_code"] == "NON_TRADING_DAY_PER_SET_CALENDAR"
        ]
        self.assertEqual({item["trade_date"] for item in holiday}, {"2021-01-01"})

    def test_rows_outside_the_observation_window_are_excluded(self):
        _, manifest = self.build(
            yahoo={symbol: ["2020-12-30"] for symbol in SYMBOLS},
            setsmart={symbol: ["2021-01-04", "2021-01-07"] for symbol in SYMBOLS},
        )

        self.assertEqual(
            manifest["summary"]["exclusion_reason_counts"]["OUTSIDE_OBSERVATION_WINDOW"], 2
        )
        self.assertEqual(manifest["summary"]["output_rows"], 4)

    def test_unequal_symbol_row_counts_fail_the_merge(self):
        with self.assertRaises(ValueError):
            self.build(
                yahoo={"KBANK": ["2020-12-30"], "ADVANC": []},
                setsmart={symbol: ["2021-01-04"] for symbol in SYMBOLS},
            )

    def test_overlap_evidence_records_what_the_discarded_source_said(self):
        output_dir, _ = self.build(
            yahoo={symbol: ["2020-12-30", "2021-01-04"] for symbol in SYMBOLS},
            setsmart={symbol: ["2021-01-04", "2021-01-05"] for symbol in SYMBOLS},
        )

        overlap = json.loads((output_dir / "overlap_comparison.json").read_text())
        self.assertEqual(overlap["KBANK"]["overlap_rows"], 1)
        self.assertEqual(overlap["KBANK"]["yahoo_absent_dates"], ["2021-01-05"])
        self.assertEqual(overlap["KBANK"]["price_difference_rows"], 1)
        difference = overlap["KBANK"]["price_differences"][0]
        self.assertEqual(difference["fields"]["close"]["setsmart_eod"], "101.000000000000000")
        self.assertEqual(difference["fields"]["close"]["yahoo_chart"], "100.000000000000000")

    def test_statistics_follow_only_the_accepted_authoritative_rows(self):
        output_dir, _ = self.build(
            yahoo={symbol: ["2020-12-30"] for symbol in SYMBOLS},
            setsmart={symbol: ["2021-01-04", "2021-01-07"] for symbol in SYMBOLS},
        )

        statistics = parquet.read_table(
            output_dir / "KBANK_statistics.parquet"
        ).to_pylist()
        self.assertEqual(
            [row["trade_date"].isoformat() for row in statistics], ["2021-01-04"]
        )


if __name__ == "__main__":
    unittest.main()
