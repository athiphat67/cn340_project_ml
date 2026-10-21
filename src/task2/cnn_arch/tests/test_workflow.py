"""Behavior checks through the approved CNN comparison workflow seam."""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from cnn_arch.comparison import run_experiment
from cnn_arch.config import default_config
from cnn_arch.data import prepare_data
from cnn_arch.data import inner_partition
from cnn_arch.comparison import metrics
from cnn_arch.reporting import comparison_report, rank_key


def bars() -> pd.DataFrame:
    """Canonical fixture with enough warm-up for the unchanged reference rows."""
    rows = []
    dates = pd.bdate_range("2020-01-02", periods=190)
    times = ["09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "14:00", "14:30", "15:00", "15:30", "16:00"]
    for stock, symbol in enumerate(("KBANK", "ADVANC")):
        for day, date in enumerate(dates):
            split = "train" if day < 135 else "valid" if day < 163 else "test"
            base = 100 + stock * 50 + 0.03 * day + np.sin(day / 3 + stock)
            for number, time in enumerate(times):
                price = base + 0.07 * np.sin(number + day / 4)
                rows.append(dict(symbol=symbol, trade_date=date, timestamp=pd.Timestamp(f"{date.date()} {time}", tz="Asia/Bangkok"), open=price, high=price + 0.3, low=price - 0.3, close=price + 0.05, volume=1000 + day ** 2 + number, split=split))
    return pd.DataFrame(rows)


def small_config() -> dict:
    cfg = default_config()
    cfg["training"].update(max_epochs=2, patience=1)
    cfg["comparison"].update(n_trials=1, fold_limit=1)
    cfg["ensemble"]["seeds"] = [42]
    cfg["bootstrap"]["iterations"] = 20
    return cfg


@pytest.mark.parametrize("architecture", ["compact", "residual"])
def test_public_workflow_returns_finite_isolated_smoke_record(architecture):
    cfg = small_config()
    record = run_experiment(cfg, "KBANK", architecture, combined=bars())
    assert record["complete"] is False
    assert record["observed_success"] is None
    assert record["threshold"] == 0.5
    assert record["test_scored"] is False
    assert len(record["folds"]) == 1
    fold = record["folds"][0]
    assert fold["study"]["completed"] == 1
    assert fold["inner"]["purge_rows"] == 1
    assert np.isfinite(fold["probability_up"]).all()
    assert fold["model_parameters"] > 0
    assert fold["metrics"]["n_samples"] == len(fold["outcome_dates"])
    assert fold["normalizer_fit_prediction_end"] < fold["prediction_dates"][0]


def test_representation_preserves_reference_rows_and_both_lookbacks():
    data = prepare_data(bars(), "ADVANC", default_config())
    assert data.tensors[20].shape == (len(data.y), 1, 17, 22)
    assert data.tensors[60].shape == (len(data.y), 1, 17, 72)
    assert set(data.split) == {"train", "valid"}
    assert np.isfinite(data.tensors[60]).all()
    assert len(data.folds) == 8
    for fold in data.folds:
        assert fold.train[-1] + 2 == fold.valid[0]


def test_other_stock_and_all_label_bars_cannot_change_spectrograms():
    original = bars()
    data = prepare_data(original, "KBANK", default_config())
    changed = original.copy()
    mask = changed.symbol.eq("ADVANC") | changed.timestamp.dt.strftime("%H:%M").eq("16:00")
    changed.loc[mask, ["open", "high", "low", "close"]] *= 1.05
    other = prepare_data(changed, "KBANK", default_config(), reference=data.reference)
    np.testing.assert_array_equal(data.tensors[60], other.tensors[60])
    pd.testing.assert_frame_equal(data.identities, other.identities)


def test_outer_labels_cannot_change_tuning_or_preprocessing():
    cfg = small_config()
    original = bars()
    data = prepare_data(original, "KBANK", cfg)
    changed = original.copy()
    first_index = data.folds[0].valid[0]
    first_outcome = pd.Timestamp(data.outcome_date.iloc[first_index])
    mask = changed.symbol.eq("KBANK") & changed.trade_date.eq(first_outcome) & changed.timestamp.dt.strftime("%H:%M").eq("16:00")
    changed.loc[mask, ["open", "high", "low", "close"]] *= 0.5 if data.y[first_index] else 1.5
    before = run_experiment(cfg, "KBANK", "compact", combined=original)
    after = run_experiment(cfg, "KBANK", "compact", combined=changed)
    assert before["folds"][0]["truth"][0] != after["folds"][0]["truth"][0]
    assert before["folds"][0]["study"]["best_params"] == after["folds"][0]["study"]["best_params"]
    assert before["folds"][0]["normalizer_hash"] == after["folds"][0]["normalizer_hash"]
    assert before["folds"][0]["selected_epochs"] == after["folds"][0]["selected_epochs"]


def test_missing_history_fails_without_silently_dropping_rows():
    cfg = default_config()
    original = bars()
    data = prepare_data(original, "KBANK", cfg)
    bad = original.drop(original.index[0])
    with pytest.raises(ValueError, match="canonical|history|bars"):
        prepare_data(bad, "KBANK", cfg, reference=data.reference)


def test_invalid_fixed_contract_is_rejected():
    cfg = copy.deepcopy(default_config())
    cfg["evaluation"]["threshold"] = 0.7
    with pytest.raises(ValueError, match="threshold"):
        run_experiment(cfg, "KBANK", "compact", combined=bars())


def test_controlled_fixed_threshold_and_metric_arithmetic():
    result = metrics(np.array([0, 1, 1, 0]), np.array([0.49, 0.5, 0.9, 0.1]))
    assert result["confusion_matrix"] == [[2, 0], [0, 2]]
    assert result["accuracy"] == result["balanced_accuracy"] == result["f1_up"] == 1.0


def test_changed_same_date_inputs_reject_checkpoint(tmp_path):
    cfg = small_config()
    cfg["outputs"]["artifacts_dir"] = str(tmp_path / "artifacts")
    original = bars()
    before = run_experiment(cfg, "KBANK", "compact", combined=original, output_dir=tmp_path / "reports")
    repeated = run_experiment(cfg, "KBANK", "compact", combined=original, output_dir=tmp_path / "reports")
    assert before["folds"] == repeated["folds"]
    changed = original.copy()
    mask = changed.symbol.eq("KBANK") & changed.timestamp.dt.strftime("%H:%M").eq("15:30")
    changed.loc[mask, ["open", "high", "low", "close"]] *= 1.01
    with pytest.raises(ValueError, match="stale checkpoint"):
        run_experiment(cfg, "KBANK", "compact", combined=changed, output_dir=tmp_path / "reports")


def test_inner_validation_does_not_fit_normalization():
    cfg = small_config()
    original = bars()
    data = prepare_data(original, "KBANK", cfg)
    _, valid = inner_partition(data, data.folds[0].train, cfg)
    changed = original.copy()
    mask = changed.symbol.eq("KBANK") & changed.trade_date.isin(data.prediction_date.iloc[valid]) & changed.timestamp.dt.strftime("%H:%M").ne("16:00")
    changed.loc[mask, ["open", "high", "low", "close"]] *= 1.01
    before = run_experiment(cfg, "KBANK", "compact", combined=original)
    after = run_experiment(cfg, "KBANK", "compact", combined=changed)
    repeat = run_experiment(cfg, "KBANK", "compact", combined=original)
    assert before["folds"][0]["inner"]["normalizer_hash"] == after["folds"][0]["inner"]["normalizer_hash"]
    assert before["folds"] == repeat["folds"]


def test_failed_study_preserves_diagnostic_trace(tmp_path, monkeypatch):
    from cnn_arch import comparison
    import json

    def failed(*args, **kwargs):
        raise ValueError("injected fit failure")

    monkeypatch.setattr(comparison, "select_epochs", failed)
    cfg = small_config()
    cfg["outputs"]["artifacts_dir"] = str(tmp_path / "artifacts")
    with pytest.raises(ValueError, match="no valid completed"):
        run_experiment(cfg, "KBANK", "compact", combined=bars(), output_dir=tmp_path)
    trace = json.loads((tmp_path / "KBANK_compact_study1.json").read_text())
    assert trace["failed"] == 1 and trace["completed"] == 0
    assert json.loads((tmp_path / "KBANK_compact_failure1.json").read_text())["observed_success"] is None


def test_reporting_keeps_stock_success_and_ranking_separate(tmp_path):
    record = run_experiment(small_config(), "KBANK", "compact", combined=bars())
    candidates = []
    for symbol in ("KBANK", "ADVANC"):
        for architecture in ("compact", "residual"):
            candidate = copy.deepcopy(record)
            candidate.update(symbol=symbol, architecture=architecture, complete=True,
                             mean_balanced_accuracy=0.51 if symbol == "KBANK" else 0.5,
                             worst_balanced_accuracy=0.5, std_balanced_accuracy=0.0, mean_roc_auc=0.5)
            candidate["folds"][0]["model_parameters"] = 100
            candidates.append(candidate)
    assert max(candidates[:2], key=rank_key)["architecture"] == "compact"
    comparison_report(candidates, tmp_path / "summary.md", {"pass": True, "input_hashes": {}})
    text = (tmp_path / "summary.md").read_text()
    assert "KBANK: compact" in text and "ADVANC: compact" in text
    assert "observed research success: True" in text and "observed research success: False" in text


def test_corrected_target_matches_tabular_labels_returns_and_tensor_cutoff():
    from next_day_arch.dataset import assemble_next_session_dataset
    from next_day_arch.target import NEXT_SESSION_OPEN_CLOSE_TARGET
    from cnn_arch.data import audit_target_prices
    cfg = default_config()
    original = bars()
    cnn = prepare_data(original, 'KBANK', cfg)
    tabular = assemble_next_session_dataset(original, 'KBANK', .01, target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    develop = tabular.split.isin(['train', 'valid'])
    np.testing.assert_array_equal(cnn.y, tabular.target[develop])
    np.testing.assert_allclose(cnn.returns, tabular.target_return[develop])
    assert audit_target_prices(original, 'KBANK', cfg)['next_open_close_checked']
    changed = original.copy()
    probe = pd.Timestamp(cnn.prediction_date.iloc[len(cnn.y) // 2])
    changed.loc[changed.trade_date.gt(probe), ['open','high','low','close']] *= 1.5
    after = prepare_data(changed, 'KBANK', cfg, reference=cnn.reference)
    row = int(np.flatnonzero(cnn.prediction_date.eq(probe))[0])
    np.testing.assert_array_equal(cnn.tensors[60][row], after.tensors[60][row])


def test_target_change_rejects_previous_checkpoint(tmp_path):
    from next_day_arch.target import NEXT_SESSION_TARGET
    cfg = small_config()
    cfg['outputs']['artifacts_dir'] = str(tmp_path / 'artifacts')
    run_experiment(cfg, 'KBANK', 'compact', combined=bars(), output_dir=tmp_path / 'reports')
    cfg['target']['name'] = NEXT_SESSION_TARGET
    with pytest.raises(ValueError, match='stale checkpoint'):
        run_experiment(cfg, 'KBANK', 'compact', combined=bars(), output_dir=tmp_path / 'reports')
