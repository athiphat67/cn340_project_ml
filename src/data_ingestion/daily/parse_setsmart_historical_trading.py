"""Parse SETSMART Historical Trading exports into canonical Parquet with provenance."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
import xml.etree.ElementTree as ElementTree
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from ..common.artifact_io import write_new


SHEET_NAMESPACE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
SHEET_PATH = "xl/worksheets/sheet1.xml"
# Excel serial 1 is 1900-01-01 under the 1900 date system, which also mis-counts
# 1900 as a leap year, so serial 0 lands on 1899-12-30.
EXCEL_EPOCH = date(1899, 12, 30)
SOURCE_NAME = "setsmart_historical_trading"
NULL_TOKENS = {"", "-", "N/A", "NaN", "nan", "null"}

THOUSAND = Decimal(1000)
MILLION = Decimal(1_000_000)

PRICE_TYPE = pa.decimal128(38, 15)
QUANTITY_TYPE = pa.decimal128(30, 6)

# Header text is matched exactly so a layout change from SET fails loudly instead
# of silently shifting every column by one.
COLUMNS: tuple[tuple[str, str, str, Decimal | None], ...] = (
    ("Date", "trade_date", "date", None),
    ("Prior", "prior", "price", None),
    ("Open", "open", "price", None),
    ("High", "high", "price", None),
    ("Low", "low", "price", None),
    ("Close", "close", "price", None),
    ("Change", "change", "price", None),
    ("%Change", "percent_change", "ratio", None),
    ("Average", "average", "price", None),
    ("Bid", "bid", "price", None),
    ("Offer", "offer", "price", None),
    ("AOM Volume (k.Shares)", "aom_volume", "quantity", THOUSAND),
    ("AOM Value (M.Baht)", "aom_value", "quantity", MILLION),
    ("TR Volume (k.Shares)", "tr_volume", "quantity", THOUSAND),
    ("TR Value (M.Baht)", "tr_value", "quantity", MILLION),
    ("Total Volume (k.Shares)", "total_volume", "quantity", THOUSAND),
    ("Total Value (M.Baht)", "total_value", "quantity", MILLION),
    ("NVDR Buy Value (M.Baht)", "nvdr_buy_value", "quantity", MILLION),
    ("NVDR Sell Value (M.Baht)", "nvdr_sell_value", "quantity", MILLION),
    ("NVDR Net Value (M.Baht)", "nvdr_net_value", "quantity", MILLION),
    ("P/E", "pe", "ratio", None),
    ("PEG", "peg", "ratio", None),
    ("P/BV", "pbv", "ratio", None),
    ("BVPS (Baht)", "bvps", "price", None),
    ("%Dividend Yield", "dividend_yield", "ratio", None),
    ("%12M Dividend Yield", "dividend_yield_12m", "ratio", None),
    ("Market Cap. (M.Baht)", "market_cap", "quantity", MILLION),
    ("%Volume Turnover", "volume_turnover", "ratio", None),
    ("ROI", "roi", "ratio", None),
    ("Beta", "beta", "ratio", None),
    ("Par (Baht)", "par", "price", None),
    ("Listed Shares", "listed_shares", "quantity", None),
    ("AUM (M.Baht)", "aum", "quantity", MILLION),
    ("Trading Sign", "trading_sign", "text", None),
    ("Benefit Sign", "benefit_sign", "text", None),
)

ARROW_TYPE_BY_KIND = {
    "price": PRICE_TYPE,
    "quantity": QUANTITY_TYPE,
    "ratio": pa.float64(),
    "text": pa.string(),
}


def column_index(reference: str) -> int:
    """Convert a spreadsheet cell reference such as ``AI27`` into a zero-based column."""
    letters = re.match(r"([A-Z]+)", reference)
    if letters is None:
        raise ValueError(f"Unreadable cell reference {reference!r}")
    index = 0
    for character in letters.group(1):
        index = index * 26 + ord(character) - ord("A") + 1
    return index - 1


def read_sheet_rows(workbook_path: Path) -> list[list[str]]:
    """Read the first worksheet as a dense grid of cell strings."""
    with zipfile.ZipFile(workbook_path) as archive:
        names = set(archive.namelist())
        if "xl/sharedStrings.xml" in names:
            raise ValueError(
                "Workbook uses shared strings; SETSMART exports store inline values only"
            )
        if SHEET_PATH not in names:
            raise ValueError(f"{workbook_path} does not contain {SHEET_PATH}")
        sheet = ElementTree.fromstring(archive.read(SHEET_PATH))

    rows: list[list[str]] = []
    for row in sheet.iter(f"{SHEET_NAMESPACE}row"):
        cells: dict[int, str] = {}
        for cell in row.findall(f"{SHEET_NAMESPACE}c"):
            reference = cell.get("r")
            if reference is None:
                continue
            value = cell.find(f"{SHEET_NAMESPACE}v")
            cells[column_index(reference)] = (value.text or "") if value is not None else ""
        width = max(cells) + 1 if cells else 0
        rows.append([cells.get(index, "") for index in range(width)])
    return rows


def find_label(rows: list[list[str]], label: str) -> str | None:
    """Return the value next to a header label such as ``Symbol`` or ``Period :``."""
    normalized = label.rstrip(": ").casefold()
    for row in rows:
        if row and row[0].rstrip(": ").casefold() == normalized:
            return row[1] if len(row) > 1 else None
    return None


def excel_serial_to_date(value: str) -> date:
    """Convert an Excel 1900-system serial number to a calendar date."""
    try:
        serial = Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"{value!r} is not an Excel date serial") from error
    return EXCEL_EPOCH + timedelta(days=int(serial))


def parse_thai_date(value: str) -> date | None:
    """Parse the ``DD/MM/YYYY`` dates SETSMART writes into header cells."""
    match = re.match(r"^\s*(\d{2})/(\d{2})/(\d{4})", value or "")
    if match is None:
        return None
    day, month, year = (int(part) for part in match.groups())
    return date(year, month, day)


def parse_decimal(token: str, *, scale: Decimal | None) -> Decimal | None:
    """Parse one numeric cell, treating SETSMART's placeholder tokens as null."""
    cleaned = (token or "").strip().replace(",", "")
    if cleaned in NULL_TOKENS:
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return value * scale if scale is not None else value


