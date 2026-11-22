"""Build a provisional 30-minute Task 1 dataset from local 10-minute bars.

This module deliberately creates a derived artifact only.  It does not change
the source ZIP and does not approve the 10-minute source as an official market
data release.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as parquet

from .data import ALLOWED_SYMBOLS, FORBIDDEN_COLUMNS, REQUIRED_COLUMNS, sha256_file


SOURCE_INTERVAL = "10m"
OUTPUT_INTERVAL = "30m"
BAR_MINUTES = 10
SOURCE_BARS_PER_OUTPUT_BAR = 3
ALLOWED_SESSIONS = frozenset(
    {"morning", "intermission", "afternoon", "closing_label", "outside_session"}
)
AGGREGATED_SESSIONS = frozenset({"morning", "afternoon"})
SOURCE_REQUIRED_COLUMNS = frozenset(
    {
        *REQUIRED_COLUMNS,
        "bar_end",
        "tick_volume",
        "session",
        "is_set_trading_window",
    }
)


@dataclass(frozen=True)
class AggregationResult:
    """Derived 30m bars plus per-symbol/day conversion audit."""

    frame: pd.DataFrame
    audit: pd.DataFrame
    manifest: dict[str, Any]


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _timezone_series(
    values: pd.Series, *, field: str, timezone: str
) -> pd.Series:
    parsed = pd.to_datetime(values, errors="raise")
    if parsed.dt.tz is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed.dt.tz_convert(timezone)


def validate_10m_source_frame(
    frame: pd.DataFrame, *, expected_symbol: str | None = None
) -> pd.DataFrame:
    """Validate one local MT5 10m frame before any aggregation occurs."""

    missing = sorted(SOURCE_REQUIRED_COLUMNS - set(frame.columns))
    if missing:
        raise ValueError(f"10m source is missing required columns: {missing}")
    forbidden = sorted(FORBIDDEN_COLUMNS & set(frame.columns))
    if forbidden:
        raise ValueError(f"10m source contains downstream columns: {forbidden}")

    normalized = frame.copy()
    normalized["timestamp"] = _timezone_series(
        normalized["timestamp"], field="timestamp", timezone="Asia/Bangkok"
    )
    normalized["bar_end"] = _timezone_series(
        normalized["bar_end"], field="bar_end", timezone="Asia/Bangkok"
    )
    normalized["retrieved_at"] = _timezone_series(
        normalized["retrieved_at"], field="retrieved_at", timezone="UTC"
    )
    normalized["trade_date"] = pd.to_datetime(
        normalized["trade_date"], errors="raise"
    ).dt.normalize()

    symbols = set(normalized["symbol"].astype(str).unique())
    if expected_symbol is not None and symbols != {expected_symbol}:
        raise ValueError(
            f"Expected source symbol {expected_symbol}, found {sorted(symbols)}"
        )
    if not symbols <= ALLOWED_SYMBOLS:
        raise ValueError(f"Unexpected source symbols: {sorted(symbols)}")
    if set(normalized["interval"].astype(str).unique()) != {SOURCE_INTERVAL}:
        raise ValueError("10m source must contain interval=10m only")
    if set(normalized["market"].astype(str).unique()) != {"SET"}:
        raise ValueError("10m source must contain market=SET only")
    if set(normalized["currency"].astype(str).unique()) != {"THB"}:
        raise ValueError("10m source must contain currency=THB only")
    if set(normalized["source"].astype(str).unique()) != {"metatrader5"}:
        raise ValueError("10m source must contain source=metatrader5 only")

    completion_values = set(normalized["is_complete"].unique())
    if not completion_values <= {True, False}:
        raise ValueError("10m is_complete must contain boolean values only")
    if not normalized["is_complete"].all():
        raise ValueError("Incomplete 10m bars cannot be aggregated")
    if not normalized["is_set_trading_window"].all():
        raise ValueError("10m source contains bars outside the declared SET window")
    sessions = set(normalized["session"].astype(str).unique())
    if not sessions <= ALLOWED_SESSIONS:
        raise ValueError(f"Unexpected 10m session labels: {sorted(sessions)}")

    local_dates = normalized["timestamp"].dt.tz_localize(None).dt.normalize()
    if not (local_dates == normalized["trade_date"]).all():
        raise ValueError("10m timestamp local date must equal trade_date")
    if not (normalized["timestamp"].dt.minute.mod(BAR_MINUTES) == 0).all():
        raise ValueError("10m timestamps must align to 10-minute boundaries")
    if not (
        normalized["bar_end"]
        == normalized["timestamp"] + pd.Timedelta(minutes=BAR_MINUTES)
    ).all():
        raise ValueError("10m bar_end must equal timestamp plus 10 minutes")

    key = ["symbol", "interval", "timestamp"]
    duplicate_count = int(normalized.duplicated(key).sum())
    if duplicate_count:
        raise ValueError(f"10m source contains {duplicate_count} duplicate keys")
    if normalized["raw_record_id"].isna().any():
        raise ValueError("10m source raw_record_id cannot contain nulls")
    if normalized["raw_record_id"].duplicated().any():
        raise ValueError("10m source raw_record_id must be unique")

    numeric_columns = [
        "open",
        "high",
        "low",
        "close",
        "volume",
        "tick_volume",
    ]
    numeric = {
        column: pd.to_numeric(normalized[column], errors="raise")
        for column in numeric_columns
    }
    if any(
        not np.isfinite(values.to_numpy(dtype=float)).all()
        for values in numeric.values()
    ):
        raise ValueError("10m OHLCV values must be finite")
    if any((numeric[column] <= 0).any() for column in ("open", "high", "low", "close")):
        raise ValueError("10m prices must be positive")
    if (numeric["volume"] < 0).any() or (numeric["tick_volume"] < 0).any():
        raise ValueError("10m volume and tick_volume cannot be negative")
    if not (
        (numeric["low"] <= numeric["open"])
        & (numeric["open"] <= numeric["high"])
        & (numeric["low"] <= numeric["close"])
        & (numeric["close"] <= numeric["high"])
    ).all():
        raise ValueError("10m source contains invalid OHLC ranges")
    for column, values in numeric.items():
        normalized[column] = values.astype(float)

    return normalized.sort_values(key, kind="stable").reset_index(drop=True)


def _contiguous_chunks(group: pd.DataFrame) -> Iterable[pd.DataFrame]:
    """Yield runs whose source timestamps are consecutive 10-minute bars."""

    if group.empty:
        return
    timestamps = group["timestamp"].reset_index(drop=True)
    boundaries = timestamps.diff().ne(pd.Timedelta(minutes=BAR_MINUTES))
    chunk_ids = boundaries.cumsum()
    for _, chunk in group.reset_index(drop=True).groupby(chunk_ids, sort=False):
        yield chunk.reset_index(drop=True)


def _build_output_row(group: pd.DataFrame) -> dict[str, Any]:
    first = group.iloc[0]
    last = group.iloc[-1]
    source_timestamp = pd.Timestamp(first["timestamp"])
    source_ids = tuple(str(value) for value in group["raw_record_id"])
    source_id_digest = _sha256_bytes("|".join(source_ids).encode("utf-8"))[:16]
    return {
        "timestamp": source_timestamp,
        "bar_end": source_timestamp + pd.Timedelta(minutes=30),
        "trade_date": source_timestamp.tz_localize(None).normalize(),
        "symbol": str(first["symbol"]),
        "source": "derived_from_metatrader5_10m",
        "source_symbol": str(first["source_symbol"]),
        "market": "SET",
        "currency": "THB",
        "interval": OUTPUT_INTERVAL,
        "open": float(first["open"]),
        "high": float(group["high"].max()),
        "low": float(group["low"].min()),
        "close": float(last["close"]),
        # These are sums of broker-reported MT5 values, not SET volume.
        "volume": float(group["volume"].sum()),
        "tick_volume": float(group["tick_volume"].sum()),
        "session": str(first["session"]),
        "is_set_trading_window": True,
        "is_complete": True,
        "retrieved_at": last["retrieved_at"],
        "raw_record_id": (
            f"derived:10m-to-30m:{first['symbol']}:{source_timestamp.isoformat()}"
            f":{source_id_digest}"
        ),
        "source_bar_count": int(len(group)),
        "source_start_timestamp": source_timestamp,
        "source_end_timestamp": pd.Timestamp(last["bar_end"]),
        "source_raw_record_ids": json.dumps(source_ids, ensure_ascii=False),
    }


def aggregate_10m_frame(frame: pd.DataFrame) -> AggregationResult:
    """Aggregate validated 10m bars into non-overlapping contiguous 30m bars."""

    symbols = set(frame["symbol"].astype(str).unique())
    if symbols != ALLOWED_SYMBOLS:
        raise ValueError(
            f"Aggregation requires both symbols {sorted(ALLOWED_SYMBOLS)}, "
            f"found {sorted(symbols)}"
        )
    rows: list[dict[str, Any]] = []
    audits: list[dict[str, Any]] = []
    working = frame.copy()
    working["_trade_date"] = working["trade_date"]

    for (symbol, trade_date), daily in working.groupby(
        ["symbol", "_trade_date"], sort=True
    ):
        eligible = daily[daily["session"].isin(AGGREGATED_SESSIONS)]
        output_before = len(rows)
        for (_, _session), session_frame in eligible.groupby(
            ["_trade_date", "session"], sort=False
        ):
            for chunk in _contiguous_chunks(session_frame.sort_values("timestamp")):
                for offset in range(
                    0, len(chunk) - SOURCE_BARS_PER_OUTPUT_BAR + 1, SOURCE_BARS_PER_OUTPUT_BAR
                ):
                    source_group = chunk.iloc[
                        offset : offset + SOURCE_BARS_PER_OUTPUT_BAR
                    ]
                    if len(source_group) == SOURCE_BARS_PER_OUTPUT_BAR:
                        rows.append(_build_output_row(source_group))
        output_rows = len(rows) - output_before
        aggregated_source_rows = output_rows * SOURCE_BARS_PER_OUTPUT_BAR
        audits.append(
            {
                "symbol": str(symbol),
                "trade_date": pd.Timestamp(trade_date).date().isoformat(),
                "source_rows": int(len(daily)),
                "eligible_source_rows": int(len(eligible)),
                "aggregated_rows": int(output_rows),
                "aggregated_source_rows": int(aggregated_source_rows),
                "excluded_non_aggregated_session_rows": int(len(daily) - len(eligible)),
                "excluded_incomplete_group_rows": int(
                    len(eligible) - aggregated_source_rows
                ),
                "first_source_timestamp": daily["timestamp"].min().isoformat(),
                "last_source_timestamp": daily["timestamp"].max().isoformat(),
                "status": "PASS" if output_rows else "FAIL_NO_COMPLETE_GROUP",
            }
        )

    output = pd.DataFrame(rows)
    if output.empty:
        raise ValueError("10m source produced no complete 30m groups")
    output = output.sort_values(["symbol", "timestamp"], kind="stable").reset_index(
        drop=True
    )
    output_matrix = output[["open", "high", "low", "close", "volume"]].to_numpy(
        dtype=float
    )
    if not np.isfinite(output_matrix).all():
        raise ValueError("Aggregated 30m matrix contains non-finite values")
    if output["raw_record_id"].duplicated().any():
        raise ValueError("Aggregated 30m raw_record_id is not unique")

    audit = pd.DataFrame(audits).sort_values(
        ["symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    manifest = {
        "status": "PROVISIONAL_ONLY",
        "source_interval": SOURCE_INTERVAL,
        "output_interval": OUTPUT_INTERVAL,
        "aggregation_rule": (
            "non-overlapping groups of 3 consecutive 10m bars within the same "
            "symbol, trade_date, and morning/afternoon session"
        ),
        "excluded_sessions": sorted(ALLOWED_SESSIONS - AGGREGATED_SESSIONS),
        "volume_policy": (
            "sum source MT5 volume and tick_volume for schema/provenance only; "
            "neither is approved as SET traded volume or selected as a Task 1 feature"
        ),
        "source_rows": int(len(frame)),
        "output_rows": int(len(output)),
        "output_symbols": {
            str(symbol): int(count)
            for symbol, count in output["symbol"].value_counts().sort_index().items()
        },
        "excluded_source_rows": int(
            audit["excluded_non_aggregated_session_rows"].sum()
            + audit["excluded_incomplete_group_rows"].sum()
        ),
        "audit_rows": int(len(audit)),
    }
    return AggregationResult(frame=output, audit=audit, manifest=manifest)


def load_10m_zip(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Read the two Parquet members in a ZIP without extracting or mutating it."""

    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    source_members: dict[str, dict[str, Any]] = {}
    frames: list[pd.DataFrame] = []
    with ZipFile(path) as archive:
        for symbol in sorted(ALLOWED_SYMBOLS):
            candidates = sorted(
                name
                for name in archive.namelist()
                if name.startswith(f"data/{symbol}_10M_") and name.endswith(".parquet")
            )
            if len(candidates) != 1:
                raise ValueError(
                    f"Expected exactly one {symbol} 10m Parquet member, found {candidates}"
                )
            member = candidates[0]
            payload = archive.read(member)
            source = validate_10m_source_frame(
                pd.read_parquet(BytesIO(payload)), expected_symbol=symbol
            )
            frames.append(source)
            source_members[member] = {
                "sha256": _sha256_bytes(payload),
                "rows": int(len(source)),
                "symbol": symbol,
            }
    combined = pd.concat(frames, ignore_index=True)
    combined = validate_10m_source_frame(combined)
    return combined, {
        "zip_path": str(path),
        "zip_sha256": sha256_file(path),
        "members": source_members,
    }


def write_derived_30m(
    input_zip: Path, output_parquet: Path, manifest_path: Path, audit_path: Path
) -> Path:
    """Create immutable derived artifacts and return the Parquet path."""

    for path in (output_parquet, manifest_path, audit_path):
        if path.exists():
            raise FileExistsError(
                f"Refusing to overwrite derived artifact; choose a new path: {path}"
            )
    source, source_manifest = load_10m_zip(input_zip)
    result = aggregate_10m_frame(source)
    output_parquet.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    parquet.write_table(
        pa.Table.from_pandas(result.frame, preserve_index=False), output_parquet
    )
    manifest = {
        **result.manifest,
        "input": source_manifest,
        "output": {
            "path": str(output_parquet.resolve()),
            "sha256": sha256_file(output_parquet),
        },
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    result.audit.to_csv(audit_path, index=False)
    return output_parquet


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Aggregate local 10m MT5 bars into a provisional 30m dataset."
    )
    parser.add_argument("--input-zip", type=Path, required=True)
    parser.add_argument("--output-parquet", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    return parser


def main() -> int:
    args = build_argument_parser().parse_args()
    output = write_derived_30m(
        args.input_zip, args.output_parquet, args.manifest, args.audit
    )
    print(f"Derived 30m dataset written to: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
