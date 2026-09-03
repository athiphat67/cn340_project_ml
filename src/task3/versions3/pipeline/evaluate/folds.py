"""Pure fold and fit-block machinery for Task 3 v3 (protocol 03b section 6).

This module receives ordered eligible trading dates; it never reads a file or
writes an artifact.  The one-shot registry builder supplies date-only metadata,
and later model runners supply model-ready sample frames.
"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping, Sequence

import pandas as pd

from ..build.transforms import FitScope
from ..errors import ContractError

GATE_TIME_SPLIT = "T10-G4_TIME_SPLIT"
FOLD_STATUS_BUILT = "BUILT"
SCHEME = "expanding_walk_forward_forward_only"
REGIME_BREAK = date(2024, 3, 25)
K_FOLDS = 3
VALIDATION_DAYS = 170
FIT_BLOCK_DAYS = 22
DEPLOYMENT_GAP_DAYS = 22
LABEL_HORIZON_DAYS = 0
SAMPLE_SIZE_MULTIPLIER = 12
HARD_FEATURE_CAP = 48
S0 = "S0_SILVER_TRAIN"
S1 = "S1_GOLD_DEV"

FOLD_ROLES: tuple[str, ...] = (
    "within_regime_a",
    "regime_transfer_a_to_b",
    "within_regime_b",
)


@dataclass(frozen=True)
class AssertionResult:
    """One machine-checkable V1-V8 structural assertion."""

    assertion_id: str
    passed: bool
    expected: Any
    actual: Any
    first_bad_key: Any = None
    note: str = ""


def _iso(value: date) -> str:
    return value.isoformat()


def _day(value: Any, *, field: str) -> date:
    try:
        return value if isinstance(value, date) else date.fromisoformat(str(value))
    except ValueError as error:
        raise ContractError(
            "fold date is not ISO YYYY-MM-DD",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key=field,
            expected="YYYY-MM-DD",
            actual=value,
        ) from error


def _ordered_unique(values: Sequence[date], *, symbol: str) -> tuple[date, ...]:
    days = tuple(_day(value, field=f"{symbol}.trade_date") for value in values)
    if days != tuple(sorted(set(days))):
        raise ContractError(
            "eligible trading dates must be unique and chronological",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key=symbol,
            expected="strictly increasing unique dates",
            actual=[_iso(value) for value in days[:5]],
        )
    return days


def derive_purge_days(*, target_horizon_days: int) -> int:
    """Derive the purge from the cross-day label horizon (03b section 6.5)."""
    horizon = int(target_horizon_days)
    if horizon < 0:
        raise ContractError(
            "target horizon cannot be negative",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="target_horizon_days",
            expected=">= 0",
            actual=horizon,
        )
    return horizon


def target_derived_lookbacks(feature_registry: Any) -> tuple[int, ...]:
    """Read embargo-driving lookbacks from the feature registry, never IDs."""
    values: list[int] = []
    for feature in feature_registry.features:
        if not bool(feature.get("self_target_derived", False)):
            continue
        match = re.search(r"\d+", str(feature.get("lookback", "")))
        if match is None:
            raise ContractError(
                "target-derived feature has no trading-day lookback",
                gate_id=GATE_TIME_SPLIT,
                first_bad_key=str(feature.get("id")),
                expected="lookback containing an integer number of days",
                actual=feature.get("lookback"),
            )
        values.append(int(match.group(0)))
    if not values:
        raise ContractError(
            "feature registry has no target-derived lookback",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="self_target_derived",
            expected="at least one registered feature",
            actual=0,
        )
    return tuple(sorted(values))


def eligible_dates_from_registry(
    document: Mapping[str, Any],
    trading_dates_by_symbol: Mapping[str, Sequence[date]],
) -> dict[str, tuple[date, ...]]:
    """Apply the registry's S1 bounds and exclusions to date-only input metadata."""
    split = next(
        (entry for entry in document["splits"] if str(entry["split_id"]) == S1),
        None,
    )
    if split is None:
        raise ContractError(
            "split registry has no S1 development window",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key=S1,
            expected=S1,
            actual="missing",
        )
    start = _day(split["start_date"], field=f"{S1}.start_date")
    end = _day(split["end_date"], field=f"{S1}.end_date")
    excluded = {
        (str(entry["symbol"]), _day(entry["trade_date"], field="excluded_dates.trade_date"))
        for entry in document["excluded_dates"]
    }
    return {
        str(symbol): tuple(
            day
            for day in _ordered_unique(days, symbol=str(symbol))
            if start <= day <= end and (str(symbol), day) not in excluded
        )
        for symbol, days in sorted(trading_dates_by_symbol.items())
    }