def find_header_row(rows: list[list[str]]) -> int:
    """Locate the data header row, which starts with ``Date`` and declares ``Prior``."""
    for index, row in enumerate(rows):
        if row and row[0].strip() == "Date" and "Prior" in row:
            return index
    raise ValueError("Export does not contain a Historical Trading header row")


def parse_metadata(rows: list[list[str]], workbook_path: Path) -> dict[str, Any]:
    """Extract the export header block that identifies symbol, basis and coverage."""
    symbol = (find_label(rows, "Symbol") or "").strip()
    if not symbol:
        raise ValueError(f"{workbook_path} does not declare a Symbol in its header block")

    adjusted = (find_label(rows, "Adjusted Price") or "").strip().casefold()
    if adjusted not in {"yes", "no"}:
        raise ValueError(f"Unexpected 'Adjusted Price' value {adjusted!r}")

    period = (find_label(rows, "Period") or "").strip()
    if period.casefold() != "daily":
        raise ValueError(f"Only Daily exports are supported, got {period!r}")

    requested_from = find_label(rows, "From") or ""
    requested_to = find_label(rows, "to") or ""
    try:
        start_date = excel_serial_to_date(requested_from)
    except ValueError:
        start_date = parse_thai_date(requested_from)

    company_name = None
    industry = None
    sector = None
    market = None
    for row in rows:
        if len(row) > 1 and row[1].strip() == symbol and row[0].strip() != "Symbol":
            company_name = row[0].strip() or None
        if row and row[0].rstrip(": ").casefold() == "market":
            market = row[1].strip() if len(row) > 1 else None
            industry = row[2].strip() if len(row) > 2 else None
            sector = row[3].strip() if len(row) > 3 else None

    return {
        "symbol": symbol,
        "company_name": company_name,
        "market": market,
        "industry": industry,
        "sector": sector,
        "adjusted_price_flag": "Y" if adjusted == "yes" else "N",
        "trading_method": (find_label(rows, "Trading Method") or "").strip() or None,
        "period": period,
        "requested_start_date": start_date.isoformat() if start_date else None,
        "requested_end_date": (
            parse_thai_date(requested_to).isoformat() if parse_thai_date(requested_to) else None
        ),
        "export_timestamp_text": rows[0][2].strip() if rows and len(rows[0]) > 2 else None,
    }


