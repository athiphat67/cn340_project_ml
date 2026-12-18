"""Run the registered daily and intraday v5.3 M2 information ladders."""

from __future__ import annotations

import argparse
import json
import time as clock
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from src.task3.versions5.pipeline.evaluation import regression_metrics
from src.task3.versions5.pipeline.features_v52 import FEATURE_NAMES_V52
from src.task3.versions5.pipeline.models import (
    inverse_target,
    make_extratrees_anchor,
    make_ridge_anchor,
    no_change_prediction,
    transform_target,
)
from src.task3.versions5.pipeline.peer_snapshot import read_development
from src.task3.versions5.pipeline.phase2 import (
    compare,
    daily_composite_block,
    daily_member_features,
    liquidity_block,
)
from src.task3.versions5.pipeline.phase2_v52 import (
    _supporting,
    composite_block,
    individual_block,
    member_features,
)
from src.task3.versions5.pipeline.snapshot import load_development_table
from src.task3.versions5_3.pipeline.m0 import _json_dump, _method_digests, _publish_json, _sha256
from src.task3.versions5_3.pipeline.m1 import _load_context, _load_pinned


ANCHORS = ("A0_RIDGE", "A1_EXTRATREES")


def _source_contract(config: dict[str, Any], scoring: dict[str, Any]) -> dict[str, Any]:
    path = Path(config["source_contract_registry"])
    source = json.loads(path.read_text(encoding="utf-8"))
    if (source["status"] != "PASS"
            or source["origin_target_pair_sha256"] != scoring["origin_target_pair_sha256"]
            or source["scoring_sessions"] != scoring["scoring_sessions"]):
        raise ValueError("M2 source contract does not match the frozen v5.3 population")
    return source


def _daily_blocks(
    config: dict[str, Any], protocol: dict[str, Any], datasets: dict[str, pd.DataFrame],
    dates: list[date], source: dict[str, Any], loaded: list[str],
) -> tuple[dict[tuple[str, str], pd.DataFrame | None], dict[str, Any]]:
    panel_path = Path(config["daily_panel"]["path"])
    if _sha256(panel_path) != source["daily_panel_sha256"]:
        raise ValueError("daily panel changed after source audit")
    panel = read_development(
        panel_path,
        start=date.fromisoformat(config["daily_panel"]["history_start"]),
        end=date.fromisoformat(protocol["periods"]["development_end"]),
        boundary=date.fromisoformat(protocol["periods"]["development_end"]),
    ).to_pandas()
    loaded.append(str(panel_path))
    members = tuple(sorted(source["daily_sources"]))
    if any(source["daily_sources"][symbol]["verdict"] != "ELIGIBLE" for symbol in members):
        raise ValueError("daily market has an ineligible source")
    blocks: dict[tuple[str, str], pd.DataFrame | None] = {}
    memberships: dict[str, Any] = {"market": list(members), "sector": {}}
    for symbol, frame in datasets.items():
        own = frame.rename(columns={"origin_trade_date": "trade_date"})
        blocks[symbol, "D0_PARENT"] = None
        blocks[symbol, "D1D_MKT_DAILY"] = daily_composite_block(
            panel, members, own=own, prefix="mktd"
        )
        sector = tuple(config["daily"]["sector_members"][symbol])
        if not set(sector).issubset(members):
            raise ValueError(f"declared daily sector members missing for {symbol}")
        memberships["sector"][symbol] = list(sector)
        blocks[symbol, "D2D_SECTOR_DAILY"] = daily_composite_block(
            panel, sector, own=own, prefix="secd"
        )
        raw_path = Path(protocol["data"]["snapshot_root"]) / "development" / f"intraday_{symbol}.parquet"
        intraday = load_development_table(raw_path).to_pandas()
        loaded.append(str(raw_path))
        blocks[symbol, "D3_LIQ"] = liquidity_block(
            intraday, symbol=symbol,
            cutoff=time.fromisoformat(protocol["prediction"]["information_cutoff"]), dates=dates,
        )
    return blocks, memberships


