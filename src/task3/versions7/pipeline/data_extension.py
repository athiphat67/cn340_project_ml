"""Task 3 v7 data phase (E13): 1m bars before 2021-01-04 as train-only rows, plus quality checks.

The v5 PIT snapshot cut intraday history at 2021-01-04 because v5 needed SETSMART investor
flows, which start in 2021. v7 does not use them. The source 1m files reach back to April 2017.
This step copies only rows with `trade_date < extension_end_exclusive` from the same source files
the v5 snapshot used (SHA-256 checked against its manifest). The date filter reads the
`trade_date` column of every row but returns no row on or after 2021-01-04, so nothing from the
development, reuse or evaluation windows is copied or reported. Run:

    .venv/bin/python -m src.task3.versions7.pipeline.data_extension \
        --config src/task3/versions7/configs/data.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import yaml

# SET tick-size bands (lower bound THB, tick THB); copied from versions6/pipeline/m0.py.
TICK_BANDS = ((0, 0.01), (2, 0.02), (5, 0.05), (10, 0.10), (25, 0.25),
              (100, 0.50), (200, 1.00), (400, 2.00))


def tick_size(price: float) -> float:
    return [tick for floor, tick in TICK_BANDS if price >= floor][-1]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract(source: Path, end_exclusive: date, out: Path) -> dict[str, Any]:
    table = ds.dataset(source).to_table(filter=pc.field("trade_date") < end_exclusive)
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out, compression="zstd", row_group_size=100_000)
    dates = table["trade_date"]
    return {"rows": table.num_rows, "start": pc.min(dates).as_py().isoformat(),
            "end": pc.max(dates).as_py().isoformat(), "sha256": sha256(out)}


def quality(bars: pd.DataFrame, official: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, Any]:
    """Data checks on one symbol's extension; reported, never used to drop rows."""
    bars = bars.assign(timestamp=pd.to_datetime(bars["timestamp"]))
    trading = bars[bars["session"].isin(["morning", "afternoon"])]
    per_day = trading.groupby("trade_date").size()
    year = pd.to_datetime(pd.Series(per_day.index)).dt.year.to_numpy()
    close_official = official.set_index("trade_date")["close"].astype(float)
    in_range = close_official[(close_official.index >= per_day.index.min())
                              & (close_official.index <= per_day.index.max())]

    atc = bars[bars["session"] == "closing_label"].groupby("trade_date")["close"].last().astype(float)
    atc_vs_official = (atc - atc.index.map(close_official)).dropna()
    last = trading.sort_values("timestamp").groupby("trade_date")["close"].last().astype(float)
    jump = np.log(last.index.map(close_official) / last).dropna()
    first_pm = trading[trading["session"] == "afternoon"].groupby("trade_date")["timestamp"].min()
    pm_year = pd.to_datetime(pd.Series(first_pm.index)).dt.year.to_numpy()
    prices = trading["close"].astype(float).to_numpy()
    off_grid = np.abs(prices / np.vectorize(tick_size)(prices) - np.round(prices / np.vectorize(tick_size)(prices))) > 1e-6

    return {
        "days": int(len(per_day)),
        "bars_per_day_by_year": {int(k): v for k, v in
                                 per_day.groupby(year).agg(["count", "median", "min"]).astype(int)
                                 .to_dict("index").items()},
        "short_days": [str(d) for d in per_day[per_day < cfg["short_day_bars"]].index],
        "flags_all_true": {c: bool(bars[c].all()) for c in
                           ("is_complete", "is_set_trading_window", "timezone_verified", "session_verified")},
        "duplicate_timestamps": int(bars.duplicated(["timestamp"]).sum()),
        "sessions": bars["session"].value_counts().to_dict(),
        "days_without_afternoon": [str(d) for d in sorted(set(per_day.index) - set(first_pm.index))],
        "afternoon_first_bar_mode_by_year": {int(k): v for k, v in first_pm.dt.strftime("%H:%M")
                                             .groupby(pm_year).agg(lambda s: s.mode().iat[0]).items()},
        "intraday_days_not_in_official": [str(d) for d in sorted(set(per_day.index) - set(close_official.index))],
        "official_days_not_in_intraday": [str(d) for d in sorted(set(in_range.index) - set(per_day.index))],
        "atc_bar_days": int(len(atc)),
        "atc_bar_equals_official": int((atc_vs_official == 0).sum()),
        "atc_bar_differs_from_official": {str(d): round(float(v), 3)
                                          for d, v in atc_vs_official[atc_vs_official != 0].items()},
        "atc_jump_abs_p99": round(float(jump.abs().quantile(0.99)), 4),
        "atc_jump_above_flag": {str(d): round(float(v), 4)
                                for d, v in jump[jump.abs() > cfg["atc_jump_flag"]].items()},
        "close_off_tick_grid_share": round(float(off_grid.mean()), 5),
    }


def run(config_path: Path) -> dict[str, Any]:
    cfg = yaml.safe_load(config_path.read_text())
    end = date.fromisoformat(cfg["extension_end_exclusive"])
    v5 = json.loads(Path(cfg["v5_snapshot_manifest"]).read_text())
    if v5["sources"]["intraday_KBANK"]["development_bounds"]["start"] != end.isoformat():
        raise ValueError("extension end must equal the v5 development start")
    official = pd.read_parquet(cfg["official_daily"])
    root = Path(cfg["output_root"])
    if root.exists():
        raise FileExistsError(f"extension already built: {root}")
    summary: dict[str, Any] = {"extension_end_exclusive": end.isoformat(), "sources": {}, "qc": {}}
    for symbol in cfg["symbols"]:
        meta = v5["sources"][f"intraday_{symbol}"]
        source = Path(meta["source_path"])
        if sha256(source) != meta["source_sha256"]:
            raise ValueError(f"{symbol}: source differs from the file the v5 snapshot used")
        out = root / f"intraday_{symbol}.parquet"
        summary["sources"][symbol] = {"source_path": str(source), "source_sha256": meta["source_sha256"],
                                      **extract(source, end, out)}
        bars = pd.read_parquet(out)
        summary["qc"][symbol] = quality(bars, official.loc[official["symbol"] == symbol], cfg["qc"])
    (root / "manifest.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().config), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
