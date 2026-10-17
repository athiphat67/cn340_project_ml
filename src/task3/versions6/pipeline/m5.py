"""Task 3 v6 M5: the one-time test of the M2 reference config on the reuse window (09_M5_PLAN.md, LOCKED).

Three stages, each run on its own (plan §4):

    A  fit hybrid / numbers / image x 10 seeds on all development origins; never reads a sealed file
    B  build the test inputs and predict, without reading any label; needs --open-sealed
    C  join the labels and score S1-S3 exactly as pre-registered (plan §5); needs --open-sealed

--dry-run swaps the test window for the last 249 development origins and reads no sealed file.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions6.pipeline.m5 \\
        --config src/task3/versions6/configs/m5.yaml --run-id v6-m5-dryrun-YYYYMMDD-a --stage A --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from datetime import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import yaml

from src.task3.versions6.pipeline.features import build_f0
from src.task3.versions6.pipeline.images import eligible_bars
from src.task3.versions6.pipeline.m0 import _digest, _read_development, build_symbol, load_population
from src.task3.versions6.pipeline.m1 import evaluate_gates, inner_split, last_close_at_cutoff, score
from src.task3.versions6.pipeline.m2 import MODES, _spec, assemble, fit_predict, mean_score, predict_from_state
from src.task3.versions6.pipeline.m3_analysis import block_indices, compare, peer_analysis

INPUT_KEYS = ["symbol", "origin", "target", "last_close"]


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_sealed(path: Path, expected: str, allowed: bool) -> pd.DataFrame:
    """The only way v6 reads a sealed file: explicit permission, then the recorded hash, then decode."""
    if not allowed:
        raise PermissionError(f"{path} is sealed; pass --open-sealed (09_M5_PLAN.md §4)")
    if sha256(path) != expected:
        raise ValueError(f"sealed file hash differs from the manifest: {path}")
    return pd.read_parquet(path)


def block_ids(n: int, k: int) -> np.ndarray:
    """Block id 1..k for n time-ordered rows, as equal and consecutive as possible (D7 "folds")."""
    return np.concatenate([np.full(len(part), i + 1) for i, part in enumerate(np.array_split(np.arange(n), k))])


def windows(config: dict[str, Any], dry_run: bool) -> tuple[list[str], pd.DataFrame]:
    """(training origin dates, test frame with origin/target). Real: v5.2 eligible dates (plan §3)."""
    population = load_population(config)
    calendar = json.loads(Path(config["data"]["calendar"]["path"]).read_text())["dates"]
    if hashlib.sha256(Path(config["data"]["calendar"]["path"]).read_bytes()).hexdigest() != config["data"]["calendar"]["sha256"]:
        raise ValueError("calendar SHA-256 differs from the config")
    origins = [str(d) for d in population["origin"]]
    if dry_run:
        n, purge = config["dry_run"]["test_origins"], config["dry_run"]["purge_sessions"]
        test = population.iloc[-n:][["origin", "target"]].reset_index(drop=True)
        return origins[: len(origins) - n - purge], test
    tp = config["test_population"]
    eligible = json.loads(Path(tp["path"]).read_text())["eligible_dates"]
    if _digest(eligible) != tp["eligible_dates_sha256"]:
        raise ValueError("test population digest differs from the plan")
    position = {d: i for i, d in enumerate(calendar)}
    pairs = [(d, calendar[position[d] + 1]) for d in eligible
             if position[d] + 1 < len(calendar) and calendar[position[d] + 1] in set(eligible)]
    if len(pairs) != tp["expected_origins"]:
        raise ValueError(f"expected {tp['expected_origins']} test origins, got {len(pairs)}")
    test = pd.DataFrame({"origin": pd.to_datetime([o for o, _ in pairs]).date,
                         "target": pd.to_datetime([t for _, t in pairs]).date})
    return origins, test


def corrupt_after(bars: pd.DataFrame, daily: pd.DataFrame, day, cutoff: time) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Copies where everything not public at `day` 15:59 (later bars, own and later closes) is 1e6."""
    bars, daily = bars.copy(), daily.copy()
    end = pd.to_datetime(bars["bar_end"])
    seconds = end.dt.hour * 3600 + end.dt.minute * 60 + end.dt.second
    late = (bars["trade_date"] > day) | ((bars["trade_date"] == day)
                                         & (seconds > cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second))
    for column in ("open", "high", "low", "close"):
        bars[column] = bars[column].astype(float)
        bars.loc[late, column] = 1e6
    daily["close"] = daily["close"].astype(float)
    daily.loc[daily["trade_date"] >= day, "close"] = 1e6
    return bars, daily


