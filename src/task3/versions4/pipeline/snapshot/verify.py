"""Gate the snapshot before any audit may open it (protocol §3.8 rule 9).

``READY`` means: every input digest bound, every unit inside S1, every schema
equal to its source contract, sampled rows equal to the source field by field,
and every bound readable from the path before a row is decoded. ``READY`` is a
precondition for the audit, not an M1 pass.
"""

from __future__ import annotations

import json
import platform
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .build import (CA_SCHEMA, FAILED, READY, SETSMART_SCHEMA, SILVER_SCHEMA, WRITING, _seconds_of_day,
                    _silver_payload, parse_unit_dir, read_unit, write_failed)
from .spec import SnapshotError, SnapshotSpec, sha256_file

DATED_ROLES = ("intraday", "gold_labels", "silver_labels")


def require_ready(snapshot: Path) -> Path:
    """Refuse a snapshot the audit is not allowed to read."""
    snapshot = Path(snapshot)
    if (snapshot / FAILED).exists():
        raise SnapshotError("ready_gate", "snapshot is marked FAILED", path=snapshot)
    if not (snapshot / READY).exists():
        raise SnapshotError("ready_gate", "snapshot has no READY.json", path=snapshot)
    return snapshot


def _units(target: Path) -> list[Path]:
    return sorted(path.parent.relative_to(target) for path in target.rglob("part.parquet"))


def _expected_schema(spec: SnapshotSpec, role: str, symbol: str) -> list[tuple[str, str]]:
    if role == "silver_labels":
        return [(field.name, str(field.type)) for field in SILVER_SCHEMA]
    if role == "ca":
        return [(field.name, str(field.type)) for field in CA_SCHEMA]
    if role == "setsmart_eod":
        return [(field.name, str(field.type)) for field in SETSMART_SCHEMA]
    return list(spec.entry(role, symbol).fields)


def _check_unit(spec: SnapshotSpec, target: Path, relative: Path,
                digests: dict[str, str]) -> dict[str, Any]:
    fields = parse_unit_dir(relative)
    role, symbol = fields["role"], fields["symbol"]
    path = target / relative / "part.parquet"
    if digests.get(relative.as_posix()) != sha256_file(path):
        raise SnapshotError("unit", "unit digest differs from the build report", unit=relative.as_posix())
    table = read_unit(path)
    schema = [(field.name, str(field.type)) for field in table.schema]
    if schema != _expected_schema(spec, role, symbol):
        raise SnapshotError("schema", "unit schema differs from its source contract",
                            unit=relative.as_posix())
    if set(table.column("symbol").to_pylist()) - {symbol}:
        raise SnapshotError("bounds", "unit holds a symbol its path does not name",
                            unit=relative.as_posix())

    if role in DATED_ROLES:
        days = set(table.column("trade_date").to_pylist())
        if days - {fields["trade_date"]}:
            raise SnapshotError("bounds", "unit holds a trade_date its path does not name",
                                unit=relative.as_posix())
        if not spec.in_bounds(fields["trade_date"]):
            raise SnapshotError("bounds", "unit lies outside the S1 window", unit=relative.as_posix())
    else:
        column = "trade_date" if role == "setsmart_eod" else "ex_date_partition_only"
        outside = [day for day in table.column(column).to_pylist() if not spec.in_bounds(day)]
        if outside:
            raise SnapshotError("bounds", "unit holds a date outside the S1 window",
                                unit=relative.as_posix(), rows=len(outside))

    if role == "intraday":
        at_or_before, after = spec.partitions
        expected = {at_or_before if seconds <= spec.cutoff_seconds else after
                    for seconds in _seconds_of_day(table.column(spec.cutoff_field))}
        if expected - {fields["cutoff_partition"]}:
            raise SnapshotError("cutoff", "unit holds a bar on the wrong side of the cutoff",
                                unit=relative.as_posix())
    return {"unit": relative.as_posix(), "rows": table.num_rows, "role": role,
            "symbol": symbol, "variant": fields.get("adjusted"), "table": table}


