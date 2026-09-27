"""Validate everything the snapshot depends on before a single row is decoded.

Rules enforced here come from protocol §3.8 (S20): exact manifest with
checksums (3), S1 bounds only (1, 4), a proven Silver ``path -> sha256``
binding (7) and an exclusive, never-resumed output directory (9).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Any

import yaml

_CHUNK = 1 << 20

#: Roles that carry a per-bar cutoff partition (protocol §3.8 rule 5).
PARTITIONED_ROLES = ("intraday",)


class SnapshotError(Exception):
    """A deliberate stop. ``stage`` and ``reason`` are what ``FAILED.json`` records.

    ``context`` may hold paths, counts and configured bounds only: never a data
    row, a price or a date read out of a file (IMPLEMENTATION.md M1-27).
    """

    def __init__(self, stage: str, reason: str, **context: Any) -> None:
        super().__init__(f"{stage}: {reason}")
        self.stage = stage
        self.reason = reason
        self.context = {key: _plain(value) for key, value in context.items()}

    def to_record(self) -> dict[str, Any]:
        return {"stage": self.stage, "reason": self.reason, "context": self.context}


def _plain(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def sha256_file(path: Path) -> str:
    """Hash the bytes of a file without decoding its payload."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class InputEntry:
    role: str
    path: Path
    symbols: tuple[str, ...]
    sha256: str
    allowed_source: str | None
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SnapshotSpec:
    snapshot_id: str
    protocol_revision: str
    start: date
    end: date
    cutoff_field: str
    cutoff_seconds: int
    partitions: tuple[str, str]
    streams: dict[str, tuple[str, ...]]
    ca_from_role: str
    output_root: Path
    registry: dict[str, Any]
    sample_rows_per_unit: int
    inputs: tuple[InputEntry, ...]
    config_path: Path
    manifest_path: Path
    config_sha256: str
    manifest_sha256: str

    @property
    def target(self) -> Path:
        return self.output_root / self.snapshot_id

    def entry(self, role: str, symbol: str) -> InputEntry:
        for item in self.inputs:
            if item.role == role and symbol in item.symbols:
                return item
        raise SnapshotError("spec", "no manifest entry for this stream", role=role, symbol=symbol)

    def in_bounds(self, value: date) -> bool:
        return self.start <= value <= self.end


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SnapshotError("load", "file is missing", path=path) from exc
    except json.JSONDecodeError as exc:
        raise SnapshotError("load", "file is not valid JSON", path=path) from exc


