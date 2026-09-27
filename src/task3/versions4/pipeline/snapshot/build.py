"""Copy the S1 window into read units whose bounds are provable from the path.

Field values are copied verbatim (protocol §3.8 rule 8): no price or timezone
normalisation, no imputation, no de-duplication, no filled bars. Splitting rows
into ``trade_date`` and ``cutoff_partition`` directories is storage only and
certifies no time semantics; Q03 still has to confirm them (rule 6).
"""

from __future__ import annotations

import json
import platform
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .spec import SnapshotError, SnapshotSpec, sha256_file

WRITING = "WRITING"
READY = "READY.json"
FAILED = "FAILED.json"

SILVER_SCHEMA = pa.schema(
    [
        ("symbol", pa.string()),
        ("ts_epoch", pa.int64()),
        ("trade_date", pa.date32()),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("volume", pa.int64()),
        ("adjclose", pa.float64()),
        ("source", pa.string()),
        ("raw_file", pa.string()),
        ("raw_sha256", pa.string()),
        ("partition_timezone", pa.string()),
    ]
)

#: SETSMART EOD carries every numeric as a JSON float and the date as "YYYY-MM-DD".
SETSMART_SCHEMA = pa.schema(
    [("symbol", pa.string()), ("date", pa.string()), ("trade_date", pa.date32()),
     ("adjustedPriceFlag", pa.string()), ("securityType", pa.string())]
    + [(name, pa.float64()) for name in
       ("open", "high", "low", "close", "average", "prior", "bvps", "dividendYield",
        "marketCap", "pbv", "pe", "aomValue", "aomVolume", "totalValue", "totalVolume",
        "trValue", "trVolume", "volumeTurnover")]
    + [("source", pa.string()), ("raw_file", pa.string()), ("raw_sha256", pa.string())]
)

CA_SCHEMA = pa.schema(
    [
        ("symbol", pa.string()),
        ("ex_date_epoch", pa.int64()),
        ("ex_date_partition_only", pa.date32()),
        ("amount", pa.float64()),
        ("source", pa.string()),
        ("raw_file", pa.string()),
        ("raw_sha256", pa.string()),
        ("partition_timezone", pa.string()),
    ]
)


def unit_dir(role: str, symbol: str, *, source: str | None = None,
             trade_date: date | None = None, partition: str | None = None) -> Path:
    """Return the read-unit directory: every bound is readable from the path."""
    if role == "intraday":
        return Path(f"intraday/source={source}/symbol={symbol}"
                    f"/trade_date={trade_date.isoformat()}/cutoff_partition={partition}")
    if role == "ca":
        return Path(f"ca/symbol={symbol}")
    if role in ("setsmart_eod_raw", "setsmart_eod_adjusted"):
        return Path(f"ca_setsmart/symbol={symbol}/adjusted={'Y' if 'adjusted' in role else 'N'}")
    folder = {"gold_labels": "labels_gold", "silver_labels": "labels_silver"}[role]
    return Path(f"{folder}/symbol={symbol}/trade_date={trade_date.isoformat()}")


def parse_unit_dir(relative: Path) -> dict[str, Any]:
    """Inverse of :func:`unit_dir`, used by verification and by the audit reader."""
    parts = relative.parts
    fields: dict[str, Any] = {"role": {"intraday": "intraday", "labels_gold": "gold_labels",
                                       "labels_silver": "silver_labels", "ca": "ca",
                                       "ca_setsmart": "setsmart_eod"}[parts[0]]}
    for segment in parts[1:]:
        key, _, value = segment.partition("=")
        fields[key] = date.fromisoformat(value) if key == "trade_date" else value
    return fields


def _seconds_of_day(column: pa.ChunkedArray) -> list[int]:
    hours, minutes, seconds = pc.hour(column), pc.minute(column), pc.second(column)
    return [h * 3600 + m * 60 + s for h, m, s in
            zip(hours.to_pylist(), minutes.to_pylist(), seconds.to_pylist())]


