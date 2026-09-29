"""Create chronological train, validation and test files from Final Master V1."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as parquet
import yaml

from .build_master_dataset import SYMBOLS, json_bytes, load_json
from ..common.artifact_io import write_new


SPLITS = ("train", "valid", "test")
DEFAULT_MASTER_PREFIX = "master_prices_v1"
FINAL_FILENAME = f"{DEFAULT_MASTER_PREFIX}.parquet"
FORBIDDEN_FIELDS = ("adjusted_close", "target", "feature", "split")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_date(value: str, *, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO date: {value!r}") from error


def load_split_windows(config_path: Path) -> dict[str, dict[str, date]]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    raw = config.get("data", {}).get("evaluation_splits")
    if not isinstance(raw, dict):
        raise ValueError("Config must define data.evaluation_splits")

    windows = {}
    for split in SPLITS:
        item = raw.get(split)
        if not isinstance(item, dict):
            raise ValueError(f"Missing evaluation split config: {split}")
        windows[split] = {
            "start_date": parse_date(item["start_date"], field=f"{split}.start_date"),
            "end_date_exclusive": parse_date(
                item["end_date_exclusive"], field=f"{split}.end_date_exclusive"
            ),
        }

    for previous, current in zip(SPLITS, SPLITS[1:]):
        if windows[previous]["end_date_exclusive"] != windows[current]["start_date"]:
            raise ValueError(f"Split windows have a gap or overlap: {previous} -> {current}")
        if windows[previous]["start_date"] >= windows[previous]["end_date_exclusive"]:
            raise ValueError(f"Empty or reversed split window: {previous}")
    if windows["test"]["start_date"] >= windows["test"]["end_date_exclusive"]:
        raise ValueError("Empty or reversed split window: test")
    blind_start = raw.get("blind_test", {}).get("start_date")
    if blind_start and windows["test"]["end_date_exclusive"] != parse_date(
        blind_start, field="blind_test.start_date"
    ):
        raise ValueError("Test end must equal blind-test start")
    return windows


def validate_source(table: pa.Table, manifest: dict[str, Any]) -> dict[str, Any]:
    required = {"trade_date", "symbol", "interval"}
    missing = sorted(required - set(table.column_names))
    forbidden = sorted(set(FORBIDDEN_FIELDS) & set(table.column_names))
    rows = table.to_pylist()
    keys = [(row["symbol"], row["interval"], row["trade_date"]) for row in rows]
    checks = {
        "final_manifest_pass": manifest.get("status") == "PASS",
        "required_columns": not missing,
        "allowed_symbols": set(table["symbol"].to_pylist()) == set(SYMBOLS),
        "daily_interval_only": set(table["interval"].to_pylist()) == {"1d"},
        "primary_key_unique": len(keys) == len(set(keys)),
        "no_forbidden_columns": not forbidden,
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "missing_columns": missing,
        "forbidden_columns": forbidden,
        "rows": table.num_rows,
    }


def split_report(
    *,
    dataset_version: str,
    input_sha256: str,
    rows_by_split: dict[str, dict[str, int]],
    reserved_rows: int,
    windows: dict[str, dict[str, date]],
) -> bytes:
    lines = [
        "# Train / Valid / Test Split Report",
        "",
        "สถานะ: **PASS**",
        "",
        f"- Dataset: `{dataset_version}`",
        f"- Input Master V1 SHA-256: `{input_sha256}`",
        "- วิธีแบ่ง: chronological date split ตาม `trade_date`; ไม่มี random shuffle",
        "",
        "## Boundaries",
        "",
    ]
    for split in SPLITS:
        window = windows[split]
        lines.append(
            f"- `{split}`: `{window['start_date']}` inclusive ถึง `{window['end_date_exclusive']}` exclusive"
        )
    lines.extend(
        [
            "",
            "## Counts",
            "",
            "| Split | KBANK | ADVANC | Total |",
            "|---|---:|---:|---:|",
        ]
    )
    for split in SPLITS:
        counts = rows_by_split[split]
        lines.append(
            f"| {split} | {counts['KBANK']:,} | {counts['ADVANC']:,} | {sum(counts.values()):,} |"
        )
    lines.extend(
        [
            "",
            f"Reserved rows outside evaluation windows: {reserved_rows:,}",
            "",
            "ข้อกำหนด leakage: สร้าง target ก่อน apply split โดยเฉพาะ Task 2 ที่ต้องใช้ close ของวันซื้อขายก่อนหน้า และ fit scaler/encoder/imputer เฉพาะ train หลังจาก split แล้ว",
            "",
            "Test ใช้รายงานผลครั้งสุดท้ายเท่านั้น ห้ามใช้เลือก feature, hyperparameter หรือ model",
            "",
        ]
    )
    return "\n".join(lines).encode("utf-8")


def split_master_dataset(
    master_dir: Path,
    *,
    config_path: Path,
    output_root: Path,
    dataset_version: str,
    code_version: str,
    master_prefix: str = DEFAULT_MASTER_PREFIX,
) -> tuple[Path, dict[str, Any]]:
    """Create immutable train/valid/test artifacts from an approved final master."""
    master_path = master_dir / f"{master_prefix}.parquet"
    manifest_path = master_dir / f"{master_prefix}.manifest.json"
    manifest = load_json(manifest_path)
    if manifest.get("output_sha256") != file_sha256(master_path):
        raise ValueError("Final Master V1 checksum does not match its manifest")
    table = parquet.read_table(master_path)
    source_quality = validate_source(table, manifest)
    if source_quality["status"] != "PASS":
        raise ValueError("Cannot split a failing Final Master V1")
    windows = load_split_windows(config_path)

    split_indices: dict[str, list[int]] = {split: [] for split in SPLITS}
    reserved_indices = []
    for index, row in enumerate(table.to_pylist()):
        trade_date = row["trade_date"]
        matching = [
            split
            for split in SPLITS
            if windows[split]["start_date"]
            <= trade_date
            < windows[split]["end_date_exclusive"]
        ]
        if len(matching) == 1:
            split_indices[matching[0]].append(index)
        elif not matching:
            reserved_indices.append(index)
        else:
            raise ValueError(f"Trade date matched multiple split windows: {trade_date}")

    split_tables = {
        split: table.take(pa.array(indices, type=pa.int64()))
        for split, indices in split_indices.items()
    }
    rows_by_split = {}
    for split, split_table in split_tables.items():
        symbols = split_table["symbol"].to_pylist()
        rows_by_split[split] = {
            symbol: symbols.count(symbol) for symbol in SYMBOLS
        }
        if any(count == 0 for count in rows_by_split[split].values()):
            raise ValueError(f"Split does not contain both symbols: {split}")

    accounted_rows = sum(len(indices) for indices in split_indices.values()) + len(
        reserved_indices
    )
    if accounted_rows != table.num_rows:
        raise ValueError("Split row accounting does not balance")

    output_dir = output_root / dataset_version
    output_dir.mkdir(parents=True, exist_ok=False)
    output_paths = {}
    for split, split_table in split_tables.items():
        path = output_dir / f"{split}.parquet"
        buffer = io.BytesIO()
        parquet.write_table(split_table, buffer, compression="zstd")
        write_new(path, buffer.getvalue())
        output_paths[split] = path

    config_sha256 = file_sha256(config_path)
    split_manifest = {
        "status": "PASS",
        "phase": "Derived evaluation split",
        "dataset_version": dataset_version,
        "source_dataset_version": manifest["dataset_version"],
        "created_at": datetime.now(UTC).isoformat(),
        "code_version": code_version,
        "input_master_path": str(master_path),
        "input_master_sha256": file_sha256(master_path),
        "config_path": str(config_path),
        "config_sha256": config_sha256,
        "policy": "chronological trade_date split; no random shuffle; target construction precedes split",
        "windows": {
            split: {
                "start_date": window["start_date"].isoformat(),
                "end_date_exclusive": window["end_date_exclusive"].isoformat(),
            }
            for split, window in windows.items()
        },
        "rows_by_split": rows_by_split,
        "reserved_rows": len(reserved_indices),
        "source_rows": table.num_rows,
        "outputs": [
            "train.parquet",
            "valid.parquet",
            "test.parquet",
            "split_manifest.json",
            "split_quality.json",
            "split_checksums.json",
            "SPLIT_REPORT.md",
        ],
    }
    quality = {
        "status": "PASS",
        "checks": {
            "source_quality": source_quality["status"] == "PASS",
            "chronological_windows": True,
            "no_overlap": True,
            "row_accounting_balanced": accounted_rows == table.num_rows,
            "both_symbols_in_each_split": all(
                all(count > 0 for count in counts.values())
                for counts in rows_by_split.values()
            ),
            "schema_matches_master": all(
                split_table.schema == table.schema
                for split_table in split_tables.values()
            ),
            "no_reserved_rows_in_outputs": len(reserved_indices)
            == table.num_rows - sum(len(indices) for indices in split_indices.values()),
        },
        "source_rows": table.num_rows,
        "rows_by_split": rows_by_split,
        "reserved_rows": len(reserved_indices),
        "source_quality": source_quality,
    }
    if not all(quality["checks"].values()):
        raise ValueError("Evaluation split quality checks failed")
    write_new(output_dir / "split_manifest.json", json_bytes(split_manifest))
    write_new(output_dir / "split_quality.json", json_bytes(quality))
    write_new(
        output_dir / "SPLIT_REPORT.md",
        split_report(
            dataset_version=dataset_version,
            input_sha256=split_manifest["input_master_sha256"],
            rows_by_split=rows_by_split,
            reserved_rows=len(reserved_indices),
            windows=windows,
        ),
    )
    checksums = {
        "scope": "Input/config and non-cyclic split parquet outputs; manifest/quality/report/checksum self-hashes are excluded.",
        "inputs": {
            str(master_path): file_sha256(master_path),
            str(manifest_path): file_sha256(manifest_path),
            str(config_path): config_sha256,
        },
        "outputs": {
            path.name: file_sha256(path) for path in output_paths.values()
        },
    }
    write_new(output_dir / "split_checksums.json", json_bytes(checksums))
    return output_dir, split_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=Path("data/final_data"))
    parser.add_argument("--dataset-version", default="master-prices-v1-splits")
    parser.add_argument(
        "--master-prefix",
        default=DEFAULT_MASTER_PREFIX,
        help="Filename stem of the final master parquet and manifest to split.",
    )
    parser.add_argument("--code-version", required=True)
    args = parser.parse_args()
    output_dir, manifest = split_master_dataset(
        args.master_dir,
        config_path=args.config,
        output_root=args.output_root,
        dataset_version=args.dataset_version,
        code_version=args.code_version,
        master_prefix=args.master_prefix,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
