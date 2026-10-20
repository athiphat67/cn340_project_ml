"""Task 3 v8.0 first check: are SETSMART daily bid/offer complete, when are they taken, how often is the close at one of them.

Descriptive only (no model, no target), README open questions 2-3. Reads the parsed SETSMART export and our 1m bars,
never past the v8 cutoff. Timing is inferred: a book snapshot after the closing auction must straddle the auction price
(bid <= close <= offer), while a snapshot before it should straddle the last continuous trade instead.

    .venv/bin/python -m src.task3.versions8.checks.v80_bid_offer_check --run-id v8-bidoffer-20261020-a
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline.data_phase import CUTOFF, ONE_MIN

SETSMART = Path("data/processed/setsmart_historical_trading/20260829T160000000000Z")
SYMBOLS = ("KBANK", "ADVANC")
DEV_END = date(2025, 8, 25)  # last row of the v5 development snapshot
# SET tick bands (price upper bound, tick); a price on a band's upper edge takes the next band's tick.
TICKS = ((2, 0.01), (5, 0.02), (10, 0.05), (25, 0.10), (100, 0.25), (200, 0.50), (400, 1.00), (np.inf, 2.00))


def tick_size(price: np.ndarray) -> np.ndarray:
    """SET tick of each price (same bands as versions3 `TICK_BANDS`)."""
    uppers = np.array([u for u, _ in TICKS])
    price = np.asarray(price, dtype=float)
    ticks = np.array([t for _, t in TICKS])[np.minimum(np.searchsorted(uppers, price, side="right"), len(TICKS) - 1)]
    return np.where(np.isnan(price), np.nan, ticks)


def load(symbol: str) -> pd.DataFrame:
    s = pd.read_parquet(SETSMART / f"{symbol}_Y.parquet",
                        columns=["trade_date", "prior", "close", "average", "bid", "offer", "benefit_sign"])
    s["trade_date"] = pd.to_datetime(s["trade_date"]).dt.date
    s = s[s["trade_date"] <= CUTOFF]
    for c in ("prior", "close", "average", "bid", "offer"):
        s[c] = s[c].astype(float)
    m = pd.read_parquet(next(ONE_MIN.glob(f"{symbol}_1M_*.parquet")), columns=["trade_date", "close", "session"],
                        filters=[("trade_date", "<=", CUTOFF)])
    m["close"] = m["close"].astype(float)
    atc = m[m["session"] == "closing_label"].groupby("trade_date")["close"].last().rename("atc_1m")
    last = m[m["session"] == "afternoon"].groupby("trade_date")["close"].last().rename("last_continuous")
    return s.join(atc, on="trade_date").join(last, on="trade_date")


def share(mask: pd.Series) -> float:
    return round(float(mask.mean()), 4)


def summarize(d: pd.DataFrame) -> dict:
    eq = lambda a, b: np.isclose(d[a], d[b], atol=1e-6)
    tick = tick_size(d["bid"].to_numpy())
    spread_ticks = np.round((d["offer"] - d["bid"]).to_numpy() / tick, 6)
    has_last = d["last_continuous"].notna()
    lc = d[has_last]
    return {
        "days": len(d),
        "close_at_bid": share(eq("close", "bid")),
        "close_at_offer": share(eq("close", "offer")),
        "close_strictly_inside": share((d["close"] > d["bid"] + 1e-6) & (d["close"] < d["offer"] - 1e-6)),
        "close_outside": share((d["close"] < d["bid"] - 1e-6) | (d["close"] > d["offer"] + 1e-6)),
        "last_continuous_inside_or_at": share((lc["last_continuous"] >= lc["bid"] - 1e-6) & (lc["last_continuous"] <= lc["offer"] + 1e-6)),
        "last_continuous_equals_close": share(np.isclose(lc["last_continuous"], lc["close"], atol=1e-6)),
        "spread_ticks": {str(k): v for k, v in pd.Series(spread_ticks).value_counts(normalize=True).round(4).sort_index().items()},
        "half_spread_pct_median": round(float(np.median((d["offer"] - d["bid"]) / (d["offer"] + d["bid"]))) * 100, 4),
    }


def check(symbol: str) -> dict:
    d = load(symbol)
    prior_vs_prev = np.isclose(d["prior"].iloc[1:].to_numpy(), d["close"].iloc[:-1].to_numpy(), atol=1e-6)
    with_atc = d[d["atc_1m"].notna()]
    years = pd.to_datetime(d["trade_date"]).dt.year
    return {
        "coverage": {
            "first": str(d["trade_date"].min()), "last": str(d["trade_date"].max()), "days": len(d),
            "null_bid": int(d["bid"].isna().sum()), "null_offer": int(d["offer"].isna().sum()),
            "bid_ge_offer": int((d["bid"] >= d["offer"]).sum()),
            "one_minute_days_missing_here": sorted(str(x) for x in
                set(load_days(symbol, d["trade_date"].min())) - set(d["trade_date"])),
        },
        "adjustment": {
            "close_equals_1m_atc": share(np.isclose(with_atc["close"], with_atc["atc_1m"], atol=1e-6)),
            "days_with_1m_atc": len(with_atc),
            "prior_equals_previous_close": round(float(prior_vs_prev.mean()), 4),
            "prior_differs_on_xd": int((~prior_vs_prev & (d["benefit_sign"].iloc[1:] == "XD").to_numpy()).sum()),
        },
        "all": summarize(d),
        "dev_to_2025_08_25": summarize(d[d["trade_date"] <= DEV_END]),
        "by_year": {int(y): summarize(g) for y, g in d.groupby(years)},
    }


def load_days(symbol: str, start: date) -> list[date]:
    m = pd.read_parquet(next(ONE_MIN.glob(f"{symbol}_1M_*.parquet")), columns=["trade_date"],
                        filters=[("trade_date", ">=", start), ("trade_date", "<=", CUTOFF)])
    return list(pd.to_datetime(m["trade_date"]).dt.date.unique())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    out = Path("artifacts/task3/v8") / args.run_id / "v80_bid_offer_check"
    out.mkdir(parents=True, exist_ok=False)
    result = {s: check(s) for s in SYMBOLS}
    (out / "summary.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