def _int_column(values: Iterable[Any], field: str) -> pa.Array:
    cleaned: list[int | None] = []
    for value in values:
        if value is None:
            cleaned.append(None)
        elif isinstance(value, bool) or not float(value).is_integer():
            raise SnapshotError("silver", "an integer field holds a non-integral value", field=field)
        else:
            cleaned.append(int(value))
    return pa.array(cleaned, type=pa.int64())


def read_unit(path: Path) -> pa.Table:
    """Read one unit file directly: dataset discovery would read the ``key=value``
    directories as extra partition columns and clash with the copied fields."""
    return pq.ParquetFile(path).read()


def _write_unit(target: Path, relative: Path, table: pa.Table) -> dict[str, Any]:
    directory = target / relative
    directory.mkdir(parents=True, exist_ok=False)
    path = directory / "part.parquet"
    pq.write_table(table, path)
    return {"unit": relative.as_posix(), "rows": table.num_rows,
            "sha256": sha256_file(path), "row_groups": pq.ParquetFile(path).num_row_groups}


def _bounded(spec: SnapshotSpec, table: pa.Table, symbol: str) -> pa.Table:
    mask = pc.and_(
        pc.equal(table.column("symbol"), symbol),
        pc.and_(
            pc.greater_equal(table.column("trade_date"), spec.start),
            pc.less_equal(table.column("trade_date"), spec.end),
        ),
    )
    return table.filter(mask)


def _build_intraday(spec: SnapshotSpec, symbol: str, target: Path) -> list[dict[str, Any]]:
    entry = spec.entry("intraday", symbol)
    table = _bounded(spec, pq.read_table(entry.path), symbol)
    dates = table.column("trade_date").to_pylist()
    sources = table.column("source").to_pylist()
    at_or_before, after = spec.partitions
    groups: dict[tuple[str, date, str], list[int]] = {}
    for index, seconds in enumerate(_seconds_of_day(table.column(spec.cutoff_field))):
        partition = at_or_before if seconds <= spec.cutoff_seconds else after
        groups.setdefault((sources[index], dates[index], partition), []).append(index)
    return [
        _write_unit(target, unit_dir("intraday", symbol, source=source, trade_date=day, partition=partition),
                    table.take(rows))
        for (source, day, partition), rows in sorted(groups.items(), key=lambda item: str(item[0]))
    ]


def _build_gold(spec: SnapshotSpec, symbol: str, target: Path) -> list[dict[str, Any]]:
    entry = spec.entry("gold_labels", symbol)
    table = _bounded(spec, pq.read_table(entry.path), symbol)
    if entry.allowed_source is not None:
        wrong = pc.sum(pc.cast(pc.not_equal(table.column("source"), entry.allowed_source), pa.int64())).as_py()
        if wrong:
            raise SnapshotError("gold", "rows carry a source outside the allowlist",
                                symbol=symbol, rows=wrong)
    groups: dict[date, list[int]] = {}
    for index, day in enumerate(table.column("trade_date").to_pylist()):
        groups.setdefault(day, []).append(index)
    return [
        _write_unit(target, unit_dir("gold_labels", symbol, trade_date=day), table.take(rows))
        for day, rows in sorted(groups.items())
    ]


