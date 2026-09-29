import tempfile
import unittest
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

import pyarrow.parquet as pq

from src.data_ingestion.daily.parse_setsmart_historical_trading import (
    COLUMNS,
    EXCEL_EPOCH,
    excel_serial_to_date,
    parse_workbook,
    run_parse,
)


HEADER = [name for name, *_ in COLUMNS]

# Column order matches HEADER. Values mirror a real KBANK export row, including the
# "-" placeholders SETSMART writes for fields its package does not populate.
ROW_2026_08_25 = [
    "254", "255", "256", "253", "253", "-1", "-0.39", "254.4", "253", "254",
    "11424.8", "2906.42", "0.1", "0.03", "11428.86", "2907.45",
    "-", "-", "-",
    "11.79", "8.48", "1.01", "249.65", "5.54", "5.54",
    "599439.88", "0.49", "-", "-", "10", "2369327593", "-", "-", "-",
]
ROW_2026_08_24 = [
    "253", "254", "257", "253", "254", "1", "0.4", "255.8", "254", "255",
    "8353", "2136.73", "-", "-", "8357.4", "2137.86",
    "-", "-", "-",
    "11.98", "8.62", "1.03", "249.65", "5.45", "5.45",
    "608917.19", "0.35", "-", "-", "10", "2369327593", "-", "-", "XD",
]


def serial(value: date) -> str:
    return f"{(value - EXCEL_EPOCH).days}.0000462963"


def sheet_xml(rows: list[list[str]]) -> bytes:
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<worksheet xmlns="{namespace}"><sheetData>',
    ]
    for row_index, row in enumerate(rows, start=1):
        parts.append(f'<row r="{row_index}">')
        for column_index, value in enumerate(row):
            reference = ""
            remaining = column_index + 1
            while remaining:
                remaining, position = divmod(remaining - 1, 26)
                reference = chr(ord("A") + position) + reference
            parts.append(
                f'<c r="{reference}{row_index}"><v>{escape(value)}</v></c>'
            )
        parts.append("</row>")
    parts.append("</sheetData></worksheet>")
    return "".join(parts).encode("utf-8")


def write_workbook(path: Path, *, symbol: str = "KBANK", adjusted: str = "No") -> Path:
    rows = [
        ["Historical Trading", "", "29/08/2026 03:20:08"],
        ["Symbol", symbol],
        ["Adjusted Price:", adjusted],
        ["Trading Method:", "All"],
        ["Period :", "Daily"],
        ["From:", serial(date(2021, 1, 1))],
        ["to :", "25/08/2026"],
        ["KASIKORNBANK PUBLIC COMPANY LIMITED", symbol],
        ["Market :", "SET", "FINCIAL", "BANK"],
        HEADER,
        [serial(date(2026, 8, 25)), *ROW_2026_08_25],
        [serial(date(2026, 8, 24)), *ROW_2026_08_24],
        ["Remark:"],
        ["- Bid/Offer price showed as ATC means the best Bid/Offer at the end of day."],
    ]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml(rows))
    return path


class ExcelSerialTests(unittest.TestCase):
    def test_serial_maps_to_the_1900_date_system(self):
        self.assertEqual(excel_serial_to_date("46262.0000462963"), date(2026, 8, 28))
        self.assertEqual(excel_serial_to_date("44197"), date(2021, 1, 1))