def _shared_calendar(
    eligible_dates_by_symbol: Mapping[str, Sequence[date]],
) -> tuple[tuple[str, ...], tuple[date, ...]]:
    if not eligible_dates_by_symbol:
        raise ContractError(
            "fold generator received no symbols",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="symbols",
            expected="at least one symbol",
            actual=0,
        )
    symbols = tuple(sorted(str(symbol) for symbol in eligible_dates_by_symbol))
    calendars = {
        symbol: _ordered_unique(eligible_dates_by_symbol[symbol], symbol=symbol)
        for symbol in symbols
    }
    reference = calendars[symbols[0]]
    for symbol in symbols[1:]:
        if calendars[symbol] != reference:
            raise ContractError(
                "symbols do not share the S1 eligible calendar",
                gate_id=GATE_TIME_SPLIT,
                first_bad_key=symbol,
                expected={"symbol": symbols[0], "n": len(reference)},
                actual={"symbol": symbol, "n": len(calendars[symbol])},
            )
    return symbols, reference


def _policy(
    *, target_derived_lookbacks: Sequence[int], target_horizon_days: int
) -> dict[str, Any]:
    lookbacks = tuple(sorted(int(value) for value in target_derived_lookbacks))
    if not lookbacks or lookbacks[0] < 1:
        raise ContractError(
            "embargo derivation requires positive target-derived lookbacks",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="target_derived_lookbacks",
            expected="one or more positive integers",
            actual=list(lookbacks),
        )
    embargo = max(lookbacks)
    return {
        "scheme": SCHEME,
        "k_folds": K_FOLDS,
        "embargo_days": embargo,
        "purge_days": derive_purge_days(target_horizon_days=target_horizon_days),
        "fit_block_days": FIT_BLOCK_DAYS,
        "embargo_derivation": {
            "rule": "max trading-day lookback of self_target_derived features",
            "target_derived_lookbacks": list(lookbacks),
            "target_derived_max_lookback": embargo,
            "deployment_gap_days": DEPLOYMENT_GAP_DAYS,
        },
        "target_horizon_days": int(target_horizon_days),
        "sample_size": {
            "minimum_rows_per_feature": SAMPLE_SIZE_MULTIPLIER,
            "hard_feature_cap": HARD_FEATURE_CAP,
            "minimum_required_rows": SAMPLE_SIZE_MULTIPLIER * HARD_FEATURE_CAP,
        },
    }