def parse_workbook(workbook_path: Path) -> dict[str, Any]:
    """Parse one Historical Trading export into records plus its provenance metadata."""
    payload = workbook_path.read_bytes()
    rows = read_sheet_rows(workbook_path)
    metadata = parse_metadata(rows, workbook_path)

    header_index = find_header_row(rows)
    header = [cell.strip() for cell in rows[header_index]]
    expected = [name for name, *_ in COLUMNS]
    if header != expected:
        missing = [name for name in expected if name not in header]
        unexpected = [name for name in header if name not in expected]
        raise ValueError(
            "Unexpected Historical Trading layout. "
            f"missing={missing} unexpected={unexpected}"
        )

    records: list[dict[str, Any]] = []
    non_numeric_bid_offer_rows = 0
    for row in rows[header_index + 1 :]:
        if not row or not row[0].strip():
            continue
        try:
            trade_date = excel_serial_to_date(row[0])
        except ValueError:
            # The remark block after the last data row starts with free text.
            break

        record: dict[str, Any] = {"trade_date": trade_date}
        for position, (header_name, field, kind, scale) in enumerate(COLUMNS):
            if field == "trade_date":
                continue
            token = row[position] if position < len(row) else ""
            if kind == "text":
                cleaned = (token or "").strip()
                record[field] = None if cleaned in NULL_TOKENS else cleaned
                continue
            value = parse_decimal(token, scale=scale)
            if field in {"bid", "offer"} and value is None:
                cleaned = (token or "").strip()
                if cleaned not in NULL_TOKENS:
                    # Bid/Offer can hold ATO or ATC when the security is halted.
                    non_numeric_bid_offer_rows += 1
            record[field] = float(value) if kind == "ratio" and value is not None else value
        records.append(record)

    if not records:
        raise ValueError(f"{workbook_path} contains no data rows")

    trade_dates = [record["trade_date"] for record in records]
    duplicates = len(trade_dates) - len(set(trade_dates))
    problems = []
    if duplicates:
        problems.append(f"export contains {duplicates} duplicate trade dates")
    if any(record["close"] is None for record in records):
        problems.append("export contains rows without a close price")

    records.sort(key=lambda record: record["trade_date"])
    return {
        "metadata": metadata,
        "records": records,
        "raw_bytes": len(payload),
        "raw_sha256": hashlib.sha256(payload).hexdigest(),
        "quality": {
            "status": "ok" if not problems else "partial",
            "problems": problems,
            "rows": len(records),
            "actual_start_date": min(trade_dates).isoformat(),
            "actual_end_date": max(trade_dates).isoformat(),
            "duplicate_trade_dates": duplicates,
            "non_numeric_bid_offer_rows": non_numeric_bid_offer_rows,
        },
    }


def build_table(parsed: dict[str, Any], *, source_file: str, retrieved_at: datetime) -> pa.Table:
    """Build the Arrow table for one export, carrying identity and provenance per row."""
    metadata = parsed["metadata"]
    records = parsed["records"]
    row_count = len(records)

    identity_fields = [
        ("symbol", pa.string(), [metadata["symbol"]] * row_count),
        ("source", pa.string(), [SOURCE_NAME] * row_count),
        ("source_symbol", pa.string(), [metadata["symbol"]] * row_count),
        ("market", pa.string(), [metadata["market"]] * row_count),
        ("currency", pa.string(), ["THB"] * row_count),
        ("interval", pa.string(), ["1d"] * row_count),
        (
            "adjusted_price_flag",
            pa.string(),
            [metadata["adjusted_price_flag"]] * row_count,
        ),
        ("trading_method", pa.string(), [metadata["trading_method"]] * row_count),
    ]

    arrays = [pa.array([record["trade_date"] for record in records], type=pa.date32())]
    names = ["trade_date"]
    for name, arrow_type, values in identity_fields:
        arrays.append(pa.array(values, type=arrow_type))
        names.append(name)
    for _, field, kind, _ in COLUMNS:
        if field == "trade_date":
            continue
        arrays.append(
            pa.array([record[field] for record in records], type=ARROW_TYPE_BY_KIND[kind])
        )
        names.append(field)

    arrays.append(
        pa.array([retrieved_at] * row_count, type=pa.timestamp("us", tz="UTC"))
    )
    names.append("retrieved_at")
    arrays.append(pa.array([source_file] * row_count, type=pa.string()))
    names.append("raw_file")
    arrays.append(pa.array([parsed["raw_sha256"]] * row_count, type=pa.string()))
    names.append("raw_sha256")
    return pa.Table.from_arrays(arrays, names=names)


