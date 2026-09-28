"""Build the v5.3 MD freeze and run the next-session M0 target screen."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from src.task3.versions5.pipeline.dataquality import (
    dq01_source_contract,
    dq02_schema_invariants,
    dq03_calendar_sessions,
    dq04_intraday_completeness,
    dq05_cutoff_origin,
    dq08_cross_source_alignment,
)
from src.task3.versions5.pipeline.evaluation import regression_metrics
from src.task3.versions5.pipeline.features_v52 import (
    FEATURE_NAMES_V52,
    build_f0_v52_dataset,
    derive_population_v52,
)
from src.task3.versions5.pipeline.models import (
    TARGETS,
    OrdinaryLeastSquares,
    inverse_target,
    make_extratrees_anchor,
    make_ridge_anchor,
    no_change_prediction,
    predict_training_mean,
    transform_target,
)
from src.task3.versions5.pipeline.snapshot import load_development_table


MODELS = ("B0_NO_CHANGE", "B1_TRAIN_MEAN", "B2_OLS_F0", "A0_RIDGE", "A1_EXTRATREES")
ANCHORS = ("A0_RIDGE", "A1_EXTRATREES")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def _jsonl_dump(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, default=str) + "\n" for row in rows),
        encoding="utf-8",
    )


def _digest_lines(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _load_calendar(spec: dict[str, str]) -> tuple[list[date], dict[str, Any]]:
    path = Path(spec["path"])
    if _sha256(path) != spec["sha256"]:
        raise ValueError("calendar SHA-256 differs from the approved config")
    payload = json.loads(path.read_text(encoding="utf-8"))
    dates = [date.fromisoformat(value) for value in payload["dates"]]
    if dates != sorted(set(dates)):
        raise ValueError("calendar dates must be unique and sorted")
    if payload.get("calendar_source") != spec["source"]:
        raise ValueError("calendar source differs from the approved config")
    return dates, payload


def build_next_session_mapping(
    calendar_dates: list[date], origins: list[date], *, partition_end: date
) -> pd.DataFrame:
    """Map each origin to the next full-calendar session before applying eligibility."""
    positions = {day: index for index, day in enumerate(calendar_dates)}
    rows = []
    for origin in origins:
        position = positions.get(origin)
        target = (
            calendar_dates[position + 1]
            if position is not None and position + 1 < len(calendar_dates)
            else None
        )
        if position is None:
            status = "MISSING_ORIGIN_SESSION"
        elif target is None or target > partition_end:
            status = "HORIZON_OUT_OF_WINDOW"
        else:
            status = "OK"
        rows.append(
            {
                "origin_trade_date": origin,
                "target_trade_date": target,
                "mapping_status": status,
            }
        )
    return pd.DataFrame(rows)


def build_purged_folds(
    scoring_dates: list[date],
    mapping: pd.DataFrame,
    boundary_reference: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep old validation date blocks and purge labels unavailable at fold fit."""
    target_of = dict(zip(mapping["origin_trade_date"], mapping["target_trade_date"], strict=True))
    folds = []
    for reference in boundary_reference:
        validation_start = date.fromisoformat(reference["validation_dates"][0])
        validation_end = date.fromisoformat(reference["validation_dates"][1])
        train_candidates = [day for day in scoring_dates if day < validation_start]
        purged = [
            day
            for day in train_candidates
            if target_of.get(day) is None or target_of[day] >= validation_start
        ]
        train = [day for day in train_candidates if day not in set(purged)]
        validation = [day for day in scoring_dates if validation_start <= day <= validation_end]
        if not train or not validation:
            raise ValueError(f"fold {reference['fold_id']} has an empty train or validation set")
        folds.append(
            {
                "fold_id": reference["fold_id"],
                "validation_boundary": [validation_start.isoformat(), validation_end.isoformat()],
                "fold_fit_asof": f"{validation_start.isoformat()}T15:59:00+07:00",
                "train_dates": [day.isoformat() for day in train],
                "validation_dates": [day.isoformat() for day in validation],
                "purged_dates": [day.isoformat() for day in purged],
                "purge_reason": "TARGET_NOT_AVAILABLE_AT_FIT",
                "train_candidates": len(train_candidates),
                "train_sessions": len(train),
                "purged_sessions": len(purged),
                "validation_sessions": len(validation),
            }
        )
    return folds


