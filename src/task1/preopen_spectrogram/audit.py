"""Training-only scientific illustrations and independent artifact validation."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ..preopen_cnn.data import sha256, write_json
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .features import InputTransform
from .model import predict_probability


def quality_report(packs, config):
    result = {}
    for history, stocks in packs.items():
        result[history] = {}
        for symbol, pack in stocks.items():
            result[history][symbol] = {
                "eligible_labels": len(pack), "first": str(pack.target_dates[0].date()),
                "last": str(pack.target_dates[-1].date()), "columns": pack.columns,
                "finite_fraction": {name: float(np.isfinite(pack.observations[:, j]).mean())
                                    for j, name in enumerate(pack.columns)}}
    for symbol in config["symbols"]:
        expected = None
        for history in packs:
            pack = packs[history][symbol]
            folds = [list(pack.target_dates[v].astype(str)) for _, v in chronological_splits(np.arange(len(pack)), config, inner=False)]
            if expected is not None and folds != expected:
                raise ValueError("Histories must have identical outer evaluation dates")
            expected = folds
    return result


def illustrate(packs, spec, config, output):
    """Only the earliest OUTER TRAINING prefix; never view Test/outer labels."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    records = []
    for symbol in config["symbols"]:
        pack = packs[spec["history"]][symbol]
        training, _ = next(chronological_splits(np.arange(len(pack)), config, inner=False))
        prep = InputTransform(spec, config).fit(pack, training)
        channel = prep.retained_columns.index(config["illustration_feature"])
        examples = np.unique([training[0], training[-1]])[:config["illustration_max_examples"]]
        sequence = prep.sequence.transform(pack, examples)
        images = prep.unscaled_images(sequence)
        fig, axes = plt.subplots(len(examples), 2, figsize=(11, 3 * len(examples)), squeeze=False)
        for i, index in enumerate(examples):
            axes[i, 0].plot(np.arange(-sequence.shape[-1], 0), sequence[i, channel])
            axes[i, 0].set(xlabel="Trading sessions before target", ylabel="Train-scaled baht move",
                           title=f"{symbol}; target {pack.target_dates[index].date()} (training only)")
            n, hop = spec["n_fft"], spec["hop"]
            offset = (sequence.shape[-1] - n) % hop
            centers = offset + np.arange(images.shape[-1]) * hop + n / 2 - sequence.shape[-1]
            picture = axes[i, 1].imshow(images[i, channel], origin="lower", aspect="auto",
                                       extent=[centers[0] - hop/2, centers[-1] + hop/2, 0, .5])
            axes[i, 1].set(xlabel="STFT frame center (trading sessions)", ylabel="Cycles / trading session",
                           title="log1p(power); numerical tensor, no labels in input")
            fig.colorbar(picture, ax=axes[i, 1])
        fig.tight_layout()
        path = Path(output) / f"{symbol}_training_spectrogram.png"
        fig.savefig(path, dpi=140)
        plt.close(fig)
        records.append({"symbol": symbol, "feature": config["illustration_feature"], "path": path.name,
                        "target_dates": [str(pack.target_dates[i].date()) for i in examples],
                        "training_end": str(pack.target_dates[training[-1]].date()), "sha256": sha256(path)})
    return {"scope": "Earliest outer training prefix only; no image chosen for predictive appearance", "examples": records}


def paired_comparisons(predictions, config):
    result = {}
    keys = ["symbol", "fold", "target_date", "target"]
    contrasts = [("selected_spectrogram", "selected_sequence"),
                 ("selected_spectrogram", "majority_recent"),
                 ("selected_spectrogram", "majority_extended"),
                 ("selected_spectrogram", "previous_integer_parity"),
                 ("spectrogram_extended", "spectrogram_recent"),
                 ("sequence_extended", "sequence_recent")]
    for a, b in contrasts:
        left = predictions.loc[predictions.workflow.eq(a)]
        right = predictions.loc[predictions.workflow.eq(b)]
        pairs = left.merge(right, on=keys, suffixes=("_a", "_b"), validate="one_to_one").sort_values("target_date")
        if len(pairs) != config["outer_splits"] * config["outer_test_size"]:
            raise ValueError("Incomplete paired evaluation dates")
        result[f"{a}_minus_{b}"] = paired_block_interval(pairs.target, pairs.probability_odd_a, pairs.probability_odd_b, config)
    return result