def symbol_inputs(bars: pd.DataFrame, daily: pd.DataFrame, symbol: str, test: pd.DataFrame, config: dict[str, Any],
                  flag: float, pit_days: list) -> dict[str, Any]:
    """Images, numbers and L_t of one symbol on the test origins. Reads no label; F0 rows that cannot be
    built are a technical failure (D6), so the stage stops before anything is predicted."""
    cutoff, spec = time.fromisoformat(config["label"]["cutoff"]), _spec(config)
    f0 = build_f0(bars, daily, symbol, cutoff)
    missing = [str(o) for o in test["origin"] if o not in f0.index or not np.isfinite(f0.loc[o].to_numpy()).all()]
    if missing:
        raise ValueError(f"{symbol}: no complete F0 on {len(missing)} test origins, first {missing[:3]}")
    for day in pit_days:  # the real-data form of the M2 leakage review, re-run on these inputs
        b2, d2 = corrupt_after(bars, daily, day, cutoff)
        if not np.array_equal(build_f0(b2, d2, symbol, cutoff).loc[day].to_numpy(), f0.loc[day].to_numpy()):
            raise AssertionError(f"{symbol}: F0 on {day} changes when later data changes")
    frame = test.assign(symbol=symbol, last_close=last_close_at_cutoff(bars, test["origin"], cutoff).to_numpy())
    numbers = np.column_stack([f0.reindex(test["origin"]).to_numpy(dtype=np.float64), np.full(len(test), flag)])
    return {"image": build_symbol(bars, test, spec)[0].astype(np.float32), "numbers": numbers,
            "frame": frame[INPUT_KEYS]}