class ParseWorkbookTests(unittest.TestCase):
    def test_reads_the_export_header_block(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "HistoricalTrading.xlsx")
            parsed = parse_workbook(path)

        metadata = parsed["metadata"]
        self.assertEqual(metadata["symbol"], "KBANK")
        self.assertEqual(metadata["company_name"], "KASIKORNBANK PUBLIC COMPANY LIMITED")
        self.assertEqual(metadata["market"], "SET")
        self.assertEqual(metadata["industry"], "FINCIAL")
        self.assertEqual(metadata["sector"], "BANK")
        self.assertEqual(metadata["adjusted_price_flag"], "N")
        self.assertEqual(metadata["trading_method"], "All")
        self.assertEqual(metadata["requested_start_date"], "2021-01-01")
        self.assertEqual(metadata["requested_end_date"], "2026-08-25")

    def test_reads_the_symbol_from_the_header_not_the_filename(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(
                Path(directory) / "HistoricalTrading-2.xlsx", symbol="ADVANC"
            )
            parsed = parse_workbook(path)
        self.assertEqual(parsed["metadata"]["symbol"], "ADVANC")

    def test_marks_an_adjusted_export_with_flag_y(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "adjusted.xlsx", adjusted="Yes")
            parsed = parse_workbook(path)
        self.assertEqual(parsed["metadata"]["adjusted_price_flag"], "Y")

    def test_prices_keep_exact_decimal_precision(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "HistoricalTrading.xlsx")
            parsed = parse_workbook(path)

        record = parsed["records"][-1]
        self.assertEqual(record["trade_date"], date(2026, 8, 25))
        self.assertEqual(record["close"], Decimal("253"))
        self.assertEqual(record["average"], Decimal("254.4"))
        self.assertEqual(record["bid"], Decimal("253"))
        self.assertEqual(record["offer"], Decimal("254"))

    def test_converts_k_shares_and_m_baht_into_base_units(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "HistoricalTrading.xlsx")
            parsed = parse_workbook(path)

        record = parsed["records"][-1]
        self.assertEqual(record["total_volume"], Decimal("11428860"))
        self.assertEqual(record["aom_volume"], Decimal("11424800"))
        self.assertEqual(record["tr_volume"], Decimal("100"))
        self.assertEqual(record["total_value"], Decimal("2907450000"))
        self.assertEqual(record["market_cap"], Decimal("599439880000"))

    def test_placeholder_dashes_become_null(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "HistoricalTrading.xlsx")
            parsed = parse_workbook(path)

        record = parsed["records"][-1]
        for field in ("nvdr_net_value", "beta", "roi", "aum", "trading_sign"):
            self.assertIsNone(record[field], field)

    def test_keeps_benefit_sign_text(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "HistoricalTrading.xlsx")
            parsed = parse_workbook(path)

        by_date = {record["trade_date"]: record for record in parsed["records"]}
        self.assertEqual(by_date[date(2026, 8, 24)]["benefit_sign"], "XD")
        self.assertIsNone(by_date[date(2026, 8, 25)]["benefit_sign"])

    def test_records_are_sorted_and_stop_before_the_remark_block(self):
        with tempfile.TemporaryDirectory() as directory:
            path = write_workbook(Path(directory) / "HistoricalTrading.xlsx")
            parsed = parse_workbook(path)

        self.assertEqual(parsed["quality"]["rows"], 2)
        self.assertEqual(
            [record["trade_date"] for record in parsed["records"]],
            [date(2026, 8, 24), date(2026, 8, 25)],
        )
        self.assertEqual(parsed["quality"]["status"], "ok")

    def test_rejects_an_unexpected_column_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.xlsx"
            rows = [
                ["Symbol", "KBANK"],
                ["Adjusted Price:", "No"],
                ["Period :", "Daily"],
                ["Date", "Prior", "Open", "Surprise"],
                [serial(date(2026, 8, 25)), "254", "255", "1"],
            ]
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("xl/worksheets/sheet1.xml", sheet_xml(rows))
            with self.assertRaises(ValueError) as error:
                parse_workbook(path)
        self.assertIn("Unexpected Historical Trading layout", str(error.exception))

    def test_rejects_a_non_daily_export(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "weekly.xlsx"
            rows = [["Symbol", "KBANK"], ["Adjusted Price:", "No"], ["Period :", "Weekly"]]
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("xl/worksheets/sheet1.xml", sheet_xml(rows))
            with self.assertRaises(ValueError) as error:
                parse_workbook(path)
        self.assertIn("Daily", str(error.exception))


class RunParseTests(unittest.TestCase):
    def test_archives_the_export_and_writes_parquet_with_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = write_workbook(root / "HistoricalTrading.xlsx")
            parsed_dir, manifest = run_parse(
                [source],
                raw_root=root / "raw",
                parsed_root=root / "parsed",
                run_id="RUN1",
                parsed_at=datetime(2026, 8, 29, tzinfo=UTC),
            )

            self.assertEqual(manifest["status"], "ok")
            export = manifest["exports"][0]
            archived = Path(export["raw_file"])
            self.assertTrue(archived.exists())
            self.assertEqual(archived.read_bytes(), source.read_bytes())

            table = pq.read_table(export["parquet_file"])
            self.assertEqual(table.num_rows, 2)
            self.assertEqual(set(table.column("symbol").to_pylist()), {"KBANK"})
            self.assertEqual(
                set(table.column("source").to_pylist()), {"setsmart_historical_trading"}
            )
            self.assertEqual(set(table.column("interval").to_pylist()), {"1d"})
            self.assertEqual(set(table.column("currency").to_pylist()), {"THB"})
            self.assertEqual(
                set(table.column("raw_sha256").to_pylist()), {export["raw_sha256"]}
            )
            self.assertEqual(set(table.column("raw_file").to_pylist()), {str(archived)})
            self.assertTrue((parsed_dir / "manifest.json").exists())

    def test_refuses_to_overwrite_an_existing_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = write_workbook(root / "HistoricalTrading.xlsx")
            (root / "parsed" / "RUN1").mkdir(parents=True)
            with self.assertRaises(FileExistsError):
                run_parse(
                    [source],
                    raw_root=root / "raw",
                    parsed_root=root / "parsed",
                    run_id="RUN1",
                )

    def test_rejects_two_exports_of_the_same_symbol_and_basis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = write_workbook(root / "one.xlsx")
            second = write_workbook(root / "two.xlsx")
            with self.assertRaises(FileExistsError):
                run_parse(
                    [first, second],
                    raw_root=root / "raw",
                    parsed_root=root / "parsed",
                    run_id="RUN1",
                )


if __name__ == "__main__":
    unittest.main()