def _daily_pit_probe(panel: pd.DataFrame, dates: list[date], members: list[str]) -> bool:
    """Changing a member's same-day close must not change that day's lagged features."""
    probe = dates[len(dates) // 2]
    for symbol in members:
        series = panel.loc[panel["symbol"] == symbol].sort_values("trade_date").set_index("trade_date")["close"]
        before = daily_member_features(series).loc[probe].to_numpy(float)
        perturbed = series.copy()
        perturbed.loc[probe] = float(perturbed.loc[probe]) * 10.0
        after = daily_member_features(perturbed).loc[probe].to_numpy(float)
        if not np.array_equal(before, after):
            return False
    return True


def _intraday_blocks(
    config: dict[str, Any], protocol: dict[str, Any], datasets: dict[str, pd.DataFrame],
    dates: list[date], source: dict[str, Any], loaded: list[str],
) -> tuple[dict[tuple[str, str], pd.DataFrame | None], dict[str, Any], bool]:
    market = list(source["eligible_market_peers"])
    if len(market) < config["intraday"]["minimum_market_members"]:
        raise ValueError("intraday market membership below the registered minimum")
    start = date.fromisoformat(protocol["periods"]["development_start"])
    end = date.fromisoformat(protocol["periods"]["development_end"])
    cutoff = time.fromisoformat(protocol["prediction"]["information_cutoff"])
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    member_tables = {}
    pit_checks = []
    root = Path(config["peer_snapshot_root"]) / "development"
    for symbol in market:
        path = root / f"{symbol}_1m.parquet"
        if _sha256(path) != source["peer_sources"][symbol]["development_1m_sha256"]:
            raise ValueError(f"intraday peer changed after audit: {symbol}")
        frame = read_development(path, start=start, end=end, boundary=end).to_pandas()
        loaded.append(str(path))
        full = member_features(frame, dates, cutoff_seconds)
        ends = pd.to_datetime(frame["bar_end"])
        seconds = ends.dt.hour * 3600 + ends.dt.minute * 60 + ends.dt.second
        truncated = member_features(frame.loc[seconds <= cutoff_seconds], dates, cutoff_seconds)
        pit_checks.append(np.array_equal(
            full.iloc[:, 1:].to_numpy(float), truncated.iloc[:, 1:].to_numpy(float),
            equal_nan=True,
        ))
        if not np.isfinite(full.iloc[:, 1:].to_numpy(float)).all():
            raise ValueError(f"eligible intraday member has a non-finite feature: {symbol}")
        member_tables[symbol] = full
    blocks: dict[tuple[str, str], pd.DataFrame | None] = {}
    sectors = {}
    availability = {}
    for symbol, own in datasets.items():
        sector = [peer for peer in config["intraday"]["sector_candidates"][symbol] if peer in market]
        sectors[symbol] = sector
        enough = len(sector) >= config["intraday"]["minimum_sector_members"]
        availability[symbol] = {
            "E01_D0": "AVAILABLE", "E02_MARKET": "AVAILABLE",
            "E03_MARKET_SECTOR": "AVAILABLE" if enough else "DATA_UNAVAILABLE",
            "E04_MARKET_SECTOR_PEERS": "AVAILABLE" if enough else "DATA_UNAVAILABLE",
        }
        market_block = composite_block(member_tables, market, own, "market")
        blocks[symbol, "E01_D0"] = None
        blocks[symbol, "E02_MARKET"] = market_block
        if enough:
            sector_block = composite_block(member_tables, sector, own, "sector")
            blocks[symbol, "E03_MARKET_SECTOR"] = pd.concat([market_block, sector_block], axis=1)
            individual = individual_block(member_tables, sector, own)
            blocks[symbol, "E04_MARKET_SECTOR_PEERS"] = pd.concat(
                [market_block, sector_block, individual], axis=1
            )
    return blocks, {"market": market, "sector": sectors, "availability": availability}, all(pit_checks)


def _score(predictions: pd.DataFrame) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for (experiment, symbol, model), group in predictions.groupby(
        ["experiment", "symbol", "model"], sort=True
    ):
        output.setdefault(experiment, {}).setdefault(symbol, {})[model] = {
            "aggregate": regression_metrics(
                group["actual_close"], group["predicted_close"], group["cutoff_price"]
            ),
            "folds": {
                str(fold_id): regression_metrics(
                    part["actual_close"], part["predicted_close"], part["cutoff_price"]
                )
                for fold_id, part in group.groupby("fold_id", sort=True)
            },
        }
    return output


def _parent_row_differences(
    predictions: pd.DataFrame, m0_path: Path, baseline: dict[str, Any],
    targets: dict[str, str],
) -> dict[str, float]:
    """Check every D0/E01 pair and price against its frozen M0/M1 row."""
    m0 = pd.read_parquet(m0_path)
    baseline_spec = baseline["artifacts"]["predictions.parquet"]
    m1_path = Path(baseline_spec["path"])
    if _sha256(m1_path) != baseline_spec["sha256"]:
        raise ValueError("M1 baseline prediction artifact changed")
    m1 = pd.read_parquet(m1_path)
    m0 = m0.loc[m0.apply(lambda row: row["target"] == targets[row["symbol"]], axis=1)]
    m1 = m1.loc[m1.apply(lambda row: row["target"] == targets[row["symbol"]], axis=1)]
    keys = ["symbol", "origin_trade_date", "target_trade_date", "fold_id", "model"]
    values = ["actual_close", "cutoff_price", "predicted_close"]
    result = {}
    for experiment in ("D0_PARENT", "E01_D0"):
        child = predictions.loc[predictions["experiment"] == experiment, keys + values]
        for label, parent in (("M0", m0), ("M1_B0", m1.loc[m1["model"] == "B0_NO_CHANGE"])):
            expected = parent.loc[parent["model"].isin(child["model"].unique()), keys + values]
            actual = child.loc[child["model"].isin(expected["model"].unique())]
            merged = actual.merge(expected, on=keys, how="outer", validate="one_to_one",
                                 suffixes=("_child", "_reference"), indicator=True)
            if len(merged) != len(expected) or not (merged["_merge"] == "both").all():
                raise ValueError(f"{experiment} does not reproduce {label} row keys")
            result[f"{experiment}/{label}"] = max(
                float(np.max(np.abs(merged[f"{field}_child"] - merged[f"{field}_reference"])))
                for field in values
            )
    return result


def _comparisons(
    config: dict[str, Any], protocol: dict[str, Any], metrics: dict[str, Any],
    predictions: pd.DataFrame, memberships: dict[str, Any], symbols: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    selection = protocol["selection"]
    rules = {
        "minimum_rmse_improvement": selection["minimum_rmse_improvement_each_anchor"],
        "minimum_fold_wins": selection["minimum_fold_wins_each_anchor"],
        "maximum_single_fold_degradation": selection["maximum_single_fold_degradation"],
        "maximum_mae_degradation": selection["maximum_mae_degradation_each_anchor"],
    }
    decisions: dict[str, Any] = {"rules": rules, "daily": {}, "intraday": {}}
    diagnostics: dict[str, Any] = {"daily": {}, "intraday": {}}
    for symbol in symbols:
        daily_champion = "D0_PARENT"
        daily_rows = []
        diagnostics["daily"][symbol] = {}
        for experiment in config["daily"]["ladder"][1:]:
            outcome = compare(metrics[experiment][symbol], metrics[daily_champion][symbol],
                              metrics[experiment][symbol]["B0_NO_CHANGE"], rules)
            outcome.update(experiment=experiment, parent=daily_champion)
            daily_rows.append(outcome)
            for anchor in ANCHORS:
                child = predictions.loc[(predictions.experiment == experiment)
                                        & (predictions.symbol == symbol)
                                        & (predictions.model == anchor)].rename(
                                            columns={"origin_trade_date": "trade_date"})
                parent = predictions.loc[(predictions.experiment == daily_champion)
                                         & (predictions.symbol == symbol)
                                         & (predictions.model == anchor)].rename(
                                             columns={"origin_trade_date": "trade_date"})
                diagnostics["daily"][symbol][f"{experiment}/{anchor}"] = _supporting(child, parent, config)
            if outcome["decision"] == "PROMOTE":
                daily_champion = experiment
        decisions["daily"][symbol] = {"chain": daily_rows, "promoted_champion": daily_champion}

        intraday_rows = []
        previous = "E01_D0"
        diagnostics["intraday"][symbol] = {}
        for experiment in config["intraday"]["ladder"][1:]:
            if memberships["availability"][symbol][experiment] != "AVAILABLE":
                intraday_rows.append({
                    "experiment": experiment, "parent": previous,
                    "decision": "DATA_UNAVAILABLE",
                    "reason": "fewer than two declared eligible sector peers",
                })
                continue
            outcome = compare(metrics[experiment][symbol], metrics[previous][symbol],
                              metrics[experiment][symbol]["B0_NO_CHANGE"], rules)
            outcome.update(
                experiment=experiment, parent=previous,
                versus_e01=compare(metrics[experiment][symbol], metrics["E01_D0"][symbol],
                                   metrics[experiment][symbol]["B0_NO_CHANGE"], rules),
            )
            intraday_rows.append(outcome)
            for anchor in ANCHORS:
                child = predictions.loc[(predictions.experiment == experiment)
                                        & (predictions.symbol == symbol)
                                        & (predictions.model == anchor)].rename(
                                            columns={"origin_trade_date": "trade_date"})
                parent = predictions.loc[(predictions.experiment == previous)
                                         & (predictions.symbol == symbol)
                                         & (predictions.model == anchor)].rename(
                                             columns={"origin_trade_date": "trade_date"})
                diagnostics["intraday"][symbol][f"{experiment}/{anchor}"] = _supporting(child, parent, config)
            previous = experiment
        decisions["intraday"][symbol] = {"chain": intraday_rows}
    return decisions, diagnostics


def run(config_path: Path, *, run_id: str, publish_registry: bool = False) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    protocol_path = Path(config["protocol_config"]["path"])
    if _sha256(protocol_path) != config["protocol_config"]["sha256"]:
        raise ValueError("frozen protocol config digest changed")
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    if protocol["protocol_revision"] != config["protocol_revision"]:
        raise ValueError("M2 protocol revision differs")
    if not Path(config["spec"]).is_file():
        raise FileNotFoundError(config["spec"])
    inputs = {name: _load_pinned(item) for name, item in config["inputs"].items()
              if name not in {"m0_anchor_metrics", "m0_anchor_predictions"}}
    m0_metrics_path = Path(config["inputs"]["m0_anchor_metrics"]["path"])
    if _sha256(m0_metrics_path) != config["inputs"]["m0_anchor_metrics"]["sha256"]:
        raise ValueError("frozen M0 anchor metrics changed")
    m0_metrics = json.loads(m0_metrics_path.read_text(encoding="utf-8"))
    m0_predictions_path = Path(config["inputs"]["m0_anchor_predictions"]["path"])
    if _sha256(m0_predictions_path) != config["inputs"]["m0_anchor_predictions"]["sha256"]:
        raise ValueError("frozen M0 anchor predictions changed")
    baseline = inputs["baseline_reference"]
    if baseline["status"] != "FROZEN" or not baseline["owner_acceptance"]:
        raise ValueError("M2 requires an owner-accepted M1 baseline reference")
    output_dir = Path(config["artifacts_root"]) / run_id / "m2_information_screen"
    if output_dir.exists():
        raise FileExistsError(f"run output already exists: {output_dir}")
    output_dir.mkdir(parents=True)

    datasets, dates, _, loaded, scoring, folds, targets = _load_context(config, protocol)
    source = _source_contract(config, scoring)
    symbols = list(protocol["data"]["symbols"])
    if set(targets["frozen_targets"]) != set(symbols):
        raise ValueError("frozen targets do not cover configured symbols")
    if baseline["configuration"]["origin_target_pair_sha256"] != scoring["origin_target_pair_sha256"]:
        raise ValueError("M1 baseline reference uses a different scoring population")
    if baseline["configuration"]["scored_rows_per_cell"] != sum(f["validation_sessions"] for f in folds["folds"]):
        raise ValueError("M1 baseline reference uses different validation folds")

    daily_blocks, daily_members = _daily_blocks(config, protocol, datasets, dates, source, loaded)
    intra_blocks, intra_members, peer_pit = _intraday_blocks(config, protocol, datasets, dates, source, loaded)
    blocks = daily_blocks | intra_blocks
    expected = sum(fold["validation_sessions"] for fold in folds["folds"])
    matrix_checks: dict[str, Any] = {}
    rows = []
    timings = []
    train_timing_ok = True
    scaler_train_only = True
    for ladder_name, experiments in (("daily", config["daily"]["ladder"]),
                                     ("intraday", config["intraday"]["ladder"])):
        for experiment in experiments:
            for symbol in symbols:
                if (symbol, experiment) not in blocks:
                    continue
                own = datasets[symbol]
                extra = blocks[symbol, experiment]
                matrix = own[FEATURE_NAMES_V52].reset_index(drop=True)
                if extra is not None:
                    matrix = pd.concat([matrix, extra.reset_index(drop=True)], axis=1)
                x = matrix.to_numpy(dtype=np.float64)
                matrix_checks[f"{symbol}/{experiment}"] = {
                    "rows": len(matrix), "columns": list(matrix.columns),
                    "finite": bool(np.isfinite(x).all()),
                }
                if not np.isfinite(x).all():
                    raise ValueError(f"non-finite M2 matrix: {symbol}/{experiment}")
                target = targets["frozen_targets"][symbol]
                for fold in folds["folds"]:
                    train = own["origin_trade_date"].astype(str).isin(fold["train_dates"]).to_numpy()
                    valid = own["origin_trade_date"].astype(str).isin(fold["validation_dates"]).to_numpy()
                    train_frame = own.loc[train]
                    validation_start = date.fromisoformat(fold["validation_boundary"][0])
                    train_timing_ok &= bool(len(train_frame)
                        and (train_frame["target_trade_date"] < validation_start).all()
                        and train.sum() == fold["train_sessions"]
                        and valid.sum() == fold["validation_sessions"])
                    y_train = transform_target(
                        target, own.loc[train, "target_close"].to_numpy(float),
                        own.loc[train, "cutoff_price"].to_numpy(float),
                    )
                    cutoff_valid = own.loc[valid, "cutoff_price"].to_numpy(float)
                    actual_valid = own.loc[valid, "target_close"].to_numpy(float)
                    for model_name in ("B0_NO_CHANGE", *ANCHORS):
                        begin = clock.perf_counter()
                        if model_name == "B0_NO_CHANGE":
                            predicted = no_change_prediction(cutoff_valid)
                            fit_seconds = 0.0
                        else:
                            seed = protocol["anchor_models"]["A1_EXTRATREES"]["fold_seeds"][fold["fold_id"] - 1]
                            model = (make_ridge_anchor() if model_name == "A0_RIDGE"
                                     else make_extratrees_anchor(seed=seed))
                            model.fit(x[train], y_train)
                            fitted = clock.perf_counter()
                            fit_seconds = fitted - begin
                            predicted = inverse_target(target, model.predict(x[valid]), cutoff_valid)
                            if model_name == "A0_RIDGE":
                                scaler_train_only &= bool(model.named_steps["scale"].n_samples_seen_ == train.sum())
                        elapsed = clock.perf_counter() - begin
                        timings.append({
                            "ladder": ladder_name, "experiment": experiment, "symbol": symbol,
                            "fold_id": fold["fold_id"], "model": model_name,
                            "train_rows": int(train.sum()), "validation_rows": int(valid.sum()),
                            "fit_seconds": fit_seconds, "total_seconds": elapsed,
                        })
                        for position, (_, item) in enumerate(own.loc[valid].iterrows()):
                            rows.append({
                                "ladder": ladder_name, "experiment": experiment,
                                "symbol": symbol, "model": model_name, "fold_id": fold["fold_id"],
                                "origin_trade_date": item["origin_trade_date"],
                                "target_trade_date": item["target_trade_date"],
                                "actual_close": float(actual_valid[position]),
                                "cutoff_price": float(cutoff_valid[position]),
                                "predicted_close": float(predicted[position]),
                            })
            print(f"Finished {experiment}", flush=True)
    predictions = pd.DataFrame(rows).sort_values(
        ["ladder", "experiment", "symbol", "model", "fold_id", "origin_trade_date"]
    ).reset_index(drop=True)
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False), output_dir / "predictions.parquet")
    metrics = _score(predictions)
    decisions, diagnostics = _comparisons(config, protocol, metrics, predictions, intra_members, symbols)

    coverage = {}
    expected_keys = {
        (fold["fold_id"], day)
        for fold in folds["folds"] for day in fold["validation_dates"]
    }
    for (experiment, symbol, model), group in predictions.groupby(["experiment", "symbol", "model"]):
        actual_keys = set(zip(group["fold_id"], group["origin_trade_date"].astype(str), strict=True))
        coverage[f"{experiment}/{symbol}/{model}"] = {
            "expected_rows": expected, "produced_rows": len(group),
            "exact_validation_keys": actual_keys == expected_keys,
            "non_finite_predictions": int((~np.isfinite(group["predicted_close"].to_numpy(float))).sum()),
            "fallbacks": 0, "deleted_rows": 0,
        }
    reference_diffs = {}
    for symbol in symbols:
        for experiment in ("D0_PARENT", "E01_D0"):
            b0 = metrics[experiment][symbol]["B0_NO_CHANGE"]["aggregate"]["rmse"]
            reference_diffs[f"{symbol}/{experiment}/B0"] = abs(
                b0 - baseline["reference_metrics"][symbol]["B0_NO_CHANGE"]["aggregate"]["rmse"]
            )
            for anchor in ANCHORS:
                reference_diffs[f"{symbol}/{experiment}/{anchor}"] = abs(
                    metrics[experiment][symbol][anchor]["aggregate"]["rmse"]
                    - m0_metrics[symbol][targets["frozen_targets"][symbol]][anchor]["aggregate"]["rmse"]
                )
    row_diffs = _parent_row_differences(
        predictions, m0_predictions_path, baseline, targets["frozen_targets"]
    )
    gates = {
        "FROZEN_INPUTS": all(inputs[name]["status"] == status for name, status in (
            ("scoring_manifest", "PASS"), ("fold_manifest", "FROZEN"),
            ("target_manifest", "FROZEN"), ("baseline_reference", "FROZEN"))),
        "SOURCE_CONTRACT": source["status"] == "PASS",
        "COMMON_POPULATION": len(dates) == scoring["scoring_sessions"]
            and all(v["rows"] == len(dates) and v["finite"] for v in matrix_checks.values()),
        "FULL_COVERAGE": all(v["produced_rows"] == expected and v["exact_validation_keys"]
                             and v["non_finite_predictions"] == 0 for v in coverage.values()),
        "PARENT_REPRODUCTION_1E12": max(reference_diffs.values()) <= 1e-12,
        "PARENT_ROW_REPRODUCTION_1E12": max(row_diffs.values()) <= 1e-12,
        "TRAIN_LABEL_AVAILABILITY": train_timing_ok,
        "TRAIN_ONLY_SCALING": scaler_train_only,
        "DAILY_SAME_DAY_PIT": _daily_pit_probe(
            read_development(Path(config["daily_panel"]["path"]),
                start=date.fromisoformat(config["daily_panel"]["history_start"]),
                end=date.fromisoformat(protocol["periods"]["development_end"]),
                boundary=date.fromisoformat(protocol["periods"]["development_end"])).to_pandas(),
            dates, daily_members["market"]),
        "PEER_FULL_EQUALS_TRUNCATED": peer_pit,
        "SEALED_ISOLATION": dates[-1] < date.fromisoformat(protocol["periods"]["final_test_start"])
            and not any("sealed" in Path(path).parts for path in loaded),
        "NO_PEER_LABEL": all(
            source["daily_sources"][name]["uses_previous_day_only"]
            for name in daily_members["market"]),
    }
    failed = sorted(name for name, passed in gates.items() if not passed)
    verification = {
        "status": "PASS" if not failed else "FAIL", "failed_gates": failed,
        "hard_gates": {name: "PASS" if passed else "FAIL" for name, passed in gates.items()},
        "parent_rmse_absolute_differences": reference_diffs,
        "parent_row_max_absolute_differences": row_diffs,
        "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
        "scored_rows_per_cell": expected,
        "matrix_checks": matrix_checks,
        "loaded_paths": loaded,
        "sealed_paths_loaded": [],
    }
    _json_dump(output_dir / "metrics.json", metrics)
    _json_dump(output_dir / "coverage.json", coverage)
    _json_dump(output_dir / "comparisons.json", decisions)
    _json_dump(output_dir / "supporting_diagnostics.json", diagnostics)
    _json_dump(output_dir / "timing.json", timings)
    _json_dump(output_dir / "verification.json", verification)
    _json_dump(output_dir / "source_membership.json", {
        "daily": daily_members, "intraday": intra_members,
        "source_contract_sha256": _sha256(Path(config["source_contract_registry"])),
    })
    _json_dump(output_dir / "construct_validity.json", {
        "daily_market_proxy": "equal-weight delivered non-target stocks",
        "daily_market_members": daily_members["market"],
        "intraday_market_proxy": "equal-weight eligible delivered peers",
        "intraday_market_members": intra_members["market"],
        "set_yardstick_correlation": "NOT_TESTABLE_WITHOUT_A_DEVELOPMENT_ONLY_INDEX_PARTITION",
        "role": "context_only_no_gate_override",
    })
    run_manifest = {
        "status": verification["status"], "run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(),
        "experiment_id": config["experiment_id"], "protocol_revision": config["protocol_revision"],
        "config": str(config_path), "config_sha256": _sha256(config_path),
        "spec": config["spec"], "spec_sha256": _sha256(Path(config["spec"])),
        "source_contract_sha256": _sha256(Path(config["source_contract_registry"])),
        "input_sha256": {name: item["sha256"] for name, item in config["inputs"].items()},
        "code_digests": _method_digests(protocol) | {
            str(Path(__file__)): _sha256(Path(__file__)),
            str(Path(__file__).with_name("m2_sources.py")): _sha256(Path(__file__).with_name("m2_sources.py")),
        },
        "targets": targets["frozen_targets"], "scoring_sessions": len(dates),
        "scored_rows_per_cell": expected,
        "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
        "final_test_status": "SEALED_NOT_LOADED", "test_exposure": scoring["test_exposure"],
        "decisions": {
            ladder: {symbol: {row["experiment"]: row["decision"]
                              for row in decisions[ladder][symbol]["chain"]}
                     for symbol in symbols}
            for ladder in ("daily", "intraday")
        },
        "outputs": ["predictions.parquet", "metrics.json", "coverage.json", "comparisons.json",
                    "supporting_diagnostics.json", "timing.json", "verification.json",
                    "source_membership.json", "construct_validity.json"],
    }
    _json_dump(output_dir / "run_manifest.json", run_manifest)
    if failed:
        raise RuntimeError(f"M2 hard gates failed: {failed}")
    if publish_registry:
        recommendation = {
            symbol: {
                "daily_champion": decisions["daily"][symbol]["promoted_champion"],
                "intraday_promotions": [row["experiment"] for row in decisions["intraday"][symbol]["chain"]
                                       if row["decision"] == "PROMOTE"],
            }
            for symbol in symbols
        }
        registry = {
            "manifest_id": "task3-v5.3-m2-information-set",
            "status": "AWAITING_OWNER_ACCEPTANCE", "milestone": "M2",
            "protocol_revision": config["protocol_revision"], "run_id": run_id,
            "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
            "source_contract_sha256": _sha256(Path(config["source_contract_registry"])),
            "recommendation": recommendation, "decisions": decisions,
            "artifacts": {name: {"path": str(output_dir / name),
                                 "sha256": _sha256(output_dir / name)}
                          for name in run_manifest["outputs"]},
            "owner_acceptance": None,
        }
        _publish_json(Path(config["information_set_registry"]), registry)
    return run_manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--publish-registry", action="store_true")
    args = parser.parse_args()
    result = run(args.config, run_id=args.run_id, publish_registry=args.publish_registry)
    print(json.dumps({"status": result["status"], "decisions": result["decisions"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