def attach_next_session_labels(
    features: pd.DataFrame,
    mapping: pd.DataFrame,
    daily: pd.DataFrame,
    *,
    symbol: str,
) -> pd.DataFrame:
    valid_mapping = mapping.loc[
        mapping["mapping_status"] == "OK", ["origin_trade_date", "target_trade_date"]
    ]
    frame = features.rename(columns={"trade_date": "origin_trade_date"}).drop(
        columns="official_close"
    )
    frame = frame.merge(valid_mapping, on="origin_trade_date", how="inner", validate="one_to_one")
    labels = daily.loc[daily["symbol"] == symbol, ["trade_date", "close"]].rename(
        columns={"trade_date": "target_trade_date", "close": "target_close"}
    )
    return frame.merge(labels, on="target_trade_date", how="left", validate="many_to_one")


def _pair_digest(mapping: pd.DataFrame) -> str:
    return _digest_lines(
        [
            f"{row.origin_trade_date.isoformat()}->{row.target_trade_date.isoformat()}"
            for row in mapping.itertuples(index=False)
        ]
    )


def _dq06_mapping_and_labels(
    mapping: pd.DataFrame,
    datasets: dict[str, pd.DataFrame],
    calendar_dates: list[date],
) -> dict[str, Any]:
    findings = []
    positions = {day: index for index, day in enumerate(calendar_dates)}
    ok = mapping[mapping["mapping_status"] == "OK"]
    for row in ok.itertuples(index=False):
        if row.target_trade_date <= row.origin_trade_date:
            findings.append(f"non-forward mapping at {row.origin_trade_date}")
        elif positions[row.target_trade_date] != positions[row.origin_trade_date] + 1:
            findings.append(f"non-adjacent SET-session mapping at {row.origin_trade_date}")
    missing = {
        symbol: [str(day) for day in frame.loc[frame["target_close"].isna(), "target_trade_date"]]
        for symbol, frame in datasets.items()
    }
    for symbol, days in missing.items():
        if days:
            findings.append(f"{symbol} missing {len(days)} in-window target labels")
    return {
        "gate": "DQ06_NEXT_SESSION_LABEL_QUALITY",
        "passed": not findings,
        "findings": findings,
        "mapping_status_counts": mapping["mapping_status"].value_counts().to_dict(),
        "missing_labels": missing,
        "mapping_is_one_set_session": not any("non-adjacent" in item for item in findings),
    }


def _clock_seconds(values: pd.Series) -> pd.Series:
    return values.dt.hour * 3600 + values.dt.minute * 60 + values.dt.second


