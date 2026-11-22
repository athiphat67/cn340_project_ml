"""Load and validate the approved Task 1 master dataset."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet


ALLOWED_SYMBOLS = frozenset({"KBANK", "ADVANC"})
REQUIRED_COLUMNS = (
    "timestamp",
    "trade_date",
    "symbol",
    "source",
    "source_symbol",
    "market",
    "currency",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "is_complete",
    "retrieved_at",
    "raw_record_id",
)
FORBIDDEN_COLUMNS = frozenset({"adjusted_close", "target", "feature", "split"})


@dataclass(frozen=True)
class MasterDataSummary:
    """Small audit summary recorded with every experiment."""

    rows: int
    symbols: dict[str, int]
    start_date: str
    end_date: str
    intervals: tuple[str, ...]
    sha256: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def sha256_file(path: Path) -> str:
    """Return the SHA-256 checksum without loading a whole file into memory."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assert_parquet_signature(path: Path) -> None:
    """Reject mislabeled downloads before passing them to PyArrow."""

    if path.stat().st_size < 8:
        raise ValueError(f"Input is too small to be a Parquet file: {path}")
    with path.open("rb") as handle:
        head = handle.read(4)
        handle.seek(-4, 2)
        tail = handle.read(4)
    if head != b"PAR1" or tail != b"PAR1":
        raise ValueError(
            f"Input is not a Parquet file despite its name: {path}. "
            "Check the downloaded attachment mapping."
        )


def validate_master_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate the approved daily master-data contract and return a sorted copy."""

    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"Master dataset is missing required columns: {missing}")

    forbidden = sorted(FORBIDDEN_COLUMNS & set(frame.columns))
    if forbidden:
        raise ValueError(f"Master dataset contains downstream columns: {forbidden}")

    required_nulls = {
        column: int(frame[column].isna().sum())
        for column in REQUIRED_COLUMNS
        if frame[column].isna().any()
    }
    if required_nulls:
        raise ValueError(f"Required columns contain nulls: {required_nulls}")

    symbols = set(frame["symbol"].astype(str).unique())
    if symbols != ALLOWED_SYMBOLS:
        raise ValueError(
            f"Expected exactly {sorted(ALLOWED_SYMBOLS)}, found {sorted(symbols)}"
        )

    intervals = set(frame["interval"].astype(str).unique())
    if intervals != {"1d"}:
        raise ValueError(f"Task 1 V1 expects daily interval only, found {intervals}")
    if set(frame["market"].astype(str).unique()) != {"SET"}:
        raise ValueError("Task 1 expects market=SET")
    if set(frame["currency"].astype(str).unique()) != {"THB"}:
        raise ValueError("Task 1 expects currency=THB")
    completion_values = set(frame["is_complete"].unique())
    if not completion_values <= {True, False}:
        raise ValueError("is_complete must contain boolean values only")
    if not frame["is_complete"].all():
        raise ValueError("Incomplete bars are not allowed")

    trade_dates = pd.to_datetime(frame["trade_date"], errors="raise")
    normalized = frame.copy()
    normalized["trade_date"] = trade_dates
    normalized["timestamp"] = pd.to_datetime(
        normalized["timestamp"], errors="raise", utc=True
    )
    normalized["retrieved_at"] = pd.to_datetime(
        normalized["retrieved_at"], errors="raise", utc=True
    )

    key = ["symbol", "interval", "trade_date"]
    duplicate_count = int(normalized.duplicated(key).sum())
    if duplicate_count:
        raise ValueError(f"Master dataset contains {duplicate_count} duplicate keys")

    numeric = {
        column: pd.to_numeric(normalized[column], errors="raise")
        for column in ("open", "high", "low", "close", "volume")
    }
    if any(not np.isfinite(values.to_numpy(dtype=float)).all() for values in numeric.values()):
        raise ValueError("OHLCV values must be finite")
    if any((numeric[column] <= 0).any() for column in numeric):
        raise ValueError("OHLCV values must be positive in Final Master V1")
    if not (
        (numeric["low"] <= numeric["open"])
        & (numeric["open"] <= numeric["high"])
        & (numeric["low"] <= numeric["close"])
        & (numeric["close"] <= numeric["high"])
    ).all():
        raise ValueError("Master dataset contains invalid OHLC ranges")
    for column, values in numeric.items():
        normalized[column] = values

    normalized = normalized.sort_values(key, kind="stable").reset_index(drop=True)
    for symbol, group in normalized.groupby("symbol", sort=False):
        if not group["trade_date"].is_monotonic_increasing:
            raise ValueError(f"Rows are not chronological for {symbol}")

    return normalized


def load_master_dataset(
    path: Path, *, expected_sha256: str | None = None
) -> tuple[pd.DataFrame, MasterDataSummary]:
    """Read, checksum, and validate a Parquet file regardless of filename suffix."""

    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    assert_parquet_signature(path)
    checksum = sha256_file(path)
    if expected_sha256 and checksum.lower() != expected_sha256.lower():
        raise ValueError(
            f"Dataset checksum mismatch: expected {expected_sha256}, got {checksum}"
        )

    frame = parquet.read_table(path).to_pandas()
    frame = validate_master_frame(frame)
    summary = MasterDataSummary(
        rows=len(frame),
        symbols={
            str(symbol): int(count)
            for symbol, count in frame["symbol"].value_counts().sort_index().items()
        },
        start_date=frame["trade_date"].min().date().isoformat(),
        end_date=frame["trade_date"].max().date().isoformat(),
        intervals=tuple(sorted(frame["interval"].astype(str).unique())),
        sha256=checksum,
    )
    return frame, summary
