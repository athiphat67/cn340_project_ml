"""Task 3 v8 features known at the cutoff of day t (DATA_SPEC §2, §4, K19, K01).

Every column here is a function of rows with trade_date <= t only (rolling windows look back, nothing shifts
forward); the day-t row of a stored feature must not change if anything after day t's cutoff is altered (T1).
Cutoff A = official close of day t prints; B = 17:00, which adds only the post-close futures move.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

N0 = ["r_cc", "r_on", "r_day", "atc_jump", "lrv_d", "lrv_w", "lrv_m", "range", "r_5d", "vol_z"]
def _log(x: pd.Series) -> pd.Series:
    return np.log(x.where(x > 0))


def n0(base: pd.DataFrame, delta: int) -> pd.DataFrame:
    """The 10 base features at bar interval Δ. NaN where a day or a window is incomplete (no filling).
    Returns across an XD day add the dividend back, as the label does, so r_5d is log(A_t/A_{t-5}) of a
    dividend-reinvested price."""
    ok = base["day_ok"]
    c_prev = base["C"].shift()
    f = pd.DataFrame(index=base.index)
    f["r_cc"] = np.log((base["C"] + base["D"]) / c_prev)
    f["r_on"] = np.log((base["O"] + base["D"]) / c_prev)
    f["r_day"] = np.log(base["P_last"] / base["O"])
    f["atc_jump"] = np.log(base["C"] / base["P_last"])
    rv = base[f"rv_{delta}"].where(base["cont_ok"])   # RV uses continuous trading only: a missing ATC bar does not spoil it
    f["lrv_d"] = _log(rv)
    f["lrv_w"] = _log(rv.rolling(5, min_periods=5).mean())
    f["lrv_m"] = _log(rv.rolling(22, min_periods=22).mean())
    f["range"] = np.log(base["H"] / base["L"])
    f["r_5d"] = f["r_cc"].rolling(5, min_periods=5).sum()
    logv = _log(base["volume_cont"].where(base["cont_ok"]))   # continuous-trading volume: independent of the ATC bar
    f["vol_z"] = logv - logv.shift().rolling(20, min_periods=20).mean()
    return f.where(ok)


def orderbook(base: pd.DataFrame, setsmart: pd.DataFrame) -> pd.DataFrame:
    """v8.0: where the official close sits in the book left after the closing auction (S5, point-in-time per L08).
    No spread feature: the spread is 1 tick on all usable days except 6 of ADVANC's (DECISIONS open question 8, dropped 2026-10-20)."""
    s = setsmart.set_index("trade_date").reindex(base.index)
    f = pd.DataFrame(index=base.index)
    f["close_side"] = np.where(s["bid"].isna() | s["offer"].isna(), np.nan,
                               np.where(np.isclose(base["C"], s["bid"]), 1.0, np.where(np.isclose(base["C"], s["offer"]), -1.0, 0.0)))
    return f.where(base["day_ok"])


def post_close(base: pd.DataFrame, futures: pd.DataFrame) -> pd.DataFrame:
    """v8.3: S501! move between 16:45 and 16:55 (cutoff B only)."""
    s = futures.set_index("trade_date").reindex(base.index)
    return pd.DataFrame({"fut_post": s["post_close_logret"]}).where(base["day_ok"])


def build(base: pd.DataFrame, delta: int, cutoff: str, setsmart: pd.DataFrame | None = None,
          futures: pd.DataFrame | None = None, orderbook_known_at_close: bool = False) -> pd.DataFrame:
    """Features of every day at the given cutoff. `futures` is ignored at cutoff A. The order-book fields are emitted
    only when `orderbook_known_at_close` (L08 confirmed) and setsmart rows are supplied."""
    if cutoff not in ("A", "B"):
        raise ValueError("cutoff must be 'A' or 'B'")
    parts = [n0(base, delta)]
    if setsmart is not None and orderbook_known_at_close:
        parts.append(orderbook(base, setsmart))
    if cutoff == "B" and futures is not None:
        parts.append(post_close(base, futures))
    return pd.concat(parts, axis=1)


def build_wide(base: pd.DataFrame, deltas: list[int], cutoff: str, **kw) -> pd.DataFrame:
    """All features at the cutoff for every Δ: Δ-free columns once, `lrv_d/w/m` once per Δ as `lrv_d_5` etc."""
    first = build(base, deltas[0], cutoff, **kw)
    lrv = [c for c in N0 if c.startswith("lrv_")]
    out = first.drop(columns=lrv)
    for d in deltas:
        part = n0(base, d)[lrv]
        out = out.join(part.rename(columns={c: f"{c}_{d}" for c in lrv}))
    return out
