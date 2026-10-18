"""XD ledger -> per-target dividend amounts (decisions E3, E4).

`all_thb` is the full cash dividend of every XD event (label add-back, E3-b). `offset_thb` is the
part that may enter the prediction: an event counts only if its announcement date is known and is
strictly before the origin day t (E3-c, point-in-time). Events on the same XD date are summed.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd


def load_ledger(path: Path) -> pd.DataFrame:
    ledger = pd.read_csv(path)
    ledger["xd_date"] = pd.to_datetime(ledger["xd_date"]).dt.date
    announced = pd.to_datetime(ledger["announce_datetime"])
    ledger["announce_date"] = announced.dt.date.where(announced.notna(), None)
    return ledger


def amounts(ledger: pd.DataFrame, symbol: str, origins: list[date], targets: list[date]) -> pd.DataFrame:
    """Rows aligned with (origins, targets): `all_thb`, `offset_thb`, `flag_mismatch`.

    Raises if a ledger XD date up to the last target is not a target day, so an event can never
    silently fall off the evaluation grid. `flag_mismatch` counts rows whose recomputed
    point-in-time rule disagrees with the ledger's own `offset_usable` column.
    """
    events = ledger.loc[ledger["symbol"] == symbol]
    known = set(targets)
    missing = [d for d in events["xd_date"] if d <= max(targets) and d >= min(targets) and d not in known]
    if missing:
        raise ValueError(f"{symbol}: XD dates that are not target days: {missing}")
    by_target = {t: i for i, t in enumerate(targets)}
    out = pd.DataFrame({"all_thb": 0.0, "offset_thb": 0.0, "flag_mismatch": False}, index=range(len(targets)))
    for row in events.itertuples():
        if row.xd_date not in by_target:
            continue  # outside the development population
        i = by_target[row.xd_date]
        usable = row.announce_date is not None and row.announce_date < origins[i]
        out.loc[i, "all_thb"] += row.dividend_thb
        out.loc[i, "offset_thb"] += row.dividend_thb if usable else 0.0
        out.loc[i, "flag_mismatch"] |= bool(row.offset_usable) != bool(usable)
    return out
