"""Task 3 v8.2c: training rows of the 16 peer stocks for stage 1 (card v8.2c, K21, open question 6).

    .venv/bin/python -m src.task3.versions8.pipeline.peers

Peers have no official daily close, so `C` is the 1m closing-auction price (ATC bar). Dividends: Yahoo dividend dates
(requested only up to 2026-09-04, `data/raw/yahoo_chart/1d/_dividends/task3-v8-peers-div-20261020/`); a row whose
label day t+1 is an XD day is dropped, since its overnight return carries the dividend and the amount is not used.
Peer rows only train stage 1; they are never scored. Same 1m loader (date guard K07) and the same bar, RV and log-HAR
code as KBANK/ADVANC. Writes, under data/final_data/task3-v8-peer-store/: rows_{SYM}.parquet (date, label_date, v,
lrv_d/w/m at Δ = 30, flags), bars_{SYM}_{Δ}m.parquet, manifest.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import bars, features, labels, load

PEERS = [*load.cfg()["peers_main"], *load.cfg()["peers_tertiary"]]
DIVIDENDS = Path("data/raw/yahoo_chart/1d/_dividends/task3-v8-peers-div-20261020")
STORE = Path("data/final_data/task3-v8-peer-store")
DELTA = 30                    # target interval (R0)
IMAGE_DELTAS = (1,)           # v8.2a winner uses 1m bars


def xd_dates(symbol: str) -> set:
    j = json.loads((load.ROOT / DIVIDENDS / f"{symbol}.json").read_text())
    d = pd.to_datetime([e["date"] for e in j["dividends"]], unit="s", utc=True).tz_convert("Asia/Bangkok").date
    return {x for x in d if x < load.blocked_from()}


def peer_rows(symbol: str, m1: pd.DataFrame, calendar: list) -> pd.DataFrame:
    atc = m1[m1["session"] == "closing_label"].groupby("trade_date")["close"].last()
    official = pd.DataFrame({"trade_date": atc.index, "close": atc.to_numpy(), "source": "atc_1m"})
    ledger = pd.DataFrame({"xd_date": [], "dividend_thb": []})
    base = labels.base_daily(dict(symbol=symbol, m1=m1, official=official, ledger=ledger, calendar=calendar), [DELTA])
    lab = labels.add_labels(base, [DELTA])
    f = features.n0(base, DELTA)
    xd = xd_dates(symbol)
    out = pd.DataFrame({"stock": symbol, "date": pd.to_datetime(lab.index), "label_date": pd.to_datetime(lab["next_date"]),
                        "v": lab[f"v_{DELTA}"], "lrv_d": f["lrv_d"], "lrv_w": f["lrv_w"], "lrv_m": f["lrv_m"]})
    out["xd_next"] = [d in xd for d in lab["next_date"]]
    out["ok_v"] = (lab["v_ok"].astype(bool) & (lab[f"v_{DELTA}"] > 0) & ~out["xd_next"] & out[["lrv_d", "lrv_w", "lrv_m"]].notna().all(axis=1)
                   & (out["date"] <= pd.Timestamp(load.cfg()["last_origin"]))).to_numpy()
    return out.reset_index(drop=True)


def write(out: Path) -> dict:
    m1 = {s: load.load_1m(s) for s in PEERS + list(load.cfg()["symbols"])}
    calendar = labels.trading_days(load.load_calendar_2021(), {}, {s: set(m["trade_date"]) for s, m in m1.items()})
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for s in PEERS:
        r = peer_rows(s, m1[s], calendar)
        r.to_parquet(out / f"rows_{s}.parquet", index=False)
        for d in IMAGE_DELTAS:
            bars.build_bars(m1[s], d).to_parquet(out / f"bars_{s}_{d}m.parquet", index=False)
        ok = r[r["ok_v"]]
        summary[s] = {"days": len(r), "ok_v": int(len(ok)), "first": str(ok["date"].min().date()), "last": str(ok["date"].max().date()),
                      "xd_rows_dropped": int(r["xd_next"].sum()), "xd_dates": len(xd_dates(s)),
                      "max_date_read": str(m1[s]["trade_date"].max())}
    manifest = {"peers": summary, "calendar_days": len(calendar), **load.manifest()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    (out / "calendar.json").write_text(json.dumps([str(d) for d in calendar]))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=load.ROOT / STORE)
    args = parser.parse_args()
    print(pd.DataFrame(write(args.out)).T.to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