def build_fold_section(
    eligible_dates_by_symbol: Mapping[str, Sequence[date]],
    *,
    s0_eligible_counts: Mapping[str, int],
    target_derived_lookbacks: Sequence[int],
    target_horizon_days: int = LABEL_HORIZON_DAYS,
) -> dict[str, Any]:
    """Derive the complete M6 section from eligible S0/S1 populations."""
    symbols, days = _shared_calendar(eligible_dates_by_symbol)
    if set(symbols) != {str(symbol) for symbol in s0_eligible_counts}:
        raise ContractError(
            "S0 counts and S1 calendars cover different symbols",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="s0_eligible_counts",
            expected=list(symbols),
            actual=sorted(str(symbol) for symbol in s0_eligible_counts),
        )
    policy = _policy(
        target_derived_lookbacks=target_derived_lookbacks,
        target_horizon_days=target_horizon_days,
    )
    embargo = int(policy["embargo_days"])
    regime_a = tuple(day for day in days if day < REGIME_BREAK)
    regime_b = tuple(day for day in days if day >= REGIME_BREAK)
    if len(regime_a) < VALIDATION_DAYS or len(regime_b) != 2 * VALIDATION_DAYS:
        raise ContractError(
            "S1 regime populations cannot produce the registered folds",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="S1.regimes",
            expected={"regime_a_min": VALIDATION_DAYS, "regime_b": 340},
            actual={"regime_a": len(regime_a), "regime_b": len(regime_b)},
        )

    validation = (
        regime_a[-VALIDATION_DAYS:],
        regime_b[:VALIDATION_DAYS],
        regime_b[VALIDATION_DAYS:],
    )
    positions = {day: index for index, day in enumerate(days)}
    fold_entries: list[dict[str, Any]] = []
    block_entries: list[dict[str, Any]] = []

    for fold_index, val_days in enumerate(validation, start=1):
        fold_id = f"F{fold_index}"
        first_position = positions[val_days[0]]
        train_stop = first_position - embargo
        if train_stop < 1:
            raise ContractError(
                "embargo leaves an empty fold training partition",
                gate_id=GATE_TIME_SPLIT,
                first_bad_key=fold_id,
                expected="at least one training day",
                actual=train_stop,
            )
        embargo_days = days[train_stop:first_position]
        fold_entries.append(
            {
                "fold_id": fold_id,
                "val_start": _iso(val_days[0]),
                "val_end": _iso(val_days[-1]),
                "n_val": len(val_days),
                "regime_a": sum(day < REGIME_BREAK for day in val_days),
                "regime_b": sum(day >= REGIME_BREAK for day in val_days),
                "embargo_start": _iso(embargo_days[0]),
                "embargo_end": _iso(embargo_days[-1]),
                "role": FOLD_ROLES[fold_index - 1],
            }
        )

        for block_index, start in enumerate(range(0, len(val_days), FIT_BLOCK_DAYS), start=1):
            predict = val_days[start : start + FIT_BLOCK_DAYS]
            predict_position = positions[predict[0]]
            train_stop = predict_position - embargo
            train_end = days[train_stop - 1]
            n_train_b = train_stop
            block_entries.append(
                {
                    "block_id": f"FB{fold_index}.{block_index}",
                    "fold_id": fold_id,
                    "predict_start": _iso(predict[0]),
                    "predict_end": _iso(predict[-1]),
                    "n_predict": len(predict),
                    "train_end": _iso(train_end),
                    "asof_ts": f"{_iso(train_end)}T23:59:59+07:00",
                    "n_train_model_a": {
                        symbol: n_train_b + int(s0_eligible_counts[symbol])
                        for symbol in symbols
                    },
                    "n_train_model_b": n_train_b,
                    "staleness_min": embargo + 1,
                    "staleness_max": embargo + len(predict),
                }
            )

    confirmation_train = days[:-embargo]
    confirmation_embargo = days[-embargo:]
    section = {
        "fold_status": FOLD_STATUS_BUILT,
        "policy": policy,
        "folds": fold_entries,
        "fit_blocks": block_entries,
        "confirmation": {
            "training_start": _iso(confirmation_train[0]),
            "training_end": _iso(confirmation_train[-1]),
            "n_train_model_b": len(confirmation_train),
            "n_train_model_a": {
                symbol: len(confirmation_train) + int(s0_eligible_counts[symbol])
                for symbol in symbols
            },
            "embargo_start": _iso(confirmation_embargo[0]),
            "embargo_end": _iso(confirmation_embargo[-1]),
            "evaluation_split": "S2_SEALED",
            "evaluation_start": "2025-08-26",
            "evaluation_end": "2026-08-25",
            "n_fits": 1,
            "required_order": ["confirm-predict", "lock-hash", "confirm-score"],
        },
        "deployment": {
            "training_cutoff": "2026-08-25",
            "prediction_split": "S4_BLIND",
            "n_fits": 1,
            "additional_embargo": 0,
        },
    }
    results = evaluate_assertions(section, eligible_dates_by_symbol)
    failed = next((result for result in results.values() if not result.passed), None)
    if failed is not None:
        raise ContractError(
            "generated fold section failed a structural assertion",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key=failed.first_bad_key or failed.assertion_id,
            expected=failed.expected,
            actual=failed.actual,
            context={"assertion_id": failed.assertion_id, "note": failed.note},
        )
    minimum_train = min(int(block["n_train_model_b"]) for block in block_entries)
    required = SAMPLE_SIZE_MULTIPLIER * HARD_FEATURE_CAP
    if minimum_train < required:
        raise ContractError(
            "smallest fit block violates the registered sample-size constraint",
            gate_id=GATE_TIME_SPLIT,
            first_bad_key="FB1.1.n_train_model_b",
            expected=f">= {required}",
            actual=minimum_train,
        )
    return section


