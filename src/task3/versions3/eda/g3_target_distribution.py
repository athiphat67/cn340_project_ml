"""G3 - Target distribution, Zone A ONLY (docs/04 section 6, E3.1-E3.5).
Zone A = S0_SILVER_TRAIN (universe start -> 2020-12-30) + S1 training-only
prefix (2021-01-04 -> 2023-07-13). Every function here must assert
trade_date <= ZONE_A_END before touching P/L values (plan section 6).
"""
from __future__ import annotations

from datetime import date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats as sps

import common as c
from g1_cutoff_mechanics import build_daily_mechanics
from g2_label_basis import _xd_tables


def zone_a_assert(daily: pd.DataFrame) -> pd.DataFrame:
    z = daily[daily["trade_date"] <= c.ZONE_A_END].copy()
    assert (z["trade_date"] <= c.ZONE_A_END).all(), "Zone A violation: trade_date beyond 2023-07-13"
    return z


def intraday_rv(day_bars: pd.DataFrame, c_t: pd.Timestamp) -> float:
    core = day_bars[
        (day_bars["session"].isin(["morning", "afternoon", "intermission"]))
        & (day_bars["bar_end"] <= c_t)
    ].sort_values("bar_end")
    if core.shape[0] < 3:
        return np.nan
    logret = np.log(core["close"].values[1:] / core["close"].values[:-1])
    return float(np.sum(logret**2))


def build_zone_a_target_table(symbol: str) -> pd.DataFrame:
    bars = c.load_10m(symbol)
    labels = c.load_labels()
    lab = labels[labels["symbol"] == symbol][["trade_date", "close"]].rename(columns={"close": "P"})

    daily = build_daily_mechanics(bars)
    daily = zone_a_assert(daily)

    rv = []
    for trade_date, day_bars in bars[bars["trade_date"].isin(daily["trade_date"])].groupby("trade_date"):
        row = daily[daily["trade_date"] == trade_date]
        if row.empty:
            continue
        c_t = row["c_t"].iloc[0]
        rv.append({"trade_date": trade_date, "intraday_rv": intraday_rv(day_bars, c_t)})
    rv_df = pd.DataFrame(rv)

    t = daily.merge(lab, on="trade_date", how="inner").merge(rv_df, on="trade_date", how="left")
    t["y"] = t["P"] - t["L_close"]
    t["g"] = np.log(t["P"] / t["L_close"])
    t["era"] = np.where(t["trade_date"] <= c.S0_END, "Silver_S0", "Gold_S1_prefix")

    benefit_sign, yahoo, benefit_dates, yahoo_amount = _xd_tables(c.load_ca_ledger())
    is_xd_dates = benefit_dates | set(yahoo_amount.keys())
    xd_set = {date.fromisoformat(d) for (s, d) in is_xd_dates if s == symbol}
    t["is_xd"] = t["trade_date"].isin(xd_set)

    # E4 days: the session ended before its published close with nothing
    # published in advance. They are excluded from the model population and are
    # reported here as their own slice (protocol 3.6 E4, 4.5).
    t["unscheduled_early_close"] = t["unscheduled_early_close"].astype(bool)

    assert (t["trade_date"] <= c.ZONE_A_END).all()
    return t


def e31_distribution(symbol: str, t: pd.DataFrame) -> dict:
    def stats_block(sub: pd.DataFrame) -> dict:
        y = sub["y"].dropna()
        if y.empty:
            return {}
        return {
            "n": int(y.shape[0]),
            "mean": round(float(y.mean()), 5),
            "sd": round(float(y.std()), 5),
            "skew": round(float(sps.skew(y)), 4),
            "kurtosis_excess": round(float(sps.kurtosis(y)), 4),
            "pct_y_eq_0": round(100 * float((y == 0).mean()), 2),
        }

    out = {"all": stats_block(t), "by_era": {}}
    for era, sub in t.groupby("era"):
        out["by_era"][era] = stats_block(sub)

    fig, ax = plt.subplots(figsize=(7, 4))
    ax.hist(t["y"].dropna(), bins=60)
    ax.axvline(0, color="red", ls="--")
    ax.set_title(f"{symbol} — y = P - L distribution, Zone A (E3.1)")
    ax.set_xlabel("y (baht)")
    fig.tight_layout()
    fig.savefig(c.FIG_DIR / f"e31_y_dist_{symbol}.png", dpi=110)
    plt.close(fig)
    return out


