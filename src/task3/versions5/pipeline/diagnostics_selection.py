"""Diagnostic-only forward/backward/all-pairs feature paths for the frozen v5.2 pool.

REPORT_ONLY. The final system was selected by the group-level M3 protocol and its
final test is already open (`20_M7_FINAL_REPORT.md`), so nothing here can select,
promote or replace a model. This module answers one question the reviewer asked --
which individual features and which pairs carry the signal -- on the same
development folds, with the same Ridge anchor, and never reads the final test.

Search cost: forward 11+10+...+1 = 66 fits, backward 66 fits, all pairs 55, per
symbol. Ridge on ~900 rows, so the whole thing is seconds. Subsets are cached
because the three searches overlap.
"""

from __future__ import annotations

import argparse
import itertools
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .dataquality import code_digests
from .evaluation import regression_metrics
from .features_m3 import FAMILY_FEATURES, build_m3_feature_families
from .features_v52 import FEATURE_NAMES_V52
from .models import inverse_target, make_ridge_anchor, transform_target
from .peer_snapshot import write_json
from .snapshot import load_development_table
from .v52_runner import Context

FROZEN_POOL = (*FEATURE_NAMES_V52, *FAMILY_FEATURES["F1_MOMENTUM_REVERSAL"])
TARGET = "T3_LOG_RETURN"
# Frozen M3 Ridge F0+F1 pooled price RMSE (11_M3_FEATURE_SCREEN_REPORT.md). The
# full-pool cell of this search must land on these to prove the harness matches.
M3_RIDGE_FULL_POOL_RMSE = {"KBANK": 0.490863, "ADVANC": 1.008408}


class Scorer:
    """Pooled out-of-fold price-space RMSE for one symbol, cached per subset."""

    def __init__(self, context: Context, symbol: str, block: pd.DataFrame):
        own = context.datasets[symbol].reset_index(drop=True)
        frame = pd.concat([own[FEATURE_NAMES_V52], block.reset_index(drop=True)], axis=1)
        if list(frame.columns) != list(FROZEN_POOL):
            raise ValueError(f"pool mismatch: {list(frame.columns)}")
        if not np.isfinite(frame.to_numpy(float)).all():
            raise ValueError(f"non-finite feature matrix for {symbol}")
        self.columns = list(FROZEN_POOL)
        self.x = frame.to_numpy(float)
        self.closes = own["official_close"].to_numpy(float)
        self.cutoff = own["cutoff_price"].to_numpy(float)
        keys = own["trade_date"].astype(str)
        self.splits = [
            (
                keys.isin(fold["train_dates"]).to_numpy(),
                keys.isin(fold["validation_dates"]).to_numpy(),
                fold["fold_id"],
            )
            for fold in context.folds
        ]
        self.cache: dict[tuple[str, ...], dict[str, Any]] = {}
        self.fits = 0

    def b0(self) -> dict[str, Any]:
        valid = np.logical_or.reduce([v for _, v, _ in self.splits])
        return regression_metrics(self.closes[valid], self.cutoff[valid], self.cutoff[valid])

    def score(self, features: tuple[str, ...]) -> dict[str, Any]:
        key = tuple(sorted(features))
        if key in self.cache:
            return self.cache[key]
        if not key:
            raise ValueError("empty feature subset")
        index = [self.columns.index(name) for name in key]
        actual, predicted, cutoff, per_fold = [], [], [], {}
        for train, valid, fold_id in self.splits:
            model = make_ridge_anchor()
            model.fit(
                self.x[np.ix_(train, index)],
                transform_target(TARGET, self.closes[train], self.cutoff[train]),
            )
            fold_pred = inverse_target(
                TARGET, model.predict(self.x[np.ix_(valid, index)]), self.cutoff[valid]
            )
            self.fits += 1
            per_fold[str(fold_id)] = regression_metrics(
                self.closes[valid], fold_pred, self.cutoff[valid]
            )
            actual.append(self.closes[valid])
            predicted.append(fold_pred)
            cutoff.append(self.cutoff[valid])
        pooled = regression_metrics(
            np.concatenate(actual), np.concatenate(predicted), np.concatenate(cutoff)
        )
        result = {"features": list(key), "n_features": len(key), "pooled": pooled, "folds": per_fold}
        self.cache[key] = result
        return result

    def rmse(self, features: tuple[str, ...]) -> float:
        return float(self.score(features)["pooled"]["rmse"])


def forward_path(scorer: Scorer) -> list[dict[str, Any]]:
    selected: tuple[str, ...] = ()
    remaining = list(scorer.columns)
    steps = []
    while remaining:
        trials = sorted(
            ((scorer.rmse(selected + (name,)), name) for name in remaining), key=lambda row: row
        )
        best_rmse, best_name = trials[0]
        selected += (best_name,)
        remaining.remove(best_name)
        steps.append(
            {
                "step": len(selected),
                "n_features": len(selected),
                "added": best_name,
                "rmse": best_rmse,
                "mae": float(scorer.score(selected)["pooled"]["mae"]),
                "features": list(selected),
                "candidates": [{"feature": name, "rmse": value} for value, name in trials],
            }
        )
    return steps