def _silver_payload(entry_path: Path) -> dict[str, Any]:
    payload = json.loads(entry_path.read_text(encoding="utf-8"))
    try:
        result = payload["chart"]["result"][0]
        result["meta"]["exchangeTimezoneName"], result["timestamp"], result["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError) as exc:
        raise SnapshotError("silver", "the response does not have the pinned chart layout",
                            path=entry_path) from exc
    return result


def _build_silver(spec: SnapshotSpec, symbol: str, target: Path) -> list[dict[str, Any]]:
    entry = spec.entry("silver_labels", symbol)
    result = _silver_payload(entry.path)
    zone = ZoneInfo(result["meta"]["exchangeTimezoneName"])
    quote = result["indicators"]["quote"][0]
    adjclose = (result["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    epochs = result["timestamp"]
    keep = [index for index, epoch in enumerate(epochs)
            if spec.in_bounds(datetime.fromtimestamp(epoch, zone).date())]

    def column(name: str) -> list[Any]:
        values = quote.get(name)
        if values is None:
            raise SnapshotError("silver", "a pinned quote field is absent", field=name)
        return [values[index] for index in keep]

    days = [datetime.fromtimestamp(epochs[index], zone).date() for index in keep]
    table = pa.table(
        {
            "symbol": pa.array([symbol] * len(keep), pa.string()),
            "ts_epoch": pa.array([epochs[index] for index in keep], pa.int64()),
            "trade_date": pa.array(days, pa.date32()),
            "open": pa.array(column("open"), pa.float64()),
            "high": pa.array(column("high"), pa.float64()),
            "low": pa.array(column("low"), pa.float64()),
            "close": pa.array(column("close"), pa.float64()),
            "volume": _int_column(column("volume"), "volume"),
            "adjclose": pa.array([adjclose[index] for index in keep] if adjclose else [None] * len(keep),
                                 pa.float64()),
            "source": pa.array([entry.allowed_source] * len(keep), pa.string()),
            "raw_file": pa.array([entry.path.as_posix()] * len(keep), pa.string()),
            "raw_sha256": pa.array([entry.sha256] * len(keep), pa.string()),
            "partition_timezone": pa.array([str(zone)] * len(keep), pa.string()),
        },
        schema=SILVER_SCHEMA,
    )
    groups: dict[date, list[int]] = {}
    for index, day in enumerate(days):
        groups.setdefault(day, []).append(index)
    units = [
        _write_unit(target, unit_dir("silver_labels", symbol, trade_date=day), table.take(rows))
        for day, rows in sorted(groups.items())
    ]
    units.append(_build_ca(spec, symbol, entry, result, zone, target))
    return units


def _build_ca(spec: SnapshotSpec, symbol: str, entry: Any, result: dict[str, Any],
              zone: ZoneInfo, target: Path) -> dict[str, Any]:
    """Emit the corporate-action ledger from the file already open (§2.3).

    The raw epoch is kept so Q10 can settle the timezone later, and the amount
    is copied: no ratio, no adjustment factor and no ``delta`` is derived here.
    """
    events = (result.get("events") or {}).get("dividends") or {}
    rows = sorted(
        (int(event["date"]), event["amount"])
        for event in events.values()
        if spec.in_bounds(datetime.fromtimestamp(int(event["date"]), zone).date())
    )
    table = pa.table(
        {
            "symbol": pa.array([symbol] * len(rows), pa.string()),
            "ex_date_epoch": pa.array([epoch for epoch, _ in rows], pa.int64()),
            "ex_date_partition_only": pa.array(
                [datetime.fromtimestamp(epoch, zone).date() for epoch, _ in rows], pa.date32()),
            "amount": pa.array([amount for _, amount in rows], pa.float64()),
            "source": pa.array([entry.allowed_source] * len(rows), pa.string()),
            "raw_file": pa.array([entry.path.as_posix()] * len(rows), pa.string()),
            "raw_sha256": pa.array([entry.sha256] * len(rows), pa.string()),
            "partition_timezone": pa.array([str(zone)] * len(rows), pa.string()),
        },
        schema=CA_SCHEMA,
    )
    return _write_unit(target, unit_dir("ca", symbol), table)


def _build_setsmart(spec: SnapshotSpec, symbol: str, target: Path, role: str) -> list[dict[str, Any]]:
    """Copy one SETSMART EOD series so Q10 can cross-check and spot non-cash actions.

    S25 step 4 needs both the unadjusted and the adjusted series (``eod_N`` and
    ``eod_Y``); ``prior`` and ``dividendYield`` for the cash cross-check live
    here too, not in the Gold master.
    """
    entry = spec.entry(role, symbol)
    records = json.loads(entry.path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise SnapshotError("setsmart", "the EOD response is not a record list", path=entry.path)
    rows = []
    for record in records:
        try:
            day = date.fromisoformat(record["date"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SnapshotError("setsmart", "a record has no ISO date", path=entry.path) from exc
        if not spec.in_bounds(day) or record.get("symbol") != symbol:
            continue
        rows.append(record | {"trade_date": day, "source": entry.allowed_source,
                              "raw_file": entry.path.as_posix(), "raw_sha256": entry.sha256})
    table = pa.table({field.name: pa.array([row.get(field.name) for row in rows], field.type)
                      for field in SETSMART_SCHEMA}, schema=SETSMART_SCHEMA)
    flags = set(table.column("adjustedPriceFlag").to_pylist())
    expected = {"Y"} if role.endswith("adjusted") else {"N"}
    if flags - expected:
        raise SnapshotError("setsmart", "the series carries an unexpected adjustedPriceFlag",
                            role=role, symbol=symbol)
    return [_write_unit(target, unit_dir(role, symbol), table)]


_BUILDERS = {
    "intraday": _build_intraday,
    "gold_labels": _build_gold,
    "silver_labels": _build_silver,
    "setsmart_eod_raw": lambda spec, symbol, target: _build_setsmart(spec, symbol, target,
                                                                     "setsmart_eod_raw"),
    "setsmart_eod_adjusted": lambda spec, symbol, target: _build_setsmart(spec, symbol, target,
                                                                          "setsmart_eod_adjusted"),
}


def write_failed(target: Path, error: SnapshotError) -> None:
    (target / FAILED).write_text(json.dumps(error.to_record(), indent=2, sort_keys=True), encoding="utf-8")


def build(spec: SnapshotSpec) -> Path:
    """Materialise the snapshot and leave it in the ``WRITING`` state for verification."""
    target = spec.target
    if target.exists():
        raise SnapshotError("target", "snapshot directory already exists; never resume or overwrite",
                            path=target)
    target.mkdir(parents=True)
    (target / WRITING).write_text(
        datetime.now(timezone.utc).isoformat(timespec="seconds"), encoding="utf-8")
    try:
        units: list[dict[str, Any]] = []
        for role, symbols in spec.streams.items():
            for symbol in symbols:
                units.extend(_BUILDERS[role](spec, symbol, target))
        report = {
            "snapshot_id": spec.snapshot_id,
            "protocol_revision": spec.protocol_revision,
            "scope": "S1_CALIBRATION",
            "bounds": {"start": spec.start.isoformat(), "end": spec.end.isoformat(), "inclusive": True},
            "cutoff": {"field": spec.cutoff_field, "seconds_of_day": spec.cutoff_seconds,
                       "boundary": "AT_OR_BEFORE", "partitions": list(spec.partitions)},
            "config_sha256": spec.config_sha256,
            "config_path": spec.config_path.as_posix(),
            "manifest_sha256": spec.manifest_sha256,
            "manifest_path": spec.manifest_path.as_posix(),
            "inputs": [{"role": item.role, "path": item.path.as_posix(), "sha256": item.sha256}
                       for item in spec.inputs],
            "runtime": {"python": platform.python_version(), "pyarrow": pa.__version__},
            "units": units,
            "row_count": sum(unit["rows"] for unit in units),
        }
        (target / "build_report.json").write_text(
            json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    except SnapshotError as error:
        write_failed(target, error)
        raise
    except Exception as error:  # fail closed: an unexpected stop still marks the snapshot
        write_failed(target, SnapshotError("build", "unexpected failure", detail=type(error).__name__))
        raise
    return target
