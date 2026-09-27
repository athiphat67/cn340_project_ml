"""The M2 reference run: dataset -> walk-forward -> predictions -> metrics.

One pass writes everything a rerun needs to reproduce it: the config and
registry digests, the code digest, the fit-block registry with its fit-as-of
dates, every OOF prediction, the gate results and the metric panel.
"""

from __future__ import annotations

import hashlib
import json
import platform
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ..snapshot.spec import sha256_file
from . import gates
from .config import TRAINING_PREFIX, M2Config
from .dataset import Dataset, build_dataset
from .gates import GateFailure
from .evaluate import Prediction, round_half_even, score_symbol
from .features import FEATURE_SETS
from .models import fit_spec
from .splits import fit_blocks, minimum_training_rows, training_rows, validation_rows


def run_id(now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    return stamp


def code_digest() -> str:
    """Digest of the M2 package plus the M1 modules it reads through."""
    here = Path(__file__).resolve().parent
    files = sorted(here.glob("*.py")) + sorted((here.parent / "audit").glob("*.py")) \
        + sorted((here.parent / "snapshot").glob("*.py"))
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode())
        digest.update(sha256_file(path).encode())
    return digest.hexdigest()


def feature_names(feature_set: str, symbol: str, dataset: Dataset) -> list[str]:
    """The set's members that exist for this symbol (F2 is KBANK only, FR-10)."""
    available = next((row.features for row in dataset.rows.values()
                      if row.symbol == symbol and row.scorable), {})
    return [name for name in FEATURE_SETS[feature_set] if name in available]


def run(cfg: M2Config, dataset: Dataset | None = None) -> dict[str, Any]:
    dataset = dataset or build_dataset(cfg)
    started = datetime.now(timezone.utc)
    identifier = run_id(started)
    target = cfg.output_root / f"{identifier}-{code_digest()[:6]}"
    target.mkdir(parents=True, exist_ok=True)

    if cfg.scope == TRAINING_PREFIX:
        raise GateFailure("scope", "the training-prefix scope scores nothing",
                          {"scope": cfg.scope, "use": "the `screen` command"})
    report: dict[str, Any] = {
        "run_id": target.name,
        "started_at": started.isoformat(),
        "protocol_revision": cfg.protocol_revision,
        "arm": cfg.arm,
        "label_source_training": cfg.label_source,
        "label_source_scoring": "gold",
        "scope": cfg.scope,
        "bounds": {"start": cfg.dev_start.isoformat(), "end": cfg.dev_end.isoformat()},
        "digests": {
            "config": cfg.config_sha256,
            "frozen_values": sha256_file(cfg.frozen_path),
            "m1_accepted_values": sha256_file(cfg.accepted.path),
            "snapshot_ready": sha256_file(cfg.snapshot / "READY.json"),
            "code": code_digest(),
        },
        "environment": {"python": platform.python_version(),
                        "numpy": np.__version__,
                        "platform": platform.platform()},
        "values_in_force": {
            "staleness_threshold_seconds": cfg.staleness_threshold_seconds,
            "label_lag_trading_days": cfg.label_lag,
            "coverage_rule": cfg.coverage_rule,
            "min_coverage_ratio": cfg.min_coverage_ratio,
            "min_coverage_by_window": cfg.coverage_thresholds,
            "warm_up_trading_days": cfg.warm_up_days,
            "fit_block_length_trading_days": cfg.block_length,
        },
        "dataset": dataset.build_report,
        "blocks": {}, "gates": [], "fits": 0, "metrics": {},
    }

    rows_all = list(dataset.rows.values())
    report["gates"].append(gates.assert_feature_edge(rows_all, cfg.cutoff_minute))
    report["gates"].append(gates.assert_target_isolated(rows_all))

    predictions: list[Prediction] = []
    fits: list[dict[str, Any]] = []
    for symbol in cfg.label_symbols:
        symbol_rows = dataset.symbol_rows(symbol)
        blocks = fit_blocks(cfg, dataset.calendar[symbol])
        report.setdefault("coverage", {})[symbol] = _coverage(cfg, symbol_rows)
        report["blocks"][symbol] = [
            {"block_id": block.block_id, "fold": block.fold,
             "start": block.start.isoformat(), "end": block.end.isoformat(),
             "days": len(block.days),
             "fit_as_of": block.train_label_end.isoformat() if block.train_label_end else None}
            for block in blocks
        ]
        for feature_set in cfg.feature_sets:
            names = feature_names(feature_set, symbol, dataset)
            for block in blocks:
                predictions.extend(
                    _run_block(cfg, symbol, feature_set, names, block, symbol_rows, report, fits))

    _write_predictions(target, predictions)
    _write_table(target / "fits.parquet", fits)
    for symbol in cfg.label_symbols:
        for feature_set in cfg.feature_sets:
            selected = [item for item in predictions
                        if item.symbol == symbol and item.feature_set == feature_set]
            if not selected:
                continue
            grouped: dict[str, list[Prediction]] = {}
            for item in selected:
                grouped.setdefault(item.spec, []).append(item)
            report["gates"].append(gates.assert_population(grouped))
            report["metrics"].setdefault(symbol, {})[feature_set] = score_symbol(
                grouped, cfg.evaluation, cfg.block_length)

    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report["status"] = "COMPLETE"
    (target / "run_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True, default=str),
        encoding="utf-8")
    return report


