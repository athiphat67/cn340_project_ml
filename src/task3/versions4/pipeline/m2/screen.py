"""E8/E9 — the feature screen of EDA_SCOPE.md, run on the training prefix only.

E8 asks whether each newly registered formula computes often enough and varies
enough to be worth a column. E9 asks whether it duplicates something FS1
already carries. Neither question touches ``y``: this module reads the feature
matrix and nothing else, so a feature can never be admitted or dropped here for
agreeing with the answer (EDA_SCOPE.md §5 item 2).

The verdicts are advisory. A family entered the M3 registry on mechanism, and
only the owner removes it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .config import M2Config
from .dataset import build_dataset
from .features import F3, F4, F4Q, FEATURE_SETS, SNAP_REPLACES

#: |r| at or above this is reported as a duplicate candidate (EDA_SCOPE.md §87).
DUPLICATE_R = 0.90

#: Below this share of rows computed without imputation, a column is called
#: thin. It is the same 20% ceiling FEATURES.md §9 already reports against.
THIN_COMPUTED = 0.80


def _stats(column: np.ndarray, imputed: int) -> dict[str, Any]:
    rows = int(column.size)
    computed = rows - imputed
    return {
        "rows": rows,
        "computed": computed,
        "computed_rate": round(computed / rows, 4) if rows else 0.0,
        "distinct": int(np.unique(column).size),
        "std": float(np.std(column, ddof=1)) if rows > 1 else 0.0,
        "min": float(column.min()) if rows else None,
        "p50": float(np.median(column)) if rows else None,
        "max": float(column.max()) if rows else None,
    }


def screen(cfg: M2Config) -> dict[str, Any]:
    """Descriptive statistics (E8) and FS1 correlations (E9), per symbol."""
    data = build_dataset(cfg)
    base = list(FEATURE_SETS["FS1"]) + [name for name in F3 if name not in FEATURE_SETS["FS1"]]
    new = list(F4 + F4Q)
    # The originals the snap replaces are screened too, on the same rows: the
    # k=1 claim is only checkable when both sides are measured on one window.
    originals = list(SNAP_REPLACES)

    out: dict[str, Any] = {
        # The gate that actually bit, not the planner's snapshot span.
        "read_window": {"start": cfg.dev_start.isoformat(), "end": cfg.read_end.isoformat(),
                        "planner_span_end": cfg.dev_end.isoformat()},
        "coverage_rule": cfg.coverage_rule,
        "target_was_read": False,
        "symbols": {},
    }
    for symbol in cfg.label_symbols:
        rows = [row for row in data.symbol_rows(symbol) if row.scorable]
        if not rows:
            continue
        columns = {name: np.asarray([row.features[name] for row in rows], dtype=float)
                   for name in base + new + originals if name in rows[0].features}
        imputed = {name: sum(1 for row in rows if name in row.reasons) for name in columns}
        reasons: dict[str, dict[str, int]] = {}
        for row in rows:
            for name, reason in row.reasons.items():
                if name in new:
                    reasons.setdefault(name, {})[reason] = \
                        reasons.setdefault(name, {}).get(reason, 0) + 1

        e8 = {name: {**_stats(columns[name], imputed[name]),
                     "reasons": reasons.get(name, {})}
              for name in new if name in columns}
        e9: list[dict[str, Any]] = []
        for name in new:
            if name not in columns or np.std(columns[name]) == 0.0:
                continue
            for other in base:
                if other not in columns or np.std(columns[other]) == 0.0:
                    continue
                r = float(np.corrcoef(columns[name], columns[other])[0, 1])
                if abs(r) >= DUPLICATE_R:
                    e9.append({"new": name, "existing": other, "r": round(r, 4)})

        flags = {
            "zero_variance": sorted(name for name in e8 if e8[name]["std"] == 0.0),
            "thin": sorted(name for name in e8
                           if e8[name]["computed_rate"] < THIN_COMPUTED),
            "near_duplicate": sorted({item["new"] for item in e9}),
        }
        snap = {new_id: {"snapped": e8[new_id]["computed_rate"],
                         "original": round(1 - imputed[old] / len(rows), 4)}
                for old, new_id in SNAP_REPLACES.items()
                if new_id in e8 and old in imputed}
        out["symbols"][symbol] = {"rows": len(rows), "E8": e8,
                                  "E9": sorted(e9, key=lambda item: -abs(item["r"])),
                                  "snap_vs_original": snap, "flags": flags}
    return out


def write(cfg: M2Config, run_id: str) -> Path:
    target = cfg.output_root / run_id
    target.mkdir(parents=True, exist_ok=True)
    report = screen(cfg)
    report["run_id"] = run_id
    report["config_sha256"] = cfg.config_sha256
    report["written_at"] = datetime.now(timezone.utc).isoformat()
    path = target / "feature_screen.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    return path
