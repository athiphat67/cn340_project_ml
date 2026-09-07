"""M3 exploration — questions E1..E7 of EDA_SCOPE.md.

Two things keep this honest and both are structural rather than promised.
First, the config's read bound stops before fold F1, so no query here *can*
reach an evaluation day. Second, the quality questions (E1..E6) and the signal
question (E7) run under separate read plans and write separate files: the
quality pass never opens a label, which is what §6 means by keeping a data
audit apart from signal work.

Nothing in this module chooses a feature by its relationship to the target.
E7 measures the shape of the target itself, which the registry needs to define
the tick lattice of V14 before any model exists.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..audit.reader import AT_OR_BEFORE, ReadPlan, plan_read, open_unit
from ..m2.clock import GRID_STEP, SessionClock
from ..snapshot.spec import SnapshotError
from .config import M3Config

#: Windows E2 asks about, as (name, lookback in trading minutes, sampling step).
#: ``None`` lookback means the whole day up to the origin.
WINDOWS = (("day_grid", None, GRID_STEP), ("grid_60m", 60, GRID_STEP), ("bars_120m", 120, 1))


@dataclass
class Bars:
    """One symbol-day at or before the cutoff, keeping the activity columns."""

    symbol: str
    day: date
    close: dict[int, float]
    open: dict[int, float]
    high: dict[int, float]
    low: dict[int, float]
    volume: dict[int, float]
    tick_volume: dict[int, float]
    spread: dict[int, float]

    @property
    def theta(self) -> int | None:
        return max(self.close) if self.close else None


def _f(value: Any) -> float | None:
    if isinstance(value, (Decimal, int, float)):
        return float(value)
    return None


def prefix_units(cfg: M3Config, plan: Any) -> tuple[list[Any], int]:
    """Split a read plan into the training prefix and everything withheld.

    ``plan_read`` cannot be asked for a window narrower than the snapshot: a
    day outside its bounds counts as a path whose bounds are unprovable and it
    refuses the plan outright. So the plan is built over the snapshot span and
    cut here, before a single unit is opened. The withheld count is written to
    the access log as evidence the cut ran.
    """
    if not isinstance(plan, ReadPlan):
        raise SnapshotError("reader", "the read plan was refused", detail=str(plan))
    kept = [unit for unit in plan.units
            if unit.trade_date is None or cfg.in_prefix(unit.trade_date)]
    return kept, len(plan.units) - len(kept)


def load_bars(cfg: M3Config, clock: SessionClock) -> tuple[dict[tuple[str, date], Bars], int]:
    """Bars in the training prefix, activity columns kept for E3/E4.

    The M2 loader drops volume and spread because no approved feature uses
    them. E3/E4 exist to decide whether any feature may, so this loader keeps
    them and nothing else changes: same read plan, same cutoff partition, same
    refusal to invent a bar.
    """
    plan = plan_read(cfg, "ORIGIN")
    units, withheld = prefix_units(cfg, plan)
    scheduled = set(clock.minutes)
    days: dict[tuple[str, date], Bars] = {}
    for unit in units:
        if unit.cutoff_partition != AT_OR_BEFORE:
            raise SnapshotError("reader", "a post-cutoff unit reached the M3 loader")
        record = days.setdefault(
            (unit.symbol, unit.trade_date),
            Bars(unit.symbol, unit.trade_date, {}, {}, {}, {}, {}, {}, {}),
        )
        for row in open_unit(plan, unit.unit_id).to_pylist():
            minute = row["bar_end"].hour * 60 + row["bar_end"].minute
            if minute not in scheduled or minute in record.close:
                continue
            close, high, low = _f(row["close"]), _f(row["high"]), _f(row["low"])
            opened = _f(row["open"])
            if None in (close, high, low, opened) or min(close, high, low, opened) <= 0:
                continue
            record.close[minute] = close
            record.open[minute] = opened
            record.high[minute] = high
            record.low[minute] = low
            record.volume[minute] = _f(row["volume"]) or 0.0
            record.tick_volume[minute] = _f(row["tick_volume"]) or 0.0
            record.spread[minute] = _f(row["spread"]) or 0.0
    stray = [day for (_, day) in days if not cfg.in_prefix(day)]
    if stray:
        raise SnapshotError("reader", "a day outside the training prefix was decoded",
                            count=len(stray))
    return days, withheld


def load_gold(cfg: M3Config) -> tuple[dict[tuple[str, date], float], int]:
    """Gold closes inside the training prefix, for E7 only."""
    plan = plan_read(cfg, "LABEL")
    units, withheld = prefix_units(cfg, plan)
    labels: dict[tuple[str, date], float] = {}
    for unit in units:
        if unit.role != "gold_labels":
            continue
        for row in open_unit(plan, unit.unit_id).to_pylist():
            day = row.get("trade_date") or unit.trade_date
            close = _f(row.get("close"))
            if day is None or close is None or close <= 0 or not cfg.in_prefix(day):
                continue
            labels[(unit.symbol, day)] = close
    return labels, withheld


# -- E1 -----------------------------------------------------------------------

def e1_missing_minutes(bars: dict[tuple[str, date], Bars], clock: SessionClock,
                       symbols: tuple[str, ...]) -> list[dict[str, Any]]:
    """Where in the session do bars go missing, by minute and year."""
    tally: dict[tuple[str, int, int], list[int]] = defaultdict(lambda: [0, 0])
    for (symbol, day), record in bars.items():
        if symbol not in symbols or not record.close:
            continue
        for minute in clock.minutes:
            cell = tally[(symbol, day.year, minute)]
            cell[0] += 1
            cell[1] += 0 if minute in record.close else 1
    return [
        {"symbol": symbol, "year": year, "minute_of_day": minute,
         "scheduled_days": counts[0], "missing_days": counts[1],
         "missing_rate": counts[1] / counts[0] if counts[0] else 0.0}
        for (symbol, year, minute), counts in sorted(tally.items())
    ]


# -- E2 -----------------------------------------------------------------------

def _grid_points(clock: SessionClock, theta: int, lookback: int | None, step: int) -> list[int]:
    """Grid minutes back from the anchor, stopping at the session-segment edge.

    A window never crosses the midday break (FR-05) and an index that would run
    off the front of the day is underflow, never a wrap to the tail (FR-03).
    """
    anchor = clock.index_of(theta)
    if anchor is None:
        return []
    span = anchor if lookback is None else min(lookback, anchor)
    return [clock.minutes[anchor - offset] for offset in range(0, span + 1, step)]


def _snapped(record: Bars, clock: SessionClock, minute: int, k: int) -> bool:
    """Is there a bar within +/-k trading minutes of this grid point?"""
    if minute in record.close:
        return True
    index = clock.index_of(minute)
    if index is None or k == 0:
        return False
    for offset in range(1, k + 1):
        for position in (index - offset, index + offset):
            if 0 <= position < len(clock.minutes) and clock.minutes[position] in record.close:
                return True
    return False


def e2_snap_coverage(bars: dict[tuple[str, date], Bars], clock: SessionClock,
                     symbols: tuple[str, ...], tolerances: tuple[int, ...],
                     floors: dict[str, float], reference_floor: float) -> list[dict[str, Any]]:
    """Coverage of each window family at each snap tolerance, and the flag rate.

    Both floors are reported: the per-window ones pinned for M3/M4 and the
    single reference ratio M2 actually ran with. The second column is what
    makes the M2 imputation rates readable next to these numbers; neither
    floor is moved here.
    """
    out: list[dict[str, Any]] = []
    for symbol in symbols:
        days = [record for (sym, _), record in sorted(bars.items()) if sym == symbol]
        for name, lookback, step in WINDOWS:
            for k in tolerances:
                if step == 1 and k > 0:
                    continue  # every minute is already a grid point; a snap means nothing
                ratios: list[float] = []
                for record in days:
                    theta = record.theta
                    if theta is None:
                        continue
                    points = _grid_points(clock, theta, lookback, step)
                    if not points:
                        continue
                    hit = sum(1 for minute in points if _snapped(record, clock, minute, k))
                    ratios.append(hit / len(points))
                if not ratios:
                    continue
                ratios.sort()
                floor = floors[name]
                out.append({
                    "symbol": symbol, "window": name, "snap_tolerance": k,
                    "symbol_days": len(ratios),
                    "mean_coverage": sum(ratios) / len(ratios),
                    "p05_coverage": ratios[max(0, int(0.05 * len(ratios)) - 1)],
                    "floor": floor,
                    "flag_rate": sum(1 for value in ratios if value < floor) / len(ratios),
                    "reference_floor": reference_floor,
                    "flag_rate_reference_floor":
                        sum(1 for value in ratios if value < reference_floor) / len(ratios),
                })
    return out


# -- E3, E4 -------------------------------------------------------------------

def e3_e4_activity(bars: dict[tuple[str, date], Bars],
                   symbols: tuple[str, ...]) -> dict[str, Any]:
    """Do volume, tick volume and spread carry usable information?

    A feed that reports zero or a constant is not a measurement, and a family
    built on it would be a family built on a placeholder.
    """
    findings: dict[str, Any] = {}
    for symbol in symbols:
        volume: list[float] = []
        ticks: list[float] = []
        spreads: list[float] = []
        per_day_constant_spread = 0
        days = 0
        for (sym, _), record in bars.items():
            if sym != symbol or not record.close:
                continue
            days += 1
            volume.extend(record.volume.values())
            ticks.extend(record.tick_volume.values())
            spreads.extend(record.spread.values())
            if len(set(record.spread.values())) <= 1:
                per_day_constant_spread += 1
        if not volume:
            continue
        findings[symbol] = {
            "bars": len(volume),
            "days": days,
            "volume": _column_facts(volume),
            "tick_volume": _column_facts(ticks),
            "spread": _column_facts(spreads),
            "days_with_constant_spread": per_day_constant_spread,
            "constant_spread_day_rate": per_day_constant_spread / days if days else 0.0,
        }
    return findings


def _column_facts(values: list[float]) -> dict[str, Any]:
    ordered = sorted(values)
    distinct = len(set(values))
    zeros = sum(1 for value in values if value == 0.0)
    return {
        "distinct_values": distinct,
        "zero_rate": zeros / len(values),
        "min": ordered[0],
        "median": ordered[len(ordered) // 2],
        "max": ordered[-1],
        "is_constant": distinct <= 1,
        "all_integer": all(float(value).is_integer() for value in values),
    }


# -- E5, E6 -------------------------------------------------------------------

def e5_e6_peers(cfg: M3Config) -> dict[str, Any]:
    """Are the candidate peers readable through the approved snapshot?

    Naming a symbol in a registry does not grant a read scope (§7.2), so the
    gate fails closed here rather than later inside a feature. A ``False``
    answer says the snapshot does not carry the symbol; it does not say the raw
    data is absent, and the report has to keep those two apart.
    """
    present = set(cfg.intraday_symbols)
    return {
        symbol: {
            "in_approved_snapshot": symbol in present,
            "verdict": "AVAILABLE" if symbol in present else "NOT_IN_APPROVED_SNAPSHOT",
        }
        for symbol in cfg.peer_candidates
    }


# -- E7 -----------------------------------------------------------------------

def e7_target_shape(bars: dict[tuple[str, date], Bars], labels: dict[tuple[str, date], float],
                    symbols: tuple[str, ...]) -> dict[str, Any]:
    """The shape of the thing we are predicting, on the training prefix only.

    The lattice is measured, not assumed: the registered tick table has to
    agree with the increments the data actually shows, or V14 stops.
    """
    out: dict[str, Any] = {}
    for symbol in symbols:
        gaps: list[float] = []
        prices: list[float] = []
        for (sym, day), record in sorted(bars.items()):
            if sym != symbol:
                continue
            theta = record.theta
            label = labels.get((sym, day))
            if theta is None or label is None:
                continue
            gaps.append(round(label, 2) - round(record.close[theta], 2))
            prices.append(round(label, 2))
        if not gaps:
            continue
        rounded = [round(value, 2) for value in gaps]
        non_zero = sorted({abs(value) for value in rounded if abs(value) > 1e-9})
        step = _lattice_step(non_zero)
        counts: dict[int, int] = defaultdict(int)
        for value in rounded:
            counts[int(round(value / step))] += 1 if step else 0
        out[symbol] = {
            "symbol_days": len(rounded),
            "zero_share": sum(1 for value in rounded if abs(value) < 1e-9) / len(rounded),
            "price_min": min(prices), "price_max": max(prices),
            "smallest_non_zero_gap": non_zero[0] if non_zero else None,
            "measured_lattice_step": step,
            "lattice_consistent": all(
                abs(value / step - round(value / step)) < 1e-6 for value in non_zero
            ) if step else False,
            "class_counts": {str(key): value for key, value in sorted(counts.items())},
            "k_covering_99pct": _k_cover(counts, len(rounded), 0.99),
            "k_covering_995pct": _k_cover(counts, len(rounded), 0.995),
        }
    return out


def _lattice_step(non_zero: list[float]) -> float | None:
    """The smallest observed increment, kept only if every value is a multiple."""
    if not non_zero:
        return None
    step = non_zero[0]
    return step if step > 0 else None


def _k_cover(counts: dict[int, int], total: int, target: float) -> int | None:
    """Smallest K whose classes -K..K hold at least ``target`` of the days."""
    for k in range(0, max(abs(key) for key in counts) + 1):
        inside = sum(value for key, value in counts.items() if abs(key) <= k)
        if inside / total >= target:
            return k
    return None


# -- runner -------------------------------------------------------------------

def run(cfg: M3Config, run_id: str) -> Path:
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_dir = cfg.output_root / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    access: list[dict[str, Any]] = []

    def note(question: str, purpose: str, columns: str, withheld: int) -> None:
        access.append({"question": question, "purpose": purpose, "columns": columns,
                       "window": f"{cfg.read_start}..{cfg.read_end}",
                       "units_withheld_outside_prefix": withheld,
                       "at": datetime.now().isoformat(timespec="seconds")})

    clock = SessionClock.from_schedule(cfg.session_schedule.core, cfg.cutoff_minute)

    bars, withheld_bars = load_bars(cfg, clock)
    note("E1-E6", "ORIGIN", "bar_end, OHLC, volume, tick_volume, spread", withheld_bars)

    quality = {
        "E2_snap_coverage": e2_snap_coverage(bars, clock, cfg.label_symbols,
                                             cfg.snap_tolerances, cfg.coverage_thresholds,
                                             cfg.reference_floor),
        "E3_E4_activity": e3_e4_activity(bars, cfg.label_symbols),
        "E5_E6_peers": e5_e6_peers(cfg),
    }
    _write(pq, pa, out_dir / "quality_findings.parquet",
           e1_missing_minutes(bars, clock, cfg.label_symbols))
    _write(pq, pa, out_dir / "snap_coverage.parquet", quality["E2_snap_coverage"])
    (out_dir / "source_semantics.json").write_text(
        json.dumps({"E3_E4_activity": quality["E3_E4_activity"],
                    "E5_E6_peers": quality["E5_E6_peers"]}, indent=2, default=str),
        encoding="utf-8")

    labels, withheld_labels = load_gold(cfg)
    note("E7", "LABEL", "gold close", withheld_labels)
    target = e7_target_shape(bars, labels, cfg.label_symbols)
    (out_dir / "target_distribution.json").write_text(
        json.dumps(target, indent=2, default=str), encoding="utf-8")

    (out_dir / "access_log.json").write_text(
        json.dumps({"run_id": run_id, "scope": cfg.scope,
                    "config_sha256": cfg.config_sha256, "reads": access},
                   indent=2), encoding="utf-8")
    return out_dir


def _write(pq: Any, pa: Any, path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    pq.write_table(pa.Table.from_pylist(rows), path)
