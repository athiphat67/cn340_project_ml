"""Offline demo for the talk: saved model + saved data -> 4 prices a day -> compare with what happened.

    .venv/bin/python src/task3/deployment/v9/demo/demo.py                    # Fri 13 Nov, both rounds
    .venv/bin/python src/task3/deployment/v9/demo/demo.py --week             # all of 9-13 Nov
    .venv/bin/python src/task3/deployment/v9/demo/demo.py --trace KBANK morning 2026-11-13   # input -> output, one guess
    .venv/bin/python src/task3/deployment/v9/demo/demo.py --site             # writes live_week.html (open in a browser)

No training and no internet: models come from ../bundle/models.joblib (fit once, saved), data from
data_20261113/ (Yahoo snapshot taken 14 Nov). Huber and the trees have no randomness, so every run prints the same.
--week replays the FINAL models; --trace and --site use the model each guess was SENT with (week_live.csv), so
Mon-Wed mornings show the backup (0.7 x ols_atc).
Columns: guess = this replay, sent = the price submitted live (week_live.csv). The RMSE line scores the sent prices
first (the numbers on the slides: morning 3.71 vs 3.75), then this replay. Six guesses differ from what was sent:
Mon morning x2 (sent unrounded, from the backup), Mon afternoon x2 (live inputs were not this snapshot), and Thu
KBANK (raw 243.54) / Fri ADVANC (342.91), which sit near half a tick and round the other way on broker data.
raw = the model's price before rounding to the 1-baht tick.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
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
F, P = live.F, live.P


def sent() -> pd.DataFrame:
    return pd.read_csv(HERE / "week_live.csv").set_index(["date", "round", "symbol"])


def main(days: list[dt.date]) -> None:
    t0 = time.perf_counter()
    truth = sent()
    rows = []
    for day in days:
        for rnd in ("morning", "afternoon"):
            for p in live.run(DATA, rnd, day, None):
                rec = truth.loc[(str(day), rnd, p["symbol"])]
                real = rec["actual"]
                rows.append({"date": day.strftime("%a %d"), "round": rnd, "stock": p["symbol"], "model": p["model"],
                             "no change": p["anchor"], "raw": round(p["prediction_raw"], 2),
                             "guess": p["prediction"], "sent": rec["guess"], "real": real,
                             "error": p["prediction"] - real, "no-change error": p["anchor"] - real})
    df = pd.DataFrame(rows)
    print(df.to_string(index=False, float_format=lambda v: f"{v:g}"))
    rmse = lambda e: (e ** 2).mean() ** 0.5  # noqa: E731
    for rnd, g in df.groupby("round", sort=False):
        rs, rm, rn = rmse(g["sent"] - g["real"]), rmse(g["error"]), rmse(g["no-change error"])
        print(f"{rnd:9s} RMSE  sent live {rs:.2f}  no change {rn:.2f}  ({100 * (1 - rs / rn):+.1f}%)"
              f"   |   this replay {rm:.2f}  ({100 * (1 - rm / rn):+.1f}%)  n={len(g)}")
    print(f"done in {time.perf_counter() - t0:.1f}s")


# One line per feature: what the number is (formulas are v9_features.build; t = today, t-1 = previous trading day).
FORMULA = {
    "spx": "S&P 500: change of the US close over the last trading day",
    "thd": "THD (Thai stocks ETF in New York): change of the close",
    "thb": "US dollar in baht: change of the London close",
    "n225": "Nikkei (Tokyo): open today vs its close on t-1",
    "hsi": "Hang Seng (Hong Kong): open today vs its close on t-1",
    "on_prev": "overnight gap of t-1: open t-1 vs close t-2",
    "id_prev": "day move of t-1: close vs open",
    "range_prev": "high-low range of t-1",
    "vol_prev": "volume of t-1 vs its 20-day average",
    "monday": "1 if today is Monday",
    "gap_days": "calendar days since t-1",
    "long_break": "1 if gap_days >= 4",
    "xd": "dividend going ex today, as a share of close t-1",
    "atc_push": "closing auction t-1: official close vs last 1-minute close before it",
    "r_morning": "move of this morning: P vs anchor",
    "jump": "opening jump: first price this morning vs anchor",
    "r_last30": "last 30 minutes of the morning: P vs price at 12:00",
    "r_last60": "last 60 minutes of the morning: P vs price at 11:30",
    "vwap_gap": "P vs the volume-weighted average price of this morning",
    "range_am": "high-low range of this morning",
    "vol_am": "morning volume vs the average of the 20 mornings before",
    "post_2024": "1 from 2024-03-25 (afternoon opens 14:00 instead of 14:30)",
    "tick_dir": "direction of the last price change this morning (+1 up, -1 down)",
    "is_kbank": "1 for KBANK, 0 for ADVANC (one shared afternoon model)",
}
# One line per feature: the idea behind it, i.e. why it might help. A hypothesis, not a measured result.
WHY = {
    "spx": "the US trades while Bangkok sleeps; global risk mood carries into the Thai open",
    "thd": "the nearest thing to a Thai stock price overnight",
    "thb": "a weaker baht usually means foreign money leaving Thai stocks",
    "n225": "Tokyo opens 07:00 Bangkok time, so it shows Asia's mood this morning",
    "hsi": "Hong Kong opens 08:30, the last market signal before the 09:30 cutoff",
    "on_prev": "tests whether yesterday's opening gap keeps going or reverses",
    "id_prev": "tests whether yesterday's trend during the day keeps going or reverses",
    "range_prev": "a wide range yesterday means a volatile stock, so bigger moves today",
    "vol_prev": "unusual volume points to news; prices tend to move further on news",
    "monday": "news from the whole weekend lands on Monday",
    "gap_days": "more closed days mean more news the price has not seen yet",
    "long_break": "same idea for long holidays of 4 days or more",
    "xd": "the price drops by the dividend on its ex date; this gives the size of that drop",
    "atc_push": "the closing auction often pushes the close away from the last trade, and part of it reverses the next morning",
    "r_morning": "the afternoon partly continues or reverses the morning move",
    "jump": "an opening jump on overnight news may fade by the close",
    "r_last30": "short-term momentum just before the lunch break",
    "r_last60": "the same momentum over a longer window",
    "vwap_gap": "a price far above the morning average looks stretched and may pull back",
    "range_am": "how volatile the stock is today",
    "vol_am": "a heavy morning means news; a quiet one means little to come",
    "post_2024": "the afternoon got 30 minutes longer, so the model can treat the two periods differently",
    "tick_dir": "with 1-baht ticks the last trade sits on the bid or the ask; a last tick up often bounces back",
    "is_kbank": "lets the shared trees treat the two stocks differently",
}
assert WHY.keys() == FORMULA.keys()
ln = math.log


def operands(kept: dict, sym: str, rnd: str, day: dt.date) -> dict:
    """Every feature again, from the exact input values it reads: {name: {value, calc, ops: [[label, value, source]]}}.
    trace_data asserts each value equals the locked feature code's, so the operands shown are the ones really used."""
    off = kept["official"].set_index("trade_date").sort_index()
    days = [d for d in off.index if d < day] + [day]
    p1, p2 = days[-2], days[-3]
    D = kept["ledger"].groupby("xd_date")["dividend_thb"].sum()
    Dt, Dp1 = float(D.get(day, 0.0)), float(D.get(p1, 0.0))
    O, H, L, C, V = (off[c] for c in ("open", "high", "low", "close", "volume"))
    anchor = C[p1] - Dt
    daily = lambda d: f"daily bar {d}"  # noqa: E731
    out = {}

    def put(name, value, calc, *ops):
        out[name] = {"value": float(value), "calc": calc, "ops": [[lab, v, src] for lab, v, src in ops]}

    y = kept["yahoo"]
    for name, (ticker, _, _, field) in F.FOREIGN.items():
        close = y[(y["name"] == name) & (y["field"] == "close")].set_index("date")["value"].sort_index()
        last = lambda d: close[close.index <= d].iloc[-1:]  # noqa: E731
        if field == "close":
            a, b = last(day - dt.timedelta(days=1)), last(p1 - dt.timedelta(days=1))
            put(name, ln(a.iloc[0] / b.iloc[0]), "log(a / b)",
                ("a = latest close before today", a.iloc[0], f"{ticker} {a.index[0]}"),
                ("b = latest close before t-1", b.iloc[0], f"{ticker} {b.index[0]}"))
        else:
            o = y[(y["name"] == name) & (y["field"] == "open") & (y["date"] == day)]["value"].dropna()
            b = last(p1)
            if o.empty:
                put(name, 0.0, "no open known yet -> 0", ("b = close on t-1", b.iloc[0], f"{ticker} {b.index[0]}"))
            else:
                put(name, ln(o.iloc[0] / b.iloc[0]), "log(a / b)", ("a = open today", o.iloc[0], f"{ticker} {day}"),
                    ("b = close on t-1", b.iloc[0], f"{ticker} {b.index[0]}"))
    put("on_prev", ln(O[p1] / (C[p2] - Dp1)), "log(a / (b - c))", ("a = open t-1", O[p1], daily(p1)),
        ("b = close t-2", C[p2], daily(p2)), ("c = dividend ex on t-1", Dp1, "dividends"))
    put("id_prev", ln(C[p1] / O[p1]), "log(a / b)", ("a = close t-1", C[p1], daily(p1)), ("b = open t-1", O[p1], daily(p1)))
    put("range_prev", ln(H[p1] / L[p1]), "log(a / b)", ("a = high t-1", H[p1], daily(p1)), ("b = low t-1", L[p1], daily(p1)))
    vavg = V.reindex(days).rolling(20, min_periods=15).mean()[p1]
    put("vol_prev", ln(V[p1] / vavg), "log(a / b)", ("a = volume t-1", V[p1], daily(p1)),
        ("b = average volume, 20 days to t-1", vavg, f"daily bars {days[-21]} to {p1}"))
    put("monday", float(day.weekday() == 0), "1 if Monday else 0", ("today", f"{day:%A}", "calendar"))
    gap = (day - p1).days
    put("gap_days", gap, "t - (t-1), in days", ("t", str(day), "calendar"), ("t-1", str(p1), "last daily bar"))
    put("long_break", float(gap >= 4), "1 if gap_days >= 4 else 0", ("gap_days", gap, "above"))
    put("xd", Dt / C[p1], "a / b", ("a = dividend ex today", Dt, "dividends"), ("b = close t-1", C[p1], daily(p1)))
    m1 = kept["m1"]
    aft = m1[(m1["session"] == "afternoon") & (m1["trade_date"] == p1)].sort_values("bar_end")
    put("atc_push", ln(C[p1] / aft["close"].iloc[-1]), "log(a / b)", ("a = official close t-1", C[p1], daily(p1)),
        ("b = last 1-minute close of the afternoon session", aft["close"].iloc[-1],
         f"1m bar ending {aft['bar_end'].iloc[-1]:%Y-%m-%d %H:%M}"))
    if rnd == "afternoon":
        am = F.morning_bars(m1)
        tb = am[am["trade_date"] == day].sort_values("bar_end")
        Pv, at = tb["close"].iloc[-1], f"1m bar ending {tb['bar_end'].iloc[-1]:%H:%M}"
        anc = ("b = anchor = close t-1 - dividend", anchor, f"{daily(p1)} - dividends")
        put("r_morning", ln(Pv / anchor), "log(a / b)", ("a = P, last morning price", Pv, at), anc)
        put("jump", ln(tb["open"].iloc[0] / anchor), "log(a / b)",
            ("a = first open this morning", tb["open"].iloc[0], f"1m bar ending {tb['bar_end'].iloc[0]:%H:%M}"), anc)
        for name, t in (("r_last30", dt.time(12, 0)), ("r_last60", dt.time(11, 30))):
            b = tb[tb["bar_end"].dt.time <= t].iloc[-1]
            put(name, ln(Pv / b["close"]), "log(a / b)", ("a = P", Pv, at),
                (f"b = price at {t:%H:%M}", b["close"], f"1m bar ending {b['bar_end']:%H:%M}"))
        vwap = (tb["close"] * tb["volume"]).sum() / tb["volume"].sum()
        put("vwap_gap", ln(Pv / vwap), "log(a / b)", ("a = P", Pv, at),
            ("b = sum(close x volume) / sum(volume)", vwap, f"{len(tb)} morning 1m bars"))
        put("range_am", ln(tb["high"].max() / tb["low"].min()), "log(a / b)",
            ("a = morning high", tb["high"].max(), "morning 1m bars"), ("b = morning low", tb["low"].min(), "morning 1m bars"))
        vam = am.groupby("trade_date")["volume"].sum().reindex(days)
        put("vol_am", ln(vam[day] / vam.rolling(20, min_periods=15).mean().shift(1)[day]), "log(a / b)",
            ("a = morning volume today", vam[day], "morning 1m bars"),
            ("b = average of the 20 mornings before", vam.rolling(20, min_periods=15).mean().shift(1)[day],
             f"morning 1m bars {days[-21]} to {p1}"))
        put("post_2024", float(day >= F.SESSION_CHANGE), "1 if on/after 2024-03-25", ("today", str(day), "calendar"))
        c = tb["close"].to_numpy()
        c = c[np.r_[True, c[1:] != c[:-1]]]
        put("tick_dir", F.tick_dir(tb["close"]), "sign(a - b)", ("a = last morning price", c[-1], at),
            ("b = the different price before it", c[-2], "morning 1m bars"))
    put("is_kbank", float(sym == "KBANK"), "1 if KBANK else 0", ("stock", sym, "request"))
    return out


