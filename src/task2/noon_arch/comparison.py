"""Eight-window development comparison and verified saved-model predictions."""
from __future__ import annotations

from pathlib import Path
import hashlib

import joblib
import numpy as np

from v3_arch.evaluate import evaluate
from .config import TARGET
from .predict import predict_bundle
from .reporting import write_json
from .training import tune_tabular, fit_tabular_fold, fit_cnn_fold


def compare_model(data, model: str, interval: int, cfg: dict, folder: Path, provenance: dict) -> dict:
    tabular = model in {"mlp", "logreg", "histgb"}
    selection = tune_tabular(data, model, cfg) if tabular else None
    identity = data.identity
    truth = identity.target.to_numpy(dtype=int)
    folds = data.folds if cfg["fold_limit"] is None else data.folds[:cfg["fold_limit"]]
    records = []
    for fold in folds:
        print(f"{interval}m {data.symbol} {model}: fold {fold.fold}/{len(folds)}", flush=True)
        if tabular:
            bundle, scores, threshold = fit_tabular_fold(data, fold, model, selection, cfg)
            tuning = {}
        else:
            bundle, scores, threshold, tuning = fit_cnn_fold(data, fold, model, cfg)
        first = identity.prediction_date.iloc[fold.valid[0]]
        last = identity.outcome_date.iloc[fold.train].max()
        if last >= first:
            raise ValueError("training includes an unresolved outcome")
        bundle.update(target=TARGET, information_boundary="completed_session", symbol=data.symbol,
                      interval=interval, identity_hash=data.identity_hash, provenance=provenance,
                      last_train_outcome=str(last.date()), first_valid_prediction=str(first.date()),
                      scope="development fold; not a production/live-order model")
        path = folder / "artifacts" / f"{data.symbol}_{model}_{interval}m_fold{fold.fold}.joblib"
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, path)
        raw = data.inputs["tabular" if tabular else model][fold.valid]
        restored = predict_bundle(path, raw)
        np.testing.assert_allclose(restored, scores, rtol=1e-6, atol=1e-7)
        majority = int(np.count_nonzero(truth[fold.train] == 1) > len(fold.train) / 2)
        previous = np.nan_to_num(data.inputs["previous_direction"][fold.valid], nan=float(majority))
        records.append({"fold": fold.fold, "metrics": evaluate(truth[fold.valid], scores, threshold),
                        "baselines": {"majority": evaluate(truth[fold.valid], np.full(len(fold.valid), majority)),
                                      "morning_persistence": evaluate(truth[fold.valid], previous)},
                        "prediction_dates": identity.prediction_date.iloc[fold.valid].dt.strftime("%Y-%m-%d").tolist(),
                        "outcome_dates": identity.outcome_date.iloc[fold.valid].dt.strftime("%Y-%m-%d").tolist(),
                        "truth": truth[fold.valid].tolist(), "scores": scores.tolist(), "threshold": threshold,
                        "class_counts": np.bincount(truth[fold.valid], minlength=2).tolist(),
                        "last_train_outcome": str(last.date()), "first_valid_prediction": str(first.date()),
                        "n_train": len(fold.train), "epochs": bundle["epochs"], "seeds": bundle["seeds"],
                        "parameters": bundle["parameters"], "bundle": str(path),
                        "bundle_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "restoration_max_error": float(np.max(np.abs(restored - scores))), **tuning})
    ba = [row["metrics"]["balanced_accuracy"] for row in records]
    accuracy = [row["metrics"]["accuracy"] for row in records]
    pooled_truth = np.concatenate([np.asarray(row["truth"]) for row in records])
    pooled_prediction = np.concatenate([np.asarray(row["scores"]) >= row["threshold"] for row in records])
    result = {"symbol": data.symbol, "model": model, "interval": interval, "folds": records,
              "mean_balanced_accuracy": float(np.mean(ba)), "mean_accuracy": float(np.mean(accuracy)),
              "std_balanced_accuracy": float(np.std(ba)), "worst_balanced_accuracy": float(min(ba)),
              "restoration_verified": True, "identity_hash": data.identity_hash, "provenance": provenance,
              "selection": selection, "test_scored": False, "mode": cfg["mode"]}
    result["pooled_metrics"] = evaluate(pooled_truth, pooled_prediction.astype(float))
    write_json(folder / f"{data.symbol}_{model}_{interval}m.json", result)
    return result
