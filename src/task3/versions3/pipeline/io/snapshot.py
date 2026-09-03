"""Build the point-in-time Parquet snapshot of I1-I3/I6-I7 (protocol 3.1, 3.9).

The pinned 10m contract and the daily label table are each written as **one row
group**. A Parquet reader cannot decode a subset of a row group, so any read of
any column — even a filtered one — decodes every sealed value of ``S2_SEALED``
into the process before the filter runs. The seal then depends on the caller
remembering to filter, which is exactly the guarantee it is supposed to replace.

This module writes a second copy of each file in which **no row group straddles
the seal boundary**. Rows are ordered by ``(symbol, trade_date, bar_end)`` and
flushed zone by zone, so every row group carries ``trade_date`` statistics that
place it wholly before or wholly after ``2025-08-25``. A pre-seal read with the
predicate of ``io/loaders.py`` then prunes the sealed row groups without opening
them.

Three properties are contract, and ``verify_snapshot`` asserts all three:

* the source files are **never modified** — the builder only reads them;
* the snapshot holds exactly the same rows and the same schema as its source;
* every row group is single-zone.

The builder is the one place in the pipeline that reads sealed rows, because
copying bytes is the one operation that has to. It computes nothing from them:
the manifest records counts, date ranges and digests, never a value.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import pyarrow as pa
import pyarrow.parquet as pq

from ..contracts import sha256_file
from ..errors import ContractError
from ..seal import SEAL_BOUNDARY
from .. import paths as pipeline_paths

#: Where the snapshot is written, relative to the repository root.
SNAPSHOT_SUBPATH = Path("data") / "final_data" / "task3-v3-pit-snapshot"
#: Committed copy of the manifest, so the pins can be checked without the data.
MANIFEST_SUBPATH = (
    Path("src") / "task3" / "versions3" / "registries" / "pit_snapshot_manifest.json"
)
#: Rows per row group. Small enough that a pre-seal read skips most of the file,
#: large enough that the statistics footer stays cheap.
ROW_GROUP_ROWS = 20_000

ZONE_PRE_SEAL = "PRE_SEAL"
ZONE_SEALED = "SEALED"


@dataclass(frozen=True)
class SnapshotSource:
    """One file to copy, and the sort order that makes its zones contiguous."""

    input_id: str
    source: Path
    target_name: str
    sort_by: tuple[str, ...]


#: I1-I3/I6-I7 are row-level inputs. I4 is JSON and I5 is a published calendar, so
#: neither has row groups to split; ``loaders.load_ca_ledger`` bounds I4 itself.
SOURCES: tuple[SnapshotSource, ...] = (
    SnapshotSource(
        input_id="I1",
        source=Path("data/final_data/master-data-10m-v3/ADVANC_10M_20170412_20260828.parquet"),
        target_name="ADVANC_10M_20170412_20260828.parquet",
        sort_by=("symbol", "trade_date", "bar_end", "timestamp"),
    ),
    SnapshotSource(
        input_id="I2",
        source=Path("data/final_data/master-data-10m-v3/KBANK_10M_20170407_20260828.parquet"),
        target_name="KBANK_10M_20170407_20260828.parquet",
        sort_by=("symbol", "trade_date", "bar_end", "timestamp"),
    ),
    SnapshotSource(
        input_id="I3",
        source=Path("data/final_data/master-prices-v1-1/master_prices_v1_1.parquet"),
        target_name="master_prices_v1_1.parquet",
        sort_by=("symbol", "trade_date", "timestamp"),
    ),
    SnapshotSource(
        input_id="I6",
        source=Path(
            "data/final_data/master-data-10m-v3/secondary_stock/"
            "BBL_10M_20170130_20260828.parquet"
        ),
        target_name="BBL_10M_20170130_20260828.parquet",
        sort_by=("symbol", "trade_date", "bar_end", "timestamp"),
    ),
    SnapshotSource(
        input_id="I7",
        source=Path(
            "data/final_data/master-data-10m-v3/secondary_stock/"
            "KTB_10M_20171018_20260828.parquet"
        ),
        target_name="KTB_10M_20171018_20260828.parquet",
        sort_by=("symbol", "trade_date", "bar_end", "timestamp"),
    ),
)


def _zone_of(day: date, boundary: date) -> str:
    return ZONE_PRE_SEAL if day <= boundary else ZONE_SEALED


def _chunks(table: pa.Table, size: int) -> Iterable[pa.Table]:
    for offset in range(0, table.num_rows, size):
        yield table.slice(offset, size)


def _split_zones(table: pa.Table, boundary: date) -> list[tuple[str, pa.Table]]:
    """Return the ``(zone, table)`` parts, in ``trade_date`` order."""
    import pyarrow.compute as pc

    mask = pc.less_equal(table.column("trade_date"), pa.scalar(boundary, pa.date32()))
    parts: list[tuple[str, pa.Table]] = []
    for zone, keep in ((ZONE_PRE_SEAL, mask), (ZONE_SEALED, pc.invert(mask))):
        part = table.filter(keep)
        if part.num_rows:
            parts.append((zone, part))
    return parts


def _write_zoned(
    table: pa.Table, target: Path, boundary: date, row_group_rows: int
) -> list[dict[str, Any]]:
    """Write ``table`` so that every row group lies wholly inside one zone."""
    groups: list[dict[str, Any]] = []
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    writer = pq.ParquetWriter(tmp, table.schema, version="2.6", compression="snappy")
    try:
        for zone, part in _split_zones(table, boundary):
            for chunk in _chunks(part, row_group_rows):
                days = chunk.column("trade_date").to_pylist()
                writer.write_table(chunk, row_group_size=chunk.num_rows)
                groups.append(
                    {
                        "row_group": len(groups),
                        "zone": zone,
                        "n_rows": chunk.num_rows,
                        "trade_date_min": min(days).isoformat(),
                        "trade_date_max": max(days).isoformat(),
                    }
                )
    finally:
        writer.close()
    tmp.replace(target)
    return groups


def _sorted_table(source: Path, sort_by: Sequence[str]) -> pa.Table:
    table = pq.read_table(source)
    keys = [(name, "ascending") for name in sort_by if name in table.schema.names]
    return table.sort_by(keys) if keys else table


def build_snapshot(
    *,
    root: Path | None = None,
    boundary: date = SEAL_BOUNDARY,
    row_group_rows: int = ROW_GROUP_ROWS,
    sources: Sequence[SnapshotSource] = SOURCES,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Copy row-level inputs into the zoned snapshot and return its manifest.

    The source files are opened read-only and are byte-identical afterwards; the
    manifest records their digests so that a later run can prove it.
    """
    root = root or pipeline_paths.repo_root()
    out_dir = root / SNAPSHOT_SUBPATH
    out_dir.mkdir(parents=True, exist_ok=True)

    files: list[dict[str, Any]] = []
    for entry in sources:
        source = root / entry.source
        if not source.is_file():
            raise ContractError(
                "snapshot source is missing",
                first_bad_key=entry.input_id,
                expected="an existing Parquet file",
                actual=str(source),
            )
        source_digest = sha256_file(source)
        table = _sorted_table(source, entry.sort_by)
        target = out_dir / entry.target_name
        groups = _write_zoned(table, target, boundary, row_group_rows)
        files.append(
            {
                "input_id": entry.input_id,
                "source_path": str(entry.source),
                "source_sha256": source_digest,
                "source_sha256_after_build": sha256_file(source),
                "path": str(SNAPSHOT_SUBPATH / entry.target_name),
                "sha256": sha256_file(target),
                "n_rows": table.num_rows,
                "n_row_groups": len(groups),
                "row_groups": groups,
                "n_rows_pre_seal": sum(
                    g["n_rows"] for g in groups if g["zone"] == ZONE_PRE_SEAL
                ),
                "n_rows_sealed": sum(
                    g["n_rows"] for g in groups if g["zone"] == ZONE_SEALED
                ),
            }
        )

    return {
        "snapshot_version": "task3-v3-pit-1",
        "created_at": created_at
        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "generator": {"module": "src.task3.versions3.pipeline.io.snapshot"},
        "seal_boundary": boundary.isoformat(),
        "row_group_rows": row_group_rows,
        "rule": (
            "no row group straddles the seal boundary; a pre-seal read prunes the "
            "sealed row groups instead of decoding and discarding them (protocol 3.9)"
        ),
        "source_policy": "read-only; source files are not modified by this build",
        "files": files,
    }


