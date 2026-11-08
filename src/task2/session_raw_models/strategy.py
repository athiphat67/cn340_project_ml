"""Simulate one continuous long-or-cash position from two daily signals."""

from __future__ import annotations

import numpy as np
import pandas as pd


SESSION_ORDER = {"morning": 0, "afternoon": 1}


def simulate(prices: pd.DataFrame, predictions: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Trade exact session opens and value any remaining shares at the final close."""
    keys = ["date", "session"]
    timeline = prices.merge(predictions[keys + ["up"]], on=keys, how="left", validate="one_to_one")
    if timeline["up"].notna().sum() != len(predictions):
        raise ValueError("Each prediction needs a matching session")
    order = timeline["session"].map(SESSION_ORDER)
    if order.isna().any():
        raise ValueError("Unexpected session in timeline")
    timeline = timeline.assign(order=order).sort_values(["date", "order"])
    first, last = timeline.iloc[0], timeline.iloc[-1]
    days = (pd.Timestamp(last.date) - pd.Timestamp(first.date)).days
    if days <= 0 or first.session != "morning" or last.session != "afternoon":
        raise ValueError("Expected a period from a morning open to an afternoon close")
    if not np.isfinite([first.open, last.close]).all() or min(first.open, last.close) <= 0:
        raise ValueError("Missing exact first open or final close for buy-and-hold")

    cash, units = 1.0, 0.0
    trades = []
    for row in timeline.itertuples(index=False):
        if pd.isna(row.up):
            continue
        if not np.isfinite(row.open) or row.open <= 0:
            raise ValueError(f"Missing exact opening price for {row.date} {row.session}")
        if row.up and units == 0:
            units, cash = cash / row.open, 0.0
            trades.append((row.date, row.session, "buy", row.open, units, cash))
        elif not row.up and units > 0:
            cash, units = units * row.open, 0.0
            trades.append((row.date, row.session, "sell", row.open, units, cash))
    if units > 0:
        cash, units = units * last.close, 0.0
        trades.append((last.date, "final_close", "sell", last.close, units, cash))

    hold = last.close / first.open
    strategy_xirr, hold_xirr = cash ** (365 / days) - 1, hold ** (365 / days) - 1
    return {
        "start": first.date, "end": last.date, "elapsed_days": days,
        "gross_return": float(cash - 1), "buy_and_hold_gross_return": float(hold - 1),
        "gross_xirr": float(strategy_xirr), "buy_and_hold_gross_xirr": float(hold_xirr),
        "beat_buy_and_hold": bool(strategy_xirr > hold_xirr),
        "round_trips": sum(trade[2] == "buy" for trade in trades),
        "signals": len(predictions), "available_slots": len(timeline),
    }, pd.DataFrame(trades, columns=["date", "session", "side", "price", "units_after", "cash_after"])
