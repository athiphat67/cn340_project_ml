"""Split / fold / feature registry: reader and split-registry builder.

Protocol 3.10 makes the split registry a **machine-readable artifact**: the
pipeline reads split membership from the file and never from a constant, and it
asserts the I1-I5 hashes recorded inside before every run.

Protocol 03b 6.12 puts the fold table in the **same file and the same hash** as
the split registry, so this module writes the ``policy`` / ``folds`` /
``fit_blocks`` keys as ``null`` with ``fold_status = NOT_BUILT_UNTIL_M6`` and M6
fills them in a new version of the same document.

``SPLIT_DEFINITIONS`` below is the one place that transcribes the protocol 3.8
table, and it exists only to *build* the artifact. Every consumer in the pipeline
reads :class:`SplitRegistry`, never this constant (core_structure rule 2).

The **session-schedule registry** is read here too. It is what makes ``c_t`` a
point-in-time value: the builder asks it when trading was published to end on a
day, never the bars (protocol 4.2). A day that ended before its published close
with no advance publication to explain it is excluded as ``E4`` — with ``c_t``
fixed at the wall clock, the last surviving bar of such a day is the last bar of
the session, so the day cannot be a model row (protocol 3.6).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from ..config import FrozenConfig
from ..contracts import Pin, load_json, load_yaml, normalize_hash, sha256_file, verify_pins
from ..errors import ContractError
from ..seal import SEAL_BOUNDARY, SEAL_END, SEAL_START
from . import calendar as trading_calendar
from . import loaders

REGISTRY_VERSION = "task3-v3"
FOLD_STATUS_NOT_BUILT = "NOT_BUILT_UNTIL_M6"
FOLD_STATUS_BUILT = "BUILT"

#: Longest feature lookback, in trading days (03a section 5.11). The value is
#: written into ``warmup_days`` and read back from the artifact afterwards.
WARMUP_DAYS = 61

#: ``SEAL_BOUNDARY`` is imported from ``pipeline.seal``: past this date the
#: builder counts days and nothing else (protocol 3.9).

EXCLUSIONS: dict[str, str] = {
    "E1": "no official close in I3 for (symbol, trade_date)",
    "E2": "no 10m bar with bar_end <= c_t",
    "E3": "warm-up not complete",
    "E4": "session ended before its published close with no point-in-time schedule",
}

COUNT_BASIS_FULL = "FULL_ELIGIBILITY"
COUNT_BASIS_DATE_LEVEL = "DATE_LEVEL_ONLY_SEALED"

#: Day counts the protocol asserts, transcribed for reconciliation only — the
#: pipeline never reads them. Protocol 3.5/3.8 count **label-covered trading
#: days** (before warm-up and before E2), so they are compared against
#: ``n_label_covered``, not against the eligible count (protocol 3.6 requires the
#: raw-to-final reconciliation to be explicit).
PROTOCOL_DAY_CLAIMS: dict[str, dict[str, int]] = {
    "S0_SILVER_TRAIN": {"ADVANC": 907, "KBANK": 910},
    "S1_GOLD_DEV": {"ADVANC": 1124, "KBANK": 1124},
    "S2_SEALED": {"ADVANC": 242, "KBANK": 242},
}

#: Transcription of the protocol 3.8 split table. ``None`` bounds mean "open at
#: that end": the universe start of the symbol, respectively its universe end.
SPLIT_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "split_id": "S0_SILVER_TRAIN",
        "start_date": None,
        "end_date": date(2020, 12, 30),
        "role": "training_history_model_a",
        "label_tier": "SILVER",
        "scoring_allowed": False,
        "visibility": "NOT_OPENED",
    },
    {
        "split_id": "S1_GOLD_DEV",
        "start_date": date(2021, 1, 4),
        "end_date": date(2025, 8, 25),
        "role": "walk_forward_train_and_development_validation",
        "label_tier": "GOLD",
        "scoring_allowed": True,
        "visibility": "NOT_OPENED",
    },
    {
        "split_id": "S2_SEALED",
        "start_date": date(2025, 8, 26),
        "end_date": date(2026, 8, 25),
        "role": "sealed_confirmation",
        "label_tier": "GOLD",
        "scoring_allowed": True,
        "visibility": "SEALED_NEVER_OPENED",
    },
    {
        "split_id": "S3_DEAD_ZONE",
        "start_date": date(2026, 8, 26),
        "end_date": date(2026, 9, 25),
        "role": "dead_zone_no_pinned_label",
        "label_tier": "NONE",
        "scoring_allowed": False,
        "visibility": "NOT_EVALUABLE",
    },
    {
        "split_id": "S4_BLIND",
        "start_date": date(2026, 9, 26),
        "end_date": date(2026, 10, 25),
        "role": "blind_deployment",
        "label_tier": "GOLD",
        "scoring_allowed": True,
        "visibility": "NOT_STARTED",
    },
)


def _iso(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _parse_date(value: Any, *, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as error:
        raise ContractError(
            "registry date is not ISO YYYY-MM-DD",
            first_bad_key=field,
            expected="YYYY-MM-DD",
            actual=value,
        ) from error


# --------------------------------------------------------------------------
# Readers
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SplitRegistry:
    """Reader over the split-registry artifact (protocol 3.10)."""

    path: Path
    sha256: str
    document: Mapping[str, Any]

    @property
    def registry_version(self) -> str:
        return str(self.document["registry_version"])

    @property
    def warmup_days(self) -> int:
        return int(self.document["warmup_days"])

    @property
    def splits(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.document["splits"])

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(str(entry["symbol"]) for entry in self.document["symbols"])

    @property
    def counts(self) -> Mapping[str, Mapping[str, Any]]:
        return self.document["counts"]

    def symbol_entry(self, symbol: str) -> Mapping[str, Any]:
        for entry in self.document["symbols"]:
            if str(entry["symbol"]) == symbol:
                return entry
        raise ContractError(
            "symbol is not in the split registry",
            first_bad_key=symbol,
            expected=list(self.symbols),
            actual=symbol,
        )

    def split_for(self, trade_date: Any) -> str | None:
        """Return the ``split_id`` covering a date, or ``None`` outside every split."""
        target = (
            trade_date
            if isinstance(trade_date, date)
            else _parse_date(trade_date, field="trade_date")
        )
        for split in self.splits:
            start = split.get("start_date")
            end = split.get("end_date")
            start_date = _parse_date(start, field="start_date") if start else None
            end_date = _parse_date(end, field="end_date") if end else None
            if (start_date is None or target >= start_date) and (
                end_date is None or target <= end_date
            ):
                return str(split["split_id"])
        return None

    def scoring_allowed(self, split_id: str) -> bool:
        for split in self.splits:
            if str(split["split_id"]) == split_id:
                return bool(split["scoring_allowed"])
        raise ContractError(
            "unknown split id",
            first_bad_key=split_id,
            expected=[str(split["split_id"]) for split in self.splits],
            actual=split_id,
        )

    def input_pins(self) -> tuple[Pin, ...]:
        return tuple(
            Pin(
                name=str(entry["id"]),
                path=Path(str(entry["path"])),
                sha256=normalize_hash(entry["sha256"], name=str(entry["id"])),
                role=str(entry.get("role", "")),
            )
            for entry in self.document["inputs"]
        )

    def verify_inputs(self, root: Path | None = None) -> dict[str, str]:
        """Assert that I1-I5 still hash to what the registry recorded (3.10)."""
        return verify_pins(self.input_pins(), root=root)

    @property
    def fold_status(self) -> str:
        return str(self.document.get("fold_status", FOLD_STATUS_NOT_BUILT))

    def require_folds(self) -> Mapping[str, Any]:
        """Return the fold section, or stop: M6 has not built it yet (03b 6.12)."""
        if self.fold_status != FOLD_STATUS_BUILT:
            raise ContractError(
                "fold table is not built in the registry yet",
                first_bad_key="fold_status",
                expected=FOLD_STATUS_BUILT,
                actual=self.fold_status,
                context={"path": str(self.path)},
            )
        return {
            "policy": self.document["policy"],
            "folds": self.document["folds"],
            "fit_blocks": self.document["fit_blocks"],
            "confirmation": self.document["confirmation"],
            "deployment": self.document["deployment"],
        }


REQUIRED_REGISTRY_KEYS: tuple[str, ...] = (
    "registry_version",
    "created_at",
    "protocol_version",
    "inputs",
    "warmup_days",
    "splits",
    "symbols",
    "excluded_dates",
    "counts",
)
REQUIRED_SPLIT_KEYS: tuple[str, ...] = (
    "split_id",
    "start_date",
    "end_date",
    "role",
    "label_tier",
    "scoring_allowed",
)
REQUIRED_SYMBOL_KEYS: tuple[str, ...] = (
    "symbol",
    "universe_start",
    "effective_start",
    "universe_end",
)


def validate_split_document(document: Mapping[str, Any]) -> None:
    """Check the artifact against the minimum schema of protocol 3.10."""
    for key in REQUIRED_REGISTRY_KEYS:
        if key not in document:
            raise ContractError(
                "split registry is missing a required field",
                first_bad_key=key,
                expected=list(REQUIRED_REGISTRY_KEYS),
                actual=sorted(str(name) for name in document),
            )
    for split in document["splits"]:
        for key in REQUIRED_SPLIT_KEYS:
            if key not in split:
                raise ContractError(
                    "split entry is missing a required field",
                    first_bad_key=f"{split.get('split_id', '?')}.{key}",
                    expected=list(REQUIRED_SPLIT_KEYS),
                    actual=sorted(str(name) for name in split),
                )
    for entry in document["symbols"]:
        for key in REQUIRED_SYMBOL_KEYS:
            if key not in entry:
                raise ContractError(
                    "symbol entry is missing a required field",
                    first_bad_key=f"{entry.get('symbol', '?')}.{key}",
                    expected=list(REQUIRED_SYMBOL_KEYS),
                    actual=sorted(str(name) for name in entry),
                )
    fold_status = str(document.get("fold_status", FOLD_STATUS_NOT_BUILT))
    if fold_status not in {FOLD_STATUS_NOT_BUILT, FOLD_STATUS_BUILT}:
        raise ContractError(
            "split registry has an unknown fold status",
            first_bad_key="fold_status",
            expected=[FOLD_STATUS_NOT_BUILT, FOLD_STATUS_BUILT],
            actual=fold_status,
        )
    if fold_status == FOLD_STATUS_BUILT:
        required = ("policy", "folds", "fit_blocks", "confirmation", "deployment")
        missing = [key for key in required if document.get(key) is None]
        if missing:
            raise ContractError(
                "built fold registry is missing its M6 section",
                first_bad_key=missing[0],
                expected=list(required),
                actual=sorted(str(name) for name in document),
            )


def load_split_registry(path: Path | str, *, expected_sha256: str | None = None) -> SplitRegistry:
    """Load and validate the split registry, asserting its pin when given."""
    path = Path(path)
    digest = sha256_file(path)
    if expected_sha256 is not None:
        expected = normalize_hash(expected_sha256, name="split_registry")
        if digest != expected:
            raise ContractError(
                "split registry hash mismatch",
                first_bad_key=str(path),
                expected=expected,
                actual=digest,
            )
    document = load_json(path)
    if not isinstance(document, Mapping):
        raise ContractError(
            "split registry must be a JSON object",
            first_bad_key=str(path),
            expected="object",
            actual=type(document).__name__,
        )
    validate_split_document(document)
    return SplitRegistry(path=path, sha256=digest, document=document)


@dataclass(frozen=True)
class FeatureRegistry:
    """Reader over ``feature_registry.yaml`` (03a section 5.5)."""

    path: Path
    sha256: str
    document: Mapping[str, Any]

    @property
    def registry_version(self) -> str:
        return str(self.document["registry_version"])

    @property
    def families(self) -> Mapping[str, Mapping[str, Any]]:
        return self.document["families"]

    @property
    def features(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.document["features"])

    def ids(self, family: str | None = None) -> tuple[str, ...]:
        return tuple(
            str(feature["id"])
            for feature in self.features
            if family is None or str(feature["family"]) == family
        )

    def cap(self, family: str) -> int:
        try:
            return int(self.families[family]["cap"])
        except KeyError as error:
            raise ContractError(
                "unknown feature family",
                first_bad_key=family,
                expected=sorted(self.families),
                actual=family,
            ) from error

    def symbol_scope(self, family: str) -> str | None:
        scope = self.families.get(family, {}).get("symbol_scope")
        return None if scope is None else str(scope)


def load_feature_registry(
    path: Path | str, *, expected_sha256: str | None = None
) -> FeatureRegistry:
    """Load the machine-readable feature index and assert its pin when given."""
    path = Path(path)
    digest = sha256_file(path)
    if expected_sha256 is not None:
        expected = normalize_hash(expected_sha256, name="feature_registry")
        if digest != expected:
            raise ContractError(
                "feature registry hash mismatch",
                first_bad_key=str(path),
                expected=expected,
                actual=digest,
            )
    document = load_yaml(path)
    if not isinstance(document, Mapping):
        raise ContractError(
            "feature registry must be a mapping",
            first_bad_key=str(path),
            expected="mapping",
            actual=type(document).__name__,
        )
    for key in ("registry_version", "families", "features"):
        if key not in document:
            raise ContractError(
                "feature registry is missing a required field",
                first_bad_key=key,
                expected=["registry_version", "families", "features"],
                actual=sorted(str(name) for name in document),
            )
    return FeatureRegistry(path=path, sha256=digest, document=document)


# --------------------------------------------------------------------------
# Session-schedule registry (point-in-time cutoff source)
# --------------------------------------------------------------------------

REQUIRED_SCHEDULE_KEYS: tuple[str, ...] = (
    "registry_version",
    "regimes",
    "special_sessions",
    "special_sessions_status",
    "unscheduled_early_close_action",
)


def load_session_schedule(
    path: Path | str, *, expected_sha256: str | None = None
) -> tuple[trading_calendar.SessionSchedule, str]:
    """Load the point-in-time session schedule and assert its pin when given.

    Only ``regimes`` and ``special_sessions`` are read. Diagnostic keys such as
    ``observed_early_closes_pre_seal`` document *why* the fail-closed rule
    exists; feeding them back into the schedule would restore the cutoff's
    dependence on the bars, so this reader ignores them by construction.
    """
    path = Path(path)
    digest = sha256_file(path)
    if expected_sha256 is not None:
        expected = normalize_hash(expected_sha256, name="session_schedule_registry")
        if digest != expected:
            raise ContractError(
                "session schedule registry hash mismatch",
                first_bad_key=str(path),
                expected=expected,
                actual=digest,
            )
    document = load_json(path)
    if not isinstance(document, Mapping):
        raise ContractError(
            "session schedule registry must be a JSON object",
            first_bad_key=str(path),
            expected="object",
            actual=type(document).__name__,
        )
    for key in REQUIRED_SCHEDULE_KEYS:
        if key not in document:
            raise ContractError(
                "session schedule registry is missing a required field",
                first_bad_key=key,
                expected=list(REQUIRED_SCHEDULE_KEYS),
                actual=sorted(str(name) for name in document),
            )

    regime_close = {
        str(entry["session_schedule_v"]): str(entry["scheduled_close"])
        for entry in document["regimes"]
    }
    specials = {}
    for entry in document["special_sessions"]:
        day = _parse_date(entry["trade_date"], field="special_sessions.trade_date")
        specials[day] = trading_calendar.SpecialSession(
            trade_date=day,
            scheduled_close=trading_calendar.parse_close_time(
                entry["scheduled_close"], field="special_sessions.scheduled_close"
            ),
            as_of=_parse_date(entry["as_of"], field="special_sessions.as_of"),
            reason=str(entry["reason"]),
            source=str(entry["source"]),
        )
    schedule = trading_calendar.SessionSchedule(
        regime_close=regime_close,
        specials=specials,
        specials_status=str(document["special_sessions_status"]),
        unscheduled_early_close_action=str(document["unscheduled_early_close_action"]),
    )
    return schedule, digest


# --------------------------------------------------------------------------
# Split-registry builder
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class DayVerdict:
    trade_date: date
    eligible: bool
    exclusion_id: str | None
    basis: str


def _eligibility_for_symbol(
    symbol: str,
    bar_days: Sequence[date],
    label_days: frozenset[date],
    warmup_days: int,
    bars: pd.DataFrame | None,
    seal_boundary: date,
    schedule: trading_calendar.SessionSchedule,
) -> tuple[dict[date, DayVerdict], dict[str, Any]]:
    """Apply E1-E4 to every bar day of one symbol (protocol 3.6).

    ``c_t`` comes from ``schedule`` and the ``trade_date``, so the bar counts
    below are counts *under the published cutoff*, not under a cutoff the bars
    themselves defined.

    ``bars`` holds the row-level frame up to ``seal_boundary`` only; days after
    it are judged on date-level metadata alone (E1/E3) and their basis is
    recorded as ``DATE_LEVEL_ONLY_SEALED`` — E2 and E4 are evaluated when the
    sealed window is legitimately opened at ``confirm-predict``.
    """
    cutoffs: dict[date, int] = {}
    no_core_session: set[date] = set()
    early_close: dict[date, str] = {}
    if bars is not None:
        for trade_date, day_bars in bars.groupby("trade_date", sort=False):
            c_t = trading_calendar.cutoff_for(trade_date, schedule)
            usable = day_bars.loc[
                (day_bars["bar_end"] <= c_t)
                & (day_bars["session"] != trading_calendar.LABEL_SESSION)
            ]
            cutoffs[trade_date] = int(len(usable))
            observed = trading_calendar.observed_session_close(day_bars)
            if observed is pd.NaT:
                no_core_session.add(trade_date)
                continue
            if trading_calendar.unscheduled_early_close(trade_date, observed, schedule):
                early_close[trade_date] = pd.Timestamp(observed).isoformat()

    verdicts: dict[date, DayVerdict] = {}
    for ordinal, trade_date in enumerate(bar_days):
        sealed = trade_date > seal_boundary
        basis = COUNT_BASIS_DATE_LEVEL if sealed else COUNT_BASIS_FULL
        exclusion: str | None = None
        if trade_date not in label_days:
            exclusion = "E1"
        elif not sealed and (
            trade_date in no_core_session or cutoffs.get(trade_date, 0) == 0
        ):
            exclusion = "E2"
        elif ordinal < warmup_days:
            exclusion = "E3"
        elif not sealed and trade_date in early_close:
            exclusion = "E4"
        verdicts[trade_date] = DayVerdict(
            trade_date=trade_date,
            eligible=exclusion is None,
            exclusion_id=exclusion,
            basis=basis,
        )

    diagnostics = {
        "days_without_core_session": sorted(day.isoformat() for day in no_core_session),
        "days_with_zero_bars_before_cutoff": sorted(
            day.isoformat() for day, count in cutoffs.items() if count == 0
        ),
        "unscheduled_early_close_days": {
            day.isoformat(): observed for day, observed in sorted(early_close.items())
        },
    }
    return verdicts, diagnostics


def _reconcile_with_protocol(counts: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Compare the built day counts with the numbers protocol 3.5/3.8 asserts.

    A mismatch is reported, never silently absorbed: protocol 3.6 forbids the row
    count changing without a line explaining it.
    """
    rows: list[dict[str, Any]] = []
    for split_id, claims in PROTOCOL_DAY_CLAIMS.items():
        for symbol, claimed in claims.items():
            entry = counts.get(symbol, {}).get(split_id)
            if entry is None:
                continue
            observed = int(entry["n_label_covered"])
            rows.append(
                {
                    "split_id": split_id,
                    "symbol": symbol,
                    "protocol_claim": claimed,
                    "observed_label_covered": observed,
                    "observed_eligible": int(entry["n"]),
                    "matches": observed == claimed,
                    "excluded_here": {
                        code: value
                        for code, value in entry["exclusions"].items()
                        if value
                    },
                }
            )
    return {
        "source": "protocol 3.5 / 3.8 day counts",
        "comparison_basis": "label-covered trading days (before warm-up and E2)",
        "rows": rows,
        "all_match": all(row["matches"] for row in rows),
    }