def _js(v):
    """JSON-safe scalar."""
    if isinstance(v, (np.floating, float)):
        return None if not math.isfinite(float(v)) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, (dt.date, pd.Timestamp)):
        return str(v)
    return v


def _rows(df: pd.DataFrame, cols: list[str], tfmt: str = "%Y-%m-%d %H:%M") -> list[list]:
    out = []
    for r in df[cols].itertuples(index=False):
        out.append([x.strftime(tfmt) if isinstance(x, pd.Timestamp) else _js(x) for x in r])
    return out


def trace_data(sym: str, rnd: str, day: dt.date) -> dict:
    """One guess, every step, as plain data (used by the terminal trace and the web page).
    The model is the one the guess was SENT with (week_live.csv); asserts tie every shown number to the real code."""
    cutoff = pd.Timestamp(dt.datetime.combine(day, live.CUTOFF[rnd]), tz=F.BKK)
    rec = sent().loc[(str(day), rnd, sym)]
    raw, _ = live.raw_for(DATA, sym)
    kept = F.truncate(raw, cutoff)

    # 1) input tables: what exists, what the cutoff keeps, and the first rows it throws away
    show = {"official": ["trade_date", "open", "high", "low", "close", "volume", "known_at"],
            "m1": ["bar_end", "session", "open", "high", "low", "close", "volume", "known_at"],
            "yahoo": ["name", "field", "date", "value", "known_at"],
            "ledger": ["symbol", "xd_date", "dividend_thb", "known_at"]}
    label = {"official": "Daily bars (official)", "m1": "1-minute bars", "yahoo": "Foreign markets (Yahoo)",
             "ledger": "Dividends (XD)"}
    tables = []
    for k, cols in show.items():
        v, kv = raw[k], kept[k]
        late = v[v["known_at"] > cutoff].sort_values("known_at")
        tables.append({"name": label[k], "file": {"official": "daily.csv", "m1": "bars_1m.csv", "yahoo": "yahoo.csv",
                                                   "ledger": "xd.csv"}[k],
                       "rows": len(v), "used": len(kv), "dropped": len(late),
                       "last_used": f"{kv['known_at'].max():%Y-%m-%d %H:%M}" if len(kv) else None,
                       "first_dropped": _rows(late.head(3), cols), "cols": cols})
    off = kept["official"].sort_values("trade_date")
    m1 = kept["m1"]
    if rnd == "morning":
        bday = m1["trade_date"].max()
        bars = m1[m1["trade_date"] == bday]
    else:
        bday = day
        bars = F.morning_bars(m1[m1["trade_date"] == day])
    bars = bars.sort_values("bar_end")
    yk = kept["yahoo"].sort_values(["name", "field", "date"]).groupby(["name", "field"]).tail(3)
    inputs = {"tables": tables,
              "daily": {"cols": show["official"][:-1], "rows": _rows(off.tail(22), show["official"][:-1])},
              "yahoo": {"cols": show["yahoo"], "rows": _rows(yk, show["yahoo"])},
              "bars": {"day": str(bday), "cols": ["bar_end", "session", "open", "high", "low", "close", "volume"],
                       "rows": _rows(bars, ["bar_end", "session", "open", "high", "low", "close", "volume"], "%H:%M")},
              "xd": {"cols": show["ledger"], "rows": _rows(kept["ledger"], show["ledger"])}}

    # 2) features: locked code, then the same numbers rebuilt from their operands
    feats, anchors = live.features(DATA, sym, day, rnd)
    ops = operands(kept, sym, rnd, day)

    # 3) model: the one that was sent
    mname = rec["model"]
    fallback = mname == P.FALLBACK[rnd]
    key = f"{rnd}/{mname}/{'pooled' if mname == 'hgb' else sym}"
    m = P.models()[key]
    x = P._row(m, feats, sym)
    assert x is not None, (key, feats)
    xc = np.clip(x, m["lo"], m["hi"])
    z = (xc - m["mu"]) / m["sd"]
    feat_rows = []
    for c, v in zip(m["cols"], x):
        o = ops[c]
        assert abs(o["value"] - v) < 1e-12, (c, o["value"], v)   # operands rebuild the locked feature exactly
        feat_rows.append({"name": c, "meaning": FORMULA[c], "why": WHY[c], "value": float(v), "calc": o["calc"],
                          "ops": [[a, _js(b), s] for a, b, s in o["ops"]]})
    man = json.loads((HERE.parent / "bundle" / "manifest.json").read_text())["models"][key]
    model = {"key": key, "name": mname, "kind": m["kind"], "fallback": fallback, "kappa": P.KAPPA[rnd],
             "train_rows": man["rows"], "train_first": man["first"], "train_last": man["last"], "hp": man.get("hp"),
             "rows": [], "trees": []}
    if m["kind"] in ("huber", "ols"):
        coef, b0 = (m["est"].coef_, m["est"].intercept_) if m["kind"] == "huber" else (m["beta"][1:], m["beta"][0])
        s = float(m["ys"]) if m["kind"] == "huber" else 1.0
        parts = coef * z * s
        for i, c in enumerate(m["cols"]):
            model["rows"].append({"name": c, "x": float(x[i]), "lo": float(m["lo"][i]), "hi": float(m["hi"][i]),
                                  "clipped": bool(xc[i] != x[i]), "xc": float(xc[i]), "mu": float(m["mu"][i]),
                                  "sd": float(m["sd"][i]), "z": float(z[i]), "coef": float(coef[i]), "part": float(parts[i])})
        model.update(scale=s, intercept=float(b0), intercept_part=float(b0 * s))
        y = float(parts.sum() + b0 * s)
    else:
        est = m["est"]
        y = base = float(est._baseline_prediction.ravel()[0])
        for i, c in enumerate(m["cols"]):
            model["rows"].append({"name": c, "x": float(x[i]), "lo": float(m["lo"][i]), "hi": float(m["hi"][i]),
                                  "clipped": bool(xc[i] != x[i]), "xc": float(xc[i]), "mu": float(m["mu"][i]),
                                  "sd": float(m["sd"][i]), "z": float(z[i])})
        for (tree,) in est._predictors:
            n, path = tree.nodes[0], []
            while not n["is_leaf"]:
                j = n["feature_idx"]
                left = bool(z[j] <= n["num_threshold"])
                path.append({"name": m["cols"][j], "x": float(xc[j]), "left": left,
                             "cut": float(n["num_threshold"] * m["sd"][j] + m["mu"][j])})
                n = tree.nodes[n["left"] if left else n["right"]]
            y += float(n["value"])
            model["trees"].append({"path": path, "leaf": float(n["value"]), "total": y})
        y *= float(m["ys"])
        model.update(baseline=base, scale=float(m["ys"]))
    assert abs(y - P._yhat(m, x)) < 1e-12, (y, P._yhat(m, x))   # hand arithmetic == the model's own predict()
    model["y_model"] = y
    if fallback:
        y *= P.KAPPA[rnd]
    else:
        res = P.predict({"round": rnd, "symbol": sym, "date": str(day), **anchors, "features": feats})
        assert res["model"] == mname and abs(res["yhat"] - y) < 1e-12, (res, y)
    model["y"] = y

    # 4) price and 5) score
    a = float(anchors["C_prev"] - (anchors["D"] or 0.0)) if rnd == "morning" else float(anchors["P"])
    rawp = a * math.exp(y)
    tick = float(P.tick_size(P.Decimal(repr(rawp))))
    out = {"anchor": a, "anchor_how": (f"close t-1 {anchors['C_prev']:g} - dividend {anchors['D'] or 0:g}"
                                       if rnd == "morning" else "P = last morning price (12:30)"),
           "exp_y": math.exp(y), "raw": rawp, "tick": tick, "guess": P.to_tick(rawp),
           "bands": [[None if lo is None else float(lo), float(hi) if hi is not None else None, float(t)]
                     for lo, (hi, t) in zip([0, *[h for h, _ in P.SET_TICKS[:-1]]], P.SET_TICKS)]}
    real = float(rec["actual"])
    timeline = events(raw, kept, sym, rnd, day, cutoff, ops, real)
    score = {"actual": real, "error": out["guess"] - real, "nochange_error": a - real,
             "sent": float(rec["guess"]), "sent_error": float(rec["guess"]) - real, "sent_anchor": float(rec["anchor"]),
             "status": rec["status"]}
    return {"symbol": sym, "round": rnd, "date": str(day), "weekday": f"{day:%a}", "cutoff": f"{cutoff:%H:%M}",
            "target": "price at the 12:30 morning close" if rnd == "morning" else "official closing price",
            "inputs": inputs, "features": feat_rows, "model": model, "output": out, "score": score, "timeline": timeline}


