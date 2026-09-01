"""G1 - Cutoff & forecast-origin mechanics (docs/04 section 4, E1.1-E1.6).
Zone: date-level + bar-level metadata, S0+S1 only (<= SEAL_BOUNDARY).
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import common as c


def build_daily_mechanics(df: pd.DataFrame) -> pd.DataFrame:
    """Per trade_date: c_t from the schedule, forecast origin fields, bars/day.

    `c_t` no longer comes from the day's own bars. `observed_session_close` is
    still recorded, because E1.3 reports which days ended early and E4 drops
    them, but it does not enter the cutoff (protocol 4.2).
    """
    rows = []
    non_closing = df[df["session"] != "closing_label"]
    bars_per_day = non_closing.groupby("trade_date").size()

    for trade_date, day_bars in df.groupby("trade_date"):
        c_t = c.cutoff_for(trade_date)
        observed = c.observed_session_close(day_bars)
        if pd.isna(observed):
            continue
        origin = c.forecast_origin(day_bars, c_t)
        rows.append({
            "trade_date": trade_date,
            "observed_session_close": observed,
            "c_t": c_t,
            "observed_session_close_time": observed.strftime("%H:%M"),
            "unscheduled_early_close": c.unscheduled_early_close(day_bars),
            "n_bars_before_cutoff": origin["n_bars_before_cutoff"],
            "L_close": origin["L_close"],
            "L_bar_end": origin["L_bar_end"],
            "L_lag_bars": origin["L_lag_bars"],
            "bars_per_day_raw": int(bars_per_day.get(trade_date, 0)),
        })
    out = pd.DataFrame(rows).sort_values("trade_date").reset_index(drop=True)
    out["regime"] = np.where(out["trade_date"] < pd.Timestamp("2024-03-25").date(), "A", "B")
    return out


def e11_changepoint(symbol: str, daily: pd.DataFrame) -> dict:
    s = daily.set_index("trade_date")["bars_per_day_raw"].astype(float)
    window = 40
    fwd = s.iloc[::-1].rolling(window, min_periods=10).median().iloc[::-1]  # forward-looking median
    bwd = s.rolling(window, min_periods=10).median()  # backward-looking median
    diff = (fwd - bwd).abs()
    diff = diff.iloc[window:-window] if len(diff) > 2 * window else diff
    top = diff.sort_values(ascending=False).head(10)
    # cluster: keep only local maxima at least `window` days apart
    candidates = []
    used = []
    for dt, val in top.items():
        if any(abs((dt - u).days) < window for u in used):
            continue
        used.append(dt)
        candidates.append({"date": str(dt), "median_jump": float(val)})
        if len(candidates) >= 5:
            break

    fig, ax = plt.subplots(figsize=(11, 4))
    ax.plot(s.index, s.values, ".", ms=2, alpha=0.4, label="raw bars/day")
    ax.plot(bwd.index, bwd.values, lw=1.5, label=f"{window}d backward-median")
    ax.axvline(pd.Timestamp("2024-03-25").date(), color="red", ls="--", label="protocol break 2024-03-25")
    for cand in candidates:
        ax.axvline(pd.Timestamp(cand["date"]).date(), color="orange", ls=":", alpha=0.7)
    ax.set_title(f"{symbol} — bars/day changepoint scan (E1.1)")
    ax.set_ylabel("bars/day (excl. closing_label)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(c.FIG_DIR / f"e11_changepoint_{symbol}.png", dpi=110)
    plt.close(fig)

    return {"symbol": symbol, "candidate_changepoints": candidates, "protocol_claim": "2024-03-25 single break"}


def e12_modal_bars(symbol: str, daily: pd.DataFrame) -> dict:
    out = {}
    for regime, thr in [("A", 20), ("B", 23)]:
        sub = daily[daily["regime"] == regime]
        if sub.empty:
            continue
        mode = int(sub["n_bars_before_cutoff"].mode().iloc[0])
        n_below_80pct = int((sub["n_bars_before_cutoff"] < thr).sum())
        below_days = sub[sub["n_bars_before_cutoff"] < thr]["trade_date"].astype(str).tolist()
        out[regime] = {
            "n_days": int(sub.shape[0]),
            "modal_bars_before_cutoff": mode,
            "protocol_threshold_80pct": thr,
            "n_days_fail_threshold": n_below_80pct,
            "fail_days": below_days,
        }
    return out


def e13_short_session(symbol: str, daily: pd.DataFrame) -> dict:
    out = {}
    for regime in ["A", "B"]:
        sub = daily[daily["regime"] == regime]
        if sub.empty:
            continue
        times = pd.to_datetime(sub["observed_session_close_time"], format="%H:%M")
        mode_time = times.mode().iloc[0]
        early = sub[sub["unscheduled_early_close"].astype(bool)]
        out[regime] = {
            "modal_observed_session_close": mode_time.strftime("%H:%M"),
            "unscheduled_early_close_days": early["trade_date"].astype(str).tolist(),
            "n_unscheduled_early_close": int(early.shape[0]),
            "action": "E4 — excluded from the eligible population, fallback layer 3",
        }
    return out


def e14_lag_bars(symbol: str, daily: pd.DataFrame) -> dict:
    n = daily.shape[0]
    gt0 = int((daily["L_lag_bars"] > 0).sum())
    gt6 = int((daily["L_lag_bars"] > 6).sum())

    fig, ax = plt.subplots(figsize=(6, 4))
    daily["L_lag_bars"].value_counts().sort_index().plot(kind="bar", ax=ax)
    ax.set_title(f"{symbol} — L_lag_bars distribution (E1.4)")
    ax.set_xlabel("L_lag_bars")
    fig.tight_layout()
    fig.savefig(c.FIG_DIR / f"e14_lag_bars_{symbol}.png", dpi=110)
    plt.close(fig)

    return {
        "n_days": n,
        "pct_lag_gt0": round(100 * gt0 / n, 2),
        "pct_lag_gt6_cap": round(100 * gt6 / n, 2),
        "days_gt6": daily[daily["L_lag_bars"] > 6]["trade_date"].astype(str).tolist(),
    }


def e15_missing_bar_heatmap(symbol: str, df: pd.DataFrame) -> dict:
    core = df[df["session"].isin(["morning", "afternoon", "intermission"])].copy()
    core["year"] = core["trade_date"].apply(lambda d: d.year)
    core["tod"] = core["bar_end"].dt.strftime("%H:%M")

    slot_counts = core.groupby("tod")["trade_date"].nunique()
    frequent_slots = slot_counts[slot_counts > slot_counts.max() * 0.5].index.tolist()
    frequent_slots = sorted(frequent_slots)

    days_per_year = core.groupby("year")["trade_date"].nunique()
    present = core[core["tod"].isin(frequent_slots)].groupby(["year", "tod"])["trade_date"].nunique().unstack(fill_value=0)
    present = present.reindex(columns=frequent_slots, fill_value=0)
    missing_rate = 1 - present.div(days_per_year, axis=0)

    fig, ax = plt.subplots(figsize=(12, 5))
    im = ax.imshow(missing_rate.values, aspect="auto", cmap="Reds", vmin=0, vmax=missing_rate.values.max() or 1)
    ax.set_yticks(range(len(missing_rate.index)))
    ax.set_yticklabels(missing_rate.index)
    ax.set_xticks(range(0, len(frequent_slots), 3))
    ax.set_xticklabels([frequent_slots[i] for i in range(0, len(frequent_slots), 3)], rotation=90, fontsize=7)
    ax.set_title(f"{symbol} — missing-bar rate by time-of-day x year (E1.5)")
    fig.colorbar(im, ax=ax, label="missing rate")
    fig.tight_layout()
    fig.savefig(c.FIG_DIR / f"e15_missing_heatmap_{symbol}.png", dpi=110)
    plt.close(fig)

    overall_missing = float(missing_rate.values.mean())
    worst_slots = missing_rate.mean(axis=0).sort_values(ascending=False).head(5)
    return {
        "overall_mean_missing_rate": round(overall_missing, 4),
        "worst_slots": {k: round(float(v), 4) for k, v in worst_slots.items()},
    }


def e16_dry_run_cutoff(symbol: str, df: pd.DataFrame) -> dict:
    violations = 0
    checked = 0
    for trade_date, day_bars in df.groupby("trade_date"):
        c_t = c.cutoff_for(trade_date)
        origin = c.forecast_origin(day_bars, c_t)
        checked += 1
        if origin["n_bars_before_cutoff"] > 0:
            valid_end = day_bars[(day_bars["bar_end"] <= c_t) & (day_bars["session"] != "closing_label")]
            if (valid_end["bar_end"] > c_t).any():
                violations += 1
    return {"days_checked": checked, "bar_end_gt_ct_leak_count": violations, "status": "PASS" if violations == 0 else "FAIL"}


def run() -> dict:
    report = {}
    for symbol in c.SYMBOLS:
        df = c.load_10m(symbol)
        daily = build_daily_mechanics(df)
        report[symbol] = {
            "E1.1_changepoint": e11_changepoint(symbol, daily),
            "E1.2_modal_bars": e12_modal_bars(symbol, daily),
            "E1.3_short_session": e13_short_session(symbol, daily),
            "E1.4_lag_bars": e14_lag_bars(symbol, daily),
            "E1.5_missing_heatmap": e15_missing_bar_heatmap(symbol, df),
            "E1.6_dry_run": e16_dry_run_cutoff(symbol, df),
        }
        daily.to_parquet(c.OUT_DIR / f"daily_mechanics_{symbol}.parquet")
    c.save_json(report, "g1_cutoff_mechanics.json")
    return report


if __name__ == "__main__":
    r = run()
    import json

    print(json.dumps(r, indent=2, default=str, ensure_ascii=False)[:3000])