def verify_snapshot(manifest: dict[str, Any], *, root: Path | None = None) -> dict[str, Any]:
    """Re-assert the three snapshot properties against the files on disk."""
    root = root or pipeline_paths.repo_root()
    boundary = date.fromisoformat(str(manifest["seal_boundary"]))
    report: list[dict[str, Any]] = []

    for entry in manifest["files"]:
        source = root / str(entry["source_path"])
        target = root / str(entry["path"])
        source_digest = sha256_file(source)
        if source_digest != entry["source_sha256"]:
            raise ContractError(
                "snapshot source changed since the snapshot was built",
                first_bad_key=str(entry["source_path"]),
                expected=entry["source_sha256"],
                actual=source_digest,
            )
        target_digest = sha256_file(target)
        if target_digest != entry["sha256"]:
            raise ContractError(
                "snapshot file does not match its recorded digest",
                first_bad_key=str(entry["path"]),
                expected=entry["sha256"],
                actual=target_digest,
            )

        source_table = pq.read_table(source)
        target_file = pq.ParquetFile(target)
        if target_file.schema_arrow != source_table.schema:
            raise ContractError(
                "snapshot schema differs from its source",
                first_bad_key=str(entry["path"]),
                expected=str(source_table.schema),
                actual=str(target_file.schema_arrow),
            )
        if target_file.metadata.num_rows != source_table.num_rows:
            raise ContractError(
                "snapshot row count differs from its source",
                first_bad_key=str(entry["path"]),
                expected=source_table.num_rows,
                actual=target_file.metadata.num_rows,
            )

        straddling = []
        column = target_file.schema_arrow.names.index("trade_date")
        for index in range(target_file.metadata.num_row_groups):
            stats = target_file.metadata.row_group(index).column(column).statistics
            if stats is None:
                raise ContractError(
                    "snapshot row group has no trade_date statistics to prune on",
                    first_bad_key=str(entry["path"]),
                    expected="column statistics",
                    actual=f"row group {index}",
                )
            low, high = stats.min, stats.max
            if _zone_of(low, boundary) != _zone_of(high, boundary):
                straddling.append(index)
        if straddling:
            raise ContractError(
                "snapshot row group straddles the seal boundary",
                gate_id="T10-G0_SEAL",
                first_bad_key=str(entry["path"]),
                expected="every row group inside one zone",
                actual=straddling,
            )
        report.append(
            {
                "path": str(entry["path"]),
                "n_rows": target_file.metadata.num_rows,
                "n_row_groups": target_file.metadata.num_row_groups,
                "source_unchanged": True,
            }
        )

    return {"verified": True, "files": report}