def backward_path(scorer: Scorer) -> list[dict[str, Any]]:
    kept = tuple(scorer.columns)
    steps = [
        {
            "step": 0,
            "n_features": len(kept),
            "removed": None,
            "rmse": scorer.rmse(kept),
            "mae": float(scorer.score(kept)["pooled"]["mae"]),
            "features": list(kept),
            "candidates": [],
        }
    ]
    while len(kept) > 1:
        trials = sorted(
            (
                (scorer.rmse(tuple(n for n in kept if n != name)), name)
                for name in kept
            ),
            key=lambda row: row,
        )
        best_rmse, drop = trials[0]
        kept = tuple(name for name in kept if name != drop)
        steps.append(
            {
                "step": len(scorer.columns) - len(kept),
                "n_features": len(kept),
                "removed": drop,
                "rmse": best_rmse,
                "mae": float(scorer.score(kept)["pooled"]["mae"]),
                "features": list(kept),
                "candidates": [{"feature": name, "rmse": value} for value, name in trials],
            }
        )
    return steps


def pair_grid(scorer: Scorer) -> dict[str, Any]:
    singles = {name: scorer.rmse((name,)) for name in scorer.columns}
    pairs = [
        {
            "feature_a": a,
            "feature_b": b,
            "rmse": scorer.rmse((a, b)),
            "rmse_best_single": min(singles[a], singles[b]),
        }
        for a, b in itertools.combinations(scorer.columns, 2)
    ]
    for row in pairs:
        row["gain_vs_best_single"] = row["rmse_best_single"] - row["rmse"]
    return {"singles": singles, "pairs": sorted(pairs, key=lambda row: row["rmse"])}


def _plot(results: dict[str, Any], output_dir: Path) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    symbols = list(results["per_symbol"])
    written = []

    figure, axes = plt.subplots(1, len(symbols), figsize=(6.2 * len(symbols), 4.4))
    axes = np.atleast_1d(axes)
    for axis, symbol in zip(axes, symbols):
        node = results["per_symbol"][symbol]
        forward = node["forward"]
        backward = node["backward"]
        # The two paths trace the same nested subsets almost everywhere, so the
        # forward line is drawn wide and the backward line dashed on top of it.
        axis.plot([s["n_features"] for s in forward], [s["rmse"] for s in forward],
                  marker="o", linewidth=4, alpha=0.45, color="#1f77b4",
                  label="Forward selection")
        axis.plot([s["n_features"] for s in backward], [s["rmse"] for s in backward],
                  marker="s", markersize=4, linewidth=1.4, linestyle="--",
                  color="#d62728", label="Backward elimination")
        axis.axhline(node["b0_no_change"]["rmse"], linestyle="--", color="grey",
                     label="B0 no-change")
        axis.axvline(len(FROZEN_POOL), linestyle=":", color="black",
                     label="Locked model (11 features)")
        axis.set_title(f"{symbol} — OOF price RMSE vs feature count")
        axis.set_xlabel("Number of features")
        axis.set_ylabel("Pooled OOF RMSE (THB)")
        axis.set_xticks(range(1, len(FROZEN_POOL) + 1))
        axis.legend(fontsize=8)
        axis.grid(alpha=0.3)
    figure.tight_layout(rect=(0, 0.06, 1, 1))
    figure.text(0.5, 0.015,
                "Diagnostic only - the locked model was selected by the group-level "
                "protocol before the final test was opened",
                ha="center", fontsize=9, style="italic")
    path = output_dir / "rmse_vs_feature_count.png"
    figure.savefig(path, dpi=200)
    plt.close(figure)
    written.append(str(path))

    figure, axes = plt.subplots(1, len(symbols), figsize=(7.4 * len(symbols), 6.4))
    axes = np.atleast_1d(axes)
    for axis, symbol in zip(axes, symbols):
        node = results["per_symbol"][symbol]
        names = list(FROZEN_POOL)
        grid = np.full((len(names), len(names)), np.nan)
        for index, name in enumerate(names):
            grid[index, index] = node["pairs"]["singles"][name]
        for row in node["pairs"]["pairs"]:
            i, j = names.index(row["feature_a"]), names.index(row["feature_b"])
            grid[i, j] = grid[j, i] = row["rmse"]
        image = axis.imshow(grid, cmap="viridis_r")
        axis.set_xticks(range(len(names)), names, rotation=90, fontsize=7)
        axis.set_yticks(range(len(names)), names, fontsize=7)
        axis.set_title(f"{symbol} — pair RMSE (diagonal = single feature)")
        figure.colorbar(image, ax=axis, shrink=0.8, label="Pooled OOF RMSE (THB)")
    figure.tight_layout()
    path = output_dir / "pair_rmse_heatmap.png"
    figure.savefig(path, dpi=200)
    plt.close(figure)
    written.append(str(path))
    return written


