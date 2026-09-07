"""The M4 run: one procedure, evaluated the way a spec would be.

For every fit block the selector competes the sixteen candidates on an inner CV
cut from that block's training pool, then refits the winner on the whole pool
and predicts the block. Every candidate is also refitted and scored on its own,
so the per-spec table and the procedure share one population (L-D08).
"""

from __future__ import annotations

import json
import platform
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from ..m2 import gates
from ..m2.dataset import Dataset, build_dataset
from ..m2.evaluate import metrics, round_half_even
from ..m2.run import code_digest, run_id
from ..m2.splits import FitBlock, fit_blocks, training_rows, validation_rows
from ..snapshot.spec import sha256_file
from . import models, select, stats
from .config import M4Config

PROCEDURE = "PROCEDURE"


def _say(message: str) -> None:
    """One line to the terminal, flushed.

    A run of this length that prints nothing is a run nobody can tell apart
    from a hung one, and stage 1 is hours long.
    """
    print(message, flush=True)


def _hms(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    return f"{seconds // 3600}h{(seconds % 3600) // 60:02d}m"


@dataclass
class Pred:
    symbol: str
    day: date
    fold: str
    block_id: str
    spec: str
    price_true: float
    price_hat: float
    y_true: float
    gap_hat: float
    rounding: str
    error_2dp: float


def rehearsal_blocks(cfg: M4Config, calendar: Sequence[date]) -> list[FitBlock]:
    """Pseudo-blocks carved from the tail of the readable prefix.

    The real folds live in m2_frozen_values.json D03 and are not touched. These
    exist only so the machinery can be exercised on days that are already spent.
    """
    ordered = list(calendar)
    length = cfg.block_length
    span = cfg.rehearsal_blocks * length
    if len(ordered) <= span:
        return []
    tail = ordered[-span:]
    blocks = []
    for index in range(cfg.rehearsal_blocks):
        chunk = tail[index * length:(index + 1) * length]
        first = ordered.index(chunk[0])
        label_index = first - 1 - cfg.label_lag
        blocks.append(FitBlock(fold="R1", index=index + 1, days=tuple(chunk),
                               train_label_end=ordered[label_index] if label_index >= 0 else None))
    return blocks


def _context(cfg: M4Config, symbol: str, names: Sequence[str],
             catalog: select.Catalog) -> dict[str, Any]:
    lattice = cfg.hypotheses["candidates"]["V14"]
    context: dict[str, Any] = {
        "lattice_step": float(lattice["lattice_step_thb"]),
        "K": int(lattice["K"][symbol]),
        "min_non_zero_rows": int(cfg.mirrors["v13_min_non_zero_rows"]),
        "calibration_method": "isotonic",
        "calibration_splits": 3,
    }
    context["magnitude"] = lambda rows: models.fit(
        context["magnitude_spec"][0], context["magnitude_spec"][1], names, rows, context)
    context["magnitude_spec"] = ("RIDGE", cfg.spec_params["RIDGE"])
    return context


def _score_entry(entry: select.Entry, segments, names, catalog, context, tick):
    return select.score(entry, segments, names, catalog, context, tick)


def run_block(cfg: M4Config, symbol: str, block: FitBlock, rows: Sequence,
              catalog: select.Catalog, tick: float) -> dict[str, Any]:
    """The whole procedure for one fit block: inner CV, winner, outer predictions."""
    pool = training_rows(rows, block)
    validation = [row for row in validation_rows(rows, block) if row.scorable]
    gates.assert_block_split(block, pool, validation)
    if not validation:
        return {}

    inner = cfg.inner
    segments = select.inner_segments(pool, int(inner["segments"]),
                                     int(inner["segment_length_trading_days"]))
    names_fs1 = catalog.of_set("FS1")
    context = _context(cfg, symbol, names_fs1, catalog)
    margin = cfg.acceptance_margin
    limit = select.cap(min(len(train) for train, _ in segments)) if segments else 0

    trail: list[select.Scored] = []
    if not segments:  # the pool cannot carry an inner CV; R1' says B1_DRIFT
        return _fallback_block(cfg, symbol, block, pool, validation, names_fs1, tick,
                               "POOL_TOO_SHORT_FOR_INNER_CV")

    # ---- phase A pass 1
    pass1_sets = ["FS1", "FSQ", "FS2", "FS3", "FS4", "FS5", "FS6", "FS7", "FS8", "FS9"]
    for entry in select.phase_a_entries(pass1_sets, cfg.spec_params):
        trail.append(_score_entry(entry, segments, catalog.of_set(entry.feature_set),
                                  catalog, context, tick))

    # ---- phase A pass 2: FS10 is built from what pass 1 just said
    fs10 = select.fs10_members(trail, catalog, float(cfg.mirrors["fs10_membership_margin_thb"]),
                               limit)
    for entry in select.phase_a_entries(["FS10"], cfg.spec_params):
        trail.append(_score_entry(entry, segments, fs10, catalog, context, tick))

    best_set = min(trail, key=lambda item: item.key())
    s_b = fs10 if best_set.entry.feature_set == "FS10" else catalog.of_set(best_set.entry.feature_set)

    # ---- baselines, for R1' and for the per-spec table
    for spec in select.BASELINES:
        trail.append(_score_entry(select.Entry(spec, spec, spec, "FS1", cfg.spec_params.get(spec, {})),
                                  segments, names_fs1, catalog, context, tick))
    b1 = next(item for item in trail if item.entry.candidate == "B1_DRIFT")

    # ---- phase B
    chosen: dict[str, select.Scored] = {}
    for candidate in select.PHASE_B_ORDER:
        for label, names in (("S_b", s_b), ("FS1", names_fs1)):
            scored = _phase_b(cfg, candidate, label, names, segments, catalog, context,
                              tick, chosen, trail)
            if scored is not None:
                trail.append(scored)
                if candidate not in chosen or scored.key() < chosen[candidate].key():
                    chosen[candidate] = scored

    # ---- phase C
    winner = min(trail, key=lambda item: item.key())
    accepted = winner.rmse <= b1.rmse - margin
    if not accepted:
        winner = b1

    return {
        "block": block, "pool": pool, "validation": validation, "trail": trail,
        "winner": winner, "accepted": accepted, "b1_inner": b1.rmse,
        "s_b": list(s_b), "fs10": list(fs10), "context": context,
        "names_fs1": list(names_fs1), "cap": limit,
    }


def _phase_b(cfg, candidate, label, names, segments, catalog, context, tick, chosen, trail):
    registry = cfg.d3
    if candidate == "V16":
        pool = sorted((item for item in trail
                       if item.entry.candidate not in select.BASELINES + ("V16",)),
                      key=lambda item: item.key())[:3]
        if len(pool) < 1 or label != "S_b":
            return None
        rows = [row for _, held in segments for row in held]
        return select.ensemble(pool, rows, tick)

    spec = registry[candidate]
    patch: dict[str, Any] = {}
    if candidate == "V13":
        context["magnitude_spec"] = select.select_magnitude(
            select.magnitude_pool(chosen, cfg.spec_params), segments, names, catalog,
            context, tick)
        patch = {"magnitude_spec": context["magnitude_spec"]}
        configs = models.grid_configs(spec["classifier"])
    elif candidate == "V14":
        configs = [spec["fixed"]]
    elif candidate == "V15":
        configs = [spec]
    else:
        configs = models.grid_configs(spec)

    patch = patch if candidate == "V13" else {}
    scored = []
    for index, params in enumerate(configs):
        item = _score_entry(select.Entry(f"{candidate}/{label}/{index}", candidate, candidate,
                                         label, params), segments, names, catalog, context, tick)
        item.context_patch = dict(patch)
        scored.append(item)
    return min(scored, key=lambda item: item.key())


def _fallback_block(cfg, symbol, block, pool, validation, names, tick, reason):
    entry = select.Entry("B1_DRIFT", "B1_DRIFT", "B1_DRIFT", "FS1", cfg.spec_params.get("B1_DRIFT", {}))
    scored = select.Scored(entry, float("nan"), float("nan"), "none", {}, np.zeros(0), len(names), 0.0,
                           [reason])
    return {"block": block, "pool": pool, "validation": validation, "trail": [scored],
            "winner": scored, "accepted": False, "b1_inner": None, "s_b": list(names),
            "fs10": [], "context": {}, "names_fs1": list(names), "cap": 0}


# ------------------------------------------------------------ outer refit

def _sidecar(spec: str, symbol: str, block: FitBlock, pool: Sequence) -> dict[str, Any]:
    return {"spec": spec, "symbol": symbol, "block_id": block.block_id,
            "fit_rows": len(pool),
            "fit_as_of": block.train_label_end.isoformat() if block.train_label_end else None,
            "first_fit_day": pool[0].day.isoformat() if pool else None,
            "last_fit_day": pool[-1].day.isoformat() if pool else None}


def _predict(cfg: M4Config, symbol: str, result: dict[str, Any], scored: select.Scored,
             catalog: select.Catalog, tick: float, label: str,
             by_id: dict[str, select.Scored]) -> tuple[list[Pred], dict[str, Any]]:
    block, pool, validation = result["block"], result["pool"], result["validation"]
    context = dict(result["context"])
    context.update(scored.context_patch)
    marks = list(scored.fallbacks)

    if scored.entry.candidate == "V16":
        members = [by_id[name] for name in scored.entry.params["members"] if name in by_id]
        stack = []
        for member in members:
            fitted, extra = select.fit_one(member.entry, member.names or result["names_fs1"],
                                           pool, catalog, dict(context, **member.context_patch))
            marks.extend(extra)
            stack.append(np.asarray(fitted.predict(validation), dtype=float))
        gap = np.mean(stack, axis=0)
        info = {"members": [member.entry.entry_id for member in members]}
    else:
        names = scored.names or result["names_fs1"]
        fitted, extra = select.fit_one(scored.entry, names, pool, catalog, context)
        marks.extend(extra)
        gates.assert_fit_scope(_sidecar(label, symbol, block, pool), pool)
        gap = np.asarray(fitted.predict(validation), dtype=float)
        info = {k: v for k, v in fitted.sidecar.items() if k != "coefficients"}

    step = tick if scored.rounding == "tick" else None
    price_hat = select.prices(validation, gap, step)
    preds = [Pred(symbol, row.day, block.fold, block.block_id, label,
                  float(row.label_gold), float(price), float(row.y), float(value),
                  scored.rounding, float(price) - float(row.label_gold))
             for row, price, value in zip(validation, price_hat, gap)]
    fit = {"spec": label, "symbol": symbol, "block_id": block.block_id, "fold": block.fold,
           "fit_rows": len(pool), "entry_id": scored.entry.entry_id,
           "feature_set": scored.entry.feature_set, "n_features": scored.n_features,
           "rounding": scored.rounding, "inner_rmse": scored.rmse,
           "fallbacks": ",".join(sorted(set(marks))),
           "fit_as_of": block.train_label_end.isoformat() if block.train_label_end else None,
           "info": json.dumps(info, default=str)[:2000]}
    return preds, fit


def outer(cfg: M4Config, symbol: str, result: dict[str, Any], catalog: select.Catalog,
          tick: float) -> tuple[list[Pred], list[dict[str, Any]]]:
    """Every candidate and the procedure, refitted on the whole pool (L-D08)."""
    by_id = {item.entry.entry_id: item for item in result["trail"]}
    best: dict[str, select.Scored] = {}
    for item in result["trail"]:
        name = item.entry.candidate
        if name == "MAGNITUDE":
            continue
        if name not in best or item.key() < best[name].key():
            best[name] = item

    preds: list[Pred] = []
    fits: list[dict[str, Any]] = []
    for name, scored in sorted(best.items()):
        got, fit = _predict(cfg, symbol, result, scored, catalog, tick, name, by_id)
        preds.extend(got)
        fits.append(fit)
    got, fit = _predict(cfg, symbol, result, result["winner"], catalog, tick, PROCEDURE, by_id)
    fit["accepted_over_b1"] = result["accepted"]
    fit["b1_inner_rmse"] = result["b1_inner"]
    preds.extend(got)
    fits.append(fit)
    return preds, fits


# ------------------------------------------------------------------ the run

def run(cfg: M4Config, dataset: Dataset | None = None,
        resume: Path | None = None) -> dict[str, Any]:
    dataset = dataset or build_dataset(cfg.base)
    started = datetime.now(timezone.utc)
    target = Path(resume) if resume else cfg.output_root / f"{run_id(started)}-{code_digest()[:6]}"
    (target / "partial").mkdir(parents=True, exist_ok=True)

    key_path = target / "partial" / "run_key.json"
    key = _run_key(cfg)
    if resume:
        if not key_path.exists():
            raise gates.GateFailure("resume", "that run directory has no key to resume against",
                                    target=str(target))
        previous = json.loads(key_path.read_text(encoding="utf-8"))
        drifted = {name: (previous.get(name), key[name])
                   for name in key if previous.get(name) != key[name]}
        if drifted:
            raise gates.GateFailure(
                "resume", "the config, the registry or the code changed since that attempt; "
                          "resuming would mix two different runs", **{k: str(v) for k, v in drifted.items()})
    else:
        key_path.write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")

    statistics = cfg.hypotheses["statistics"]
    tick = float(cfg.hypotheses["candidates"]["V14"]["lattice_step_thb"])
    report: dict[str, Any] = {
        "run_id": target.name,
        "started_at": started.isoformat(),
        "milestone": "M4",
        "kind": "rehearsal" if cfg.is_rehearsal else "scoring",
        "evidential": not cfg.is_rehearsal,
        "protocol_revision": cfg.protocol_revision,
        "scope": cfg.scope,
        "registry_status": cfg.specs["status"],
        "digests": {"config": cfg.config_sha256,
                    "m4_specs": cfg.specs_sha256,
                    "frozen_values": sha256_file(cfg.frozen_path),
                    "snapshot_ready": sha256_file(cfg.snapshot / "READY.json"),
                    "code": code_digest()},
        "environment": {"python": platform.python_version(), "numpy": np.__version__,
                        "platform": platform.platform()},
        "tick_thb": tick,
        "gates": [], "symbols": {}, "blocks": {},
    }
    if cfg.is_rehearsal:
        report["note"] = ("Rehearsal on the training prefix. It proves the machinery and the "
                          "artifact shapes; its numbers are evidence for nothing and no "
                          "hypothesis may cite them.")

    rows_all = list(dataset.rows.values())
    report["gates"].append(gates.assert_feature_edge(rows_all, cfg.cutoff_minute))
    report["gates"].append(gates.assert_target_isolated(rows_all))

    finished, done_preds, done_fits, done_trail = (
        load_partial(target) if resume else ({}, [], [], []))
    all_preds: list[Pred] = [Pred(**{**record, "day": date.fromisoformat(record["day"])})
                             for record in done_preds]
    all_fits: list[dict[str, Any]] = list(done_fits)
    all_trail: list[dict[str, Any]] = list(done_trail)
    for (symbol, block_id), record in finished.items():
        report["blocks"][f"{symbol}/{block_id}"] = record["report"]

    plan = []
    for symbol in cfg.label_symbols:
        rows = dataset.symbol_rows(symbol)
        calendar = [row.day for row in rows]
        blocks = (rehearsal_blocks(cfg, calendar) if cfg.is_rehearsal
                  else fit_blocks(cfg.base, calendar))
        plan.append((symbol, rows, blocks))
    total = sum(len(blocks) for _, _, blocks in plan)
    done = 0
    wall = datetime.now(timezone.utc)
    _say(f"M4 {report['kind']} · {target.name} · {total} blocks · "
         f"{', '.join(symbol for symbol, _, _ in plan)} → {target}"
         f"{f' · resuming, {len(finished)} already done' if resume else ''}")

    partial = target / "partial"
    for symbol, rows, blocks in plan:
        catalog = select.Catalog(dataset, symbol)
        predictions: dict[str, list[Pred]] = {}
        for item in all_preds:
            if item.symbol == symbol:
                predictions.setdefault(item.spec, []).append(item)
        for block in blocks:
            if (symbol, block.block_id) in finished:
                done += 1
                _say(f"  [{done:2d}/{total}] {done / total:4.0%} · {symbol} {block.block_id}"
                     f" · already done, resumed from disk")
                continue
            clock = datetime.now(timezone.utc)
            result = run_block(cfg, symbol, block, rows, catalog, tick)
            if not result:
                done += 1
                _say(f"  [{done:2d}/{total}] {done / total:4.0%} · {symbol} {block.block_id}"
                     f" · no scorable day, skipped")
                continue
            preds, fits = outer(cfg, symbol, result, catalog, tick)
            all_preds.extend(preds)
            all_fits.extend(fits)
            for item in result["trail"]:
                all_trail.append({
                    "symbol": symbol, "block_id": block.block_id,
                    "entry_id": item.entry.entry_id, "candidate": item.entry.candidate,
                    "spec": item.entry.spec, "feature_set": item.entry.feature_set,
                    "n_features": item.n_features, "rmse": item.rmse, "mae": item.mae,
                    "rounding": item.rounding,
                    "rmse_none": item.by_variant.get("none"),
                    "rmse_tick": item.by_variant.get("tick"),
                    "fallbacks": ",".join(item.fallbacks),
                    "selected": item.entry.entry_id == result["winner"].entry.entry_id,
                })
            summary = {
                "pool_rows": len(result["pool"]), "validation_days": len(result["validation"]),
                "cap": result["cap"], "winner": result["winner"].entry.entry_id,
                "accepted_over_b1": result["accepted"],
                "s_b_size": len(result["s_b"]), "fs10_size": len(result["fs10"]),
                "entries_scored": len(result["trail"]),
            }
            report["blocks"][f"{symbol}/{block.block_id}"] = summary
            for pred in preds:
                predictions.setdefault(pred.spec, []).append(pred)

            done += 1
            now = datetime.now(timezone.utc)
            took = (now - clock).total_seconds()
            spent = (now - wall).total_seconds()
            eta = spent / done * (total - done)          # mean of the blocks so far
            marks = {mark for fit in fits for mark in fit["fallbacks"].split(",") if mark}
            _say(f"  [{done:2d}/{total}] {done / total:4.0%} · {symbol} {block.block_id}"
                 f" · pool {len(result['pool'])} · cap {result['cap']}"
                 f" · winner {result['winner'].entry.entry_id}"
                 f"{'' if result['accepted'] else ' (R1 failed → B1_DRIFT)'}"
                 f"{' · ' + ','.join(sorted(marks)) if marks else ''}"
                 f" · {_hms(took)} · elapsed {_hms(spent)}"
                 f"{' · eta ~' + _hms(eta) if done < total else ''}")
            # written per block, so a run that dies partway still leaves evidence
            _append(partial / "predictions.jsonl", [vars(item) for item in preds])
            _append(partial / "fits.jsonl", fits)
            _append(partial / "inner_cv.jsonl", all_trail[-len(result["trail"]):])
            # appended last: a block counts as finished only once its records are down
            _append(partial / "blocks.jsonl", [{"symbol": symbol, "block_id": block.block_id,
                                                "report": summary}])
        if predictions:
            report["gates"].append(gates.assert_population(predictions))
            report["symbols"][symbol] = _score(predictions, statistics, tick)

    _say(f"scoring {len(all_preds)} predictions and writing artifacts")
    _write(target / "predictions.parquet", [vars(item) for item in all_preds])
    _write(target / "fits.parquet", all_fits)
    _write(target / "inner_cv.parquet", all_trail)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (target / "run_report.json").write_text(
        json.dumps(report, indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    _say(f"done in {_hms((datetime.now(timezone.utc) - wall).total_seconds())} · {target}")
    return report


def _score(predictions: dict[str, list[Pred]], statistics: dict[str, Any],
           tick: float) -> dict[str, Any]:
    base = {item.day: item.error_2dp for item in predictions["B1_DRIFT"]}
    out: dict[str, Any] = {"population": len(base), "specs": {}}
    p_values: dict[str, float] = {}
    for spec, items in sorted(predictions.items()):
        errors = [item.error_2dp for item in items]
        entry: dict[str, Any] = {"pooled": metrics(errors)}
        difference = stats.loss_differential(errors, [base[item.day] for item in items])
        entry["vs_B1_DRIFT"] = stats.moving_block_bootstrap(
            difference, int(statistics["block_length_trading_days"]),
            int(statistics["replicates"]), int(statistics["seed"]))
        if spec not in ("B1_DRIFT", PROCEDURE):
            p_values[spec] = entry["vs_B1_DRIFT"]["p_value"]
        out["specs"][spec] = entry
    out["benjamini_hochberg"] = stats.benjamini_hochberg(
        p_values, float(statistics["champion_gate"]["q"]))
    out["procedure_p_value_unadjusted"] = out["specs"].get(PROCEDURE, {}).get(
        "vs_B1_DRIFT", {}).get("p_value")
    out["procedure_not_in_family"] = (
        "the procedure is the deliverable and a single pre-declared comparison, "
        "not one of the sixteen (m4_specs.json D4)")
    return out


def load_partial(target: Path) -> tuple[dict[tuple[str, str], dict[str, Any]],
                                        list[dict[str, Any]], list[dict[str, Any]],
                                        list[dict[str, Any]]]:
    """What a previous attempt at this run directory finished.

    ``blocks.jsonl`` is appended last, so a block appears there only once its
    three record files are on disk. Records whose block never made it into that
    file are the torn tail of a killed process and are dropped.
    """
    partial = target / "partial"
    done: dict[tuple[str, str], dict[str, Any]] = {}
    marker = partial / "blocks.jsonl"
    if marker.exists():
        for line in marker.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                done[(record["symbol"], record["block_id"])] = record

    def kept(name: str) -> list[dict[str, Any]]:
        path = partial / name
        if not path.exists():
            return []
        return [record for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
                for record in [json.loads(line)]
                if (record["symbol"], record["block_id"]) in done]

    return done, kept("predictions.jsonl"), kept("fits.jsonl"), kept("inner_cv.jsonl")


def _run_key(cfg: M4Config) -> dict[str, Any]:
    """What must not have changed between the attempt and the resume."""
    return {"config": cfg.config_sha256, "m4_specs": cfg.specs_sha256,
            "code": code_digest(), "scope": cfg.scope,
            "symbols": list(cfg.label_symbols)}


def _append(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")


def _write(path: Path, records: list[dict[str, Any]]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    if not records:
        return
    keys = list(records[0])
    table = pa.table({key: [record.get(key) for record in records] for key in keys})
    pq.write_table(table, path)
