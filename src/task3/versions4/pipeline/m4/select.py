"""The selector: inner CV, the two phases, and the rule that picks a winner.

Everything here happens inside the training pool of one fit block. No function
in this module can see the days it is about to predict, which is what makes the
outer numbers an estimate of the procedure rather than of a hand-picked spec
(HYPOTHESES.md section 1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np

from ..m2.dataset import Dataset, Row
from ..m2.evaluate import round_half_even
from ..m2.features import FAMILIES, FEATURE_SETS
from . import models

#: Which V-number owns which registered feature set (m4_specs.json D2).
SET_CANDIDATE = {"FS2": "V01", "FS3": "V02", "FS4": "V03", "FS5": "V04", "FS6": "V05",
                 "FS7": "V06", "FS8": "V07", "FS9": "V08", "FS10": "V09",
                 "FS1": "CTRL_FS1", "FSQ": "CTRL_FSQ"}

#: The family each membership unit adds to FS10, and the set whose score qualifies it.
FS10_UNITS = {"F2": "FS2", "F3": "FS3", "F4A": "FS5", "F4B": "FS6",
              "F4C": "FS7", "F4D": "FS8", "F4E": "FS9"}

REFERENCE_PAIR = ("RIDGE", "ET_ENS5")
BASELINES = ("B0_RW", "B1_DRIFT", "B2_OLS_F0")

#: Phase B order. V10-V12 settle their grids first because V13 draws its
#: magnitude model from them, and V16 averages whatever is already scored.
PHASE_B_ORDER = ("V10", "V11", "V12", "V13", "V14", "V15", "V16")

#: Tie-break key 5 (m4_specs.json D4) — fixed before any result exists.
REGISTRATION_ORDER = ("B0_RW", "B1_DRIFT", "B2_OLS_F0", "RIDGE", "ET_ENS5",
                      "CTRL_FS1", "CTRL_FSQ",
                      "V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08", "V09",
                      "V10", "V11", "V12", "V13", "V14", "V15", "V16")


@dataclass(frozen=True)
class Entry:
    entry_id: str
    candidate: str
    spec: str
    feature_set: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Scored:
    entry: Entry
    rmse: float
    mae: float
    rounding: str
    by_variant: dict[str, float]
    gap_hat: np.ndarray
    n_features: int
    spread: float
    fallbacks: list[str] = field(default_factory=list)
    names: tuple[str, ...] = ()          # the set this entry meant to use
    context_patch: dict[str, Any] = field(default_factory=dict)

    def key(self) -> tuple:
        """m4_specs.json D4 tie_break, in order."""
        order = (REGISTRATION_ORDER.index(self.entry.candidate)
                 if self.entry.candidate in REGISTRATION_ORDER else len(REGISTRATION_ORDER))
        return (round(self.rmse, 12), round(self.mae, 12), self.n_features, self.spread, order)


def cap(n_train: int) -> int:
    """m4_specs.json D1 — the largest feature set this fit may carry."""
    return n_train // 12


def inner_segments(pool: Sequence[Row], segments: int,
                   length: int) -> list[tuple[list[Row], list[Row]]]:
    """The last ``segments * length`` rows of the pool, each training on its past."""
    if len(pool) <= segments * length:
        return []
    out = []
    for index in range(segments):
        stop = len(pool) - (segments - index - 1) * length
        out.append((list(pool[:stop - length]), list(pool[stop - length:stop])))
    return out


class Catalog:
    """Feature names that exist for one symbol (F2 is KBANK only, FR-10)."""

    def __init__(self, dataset: Dataset, symbol: str) -> None:
        row = next((item for item in dataset.symbol_rows(symbol) if item.scorable), None)
        self.available = set(row.features) if row else set()

    def names(self, members: Sequence[str]) -> tuple[str, ...]:
        return tuple(name for name in members if name in self.available)

    def of_set(self, feature_set: str, fs10: Sequence[str] = ()) -> tuple[str, ...]:
        if feature_set == "FS10":
            return tuple(fs10)
        return self.names(FEATURE_SETS[feature_set])


# ----------------------------------------------------------------- one scoring

def prices(rows: Sequence[Row], gap: np.ndarray, tick: float | None) -> np.ndarray:
    """Origin plus the predicted gap, rounded the way S25 rounds everything."""
    if tick is not None:
        gap = tick * np.round(gap / tick) + 0.0  # +0.0 clears numpy's negative zero
    origins = np.asarray([row.origin for row in rows], dtype=float)
    return np.asarray([round_half_even(value) for value in origins + gap], dtype=float)


def _truth(rows: Sequence[Row]) -> np.ndarray:
    return np.asarray([row.label_gold for row in rows], dtype=float)


def fit_one(entry: Entry, names: Sequence[str], train: Sequence[Row],
            catalog: Catalog, context: dict[str, Any]) -> tuple[models.Fitted, list[str]]:
    """Fit an entry on one pool, falling back to FS1 when the D1 cap bites."""
    marks: list[str] = []
    if len(names) > cap(len(train)):
        names = catalog.of_set("FS1")
        marks.append("SAMPLE_SIZE_CAP")
    return models.fit(entry.spec, entry.params, names, train, context), marks


def score(entry: Entry, segments: Sequence[tuple[list[Row], list[Row]]],
          names: Sequence[str], catalog: Catalog, context: dict[str, Any],
          tick: float) -> Scored:
    """Pooled RMSE of the 2-decimal price over the inner segments, both roundings."""
    gaps, truth, held_rows, marks, spreads = [], [], [], [], []
    for train, held in segments:
        fitted, fallbacks = fit_one(entry, names, train, catalog, context)
        marks.extend(fallbacks)
        gaps.append(np.asarray(fitted.predict(held), dtype=float))
        truth.append(_truth(held))
        held_rows.extend(held)
        if fitted.spread is not None:
            spreads.append(float(np.mean(fitted.spread(held))))
    gap, true = np.concatenate(gaps), np.concatenate(truth)

    variants, errors = {}, {}
    for label, step in (("none", None), ("tick", tick)):
        error = prices(held_rows, gap, step) - true
        variants[label] = float(np.sqrt((error ** 2).mean()))
        errors[label] = error
    rounding = min(variants, key=lambda key: (variants[key], key != "none"))
    return Scored(entry, variants[rounding], float(np.abs(errors[rounding]).mean()),
                  rounding, variants, gap, len(names),
                  float(np.mean(spreads)) if spreads else 0.0, sorted(set(marks)),
                  tuple(names))


# -------------------------------------------------------------------- phase A

def phase_a_entries(sets: Sequence[str], spec_params: dict[str, Any]) -> list[Entry]:
    return [Entry(f"{SET_CANDIDATE[name]}/{name}/{model}", SET_CANDIDATE[name], model,
                  name, spec_params[model])
            for name in sets for model in REFERENCE_PAIR]


def fs10_members(pass1: Sequence[Scored], catalog: Catalog, margin: float,
                 limit: int) -> tuple[str, ...]:
    """FS1 plus every family that beat FS1 on the inner CV, stopping at the cap."""
    def best(feature_set: str) -> float:
        scores = [item.rmse for item in pass1 if item.entry.feature_set == feature_set]
        return min(scores) if scores else float("inf")

    base = best("FS1")
    ranked = sorted((best(feature_set), family)
                    for family, feature_set in FS10_UNITS.items()
                    if best(feature_set) < base - margin)
    members = list(catalog.of_set("FS1"))
    for _, family in ranked:
        addition = [name for name in catalog.names(FAMILIES[family]) if name not in members]
        if len(members) + len(addition) <= limit:
            members.extend(addition)
    return tuple(members)


# -------------------------------------------------------------------- phase B

def magnitude_pool(chosen: dict[str, Scored], spec_params: dict[str, Any]
                   ) -> list[tuple[str, dict[str, Any]]]:
    """V13's candidate magnitude models: the reference pair plus V10-V12 as tuned."""
    pool = [(name, spec_params[name]) for name in REFERENCE_PAIR]
    for name in ("V10", "V11", "V12"):
        if name in chosen:
            pool.append((name, chosen[name].entry.params))
    return pool


