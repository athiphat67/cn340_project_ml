import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from task2.session_cnn.predict_live import (
    CANDIDATES, decision_times, history_dates, load_checkpoint, load_manifest, observed_snapshot, predict,
)


DEVICE = torch.device("cpu")
DATE = "2025-06-30"
CALENDAR = pd.Series(pd.bdate_range(end=DATE, periods=21).strftime("%Y-%m-%d"))


def bars(symbol, blocks):
    timestamps = pd.DatetimeIndex([
        stamp
        for day, start, length in blocks
        for stamp in pd.date_range(f"{day} {start}", periods=length, freq="min", tz="Asia/Bangkok")
    ])
    price = 100 + np.arange(len(timestamps), dtype=float) * .01
    return pd.DataFrame({
        "symbol": symbol,
        "timestamp": timestamps.map(lambda t: t.isoformat()),
        "bar_end": (timestamps + pd.Timedelta(minutes=1)).map(lambda t: t.isoformat()),
        "available_at": (timestamps + pd.Timedelta(minutes=1)).map(lambda t: t.isoformat()),
        "open": price, "high": price + .03, "low": price - .01, "close": price + .02,
        "is_complete": True, "is_imputed": False,
    })


def test_live_snapshot_excludes_late_future_imputed_and_incomplete_bars():
    snapshot = bars("ADVANC", [(DATE, "14:23", 7)])
    snapshot.loc[1, "is_complete"] = False
    snapshot.loc[2, "is_imputed"] = True
    snapshot.loc[4, "available_at"] = f"{DATE}T14:29:15+07:00"
    cutoff = pd.Timestamp(f"{DATE} 14:29", tz="Asia/Bangkok")
    result = observed_snapshot(snapshot, "ADVANC", CALENDAR.to_numpy(), cutoff)
    assert result.index.tolist() == [0, 3, 5]
    with pytest.raises(ValueError, match="duplicate"):
        observed_snapshot(pd.concat([snapshot, snapshot.iloc[:1]], ignore_index=True),
                          "ADVANC", CALENDAR.to_numpy(), cutoff)


def test_retrospective_receipt_window_does_not_move_event_cutoff():
    snapshot = bars("ADVANC", [(DATE, "09:10", 1), (DATE, "09:20", 1)])
    snapshot["available_at"] = f"{DATE}T10:00:00+07:00"
    cutoff = pd.Timestamp(f"{DATE} 09:20", tz="Asia/Bangkok")
    assert observed_snapshot(snapshot, "ADVANC", CALENDAR.to_numpy(), cutoff).empty
    replay = observed_snapshot(snapshot, "ADVANC", CALENDAR.to_numpy(), cutoff,
        availability_cutoff=pd.Timestamp("2025-07-01T00:00:00+07:00"))
    assert replay.timestamp.tolist() == [f"{DATE}T09:10:00+07:00"]


def test_calendar_and_time_validation_rejects_unsafe_requests():
    manifest = load_manifest("ADVANC")
    assert history_dates(CALENDAR, DATE)[-2] == "2025-06-27"
    with pytest.raises(ValueError, match="scheduled target"):
        history_dates(CALENDAR, "2025-06-29")
    with pytest.raises(ValueError, match="between"):
        decision_times(manifest, DATE, "afternoon", f"{DATE}T14:30:00+07:00")
    with pytest.raises(ValueError, match="timezone-aware"):
        decision_times(manifest, DATE, "afternoon", f"{DATE}T14:29:00")


@pytest.mark.parametrize("symbol", ["ADVANC", "KBANK"])
def test_packaged_checkpoints_load_with_manifest_hashes(symbol):
    manifest = load_manifest(symbol)
    for name, digest in manifest["checkpoint_sha256"].items():
        _, state = load_checkpoint(CANDIDATES / symbol / name, digest, DEVICE)
        assert state["mean"].shape[1] == len(manifest["channels"])
        with pytest.raises(ValueError, match="hash mismatch"):
            load_checkpoint(CANDIDATES / symbol / name, "0" * 64, DEVICE)


def test_advanc_uses_previous_scheduled_session_and_ignores_future_values():
    snapshot = bars("ADVANC", [("2025-06-27", "14:30", 120), (DATE, "10:00", 2)])
    args = {"date": DATE, "session": "morning", "as_of": f"{DATE}T09:59:00+07:00", "device": DEVICE}
    result = predict(snapshot, CALENDAR, load_manifest("ADVANC"), **args)
    assert result["status"] == "forecast" and result["threshold"] == .5
    snapshot.loc[snapshot.timestamp.str.startswith(DATE), "close"] = 900.
    assert predict(snapshot, CALENDAR, load_manifest("ADVANC"), **args) == result
    snapshot.loc[119, "available_at"] = f"{DATE}T10:00:00+07:00"
    assert predict(snapshot, CALENDAR, load_manifest("ADVANC"), **args)["status"] == "no_signal"


def test_kbank_fallback_keeps_its_frozen_threshold_and_missing_signal_behavior():
    snapshot = bars("KBANK", [(DATE, "14:00", 30)])
    manifest = load_manifest("KBANK")
    args = {"date": DATE, "session": "afternoon", "as_of": f"{DATE}T14:29:00+07:00", "device": DEVICE}
    result = predict(snapshot, CALENDAR, manifest, **args)
    assert result["status"] == "forecast" and result["input"] == "afternoon_fallback"
    assert result["threshold"] == manifest["fallback_afternoon_threshold"]
    assert predict(snapshot.iloc[:23], CALENDAR, manifest, **args)["status"] == "no_signal"



def test_no_bars_before_cutoff_is_an_explicit_missing_signal():
    snapshot = bars("KBANK", [(DATE, "14:29", 1)])
    result = predict(snapshot, CALENDAR, load_manifest("KBANK"), date=DATE, session="afternoon",
                     as_of=f"{DATE}T14:29:00+07:00", device=DEVICE)
    assert result["status"] == "no_signal"
    assert result["decision"] is None
