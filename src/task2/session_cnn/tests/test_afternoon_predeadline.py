"""Protect afternoon feature availability and the 13:00 submission boundary."""

import hashlib
import json

import numpy as np
import pandas as pd
import pytest
import torch

from src.task2.session_cnn.afternoon_morning_1259 import load_contract, morning_features, predict_afternoon
from src.task2.session_cnn.predict_live import observed_snapshot
from src.task2.session_cnn.tests.test_live_golden_cases import build_fixture, load_goldens
from src.task2.session_cnn.train_afternoon_predeadline import fit_and_score, fit_weights


@pytest.fixture(params=["ADVANC", "KBANK"])
def afternoon_case(request):
    golden = load_goldens()
    case = next(case for case in golden["cases"]
                if case["symbol"] == request.param and case["id"].endswith("_afternoon")
                and case["fixture"] == "full")
    bars, _ = build_fixture(golden, case)
    return bars, case["symbol"], case["date"]


def test_only_morning_bars_reach_inputs(afternoon_case):
    bars, symbol, date = afternoon_case
    contract = load_contract()
    cutoff = pd.Timestamp(f"{date}T12:59:00+07:00")
    observed = observed_snapshot(bars, symbol, np.asarray([date]), cutoff)
    spectrum, context = morning_features(observed, symbol, date, contract)
    assert spectrum.shape == (1, contract["models"][symbol]["channels"], 17, 9)
    morning = bars.loc[bars["timestamp"].str.startswith(date) & bars["bar_end"].str[11:16].le("12:30")]
    np.testing.assert_allclose(context.iloc[0], [
        np.log(morning["close"].iloc[-1] / morning["open"].iloc[0]),
        np.linalg.norm(np.diff(np.log(morning["close"]))),
    ])
    bars.loc[bars["timestamp"].str[11:16].ge("14:00"), "close"] = 999
    amended = observed_snapshot(bars, symbol, np.asarray([date]), cutoff)
    new_spectrum, new_context = morning_features(amended, symbol, date, contract)
    np.testing.assert_array_equal(spectrum, new_spectrum)
    pd.testing.assert_frame_equal(context, new_context)


@pytest.mark.parametrize("as_of", ["12:58:59+07:00", "13:00:00+07:00", "06:00:00+00:00", "12:59:00"])
def test_rejects_early_late_or_naive_as_of(as_of):
    with pytest.raises(ValueError, match="12:59"):
        predict_afternoon(None, symbol="ADVANC", date="2025-06-30", as_of=f"2025-06-30T{as_of}",
                          device=torch.device("cpu"))


def test_holding_loss_cannot_use_a_future_open():
    fit = pd.DataFrame({"session_return": [-.01, .01, -.03, .02], "holding_return": [-.01, .01, -.01, .99],
                        "holding_resolves_on": ["2025-06-25", "2025-06-26", "2025-06-27", "2025-06-30"]})
    cfg = load_contract()["training"]
    before = fit_weights(fit, "2025-06-30", "KBANK", cfg)
    fit.loc[3, "holding_return"] = -999
    after = fit_weights(fit, "2025-06-30", "KBANK", cfg)
    for left, right in zip(before, after, strict=True):
        np.testing.assert_array_equal(left, right)
    assert not before[-1][-1]


def test_checkpoint_roundtrip_and_no_fallback(afternoon_case, tmp_path):
    bars, symbol, date = afternoon_case
    contract = load_contract()
    device = torch.device("cpu")
    as_of = f"{date}T12:59:30+07:00"
    observed = observed_snapshot(bars, symbol, np.asarray([date]), pd.Timestamp(as_of))
    spectrum, context = morning_features(observed, symbol, date, contract)
    training_contract = {**contract, "training": {**contract["training"], "epochs": 1}}
    dates = ["2025-06-25", "2025-06-26", "2025-06-27", date]
    slots = pd.DataFrame({"feature_row": np.arange(4), "session_return": [-.01, .01, -.01, np.nan],
                          "holding_return": [-.01, .01, .01, np.nan],
                          "holding_resolves_on": [*dates[1:], None]}, index=dates)
    spectra = np.repeat(spectrum, 4, axis=0)
    contexts = np.repeat(context.to_numpy(), 4, axis=0)
    scores, states, n_fit = fit_and_score(slots, spectra, contexts, symbol=symbol, start=date, stop=None,
                                         contract=training_contract, device=device)
    assert n_fit == 3 and list(scores.index) == [date]
    checksums = {}
    for state in states:
        path = tmp_path / f"{state['seed']}.pt"
        torch.save(state, path)
        checksums[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"contract": contract, "models": {symbol: {"candidate": "test", "checkpoint_sha256": checksums}}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    args = dict(symbol=symbol, date=date, as_of=as_of, device=device, artifacts=tmp_path)
    result = predict_afternoon(bars, **args)
    assert result["status"] == "forecast" and result["target_kind"] == "m1_bar_proxy"
    assert result["score_up"] == pytest.approx(scores.loc[date], abs=1e-6)
    assert result["submit_before"] == f"{date}T13:00:00+07:00"
    bars.loc[bars["timestamp"].str[11:16].ge("14:00"), "close"] = 999
    assert predict_afternoon(bars, **args) == result
    afternoon_only = bars.loc[bars["timestamp"].str.startswith(date) & bars["timestamp"].str[11:16].ge("14:00")]
    assert predict_afternoon(afternoon_only, **args)["status"] == "no_signal"
    bars.loc[bars["bar_end"].eq(f"{date}T12:30:00+07:00"), "available_at"] = f"{date}T12:59:15+07:00"
    missing = predict_afternoon(bars, **args)
    assert missing["status"] == "no_signal" and missing["decision"] is None
