"""Close-corroboration diagnostic — measured, never used to choose a population.

M1 compared the last bar of the day with the official daily close and the owner
dispositioned the 13 symbol-days that disagreed (S27). That comparison needs two
things the scoring population may never depend on: a bar recorded *after* the
cutoff, and the label itself. Letting it pick which days are scored would let
the answer choose the exam questions, so M2 does not apply it.

What it may do is say how dirty the validation window is. This module runs on
its own, with its own read plan, and writes its own file. Nothing it produces
re-enters the feature build, the fit or the metric panel — the run report is
written before this ever runs, and no code path reads its output.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from ..audit.reader import open_unit, plan_read
from ..snapshot.spec import SnapshotError
from .config import M2Config
from .frames import _float, load_labels

#: The tolerance M1 used for the same comparison (S26 item 3).
TOLERANCE_THB = 0.01


def close_corroboration(cfg: M2Config) -> dict[str, Any]:
    """Count validation days whose last bar disagrees with the official close."""
    plan = plan_read(cfg, "STRUCTURE")
    if not hasattr(plan, "units"):
        raise SnapshotError("reader", "the read plan was refused", detail=str(plan))

    last_bar: dict[tuple[str, date], tuple[int, float]] = {}
    for unit in plan.units:
        if unit.symbol not in cfg.label_symbols:
            continue
        fold = cfg.folds.fold_of(unit.trade_date)
        if fold is None:
            continue  # the diagnostic speaks about the validation window only
        for row in open_unit(plan, unit.unit_id).to_pylist():
            minute = row["bar_end"].hour * 60 + row["bar_end"].minute
            close = _float(row["close"])
            key = (unit.symbol, unit.trade_date)
            if close is not None and minute > last_bar.get(key, (-1, 0.0))[0]:
                last_bar[key] = (minute, close)

    gold = load_labels(cfg, "gold")
    counts: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"days": 0, "matched": 0, "disagreed": 0, "no_last_bar": 0, "dates": []})
    for (symbol, day), close in sorted(gold.items()):
        fold = cfg.folds.fold_of(day)
        if fold is None or symbol not in cfg.label_symbols:
            continue
        entry = counts[f"{symbol}/{fold}"]
        entry["days"] += 1
        record = last_bar.get((symbol, day))
        if record is None:
            entry["no_last_bar"] += 1
        elif abs(record[1] - close) <= TOLERANCE_THB:
            entry["matched"] += 1
        else:
            entry["disagreed"] += 1
            entry["dates"].append(day.isoformat())

    for entry in counts.values():
        entry["disagreement_rate"] = (entry["disagreed"] / entry["days"]) if entry["days"] else None
    return {
        "diagnostic": "close_corroboration",
        "tolerance_thb": TOLERANCE_THB,
        "scope": "validation folds only",
        "reads": "both cutoff partitions, because the last bar of the day is after the cutoff",
        "use": "reported so a reader knows how much of the scored window carries a "
               "bar/label disagreement. It selects nothing: no day is added to or removed "
               "from any scoring population on the strength of this file.",
        "by_symbol_fold": dict(counts),
    }


def write(cfg: M2Config, target: Path) -> Path:
    report = close_corroboration(cfg)
    path = Path(target) / "close_corroboration.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True),
                    encoding="utf-8")
    return path
