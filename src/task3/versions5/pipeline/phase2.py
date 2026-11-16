"""Run the M2 data/information screening ladder on the frozen target, folds and population.

Every experiment changes exactly one thing: which information the model may see. The
target, the folds, the scored rows, the anchors and the gate thresholds all come from
what `M0`, `MD` and `M1` froze, so a difference in the numbers can only be the data.

The ladder, the members of every basket and the decision rules were declared in
`experiment_specs/EXP_M2_DATA_SCREEN.md` before this module existed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .dataquality import code_digests, load_frozen_context
from .evaluation import regression_metrics
from .features import FEATURE_NAMES
from .models import (
    inverse_target,
    make_extratrees_anchor,
    make_ridge_anchor,
    no_change_prediction,
    transform_target,
)
from .snapshot import load_development_table

ANCHORS = ("A0_RIDGE", "A1_EXTRATREES")
DAILY_DEVELOPMENT_PANEL = Path("data/final_data/task3-v5-daily-snapshot/development/peer_daily.parquet")

# Declared in EXP_M2_DATA_SCREEN.md §6 before any result was seen.
MARKET_BASKET_EXCLUDES_BOTH_TARGETS = True
SECTOR_MEMBERS = {
    "KBANK": ("BBL", "KTB", "KKP", "TISCO", "BAY"),
    "ADVANC": ("JAS", "THCOM"),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_dump(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")


def _window_volatility(close_window: pd.Series) -> float:
    returns = np.diff(np.log(close_window.to_numpy(dtype=np.float64)))
    return float(np.std(returns, ddof=1)) if len(returns) > 1 else np.nan


def daily_member_features(closes: pd.Series) -> pd.DataFrame:
    """`X_STD_DAILY` for one series, mirroring the three daily features of `F0_V5_MINIMAL`.

    Every column reads `t-1` and earlier only, so the same-day close of the source is
    never touched and the point-in-time rule holds by construction rather than by check.
    """
    close = closes.astype(float)
    return pd.DataFrame(
        {
            "previous_day_return": close.shift(1) / close.shift(2) - 1.0,
            "return_5d": close.shift(1) / close.shift(6) - 1.0,
            "volatility_20d": close.shift(1).rolling(window=20, min_periods=20)
            .apply(_window_volatility, raw=False),
        },
        index=closes.index,
    )


def daily_composite_block(
    panel: pd.DataFrame, members: tuple[str, ...], *, own: pd.DataFrame, prefix: str
) -> pd.DataFrame:
    """Equal-weight composite of `X_STD_DAILY` across members, plus breadth.

    The composite is the mean of each member's transform, not the transform of a summed
    series: for volatility those are different numbers, and the spec picked the former.
    """
    per_member = {
        symbol: daily_member_features(
            group.sort_values("trade_date").set_index("trade_date")["close"]
        )
        for symbol, group in panel.loc[panel["symbol"].isin(members)].groupby("symbol")
    }
    missing = sorted(set(members) - set(per_member))
    if missing:
        raise ValueError(f"Daily panel is missing declared members: {missing}")

    stacked = {
        column: pd.DataFrame({symbol: frame[column] for symbol, frame in per_member.items()})
        for column in ("previous_day_return", "return_5d", "volatility_20d")
    }
    block = pd.DataFrame(
        {
            f"{prefix}_previous_day_return": stacked["previous_day_return"].mean(axis=1),
            f"{prefix}_return_5d": stacked["return_5d"].mean(axis=1),
            f"{prefix}_volatility_20d": stacked["volatility_20d"].mean(axis=1),
            f"{prefix}_breadth": (stacked["previous_day_return"] > 0).mean(axis=1),
        }
    )
    aligned = block.reindex(own["trade_date"]).reset_index(drop=True)
    aligned[f"{prefix}_relative_previous_day_return"] = (
        own["previous_day_return"].to_numpy(dtype=np.float64)
        - aligned[f"{prefix}_previous_day_return"].to_numpy(dtype=np.float64)
    )
    return aligned


def liquidity_block(intraday: pd.DataFrame, *, symbol: str, cutoff: time,
                    dates: list[date]) -> pd.DataFrame:
    """The tick-volume channel of the frozen feed, using no cross-day history.

    Real `volume` is rejected by the data contract: it is zero or implausibly small on
    11 KBANK and 17 ADVANC sessions. `tick_volume` is non-zero on every frozen session.
    A history-normalised relative volume would need a warm-up the intraday snapshot does
    not carry, so that variant belongs to `M3` family `F3`.
    """
    frame = intraday.loc[intraday["symbol"] == symbol].copy()
    bar_end = pd.to_datetime(frame["bar_end"])
    seconds = bar_end.dt.hour * 3600 + bar_end.dt.minute * 60 + bar_end.dt.second
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    usable = (
        frame["is_complete"].astype(bool)
        & frame["is_set_trading_window"].astype(bool)
        & (seconds <= cutoff_seconds)
    )
    frame = frame.loc[usable].copy()
    frame["tick_volume"] = frame["tick_volume"].astype(float)
    frame["_afternoon"] = seconds.loc[usable] >= 14 * 3600 + 30 * 60

    grouped = frame.groupby("trade_date")
    total = grouped["tick_volume"].sum()
    afternoon = frame.loc[frame["_afternoon"]].groupby("trade_date")["tick_volume"].sum()
    block = pd.DataFrame(
        {
            "liq_tick_volume_log": np.log1p(total),
            "liq_tick_volume_late_share": (afternoon.reindex(total.index).fillna(0.0) / total),
        }
    )
    return block.reindex(dates).reset_index(drop=True)


def build_blocks(context, panel: pd.DataFrame, intraday: dict[str, pd.DataFrame]) -> dict:
    """One extra feature block per experiment per symbol. `D0_PARENT` adds nothing."""
    market_members = tuple(sorted(panel["symbol"].unique()))
    blocks: dict[str, dict[str, pd.DataFrame | None]] = {"EXP_M2_D0_PARENT": {}}
    for symbol in context.symbols:
        blocks["EXP_M2_D0_PARENT"][symbol] = None

    blocks["EXP_M2_D1D_MKT_DAILY"] = {
        symbol: daily_composite_block(panel, market_members,
                                      own=context.datasets[symbol], prefix="mktd")
        for symbol in context.symbols
    }
    blocks["EXP_M2_D2D_SECTOR_DAILY"] = {
        symbol: daily_composite_block(panel, SECTOR_MEMBERS[symbol],
                                      own=context.datasets[symbol], prefix="secd")
        for symbol in context.symbols
    }
    blocks["EXP_M2_D3_LIQ"] = {
        symbol: liquidity_block(intraday[symbol], symbol=symbol,
                                cutoff=context.cutoff, dates=context.dates)
        for symbol in context.symbols
    }
    members = {
        "EXP_M2_D1D_MKT_DAILY": {s: list(market_members) for s in context.symbols},
        "EXP_M2_D2D_SECTOR_DAILY": {s: list(SECTOR_MEMBERS[s]) for s in context.symbols},
        "EXP_M2_D3_LIQ": {s: [s] for s in context.symbols},
        "EXP_M2_D0_PARENT": {s: [] for s in context.symbols},
    }
    return blocks, members


# The parent reference is read from the frozen Phase 0 artifact rather than copied
# into this file, so the gate compares against the evidence itself and cannot drift
# from it through a transcription.
PHASE0_REFERENCE = Path(
    "artifacts/task3/v5/phase0/phase0-target-screen-20260910T0300/metrics.json"
)


def phase0_parent_rmse(symbols: list[str], target_name: str) -> dict[str, dict[str, float]]:
    reference = json.loads(PHASE0_REFERENCE.read_text(encoding="utf-8"))
    return {
        symbol: {anchor: float(reference[symbol][target_name][anchor]["aggregate"]["rmse"])
                 for anchor in ANCHORS}
        for symbol in symbols
    }
# Declared run order. A challenger is compared with the champion standing when it runs.
LADDER_ORDER = ("EXP_M2_D1D_MKT_DAILY", "EXP_M2_D2D_SECTOR_DAILY", "EXP_M2_D3_LIQ",
                "EXP_M2_D1I_MKT_INTRADAY", "EXP_M2_D2I_SECTOR_INTRADAY")


def daily_pit_check(panel: pd.DataFrame, members: tuple[str, ...], *, own: pd.DataFrame,
                    prefix: str, sample: int = 5) -> dict[str, Any]:
    """Metamorphic point-in-time test for the daily families.

    For any session `t`, the features of `t` must not move when the source's own close
    on `t` changes. Perturbing one session at a time is what isolates that: perturbing
    every session at once would also move `t-1` and prove nothing.
    """
    reference = daily_composite_block(panel, members, own=own, prefix=prefix)
    dates = own["trade_date"].tolist()
    probes = [dates[index] for index in
              np.linspace(25, len(dates) - 1, num=sample, dtype=int)]
    violations = []
    for probe in probes:
        perturbed = panel.copy()
        mask = perturbed["trade_date"] == probe
        perturbed.loc[mask, "close"] = perturbed.loc[mask, "close"].astype(float) * 1.5
        candidate = daily_composite_block(perturbed, members, own=own, prefix=prefix)
        position = dates.index(probe)
        before = reference.iloc[position].to_numpy(dtype=np.float64)
        after = candidate.iloc[position].to_numpy(dtype=np.float64)
        if not np.array_equal(np.nan_to_num(before, nan=-1.0), np.nan_to_num(after, nan=-1.0)):
            violations.append(probe.isoformat())
    return {"passed": not violations, "probed_sessions": [d.isoformat() for d in probes],
            "violations": violations}


def compare(challenger: dict, parent: dict, naive: dict, rules: dict) -> dict[str, Any]:
    """Gate A, Gate B and the decision, exactly as declared before the run."""
    gate_a: dict[str, Any] = {"per_anchor": {}}
    for anchor in ANCHORS:
        parent_rmse = parent[anchor]["aggregate"]["rmse"]
        child_rmse = challenger[anchor]["aggregate"]["rmse"]
        improvement = 1.0 - child_rmse / parent_rmse
        fold_ids = sorted(challenger[anchor]["folds"])
        wins, worst = 0, 0.0
        for fold_id in fold_ids:
            parent_fold = parent[anchor]["folds"][fold_id]["rmse"]
            child_fold = challenger[anchor]["folds"][fold_id]["rmse"]
            wins += int(child_fold < parent_fold)
            worst = min(worst, 1.0 - child_fold / parent_fold)
        mae_change = 1.0 - (challenger[anchor]["aggregate"]["mae"]
                            / parent[anchor]["aggregate"]["mae"])
        gate_a["per_anchor"][anchor] = {
            "rmse_improvement": round(improvement, 6),
            "meets_minimum_improvement": improvement >= rules["minimum_rmse_improvement"],
            "fold_wins": wins,
            "meets_minimum_fold_wins": wins >= rules["minimum_fold_wins"],
            "worst_fold_change": round(worst, 6),
            "within_worst_fold_limit": worst >= -rules["maximum_single_fold_degradation"],
            "mae_change": round(mae_change, 6),
            "within_mae_limit": mae_change >= -rules["maximum_mae_degradation"],
        }
    gate_a["passed"] = all(
        entry["meets_minimum_improvement"] and entry["meets_minimum_fold_wins"]
        and entry["within_worst_fold_limit"] and entry["within_mae_limit"]
        for entry in gate_a["per_anchor"].values()
    )
    naive_rmse = naive["aggregate"]["rmse"]
    gate_b = {
        "comparator": "B0_NO_CHANGE",
        "per_anchor": {
            anchor: round(1.0 - challenger[anchor]["aggregate"]["rmse"] / naive_rmse, 6)
            for anchor in ANCHORS
        },
    }
    gate_b["passed"] = any(value > 0 for value in gate_b["per_anchor"].values())
    decision = ("PROMOTE" if gate_a["passed"] and gate_b["passed"]
                else "REJECT" if not gate_a["passed"] and not gate_b["passed"]
                else "PARK")
    reason = {
        "PROMOTE": "adds information over the champion and beats the no-change baseline",
        "PARK": ("carries incremental information the anchors cannot turn into a win over "
                 "the no-change baseline" if gate_a["passed"] else
                 "beats the no-change baseline but is not materially different from the champion"),
        "REJECT": "no evidence that this family adds information",
    }[decision]
    return {"gate_a_incremental": gate_a, "gate_b_naive": gate_b,
            "decision": decision, "reason": reason}


def _matrix(base: pd.DataFrame, block: pd.DataFrame | None) -> tuple[np.ndarray, list[str]]:
    columns = list(FEATURE_NAMES)
    frame = base[FEATURE_NAMES].reset_index(drop=True)
    if block is not None:
        frame = pd.concat([frame, block.reset_index(drop=True)], axis=1)
        columns += list(block.columns)
    return frame.to_numpy(dtype=np.float64), columns


def _fit_anchor(name: str, x_train, y_train, x_valid, cutoff_valid, target_name, *, seed):
    if name == "A0_RIDGE":
        model = make_ridge_anchor()
    else:
        model = make_extratrees_anchor(seed=seed)
    model.fit(x_train, y_train)
    return inverse_target(target_name, model.predict(x_valid), cutoff_valid)


def run_phase2(config_path: Path, *, output_dir: Path,
               experiments: tuple[str, ...] | None = None) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Run output already exists: {output_dir}")
    context = load_frozen_context(config_path)
    config = context.config

    target_manifest_path = Path(config["target"]["manifest_path"])
    target_manifest = json.loads(target_manifest_path.read_text(encoding="utf-8"))
    if target_manifest["status"] != "FROZEN":
        raise ValueError(f"Target manifest is {target_manifest['status']}; Phase 2 must not run")
    target_name = next(iter(target_manifest["frozen_target"].values()))

    panel = load_development_table(DAILY_DEVELOPMENT_PANEL).to_pandas()
    intraday = {
        symbol: load_development_table(
            Path(config["data"]["snapshot_root"]) / "development" / f"intraday_{symbol}.parquet"
        ).to_pandas()
        for symbol in context.symbols
    }
    blocks, members = build_blocks(context, panel, intraday)
    selected = experiments or tuple(blocks)

    output_dir.mkdir(parents=True)
    rows: list[dict[str, Any]] = []
    nan_report: dict[str, Any] = {}
    seeds = config["anchor_models"]["A1_EXTRATREES"]["fold_seeds"]

    for experiment in selected:
        for symbol in context.symbols:
            base = context.datasets[symbol].reset_index(drop=True)
            block = blocks[experiment][symbol]
            if block is not None:
                nan_columns = block.columns[block.isna().any()].tolist()
                nan_report[f"{experiment}:{symbol}"] = {
                    "columns_with_nan": nan_columns,
                    "nan_rows": int(block.isna().any(axis=1).sum()),
                }
            matrix, columns = _matrix(base, block)
            cutoff_all = base["cutoff_price"].to_numpy(dtype=np.float64)
            close_all = base["official_close"].to_numpy(dtype=np.float64)
            keys = base["trade_date"].astype(str)

            for fold in context.folds:
                train_mask = keys.isin(fold["train_dates"]).to_numpy()
                valid_mask = keys.isin(fold["validation_dates"]).to_numpy()
                y_train = transform_target(target_name, close_all[train_mask],
                                           cutoff_all[train_mask])
                cutoff_valid = cutoff_all[valid_mask]
                predictions = {
                    "B0_NO_CHANGE": no_change_prediction(cutoff_valid),
                    **{
                        anchor: _fit_anchor(anchor, matrix[train_mask], y_train,
                                            matrix[valid_mask], cutoff_valid, target_name,
                                            seed=seeds[fold["fold_id"] - 1])
                        for anchor in ANCHORS
                    },
                }
                valid_dates = base.loc[valid_mask, "trade_date"].tolist()
                actual = close_all[valid_mask]
                for model_name, values in predictions.items():
                    for position, trade_date in enumerate(valid_dates):
                        rows.append({
                            "experiment": experiment, "symbol": symbol,
                            "trade_date": trade_date, "fold_id": fold["fold_id"],
                            "model": model_name, "feature_count": len(columns),
                            "actual_close": float(actual[position]),
                            "cutoff_price": float(cutoff_valid[position]),
                            "predicted_close": float(values[position]),
                        })

    frame = pd.DataFrame(rows)
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False),
                   output_dir / "predictions.parquet")

    metrics: dict[str, Any] = {}
    for experiment in selected:
        metrics[experiment] = {}
        for symbol in context.symbols:
            metrics[experiment][symbol] = {}
            for model_name in ("B0_NO_CHANGE", *ANCHORS):
                chosen = frame.loc[
                    (frame["experiment"] == experiment) & (frame["symbol"] == symbol)
                    & (frame["model"] == model_name)
                ]
                metrics[experiment][symbol][model_name] = {
                    "aggregate": regression_metrics(chosen["actual_close"],
                                                    chosen["predicted_close"],
                                                    chosen["cutoff_price"]),
                    "folds": {
                        str(fold_id): regression_metrics(group["actual_close"],
                                                         group["predicted_close"],
                                                         group["cutoff_price"])
                        for fold_id, group in chosen.groupby("fold_id", sort=True)
                    },
                }

    populations = {
        (experiment, symbol, model_name): tuple(sorted(
            frame.loc[(frame["experiment"] == experiment) & (frame["symbol"] == symbol)
                      & (frame["model"] == model_name), "trade_date"].astype(str)))
        for experiment in selected for symbol in context.symbols
        for model_name in ("B0_NO_CHANGE", *ANCHORS)
    }
    rules = {
        "minimum_rmse_improvement": config["selection"]["minimum_rmse_improvement_each_anchor"],
        "minimum_fold_wins": config["selection"]["minimum_fold_wins_each_anchor"],
        "maximum_single_fold_degradation": config["selection"]["maximum_single_fold_degradation"],
        "maximum_mae_degradation": config["selection"]["maximum_mae_degradation_each_anchor"],
    }
    comparisons: dict[str, Any] = {"rules": rules, "per_symbol": {}}
    for symbol in context.symbols:
        champion = "EXP_M2_D0_PARENT"
        chain = []
        for experiment in LADDER_ORDER:
            if experiment not in selected:
                continue
            outcome = compare(metrics[experiment][symbol], metrics[champion][symbol],
                              metrics[experiment][symbol]["B0_NO_CHANGE"], rules)
            outcome["experiment"] = experiment
            outcome["parent"] = champion
            chain.append(outcome)
            if outcome["decision"] == "PROMOTE":
                champion = experiment
        comparisons["per_symbol"][symbol] = {"chain": chain, "final_champion": champion}

    parent_match = {}
    if "EXP_M2_D0_PARENT" in selected:
        reference = phase0_parent_rmse(context.symbols, target_name)
        parent_match = {
            symbol: {
                anchor: abs(metrics["EXP_M2_D0_PARENT"][symbol][anchor]["aggregate"]["rmse"]
                            - reference[symbol][anchor])
                for anchor in ANCHORS
            }
            for symbol in context.symbols
        }

    pit = {
        f"{prefix}:{symbol}": daily_pit_check(
            panel, tuple(members[experiment][symbol]),
            own=context.datasets[symbol], prefix=prefix)
        for experiment, prefix in (("EXP_M2_D1D_MKT_DAILY", "mktd"),
                                   ("EXP_M2_D2D_SECTOR_DAILY", "secd"))
        if experiment in selected
        for symbol in context.symbols
    }

    contracts = json.loads(
        Path("src/task3/versions5/registries/data_source_contracts.json").read_text(encoding="utf-8")
    )["candidates"]

    verification = {
        "status": "PENDING",
        "code_digests": code_digests(),
        "hard_gates": {
            "M2_PARENT_REPRODUCES_PHASE0": {
                "passed": all(delta < 1e-9 for symbol in parent_match.values()
                              for delta in symbol.values()),
                "absolute_differences": parent_match,
                "reference_run": "phase0-target-screen-20260910T0300",
            },
            "M2_DAILY_PIT": {
                "passed": all(entry["passed"] for entry in pit.values()),
                "probes": pit,
            },
            "M2_SOURCE_CONTRACT": {
                "passed": contracts["DAILY_PEER_PANEL"]["verdict"] == "ELIGIBLE"
                and contracts["DAILY_PEER_PANEL"]["panel_sha256"] == _sha256(
                    Path(contracts["DAILY_PEER_PANEL"]["panel_file"])
                    if "panel_file" in contracts["DAILY_PEER_PANEL"]
                    else Path("data/final_data/task3-v5-market-daily/peer_daily_panel.parquet")),
                "daily_panel_verdict": contracts["DAILY_PEER_PANEL"]["verdict"],
            },
            "M2_FINAL_TEST_COMPUTABLE": {
                "passed": contracts["DAILY_PEER_PANEL"]["bounds"]["end"] >= "2026-09-04",
                "daily_panel_last_session": contracts["DAILY_PEER_PANEL"]["bounds"]["end"],
                "why": "a champion must be able to predict across the whole final-test window",
            },
            "M2_POPULATION_INVARIANT": {
                "passed": len(set(populations.values())) == 1
                and all(entry["nan_rows"] == 0 for entry in nan_report.values()),
                "eligible_dates_sha256": context.eligible_dates_digest,
                "cells": len(populations),
                "scored_rows_per_cell": len(next(iter(populations.values()))),
                "blocks_with_nan": {key: value for key, value in nan_report.items()
                                    if value["nan_rows"]},
            },
            "M2_SEALED_ISOLATION": {
                "passed": not any("sealed" in Path(path).parts for path in context.loaded_paths),
                "daily_panel": str(DAILY_DEVELOPMENT_PANEL),
            },
            "M2_FINAL_TEST_ISOLATION": {
                "passed": context.dates[-1] < date.fromisoformat(config["periods"]["final_test_start"]),
                "latest_scored_date": context.dates[-1].isoformat(),
            },
            "M2_TARGET_FROZEN": {"passed": True, "target": target_name},
        },
    }
    failed = sorted(name for name, gate in verification["hard_gates"].items()
                    if not gate["passed"])
    verification["status"] = "FAIL" if failed else "PASS"
    verification["failed_gates"] = failed

    run_manifest = {
        "status": verification["status"],
        "failed_gates": failed,
        "milestone": "M2",
        "spec": "src/task3/versions5/experiment_specs/EXP_M2_DATA_SCREEN.md",
        "protocol_revision": config["protocol_revision"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": str(config_path), "config_sha256": _sha256(config_path),
        "code_digests": code_digests(),
        "development_only": True, "final_test_status": "LOCKED_NOT_READ",
        "target": target_name, "experiments": list(selected), "anchors": list(ANCHORS),
        "basket_members": members,
        "daily_panel_sha256": _sha256(DAILY_DEVELOPMENT_PANEL),
        "eligible_dates": len(context.dates),
        "eligible_dates_sha256": context.eligible_dates_digest,
        "scored_rows_per_cell": len(next(iter(populations.values()))),
    }
    run_manifest["decisions"] = {
        symbol: {entry["experiment"]: entry["decision"] for entry in payload["chain"]}
        for symbol, payload in comparisons["per_symbol"].items()
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "comparisons.json", comparisons)
    _json_dump(output_dir / "verification.json", verification)
    _json_dump(output_dir / "run_manifest.json", run_manifest)
    if failed:
        raise RuntimeError(f"Phase 2 hard gates failed: {failed}")
    return {"manifest": run_manifest, "metrics": metrics, "comparisons": comparisons}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--experiments", nargs="*", default=None)
    args = parser.parse_args()
    result = run_phase2(args.config, output_dir=args.output_dir,
                        experiments=tuple(args.experiments) if args.experiments else None)
    summary = {
        experiment: {
            symbol: {model: round(payload["aggregate"]["rmse"], 4)
                     for model, payload in models.items()}
            for symbol, models in symbols.items()
        }
        for experiment, symbols in result["metrics"].items()
    }
    print(json.dumps({"status": result["manifest"]["status"],
                      "rows_per_cell": result["manifest"]["scored_rows_per_cell"],
                      "decisions": result["manifest"]["decisions"],
                      "rmse": summary}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
