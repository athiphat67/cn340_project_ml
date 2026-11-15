"""Offline demo for the talk: saved model + saved data -> 4 prices a day -> compare with what happened.

    .venv/bin/python src/task3/deployment/v9/demo/demo.py                    # Fri 13 Nov, both rounds
    .venv/bin/python src/task3/deployment/v9/demo/demo.py --week             # all of 9-13 Nov
    .venv/bin/python src/task3/deployment/v9/demo/demo.py --trace KBANK morning 2026-11-13   # input -> output, one guess

No training and no internet: models come from ../bundle/models.joblib (fit once, saved), data from
data_20261113/ (Yahoo snapshot taken 14 Nov). Huber and the trees have no randomness, so every run prints the same.
This replays the FINAL models; Mon-Wed mornings were sent live by the backup model, see week_live.csv.
raw = the model's price before rounding to the 1-baht tick. On this free data Thu KBANK (243.54) and Fri ADVANC
(342.91) round the other way from the live run (243 / 342, broker data): both sit near half a tick.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import live  # noqa: E402

DATA = HERE / "data_20261113"
WEEK = [dt.date(2026, 11, d) for d in (9, 10, 11, 12, 13)]


def main(days: list[dt.date]) -> None:
    t0 = time.perf_counter()
    truth = pd.read_csv(HERE / "week_live.csv").set_index(["date", "round", "symbol"])
    rows = []
    for day in days:
        for rnd in ("morning", "afternoon"):
            for p in live.run(DATA, rnd, day, None):
                real = truth.loc[(str(day), rnd, p["symbol"]), "actual"]
                rows.append({"date": day.strftime("%a %d"), "round": rnd, "stock": p["symbol"], "model": p["model"],
                             "no change": p["anchor"], "raw": round(p["prediction_raw"], 2),
                             "guess": p["prediction"], "real": real,
                             "error": p["prediction"] - real, "no-change error": p["anchor"] - real})
    df = pd.DataFrame(rows)
    print(df.to_string(index=False, float_format=lambda v: f"{v:g}"))
    for rnd, g in df.groupby("round", sort=False):
        rm, rn = (g["error"] ** 2).mean() ** 0.5, (g["no-change error"] ** 2).mean() ** 0.5
        print(f"{rnd:9s} RMSE  model {rm:.2f}  no change {rn:.2f}  ({100 * (1 - rm / rn):+.1f}%)  n={len(g)}")
    print(f"done in {time.perf_counter() - t0:.1f}s")


# One line per feature: what the number is (formulas are v9_features.build; t = today, t-1 = previous trading day).
FORMULA = {
    "spx": "log change of the S&P 500 close, US day before t vs before t-1",
    "thd": "log change of THD (Thai ETF in New York) close, same days",
    "thb": "log change of USD/THB (London date), same days",
    "n225": "log(Nikkei open today / its close on t-1)",
    "hsi": "log(Hang Seng open today / its close on t-1)",
    "on_prev": "log(open t-1 / (close t-2 - dividend))   overnight gap of t-1",
    "id_prev": "log(close t-1 / open t-1)                 day move of t-1",
    "range_prev": "log(high t-1 / low t-1)",
    "vol_prev": "log(volume t-1 / 20-day average volume)",
    "monday": "1 if today is Monday",
    "gap_days": "calendar days since t-1",
    "long_break": "1 if gap_days >= 4",
    "xd": "dividend going ex today / close t-1",
    "atc_push": "log(official close t-1 / last 1m close before the closing auction)",
    "r_morning": "log(P / anchor)    move of this morning",
    "jump": "log(first open this morning / anchor)",
    "r_last30": "log(P / close at 12:00)",
    "r_last60": "log(P / close at 11:30)",
    "vwap_gap": "log(P / volume-weighted average price this morning)",
    "range_am": "log(morning high / morning low)",
    "vol_am": "log(morning volume / 20-day average morning volume)",
    "post_2024": "1 if on/after 2024-03-25 (afternoon opens 14:00)",
    "tick_dir": "sign of the last price change this morning (+1 / -1)",
    "is_kbank": "1 for KBANK, 0 for ADVANC (one shared afternoon model)",
}


def trace(sym: str, rnd: str, day: dt.date) -> None:
    """One prediction, step by step: input rows -> features -> model arithmetic -> price -> tick -> actual."""
    F, P = live.F, live.P
    cutoff = pd.Timestamp(dt.datetime.combine(day, live.CUTOFF[rnd]), tz=F.BKK)
    target = "price at the 12:30 morning close (P)" if rnd == "morning" else "official closing price (C)"
    print(f"=== {sym} · {rnd} round · {day:%a %d %b %Y} · cutoff {cutoff:%H:%M} · predicts the {target} ===\n")

    raw, _ = live.raw_for(DATA, sym)
    kept = F.truncate(raw, cutoff)
    print(f"1) INPUT  {DATA.name}/  — a row is used only if known_at <= {cutoff:%Y-%m-%d %H:%M} (same rule as training)")
    print(f"   {'table':10s} {'rows':>6s} {'used':>6s}  last used row known at")
    flat = {k: v for k, v in raw.items() if not isinstance(v, dict) and len(v)}
    flat |= {f"peer {p}": v for p, v in raw["peers"].items() if len(v)}
    for k, v in flat.items():
        kv = kept[k] if k in kept else kept["peers"][k[5:]]
        print(f"   {k:10s} {len(v):6d} {len(kv):6d}  {kv['known_at'].max():%Y-%m-%d %H:%M}")
    off = kept["official"]
    print("\n   last two official daily bars:")
    print(off.tail(2)[["trade_date", "open", "high", "low", "close", "volume"]].to_string(index=False).replace("\n", "\n   ").join(["   ", ""]))
    y = kept["yahoo"].sort_values("known_at").groupby(["name", "field"]).tail(1)
    y = y[(y["field"] == "close") | y["name"].map(lambda n: F.FOREIGN[n][3] == "open")]   # US/FX features use closes only
    print("\n   latest foreign-market values known by the cutoff:")
    for (name, field), r in y.set_index(["name", "field"]).sort_index().iterrows():
        print(f"   {name:5s} {field:5s} {r['value']:12.4f}  (date {r['date']}, known {r['known_at']:%m-%d %H:%M} Bangkok)")
    m1 = kept["m1"]
    last = m1[m1["trade_date"] == m1["trade_date"].max()]
    print(f"\n   1-minute bars of {last['trade_date'].iloc[0]} ({len(last)} bars), first and last three:")
    show = pd.concat([last.head(1), last.tail(3)])[["bar_end", "session", "open", "high", "low", "close", "volume"]]
    print(show.assign(bar_end=show["bar_end"].dt.strftime("%H:%M")).to_string(index=False).replace("\n", "\n   ").join(["   ", ""]))
    xd = kept["ledger"][kept["ledger"]["xd_date"] == day]
    print(f"\n   dividend going ex today: {xd['dividend_thb'].sum():g} baht")

    feats, anchors = live.features(DATA, sym, day, rnd)
    res = P.predict({"round": rnd, "symbol": sym, "date": str(day), **anchors, "features": feats})
    fb = res["model"] != P.PRIMARY[rnd]
    key = f"{rnd}/{res['model']}/{'pooled' if res['model'] == 'hgb' else sym}"
    m = P.models()[key]
    x = P._row(m, feats, sym)
    xc = np.clip(x, m["lo"], m["hi"])
    z = (xc - m["mu"]) / m["sd"]

    print(f"\n2) FEATURES  ({len(m['cols'])} numbers the model reads)")
    for c, v in zip(m["cols"], x):
        print(f"   {c:11s} {v:+11.5f}   {FORMULA[c]}")

    print(f"\n3) MODEL  {key}  (bundle/models.joblib, fitted on data to 2026-10-21)")
    print("   each feature is clipped to its training range, then z = (x - training mean) / training SD")
    if m["kind"] in ("huber", "ols"):
        coef, b0 = (m["est"].coef_, m["est"].intercept_) if m["kind"] == "huber" else (m["beta"][1:], m["beta"][0])
        s = float(m["ys"]) if m["kind"] == "huber" else 1.0
        print(f"   linear: y = scale x (intercept + sum coef x z),  scale = {s:.6f} (target SD in training)")
        print(f"   {'feature':11s} {'x clipped':>11s} {'z':>8s} {'coef':>9s} {'adds to y':>11s}")
        parts = coef * z * s
        for c, v, zz, w, p_ in zip(m["cols"], xc, z, coef, parts):
            print(f"   {c:11s} {v:+11.5f} {zz:+8.2f} {w:+9.4f} {p_:+11.6f}")
        print(f"   {'intercept':11s} {'':11s} {'':8s} {b0:+9.4f} {b0 * s:+11.6f}")
        y = float(parts.sum() + b0 * s)
    else:
        est = m["est"]
        y = float(est._baseline_prediction.ravel()[0])
        print(f"   {est.n_iter_} boosted trees, depth 2; y = start value {y:+.6f} + one leaf value from each tree")
        for i, (tree,) in enumerate(est._predictors, 1):
            n, path = tree.nodes[0], []
            while not n["is_leaf"]:
                j = n["feature_idx"]
                left = z[j] <= n["num_threshold"]
                cut = n["num_threshold"] * m["sd"][j] + m["mu"][j]
                path.append(f"{m['cols'][j]} {'<=' if left else '> '} {cut:+.5f}")
                n = tree.nodes[n["left"] if left else n["right"]]
            y += float(n["value"])
            print(f"   tree {i:2d}: {' and '.join(path):60s} -> {n['value']:+.6f}")
        y *= float(m["ys"])
    if fb:
        print(f"   primary model lacked {res['missing_for_primary']}: backup model, y multiplied by {P.KAPPA[rnd]}")
        y *= P.KAPPA[rnd]
    assert abs(y - res["yhat"]) < 1e-12, (y, res["yhat"])   # the hand arithmetic above is the model's own number
    print(f"   y = {y:+.6f}  (predicted log move from the anchor)")

    real = pd.read_csv(HERE / "week_live.csv").set_index(["date", "round", "symbol"]).loc[(str(day), rnd, sym), "actual"]
    a = res["anchor"]
    how = f"close t-1 {anchors['C_prev']:g} - dividend {anchors['D']:g}" if rnd == "morning" else "12:30 morning close P"
    print(f"\n4) OUTPUT")
    print(f"   anchor    = {how} = {a:g}")
    print(f"   raw price = anchor x exp(y) = {a:g} x {np.exp(y):.6f} = {res['prediction_raw']:.4f}")
    print(f"   sent      = nearest SET tick ({P.tick_size(P.Decimal(repr(res['prediction_raw'])))} baht at this price) = {res['prediction']:g}")
    print(f"   actual    = {real:g}   error = {res['prediction'] - real:+g}   no-change error = {a - real:+g}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", action="store_true", help="all five days instead of Friday only")
    ap.add_argument("--trace", nargs=3, metavar=("STOCK", "ROUND", "DATE"),
                    help="one prediction step by step, e.g. --trace KBANK morning 2026-11-13")
    a = ap.parse_args()
    if a.trace:
        trace(a.trace[0], a.trace[1], dt.date.fromisoformat(a.trace[2]))
    else:
        main(WEEK if a.week else WEEK[-1:])