def build_split_registry(
    config: FrozenConfig,
    *,
    schedule: trading_calendar.SessionSchedule,
    root: Path | None = None,
    warmup_days: int = WARMUP_DAYS,
    seal_boundary: date = SEAL_BOUNDARY,
    created_at: str | None = None,
    code_version: str | None = None,
    schedule_sha256: str | None = None,
) -> dict[str, Any]:
    """Build the split-registry document from the pinned inputs (protocol 3.10).

    Only date-level metadata and bar-level *counts* are used, and nothing
    row-level is read after ``seal_boundary``: building the registry does not
    open ``S2_SEALED`` (protocol 3.9). ``schedule`` supplies every ``c_t`` the
    counts are taken under, so the document is reproducible from artifacts alone.
    """
    verified = config.verify_pins(root=root)
    label_coverage = loaders.label_dates(config, root=root, verify=False)
    holidays = loaders.load_holidays(config, root=root, verify=False)

    symbols_out: list[dict[str, Any]] = []
    excluded_out: list[dict[str, Any]] = []
    counts_out: dict[str, dict[str, Any]] = {}
    diagnostics_out: dict[str, Any] = {}

    for symbol in sorted(config.symbols):
        bar_days = loaders.trading_dates(config, symbol, root=root, verify=False)
        label_days = frozenset(label_coverage.get(symbol, ()))
        if not label_days:
            raise ContractError(
                "symbol has no label coverage in I3",
                first_bad_key=symbol,
                expected="at least one labelled day",
                actual=0,
            )
        shared = sorted(day for day in bar_days if day in label_days)
        if not shared:
            raise ContractError(
                "symbol has no overlap between feature and label coverage",
                first_bad_key=symbol,
                expected="non-empty intersection",
                actual=0,
            )
        universe_start, universe_end = shared[0], shared[-1]
        in_universe = tuple(day for day in bar_days if universe_start <= day <= universe_end)

        bars = loaders.load_bars(
            config,
            symbol,
            root=root,
            max_trade_date=seal_boundary,
            verify=False,
        )
        verdicts, diagnostics = _eligibility_for_symbol(
            symbol=symbol,
            bar_days=in_universe,
            label_days=label_days,
            warmup_days=warmup_days,
            bars=bars,
            seal_boundary=seal_boundary,
            schedule=schedule,
        )
        calendar = trading_calendar.build_calendar(symbol, in_universe, holidays)

        for verdict in verdicts.values():
            if verdict.exclusion_id is not None:
                excluded_out.append(
                    {
                        "symbol": symbol,
                        "trade_date": verdict.trade_date.isoformat(),
                        "exclusion_id": verdict.exclusion_id,
                        "reason": EXCLUSIONS[verdict.exclusion_id],
                    }
                )

        symbols_out.append(
            {
                "symbol": symbol,
                "universe_start": universe_start.isoformat(),
                "effective_start": calendar.effective_start(warmup_days).isoformat(),
                "universe_end": universe_end.isoformat(),
                "n_trading_days_raw": len(bar_days),
                "n_trading_days_in_universe": len(in_universe),
                "n_labelled_days": len(label_days),
                "n_bar_days_after_universe_end": sum(
                    1 for day in bar_days if day > universe_end
                ),
                "n_eligible": sum(1 for v in verdicts.values() if v.eligible),
                "exclusions": {
                    code: sum(1 for v in verdicts.values() if v.exclusion_id == code)
                    for code in EXCLUSIONS
                },
                "calendar_authority_counts": {
                    flag: sum(
                        1
                        for v in verdicts.values()
                        if v.eligible and trading_calendar.calendar_authority(v.trade_date) == flag
                    )
                    for flag in (
                        trading_calendar.CALENDAR_OFFICIAL,
                        trading_calendar.CALENDAR_DERIVED,
                    )
                },
                "holiday_conflicts": [day.isoformat() for day in calendar.holiday_conflicts()],
            }
        )
        diagnostics_out[symbol] = diagnostics

        per_split: dict[str, Any] = {}
        for split in SPLIT_DEFINITIONS:
            start = split["start_date"] or universe_start
            end = split["end_date"]
            in_split = [
                verdict
                for verdict in verdicts.values()
                if start <= verdict.trade_date <= end
            ]
            days = [verdict for verdict in in_split if verdict.eligible]
            basis = (
                COUNT_BASIS_DATE_LEVEL
                if any(verdict.basis == COUNT_BASIS_DATE_LEVEL for verdict in in_split)
                else COUNT_BASIS_FULL
            )
            per_split[str(split["split_id"])] = {
                "n": len(days),
                "n_label_covered": sum(
                    1 for verdict in in_split if verdict.exclusion_id != "E1"
                ),
                "n_trading_days": len(in_split),
                "count_basis": basis,
                "exclusions": {
                    code: sum(1 for verdict in in_split if verdict.exclusion_id == code)
                    for code in EXCLUSIONS
                },
                "session_schedule_v": {
                    regime: sum(
                        1
                        for verdict in days
                        if trading_calendar.session_schedule_v(verdict.trade_date) == regime
                    )
                    for regime in ("A", "B")
                },
            }
        counts_out[symbol] = per_split

    # ``S0_SILVER_TRAIN`` opens at the universe start, which differs by symbol
    # (protocol 3.8). The artifact records the earliest one so that split lookup
    # is well defined, and keeps the per-symbol start in ``symbols[]``.
    earliest_universe_start = min(
        date.fromisoformat(str(entry["universe_start"])) for entry in symbols_out
    )
    reconciliation = _reconcile_with_protocol(counts_out)

    inputs_out = [
        {
            "id": name,
            "path": str(pin.path),
            "sha256": verified[pin.name],
            "role": pin.role,
        }
        for name, pin in sorted(config.inputs.items())
    ]

    return {
        "registry_version": REGISTRY_VERSION,
        "protocol_version": config.protocol_version,
        "created_at": created_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        # The config pins this registry, so the registry must not pin the config
        # back: a two-way reference can never settle (the same self-reference
        # problem protocol 1.4 calls out for the protocol document itself).
        "generator": {
            "module": "src.task3.versions3.pipeline.io.registries",
            "code_version": code_version or "UNPINNED",
        },
        "inputs": inputs_out,
        "warmup_days": warmup_days,
        "warmup_source": "03a_feature_registry_task3_v3.md section 5.11 (W = 61 trading days)",
        "seal": {
            "boundary": seal_boundary.isoformat(),
            "window": {"start": SEAL_START.isoformat(), "end": SEAL_END.isoformat()},
            "rule": "row-level values are read up to the boundary only (protocol 3.9)",
            "sealed_count_basis": COUNT_BASIS_DATE_LEVEL,
            "enforcement": (
                "pipeline.seal.resolve_bound; the bound is a required argument and is "
                "pushed into the Parquet scan, and the snapshot puts no row group "
                "across the boundary"
            ),
            "s2_visibility": "SEALED_NEVER_OPENED",
            "s2_visibility_basis": (
                "the pre-fix readers materialised sealed rows before filtering, but no "
                "model, metric, plot or selection decision was produced from them: "
                "training and model selection have not started, so no artifact carries "
                "S2 information (protocol 3.9 attestation retained, incident recorded)"
            ),
        },
        "session_schedule": {
            "rule": (
                "c_t = min(15:59:00, scheduled_close(t) - 10m) from the session "
                "schedule registry and the trade_date only; the observed close may "
                "remove a day (E4) but never moves c_t (protocol 4.2)"
            ),
            "special_sessions_status": schedule.specials_status,
            "unscheduled_early_close_action": schedule.unscheduled_early_close_action,
            "regime_close": {
                regime: value.isoformat()
                for regime, value in sorted(schedule.regime_close.items())
            },
            "n_special_sessions": len(schedule.specials),
            "sha256": schedule_sha256 or "UNPINNED",
        },
        "splits": [
            {
                "split_id": split["split_id"],
                "start_date": _iso(split["start_date"] or earliest_universe_start),
                "end_date": _iso(split["end_date"]),
                "role": split["role"],
                "label_tier": split["label_tier"],
                "scoring_allowed": split["scoring_allowed"],
                "visibility": split["visibility"],
            }
            for split in SPLIT_DEFINITIONS
        ],
        "symbols": symbols_out,
        "excluded_dates": excluded_out,
        "counts": counts_out,
        "protocol_reconciliation": reconciliation,
        "diagnostics": diagnostics_out,
        "fold_status": FOLD_STATUS_NOT_BUILT,
        "policy": None,
        "folds": None,
        "fit_blocks": None,
    }