def attach_fold_section(
    document: Mapping[str, Any],
    eligible_dates_by_symbol: Mapping[str, Sequence[date]],
    *,
    target_derived_lookbacks: Sequence[int],
    target_horizon_days: int = LABEL_HORIZON_DAYS,
) -> dict[str, Any]:
    """Return a split-registry document with its M6 section populated."""
    s0_counts = {
        str(symbol): int(per_split[S0]["n"])
        for symbol, per_split in document["counts"].items()
    }
    section = build_fold_section(
        eligible_dates_by_symbol,
        s0_eligible_counts=s0_counts,
        target_derived_lookbacks=target_derived_lookbacks,
        target_horizon_days=target_horizon_days,
    )
    output = deepcopy(dict(document))
    output.update(section)
    return output


def _dates_between(days: Sequence[date], start: Any, end: Any) -> tuple[date, ...]:
    left = _day(start, field="start")
    right = _day(end, field="end")
    return tuple(day for day in days if left <= day <= right)


def evaluate_assertions(
    section: Mapping[str, Any],
    eligible_dates_by_symbol: Mapping[str, Sequence[date]],
) -> dict[str, AssertionResult]:
    """Evaluate the registry-level evidence for V1-V8 without fitting a model."""
    try:
        symbols, days = _shared_calendar(eligible_dates_by_symbol)
    except ContractError as error:
        return {
            f"V{number}": AssertionResult(
                f"V{number}", False, error.expected, error.actual, error.first_bad_key
            )
            for number in range(1, 9)
        }
    policy = section.get("policy") or {}
    embargo = int(policy.get("embargo_days", -1))
    purge = int(policy.get("purge_days", -1))
    positions = {day: index for index, day in enumerate(days)}
    folds = list(section.get("folds") or [])
    blocks = list(section.get("fit_blocks") or [])

    v1_bad = next(
        (
            block["block_id"]
            for block in blocks
            if _day(block["train_end"], field="train_end")
            >= _day(block["predict_start"], field="predict_start")
        ),
        None,
    )
    expected_asof = {
        block["block_id"]: f'{block["train_end"]}T23:59:59+07:00'
        for block in blocks
    }
    v2_bad = next(
        (
            block["block_id"]
            for block in blocks
            if str(block.get("asof_ts")) != expected_asof[block["block_id"]]
        ),
        None,
    )
    v3_bad = next(
        (
            block["block_id"]
            for block in blocks
            if positions[_day(block["predict_start"], field="predict_start")]
            - positions[_day(block["train_end"], field="train_end")]
            != embargo + 1
        ),
        None,
    )
    declared_horizon = int(policy.get("target_horizon_days", -1))
    v4_bad = None if purge == declared_horizon else "policy.purge_days"
    v5_bad = next(
        (
            block["block_id"]
            for block in blocks
            if _day(block["train_end"], field="train_end")
            in _dates_between(days, block["predict_start"], block["predict_end"])
        ),
        None,
    )

    fold_validation = tuple(
        day
        for fold in folds
        for day in _dates_between(days, fold["val_start"], fold["val_end"])
    )
    block_predictions = tuple(
        day
        for block in blocks
        for day in _dates_between(days, block["predict_start"], block["predict_end"])
    )
    unique_predictions = set(block_predictions)
    v6_ok = (
        len(block_predictions) == 510
        and len(unique_predictions) == 510
        and unique_predictions == set(fold_validation)
    )
    fold_bounds = [
        (
            _day(fold["val_start"], field="val_start"),
            _day(fold["val_end"], field="val_end"),
        )
        for fold in folds
    ]
    v7_ok = (
        len(fold_bounds) == K_FOLDS
        and all(end < fold_bounds[index + 1][0] for index, (_, end) in enumerate(fold_bounds[:-1]))
        and all(start in positions and end in positions for start, end in fold_bounds)
    )
    v8_ok = len(symbols) >= 1 and all(
        tuple(_ordered_unique(eligible_dates_by_symbol[symbol], symbol=symbol)) == days
        for symbol in symbols
    )

    return {
        "V1": AssertionResult("V1", v1_bad is None, "train_end < predict_start", v1_bad, v1_bad),
        "V2": AssertionResult(
            "V2",
            v2_bad is None,
            "registry asof_ts is the declared latest artifact edge",
            v2_bad,
            v2_bad,
            "Learned artifact hashes are checked when M7 creates them.",
        ),
        "V3": AssertionResult("V3", v3_bad is None, embargo + 1, v3_bad, v3_bad),
        "V4": AssertionResult("V4", v4_bad is None, declared_horizon, purge, v4_bad),
        "V5": AssertionResult("V5", v5_bad is None, "disjoint train/predict dates", v5_bad, v5_bad),
        "V6": AssertionResult(
            "V6", v6_ok, "510 unique OOF dates with no gap or overlap", len(unique_predictions)
        ),
        "V7": AssertionResult("V7", v7_ok, "3 ordered S1 folds", fold_bounds),
        "V8": AssertionResult(
            "V8", v8_ok, "identical validation calendar for A/B and every symbol", list(symbols)
        ),
    }