def _coverage(cfg: M2Config, symbol_rows: list) -> dict[str, Any]:
    """Coverage per fold and the days that left the population, with reasons.

    S25 item 3: a spec with lower coverage than another does not win, so the
    rate and the excluded dates have to be on the table next to the scores.
    """
    out: dict[str, Any] = {}
    for fold, start, end in cfg.folds.spans:
        in_fold = [row for row in symbol_rows if start <= row.day <= end]
        scored = [row for row in in_fold if row.scorable]
        out[fold] = {
            "calendar_days": len(in_fold),
            "scored": len(scored),
            "coverage_rate": (len(scored) / len(in_fold)) if in_fold else None,
            "excluded": [{"trade_date": row.day.isoformat(), "reason": row.status,
                          "disposition": row.disposition}
                         for row in in_fold if not row.scorable],
        }
    return out


def _run_block(cfg: M2Config, symbol: str, feature_set: str, names: list[str], block,
               symbol_rows: list, report: dict[str, Any],
               fits: list[dict[str, Any]]) -> list[Prediction]:
    training = training_rows(symbol_rows, block)
    validation = [row for row in validation_rows(symbol_rows, block) if row.scorable]
    gates.assert_block_split(block, training, validation)
    if not validation:
        return []
    minimum = minimum_training_rows(len(names))
    if len(training) < minimum:
        raise gates.GateFailure(
            "L-D03", "the training pool is below 12|F_s| and the drop order of FEATURES.md §10 "
                     "would have to be applied; that is a registered change, not a run-time fix",
            block=block.block_id, have=len(training), need=minimum)

    x_train = np.asarray([row.vector(names) for row in training], dtype=float)
    y_train = np.asarray([row.y_train for row in training], dtype=float)
    x_valid = np.asarray([row.vector(names) for row in validation], dtype=float)

    out: list[Prediction] = []
    for spec in cfg.specs:
        fitted = fit_spec(spec, cfg.spec_params.get(spec, {}), names, x_train, y_train)
        fitted.sidecar.update({
            "spec": spec, "feature_set": feature_set, "symbol": symbol,
            "block_id": block.block_id, "fit_rows": len(training),
            "fit_as_of": block.train_label_end.isoformat() if block.train_label_end else None,
            "first_fit_day": training[0].day.isoformat() if training else None,
            "last_fit_day": training[-1].day.isoformat() if training else None,
            "feature_order": names,
        })
        gates.assert_fit_scope(fitted.sidecar, training)
        report["fits"] += 1
        fits.append({
            "spec": spec, "symbol": symbol, "feature_set": feature_set,
            "block_id": block.block_id, "fold": block.fold,
            "fit_rows": len(training),
            "fit_as_of": fitted.sidecar["fit_as_of"],
            "first_fit_day": fitted.sidecar["first_fit_day"],
            "last_fit_day": fitted.sidecar["last_fit_day"],
            "predicted_days": len(validation),
            "feature_count": len(names),
            "feature_order_sha256": hashlib.sha256("|".join(names).encode()).hexdigest(),
            "sidecar": json.dumps({key: value for key, value in fitted.sidecar.items()
                                   if key != "feature_order"}, sort_keys=True),
        })
        gaps = np.asarray(fitted.predict(x_valid), dtype=float)
        spreads = (np.asarray(fitted.spread(x_valid), dtype=float)
                   if fitted.spread is not None else None)
        for index, row in enumerate(validation):
            raw = row.origin + float(gaps[index])
            out.append(Prediction(
                symbol=symbol, day=row.day, fold=cfg.folds.fold_of(row.day) or "",
                block_id=block.block_id, spec=spec, feature_set=feature_set,
                origin=row.origin, y_true=row.y, gap_hat=float(gaps[index]),
                price_hat_raw=raw, price_hat_2dp=round_half_even(raw),
                price_true=row.label_gold,
                seed_spread=(float(spreads[index]) if spreads is not None else None),
            ))
    return out


def _write_predictions(target: Path, predictions: list[Prediction]) -> None:
    if not predictions:
        return
    records = [asdict(item) for item in predictions]
    for record in records:
        record["day"] = record["day"].isoformat()
        record["error_2dp"] = record["price_hat_2dp"] - record["price_true"]
    _write_table(target / "predictions.parquet", records)


def _write_table(path: Path, records: list[dict[str, Any]]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    if records:
        pq.write_table(pa.Table.from_pylist(records), path)