# --------------------------------------------------------------------------
# Completeness-policy registry (expected(t), threshold and lag cap)
# --------------------------------------------------------------------------

#: Protocol 4.5 requires the modal counts and the threshold to be *recorded*
#: rather than written into source ("modal count และเกณฑ์ต้องบันทึกใน split/run
#: manifest ไม่ใช่ hardcode ในโค้ด"), and core_structure rule 2 requires the
#: pipeline to read them from an artifact. This registry is that artifact; the
#: two constants below exist only to *build* it, exactly as
#: :data:`SPLIT_DEFINITIONS` exists only to build the split registry.
COMPLETENESS_RATIO = "0.8"
MAX_LAG_BARS = 6
#: Share of a regime's days on which a 10m endpoint must appear before it counts
#: as part of that regime's expected grid.
GRID_PRESENCE_RATIO = 0.5

REQUIRED_COMPLETENESS_KEYS: tuple[str, ...] = (
    "registry_version",
    "completeness_ratio",
    "max_lag_bars",
    "regimes",
)


@dataclass(frozen=True)
class CompletenessRegistry:
    """Reader over ``completeness_policy.json`` (protocol 4.4, 4.5)."""

    path: Path
    sha256: str
    document: Mapping[str, Any]

    @property
    def registry_version(self) -> str:
        return str(self.document["registry_version"])

    @property
    def regimes(self) -> tuple[str, ...]:
        return tuple(sorted(str(name) for name in self.document["regimes"]))

    def policy_kwargs(self) -> dict[str, Any]:
        """Return the arguments of ``build.completeness.CompletenessPolicy``.

        Plain types only: layer L1 does not import layer L2 (core_structure
        section 2), so the caller in ``build/`` constructs the policy object.
        """
        modal: dict[str, int] = {}
        grid: dict[str, tuple[time, ...]] = {}
        for name, entry in self.document["regimes"].items():
            regime = str(name)
            modal[regime] = int(entry["modal_expected_bars"])
            grid[regime] = tuple(
                trading_calendar.parse_close_time(value, field=f"regimes.{regime}.expected_bar_ends")
                for value in entry["expected_bar_ends"]
            )
        return {
            "modal_expected_bars": modal,
            "expected_bar_ends": grid,
            "completeness_ratio": str(self.document["completeness_ratio"]),
            "max_lag_bars": int(self.document["max_lag_bars"]),
        }


