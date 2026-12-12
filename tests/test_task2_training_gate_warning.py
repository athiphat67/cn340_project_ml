"""Task2 morning warns only when real bars alone would fail the vendored training gate."""

from types import SimpleNamespace

import pandas as pd

from src.live_fetcher.prediction import batch_e_adapters as adapters

CONTEXT = SimpleNamespace(inference_start_at=pd.Timestamp("2026-12-09T09:20:00+07:00"),
                          receipt_cutoff_at=pd.Timestamp("2026-12-09T09:20:00+07:00"))


class InsufficientHistory(Exception):
    pass


def _prepared(monkeypatch, failure=None, observed_rows=1):
    def session_returns(*_, **__):
        if failure:
            raise failure
    build = SimpleNamespace(TIMEZONE="Asia/Bangkok", Settings=lambda **kw: kw, session_returns=session_returns)
    monkeypatch.setattr(adapters.importlib, "import_module", lambda name: build)
    observed = pd.DataFrame({"bar_end": ["2026-12-08T16:30:00+07:00"] * observed_rows,
                             "close": [100.0] * observed_rows})
    module = SimpleNamespace(
        decision_times=lambda *_: (pd.Timestamp("2026-12-09T09:20:00+07:00"), None),
        history_dates=lambda *_: ["2026-12-08", "2026-12-09"],
        observed_snapshot=lambda *_, **__: observed)
    manifest = {"symbol": "KBANK", "spectrogram": {},
                "label_and_execution_sessions": {"afternoon": {"entry": "14:00", "exit": "16:30"}}}
    return {"module": module, "manifest": manifest, "day": "2026-12-09", "calendar": None,
            "real_bars": pd.DataFrame(), "filled_count": 3}


def test_no_warning_when_real_bars_pass_the_gate(monkeypatch):
    assert adapters._training_gate_warning(_prepared(monkeypatch), CONTEXT) is None


def test_warning_names_the_failed_gate(monkeypatch):
    prepared = _prepared(monkeypatch, InsufficientHistory("missing lookback endpoint"))
    assert adapters._training_gate_warning(prepared, CONTEXT) == "outside_training_gate:missing_lookback_endpoint"


def test_no_filled_bars_means_no_check(monkeypatch):
    prepared = _prepared(monkeypatch, InsufficientHistory("x"))
    prepared["filled_count"] = 0
    assert adapters._training_gate_warning(prepared, CONTEXT) is None


def test_check_error_is_reported_not_raised(monkeypatch):
    prepared = _prepared(monkeypatch, KeyError("bounds"))
    assert adapters._training_gate_warning(prepared, CONTEXT) == "training_gate_check_unavailable:KeyError"


def test_no_real_bars_in_window(monkeypatch):
    prepared = _prepared(monkeypatch, observed_rows=0)
    assert adapters._training_gate_warning(prepared, CONTEXT) == "outside_training_gate:no_observed_bars"