def _closing(bars: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Peer "official close" = close of the closing_label bar (equal to official_daily on KBANK/ADVANC)."""
    close = bars.loc[bars["session"] == "closing_label"].sort_values("timestamp").groupby("trade_date")["close"].last()
    return pd.DataFrame({"symbol": symbol, "trade_date": close.index, "close": close.astype(float).to_numpy()})


def load_symbol(config: dict[str, Any], symbol: str, dry_run: bool, open_sealed: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    dev, data = Path(config["data"]["snapshot_root"]), config["data"]
    bars = _read_development(dev / f"intraday_{symbol}.parquet")
    daily = _read_development(dev / "official_daily.parquet")
    if not dry_run:
        sealed = Path(data["sealed_root"])
        bars = pd.concat([bars, read_sealed(sealed / f"intraday_{symbol}.parquet",
                                            data["sealed_sha256"][f"intraday_{symbol}.parquet"], open_sealed)],
                         ignore_index=True)
        daily = pd.concat([daily, read_sealed(sealed / "official_daily.parquet",
                                              data["sealed_sha256"]["official_daily.parquet"], open_sealed)],
                          ignore_index=True)
    return bars, daily[daily["symbol"] == symbol]


def load_peer(config: dict[str, Any], path: Path, dry_run: bool, open_sealed: bool) -> tuple[str, pd.DataFrame]:
    peers = config["test_peers"]
    symbol = path.name.split("_")[0]
    bars = _read_development(path)
    if not dry_run:
        if sha256(Path(peers["manifest"])) != peers["manifest_sha256"]:
            raise ValueError("peer snapshot manifest differs from the config")
        expected = json.loads(Path(peers["manifest"]).read_text())["sources"][f"{symbol}_1m"]["sealed_sha256"]
        bars = pd.concat([bars, read_sealed(Path(peers["sealed_root"]) / path.name, expected, open_sealed)],
                         ignore_index=True)
    return symbol, bars


def stage_a(config: dict[str, Any], out: Path, dry_run: bool) -> dict[str, Any]:
    train_dates, _ = windows(config, dry_run)
    data = assemble(config)  # development only
    frame = data["frame"]
    parts = inner_split(train_dates, config["inner_split"]["val_share"], config["inner_split"]["gap_sessions"])
    rows = {k: np.flatnonzero(frame["origin"].isin(pd.to_datetime(parts[k]).date).to_numpy())
            for k in ("inner_train", "inner_val")}
    models = []
    for mode in MODES:
        for seed in config["seeds"]:
            result = fit_predict(data, rows["inner_train"], rows["inner_val"], rows["inner_val"], mode, seed,
                                 config["train"])
            path = out / f"A_{mode}_{seed}.pt"
            torch.save(result["state"], path)
            models.append({"mode": mode, "seed": seed, "file": path.name, "sha256": sha256(path),
                           "epochs_run": result["epochs_run"], "best_epoch": result["best_epoch"],
                           "inner_val_mse": result["inner_val_mse"], "inner_val_zero_mse": result["inner_val_zero_mse"]})
            print(f"A {mode:7s} seed {seed}: epochs {result['epochs_run']:3d} best {result['best_epoch']:3d} "
                  f"val {result['inner_val_mse']:.4f} (zero {result['inner_val_zero_mse']:.4f})", flush=True)
    manifest = {"stage": "A", "dry_run": dry_run, "train_origins": len(train_dates),
                "train_first_last": [train_dates[0], train_dates[-1]],
                "inner_train": len(parts["inner_train"]), "inner_val": len(parts["inner_val"]),
                "inner_train_sha256": _digest(parts["inner_train"]), "inner_val_sha256": _digest(parts["inner_val"]),
                "models": models}
    (out / "A_manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def stage_b(config: dict[str, Any], out: Path, dry_run: bool, open_sealed: bool) -> dict[str, Any]:
    manifest_a = json.loads((out / "A_manifest.json").read_text())
    if manifest_a["dry_run"] != dry_run:
        raise ValueError("stage A was fitted for the other mode (dry run vs real)")
    for model in manifest_a["models"]:
        if sha256(out / model["file"]) != model["sha256"]:
            raise ValueError(f"model file changed after stage A: {model['file']}")
    _, test = windows(config, dry_run)
    pit_days = [test["origin"].iloc[i] for i in (0, len(test) // 2, len(test) - 1)]
    inputs = []
    for flag, symbol in enumerate(config["symbols"]):
        bars, daily = load_symbol(config, symbol, dry_run, open_sealed)
        inputs.append(symbol_inputs(bars, daily, symbol, test, config, float(flag), pit_days))
    peer_inputs, peer_rows = [], {}
    for path in sorted(Path(config["test_peers"]["dev_root"]).glob("*_1m.parquet")):
        symbol, bars = load_peer(config, path, dry_run, open_sealed)
        days = set(eligible_bars(bars, time.fromisoformat(config["label"]["cutoff"]))["trade_date"].unique())
        daily = _closing(bars, symbol)
        f0 = build_f0(bars, daily, symbol, time.fromisoformat(config["label"]["cutoff"]))
        ok = [o in days and o in f0.index and np.isfinite(f0.loc[o].to_numpy()).all() for o in test["origin"]]
        peer_rows[symbol] = int(sum(ok))
        if any(ok):  # peers are not the D6 population: a missing peer day is counted, not a failure
            sub = test[ok].reset_index(drop=True)
            checked = [d for d in pit_days if d in set(sub["origin"])] if not peer_inputs else []  # first peer only
            peer_inputs.append(symbol_inputs(bars, daily, symbol, sub, config, config["test_peers"]["symbol_flag"],
                                             checked))
    records, peer_records = [], []
    for model in manifest_a["models"]:
        state = torch.load(out / model["file"], weights_only=False)
        for group, sink in ((inputs, records), (peer_inputs, peer_records)):
            for part in group:
                y_hat = predict_from_state(state, part["image"], part["numbers"])
                sink.append(part["frame"].assign(mode=model["mode"], seed=model["seed"], y_hat=y_hat,
                                                 predicted=part["frame"]["last_close"].to_numpy() * np.exp(y_hat)))
    predictions, peers = pd.concat(records, ignore_index=True), pd.concat(peer_records, ignore_index=True)
    if not (np.isfinite(predictions["y_hat"]).all() and np.isfinite(peers["y_hat"]).all()):
        raise ValueError("non-finite prediction (technical failure, D7)")
    predictions.to_parquet(out / "B_predictions.parquet", index=False)
    peers.to_parquet(out / "B_peer_predictions.parquet", index=False)
    manifest = {"stage": "B", "dry_run": dry_run, "test_origins": len(test),
                "test_first_last": [str(test["origin"].iloc[0]), str(test["origin"].iloc[-1])],
                "test_origin_sha256": _digest([str(o) for o in test["origin"]]),
                "pit_checked_days": [str(d) for d in pit_days], "rows_per_peer": peer_rows,
                "predictions_sha256": sha256(out / "B_predictions.parquet"),
                "peer_predictions_sha256": sha256(out / "B_peer_predictions.parquet")}
    (out / "B_manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def stage_c(config: dict[str, Any], out: Path, dry_run: bool, open_sealed: bool) -> dict[str, Any]:
    manifest_b = json.loads((out / "B_manifest.json").read_text())
    if manifest_b["dry_run"] != dry_run:
        raise ValueError("stage B ran in the other mode (dry run vs real)")
    for key, name in (("predictions_sha256", "B_predictions.parquet"), ("peer_predictions_sha256", "B_peer_predictions.parquet")):
        if sha256(out / name) != manifest_b[key]:
            raise ValueError(f"{name} changed after stage B")
    predictions = pd.read_parquet(out / "B_predictions.parquet")
    peers = pd.read_parquet(out / "B_peer_predictions.parquet")
    inf, gates, alpha = config["inference"], config["gates"], config["inference"]["alpha"]
    origins = sorted(predictions["origin"].unique())
    block_of = dict(zip(origins, block_ids(len(origins), config["test_blocks"])))
    idx = block_indices(len(origins), inf["bootstrap"]["block"], inf["bootstrap"]["resamples"], inf["bootstrap"]["seed"])

    # labels are joined here and nowhere earlier
    closes = {}
    for symbol in config["symbols"]:
        _, daily = load_symbol(config, symbol, dry_run, open_sealed)
        closes[symbol] = daily.set_index("trade_date")["close"].astype(float)
    for path in sorted(Path(config["test_peers"]["dev_root"]).glob("*_1m.parquet")):
        symbol, bars = load_peer(config, path, dry_run, open_sealed)
        closes[symbol] = _closing(bars, symbol).set_index("trade_date")["close"]
    label = lambda f: f.assign(target_close=[closes[s].get(t, np.nan) for s, t in zip(f["symbol"], f["target"])],
                               fold=f["origin"].map(block_of))
    predictions, peers = label(predictions), label(peers)
    if predictions["target_close"].isna().any():
        raise ValueError("a KBANK/ADVANC test target has no official close")
    peers = peers.dropna(subset=["target_close"])  # a peer target day without a closing bar is not scored
    for f in (predictions, peers):
        f["y"] = np.log(f["target_close"] / f["last_close"])

    # constant drift (report only): mean y of each symbol over the training origins
    train_dates, _ = windows(config, dry_run)
    drift = {}
    for symbol in config["symbols"]:
        d = closes[symbol]
        bars, daily = load_symbol(config, symbol, dry_run, open_sealed)
        population = load_population(config)
        train = population[population["origin"].isin(pd.to_datetime(train_dates).date)]
        lc = last_close_at_cutoff(bars, train["origin"], time.fromisoformat(config["label"]["cutoff"]))
        drift[symbol] = float(np.mean(np.log(train["target"].map(d).to_numpy() / lc.to_numpy())))

    def extra_report(sym: pd.DataFrame, per: dict[str, list], one: pd.DataFrame) -> dict[str, Any]:
        """Plan §5 report-only rows: error shape, direction on moving days, calendar quarters."""
        quarter = pd.PeriodIndex(pd.to_datetime(one["origin"]), freq="Q").astype(str).to_numpy()
        se_b0 = (one["last_close"] - one["target_close"]).to_numpy() ** 2
        moved = (one["target_close"] != one["last_close"]).to_numpy()
        actual = np.sign((one["target_close"] - one["last_close"]).to_numpy())
        out_ = {"b0_by_quarter": {q: float(np.sqrt(se_b0[quarter == q].mean())) for q in sorted(set(quarter))},
                "quarter_rows": {q: int((quarter == q).sum()) for q in sorted(set(quarter))}, "moving_days": int(moved.sum())}
        for m in MODES:
            mean_pred = sym[sym["mode"] == m].groupby("origin")["predicted"].mean().reindex(one["origin"]).to_numpy()
            se_m = (mean_pred - one["target_close"].to_numpy()) ** 2
            out_[m] = {k: float(np.mean([p["pooled"][k] for p in per[m]])) for k in ("median_ae", "p95_ae", "mean_signed_error")}
            out_[m]["direction_on_moving_days"] = float(np.mean(np.sign(mean_pred - one["last_close"].to_numpy())[moved]
                                                                == actual[moved]))
            out_[m]["by_quarter"] = {q: float(np.sqrt(se_m[quarter == q].mean())) for q in sorted(set(quarter))}
        return out_

    result: dict[str, Any] = {"stage": "C", "dry_run": dry_run, "alpha": alpha, "symbols": {}}
    for symbol in config["symbols"]:
        sym = predictions[predictions["symbol"] == symbol].sort_values("origin")
        per = {m: [score(sym[(sym["mode"] == m) & (sym["seed"] == s)]) for s in config["seeds"]] for m in MODES}
        one = sym[(sym["mode"] == "hybrid") & (sym["seed"] == config["seeds"][0])]
        b0 = score(one.assign(predicted=one["last_close"]))
        se = {m: sym[sym["mode"] == m].assign(se=lambda x: (x["predicted"] - x["target_close"]) ** 2)
              .groupby("origin")["se"].mean().reindex(origins).to_numpy() for m in MODES}
        se_b0 = ((one["last_close"] - one["target_close"]) ** 2).to_numpy()
        se_drift = ((one["last_close"] * np.exp(drift[symbol]) - one["target_close"]) ** 2).to_numpy()
        lag = inf["newey_west_lag"]
        s1 = {"d7": evaluate_gates(per["hybrid"], b0, gates), "stats": compare(se["hybrid"], se_b0, idx, lag)}
        s2 = {"d7": evaluate_gates(per["hybrid"], mean_score(per["numbers"]), gates),
              "stats": compare(se["hybrid"], se["numbers"], idx, lag)}
        for s in (s1, s2):
            s["pass"] = bool(s["d7"]["pass"] and s["stats"]["dm_p"] < alpha)
        result["symbols"][symbol] = {
            "rows": len(one), "b0": b0, "S1_hybrid_vs_b0": s1, "S2_hybrid_vs_numbers": s2,
            "report": {"modes": {m: {"rmse_mean": float(np.mean([p["pooled"]["rmse"] for p in per[m]])),
                                     "rmse_std": float(np.std([p["pooled"]["rmse"] for p in per[m]], ddof=1)),
                                     "mae_mean": float(np.mean([p["pooled"]["mae"] for p in per[m]])),
                                     "vs_b0": compare(se[m], se_b0, idx, lag)} for m in MODES},
                       "drift": {"y_hat": drift[symbol], "vs_b0": compare(se_drift, se_b0, idx, lag)},
                       "blocks": {m: {b: float(np.mean([p["folds"][b]["rmse"] for p in per[m]])) for b in per[m][0]["folds"]}
                                  for m in MODES},
                       "b0_detail": {k: b0["pooled"][k] for k in ("mae", "median_ae", "p95_ae", "mean_signed_error")},
                       "detail": extra_report(sym, per, one)}}
    pooled = pd.concat([predictions, peers], ignore_index=True)[["symbol", "origin", "y", "y_hat", "fold", "mode", "seed"]]
    with tempfile.TemporaryDirectory() as tmp:
        pooled.to_parquet(Path(tmp) / "pooled.parquet", index=False)
        ranking = peer_analysis(str(Path(tmp) / "pooled.parquet"), inf["newey_west_lag"], inf["bootstrap"]["block"],
                                inf["bootstrap"]["resamples"], inf["bootstrap"]["seed"])
    s3 = ranking["P3_numbers_ranking"]
    result["S3_numbers_ranking"] = {**s3, "pass": bool(s3["p"] < alpha), "stocks": int(pooled["symbol"].nunique()),
                                    "rows": int(len(pooled) / len(MODES) / len(config["seeds"]))}
    result["report_pooled_18_stocks"] = {k: ranking[k] for k in ("P1_hybrid_vs_b0", "P2_hybrid_vs_numbers", "report",
                                                                  "skill_per_peer")}
    (out / "C_summary.json").write_text(json.dumps(result, indent=2, default=str))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--stage", choices=("A", "B", "C"), required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--open-sealed", action="store_true")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text())
    if args.dry_run and args.open_sealed:
        raise SystemExit("--dry-run never opens sealed files")
    if not args.dry_run and args.stage in ("B", "C") and not args.open_sealed:
        raise SystemExit("stages B and C of the real run need --open-sealed (09_M5_PLAN.md §7 step 4)")
    out = Path(config["artifacts"]["root"]) / args.run_id / "m5"
    product = out / {"A": "A_manifest.json", "B": "B_manifest.json", "C": "C_summary.json"}[args.stage]
    if product.exists():
        raise FileExistsError(f"stage {args.stage} already ran: {product} (one shot, plan §4)")
    out.mkdir(parents=True, exist_ok=True)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    if args.stage == "A":
        summary = stage_a(config, out, args.dry_run)
    elif args.stage == "B":
        summary = stage_b(config, out, args.dry_run, args.open_sealed)
    else:
        summary = stage_c(config, out, args.dry_run, args.open_sealed)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("models", "symbols", "report_pooled_18_stocks")},
                     indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
