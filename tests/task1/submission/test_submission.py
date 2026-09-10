"""Boundary and target-free integration tests; synthetic data, no private files."""
import json

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier
from sklearn.pipeline import make_pipeline

from src.task1.minute_research.data import sha256
from src.task1.pooled_flip_v3.features import SYMBOLS, build, profile_columns
from src.task1.submission.predict import load_bundle, predict_features
from src.task1.submission.snapshot import build_snapshot
from src.task1.submission.train import read_inputs
from src.task1.target import close_tick_parity


def inputs():
    date = pd.Timestamp("2030-01-10")
    bars, history, daily = [], [], []
    prices = dict(zip(SYMBOLS, [300., 150., 150., 20., 120., 10., 2.]))
    for symbol in SYMBOLS:
        price = prices[symbol]
        for i in range(9):
            past = date - pd.Timedelta(days=9-i)
            history.append(dict(symbol=symbol, trade_date=past, target=i % 2, cutoff_parity=(i//2) % 2))
            daily.append(dict(symbol=symbol, trade_date=past, close=price))
        for end in pd.date_range("2030-01-10 15:10", periods=36, freq="min", tz="Asia/Bangkok"):
            bars.append(dict(symbol=symbol, bar_end=end, timestamp=end-pd.Timedelta(minutes=1),
                             open=price, high=price, low=price, close=price))
    return pd.DataFrame(bars), pd.DataFrame(history), pd.DataFrame(daily), date


def bundle(snapshot):
    import sklearn
    columns = profile_columns("pooled")
    classifier = make_pipeline(DummyClassifier(strategy="prior"))
    classifier.fit(snapshot[columns], np.arange(len(snapshot)) % 2)
    return {"metadata": {"release_id": "synthetic", "status": "TEST",
                         "train_end": "2029-12-31", "cutoff": "15:45", "timezone": "Asia/Bangkok",
                         "threshold": .5, "sklearn": sklearn.__version__},
            "models": {s: {"kind": "history", "model": classifier, "features": columns,
                           "target_type": "flip"} for s in ["ADVANC", "KBANK"]}}


def test_snapshot_excludes_future_prices_and_needs_no_current_label():
    bars, history, daily, date = inputs()
    expected = build_snapshot(bars, history, daily, date)
    future = bars.groupby("symbol").tail(1).copy()
    future["bar_end"] += pd.Timedelta(minutes=1)
    future["timestamp"] += pd.Timedelta(minutes=1)
    future[["open", "high", "low", "close"]] = -999
    actual = build_snapshot(pd.concat([bars, future]), history, daily, date)
    pd.testing.assert_frame_equal(actual, expected)
    assert "target" not in expected and "flip_target" not in expected
    assert len(expected) == 7


def test_snapshot_equals_research_formulas_with_dummy_current_labels():
    bars, history, daily, date = inputs()
    # Construct matching complete historical minute observations for independent build().
    historical_bars, daily_rows = [], []
    for row in history.itertuples():
        price = float(daily.loc[(daily.symbol == row.symbol) & (daily.trade_date == row.trade_date), "close"].iloc[0])
        # All observed bars are constant, therefore the actual cutoff parity is recomputed.
        history.loc[(history.symbol == row.symbol) & (history.trade_date == row.trade_date), "cutoff_parity"] = close_tick_parity(price)
        end = row.trade_date.tz_localize("Asia/Bangkok") + pd.Timedelta(hours=15, minutes=45)
        historical_bars.append(dict(symbol=row.symbol, trade_date=row.trade_date, bar_end=end,
                                    last_source_end=end, bar_minutes=1, open=price, high=price, low=price, close=price))
        daily_rows.append(dict(symbol=row.symbol, trade_date=row.trade_date, target=row.target,
                               previous_close=price, previous_parity=close_tick_parity(price)))
    current = bars.copy()
    current["trade_date"], current["bar_minutes"], current["last_source_end"] = date, 1, current.bar_end
    for symbol in SYMBOLS:
        price = float(daily.loc[daily.symbol == symbol, "close"].iloc[-1])
        daily_rows.append(dict(symbol=symbol, trade_date=date, target=0,
                               previous_close=price, previous_parity=close_tick_parity(price)))
    reference = build(pd.concat([pd.DataFrame(historical_bars), current]), pd.DataFrame(daily_rows),
                      {"timezone": "Asia/Bangkok", "cutoff": "15:45", "sealed_start": "2031-01-01"})
    reference = reference.loc[reference.trade_date == date].sort_values("symbol")
    snapshot = build_snapshot(bars, history, daily, date)
    columns = profile_columns("pooled")
    np.testing.assert_allclose(snapshot[columns], reference[columns], rtol=0, atol=1e-12, equal_nan=True)


@pytest.mark.parametrize("problem", ["future_history", "current_daily", "missing_peer", "duplicate", "naive", "duration"])
def test_snapshot_rejects_bad_inputs(problem):
    bars, history, daily, date = inputs()
    if problem == "future_history": history.loc[0, "trade_date"] = date
    if problem == "current_daily": daily.loc[0, "trade_date"] = date
    if problem == "missing_peer": bars = bars.loc[bars.symbol != "TTB"]
    if problem == "duplicate": bars = pd.concat([bars, bars.iloc[:1]])
    if problem == "naive": bars["bar_end"] = bars.bar_end.dt.tz_localize(None)
    if problem == "duration": bars["timestamp"] -= pd.Timedelta(minutes=1)
    with pytest.raises(ValueError): build_snapshot(bars, history, daily, date)


def test_inference_is_label_independent_and_preserves_probability_mapping():
    snapshot = build_snapshot(*inputs())
    primary = snapshot.loc[snapshot.symbol.isin(["ADVANC", "KBANK"])].copy()
    trained = bundle(snapshot)
    expected = predict_features(trained, primary)
    primary["target"] = 999
    primary["flip_target"] = -999
    pd.testing.assert_frame_equal(expected, predict_features(trained, primary))
    assert expected.predicted_label.isin(["Even", "Odd"]).all()
    np.testing.assert_allclose(expected.probability_even + expected.probability_odd, 1)
    assert expected.predicted_class.tolist() == (expected.probability_odd >= .5).astype(int).tolist()


@pytest.mark.parametrize("problem", ["future_end", "wrong_cutoff", "training_date", "missing_feature", "unknown_stock", "invalid_parity"])
def test_inference_rejects_invalid_snapshot(problem):
    snapshot = build_snapshot(*inputs())
    trained = bundle(snapshot)
    primary = snapshot.loc[snapshot.symbol.isin(["ADVANC", "KBANK"])].copy()
    if problem == "future_end": primary["max_used_end"] = primary.cutoff + pd.Timedelta(seconds=1)
    if problem == "wrong_cutoff": primary["cutoff"] += pd.Timedelta(minutes=15)
    if problem == "training_date": trained["metadata"]["train_end"] = "2030-01-10"
    if problem == "missing_feature": primary = primary.drop(columns="prior_flip_60")
    if problem == "unknown_stock": primary["symbol"] = "OTHER"
    if problem == "invalid_parity": primary["cutoff_parity"] = 2
    with pytest.raises(ValueError): predict_features(trained, primary)


def test_bundle_roundtrip_and_checksum(tmp_path):
    snapshot = build_snapshot(*inputs())
    trained = bundle(snapshot)
    joblib.dump(trained, tmp_path / "task1_bundle.joblib")
    manifest = dict(trained["metadata"], bundle_sha256=sha256(tmp_path / "task1_bundle.joblib"))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    primary = snapshot.loc[snapshot.symbol.isin(["ADVANC", "KBANK"])]
    pd.testing.assert_frame_equal(predict_features(trained, primary), predict_features(load_bundle(tmp_path), primary))
    with (tmp_path / "task1_bundle.joblib").open("ab") as handle: handle.write(b"changed")
    with pytest.raises(ValueError, match="checksum"): load_bundle(tmp_path)


def test_training_rejects_unpinned_data_before_read(tmp_path):
    path = tmp_path / "not_parquet"
    path.write_text("changed input")
    with pytest.raises(ValueError, match="checksum"):
        read_inputs(path, path, {"features_sha256": "wrong", "daily_sha256": "wrong"})


def test_predict_day_cli_uses_only_prior_labels_and_refuses_overwrite(tmp_path, monkeypatch):
    from src.task1.submission.predict_day import main
    bars, history, daily, date = inputs()
    snapshot = build_snapshot(bars, history, daily, date)
    trained = bundle(snapshot)
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    joblib.dump(trained, bundle_dir / "task1_bundle.joblib")
    manifest = dict(trained["metadata"], bundle_sha256=sha256(bundle_dir / "task1_bundle.joblib"))
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest))
    bars["trade_date"] = date
    bars.to_parquet(tmp_path / "bars.parquet", index=False)
    # Poisoned current-day labels must be filtered before snapshot construction.
    future_history = history.groupby("symbol").tail(1).copy()
    future_history["trade_date"], future_history["target"] = date, 99
    pd.concat([history, future_history]).to_parquet(tmp_path / "history.parquet", index=False)
    future_daily = daily.groupby("symbol").tail(1).copy()
    future_daily["trade_date"], future_daily["close"] = date, -999
    pd.concat([daily, future_daily]).to_parquet(tmp_path / "daily.parquet", index=False)
    output = tmp_path / "predictions.json"
    monkeypatch.setattr("sys.argv", ["predict_day", "--bundle", str(bundle_dir),
        "--bars", str(tmp_path / "bars.parquet"), "--history", str(tmp_path / "history.parquet"),
        "--daily-history", str(tmp_path / "daily.parquet"), "--date", str(date.date()), "--output", str(output)])
    main()
    expected = predict_features(trained, snapshot.loc[snapshot.symbol.isin(["ADVANC", "KBANK"])])
    assert json.loads(output.read_text()) == expected.to_dict("records")
    with pytest.raises(FileExistsError): main()