def training_partition(
    frame: pd.DataFrame, block: Mapping[str, Any], *, model_variant: str
) -> pd.DataFrame:
    """Return the fit population for one symbol/block, excluding fallback rows."""
    variant = str(model_variant).upper()
    if variant not in {"A", "B"}:
        raise ContractError(
            "unknown history model variant",
            gate_id="T10-G3_FIT_SCOPE",
            first_bad_key=model_variant,
            expected=["A", "B"],
            actual=model_variant,
        )
    allowed_splits = {S1} if variant == "B" else {S0, S1}
    train_end = _day(block["train_end"], field="train_end")
    selected = frame.loc[
        frame["split_id"].astype(str).isin(allowed_splits)
        & frame["trade_date"].le(train_end)
        & frame["fallback_layer"].astype("int64").eq(1)
    ].copy()
    return selected.sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)


def prediction_partition(frame: pd.DataFrame, block: Mapping[str, Any]) -> pd.DataFrame:
    """Return every evaluation row in the block, including fallback rows."""
    start = _day(block["predict_start"], field="predict_start")
    end = _day(block["predict_end"], field="predict_end")
    selected = frame.loc[
        frame["split_id"].astype(str).eq(S1)
        & frame["trade_date"].between(start, end)
    ].copy()
    return selected.sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)


def fit_scope(
    frame: pd.DataFrame, block: Mapping[str, Any], *, model_variant: str
) -> FitScope:
    """Build the L2 transform guard from one real M6 training partition."""
    symbols = tuple(sorted(str(value) for value in frame["symbol"].unique()))
    if len(symbols) != 1:
        raise ContractError(
            "fit scope requires one symbol at a time",
            gate_id="T10-G3_FIT_SCOPE",
            first_bad_key="symbol",
            expected="one symbol",
            actual=list(symbols),
        )
    training = training_partition(frame, block, model_variant=model_variant)
    return FitScope(
        block_id=str(block["block_id"]),
        symbol=symbols[0],
        keys=frozenset(
            (str(row.symbol), row.trade_date) for row in training.itertuples(index=False)
        ),
        partition="train",
    )