def verify_artifacts(output, packs, config):
    """Recompute every reported metric, validate source hash and reload predictions."""
    from .experiment import source_hashes
    output = Path(output)
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if source_hashes(config) != manifest["source_hashes"] or sha256(config["daily_path"]) != config["daily_sha256"]:
        raise ValueError("Source/input changed after registration")
    if sha256(output / "research_models.joblib") != manifest["bundle_sha256"]:
        raise ValueError("Bundle checksum mismatch")
    bundle = joblib.load(output / "research_models.joblib")  # trusted local artifact only
    if bundle["config"] != config or bundle["metadata"] != {k: v for k, v in manifest.items() if k != "bundle_sha256"}:
        raise ValueError("Bundle metadata differs from manifest")
    frame = pd.read_csv(output / "predictions.csv")
    for symbol in config["symbols"]:
        reference = packs["recent"][symbol]
        expected_targets = pd.Series(reference.y, index=reference.target_dates)
        subset = frame.loc[frame.symbol.eq(symbol)]
        truth = expected_targets.reindex(pd.to_datetime(subset.target_date)).to_numpy()
        if not np.array_equal(truth, subset.target.to_numpy()):
            raise ValueError("Prediction targets do not match checked raw-close labels")
        recalculated_pairs = paired_comparisons(subset, config)
        if recalculated_pairs != manifest["symbols"][symbol]["paired_comparisons"]:
            raise ValueError("Paired accuracy intervals differ")
    metric_count = 0
    for record in manifest["metrics"]:
        subset = frame.loc[frame.symbol.eq(record["symbol"]) & frame.workflow.eq(record["workflow"])].sort_values("target_date")
        if len(subset) != config["outer_splits"] * config["outer_test_size"] or subset.duplicated("target_date").any():
            raise ValueError("Invalid OOF prediction keys")
        if (pd.to_datetime(subset.target_date) >= pd.Timestamp(config["sealed_start"])).any():
            raise ValueError("Sealed date in predictions")
        if not np.isfinite(subset.probability_odd).all() or not subset.probability_odd.between(0, 1).all():
            raise ValueError("Invalid probabilities")
        recalculated = metrics(subset.target, subset.probability_odd, config["threshold"])
        for key, value in recalculated.items():
            if value is None:
                if record[key] is not None:
                    raise ValueError("Metric mismatch")
            elif not np.isclose(value, record[key], rtol=0, atol=1e-12):
                raise ValueError(f"Metric mismatch: {key}")
        metric_count += 1
    fit_count, candidate_records = 0, 0
    for path in [*output.glob("*_outer[0-9].json"), *output.glob("*_final_inner_scores.json")]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        scores = payload["inner_scores"] if isinstance(payload, dict) else payload
        candidate_records += len(scores)
        for score in scores:
            for fit in score["fits"]:
                if not (fit["early_training_end"] < fit["early_tail_start"] <= fit["training_end"] < fit["valid_start"]):
                    raise ValueError("Nonchronological fit/early stopping")
                for selected, curve in zip(fit["selected_epochs"], fit["early_curves"], strict=True):
                    best, expected = float("inf"), 1
                    for entry in curve:
                        if not np.isfinite([entry["train_loss"], entry["early_tail_loss"]]).all():
                            raise ValueError("Nonfinite loss curve")
                        if entry["early_tail_loss"] < best-config["training"]["min_delta"]:
                            best, expected = entry["early_tail_loss"], entry["epoch"]
                    if selected != expected:
                        raise ValueError("Early-stopping epoch mismatch")
                fit_count += 1
    replays = []
    for symbol, models in bundle["models"].items():
        for representation, model in models.items():
            pack = packs[model.spec["history"]][symbol]
            indices = np.array([len(pack)-1])
            before = predict_probability(model, pack, indices, config)
            targetless = copy.copy(pack)
            targetless.y = None
            after = predict_probability(model, targetless, indices, config)
            np.testing.assert_array_equal(before, after)
            replays.append({"symbol": symbol, "representation": representation,
                            "date": str(pack.target_dates[-1].date()), "probability_odd": float(after[0]),
                            "scope": "Training-row load/inference smoke only; NOT an accuracy estimate"})
    report = {"status": "PASS", "metric_records_recomputed": metric_count,
              "prediction_rows": len(frame), "source_hashes_checked": len(manifest["source_hashes"]),
              "inner_candidate_records": candidate_records, "chronological_inner_fits_checked": fit_count,
              "label_free_inference_smoke": replays}
    write_json(output / "verification.json", report)
    return report
