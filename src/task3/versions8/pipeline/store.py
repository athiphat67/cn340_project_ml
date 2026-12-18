"""Task 3 v8 feature store: per stock a labels table, a feature table per cutoff, and the Δ-minute bars.

    .venv/bin/python -m src.task3.versions8.pipeline.store

Files under the store directory (data/final_data/task3-v8-feature-store/, not tracked):
    labels_{SYM}.parquet      per day: price facts, flags, y, v_Δ, segment, origin_{Δ}
    features_A_{SYM}.parquet  features known when the official close prints (no S6 column, by construction)
    features_B_{SYM}.parquet  cutoff A plus `fut_post` (futures 16:45-16:55)
    bars_{SYM}_{Δ}m.parquet   bars for the CNN input
    manifest.json             sha256 of every file read, windows returned, config, git commit, code hash
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import date
from pathlib import Path

import pandas as pd

from src.task3.versions8.pipeline import bars, features, labels, load, splits

PIPELINE = Path(__file__).resolve().parent


def load_raw(symbols: list[str]) -> tuple[dict[str, dict], list[date]]:
    """Raw frames per stock plus the shared trading calendar."""
    m1 = {s: load.load_1m(s) for s in symbols}
    official = {s: load.load_official(s) for s in symbols}
    calendar = labels.trading_days(load.load_calendar_2021(), official, {s: set(m1[s]["trade_date"]) for s in symbols})
    raw = {s: dict(symbol=s, m1=m1[s], official=official[s], ledger=load.load_ledger(s), calendar=calendar,
                   setsmart=load.load_setsmart(s), futures=load.load_futures_daily(30)) for s in symbols}
    return raw, calendar


def build_symbol(raw: dict, deltas: list[int], orderbook_known_at_close: bool) -> dict:
    """base/labels/features for one stock from raw frames only, so tests can alter raw rows and rebuild."""
    base = labels.base_daily(raw, deltas)
    lab = labels.add_labels(base, deltas)
    kw = dict(setsmart=raw.get("setsmart"), futures=raw.get("futures"), orderbook_known_at_close=orderbook_known_at_close)
    feats = {c: features.build_wide(base, deltas, c, **kw) for c in ("A", "B")}
    last = load.cfg()["last_origin"]
    lab["segment"] = [splits.segment(d) for d in lab.index]
    for d in deltas:
        cols = [c for c in features.N0 if not c.startswith("lrv_")] + [f"lrv_{k}_{d}" for k in "dwm"]
        lab[f"n0_ok_{d}"] = feats["A"][cols].notna().all(axis=1)
        # v = 0 (no move overnight nor inside the next day) has no log: the row leaves the v target, never floored
        lab[f"origin_{d}"] = lab[f"n0_ok_{d}"] & lab["v_ok"] & (lab[f"v_{d}"] > 0) & (lab.index <= last)
    lab["origin_y"] = lab["y_ok"] & lab[f"n0_ok_{deltas[1]}"] & (lab.index <= last)
    return {"base": base, "labels": lab, "features": feats}


def code_hash() -> str:
    h = hashlib.sha256()
    for p in sorted(PIPELINE.glob("*.py")):
        h.update(p.read_bytes())
    return h.hexdigest()


def write(out: Path) -> dict:
    c = load.cfg()
    symbols, deltas = c["symbols"], c["deltas"]
    raw, _ = load_raw(symbols)
    out.mkdir(parents=True, exist_ok=True)
    rows = {}
    for s in symbols:
        built = build_symbol(raw[s], deltas, c["orderbook_known_at_close"])
        built["labels"].to_parquet(out / f"labels_{s}.parquet")
        for cut, f in built["features"].items():
            f.to_parquet(out / f"features_{cut}_{s}.parquet")
        for d in deltas:
            bars.build_bars(raw[s]["m1"], d).to_parquet(out / f"bars_{s}_{d}m.parquet", index=False)
        lab = built["labels"]
        rows[s] = {"days": len(lab), "origin_y": int(lab["origin_y"].sum()),
                   **{f"origin_{d}": int(lab[f"origin_{d}"].sum()) for d in deltas}}
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    manifest = {"git_commit": commit, "code_sha256": code_hash(), "config": json.loads(json.dumps(c, default=str)),
                "rows": rows, **load.manifest()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=load.ROOT / load.cfg()["store"])
    args = parser.parse_args()
    print(json.dumps(write(args.out)["rows"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