def select_magnitude(pool: Sequence[tuple[str, dict[str, Any]]],
                     segments: Sequence[tuple[list[Row], list[Row]]], names, catalog,
                     context, tick: float) -> tuple[str, dict[str, Any]]:
    """Chosen on the same inner CV, scored on the moving days only (D3 V13)."""
    moving = []
    for train, held in segments:
        kept_train = [row for row in train if round_half_even(row.y_train) != 0.0]
        kept_held = [row for row in held if round_half_even(row.y) != 0.0]
        if kept_train and kept_held:
            moving.append((kept_train, kept_held))
    if not moving:
        return pool[0]
    scored = [(score(Entry(f"MAG/{spec}", "MAGNITUDE", spec, "SET", params),
                     moving, names, catalog, context, tick), (spec, params))
              for spec, params in pool]
    return min(scored, key=lambda item: item[0].key())[1]


def ensemble(members: Sequence[Scored], rows: Sequence[Row], tick: float,
             candidate: str = "V16") -> Scored:
    """V16 — the equal-weight mean of entries already scored in this block."""
    gap = np.mean([item.gap_hat for item in members], axis=0)
    truth = _truth(rows)
    variants, errors = {}, {}
    for label, step in (("none", None), ("tick", tick)):
        error = prices(rows, gap, step) - truth
        variants[label] = float(np.sqrt((error ** 2).mean()))
        errors[label] = error
    rounding = min(variants, key=lambda key: (variants[key], key != "none"))
    entry = Entry(candidate, candidate, candidate, "MIX",
                  {"members": [item.entry.entry_id for item in members]})
    return Scored(entry, variants[rounding], float(np.abs(errors[rounding]).mean()),
                  rounding, variants, gap,
                  int(np.mean([item.n_features for item in members])), 0.0, [], ())
