"""M3 exploration config (EDA_SCOPE.md §1).

Separate from the M2 loader on purpose. M2 reads the whole development window
because it scores folds; M3 must not, so ``in_bounds`` stops at the training
prefix and the fold spans are read only to prove the bound sits before them.
A single loader with a switch would make that boundary an argument.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Any

import yaml

from ..audit.config import SessionSchedule
from ..snapshot.spec import SnapshotError, sha256_file

REQUIRED_KEYS = (
    "protocol_revision", "scope", "snapshot", "manifest_path",
    "snapshot_start", "snapshot_end", "read_start", "read_end",
    "bounds_inclusive", "timezone", "cutoff", "session_schedule", "intraday_symbols",
    "label_symbols", "accepted_values", "frozen_values", "peer_candidates",
    "snap_tolerances", "output_root",
)


@dataclass(frozen=True)
class M3Config:
    protocol_revision: str
    scope: str
    snapshot: Path
    manifest_path: Path
    snapshot_start: date
    snapshot_end: date
    read_start: date
    read_end: date
    timezone: str
    cutoff: time
    session_schedule: SessionSchedule
    intraday_symbols: tuple[str, ...]
    label_symbols: tuple[str, ...]
    peer_candidates: tuple[str, ...]
    snap_tolerances: tuple[int, ...]
    frozen: dict[str, Any]
    output_root: Path
    config_sha256: str

    # ``plan_read`` duck-types on these three names. It treats a day outside
    # ``in_bounds`` as a path whose bounds could not be proved and refuses the
    # whole plan, so the planner is given the snapshot's own span and the
    # training-prefix gate is applied to the unit list before anything decodes
    # (``eda.prefix_units``). The boundary still sits before the decode, which
    # is where §4.4 puts it.
    @property
    def dev_start(self) -> date:
        return self.snapshot_start

    @property
    def dev_end(self) -> date:
        return self.snapshot_end

    def in_bounds(self, value: date) -> bool:
        return self.snapshot_start <= value <= self.snapshot_end

    def in_prefix(self, value: date) -> bool:
        """The M3 read gate: the training prefix, which ends before fold F1."""
        return self.read_start <= value <= self.read_end

    @property
    def cutoff_minute(self) -> int:
        return self.cutoff.hour * 60 + self.cutoff.minute

    @property
    def reference_floor(self) -> float:
        """The single ratio the M2 reference run used, for side-by-side reading."""
        return float(self.frozen["D06_features"]["min_coverage_ratio"]["value"])

    @property
    def coverage_thresholds(self) -> dict[str, float]:
        entry = self.frozen["D06_features"]["min_coverage_by_window"]
        return {name: float(value) for name, value in entry["values"].items()}


def load_config(path: Path) -> M3Config:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = sorted(set(REQUIRED_KEYS) - set(raw))
    if missing:
        raise SnapshotError("config", "required keys are absent", keys=missing)
    if raw["bounds_inclusive"] is not True:
        raise SnapshotError("config", "only inclusive bounds are specified by §4.1")

    read_end = date.fromisoformat(str(raw["read_end"]))
    frozen = json.loads(Path(raw["frozen_values"]).read_text(encoding="utf-8"))
    first_fold = min(date.fromisoformat(span[0])
                     for span in frozen["D03_split_details"]["folds"].values())
    if read_end >= first_fold:
        raise SnapshotError("config", "the M3 read bound reaches a validation fold",
                            read_end=read_end, first_fold=first_fold)

    return M3Config(
        protocol_revision=str(raw["protocol_revision"]),
        scope=str(raw["scope"]),
        snapshot=Path(raw["snapshot"]),
        manifest_path=Path(raw["manifest_path"]),
        snapshot_start=date.fromisoformat(str(raw["snapshot_start"])),
        snapshot_end=date.fromisoformat(str(raw["snapshot_end"])),
        read_start=date.fromisoformat(str(raw["read_start"])),
        read_end=read_end,
        timezone=str(raw["timezone"]),
        cutoff=time.fromisoformat(str(raw["cutoff"])),
        session_schedule=SessionSchedule.from_config(raw["session_schedule"]),
        intraday_symbols=tuple(raw["intraday_symbols"]),
        label_symbols=tuple(raw["label_symbols"]),
        peer_candidates=tuple(raw["peer_candidates"]),
        snap_tolerances=tuple(int(value) for value in raw["snap_tolerances"]),
        frozen=frozen,
        output_root=Path(raw["output_root"]),
        config_sha256=sha256_file(path),
    )
