"""Build and read the physically isolated Task 3 v5 PIT snapshot."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


@dataclass(frozen=True)
class SnapshotSource:
    """One immutable Parquet source to split at the final-test boundary."""

    name: str
    path: Path
    date_column: str = "trade_date"
    development_start: date | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _date_bounds(table: pa.Table, column: str) -> dict[str, str | None]:
    if table.num_rows == 0:
        return {"start": None, "end": None}
    values = table[column]
    return {
        "start": pc.min(values).as_py().isoformat(),
        "end": pc.max(values).as_py().isoformat(),
    }


def _write_partition(table: pa.Table, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, compression="zstd", row_group_size=100_000)


def build_snapshot(
    sources: list[SnapshotSource],
    *,
    output_root: Path,
    development_end: date,
    sealed_start: date,
    sealed_end: date,
) -> dict[str, Any]:
    """Trusted one-time split; never exposes values from the sealed partition."""
    if sealed_start != development_end.fromordinal(development_end.toordinal() + 1):
        raise ValueError("sealed_start must be the calendar day after development_end")
    if sealed_end < sealed_start:
        raise ValueError("sealed_end must not precede sealed_start")
    if output_root.exists():
        raise FileExistsError(f"Snapshot output already exists: {output_root}")
    output_root.mkdir(parents=True)

    manifest: dict[str, Any] = {
        "status": "PASS",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "trusted_builder_exception": (
            "Source files were decoded once only to create physically separate development "
            "and sealed Parquet files; no values or statistics from sealed rows are reported."
        ),
        "development_end": development_end.isoformat(),
        "sealed_start": sealed_start.isoformat(),
        "sealed_end": sealed_end.isoformat(),
        "sources": {},
    }
    try:
        for source in sources:
            table = pq.read_table(source.path)
            if source.date_column not in table.column_names:
                raise ValueError(f"{source.name} lacks {source.date_column}")
            dates = table[source.date_column]
            dev_mask = pc.less_equal(dates, pa.scalar(development_end, type=pa.date32()))
            if source.development_start is not None:
                dev_mask = pc.and_(
                    dev_mask,
                    pc.greater_equal(
                        dates, pa.scalar(source.development_start, type=pa.date32())
                    ),
                )
            sealed_mask = pc.and_(
                pc.greater_equal(dates, pa.scalar(sealed_start, type=pa.date32())),
                pc.less_equal(dates, pa.scalar(sealed_end, type=pa.date32())),
            )
            development = table.filter(dev_mask)
            sealed = table.filter(sealed_mask)
            development_path = output_root / "development" / f"{source.name}.parquet"
            sealed_path = output_root / "sealed" / f"{source.name}.parquet"
            _write_partition(development, development_path)
            _write_partition(sealed, sealed_path)
            manifest["sources"][source.name] = {
                "source_path": str(source.path),
                "source_sha256": _sha256(source.path),
                "source_rows": table.num_rows,
                "development_rows": development.num_rows,
                "development_bounds": _date_bounds(development, source.date_column),
                "development_sha256": _sha256(development_path),
                "sealed_rows": sealed.num_rows,
                "sealed_bounds": _date_bounds(sealed, source.date_column),
                "sealed_sha256": _sha256(sealed_path),
                "schema": str(table.schema),
            }
        manifest_path = output_root / "snapshot_manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return manifest
    except Exception:
        manifest["status"] = "FAIL"
        raise


def load_development_table(path: Path, columns: list[str] | None = None) -> pa.Table:
    """Load a development artifact while refusing every sealed path."""
    if any(part.lower() == "sealed" for part in path.resolve().parts):
        raise ValueError(f"Development loader refuses sealed path: {path}")
    return pq.read_table(path, columns=columns)
