"""Bounded synthetic integration checks; no historical data is scored."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch
from threadpoolctl import threadpool_limits

from next_day_arch import comparison, run_comparison
from next_day_arch.dataset import assemble_next_session_dataset
from next_day_arch.predict import prediction_row
from next_day_arch.target import NEXT_SESSION_TARGET, SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET, configured_target
from next_day_arch.tests.test_next_day_dataset import _bars
from v3_arch.config import load_config


@pytest.mark.parametrize("target_name", [SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET])
@pytest.mark.parametrize("symbol", ["KBANK", "ADVANC"])
@pytest.mark.parametrize("model", ["mlp", "logreg", "histgb"])
def test_same_day_pipeline_fits_restores_and_predicts_without_current_outcome(
    tmp_path, monkeypatch, symbol, model, target_name,
):
    cfg = load_config(Path(comparison.__file__).with_name("config_task2_next_day.yaml"))
    assert configured_target(cfg) == NEXT_SESSION_OPEN_CLOSE_TARGET
    cfg["target"]["name"] = target_name
    cfg["training"].update(max_epochs=2, patience=2)
    cfg["models"]["histgb"].update(max_iter=3, min_samples_leaf=2)
    cfg["ensemble"]["seeds"] = [42]
    cfg["outputs"]["artifacts_dir"] = str(tmp_path / "artifacts")
    cfg["outputs"]["reports_dir"] = str(tmp_path / "reports")
    bars = _bars(200)
    closing = bars.timestamp.dt.strftime("%H:%M").eq("16:00")
    day_numbers = pd.factorize(bars.trade_date)[0]
    # Opening is the fixture's final-bar open minus .10. Both labels occur.
    bars.loc[closing, "close"] = bars.loc[closing, "open"] + np.where(day_numbers[closing] % 2, .2, -.3)
    dataset = assemble_next_session_dataset(bars, symbol, .01, target_name=target_name)
    monkeypatch.setattr(comparison, "load_config", lambda _: cfg)
    monkeypatch.setattr(comparison, "load_symbol_dataset", lambda *_: dataset)
    adapter = comparison.adapter_for(model, cfg, device="cuda")
    monkeypatch.setattr(comparison, "adapter_for", lambda *_: adapter)
    data = comparison._data(cfg, symbol)
    _, features = comparison._candidate_features(cfg, model, symbol)
    params = comparison._base_params(cfg, model)
    selection = {"selected_features": features}
    fold_records = [{
        "fold": fold.fold, "balanced_accuracy": .5, "accuracy": .5,
        "f1_up": .5, "roc_auc": .5, "threshold": .5,
        "train_outcome_start": str(data["dates"].iloc[fold.train[0]].date()),
        "train_outcome_end": str(data["dates"].iloc[fold.train[-1]].date()),
        "valid_outcome_start": str(data["dates"].iloc[fold.valid[0]].date()),
        "valid_outcome_end": str(data["dates"].iloc[fold.valid[-1]].date()),
        "n_train": len(fold.train), "n_valid": len(fold.valid),
    } for fold in data["folds"]]
    # Freeze selection for this execution check; production search is unchanged.
    monkeypatch.setattr(comparison, "backward_select", lambda *_, **__: selection)
    monkeypatch.setattr(comparison, "tune_parameters", lambda *_, **__: (params, {}))
    monkeypatch.setattr(comparison, "evaluate_expanding", lambda *_, **__: fold_records)
    monkeypatch.setattr(comparison, "select_logreg_specification", lambda *_, **__: (selection, params, fold_records, {}))
    fitted = []
    real_fit = adapter.fit_full

    def recording_fit(X, y, weights, *args, **kwargs):
        fitted.append((X.copy(), y.copy(), weights.copy()))
        return real_fit(X, y, weights, *args, **kwargs)

    monkeypatch.setattr(adapter, "fit_full", recording_fit)
    previous_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        with threadpool_limits(limits=1):
            record = comparison.run_candidate("synthetic", symbol, model, "cuda", 1, False)
            bundle = adapter.load(record["production_bundle_path"])
            row = prediction_row(adapter, bundle, dataset.latest_X, dataset.latest_prediction_date,
                                 expected_target=target_name)
    finally:
        torch.set_num_threads(previous_threads)
    indices = comparison.production_indices(data)
    np.testing.assert_array_equal(fitted[-1][0], dataset.X.loc[:, features].iloc[indices].to_numpy())
    np.testing.assert_array_equal(fitted[-1][1], dataset.target.iloc[indices])
    np.testing.assert_allclose(fitted[-1][2], comparison._weights(data, indices, .01))
    assert len(indices) == len(dataset.target) - 1
    assert pd.Timestamp(bundle["metadata"]["fitted_outcome_end"]) < dataset.latest_prediction_date
    assert bundle["metadata"]["threshold_reference"] == "resolved_history_before_inference_date"
    assert row["target_session_date"] == (str(dataset.latest_prediction_date.date()) if target_name == SAME_DAY_TARGET else None)
    assert np.isfinite(row["probability_up"])
    assert record["target"] == target_name
    report = comparison.write_combined_report([record], tmp_path / "synthetic_report.md")
    text = report.read_text(encoding="utf-8")
    assert ("Same-Day Open-to-Close" if target_name == SAME_DAY_TARGET else "Next-Session Open-to-Close") in text
    assert ("same trading session's final close" if target_name == SAME_DAY_TARGET else "next session's own opening price") in text
    assert report.with_suffix(".csv").is_file()


def test_report_only_rejects_old_results(tmp_path, monkeypatch):
    import json
    cfg = {"outputs": {"reports_dir": str(tmp_path)}, "data": {"symbols": ["KBANK"]},
           "target": {"name": SAME_DAY_TARGET}}
    monkeypatch.setattr(run_comparison, "load_config", lambda _: cfg)
    for model in comparison.MODELS:
        (tmp_path / f"comparison_KBANK_{model}.json").write_text(json.dumps({"target": "old"}), encoding="utf-8")
    with pytest.raises(ValueError, match="saved report target"):
        run_comparison.render_existing("synthetic")


def test_report_refuses_to_combine_different_targets(tmp_path):
    records = [{"target": SAME_DAY_TARGET}, {"target": NEXT_SESSION_TARGET}]
    with pytest.raises(ValueError, match="exactly one target"):
        comparison.write_combined_report(records, tmp_path / "mixed.md")