def load_completeness_policy(
    path: Path | str, *, expected_sha256: str | None = None
) -> CompletenessRegistry:
    """Load the completeness policy and assert its pin when given (4.4, 4.5)."""
    path = Path(path)
    digest = sha256_file(path)
    if expected_sha256 is not None:
        expected = normalize_hash(expected_sha256, name="completeness_policy_registry")
        if digest != expected:
            raise ContractError(
                "completeness policy registry hash mismatch",
                first_bad_key=str(path),
                expected=expected,
                actual=digest,
            )
    document = load_json(path)
    if not isinstance(document, Mapping):
        raise ContractError(
            "completeness policy registry must be a JSON object",
            first_bad_key=str(path),
            expected="object",
            actual=type(document).__name__,
        )
    for key in REQUIRED_COMPLETENESS_KEYS:
        if key not in document:
            raise ContractError(
                "completeness policy registry is missing a required field",
                first_bad_key=key,
                expected=list(REQUIRED_COMPLETENESS_KEYS),
                actual=sorted(str(name) for name in document),
            )
    return CompletenessRegistry(path=path, sha256=digest, document=document)


def build_completeness_policy(
    config: FrozenConfig,
    *,
    schedule: trading_calendar.SessionSchedule,
    root: Path | None = None,
    seal_boundary: date = SEAL_BOUNDARY,
    created_at: str | None = None,
    code_version: str | None = None,
) -> dict[str, Any]:
    """Measure ``expected(t)`` per schedule regime from the pinned bars (4.5).

    Only bars that survive the published cutoff and gate A4 are counted, and
    nothing is read past ``seal_boundary``: the policy is a statement about
    ``S0``/``S1`` mechanics, never about the sealed window (protocol 3.9).

    The per-regime *modal* bar count and the grid of endpoints that a regime's
    days actually publish are measured here so that the pipeline reads them from
    a hashed artifact instead of a literal (core_structure rule 2). The
    threshold ``0.8`` (protocol 4.5) and the lag cap of six bars (protocol 4.4)
    are policy, not measurement, and are copied in with their source recorded.
    """
    config.verify_pins(root=root)

    per_regime_counts: dict[str, Counter[int]] = defaultdict(Counter)
    per_regime_ends: dict[str, Counter[time]] = defaultdict(Counter)
    per_regime_days: dict[str, int] = defaultdict(int)
    observed: dict[str, Any] = {}

    for symbol in sorted(config.symbols):
        bars = loaders.load_bars(
            config, symbol, root=root, max_trade_date=seal_boundary, verify=False
        )
        symbol_counts: dict[str, Counter[int]] = defaultdict(Counter)
        for trade_date, day_bars in bars.groupby("trade_date", sort=True):
            c_t = trading_calendar.cutoff_for(trade_date, schedule)
            visible = day_bars.loc[
                (day_bars["bar_end"] <= c_t)
                & (day_bars["session"] != trading_calendar.LABEL_SESSION)
            ]
            regime = trading_calendar.session_schedule_v(trade_date)
            per_regime_days[regime] += 1
            per_regime_counts[regime][int(len(visible))] += 1
            symbol_counts[regime][int(len(visible))] += 1
            for value in visible["bar_end"]:
                per_regime_ends[regime][pd.Timestamp(value).time()] += 1
        observed[symbol] = {
            regime: {
                "n_days": int(sum(counter.values())),
                "modal_bars": int(counter.most_common(1)[0][0]),
            }
            for regime, counter in sorted(symbol_counts.items())
        }

    regimes_out: dict[str, Any] = {}
    for regime in sorted(per_regime_counts):
        counter = per_regime_counts[regime]
        modal = int(counter.most_common(1)[0][0])
        n_days = per_regime_days[regime]
        grid = sorted(
            value
            for value, seen in per_regime_ends[regime].items()
            if seen >= GRID_PRESENCE_RATIO * n_days
        )
        if len(grid) != modal:
            raise ContractError(
                "measured expected-bar grid does not match the modal bar count",
                first_bad_key=regime,
                expected=modal,
                actual=len(grid),
                context={
                    "grid_presence_ratio": GRID_PRESENCE_RATIO,
                    "n_days": n_days,
                },
            )
        regimes_out[regime] = {
            "modal_expected_bars": modal,
            "n_days": int(n_days),
            "expected_bar_ends": [value.isoformat() for value in grid],
            "bar_count_histogram": {
                str(bars_seen): int(days)
                for bars_seen, days in sorted(counter.items(), reverse=True)[:6]
            },
        }

    return {
        "registry_version": REGISTRY_VERSION,
        "protocol_version": config.protocol_version,
        "created_at": created_at
        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "generator": {
            "module": "src.task3.versions3.pipeline.io.registries",
            "code_version": code_version or "UNPINNED",
        },
        "completeness_ratio": COMPLETENESS_RATIO,
        "max_lag_bars": MAX_LAG_BARS,
        "regimes": regimes_out,
        "observed_per_symbol": observed,
        "measurement": {
            "window": {"start": "universe start", "end": seal_boundary.isoformat()},
            "basis": (
                "bars with bar_end <= c_t and session != closing_label, under the "
                "published cutoff of the session-schedule registry (protocol 4.2)"
            ),
            "grid_presence_ratio": GRID_PRESENCE_RATIO,
            "seal": "no row-level value past the boundary is read (protocol 3.9)",
        },
        "sources": {
            "modal_expected_bars": "protocol 4.5 regime table, reproduced from I1/I2",
            "expected_bar_ends": "protocol 4.5 short-session branch (grid endpoints <= c_t)",
            "completeness_ratio": "protocol 4.5 (bars < ceil(0.8 * expected(t)) -> FALLBACK_RW)",
            "max_lag_bars": "protocol 4.4 lag cap (6 bars = 60 minutes)",
        },
    }