def _as_date(value: Any, field: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise SnapshotError("config", "date is not ISO-8601", field=field) from exc


def _seconds_of_day(text: str) -> int:
    parsed = time.fromisoformat(text)
    return parsed.hour * 3600 + parsed.minute * 60 + parsed.second


def resolve_silver_binding(entry: InputEntry, lineage: dict[str, Any]) -> str:
    """Bind a Silver file to a recorded digest without using list order.

    Protocol §3.8 rule 7. The lineage record keeps ``raw_files`` and
    ``raw_sha256`` as parallel lists whose order does not pair up, so the only
    admissible evidence is: recompute the digest of the file at this exact
    path, require membership in this symbol's own list, and require that no
    other symbol claims the same digest.
    """
    digest = sha256_file(entry.path)
    if digest != entry.sha256:
        raise SnapshotError("silver_binding", "recomputed digest differs from the manifest", path=entry.path)
    symbol = entry.symbols[0]
    record = lineage.get(symbol)
    if not isinstance(record, dict) or "raw_sha256" not in record:
        raise SnapshotError("silver_binding", "lineage has no record for this symbol", symbol=symbol)
    if digest not in record["raw_sha256"]:
        raise SnapshotError("silver_binding", "digest is absent from the symbol's lineage", symbol=symbol)
    claimed_elsewhere = {
        other
        for name, other_record in lineage.items()
        if name != symbol
        for other in other_record.get("raw_sha256", [])
    }
    if digest in claimed_elsewhere:
        raise SnapshotError("silver_binding", "digest is claimed by more than one symbol", symbol=symbol)
    return digest


def validate(
    config_path: Path,
    manifest_path: Path,
    *,
    output_root: Path | None = None,
    require_absent_target: bool = True,
) -> SnapshotSpec:
    """Return the validated spec, or raise the first failure."""
    config_path, manifest_path = Path(config_path), Path(manifest_path)
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SnapshotError("load", "config is missing", path=config_path) from exc
    manifest = _read_json(manifest_path)

    if manifest.get("status") != "APPROVED":
        raise SnapshotError(
            "manifest",
            "manifest is not approved for execution",
            status=manifest.get("status"),
        )
    if manifest.get("protocol_revision") != config.get("protocol_revision"):
        raise SnapshotError(
            "manifest",
            "manifest and config pin different protocol revisions",
            config=config.get("protocol_revision"),
            manifest=manifest.get("protocol_revision"),
        )
    if manifest.get("row_read_authorized") is not True:
        raise SnapshotError("manifest", "row reads are not authorised by the manifest")

    bounds = config["bounds"]
    start, end = _as_date(bounds["start"], "bounds.start"), _as_date(bounds["end"], "bounds.end")
    if bounds.get("inclusive") is not True:
        raise SnapshotError("config", "only inclusive bounds are specified by S20 rule 1")
    if start > end:
        raise SnapshotError("config", "bounds start after they end")
    manifest_start = _as_date(manifest["audit_train_start"], "audit_train_start")
    manifest_end = _as_date(manifest["audit_train_end"], "audit_train_end")
    if (manifest_start, manifest_end) != (start, end):
        raise SnapshotError("manifest", "manifest bounds differ from the config bounds")

    configured_root = Path(config["output_root"])
    if output_root is not None and Path(output_root) != configured_root:
        raise SnapshotError(
            "config",
            "--output-root differs from the configured output_root",
            configured=configured_root,
            given=Path(output_root),
        )

    cutoff = config["cutoff"]
    if cutoff.get("boundary") != "AT_OR_BEFORE":
        raise SnapshotError("config", "the cutoff bar itself belongs to AT_OR_BEFORE (protocol §2.3)")
    partitions = tuple(cutoff["partitions"])
    if len(partitions) != 2:
        raise SnapshotError("config", "exactly two cutoff partitions are specified by S20 rule 5")

    lineage_path = Path(manifest["lineage"]["path"])
    if sha256_file(lineage_path) != manifest["lineage"]["sha256"]:
        raise SnapshotError("lineage", "lineage file does not match its recorded digest", path=lineage_path)
    lineage = _read_json(lineage_path)

    entries: list[InputEntry] = []
    for raw in manifest["inputs"]:
        entry = InputEntry(
            role=raw["role"],
            path=Path(raw["path"]),
            symbols=tuple(raw["symbols"]),
            sha256=raw["sha256"],
            allowed_source=raw.get("allowed_source"),
            fields=tuple((field["name"], field["type"]) for field in raw.get("schema") or ()),
        )
        if not entry.path.exists():
            raise SnapshotError("input", "input file is missing", path=entry.path)
        if entry.role == "silver_labels":
            resolve_silver_binding(entry, lineage)
        elif sha256_file(entry.path) != entry.sha256:
            raise SnapshotError("input", "file does not match its recorded digest", path=entry.path)
        entries.append(entry)

    streams = {role: tuple(symbols) for role, symbols in config["streams"].items()}
    spec = SnapshotSpec(
        snapshot_id=str(config["snapshot_id"]),
        protocol_revision=str(config["protocol_revision"]),
        start=start,
        end=end,
        cutoff_field=str(cutoff["field"]),
        cutoff_seconds=_seconds_of_day(str(cutoff["time"])),
        partitions=partitions,
        streams=streams,
        ca_from_role=str(config["ca_from_role"]),
        output_root=configured_root,
        registry=_read_json(Path(config["registry"])),
        sample_rows_per_unit=int(config.get("verify", {}).get("sample_rows_per_unit", 4)),
        inputs=tuple(entries),
        config_path=config_path,
        manifest_path=manifest_path,
        config_sha256=sha256_file(config_path),
        manifest_sha256=sha256_file(manifest_path),
    )
    for role, symbols in streams.items():
        for symbol in symbols:
            spec.entry(role, symbol)
    if require_absent_target and spec.target.exists():
        raise SnapshotError(
            "target",
            "snapshot directory already exists; snapshots are never resumed or overwritten",
            path=spec.target,
        )
    return spec