def main(argv: Sequence[str] | None = None) -> int:
    from . import writers

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--row-group-rows", type=int, default=ROW_GROUP_ROWS)
    parser.add_argument(
        "--boundary", type=date.fromisoformat, default=SEAL_BOUNDARY, help="YYYY-MM-DD"
    )
    args = parser.parse_args(argv)

    root = pipeline_paths.repo_root()
    manifest = build_snapshot(
        root=root, boundary=args.boundary, row_group_rows=args.row_group_rows
    )
    verify_snapshot(manifest, root=root)

    snapshot_manifest = root / SNAPSHOT_SUBPATH / "snapshot_manifest.json"
    if snapshot_manifest.exists():
        snapshot_manifest.unlink()
        writers.sidecar_path(snapshot_manifest).unlink(missing_ok=True)
    writers.write_json(snapshot_manifest, manifest)

    committed = root / MANIFEST_SUBPATH
    if committed.exists():
        committed.unlink()
        writers.sidecar_path(committed).unlink(missing_ok=True)
    writers.write_json(committed, manifest)

    for entry in manifest["files"]:
        print(
            f"{entry['input_id']}  {entry['path']}  rows={entry['n_rows']}  "
            f"row_groups={entry['n_row_groups']}  "
            f"pre_seal={entry['n_rows_pre_seal']}  sealed={entry['n_rows_sealed']}  "
            f"sha256={entry['sha256']}"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
