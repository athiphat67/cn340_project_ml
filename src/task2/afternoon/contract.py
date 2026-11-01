"""Configuration and explicit data-admission gates for the afternoon task."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from pathlib import Path

import pandas as pd
import yaml


class ContractError(ValueError):
    """An input cannot be used without changing or violating the contract."""


@dataclass(frozen=True)
class Contract:
    """A scoped contract; the repository's historical shared split is unchanged."""

    settings: dict
    root: Path

    def __post_init__(self) -> None:
        s = self.settings
        if s["timezone"] != "Asia/Bangkok":
            raise ContractError("The agreed prediction timezone is Asia/Bangkok")
        if set(s["symbols"]) != {"ADVANC", "KBANK"} or len(s["symbols"]) != 2:
            raise ContractError("Expected exactly ADVANC and KBANK")
        deadline = time.fromisoformat(s["prediction_deadline_exclusive"])
        if deadline > time(13):
            raise ContractError("Prediction deadline cannot be later than 13:00")
        if not self.clock("morning_start") < self.clock("morning_end") < deadline:
            raise ContractError("Morning feature window must precede the deadline")
        if not self.date("audit_start") <= self.date("development_start") < self.date("protected_start"):
            raise ContractError("Invalid audit/development/protected boundaries")
        if s["minimum_morning_bars"] < 1:
            raise ContractError("minimum_morning_bars must be positive")
        if any(k < 1 for k in s["daily_return_lags"]):
            raise ContractError("Daily return lags must be positive")

    def clock(self, name: str) -> time:
        return time.fromisoformat(self.settings[name])

    def date(self, name: str) -> pd.Timestamp:
        return pd.Timestamp(self.settings[name]).normalize()

    def input_path(self, name: str) -> Path | None:
        value = self.settings["inputs"].get(name)
        return None if value is None else self.root / value

    def opening_window(self, day: pd.Timestamp) -> tuple[time, time]:
        """Return random-start and nominal-open clocks, not an assumed price."""
        prefix = "old" if pd.Timestamp(day) < self.date("session_change_date") else "new"
        return self.clock(f"{prefix}_afternoon_random_start"), self.clock(f"{prefix}_afternoon_nominal_open")

    def blockers(self, *, official_labels_admitted: bool = False) -> list[str]:
        blockers = []
        if not official_labels_admitted:
            blockers.append("VERIFIED_ACTUAL_AFTERNOON_OPEN_LABELS_MISSING")
        for key in ("timezone_independently_verified", "bar_timestamps_independently_verified",
                    "trade_price_semantics_independently_verified"):
            if not self.settings["provenance"].get(key, False):
                blockers.append("UNVERIFIED_" + key.removesuffix("_independently_verified").upper())
        if not self.settings["provenance"].get("evidence"):
            blockers.append("INTRADAY_PROVENANCE_EVIDENCE_MISSING")
        if not self.settings["evaluation"].get("protocol_registered", False):
            blockers.append("EVALUATION_PROTOCOL_NOT_REGISTERED")
        elif not self.settings["evaluation"].get("windows"):
            blockers.append("REGISTERED_EVALUATION_WINDOWS_MISSING")
        return blockers

    def require_ready(self, *, official_labels_admitted: bool = False) -> None:
        """Reject training/live promotion while evidence is missing."""
        blockers = self.blockers(official_labels_admitted=official_labels_admitted)
        if blockers:
            raise ContractError("Training/live prediction blocked: " + "; ".join(blockers))


def load_contract(path: str | Path) -> Contract:
    path = Path(path).resolve()
    with path.open(encoding="utf-8") as handle:
        settings = yaml.safe_load(handle)
    root = (path.parent / settings["project_root"]).resolve()
    return Contract(settings, root)