def e32_tick_units(symbol: str, t: pd.DataFrame) -> dict:
    tt = t.dropna(subset=["y", "L_close"]).copy()
    tt["tick"] = tt["L_close"].apply(c.tick_size)
    tt["y_ticks"] = tt["y"].abs() / tt["tick"]
    band_counts = tt["tick"].value_counts().to_dict()
    rmse_baht = float(np.sqrt((tt["y"] ** 2).mean()))
    rmse_ticks_by_band = tt.groupby("tick")["y"].apply(lambda y: float(np.sqrt((y**2).mean())))
    rmse_ticks_by_band = rmse_ticks_by_band / rmse_ticks_by_band.index.to_series()
    return {
        "rmse_baht_random_walk": round(rmse_baht, 4),
        "tick_band_day_counts": {str(k): int(v) for k, v in band_counts.items()},
        "rmse_in_ticks_by_band": {str(k): round(float(v), 3) for k, v in rmse_ticks_by_band.items()},
        "mean_abs_y_in_ticks": round(float(tt["y_ticks"].mean()), 3),
    }


def e33_acf(symbol: str, t: pd.DataFrame) -> dict:
    g = t.sort_values("trade_date")["g"].dropna().values
    n = len(g)
    g_c = g - g.mean()
    denom = np.sum(g_c**2)
    acfs = {}
    for lag in range(1, 23):
        if lag >= n:
            break
        num = np.sum(g_c[:-lag] * g_c[lag:])
        acfs[lag] = float(num / denom) if denom > 0 else np.nan
    ci = 1.96 / np.sqrt(n)

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(list(acfs.keys()), list(acfs.values()))
    ax.axhline(ci, color="red", ls="--", lw=0.8)
    ax.axhline(-ci, color="red", ls="--", lw=0.8)
    ax.set_title(f"{symbol} — ACF of g = ln(P/L), lags 1-22, Zone A (E3.3)")
    fig.tight_layout()
    fig.savefig(c.FIG_DIR / f"e33_acf_{symbol}.png", dpi=110)
    plt.close(fig)

    n_sig = sum(1 for v in acfs.values() if abs(v) > ci)
    return {"n_obs": n, "ci_95": round(float(ci), 4), "n_lags_significant": n_sig, "acf": {k: round(v, 4) for k, v in acfs.items()}}


def e34_heteroskedasticity(symbol: str, t: pd.DataFrame) -> dict:
    tt = t.dropna(subset=["y", "L_close", "intraday_rv"]).copy()
    corr_price = float(np.corrcoef(tt["L_close"], tt["y"].abs())[0, 1])
    corr_rv = float(np.corrcoef(tt["intraday_rv"], tt["y"].abs())[0, 1])

    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    axes[0].scatter(tt["L_close"], tt["y"].abs(), s=6, alpha=0.4)
    axes[0].set_xlabel("L (price level)")
    axes[0].set_ylabel("|y|")
    axes[1].scatter(tt["intraday_rv"], tt["y"].abs(), s=6, alpha=0.4)
    axes[1].set_xlabel("intraday RV")
    fig.suptitle(f"{symbol} — heteroskedasticity checks, Zone A (E3.4)")
    fig.tight_layout()
    fig.savefig(c.FIG_DIR / f"e34_heteroskedasticity_{symbol}.png", dpi=110)
    plt.close(fig)

    return {"corr_abs_y_vs_price_level": round(corr_price, 4), "corr_abs_y_vs_intraday_rv": round(corr_rv, 4)}


def e35_slices(symbol: str, t: pd.DataFrame) -> dict:
    out = {}
    for flag_col, name in [
        ("unscheduled_early_close", "SHORT_SESSION_UNSCHEDULED"),
        ("is_xd", "XD"),
        (None, "L_lag_bars>0"),
    ]:
        if flag_col is None:
            mask = t["L_lag_bars"] > 0
        else:
            mask = t[flag_col]
        sub_y = t.loc[mask, "y"].dropna()
        base_y = t.loc[~mask, "y"].dropna()
        out[name] = {
            "n": int(mask.sum()),
            "rmse": round(float(np.sqrt((sub_y**2).mean())), 4) if len(sub_y) else None,
            "rmse_complement": round(float(np.sqrt((base_y**2).mean())), 4) if len(base_y) else None,
        }
    return out


def run() -> dict:
    report = {}
    for symbol in c.SYMBOLS:
        t = build_zone_a_target_table(symbol)
        t.to_parquet(c.OUT_DIR / f"zone_a_target_table_{symbol}.parquet")
        report[symbol] = {
            "n_zone_a_days": int(t.shape[0]),
            "E3.1_distribution": e31_distribution(symbol, t),
            "E3.2_tick_units": e32_tick_units(symbol, t),
            "E3.3_acf": e33_acf(symbol, t),
            "E3.4_heteroskedasticity": e34_heteroskedasticity(symbol, t),
            "E3.5_slices": e35_slices(symbol, t),
        }
    c.save_json(report, "g3_target_distribution.json")
    return report


if __name__ == "__main__":
    r = run()
    import json

    print(json.dumps(r, indent=2, default=str, ensure_ascii=False)[:3000])
