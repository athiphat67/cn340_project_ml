"""Task 3 v8 M1 data gates (DATA_SPEC §6) for the two stocks and the 16 peers, written as JSON for the M1 report.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.checks.m1_data_gates --run-id v8-m1gates-YYYYMMDD-a

No label or model is touched. Peers have 1m bars only (no official close), so they get the structural gates.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import bars, labels, load, splits, store


def bar_quality(m1: pd.DataFrame) -> dict:
    lo, hi = m1[["open", "close"]].min(axis=1), m1[["open", "close"]].max(axis=1)
    return {"rows": len(m1), "first": str(m1["trade_date"].min()), "last": str(m1["trade_date"].max()),
            "duplicate_bars": int(m1["timestamp"].duplicated().sum()),
            "time_not_increasing": int((m1["timestamp"].diff().dt.total_seconds() <= 0).sum()),
            "ohlc_inconsistent": int(((m1["low"] > lo) | (m1["high"] < hi)).sum()),
            "non_positive_or_missing_price": int((m1[["open", "high", "low", "close"]].isna() | (m1[["open", "high", "low", "close"]] <= 0)).any(axis=1).sum()),
            "unknown_sessions": sorted(set(m1["session"]) - {"morning", "intermission", "afternoon", "closing_label"})}


def coverage(m1: pd.DataFrame) -> dict:
    f = bars.day_facts(m1, [5])
    r_on = np.log(f["O"] / f["atc_close"].shift())
    return {"days": len(f), "bars_per_day_median": float(f["n_cont"].median()),
            "short_days_lt80pct": int((f["n_cont"] < 0.8 * f["n_cont"].median()).sum()),
            "days_without_atc_bar": int(f["atc_close"].isna().sum()),
            "days_missing_am_or_pm": int((~(f["has_am"] & f["has_pm"])).sum()),
            "days_abs_overnight_gt_10pct": [str(d) for d in r_on.index[r_on.abs() > 0.10]],
            "close_range": [float(f["atc_close"].min()), float(f["atc_close"].max())]}


def stock_gates(raw: dict, deltas: list[int]) -> dict:
    built = store.build_symbol(raw, deltas, load.cfg()["orderbook_known_at_close"])
    base, lab = built["base"], built["labels"]
    bad = base[~base["day_ok"]]
    in1m = set(raw["m1"]["trade_date"])
    cal = [d for d in raw["calendar"] if d >= min(in1m)]
    off = set(raw["official"]["trade_date"])
    year = pd.Series([d.year for d in base.index], index=base.index)
    cmp = base[base["has_1m"] & base["C"].notna() & base["atc_close"].notna()]
    out = {
        "atc_equals_official_by_year": {int(y): round(float(g["atc_match"].mean()), 4) for y, g in cmp.groupby(year[cmp.index])},
        "days_not_ok": {str(d): {"has_1m": bool(r.has_1m), "official": bool(pd.notna(r.C)), "atc_bar": bool(pd.notna(r.atc_close)),
                                  "am_pm": [bool(r.has_am), bool(r.has_pm)], "atc_match": bool(r.atc_match)} for d, r in bad.iterrows()},
        "calendar_days_without_1m": [str(d) for d in cal if d not in in1m],
        "1m_days_not_in_calendar": [str(d) for d in sorted(in1m) if d not in set(raw["calendar"])],
        "calendar_days_without_official": [str(d) for d in cal if d not in off],
        "short_days": int(base["short_day"].sum()),
        "zero_rv_days": {str(d): int(((base[f"rv_{d}"] == 0) & base["day_ok"]).sum()) for d in deltas},
        "volume_vs_official_ratio_median_by_year": None,
    }
    ratio = (raw["official"].set_index("trade_date")["volume"] / base["volume"]).dropna()
    out["volume_vs_official_ratio_median_by_year"] = {int(y): round(float(g.median()), 4) for y, g in ratio.groupby([d.year for d in ratio.index])}
    for cut in ("A", "B"):
        f = built["features"][cut]
        out[f"features_{cut}"] = {"columns": list(f.columns), "nan_count_where_day_ok": {c: int(f.loc[base["day_ok"], c].isna().sum()) for c in f.columns}}
    seg = lab.groupby("segment")[[f"origin_{d}" for d in deltas] + ["origin_y"]].sum().astype(int)
    out["origins_by_segment"] = seg.to_dict("index")
    out["origin_last"] = str(lab.index[lab["origin_y"]].max())
    out["dividend_ledger"] = labels.ledger_table(base, raw["ledger"]).astype(str).to_dict("records")
    ob = built["features"]["A"].dropna(subset=["close_side"])
    out["order_book"] = {"days": len(ob), "close_side_share": ob["close_side"].value_counts(normalize=True).round(4).to_dict(),
                         "first": str(ob.index.min())}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    c = load.cfg()
    raw, _ = store.load_raw(c["symbols"])
    result = {"stocks": {s: {"bars": bar_quality(raw[s]["m1"]), **coverage(raw[s]["m1"]), **stock_gates(raw[s], c["deltas"])} for s in c["symbols"]}}
    peers = {}
    for s in c["peers_main"] + c["peers_tertiary"]:
        m1 = load.load_1m(s)
        peers[s] = {**bar_quality(m1), **coverage(m1), "rows_cut_at_blocked": load.WINDOWS[f"1m:{s}"]["rows_cut"]}
    result["peers"] = peers
    result["manifest"] = load.manifest()
    out = load.ROOT / "artifacts/task3/v8" / args.run_id
    out.mkdir(parents=True, exist_ok=False)
    (out / "m1_data_gates.json").write_text(json.dumps(result, indent=1, default=str))
    print(f"wrote {out / 'm1_data_gates.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