def events(raw: dict, kept: dict, sym: str, rnd: str, day: dt.date, cutoff: pd.Timestamp, ops: dict, real: float) -> list:
    """The day as the model lived it: when each input it reads became known, the cutoff, then what happened after.
    Times are Bangkok; 'after' events come from the untruncated snapshot and are shown only on reveal."""
    ev = []

    def add(ts, label, value, src, kind="data"):
        ev.append({"ts": pd.Timestamp(ts).tz_convert(F.BKK), "label": label, "value": _js(value), "src": src, "kind": kind})

    off = kept["official"].set_index("trade_date").sort_index()
    p1 = max(d for d in off.index if d < day)
    add(off.loc[p1, "known_at"], f"Daily bar of {p1:%a %d} published", off.loc[p1, "close"], "close t-1 · daily.csv")
    m1 = kept["m1"]
    aft = m1[(m1["session"] == "afternoon") & (m1["trade_date"] == p1)].sort_values("bar_end")
    add(aft["known_at"].iloc[-1], "Last price before the closing auction", aft["close"].iloc[-1], "1-minute bar · bars_1m.csv")
    y = kept["yahoo"]
    names = {"spx": "S&P 500 closes in New York", "thd": "THD (Thai ETF) closes in New York",
             "thb": "Dollar-baht closes in London", "n225": "Nikkei opens in Tokyo", "hsi": "Hang Seng opens in Hong Kong"}
    for name, (ticker, _, _, field) in F.FOREIGN.items():
        a = ops[name]["ops"][0]   # the value this feature reads today: latest close (close-type) or today's open
        if not a[0].startswith("a = "):
            continue
        row = y[(y["name"] == name) & (y["field"] == field) & (y["date"].astype(str) == a[2].split()[-1])]
        add(row["known_at"].iloc[-1], names[name], a[1], f"{ticker} · yahoo.csv")
    led = kept["ledger"]
    for _, r in led[led["xd_date"] == day].iterrows():
        add(r["known_at"], "Dividend going ex today announced", r["dividend_thb"], "xd.csv")
    today = m1[m1["trade_date"] == day].sort_values("bar_end")
    am = F.morning_bars(today)
    if len(am):
        add(am["known_at"].iloc[0], "Market opens", am["open"].iloc[0], "first 1-minute bar · bars_1m.csv")
        add(am["known_at"].iloc[-1], "Morning session closes (P)", am["close"].iloc[-1], "last 1-minute bar · bars_1m.csv")
    add(cutoff, f"Cutoff {cutoff:%H:%M}: the guess must be sent", None, "", "cutoff")

    later = raw["m1"][(raw["m1"]["trade_date"] == day) & (raw["m1"]["known_at"] > cutoff)].sort_values("bar_end")
    if rnd == "morning":
        mb = F.morning_bars(later)
        add(mb["known_at"].iloc[0], "Market opens", mb["open"].iloc[0], "first 1-minute bar", "after")
        add(mb["known_at"].iloc[-1], "Morning session closes: the real answer", real, "last morning 1-minute bar", "target")
    else:
        ab = later[later["session"] == "afternoon"]
        if len(ab):
            add(ab["known_at"].iloc[0], "Afternoon session opens", ab["open"].iloc[0], "first afternoon 1-minute bar", "after")
            add(ab["known_at"].iloc[-1], "Continuous trading ends", ab["close"].iloc[-1], "last 1-minute bar", "after")
        add(pd.Timestamp(dt.datetime.combine(day, dt.time(17, 0)), tz=F.BKK), "Official close published: the real answer",
            real, "daily bar", "target")
    ev.sort(key=lambda e: (e["ts"], e["kind"] == "cutoff"))
    for e in ev:
        e["day"], e["time"], e["ts"] = f"{e['ts']:%a %d}", f"{e['ts']:%H:%M}", e["ts"].isoformat()
    return ev


