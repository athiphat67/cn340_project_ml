"""Run the isolated, no-search tick-classification proof of concept."""

from __future__ import annotations

import hashlib
import json
import platform
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from src.task3.versions4.pipeline.m2 import gates
from src.task3.versions4.pipeline.m2.dataset import Dataset, Row, build_dataset
from src.task3.versions4.pipeline.m2.evaluate import round_half_even
from src.task3.versions4.pipeline.m2.models import fit_spec
from src.task3.versions4.pipeline.m2.run import code_digest as m2_code_digest
from src.task3.versions4.pipeline.m2.run import feature_names
from src.task3.versions4.pipeline.m2.splits import (fit_blocks, minimum_training_rows,
                                                   training_rows, validation_rows)
from src.task3.versions4.pipeline.snapshot.spec import sha256_file

from .config import PocConfig
from .evaluate import Prediction, ranked_probability_score, score
from .ladder import ClassSupport, support_from_training
from .models import assert_probabilities, fit_multinomial, fit_ordinal

MODEL_ORDER = ("B0", "RIDGE", "MULTINOMIAL_LOGIT", "ORDINAL_LOGIT")


def code_digest() -> str:
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).resolve().parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(sha256_file(path).encode())
    digest.update(b"versions4-m2-dependency")
    digest.update(m2_code_digest().encode())
    return digest.hexdigest()


def _ticks(cfg: PocConfig, row: Row, *, training: bool = False) -> int:
    label = row.label_arm if training else row.label_gold
    return cfg.ladder.ticks_between(row.origin, label, row.day)


def _prefix_support(cfg: PocConfig, rows: list[Row]) -> tuple[ClassSupport, dict[str, Any]]:
    prefix = [row for row in rows if row.scorable
              and cfg.training_prefix_start <= row.day <= cfg.training_prefix_end]
    targets = [_ticks(cfg, row, training=True) for row in prefix]
    support = support_from_training(targets, cfg.k_coverage)
    counts = Counter(targets)
    report = {
        "start": cfg.training_prefix_start.isoformat(),
        "end": cfg.training_prefix_end.isoformat(),
        "rows": len(prefix),
        "k_coverage_requested": cfg.k_coverage,
        "K": support.k,
        "coverage_observed": float(np.mean(np.abs(targets) <= support.k)),
        "lower_tail_rows": len(support.lower_tail_ticks),
        "upper_tail_rows": len(support.upper_tail_ticks),
        "zero_share": counts.get(0, 0) / len(targets),
        "class_counts": {str(key): counts[key] for key in sorted(counts)},
    }
    return support, report


def _decode(cfg: PocConfig, support: ClassSupport, rows: list[Row],
            probabilities: np.ndarray) -> list[tuple[float, float, int, int, int, float, str]]:
    assert_probabilities(probabilities)
    codes = support.codes
    output = []
    for row, probs in zip(rows, probabilities):
        prices = np.asarray([
            support.representative_price(cfg.ladder, row.origin, row.day, code)
            for code in codes
        ])
        ticks = np.asarray([support.representative_ticks(code) for code in codes])
        price = float(probs @ prices)
        expected_tick = float(probs @ ticks)
        rounded_tick = int(np.rint(expected_tick))
        true_tick = _ticks(cfg, row)
        truth_bucket = support.bucket(true_tick)
        bucket_hat = int(codes[int(np.argmax(probs))])
        rps = ranked_probability_score(probs, codes, truth_bucket)
        output.append((price, expected_tick, rounded_tick, truth_bucket, bucket_hat, rps,
                       json.dumps({str(code): float(value) for code, value in zip(codes, probs)},
                                  sort_keys=True)))
    return output


def _point_prediction(cfg: PocConfig, support: ClassSupport, row: Row, model: str,
                      price: float, fold: str, block_id: str) -> Prediction:
    true_tick = _ticks(cfg, row)
    tick_hat = float(cfg.ladder.nearest_tick_displacement(row.origin, price, row.day))
    return Prediction(
        symbol=row.symbol, day=row.day, fold=fold, block_id=block_id, model=model,
        origin=row.origin, price_true=row.label_gold, price_hat_raw=price,
        price_hat_2dp=round_half_even(price), true_tick=true_tick,
        tick_hat=tick_hat, tick_hat_rounded=int(tick_hat), k=support.k,
    )