def run_parse(
    inputs: list[Path],
    *,
    raw_root: Path,
    parsed_root: Path,
    run_id: str,
    parsed_at: datetime | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Archive each export immutably, then write its parsed Parquet and manifest."""
    raw_run_dir = raw_root / run_id
    parsed_run_dir = parsed_root / run_id
    for target in (raw_run_dir, parsed_run_dir):
        if target.exists():
            raise FileExistsError(f"Immutable run target already exists: {target}")
    raw_run_dir.mkdir(parents=True, exist_ok=False)
    parsed_run_dir.mkdir(parents=True, exist_ok=False)

    parse_time = (parsed_at or datetime.now(UTC)).astimezone(UTC)
    exports = []
    for workbook_path in inputs:
        parsed = parse_workbook(workbook_path)
        metadata = parsed["metadata"]
        symbol = metadata["symbol"]

        archived_path = raw_run_dir / f"{symbol}_{metadata['adjusted_price_flag']}.xlsx"
        if archived_path.exists():
            raise FileExistsError(f"Duplicate export for {symbol}: {archived_path}")
        shutil.copyfile(workbook_path, archived_path)

        retrieved_at = datetime.fromtimestamp(workbook_path.stat().st_mtime, UTC)
        table = build_table(
            parsed, source_file=str(archived_path), retrieved_at=retrieved_at
        )
        parquet_path = parsed_run_dir / f"{symbol}_{metadata['adjusted_price_flag']}.parquet"
        pq.write_table(table, parquet_path)

        exports.append(
            {
                "status": parsed["quality"]["status"],
                "input_file": str(workbook_path),
                "raw_file": str(archived_path),
                "raw_bytes": parsed["raw_bytes"],
                "raw_sha256": parsed["raw_sha256"],
                "parquet_file": str(parquet_path),
                "retrieved_at": retrieved_at.isoformat(),
                "metadata": metadata,
                "quality": parsed["quality"],
            }
        )

    status = "ok" if all(export["status"] == "ok" for export in exports) else "partial"
    manifest = {
        "status": status,
        "phase": "SETSMART Historical Trading parse",
        "source": SOURCE_NAME,
        "interval": "1d",
        "run_id": run_id,
        "parsed_at": parse_time.isoformat(),
        "raw_run_dir": str(raw_run_dir),
        "parsed_run_dir": str(parsed_run_dir),
        "unit_policy": {
            "volume": "shares (k.Shares columns multiplied by 1,000)",
            "value": "THB (M.Baht columns multiplied by 1,000,000)",
            "price_precision": "decimal128(38, 15), parsed from the exported text",
        },
        "storage_policy": "private_coursework_repository",
        "redistribution": "prohibited_without_written_permission",
        "exports": exports,
    }
    write_new(
        parsed_run_dir / "manifest.json",
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
    )
    return parsed_run_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        nargs="+",
        required=True,
        help="Historical Trading .xlsx exports, one per symbol and price basis.",
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        default=Path("data/raw/setsmart_historical_trading"),
        help="Ignored private root for the archived original exports.",
    )
    parser.add_argument(
        "--parsed-root",
        type=Path,
        default=Path("data/processed/setsmart_historical_trading"),
        help="Ignored private root for the parsed Parquet output.",
    )
    parser.add_argument("--run-id", help="Immutable run identifier; defaults to UTC timestamp.")
    args = parser.parse_args()

    now = datetime.now(UTC)
    run_id = args.run_id or now.strftime("%Y%m%dT%H%M%S%fZ")
    parsed_run_dir, manifest = run_parse(
        list(args.input),
        raw_root=args.raw_root,
        parsed_root=args.parsed_root,
        run_id=run_id,
        parsed_at=now,
    )
    print(parsed_run_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