def _dq07_point_in_time(
    intraday: dict[str, pa.Table],
    daily: pd.DataFrame,
    datasets: dict[str, pd.DataFrame],
    mapping: pd.DataFrame,
    *,
    cutoff: time,
) -> dict[str, Any]:
    findings = []
    checks = {}
    target_of = dict(zip(mapping["origin_trade_date"], mapping["target_trade_date"], strict=True))
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    columns = [*FEATURE_NAMES_V52, "cutoff_price"]
    for symbol, table in intraday.items():
        raw = table.to_pandas()
        seconds = _clock_seconds(pd.to_datetime(raw["bar_end"]))
        full = build_f0_v52_dataset(raw, daily, symbol=symbol, cutoff=cutoff)
        truncated = build_f0_v52_dataset(
            raw.loc[seconds <= cutoff_seconds], daily, symbol=symbol, cutoff=cutoff
        )
        scored = set(datasets[symbol]["origin_trade_date"])
        full_scored = full[full["trade_date"].isin(scored)].set_index("trade_date")[columns]
        truncated_scored = truncated[truncated["trade_date"].isin(scored)].set_index("trade_date")[columns]

        poisoned = raw.copy()
        future = seconds > cutoff_seconds
        for column in ("open", "high", "low", "close"):
            poisoned.loc[future, column] = poisoned.loc[future, column].astype(float) * 1000.0
        future_features = build_f0_v52_dataset(poisoned, daily, symbol=symbol, cutoff=cutoff)
        future_scored = future_features[future_features["trade_date"].isin(scored)].set_index(
            "trade_date"
        )[columns]

        probe = sorted(scored)[len(scored) // 2]
        target = target_of[probe]
        same_day_daily = daily.copy()
        same_day_mask = (same_day_daily["symbol"] == symbol) & (
            same_day_daily["trade_date"] == probe
        )
        same_day_daily.loc[same_day_mask, "close"] = (
            same_day_daily.loc[same_day_mask, "close"].astype(float) + 100.0
        )
        same_day_features = build_f0_v52_dataset(
            raw, same_day_daily, symbol=symbol, cutoff=cutoff
        ).set_index("trade_date")

        future_daily = daily.copy()
        target_mask = (future_daily["symbol"] == symbol) & (
            future_daily["trade_date"] == target
        )
        future_daily.loc[target_mask, "close"] = (
            future_daily.loc[target_mask, "close"].astype(float) + 100.0
        )
        target_features = build_f0_v52_dataset(
            raw, future_daily, symbol=symbol, cutoff=cutoff
        ).set_index("trade_date")

        symbol_checks = {
            "full_equals_truncated": full_scored.equals(truncated_scored),
            "future_bar_perturbation_is_inert": full_scored.equals(future_scored),
            "same_day_close_is_not_an_origin_feature": np.allclose(
                full.set_index("trade_date").loc[probe, columns].astype(float),
                same_day_features.loc[probe, columns].astype(float),
                rtol=0,
                atol=0,
            ),
            "next_session_label_is_not_an_origin_feature": np.allclose(
                full.set_index("trade_date").loc[probe, columns].astype(float),
                target_features.loc[probe, columns].astype(float),
                rtol=0,
                atol=0,
            ),
        }
        checks[symbol] = symbol_checks | {
            "probe_origin": probe.isoformat(),
            "probe_target": target.isoformat(),
        }
        findings.extend(
            f"{symbol}: {name} failed" for name, passed in symbol_checks.items() if not passed
        )
    return {
        "gate": "DQ07_POINT_IN_TIME_NEXT_SESSION",
        "passed": not findings,
        "findings": findings,
        "checks": checks,
    }


def _dq09_feature_history(datasets: dict[str, pd.DataFrame]) -> dict[str, Any]:
    findings = []
    readiness = {}
    required = [*FEATURE_NAMES_V52, "cutoff_price", "target_close"]
    for symbol, frame in datasets.items():
        values = frame[required].astype(float).to_numpy()
        if not np.isfinite(values).all():
            findings.append(f"{symbol} contains a non-finite required value")
        readiness[symbol] = {
            "rows": len(frame),
            "start": str(frame["origin_trade_date"].min()),
            "end": str(frame["origin_trade_date"].max()),
            "feature_names": FEATURE_NAMES_V52,
        }
    return {
        "gate": "DQ09_FEATURE_AND_LABEL_READINESS",
        "passed": not findings,
        "findings": findings,
        "readiness": readiness,
        "imputation_policy": "none",
    }


def _dq10_population_and_folds(
    scoring_dates: list[date],
    datasets: dict[str, pd.DataFrame],
    folds: list[dict[str, Any]],
    mapping: pd.DataFrame,
    loaded_paths: list[str],
) -> dict[str, Any]:
    findings = []
    populations = {
        symbol: frame["origin_trade_date"].tolist() for symbol, frame in datasets.items()
    }
    if len({tuple(days) for days in populations.values()}) != 1:
        findings.append("symbol scoring populations differ")
    if next(iter(populations.values())) != scoring_dates:
        findings.append("dataset population differs from the frozen scoring dates")
    target_of = dict(zip(mapping["origin_trade_date"], mapping["target_trade_date"], strict=True))
    validation_seen: set[str] = set()
    for fold in folds:
        start = date.fromisoformat(fold["validation_boundary"][0])
        if any(target_of[date.fromisoformat(day)] >= start for day in fold["train_dates"]):
            findings.append(f"fold {fold['fold_id']} contains an unavailable training label")
        overlap = validation_seen & set(fold["validation_dates"])
        if overlap:
            findings.append(f"fold {fold['fold_id']} overlaps earlier validation dates")
        validation_seen.update(fold["validation_dates"])
    sealed = [path for path in loaded_paths if "sealed" in Path(path).parts]
    if sealed:
        findings.append(f"sealed paths loaded: {sealed}")
    pair_frame = mapping[
        mapping["origin_trade_date"].isin(scoring_dates) & (mapping["mapping_status"] == "OK")
    ]
    return {
        "gate": "DQ10_SCORING_AND_PURGED_FOLD_FREEZE",
        "passed": not findings,
        "findings": findings,
        "scoring_sessions": len(scoring_dates),
        "pair_digest": _pair_digest(pair_frame),
        "fold_sizes": [
            {
                "fold_id": fold["fold_id"],
                "train": fold["train_sessions"],
                "purged": fold["purged_sessions"],
                "validation": fold["validation_sessions"],
            }
            for fold in folds
        ],
        "sealed_paths_loaded": sealed,
    }


def _fit_models(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_valid: np.ndarray,
    cutoff_valid: np.ndarray,
    *,
    target_name: str,
    seed: int,
) -> dict[str, np.ndarray]:
    predictions = {
        "B0_NO_CHANGE": no_change_prediction(cutoff_valid),
        "B1_TRAIN_MEAN": predict_training_mean(
            target_name, y_train, cutoff_prices=cutoff_valid
        ),
    }
    estimators = {
        "B2_OLS_F0": OrdinaryLeastSquares(),
        "A0_RIDGE": make_ridge_anchor(),
        "A1_EXTRATREES": make_extratrees_anchor(seed=seed),
    }
    for name, estimator in estimators.items():
        estimator.fit(x_train, y_train)
        predictions[name] = inverse_target(
            target_name, estimator.predict(x_valid), cutoff_valid
        )
    return predictions


def _score(predictions: pd.DataFrame, symbols: list[str]) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    for symbol in symbols:
        metrics[symbol] = {}
        for target_name in TARGETS:
            metrics[symbol][target_name] = {}
            for model in MODELS:
                cell = predictions[
                    (predictions["symbol"] == symbol)
                    & (predictions["target"] == target_name)
                    & (predictions["model"] == model)
                ]
                metrics[symbol][target_name][model] = {
                    "aggregate": regression_metrics(
                        cell["actual_close"], cell["predicted_close"], cell["cutoff_price"]
                    ),
                    "folds": {
                        str(fold_id): regression_metrics(
                            fold["actual_close"], fold["predicted_close"], fold["cutoff_price"]
                        )
                        for fold_id, fold in cell.groupby("fold_id", sort=True)
                    },
                }
    return metrics


def select_targets(metrics: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    rules = config["selection"]
    reference_target = rules["reference_target"]
    tie_order = {name: index for index, name in enumerate(rules["tie_order"])}
    decisions = {}
    for symbol, symbol_metrics in metrics.items():
        passed: list[tuple[float, str]] = []
        evidence = {}
        for target in TARGETS:
            if target == reference_target:
                continue
            anchor_results = {}
            improvements = []
            target_passes = True
            for anchor in ANCHORS:
                reference = symbol_metrics[reference_target][anchor]
                challenger = symbol_metrics[target][anchor]
                rmse_improvement = 1.0 - (
                    challenger["aggregate"]["rmse"] / reference["aggregate"]["rmse"]
                )
                mae_degradation = (
                    challenger["aggregate"]["mae"] / reference["aggregate"]["mae"] - 1.0
                )
                fold_ids = sorted(reference["folds"], key=int)
                fold_degradation = [
                    challenger["folds"][fold_id]["rmse"]
                    / reference["folds"][fold_id]["rmse"]
                    - 1.0
                    for fold_id in fold_ids
                ]
                fold_wins = sum(value < 0 for value in fold_degradation)
                anchor_passes = (
                    rmse_improvement >= rules["minimum_rmse_improvement_each_anchor"]
                    and fold_wins >= rules["minimum_fold_wins_each_anchor"]
                    and max(fold_degradation) <= rules["maximum_single_fold_degradation"]
                    and mae_degradation <= rules["maximum_mae_degradation_each_anchor"]
                )
                target_passes &= anchor_passes
                improvements.append(rmse_improvement)
                anchor_results[anchor] = {
                    "rmse_improvement": rmse_improvement,
                    "mae_degradation": mae_degradation,
                    "fold_wins": fold_wins,
                    "maximum_fold_degradation": max(fold_degradation),
                    "passes": anchor_passes,
                }
            ranking_score = (
                float(np.sqrt(np.prod(improvements))) if min(improvements) >= 0 else None
            )
            evidence[target] = {
                "passes": target_passes,
                "ranking_score": ranking_score,
                "anchors": anchor_results,
            }
            if target_passes and ranking_score is not None:
                passed.append((ranking_score, target))
        if passed:
            best = max(score for score, _ in passed)
            tied = [
                target for score, target in passed if best - score <= rules["tie_tolerance"]
            ]
            recommended = min(tied, key=tie_order.__getitem__)
        else:
            recommended = rules["fallback_target"]
        decisions[symbol] = {
            "recommended_target": recommended,
            "working_target_proposal": config["targets"]["working_proposal"],
            "structural_choice_required": (
                recommended != config["targets"]["working_proposal"]
            ),
            "status": "AWAITING_OWNER_FREEZE",
            "challenger_evidence": evidence,
        }
    return decisions


def _method_digests(config: dict[str, Any]) -> dict[str, str]:
    digests = {}
    for name, spec in config["inherited_methods"].items():
        actual = _sha256(Path(spec["path"]))
        if actual != spec["sha256"]:
            raise ValueError(f"inherited {name} implementation digest changed")
        digests[spec["path"]] = actual
    own = Path(__file__)
    digests[str(own)] = _sha256(own)
    return digests


def _publish_json(path: Path, payload: dict[str, Any]) -> None:
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing != payload:
            raise FileExistsError(f"refusing to overwrite different registry: {path}")
        return
    _json_dump(path, payload)


def run(config_path: Path, *, run_id: str, publish_registries: bool = False) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    code_digests = _method_digests(config)
    artifact_root = Path(config["artifacts"]["root"]) / run_id
    if artifact_root.exists():
        raise FileExistsError(f"run output already exists: {artifact_root}")
    md_dir = artifact_root / "md"
    m0_dir = artifact_root / "m0_target_screen"
    md_dir.mkdir(parents=True)

    calendar_dates, calendar_payload = _load_calendar(config["data"]["calendar"])
    cutoff = time.fromisoformat(config["prediction"]["information_cutoff"])
    development_start = date.fromisoformat(config["periods"]["development_start"])
    development_end = date.fromisoformat(config["periods"]["development_end"])
    calendar_origins = [
        day for day in calendar_dates if development_start <= day <= development_end
    ]
    mapping = build_next_session_mapping(
        calendar_dates, calendar_origins, partition_end=development_end
    )

    snapshot_root = Path(config["data"]["snapshot_root"])
    development_root = snapshot_root / "development"
    loaded_paths = []
    intraday = {}
    for symbol in config["data"]["symbols"]:
        path = development_root / f"intraday_{symbol}.parquet"
        intraday[symbol] = load_development_table(path)
        loaded_paths.append(str(path))
    daily_path = development_root / "official_daily.parquet"
    daily_table = load_development_table(daily_path)
    daily = daily_table.to_pandas()
    loaded_paths.append(str(daily_path))

    facts, base_dates, base_datasets, dropped_incomplete = derive_population_v52(
        config,
        intraday,
        daily,
        cutoff=cutoff,
        window=(development_start, development_end),
    )
    datasets = {
        symbol: attach_next_session_labels(frame, mapping, daily, symbol=symbol)
        for symbol, frame in base_datasets.items()
    }
    missing_in_window = {
        symbol: frame.loc[frame["target_close"].isna(), "target_trade_date"].tolist()
        for symbol, frame in datasets.items()
    }
    scoring_dates = sorted(
        set(base_dates)
        & set(mapping.loc[mapping["mapping_status"] == "OK", "origin_trade_date"])
    )
    datasets = {
        symbol: frame[frame["origin_trade_date"].isin(scoring_dates)]
        .sort_values("origin_trade_date")
        .reset_index(drop=True)
        for symbol, frame in datasets.items()
    }

    boundary_payload = json.loads(
        Path(config["folds"]["boundary_reference"]).read_text(encoding="utf-8")
    )
    folds = build_purged_folds(scoring_dates, mapping, boundary_payload["folds"])

    snapshot_manifest = json.loads(
        (snapshot_root / "snapshot_manifest.json").read_text(encoding="utf-8")
    )
    daily_manifest = json.loads(
        Path(config["data"]["official_daily"]["manifest_path"]).read_text(encoding="utf-8")
    )
    dq01 = dq01_source_contract(
        config, snapshot_manifest, daily_manifest, intraday, daily_table
    )
    dq01["calendar"] = {
        "path": config["data"]["calendar"]["path"],
        "sha256": config["data"]["calendar"]["sha256"],
        "source": calendar_payload["calendar_source"],
        "contains_dates_only": True,
        "coverage": [calendar_dates[0].isoformat(), calendar_dates[-1].isoformat()],
    }
    gates = [
        dq01,
        dq02_schema_invariants(intraday, daily_table),
        dq03_calendar_sessions(facts, daily_table, (development_start, development_end)),
        dq04_intraday_completeness(facts, config["data_quality"]),
        dq05_cutoff_origin(facts, config["data_quality"]),
        _dq06_mapping_and_labels(mapping, datasets, calendar_dates),
        _dq07_point_in_time(intraday, daily, datasets, mapping, cutoff=cutoff),
        dq08_cross_source_alignment(facts, intraday, daily_table),
        _dq09_feature_history(datasets),
        _dq10_population_and_folds(
            scoring_dates, datasets, folds, mapping, loaded_paths
        ),
    ]
    status = "PASS" if all(gate["passed"] for gate in gates) else "FAIL"

    mapping_output = mapping.copy()
    mapping_output["feature_ready"] = mapping_output["origin_trade_date"].isin(base_dates)
    mapping_output["scored"] = mapping_output["origin_trade_date"].isin(scoring_dates)
    pq.write_table(
        pa.Table.from_pandas(mapping_output, preserve_index=False),
        md_dir / "origin_target_mapping.parquet",
    )
    pq.write_table(
        pa.Table.from_pandas(facts, preserve_index=False), md_dir / "session_facts.parquet"
    )

    exclusions = []
    for row in mapping_output.loc[~mapping_output["scored"]].itertuples(index=False):
        if row.mapping_status != "OK":
            reason = row.mapping_status
        elif not row.feature_ready:
            reason = "ORIGIN_NOT_FEATURE_READY"
        else:
            reason = "LABEL_NOT_READY"
        exclusions.append(
            {
                "origin_trade_date": row.origin_trade_date,
                "target_trade_date": row.target_trade_date,
                "reason": reason,
            }
        )
    _jsonl_dump(md_dir / "exclusions.jsonl", exclusions)

    pair_frame = mapping[
        mapping["origin_trade_date"].isin(scoring_dates) & (mapping["mapping_status"] == "OK")
    ]
    scoring_manifest = {
        "manifest_id": "task3-v5.3-next-session-scoring",
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "protocol_revision": config["protocol_revision"],
        "config": str(config_path),
        "config_sha256": _sha256(config_path),
        "calendar_path": config["data"]["calendar"]["path"],
        "calendar_sha256": config["data"]["calendar"]["sha256"],
        "development_origin_window": [development_start.isoformat(), development_end.isoformat()],
        "label_containment_end": development_end.isoformat(),
        "scoring_sessions": len(scoring_dates),
        "scoring_start": scoring_dates[0].isoformat(),
        "scoring_end": scoring_dates[-1].isoformat(),
        "origin_dates_sha256": _digest_lines([day.isoformat() for day in scoring_dates]),
        "origin_target_pair_sha256": _pair_digest(pair_frame),
        "excluded_origins": exclusions,
        "dropped_for_incomplete_f0": [str(day) for day in dropped_incomplete],
        "missing_in_window_labels": missing_in_window,
        "loaded_paths": loaded_paths,
        "sealed_paths_loaded": [path for path in loaded_paths if "sealed" in Path(path).parts],
        "test_exposure": config["test_exposure"],
        "code_digests": code_digests,
    }
    fold_manifest = {
        "manifest_id": "task3-v5.3-purged-development-folds",
        "status": "FROZEN" if status == "PASS" else "INVALID",
        "protocol_revision": config["protocol_revision"],
        "boundary_reference": config["folds"]["boundary_reference"],
        "boundary_reference_sha256": _sha256(Path(config["folds"]["boundary_reference"])),
        "origin_target_pair_sha256": scoring_manifest["origin_target_pair_sha256"],
        "label_availability_assumption": config["folds"]["label_availability"],
        "folds": folds,
    }
    dq_report = {
        "status": status,
        "created_at": scoring_manifest["created_at"],
        "protocol_revision": config["protocol_revision"],
        "gate_status": {
            gate["gate"]: ("PASS" if gate["passed"] else "FAIL") for gate in gates
        },
        "gates": gates,
    }
    _json_dump(md_dir / "data_quality_report.json", dq_report)
    _json_dump(md_dir / "scoring_manifest_v53.json", scoring_manifest)
    _json_dump(md_dir / "development_folds_v53.json", fold_manifest)
    if status != "PASS":
        _json_dump(
            artifact_root / "run_manifest.json",
            {
                "status": "FAIL",
                "run_id": run_id,
                "failed_gates": [gate["gate"] for gate in gates if not gate["passed"]],
                "sealed_paths_loaded": scoring_manifest["sealed_paths_loaded"],
            },
        )
        raise RuntimeError("MD gates failed; M0 target screen was not run")

    rows = []
    seeds = config["anchor_models"]["A1_EXTRATREES"]["fold_seeds"]
    for symbol, frame in datasets.items():
        for target_name in TARGETS:
            for fold in folds:
                train = frame["origin_trade_date"].astype(str).isin(fold["train_dates"])
                valid = frame["origin_trade_date"].astype(str).isin(fold["validation_dates"])
                x_train = frame.loc[train, FEATURE_NAMES_V52].to_numpy(dtype=np.float64)
                x_valid = frame.loc[valid, FEATURE_NAMES_V52].to_numpy(dtype=np.float64)
                cutoff_train = frame.loc[train, "cutoff_price"].to_numpy(dtype=np.float64)
                cutoff_valid = frame.loc[valid, "cutoff_price"].to_numpy(dtype=np.float64)
                target_train = frame.loc[train, "target_close"].to_numpy(dtype=np.float64)
                y_train = transform_target(target_name, target_train, cutoff_train)
                predicted = _fit_models(
                    x_train,
                    y_train,
                    x_valid,
                    cutoff_valid,
                    target_name=target_name,
                    seed=seeds[fold["fold_id"] - 1],
                )
                valid_rows = frame.loc[
                    valid,
                    ["origin_trade_date", "target_trade_date", "target_close", "cutoff_price"],
                ].reset_index(drop=True)
                for model, values in predicted.items():
                    for position, value in enumerate(values):
                        item = valid_rows.iloc[position]
                        rows.append(
                            {
                                "symbol": symbol,
                                "origin_trade_date": item["origin_trade_date"],
                                "target_trade_date": item["target_trade_date"],
                                "fold_id": fold["fold_id"],
                                "target": target_name,
                                "model": model,
                                "actual_close": float(item["target_close"]),
                                "cutoff_price": float(item["cutoff_price"]),
                                "predicted_close": float(value),
                            }
                        )
    predictions = pd.DataFrame(rows)
    m0_dir.mkdir(parents=True)
    pq.write_table(
        pa.Table.from_pandas(predictions, preserve_index=False),
        m0_dir / "predictions.parquet",
    )
    metrics = _score(predictions, config["data"]["symbols"])
    decisions = select_targets(metrics, config)
    target_manifest = {
        "manifest_id": "task3-v5.3-target",
        "status": "AWAITING_OWNER_FREEZE",
        "protocol_revision": config["protocol_revision"],
        "run_id": run_id,
        "scoring_manifest_sha256": _sha256(md_dir / "scoring_manifest_v53.json"),
        "target_formulas": {
            "T0_RAW_CLOSE": {"target": "C_n(t)", "inverse": "p = y_hat"},
            "T1_GAP": {"target": "C_n(t) - L_t", "inverse": "p = L_t + y_hat"},
            "T2_SIMPLE_RETURN": {
                "target": "C_n(t) / L_t - 1",
                "inverse": "p = L_t * (1 + y_hat)",
            },
            "T3_LOG_RETURN": {
                "target": "log(C_n(t) / L_t)",
                "inverse": "p = L_t * exp(y_hat)",
            },
        },
        "decisions": decisions,
        "owner_acceptance": None,
    }
    verification = {
        "status": "PASS",
        "md_gate_status": dq_report["gate_status"],
        "comparison_population": {
            "rows_per_symbol_target_model": sum(
                fold["validation_sessions"] for fold in folds
            ),
            "expected_cells": len(config["data"]["symbols"]) * len(TARGETS) * len(MODELS),
            "actual_cells": int(
                predictions.groupby(["symbol", "target", "model"]).ngroups
            ),
            "pair_digest": scoring_manifest["origin_target_pair_sha256"],
        },
        "finite_predictions": bool(np.isfinite(predictions["predicted_close"]).all()),
        "final_test_access": {
            "sealed_paths_loaded": scoring_manifest["sealed_paths_loaded"],
            "status": "SEALED_NOT_LOADED",
        },
    }
    _json_dump(m0_dir / "metrics.json", metrics)
    _json_dump(m0_dir / "target_recommendations.json", decisions)
    _json_dump(m0_dir / "verification.json", verification)
    _json_dump(m0_dir / "target_manifest_v53.json", target_manifest)

    run_manifest = {
        "status": "AWAITING_OWNER_FREEZE",
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "protocol_revision": config["protocol_revision"],
        "config": str(config_path),
        "config_sha256": _sha256(config_path),
        "development_only": True,
        "final_test_status": "SEALED_NOT_LOADED",
        "test_exposure": config["test_exposure"],
        "scoring_sessions": len(scoring_dates),
        "origin_target_pair_sha256": scoring_manifest["origin_target_pair_sha256"],
        "folds": [
            {
                key: fold[key]
                for key in (
                    "fold_id",
                    "validation_boundary",
                    "train_sessions",
                    "purged_sessions",
                    "validation_sessions",
                )
            }
            for fold in folds
        ],
        "recommendations": {
            symbol: payload["recommended_target"] for symbol, payload in decisions.items()
        },
        "working_target_proposal": config["targets"]["working_proposal"],
        "code_digests": code_digests,
        "outputs": {
            "md": str(md_dir),
            "m0": str(m0_dir),
        },
    }
    _json_dump(artifact_root / "run_manifest.json", run_manifest)

    if publish_registries:
        _publish_json(Path(config["registries"]["scoring_manifest"]), scoring_manifest)
        _publish_json(Path(config["folds"]["manifest_path"]), fold_manifest)
        _publish_json(Path(config["targets"]["manifest_path"]), target_manifest)
    return run_manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--publish-registries", action="store_true")
    args = parser.parse_args()
    result = run(
        args.config, run_id=args.run_id, publish_registries=args.publish_registries
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