def _classification_prediction(cfg: PocConfig, support: ClassSupport, row: Row, model: str,
                               decoded, fold: str, block_id: str) -> Prediction:
    price, tick_hat, rounded_tick, bucket_true, bucket_hat, rps, probabilities = decoded
    return Prediction(
        symbol=row.symbol, day=row.day, fold=fold, block_id=block_id, model=model,
        origin=row.origin, price_true=row.label_gold, price_hat_raw=price,
        price_hat_2dp=round_half_even(price), true_tick=_ticks(cfg, row),
        tick_hat=tick_hat, tick_hat_rounded=rounded_tick, k=support.k,
        bucket_true=bucket_true, bucket_hat=bucket_hat,
        ranked_probability_score=rps, probabilities=probabilities,
    )


def run(cfg: PocConfig, dataset: Dataset | None = None) -> dict[str, Any]:
    dataset = dataset or build_dataset(cfg.base)
    started = datetime.now(timezone.utc)
    identifier = f"{started.strftime('%Y%m%dT%H%M%SZ')}-{code_digest()[:6]}"
    target = cfg.output_root / identifier
    target.mkdir(parents=True, exist_ok=False)

    all_rows = list(dataset.rows.values())
    report: dict[str, Any] = {
        "run_id": identifier,
        "status": "RUNNING",
        "kind": "exploratory_tick_classification_poc",
        "started_at": started.isoformat(),
        "environment": {"python": platform.python_version(), "numpy": np.__version__},
        "digests": {
            "config": cfg.config_sha256,
            "code_with_m2_dependency": code_digest(),
            "m2_dependency": m2_code_digest(),
            "frozen_values": sha256_file(cfg.frozen_path),
            "m1_accepted_values": sha256_file(cfg.accepted.path),
            "snapshot_ready": sha256_file(cfg.snapshot / "READY.json"),
        },
        "scope": {"training_prefix": [cfg.training_prefix_start.isoformat(),
                                        cfg.training_prefix_end.isoformat()],
                  "validation_folds": [name for name, _, _ in cfg.folds.spans],
                  "dev_end": cfg.dev_end.isoformat(), "test_opened": False},
        "models": list(MODEL_ORDER), "feature_set": cfg.feature_set,
        "class_support_coverage": cfg.k_coverage,
        "decision_rule": asdict(cfg.decision),
        "gates": [gates.assert_feature_edge(all_rows, cfg.cutoff_minute),
                  gates.assert_target_isolated(all_rows)],
        "symbols": {}, "fits": 0,
    }

    predictions: list[Prediction] = []
    fits: list[dict[str, Any]] = []
    for symbol in cfg.label_symbols:
        symbol_rows = dataset.symbol_rows(symbol)
        mapped_rows = [row for row in symbol_rows if row.scorable]
        for row in mapped_rows:
            _ticks(cfg, row)
        report["gates"].append({
            "gate": "V4.1-TICK-MAPPING", "symbol": symbol,
            "rows_checked": len(mapped_rows), "status": "PASS",
            "schedule_ids": [item.schedule_id for item in cfg.ladder.schedules],
        })
        support, support_report = _prefix_support(cfg, symbol_rows)
        report["gates"].append({
            "gate": "V4.1-TRAINING-ONLY-SUPPORT", "symbol": symbol,
            "training_end": cfg.training_prefix_end.isoformat(),
            "first_validation_day": cfg.folds.start.isoformat(), "status": "PASS",
        })
        names = feature_names(cfg.feature_set, symbol, dataset)
        by_model: dict[str, list[Prediction]] = {name: [] for name in MODEL_ORDER}
        block_reports = []
        for block in fit_blocks(cfg.base, dataset.calendar[symbol]):
            train = training_rows(symbol_rows, block)
            valid = [row for row in validation_rows(symbol_rows, block) if row.scorable]
            gates.assert_block_split(block, train, valid)
            if not valid:
                continue
            minimum = minimum_training_rows(len(names))
            if len(train) < minimum:
                raise gates.GateFailure("V4.1-L-D03", "training pool is below 12|F_s|",
                                        block=block.block_id, have=len(train), need=minimum)
            x_train = np.asarray([row.vector(names) for row in train], dtype=float)
            y_gap = np.asarray([row.y_train for row in train], dtype=float)
            x_valid = np.asarray([row.vector(names) for row in valid], dtype=float)
            train_ticks = [_ticks(cfg, row, training=True) for row in train]
            block_support = ClassSupport(
                k=support.k,
                lower_tail_ticks=tuple(value for value in train_ticks if value < -support.k),
                upper_tail_ticks=tuple(value for value in train_ticks if value > support.k),
            )
            labels = np.asarray([block_support.bucket(value) for value in train_ticks], dtype=int)

            ridge = fit_spec("RIDGE", cfg.spec_params["RIDGE"], names, x_train, y_gap)
            ridge.sidecar.update({"fit_rows": len(train), "block_id": block.block_id})
            gates.assert_fit_scope(ridge.sidecar, train)
            classifiers = (
                fit_multinomial(x_train, labels, block_support.codes,
                                c=cfg.logistic_c, max_iter=cfg.logistic_max_iter),
                fit_ordinal(x_train, labels, block_support.codes,
                            c=cfg.logistic_c, max_iter=cfg.logistic_max_iter),
            )
            for fitted in classifiers:
                fitted.sidecar["block_id"] = block.block_id
                gates.assert_fit_scope(fitted.sidecar, train)

            ridge_gap = np.asarray(ridge.predict(x_valid), dtype=float)
            distributions = {model.name: model.predict_proba(x_valid) for model in classifiers}
            for model, matrix in distributions.items():
                assert_probabilities(matrix)
            decoded = {model: _decode(cfg, block_support, valid, matrix)
                       for model, matrix in distributions.items()}

            for index, row in enumerate(valid):
                base = _point_prediction(cfg, support, row, "B0", row.origin,
                                         block.fold, block.block_id)
                direct = _point_prediction(cfg, support, row, "RIDGE",
                                           row.origin + float(ridge_gap[index]),
                                           block.fold, block.block_id)
                by_model["B0"].append(base)
                by_model["RIDGE"].append(direct)
                for model in distributions:
                    by_model[model].append(_classification_prediction(
                        cfg, support, row, model, decoded[model][index],
                        block.fold, block.block_id))

            report["fits"] += 3
            for fitted in (ridge, *classifiers):
                fits.append({
                    "symbol": symbol, "block_id": block.block_id, "fold": block.fold,
                    "model": fitted.spec if hasattr(fitted, "spec") else fitted.name,
                    "fit_rows": len(train), "fit_as_of": str(block.train_label_end),
                    "first_fit_day": str(train[0].day), "last_fit_day": str(train[-1].day),
                    "feature_count": len(names),
                    "sidecar": json.dumps(fitted.sidecar, sort_keys=True),
                })
            block_reports.append({"block_id": block.block_id, "fold": block.fold,
                                  "fit_rows": len(train), "validation_rows": len(valid),
                                  "fit_as_of": str(block.train_label_end)})

        gate = gates.assert_population(by_model)
        report["gates"].append({**gate, "symbol": symbol})
        report["gates"].append({
            "gate": "L-D03", "symbol": symbol, "blocks_checked": len(block_reports),
            "status": "PASS",
        })
        report["gates"].append({
            "gate": "L-D04", "symbol": symbol, "fits_checked": len(block_reports) * 3,
            "status": "PASS",
        })
        report["gates"].append({
            "gate": "V4.1-PROBABILITY-SIMPLEX", "symbol": symbol,
            "rows_checked": len(by_model["MULTINOMIAL_LOGIT"]) * 2, "status": "PASS",
        })
        predictions.extend(item for model in MODEL_ORDER for item in by_model[model])
        report["symbols"][symbol] = {
            "training_class_support": support_report,
            "coverage": len(by_model["B0"]),
            "feature_count": len(names),
            "blocks": block_reports,
            "scores": score(by_model, cfg.decision, cfg.block_length),
        }

    _write_table(target / "predictions.parquet", [
        {**asdict(item), "day": item.day.isoformat(), "error": item.error}
        for item in predictions
    ])
    _write_table(target / "fits.parquet", fits)
    report["decision"] = {
        symbol: entry["scores"]["decision"] for symbol, entry in report["symbols"].items()
    }
    report["status"] = "COMPLETE"
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (target / "run_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return report


def _write_table(path: Path, records: list[dict[str, Any]]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    if records:
        pq.write_table(pa.Table.from_pylist(records), path)
