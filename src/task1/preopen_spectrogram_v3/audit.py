"""Deferred paired comparisons and independent metric/chronology checks."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.features import window_positions
from ..preopen_cnn.model import early_stop_split
from ..preopen_spectrogram_v2.features import InputTransform
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .training import predict_probability


def intraday_inventory(config):
    """File/provenance inventory only; no price rows or external downloads.

    A manifest's existence is not timestamp or data-quality proof. Do not turn
    metadata-only reconnaissance into authorization to use intraday features.
    """
    from .experiment import ROOT
    items = []
    for item in config.get("context_evidence", []):
        path = ROOT/item["manifest"]
        items.append({"name": item["name"], "manifest": item["manifest"], "exists": path.is_file(),
                      "sha256": sha256(path) if path.is_file() else None,
                      "publication_time_verified": item["publication_time_verified"],
                      "admitted_to_training": False})
    return {"scope": "Local manifest inventory only, not intraday price-quality validation",
            "items": items, "decision": "NOT_ADMITTED; timestamp/provenance and prior-session quality audit need separate approval"}


def previous_predictions(current, config):
    from .experiment import ROOT
    records, evidence = [], {}
    keys = ["symbol", "fold", "target_date", "target"]
    expected = current.loc[current.workflow.eq("selected"), keys].sort_values(keys).reset_index(drop=True)
    for name, item in config["previous_runs"].items():
        path = ROOT/item["path"]
        manifest = json.loads((path/"manifest.json").read_text(encoding="utf-8"))
        for key in ("target_definition", "deadline_exclusive", "sealed_start"):
            if manifest[key] != config[key]:
                raise ValueError("Previous OOF contract differs")
        full = pd.read_csv(path/"predictions.csv")
        old = full.loc[full.workflow.eq(item["workflow"])].copy()
        if not old[keys].sort_values(keys).reset_index(drop=True).equals(expected):
            raise ValueError("Previous OOF dates or labels differ")
        evidence[name] = {"manifest_sha256": sha256(path/"manifest.json"),
                          "predictions_sha256": sha256(path/"predictions.csv")}
        if name == "previous_v2":
            control = current.loc[current.workflow.eq("N16_original")].merge(
                full.loc[full.workflow.eq("matched_combined_extended")], on=keys, validate="one_to_one", suffixes=("_new", "_old"))
            if len(control) != len(expected):
                raise ValueError("Incomplete historical control reproduction")
            delta = np.abs(control.probability_odd_new-control.probability_odd_old)
            if delta.max() > 1e-15:
                raise ValueError("Historical N16 control probabilities differ")
            evidence[name]["control_reproduction"] = {"rows": len(control), "maximum_absolute_difference": float(delta.max()),
                                                       "tolerance": 1e-15, "status": "PASS"}
        old["workflow"] = name
        records.append(old)
    return pd.concat(records, ignore_index=True), evidence


def comparisons(frame, config):
    contrasts = [("selected", b) for b in ("N16_original", "previous_v1", "previous_v2", "majority_extended", "previous_integer_parity")]
    contrasts.extend([(a, b) for a, b in [("N8_original", "N16_original"),
                                         ("N16_frequency_bands", "N16_original"),
                                         ("N8_frequency_bands", "N8_original"),
                                         ("N8_frequency_bands", "N16_frequency_bands")]])
    result = {}
    keys = ["symbol", "fold", "target_date", "target"]
    for a, b in contrasts:
        pairs = frame.loc[frame.workflow.eq(a)].merge(frame.loc[frame.workflow.eq(b)], on=keys,
                                                     suffixes=("_a", "_b"), validate="one_to_one").sort_values("target_date")
        if len(pairs) != config["outer_splits"]*config["outer_test_size"]:
            raise ValueError("Incomplete paired evaluation")
        result[f"{a}_minus_{b}"] = paired_block_interval(pairs.target, pairs.probability_odd_a, pairs.probability_odd_b, config)
    return result


def check_metrics(rows, truth, probabilities, threshold):
    actual = metrics(truth, probabilities, threshold)
    for key, value in actual.items():
        if value is None:
            if rows[key] is not None:
                raise ValueError("None metric mismatch")
        elif not np.isclose(value, rows[key], rtol=0, atol=1e-12):
            raise ValueError(f"Recomputed metric differs: {key}")


def check_fit(fit, pack, training, config):
    early_train, early_valid = early_stop_split(training, config)
    if (fit["training_rows"] != len(training) or fit["training_end"] != str(pack.target_dates[training[-1]].date())
            or not fit["early_training_end"] < fit["early_tail_start"] <= fit["training_end"]):
        raise ValueError("Invalid training/early-stop bounds")
    if (fit["early_training_end"] != str(pack.target_dates[early_train[-1]].date())
            or fit["early_tail_start"] != str(pack.target_dates[early_valid[0]].date())
            or fit["early_training_rows"] != len(early_train) or fit["early_tail_rows"] != len(early_valid)
            or len(fit["selected_epochs"]) != len(config["seeds"]) or len(fit["early_curves"]) != len(config["seeds"])):
        raise ValueError("Early-stop split/seed count differs")
    if fit["seeds"] != config["seeds"]:
        raise ValueError("Seed selection changed")
    for chosen, curve in zip(fit["selected_epochs"], fit["early_curves"], strict=True):
        best_loss, best_epoch = float("inf"), 1
        for entry in curve:
            if not np.isfinite([entry["train_loss"], entry["early_tail_loss"]]).all():
                raise ValueError("Nonfinite learning curve")
            if entry["early_tail_loss"] < best_loss-config["training"]["min_delta"]:
                best_loss, best_epoch = entry["early_tail_loss"], entry["epoch"]
        if chosen != best_epoch:
            raise ValueError("Chosen early-stop epoch differs")


def verify_artifacts(output, packs, config):
    from .experiment import candidates, checkpoint, rank, source_hashes, training_indices
    output = Path(output)
    manifest = json.loads((output/"manifest.json").read_text(encoding="utf-8"))
    registration = json.loads((output/"registration.json").read_text(encoding="utf-8"))
    if (source_hashes(config) != manifest["source_hashes"] or registration["source_hashes"] != manifest["source_hashes"]
            or registration["config"] != config or registration["candidates"] != candidates(config)):
        raise ValueError("Registered source/config changed")
    if sha256(config["daily_path"]) != config["daily_sha256"] or sha256(output/"research_models.joblib") != manifest["bundle_sha256"]:
        raise ValueError("Input/bundle checksum mismatch")
    bundle = joblib.load(output/"research_models.joblib")  # trusted local artifact only
    if bundle["config"] != config or bundle["metadata"] != {k: v for k, v in manifest.items() if k != "bundle_sha256"}:
        raise ValueError("Bundle/manifest differs")
    frame = pd.read_csv(output/"predictions.csv")
    if frame.duplicated(["symbol", "workflow", "target_date"]).any() or not frame.probability_odd.between(0, 1).all():
        raise ValueError("Invalid prediction keys/probabilities")
    if len(frame) != len(manifest["metrics"])*config["outer_splits"]*config["outer_test_size"]:
        raise ValueError("Unaccounted prediction records")
    summary = pd.read_csv(output/"summary.csv")
    if summary.duplicated(["symbol", "workflow"]).any() or len(summary) != len(manifest["metrics"]):
        raise ValueError("Summary row count differs")
    for record in manifest["metrics"]:
        saved = summary.loc[summary.symbol.eq(record["symbol"]) & summary.workflow.eq(record["workflow"])]
        if len(saved) != 1:
            raise ValueError("Missing summary record")
        for key, value in record.items():
            if isinstance(value, (int, float)) and not np.isclose(saved.iloc[0][key], value, rtol=0, atol=1e-12):
                raise ValueError("Summary CSV differs from manifest")
    specs = candidates(config)
    searches, fits, warnings_count = 0, 0, 0
    replays = []
    for symbol in config["symbols"]:
        pack = packs["extended"][symbol]
        outer = list(chronological_splits(np.arange(len(pack)), config, inner=False))
        dates = pack.target_dates[np.concatenate([v for _, v in outer])]
        records = [r for r in manifest["metrics"] if r["symbol"] == symbol]
        expected_workflows = {s["id"] for s in specs} | {"selected", "majority_extended", "previous_integer_parity"}
        expected_workflows |= {f"selected_seed_{s}" for s in config["seeds"]} | set(config["previous_runs"])
        if {r["workflow"] for r in records} != expected_workflows:
            raise ValueError("Missing/unregistered evaluation workflow")
        for row in records:
            subset = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq(row["workflow"])].sort_values("target_date")
            np.testing.assert_array_equal(pd.to_datetime(subset.target_date).to_numpy(), dates.to_numpy())
            np.testing.assert_array_equal(subset.target.to_numpy(), pack.y[pack.target_dates.get_indexer(dates)])
            if (pd.to_datetime(subset.target_date) >= pd.Timestamp(config["sealed_start"])).any():
                raise ValueError("Sealed evaluation date")
            check_metrics(row, subset.target, subset.probability_odd, config["threshold"])
        if comparisons(frame.loc[frame.symbol.eq(symbol)], config) != manifest["symbols"][symbol]["paired_comparisons"]:
            raise ValueError("Paired comparison differs")
        for fold in range(config["outer_splits"]+1):
            final = fold == config["outer_splits"]
            name = "final" if final else f"outer{fold}"
            training = np.arange(len(pack)) if final else outer[fold][0]
            search = json.loads((output/f"{symbol}_{name}_search.json").read_text(encoding="utf-8"))
            permitted = training_indices(pack, pd.Timestamp(search["training_end"]))
            np.testing.assert_array_equal(permitted, training)
            inner = list(chronological_splits(training, config, inner=True))
            expected = np.concatenate([v for _, v in inner])
            if len(search["scores"]) != len(specs):
                raise ValueError("Incomplete four-way search")
            for order, row in enumerate(search["scores"]):
                searches += 1
                if row["order"] != order or row["candidate"] != specs[order] or len(row["fits"]) != len(inner):
                    raise ValueError("Registered candidate/fit count differs")
                pred = pd.DataFrame(row["inner_predictions"])
                np.testing.assert_array_equal(pd.to_datetime(pred.target_date).to_numpy(), pack.target_dates[expected].to_numpy())
                np.testing.assert_array_equal(pred.target.to_numpy(), pack.y[expected])
                check_metrics(row, pred.target, pred.probability_odd, config["threshold"])
                for fit, (tr, va) in zip(row["fits"], inner, strict=True):
                    check_fit(fit, pack, tr, config)
                    if (fit["valid_start"] != str(pack.target_dates[va[0]].date()) or fit["valid_end"] != str(pack.target_dates[va[-1]].date())
                            or not fit["training_end"] < fit["valid_start"] <= fit["valid_end"] <= search["training_end"]):
                        raise ValueError("Inner chronology differs")
                    warnings_count += len(fit["warnings"])
                    fits += 1
            chosen = max(search["scores"], key=rank)["candidate"]
            if final:
                if chosen != manifest["symbols"][symbol]["final_candidate"]:
                    raise ValueError("Final selection differs")
                check_fit(manifest["symbols"][symbol]["final_diagnostics"], pack, training, config)
            else:
                record = manifest["symbols"][symbol]["outer_selections"][fold]
                if record["selected"] != chosen:
                    raise ValueError("Outer selection not from inner winner")
                for spec in specs:
                    check_fit(record["workflows"][spec["id"]], pack, training, config)
                selected = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.eq("selected")]
                actual = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.eq(chosen["id"])]
                np.testing.assert_array_equal(selected.probability_odd, actual.probability_odd)
                members = frame.loc[frame.symbol.eq(symbol) & frame.fold.eq(fold) & frame.workflow.str.startswith("selected_seed_")]
                average = members.groupby("target_date").probability_odd.mean().reindex(selected.target_date)
                np.testing.assert_allclose(average, selected.probability_odd, rtol=0, atol=1e-15)
        fitted = bundle["models"][symbol]
        indices = np.arange(len(pack))
        fresh = InputTransform(fitted.spec, config).fit(pack, indices)
        np.testing.assert_array_equal(fresh.sequence.training_observation_positions, np.unique(window_positions(pack, indices, 60)))
        for key in ("image_mean", "image_std"):
            np.testing.assert_array_equal(getattr(fresh, key), getattr(fitted.normalizer, key))
        sample = np.array([0, len(pack)-1])
        np.testing.assert_array_equal(fresh.transform(pack, sample), fitted.normalizer.transform(pack, sample))
        targetless = copy.copy(pack); targetless.y = None
        before = predict_probability(fitted, pack, sample, config)
        np.testing.assert_array_equal(before, predict_probability(fitted, targetless, sample, config))
        replays.append({"symbol": symbol, "probabilities": before.tolist(), "scope": "Training-row label-free smoke; NOT accuracy"})
    report = {"status": "PASS", "metric_rows_recomputed": len(manifest["metrics"]), "prediction_rows": len(frame),
              "candidate_records": searches, "inner_fits_checked": fits, "fit_warnings": warnings_count,
              "source_hashes_checked": len(manifest["source_hashes"]), "label_free_smoke": replays}
    checkpoint(output/"verification.json", report)
    return report
