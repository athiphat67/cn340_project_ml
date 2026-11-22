"""Training-prefix illustrations; deferred comparisons and independent checks."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .features import InputTransform
from .model import network_for, predict_probability


def illustrate(packs, config, output):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from .experiment import initial_specs
    spec = next(s for s in initial_specs(config) if s["image_mode"] == "combined" and s["window"] == "hann"
                and s["history"] == "recent" and s["n_fft"] == 16)
    rows = []
    for symbol in config["symbols"]:
        pack = packs["recent"][symbol]
        training, _ = next(chronological_splits(np.arange(len(pack)), config, inner=False))
        prep = InputTransform(spec, config).fit(pack, training)
        image = prep.raw_images(prep.sequence.transform(pack, [training[-1]]))[0]
        name = config["illustration_feature"]
        fig, axes = plt.subplots(1, 3, figsize=(12, 3.5))
        for ax, component in zip(axes, ["power", "real", "imaginary"], strict=True):
            index = prep.image_channels.index(f"{component}:{name}")
            picture = ax.imshow(image[index], origin="lower", aspect="auto", cmap="viridis" if component == "power" else "RdBu_r")
            ax.set(title=f"{symbol}: {component}", xlabel="Historical STFT frame", ylabel="Frequency bin")
            fig.colorbar(picture, ax=ax)
        fig.suptitle(f"Training only; {name}; target {pack.target_dates[training[-1]].date()}")
        fig.tight_layout()
        path = Path(output)/f"{symbol}_phase_training.png"
        fig.savefig(path, dpi=140)
        plt.close(fig)
        rows.append({"symbol": symbol, "path": path.name, "sha256": sha256(path),
                     "scope": "Earliest outer training prefix only; not a model input PNG"})
    return rows


def previous_predictions(symbol, current, config):
    path = Path(config["previous_run"])
    metadata = json.loads((path/"manifest.json").read_text(encoding="utf-8"))
    for key in ("target_definition", "deadline_exclusive", "sealed_start"):
        if metadata[key] != config[key]:
            raise ValueError("Previous OOF comparison contract differs")
    previous = pd.read_csv(path/"predictions.csv")
    old = previous.loc[previous.symbol.eq(symbol) & previous.workflow.eq("selected_spectrogram")].copy()
    keys = ["symbol", "fold", "target_date", "target"]
    expected = current.loc[current.symbol.eq(symbol) & current.workflow.eq("adaptive"), keys]
    if not old[keys].sort_values(keys).reset_index(drop=True).equals(expected.sort_values(keys).reset_index(drop=True)):
        raise ValueError("Previous OOF dates or labels differ")
    old["workflow"] = "previous_v1"
    return old, {"manifest_sha256": sha256(path/"manifest.json"), "predictions_sha256": sha256(path/"predictions.csv")}


def comparisons(frame, config):
    contrasts = [("adaptive", n) for n in ("previous_v1", "phase", "power", "majority_recent", "majority_extended",
                                            "previous_integer_parity", "scenario_baseline", "conditional_baseline")]
    contrasts.extend((f"round{i+1}", f"round{i}") for i in (1, 2, 3))
    contrasts.extend((f"matched_{mode}_{h}", f"matched_power_{h}") for mode in ("complex", "combined") for h in config["histories"])
    result = {}
    keys = ["symbol", "fold", "target_date", "target"]
    for a, b in contrasts:
        paired = frame.loc[frame.workflow.eq(a)].merge(frame.loc[frame.workflow.eq(b)], on=keys,
                                                       suffixes=("_a", "_b"), validate="one_to_one").sort_values("target_date")
        if len(paired) != config["outer_splits"]*config["outer_test_size"]:
            raise ValueError("Incomplete paired chronological dates")
        result[f"{a}_minus_{b}"] = paired_block_interval(paired.target, paired.probability_odd_a, paired.probability_odd_b, config)
    return result


def verify_artifacts(output, packs, config):
    from .experiment import source_hashes, checkpoint, rank, training_indices, identify
    output = Path(output)
    manifest = json.loads((output/"manifest.json").read_text(encoding="utf-8"))
    registry = json.loads((output/"registration.json").read_text(encoding="utf-8"))
    if manifest["source_hashes"] != source_hashes(config) or registry["source_hashes"] != manifest["source_hashes"]:
        raise ValueError("Frozen source/config changed")
    if sha256(config["daily_path"]) != config["daily_sha256"] or sha256(output/"research_models.joblib") != manifest["bundle_sha256"]:
        raise ValueError("Input or model checksum mismatch")
    bundle = joblib.load(output/"research_models.joblib")
    if bundle["config"] != config or bundle["metadata"] != {k: v for k, v in manifest.items() if k != "bundle_sha256"}:
        raise ValueError("Bundle/manifest metadata mismatch")
    frame = pd.read_csv(output/"predictions.csv")
    if frame.duplicated(["symbol", "workflow", "target_date"]).any() or not frame.probability_odd.between(0, 1).all():
        raise ValueError("Duplicate predictions or invalid probabilities")
    for row in manifest["metrics"]:
        subset = frame.loc[frame.symbol.eq(row["symbol"]) & frame.workflow.eq(row["workflow"])]
        if len(subset) != config["outer_splits"]*config["outer_test_size"] or (pd.to_datetime(subset.target_date) >= pd.Timestamp(config["sealed_start"])).any():
            raise ValueError("Wrong evaluation cohort or sealed date")
        pack = packs["recent"][row["symbol"]]
        outer_dates = np.concatenate([pack.target_dates[v].to_numpy() for _, v in
                                      chronological_splits(np.arange(len(pack)), config, inner=False)])
        np.testing.assert_array_equal(np.sort(pd.to_datetime(subset.target_date).to_numpy()), np.sort(outer_dates))
        expected = pd.Series(pack.y, index=pack.target_dates).reindex(pd.to_datetime(subset.target_date)).to_numpy()
        np.testing.assert_array_equal(expected, subset.target.to_numpy())
        for k, v in metrics(subset.target, subset.probability_odd, config["threshold"]).items():
            if v is None:
                if row[k] is not None:
                    raise ValueError("Metric None mismatch")
            elif not np.isclose(v, row[k], rtol=0, atol=1e-12):
                raise ValueError("Recomputed OOF metric differs")
    trials, fits, warnings_count = 0, 0, 0
    for path in output.glob("*_search.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        symbol = path.name.split("_")[0]
        for order, row in enumerate(document["scores"]):
            trials += 1
            if row["order"] != order or row["candidate"] != identify(row["candidate"]):
                raise ValueError("Invalid trial order/identity")
            predictions = row["inner_predictions"]
            pack = packs[row["candidate"]["history"]][symbol]
            permitted = training_indices(pack, pd.Timestamp(document["training_end"]))
            inner = list(chronological_splits(permitted, config, inner=True))
            expected_positions = np.concatenate([v for _, v in inner])
            np.testing.assert_array_equal([r["target_date"] for r in predictions],
                                          [str(d.date()) for d in pack.target_dates[expected_positions]])
            np.testing.assert_array_equal([r["target"] for r in predictions], pack.y[expected_positions])
            if len(row["fits"]) != len(inner):
                raise ValueError("Wrong inner fit count")
            actual = metrics([r["target"] for r in predictions], [r["probability_odd"] for r in predictions], config["threshold"])
            for k, v in actual.items():
                if v is not None and not np.isclose(v, row[k], rtol=0, atol=1e-12):
                    raise ValueError("Inner metric differs from saved predictions")
            for fit, (training, valid) in zip(row["fits"], inner, strict=True):
                if (fit["training_end"] != str(pack.target_dates[training[-1]].date()) or
                        fit["valid_start"] != str(pack.target_dates[valid[0]].date()) or
                        fit["valid_end"] != str(pack.target_dates[valid[-1]].date())):
                    raise ValueError("Inner bounds differ from registered chronological split")
                if not (fit["early_training_end"] < fit["early_tail_start"] <= fit["training_end"] < fit["valid_start"] <= fit["valid_end"] <= document["training_end"]):
                    raise ValueError("Nonchronological inner/early-stopping bounds")
                warnings_count += len(fit["warnings"])
                for epoch, curve in zip(fit["selected_epochs"], fit["early_curves"], strict=True):
                    best_loss, best_epoch = float("inf"), 1
                    for entry in curve:
                        if not np.isfinite([entry["train_loss"], entry["early_tail_loss"]]).all():
                            raise ValueError("Nonfinite loss")
                        if entry["early_tail_loss"] < best_loss-config["training"]["min_delta"]:
                            best_loss, best_epoch = entry["early_tail_loss"], entry["epoch"]
                    if epoch != best_epoch:
                        raise ValueError("Wrong best epoch")
                fits += 1
        for stage in document["rounds"]:
            prefix = document["scores"][:stage["evaluated_unique_candidates"]]
            if max(prefix, key=rank)["candidate"] != stage["best_candidate"]:
                raise ValueError("Adaptive stage choice used later candidates")
    smokes = []
    for symbol, models in bundle["models"].items():
        if comparisons(frame.loc[frame.symbol.eq(symbol)], config) != manifest["symbols"][symbol]["paired_comparisons"]:
            raise ValueError("Paired intervals differ")
        for name, model in models.items():
            pack = packs[model.spec["history"]][symbol]
            fresh = InputTransform(model.spec, config).fit(pack, np.arange(len(pack)))
            probe = [0, len(pack)//2, len(pack)-1]
            np.testing.assert_array_equal(model.normalizer.transform(pack, probe), fresh.transform(pack, probe))
            for state in model.states:
                net = network_for(model.spec, len(model.normalizer.image_channels))
                net.load_state_dict(state)
                if not all(np.isfinite(v.detach().cpu().numpy()).all() for v in state.values()):
                    raise ValueError("Nonfinite saved weights")
            targetless = copy.copy(pack)
            targetless.y = None
            probability = predict_probability(model, targetless, [len(pack)-1], config)
            smokes.append({"symbol": symbol, "workflow": name, "probability_odd": float(probability[0]),
                           "scope": "Training-row label-free reload smoke only, NOT an accuracy estimate"})
    report = {"status": "PASS", "metric_rows_recomputed": len(manifest["metrics"]), "prediction_rows": len(frame),
              "inner_trials_recomputed": trials, "chronological_inner_fits_checked": fits, "fit_warnings": warnings_count,
              "source_hashes_checked": len(manifest["source_hashes"]), "label_free_inference_smoke": smokes}
    checkpoint(output/"verification.json", report)
    return report
