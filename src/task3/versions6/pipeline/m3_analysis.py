"""Task 3 v6 M3 analysis: are the M3 results real or luck?

Reads the finished M2/M3 predictions (outer validation, 740 consecutive days per symbol) and
tests every distinct (run, mode) against B0 with a Diebold-Mariano test (Newey-West variance)
and a moving-block bootstrap, then counts how many independent tests the family really is
(Li & Ji 2005 on the correlation of the loss differentials). Trains nothing, chooses nothing.

    .venv/bin/python -m src.task3.versions6.pipeline.m3_analysis \
        --config src/task3/versions6/configs/m3_analysis.yaml --run-id v6-m3-analysis-YYYYMMDD-a
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml
from scipy.stats import norm


def dm(d: np.ndarray, lag: int) -> tuple[float, float]:
    """One-sided DM on d = loss(candidate) - loss(comparator), Newey-West (Bartlett) variance.

    Returns (statistic, p-value for "candidate has lower loss", i.e. mean(d) < 0)."""
    centred = d - d.mean()
    lrv = centred @ centred / len(d)
    for k in range(1, lag + 1):
        lrv += 2 * (1 - k / (lag + 1)) * (centred[k:] @ centred[:-k]) / len(d)
    stat = d.mean() / np.sqrt(lrv / len(d))
    return float(stat), float(norm.cdf(stat))


def block_indices(n: int, block: int, resamples: int, seed: int) -> np.ndarray:
    """(resamples, n) moving-block bootstrap indices over a time-ordered series."""
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(resamples, int(np.ceil(n / block))))
    return (starts[:, :, None] + np.arange(block)).reshape(resamples, -1)[:, :n]


def effective_tests(corr: np.ndarray) -> float:
    """Li & Ji (2005): sum over eigenvalues of I(|l| >= 1) + (|l| - floor(|l|))."""
    eig = np.round(np.abs(np.linalg.eigvalsh(corr)), 8)  # 4.9999999 must count as 5, not as ~2
    return float(np.sum((eig >= 1) + (eig - np.floor(eig))))


def load(config: dict[str, Any]) -> tuple[pd.DataFrame, dict[tuple[str, str, str], pd.DataFrame]]:
    """Per-symbol truth table (740 rows, time order) and per-(run, mode, symbol) seed-level frames."""
    labels = pd.read_parquet(config["labels"])
    folds = json.loads(Path(config["fold_manifest"]).read_text())["folds"]
    truth = labels[labels["fold"] > 0].sort_values(["symbol", "origin"]).reset_index(drop=True)
    # constant drift: y-hat = mean y of the fold's full train, per symbol (post-hoc reference, not a test)
    drift = {}
    for fold in folds:
        train = labels["origin"].isin(pd.to_datetime(fold["train_dates"]).date)
        for symbol, mean in labels[train].groupby("symbol")["y"].mean().items():
            drift[(symbol, fold["fold_id"])] = mean
    truth["drift_pred"] = truth["last_close"] * np.exp([drift[(s, f)] for s, f in zip(truth["symbol"], truth["fold"])])
    runs = {}
    skip = {tuple(x) for x in config["duplicates"]}
    for name, path in config["runs"].items():
        frame = pd.read_parquet(path)
        for (mode, symbol), rows in frame.groupby(["mode", "symbol"]):
            if (name, mode) not in skip:
                runs[(name, mode, symbol)] = rows
    return truth, runs


def per_day(truth: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """Seed-mean squared error and seed-mean prediction per validation day, aligned to `truth`."""
    rows = rows.assign(se=(rows["predicted"] - rows["target_close"]) ** 2)
    agg = rows.groupby("origin").agg(se=("se", "mean"), pred=("predicted", "mean"))
    out = agg.reindex(truth["origin"])
    if out.isna().any().any():
        raise ValueError("candidate does not cover every validation day")
    return out.reset_index(drop=True)


def compare(se_c: np.ndarray, se_b: np.ndarray, idx: np.ndarray, lag: int) -> dict[str, float]:
    d = se_c - se_b
    stat, p = dm(d, lag)
    skill = 1 - np.sqrt(se_c.mean() / se_b.mean())
    boot = 1 - np.sqrt(se_c[idx].mean(axis=1) / se_b[idx].mean(axis=1))
    centred = d[idx].mean(axis=1) - d.mean()
    return {"skill": float(skill), "ci_low": float(np.quantile(boot, 0.025)), "ci_high": float(np.quantile(boot, 0.975)),
            "boot_se": float(boot.std()), "dm_stat": stat, "dm_p": p,
            "boot_p": float(np.mean(centred <= d.mean()))}


def peer_analysis(path: str, lag: int, block: int, resamples: int, seed: int) -> dict[str, Any]:
    """M4 T2 on unseen peers (pre-registered in 08_M4_REPORT.md §0). Error in log-return units so stocks
    at different price levels weigh the same; every peer of a day is resampled together."""
    frame = pd.read_parquet(path)
    rows = frame.groupby(["mode", "symbol", "origin"]).agg(y=("y", "first"), y_hat=("y_hat", "mean"),
                                                           fold=("fold", "first")).reset_index()
    days = np.array(sorted(rows["origin"].unique()))
    day_of = {d: i for i, d in enumerate(days)}
    idx = block_indices(len(days), block, resamples, seed)

    def daily(values: pd.Series, origin: pd.Series) -> np.ndarray:
        return np.bincount(origin.map(day_of).to_numpy(), weights=values.to_numpy(), minlength=len(days))

    by_mode = {m: g.set_index(["symbol", "origin"]).sort_index() for m, g in rows.groupby("mode")}
    any_mode = next(iter(by_mode.values()))
    origin = any_mode.index.get_level_values("origin").to_series(index=any_mode.index)
    count = daily(pd.Series(1.0, index=any_mode.index), origin)
    sq_b0 = daily(any_mode["y"] ** 2, origin)

    def versus(cand: str, comp: str | None) -> dict[str, float]:
        sq_c = daily((by_mode[cand]["y_hat"] - by_mode[cand]["y"]) ** 2, origin)
        sq_r = sq_b0 if comp is None else daily((by_mode[comp]["y_hat"] - by_mode[comp]["y"]) ** 2, origin)
        stat, p = dm((sq_c - sq_r) / count, lag)
        boot = 1 - np.sqrt(sq_c[idx].sum(axis=1) / sq_r[idx].sum(axis=1))
        return {"skill": float(1 - np.sqrt(sq_c.sum() / sq_r.sum())), "ci_low": float(np.quantile(boot, 0.025)),
                "ci_high": float(np.quantile(boot, 0.975)), "dm_stat": stat, "dm_p": p}

    def ranking(mode: str) -> dict[str, float]:
        g = by_mode[mode].reset_index()
        key = [g["symbol"], g["fold"]]
        a = (g["y_hat"] - g.groupby(key)["y_hat"].transform("mean")).to_numpy()
        b = (g["y"] - g.groupby(key)["y"].transform("mean")).to_numpy()
        o = g["origin"]
        sab, saa, sbb = (daily(pd.Series(v), o) for v in (a * b, a * a, b * b))
        r = float(sab.sum() / np.sqrt(saa.sum() * sbb.sum()))
        boot = sab[idx].sum(axis=1) / np.sqrt(saa[idx].sum(axis=1) * sbb[idx].sum(axis=1))
        return {"corr_within": r, "ci_low": float(np.quantile(boot, 0.025)), "ci_high": float(np.quantile(boot, 0.975)),
                "p": float(np.mean(boot - r >= r))}

    per_peer = {}
    for symbol, g in rows.groupby("symbol"):
        piv = g.pivot_table(index="origin", columns="mode", values=["y_hat", "y"], aggfunc="first")
        y = piv["y"].iloc[:, 0]
        per_peer[symbol] = {"rows": int(len(y)), **{m: float(1 - np.sqrt(((piv["y_hat"][m] - y) ** 2).mean() / (y ** 2).mean()))
                                                    for m in piv["y_hat"].columns}}
    return {"rows": int(count.sum()), "days": len(days), "peers": int(rows["symbol"].nunique()),
            "P1_hybrid_vs_b0": versus("hybrid", None), "P2_hybrid_vs_numbers": versus("hybrid", "numbers"),
            "P3_numbers_ranking": ranking("numbers"),
            "report": {"numbers_vs_b0": versus("numbers", None), "image_vs_b0": versus("image", None),
                       "hybrid_ranking": ranking("hybrid"), "image_ranking": ranking("image")},
            "skill_per_peer": per_peer}


def run(config_path: Path, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "m3_analysis"
    if out.exists():
        raise FileExistsError(f"run output already exists: {out}")
    truth, runs = load(config)
    lag, bs = config["newey_west_lag"], config["bootstrap"]
    rows, diffs = [], {}
    for symbol in config["symbols"]:
        t = truth[truth["symbol"] == symbol].reset_index(drop=True)
        se_b = ((t["last_close"] - t["target_close"]) ** 2).to_numpy()
        se_drift = ((t["drift_pred"] - t["target_close"]) ** 2).to_numpy()
        idx = block_indices(len(t), bs["block"], bs["resamples"], bs["seed"])
        rows.append({"symbol": symbol, "run": "drift", "mode": "constant", **compare(se_drift, se_b, idx, lag)})
        for (name, mode, sym), frame in runs.items():
            if sym != symbol:
                continue
            day = per_day(t, frame)
            se_c = day["se"].to_numpy()
            # fold-mean-only twin: each fold's prediction replaced by its fold-average y-hat (keeps only the level)
            yhat = np.log(day["pred"].to_numpy() / t["last_close"].to_numpy())
            level = pd.Series(yhat).groupby(t["fold"].to_numpy()).transform("mean").to_numpy()
            se_level = (t["last_close"].to_numpy() * np.exp(level) - t["target_close"].to_numpy()) ** 2
            res = {"symbol": symbol, "run": name, "mode": mode, **compare(se_c, se_b, idx, lag)}
            res.update({f"vs_drift_{k}": v for k, v in compare(se_c, se_drift, idx, lag).items()
                        if k in ("skill", "dm_p", "ci_low", "ci_high")})
            res.update({f"vs_level_{k}": v for k, v in compare(se_c, se_level, idx, lag).items()
                        if k in ("skill", "dm_p", "ci_low", "ci_high")})
            gain = se_b - se_c
            top = np.sort(gain)[::-1]
            res["gain_share_top_1pct"] = float(top[: max(1, len(top) // 100)].sum() / gain.sum()) if gain.sum() > 0 else None
            y = np.log(t["target_close"] / t["last_close"]).to_numpy()
            res["yhat_std_over_y_std"] = float(yhat.std() / y.std())
            # exploratory (chosen after seeing the level bets): day-to-day ordering with each fold's level removed
            demean = lambda v: v - pd.Series(v).groupby(t["fold"].to_numpy()).transform("mean").to_numpy()
            a, b = demean(yhat), demean(y)
            r = float(np.corrcoef(a, b)[0, 1])
            boot = np.array([np.corrcoef(a[i], b[i])[0, 1] for i in idx])
            res.update({"corr_within_fold": r, "corr_ci_low": float(np.quantile(boot, 0.025)),
                        "corr_ci_high": float(np.quantile(boot, 0.975)), "corr_p": float(np.mean(boot - r >= r))})
            rows.append(res)
            diffs[(symbol, name, mode)] = se_c - se_b
    table = pd.DataFrame(rows)

    # how many independent tests: correlation of the loss differentials (both symbols share the 740 dates)
    keys = sorted(diffs)
    corr = np.corrcoef(np.stack([diffs[k] for k in keys]))
    m_eff = effective_tests(corr)
    by_symbol = {s: effective_tests(np.corrcoef(np.stack([diffs[k] for k in keys if k[0] == s]))) for s in config["symbols"]}
    family = table[table["run"] != "drift"].copy()
    family["dm_p_bonferroni_meff"] = np.minimum(1.0, family["dm_p"] * m_eff)
    off = corr[np.triu_indices_from(corr, 1)]
    same_symbol = np.array([keys[i][0] == keys[j][0] for i, j in zip(*np.triu_indices_from(corr, 1))])

    # H5 bound: hybrid vs numbers-only in the same run, per symbol
    h5 = []
    for symbol in config["symbols"]:
        t = truth[truth["symbol"] == symbol].reset_index(drop=True)
        idx = block_indices(len(t), bs["block"], bs["resamples"], bs["seed"])
        for name in config["runs"]:
            if (name, "hybrid", symbol) in runs:
                key = (name, "numbers", symbol)  # H2/H3 numbers-only is a duplicate of the first run's
                numbers = runs[key] if key in runs else runs[(next(iter(config["runs"])), "numbers", symbol)]
                h5.append({"symbol": symbol, "run": name, **compare(per_day(t, runs[(name, "hybrid", symbol)])["se"].to_numpy(),
                                                                       per_day(t, numbers)["se"].to_numpy(), idx, lag)})
    summary = {"run_id": run_id, "tests": len(keys), "m_eff_all": m_eff, "m_eff_by_symbol": by_symbol,
               "corr_median_same_symbol": float(np.median(off[same_symbol])),
               "corr_median_cross_symbol": float(np.median(off[~same_symbol])),
               "table": family.to_dict("records") + table[table["run"] == "drift"].to_dict("records"),
               "h5_hybrid_vs_numbers": h5}
    if config.get("peer_predictions"):
        summary["peers"] = peer_analysis(config["peer_predictions"], lag, bs["block"], bs["resamples"], bs["seed"])
    out.mkdir(parents=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    s = run(args.config, args.run_id)
    print(json.dumps({k: v for k, v in s.items() if k not in ("table", "h5_hybrid_vs_numbers", "peers")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
