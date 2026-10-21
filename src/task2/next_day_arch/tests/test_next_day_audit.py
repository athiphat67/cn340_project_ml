"""Raw-bar mutation checks for both target contracts."""
import pandas as pd
import pytest

from next_day_arch.leakage_audit import audit_raw_symbols
from next_day_arch.target import NEXT_SESSION_TARGET, SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET
from v3_arch.tests.conftest import make_10m_fixture


@pytest.mark.parametrize("symbol", ["KBANK", "ADVANC"])
@pytest.mark.parametrize("target_name", [NEXT_SESSION_TARGET, SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET])
def test_raw_audit_checks_cutoff_lag_and_configured_alignment(symbol, target_name):
    dates = pd.bdate_range("2025-01-02", periods=135).strftime("%Y-%m-%d").tolist()
    raw = {name: make_10m_fixture(name, dates, seed=seed)
           for name, seed in [("KBANK", 11), ("ADVANC", 22)]}
    report = audit_raw_symbols(raw, symbol, target_name=target_name)
    assert report["pass"], report["violations"]
    assert report["target"] == target_name
    assert report["target_alignment"]
    assert report["next_session_alignment"] is (None if target_name == SAME_DAY_TARGET else True)
    assert report["target_close_sensitive"]
    if target_name == NEXT_SESSION_OPEN_CLOSE_TARGET:
        assert report["current_close_target_invariant"]
        assert report["future_open_target_sensitive"]
        assert report["future_close_target_sensitive"]
        assert report["future_price_features_invariant"]
    assert report["post_cutoff_feature_invariant"]
    assert all(report["official_close_visible_next_session_by_source"].values())