def _sample(rows: int, limit: int) -> list[int]:
    if rows <= limit:
        return list(range(rows))
    step = max(rows // limit, 1)
    return sorted({min(index * step, rows - 1) for index in range(limit)})


def _compare_parquet(spec: SnapshotSpec, role: str, symbol: str,
                     checked: list[tuple[Any, dict[str, Any]]], key: str) -> int:
    """Compare sampled output rows against the source, field by field."""
    entry = spec.entry(role, symbol)
    source = pq.read_table(entry.path)
    wanted = pa.array([item[0] for item in checked], type=source.schema.field(key).type)
    subset = source.filter(pc.and_(pc.equal(source.column("symbol"), symbol),
                                   pc.is_in(source.column(key), value_set=wanted)))
    lookup: dict[Any, dict[str, Any]] = {row[key]: row for row in subset.to_pylist()}
    for key_value, row in checked:
        origin = lookup.get(key_value)
        if origin is None or any(origin[name] != value for name, value in row.items()):
            raise SnapshotError("field_equality", "a sampled row differs from its source",
                                role=role, symbol=symbol)
    return len(checked)


def _compare_silver(spec: SnapshotSpec, role: str, symbol: str,
                    checked: list[tuple[Any, dict[str, Any]]]) -> int:
    result = _silver_payload(spec.entry("silver_labels", symbol).path)
    zone = ZoneInfo(result["meta"]["exchangeTimezoneName"])
    if role == "ca":
        origin = {int(event["date"]): {"amount": event["amount"]}
                  for event in ((result.get("events") or {}).get("dividends") or {}).values()}
        fields = ("amount",)
        derived = "ex_date_partition_only"
    else:
        quote = result["indicators"]["quote"][0]
        adjclose = (result["indicators"].get("adjclose") or [{}])[0].get("adjclose")
        origin = {
            epoch: {name: quote[name][index] for name in ("open", "high", "low", "close", "volume")}
            | {"adjclose": adjclose[index] if adjclose else None}
            for index, epoch in enumerate(result["timestamp"])
        }
        fields = ("open", "high", "low", "close", "volume", "adjclose")
        derived = "trade_date"
    for epoch, row in checked:
        source_row = origin.get(epoch)
        if source_row is None:
            raise SnapshotError("field_equality", "a sampled row has no source event",
                                role=role, symbol=symbol)
        for name in fields:
            value, expected = row[name], source_row[name]
            if value != expected and not (value is None and expected is None):
                raise SnapshotError("field_equality", "a sampled value differs from the response",
                                    role=role, symbol=symbol, field=name)
        if row[derived] != datetime.fromtimestamp(epoch, zone).date():
            raise SnapshotError("field_equality", "the partition date does not follow from the epoch",
                                role=role, symbol=symbol)
    return len(checked)


def _compare_setsmart(spec: SnapshotSpec, role: str, symbol: str,
                      checked: list[tuple[Any, dict[str, Any]]]) -> int:
    """Compare sampled EOD rows against the raw response, field by field."""
    entry = spec.entry(role, symbol)
    origin = {record["date"]: record
              for record in json.loads(entry.path.read_text(encoding="utf-8"))
              if record.get("symbol") == symbol}
    copied = {"trade_date", "source", "raw_file", "raw_sha256"}
    for day, row in checked:
        source_row = origin.get(day)
        if source_row is None:
            raise SnapshotError("field_equality", "a sampled row has no source record",
                                role=role, symbol=symbol)
        for name, value in row.items():
            if name in copied:
                continue
            if value != source_row.get(name):
                raise SnapshotError("field_equality", "a sampled value differs from the response",
                                    role=role, symbol=symbol, field=name)
        if row["trade_date"] != date.fromisoformat(day):
            raise SnapshotError("field_equality", "the partition date does not follow from the record",
                                role=role, symbol=symbol)
    return len(checked)


def verify(spec: SnapshotSpec, snapshot: Path | None = None) -> dict[str, Any]:
    """Run every gate and write ``READY.json`` or ``FAILED.json``."""
    target = Path(snapshot) if snapshot is not None else spec.target
    if (target / FAILED).exists():
        raise SnapshotError("verify", "snapshot is already marked FAILED", path=target)
    if not (target / WRITING).exists():
        raise SnapshotError("verify", "snapshot was not opened by this builder", path=target)
    try:
        report = json.loads((target / "build_report.json").read_text(encoding="utf-8"))
        digests = {unit["unit"]: unit["sha256"] for unit in report["units"]}
        units = _units(target)
        if sorted(digests) != sorted(unit.as_posix() for unit in units):
            raise SnapshotError("verify", "the unit set differs from the build report")

        rows = 0
        samples: dict[tuple[str, str, str | None], list[tuple[Any, dict[str, Any]]]] = {}
        for relative in units:
            checked = _check_unit(spec, target, relative, digests)
            table = checked.pop("table")
            rows += checked["rows"]
            role, symbol = checked["role"], checked["symbol"]
            key = {"intraday": "timestamp", "gold_labels": "trade_date",
                   "silver_labels": "ts_epoch", "ca": "ex_date_epoch",
                   "setsmart_eod": "date"}[role]
            payload = table.to_pylist()
            samples.setdefault((role, symbol, checked["variant"]), []).extend(
                (payload[index][key], payload[index]) for index in
                _sample(table.num_rows, spec.sample_rows_per_unit))

        compared = 0
        for (role, symbol, variant), checked in samples.items():
            if role in ("silver_labels", "ca"):
                compared += _compare_silver(spec, role, symbol, checked)
            elif role == "setsmart_eod":
                manifest_role = "setsmart_eod_adjusted" if variant == "Y" else "setsmart_eod_raw"
                compared += _compare_setsmart(spec, manifest_role, symbol, checked)
            else:
                key = "timestamp" if role == "intraday" else "trade_date"
                compared += _compare_parquet(spec, role, symbol, checked, key)

        evidence = {
            "snapshot_id": spec.snapshot_id,
            "status": "READY",
            "scope": "S1_CALIBRATION",
            "note": "READY is a precondition for the audit, not an M1 pass (protocol §3.8).",
            "bounds": report["bounds"],
            "cutoff": report["cutoff"],
            "protocol_revision": spec.protocol_revision,
            "config_sha256": spec.config_sha256,
            "manifest_sha256": spec.manifest_sha256,
            "inputs": report["inputs"],
            "runtime": {"python": platform.python_version(), "pyarrow": pa.__version__,
                        "platform": platform.platform()},
            "units": len(units),
            "row_count": rows,
            "out_of_bounds_rows": 0,
            "field_equality": {"verdict": "PASS", "rows_checked": compared},
            "path_provable_bounds": True,
            "unit_digests": digests,
            "verified_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        (target / READY).write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
        return evidence
    except SnapshotError as error:
        write_failed(target, error)
        raise
    except Exception as error:
        write_failed(target, SnapshotError("verify", "unexpected failure", detail=type(error).__name__))
        raise
