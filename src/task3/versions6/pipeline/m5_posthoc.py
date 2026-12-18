"""Task 3 v6 M5 post-hoc: explain the pre-registered M5 results. Changes nothing, decides nothing.

Run after stage C. Re-reads the sealed labels through m5's checked loader (needs --open-sealed).

    .venv/bin/python -m src.task3.versions6.pipeline.m5_posthoc \\
        --config src/task3/versions6/configs/m5.yaml --run-id v6-m5-20261017-a --open-sealed
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.task3.versions6.pipeline.m3_analysis import block_indices, compare
from src.task3.versions6.pipeline.m5 import block_ids, load_symbol


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--open-sealed", action="store_true")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text())
    out = Path(config["artifacts"]["root"]) / args.run_id / "m5"
    summary = json.loads((out / "C_summary.json").read_text())
    pred = pd.read_parquet(out / "B_predictions.parquet")
    origins = sorted(pred["origin"].unique())
    block = dict(zip(origins, block_ids(len(origins), config["test_blocks"])))
    bs = config["inference"]["bootstrap"]
    idx = block_indices(len(origins), bs["block"], bs["resamples"], bs["seed"])
    result = {}
    for symbol in config["symbols"]:
        _, daily = load_symbol(config, symbol, dry_run=False, open_sealed=args.open_sealed)
        close = daily.set_index("trade_date")["close"].astype(float)
        sym = pred[pred["symbol"] == symbol]
        mean = sym.groupby(["mode", "origin"])[["y_hat", "predicted", "last_close"]].mean().reset_index()
        mean["target_close"] = [close[t] for t in sym.groupby(["mode", "origin"])["target"].first().to_numpy()]
        mean["y"] = np.log(mean["target_close"] / mean["last_close"])
        mean["block"] = mean["origin"].map(block)
        drift = summary["symbols"][symbol]["report"]["drift"]["y_hat"]
        rows = {}
        for mode, g in mean.groupby("mode"):
            g = g.sort_values("origin")
            level = g.groupby("block")["y_hat"].transform("mean").to_numpy()
            var = g["y_hat"].to_numpy() - level
            y = g["y"].to_numpy()
            yc = y - g.groupby("block")["y"].transform("mean").to_numpy()
            se = (g["predicted"] - g["target_close"]).to_numpy() ** 2
            se_b0 = (g["last_close"] - g["target_close"]).to_numpy() ** 2
            se_drift = (g["last_close"] * np.exp(drift) - g["target_close"]).to_numpy() ** 2
            gain = se_b0 - se
            top = np.argsort(gain)[::-1][: max(1, len(gain) // 100)]
            keep = np.ones(len(gain), bool)
            keep[top] = False
            rows[mode] = {
                "mean_y_hat": float(g["y_hat"].mean()), "mean_y": float(y.mean()), "drift_y_hat": drift,
                "mean_y_hat_by_block": g.groupby("block")["y_hat"].mean().round(6).to_dict(),
                "excess_mse_level": float(np.mean(level ** 2 - 2 * level * y)),       # log-return units
                "excess_mse_variation": float(np.mean(var ** 2 - 2 * var * y)),
                "corr_within_block": float(np.corrcoef(var, yc)[0, 1]),
                "vs_drift": compare(se, se_drift, idx, config["inference"]["newey_west_lag"]),
                "skill_vs_b0_without_best_1pct": float(1 - np.sqrt(se[keep].mean() / se_b0[keep].mean())),
                "gain_share_best_1pct": float(gain[top].sum() / gain.sum()) if gain.sum() > 0 else None,
            }
        result[symbol] = rows
    (out / "posthoc.json").write_text(json.dumps(result, indent=2, default=str))
    print(json.dumps(result, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