def run(output_dir: Path, *, config_path: Path, selfcheck: bool = True) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    context = Context(config_path)
    output_dir.mkdir(parents=True)

    root = Path(context.config["data"]["snapshot_root"]) / "development"
    daily = load_development_table(root / "official_daily.parquet").to_pandas()
    loaded = [str(root / "official_daily.parquet")]

    results: dict[str, Any] = {
        "role": "REPORT_ONLY_DIAGNOSTIC",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reference_model": "A0_RIDGE (StandardScaler + Ridge alpha=1.0), frozen v5.2 anchor",
        "target": TARGET,
        "frozen_pool": list(FROZEN_POOL),
        "folds": [
            {k: fold[k] for k in ("fold_id", "train_start", "train_end",
                                  "validation_start", "validation_end")}
            for fold in context.folds
        ],
        "population_unchanged_vs_reference_manifest": context.population_unchanged,
        "eligible_dates_sha256": context.digest,
        "final_test_status": "NOT_READ_BY_THIS_RUN",
        "selection_authority": (
            "NONE. The deployed model was chosen by the group-level M3 protocol before the "
            "final test was opened. Forward/backward/pair results are reported as diagnostics "
            "and must not change the locked model."
        ),
        "code_digests": code_digests(),
        "loaded_paths": loaded,
        "per_symbol": {},
    }

    for symbol in context.symbols:
        intraday_path = root / f"intraday_{symbol}.parquet"
        intraday = load_development_table(intraday_path).to_pandas()
        loaded.append(str(intraday_path))
        families = build_m3_feature_families(
            intraday, daily, symbol=symbol, cutoff=context.cutoff, dates=context.dates
        )
        scorer = Scorer(context, symbol, families["F1_MOMENTUM_REVERSAL"])
        full = scorer.score(tuple(FROZEN_POOL))
        forward = forward_path(scorer)
        backward = backward_path(scorer)
        pairs = pair_grid(scorer)
        results["per_symbol"][symbol] = {
            "scored_rows": int(full["pooled"]["rows"]),
            "b0_no_change": scorer.b0(),
            "full_pool": full,
            "forward": forward,
            "backward": backward,
            "pairs": pairs,
            "fits_executed": scorer.fits,
            "unique_subsets_scored": len(scorer.cache),
        }
        if selfcheck:
            expected = M3_RIDGE_FULL_POOL_RMSE[symbol]
            actual = float(full["pooled"]["rmse"])
            assert abs(actual - expected) < 5e-6, (
                f"{symbol}: full-pool RMSE {actual:.6f} does not reproduce frozen M3 "
                f"Ridge F0+F1 {expected:.6f}; the diagnostic harness is not on the same "
                "population/folds as the accepted run"
            )
            assert full["pooled"]["rows"] == 741, full["pooled"]["rows"]
        print(f"Finished {symbol}: {scorer.fits} fits, "
              f"{len(scorer.cache)} unique subsets", flush=True)

    write_json(output_dir / "results.json", results)
    frames = []
    for symbol, node in results["per_symbol"].items():
        for direction, steps, key in (("forward", node["forward"], "added"),
                                      ("backward", node["backward"], "removed")):
            frames.append(pd.DataFrame([
                {"symbol": symbol, "direction": direction, "n_features": step["n_features"],
                 "changed_feature": step[key], "rmse": step["rmse"], "mae": step["mae"],
                 "features": "|".join(step["features"])}
                for step in steps
            ]))
    pd.concat(frames).to_csv(output_dir / "selection_paths.csv", index=False)
    pd.concat([
        pd.DataFrame(node["pairs"]["pairs"]).assign(symbol=symbol)
        for symbol, node in results["per_symbol"].items()
    ]).to_csv(output_dir / "pair_rmse.csv", index=False)
    results["figures"] = _plot(results, output_dir)
    write_json(output_dir / "results.json", results)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path,
                        default=Path("src/task3/versions5/configs/phase0_v52.yaml"))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--no-selfcheck", action="store_true")
    args = parser.parse_args()
    results = run(args.output_dir, config_path=args.config, selfcheck=not args.no_selfcheck)
    print(json.dumps({
        symbol: {
            "b0_rmse": node["b0_no_change"]["rmse"],
            "full_pool_rmse": node["full_pool"]["pooled"]["rmse"],
            "best_forward": min(
                ({"n": s["n_features"], "rmse": s["rmse"]} for s in node["forward"]),
                key=lambda row: row["rmse"]),
            "best_backward": min(
                ({"n": s["n_features"], "rmse": s["rmse"]} for s in node["backward"]),
                key=lambda row: row["rmse"]),
            "best_pair": node["pairs"]["pairs"][0],
            "fits": node["fits_executed"],
        }
        for symbol, node in results["per_symbol"].items()
    }, indent=2))


if __name__ == "__main__":
    main()
