"""M2 configuration (protocol §4.4, §5, §8; IMPLEMENTATION.md §11).

Two files feed a run and they have different jobs. The YAML wires the run:
which snapshot, which symbols, which folds, where the output goes. The frozen
registry (``m2_frozen_values.json``) holds the numbers D04/D06/D07/D08 left
open, and the M1 registry holds the thresholds M1 measured. Neither set of
values may be written into the YAML: a threshold that can be edited next to the
run it governs is not a threshold.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Any

import yaml

from ..audit.config import AcceptedValues, SessionSchedule
from ..snapshot.spec import SnapshotError, sha256_file

#: Values that belong to a registry, never to the run config (§5).
FORBIDDEN_KEYS = (
    "staleness_threshold", "label_lag", "min_coverage", "min_coverage_ratio",
    "alpha", "seeds", "block_length", "tie_break",
)

#: The scope whose read bound stops before fold F1 (EDA_SCOPE.md). It builds
#: features and scores nothing.
TRAINING_PREFIX = "S1_TRAINING_PREFIX"

REQUIRED_KEYS = (
    "protocol_revision", "scope", "snapshot", "manifest_path", "dev_start", "dev_end",
    "bounds_inclusive", "timezone", "cutoff", "session_schedule", "intraday_symbols",
    "label_symbols", "peer_sets", "accepted_values", "frozen_values", "arm", "label_source",
    "feature_sets", "specs", "output_root",
)


@dataclass(frozen=True)
class Folds:
    """Validation folds, inclusive on both ends (protocol §4.1)."""

    spans: tuple[tuple[str, date, date], ...]

    def fold_of(self, day: date) -> str | None:
        for name, start, end in self.spans:
            if start <= day <= end:
                return name
        return None

    @property
    def start(self) -> date:
        return min(start for _, start, _ in self.spans)

    @property
    def end(self) -> date:
        return max(end for _, _, end in self.spans)


@dataclass(frozen=True)
class M2Config:
    protocol_revision: str
    scope: str
    snapshot: Path
    manifest_path: Path
    dev_start: date
    dev_end: date
    read_end: date
    timezone: str
    cutoff: time
    session_schedule: SessionSchedule
    intraday_symbols: tuple[str, ...]
    label_symbols: tuple[str, ...]
    peer_sets: dict[str, tuple[str, ...]]
    accepted: AcceptedValues
    frozen: dict[str, Any]
    frozen_path: Path
    arm: str
    label_source: str
    feature_sets: tuple[str, ...]
    specs: tuple[str, ...]
    folds: Folds
    output_root: Path
    config_sha256: str

    # -- values that come from a registry, exposed read-only ------------------

    @property
    def cutoff_seconds(self) -> int:
        return self.cutoff.hour * 3600 + self.cutoff.minute * 60 + self.cutoff.second

    @property
    def cutoff_minute(self) -> int:
        return self.cutoff_seconds // 60

    @property
    def staleness_threshold_seconds(self) -> int:
        return _required(self.accepted.staleness_threshold_seconds, "staleness_threshold_seconds")

    @property
    def label_lag(self) -> int:
        return _required(self.accepted.label_lag, "label_lag")

    @property
    def min_coverage_ratio(self) -> float:
        return float(self.frozen["D06_features"]["min_coverage_ratio"]["value"])

    @property
    def coverage_rule(self) -> str:
        return str(self.frozen["D06_features"]["coverage_rule_in_force"])

    @property
    def coverage_thresholds(self) -> dict[str, float]:
        """Per-window floors, empty when the single reference ratio is in force.

        One number cannot serve windows that sample at different densities: a
        day-level count accepts any minute, a 10-tm grid needs specific ones.
        The calibrated rule keeps one estimator (p05 of the training prefix)
        and gives each window family its own floor.
        """
        entry = self.frozen["D06_features"].get("min_coverage_by_window", {})
        if self.coverage_rule != entry.get("rule_id"):
            return {}
        return {name: float(value) for name, value in entry["values"].items()}

    @property
    def warm_up_days(self) -> int:
        return int(self.frozen["D06_features"]["warm_up_trading_days"])

    @property
    def block_length(self) -> int:
        return int(self.frozen["D03_split_details"]["fit_block_length_trading_days"]["value"])

    @property
    def spec_params(self) -> dict[str, Any]:
        return self.frozen["D07_models"]["specs"]

    @property
    def evaluation(self) -> dict[str, Any]:
        return self.frozen["D08_evaluation"]

    def in_bounds(self, value: date) -> bool:
        """The read gate. Nothing outside S1 is decodable, S2 least of all."""
        return self.dev_start <= value <= self.dev_end

    def in_scope(self, value: date) -> bool:
        """The narrower gate a training-prefix run adds on top of ``in_bounds``.

        ``plan_read`` treats a day outside ``in_bounds`` as a path whose bounds
        could not be proved and refuses the whole plan, so the planner keeps the
        snapshot's own span and this cut is applied to the unit list before
        anything decodes — the same split M3 makes in ``eda.prefix_units``. For
        a scoring run ``read_end`` is ``dev_end`` and the two gates coincide.
        """
        return self.dev_start <= value <= self.read_end


def _required(value: Any, name: str) -> Any:
    if value is None:
        raise SnapshotError("config", "an M1 value M2 depends on is not APPROVED", value=name)
    return value


def _as_date(value: Any, field: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise SnapshotError("config", "date is not ISO-8601", field=field) from exc


def load_config(path: Path) -> M2Config:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SnapshotError("config", "M2 config is missing", path=path) from exc

    guessed = sorted(set(raw) & set(FORBIDDEN_KEYS))
    if guessed:
        raise SnapshotError("config", "a registry value was supplied as run config", keys=guessed)
    missing = sorted(set(REQUIRED_KEYS) - set(raw))
    if missing:
        raise SnapshotError("config", "required keys are absent", keys=missing)
    if raw["bounds_inclusive"] is not True:
        raise SnapshotError("config", "only inclusive bounds are specified by §4.1")

    dev_start = _as_date(raw["dev_start"], "dev_start")
    dev_end = _as_date(raw["dev_end"], "dev_end")
    read_end = _as_date(raw["read_end"], "read_end") if "read_end" in raw else dev_end
    if read_end > dev_end:
        raise SnapshotError("config", "read_end reaches past the readable window",
                            read_end=read_end, dev_end=dev_end)
    frozen_path = Path(raw["frozen_values"])
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    folds = Folds(tuple(
        (name, _as_date(span[0], name), _as_date(span[1], name))
        for name, span in frozen["D03_split_details"]["folds"].items()
    ))
    if folds.end > dev_end:
        raise SnapshotError("config", "a fold ends after the readable window", fold_end=folds.end)

    return M2Config(
        protocol_revision=str(raw["protocol_revision"]),
        scope=str(raw["scope"]),
        snapshot=Path(raw["snapshot"]),
        manifest_path=Path(raw["manifest_path"]),
        dev_start=dev_start,
        dev_end=dev_end,
        read_end=read_end,
        timezone=str(raw["timezone"]),
        cutoff=time.fromisoformat(str(raw["cutoff"])),
        session_schedule=SessionSchedule.from_config(raw["session_schedule"]),
        intraday_symbols=tuple(raw["intraday_symbols"]),
        label_symbols=tuple(raw["label_symbols"]),
        peer_sets={key: tuple(value) for key, value in raw["peer_sets"].items()},
        accepted=AcceptedValues.load(Path(raw["accepted_values"])),
        frozen=frozen,
        frozen_path=frozen_path,
        arm=str(raw["arm"]),
        label_source=str(raw["label_source"]),
        feature_sets=tuple(raw["feature_sets"]),
        specs=tuple(raw["specs"]),
        folds=folds,
        output_root=Path(raw["output_root"]),
        config_sha256=sha256_file(path),
    )