def trace(sym: str, rnd: str, day: dt.date) -> None:
    """Terminal version of trace_data."""
    t = trace_data(sym, rnd, day)
    print(f"=== {sym} · {rnd} round · {day:%a %d %b %Y} · cutoff {t['cutoff']} · predicts the {t['target']} ===\n")
    print(f"1) INPUT  {DATA.name}/  — a row is used only if it is known by the cutoff (same rule as training)")
    print(f"   {'table':26s} {'rows':>6s} {'used':>6s} {'dropped':>8s}  last used row known at")
    for tb in t["inputs"]["tables"]:
        print(f"   {tb['name']:26s} {tb['rows']:6d} {tb['used']:6d} {tb['dropped']:8d}  {tb['last_used']}")
    print(f"\n2) FEATURES  ({len(t['features'])} numbers the model reads)")
    for f in t["features"]:
        ops = "   ".join(f"{lab.split(' =')[0]}={v:g}" if isinstance(v, float) else f"{lab.split(' =')[0]}={v}"
                       for lab, v, _ in f["ops"])
        print(f"   {f['name']:11s} {f['value']:+11.5f}   {f['calc']:24s} {ops}")
    m = t["model"]
    print(f"\n3) MODEL  {m['key']}  trained on {m['train_rows']} days {m['train_first']} to {m['train_last']}")
    print("   each feature is clipped to its training 1-99% range, then z = (x - training mean) / training SD")
    if m["trees"]:
        print(f"   {len(m['trees'])} boosted trees, depth 2; y = start {m['baseline']:+.6f} + one leaf from each tree")
        for i, tr in enumerate(m["trees"], 1):
            path = " and ".join(f"{p['name']} {'<=' if p['left'] else '> '} {p['cut']:+.5f}" for p in tr["path"])
            print(f"   tree {i:2d}: {path:60s} -> {tr['leaf']:+.6f}")
    else:
        print(f"   linear: y = scale x (intercept + sum coef x z),  scale = {m['scale']:.6f}")
        print(f"   {'feature':11s} {'x clipped':>11s} {'z':>8s} {'coef':>9s} {'adds to y':>11s}")
        for r in m["rows"]:
            print(f"   {r['name']:11s} {r['xc']:+11.5f} {r['z']:+8.2f} {r['coef']:+9.4f} {r['part']:+11.6f}")
        print(f"   {'intercept':11s} {'':11s} {'':8s} {m['intercept']:+9.4f} {m['intercept_part']:+11.6f}")
    if m["fallback"]:
        print(f"   backup model (sent this way live): y = {m['kappa']} x {m['y_model']:+.6f}")
    print(f"   y = {m['y']:+.6f}  (predicted log move from the anchor)")
    o, s = t["output"], t["score"]
    print("\n4) OUTPUT")
    print(f"   anchor    = {o['anchor_how']} = {o['anchor']:g}")
    print(f"   raw price = anchor x exp(y) = {o['anchor']:g} x {o['exp_y']:.6f} = {o['raw']:.4f}")
    print(f"   rounded   = nearest SET tick ({o['tick']:g} baht at this price) = {o['guess']:g}")
    print(f"   actual    = {s['actual']:g}   error = {s['error']:+g}   no-change error = {s['nochange_error']:+g}")
    print(f"   sent live = {s['sent']:g} ({s['status']})")


def site() -> Path:
    """live_week.html: the template with all 20 traces inlined. No server, no internet needed to open it."""
    data = [trace_data(sym, rnd, day) for day in WEEK for rnd in ("morning", "afternoon") for sym in F.STOCKS]
    html = (HERE / "site_template.html").read_text().replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    out = HERE / "live_week.html"
    out.write_text(html)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", action="store_true", help="all five days instead of Friday only")
    ap.add_argument("--trace", nargs=3, metavar=("STOCK", "ROUND", "DATE"),
                    help="one prediction step by step, e.g. --trace KBANK morning 2026-11-13")
    ap.add_argument("--site", action="store_true", help="write live_week.html with all 20 guesses")
    a = ap.parse_args()
    if a.trace:
        trace(a.trace[0], a.trace[1], dt.date.fromisoformat(a.trace[2]))
    elif a.site:
        print(f"wrote {site()}")
    else:
        main(WEEK if a.week else WEEK[-1:])
