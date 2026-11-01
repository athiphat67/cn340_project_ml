"""Labels are built from verified actual afternoon opens, never inferred bars."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

import pandas as pd

from .contract import ContractError
from .data import KEY

REQUIRED = {*KEY, "open_pm", "close", "open_pm_verified", "close_verified",
            "open_pm_source", "close_source", "verification_evidence", "price_basis"}


def build_target(records: pd.DataFrame) -> pd.Series:
    """Up=1 iff official raw close > actual raw afternoon open; ties are 0.

    Verification fields are attestations that must reference source evidence;
    setting a flag is not independent proof. Exact Decimal comparison prevents
    a floating-point tolerance from changing the agreed target.
    """
    missing = REQUIRED - set(records)
    if missing:
        raise ContractError(f"Verified afternoon labels require: {sorted(missing)}")
    if records.empty:
        raise ContractError("No verified afternoon label records")
    if records[list(REQUIRED)].isna().any().any():
        raise ContractError("Null field in verified labels")
    if not set(records.symbol) <= {"ADVANC", "KBANK"}:
        raise ContractError("Unexpected label symbol")
    days = pd.to_datetime(records.trade_date, errors="raise")
    if days.dt.tz is not None:
        raise ContractError("Label trade_date must be a local date without timezone")
    if not days.eq(days.dt.normalize()).all():
        raise ContractError("Label trade_date must be a date at midnight")
    keys = records[KEY].copy()
    keys["trade_date"] = days
    if keys.duplicated(KEY).any():
        raise ContractError("Duplicate symbol/day in labels")
    for name in ("open_pm_verified", "close_verified"):
        if not records[name].map(lambda x: isinstance(x, bool) and x is True).all():
            raise ContractError(f"{name} must be explicitly verified")
    for name in ("open_pm_source", "close_source", "verification_evidence"):
        if not records[name].map(lambda x: isinstance(x, str) and bool(x.strip())).all():
            raise ContractError(f"Missing {name}")
    if not records.price_basis.eq("raw_unadjusted").all():
        raise ContractError("Both reference and close must be raw_unadjusted")
    labels = []
    for opening, closing in zip(records.open_pm, records.close):
        try:
            opening, closing = Decimal(str(opening)), Decimal(str(closing))
        except InvalidOperation as exc:
            raise ContractError("Invalid label price") from exc
        if not opening.is_finite() or not closing.is_finite() or min(opening, closing) <= 0:
            raise ContractError("Label prices must be finite and positive")
        labels.append(int(closing > opening))
    return pd.Series(labels, index=records.index, name="target_up", dtype="int8")
