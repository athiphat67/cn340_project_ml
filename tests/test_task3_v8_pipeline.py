"""Unit tests for the v8 bars, labels and features on tiny synthetic data (no repo data needed)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import bars, features, labels


def m1_day(day: date, am_prices: dict[str, float], pm_prices: dict[str, float], atc: float | None, pm_open: str = "14:30") -> pd.DataFrame:
    """1m bars of one day. `am_prices`/`pm_prices` map 'HH:MM' -> close; open = high = low = close except the first bar."""
    rows = []
    for half, prices in (("am", am_prices), ("pm", pm_prices)):
        for hm, px in prices.items():
            session = "morning" if half == "am" else ("intermission" if hm < pm_open and hm < "14:00" else "afternoon")
            rows.append((hm, session, px))
    if atc is not None:
        rows.append(("16:37", "closing_label", atc))
    out = pd.DataFrame(rows, columns=["hm", "session", "close"])
    out["timestamp"] = pd.to_datetime([f"{day} {h}" for h in out["hm"]]).tz_localize("Asia/Bangkok")
    out["open"] = out["high"] = out["low"] = out["close"]
    out["volume"] = 1000.0
    out["trade_date"] = day
    out["symbol"] = "X"
    return out[["symbol", "timestamp", "trade_date", "session", "open", "high", "low", "close", "volume"]]


def test_pre_open_bars_join_the_first_bucket_and_buckets_do_not_cross_lunch():
    day = date(2022, 6, 6)   # afternoon nominal open 14:30
    m1 = m1_day(day, {"09:57": 100.0, "10:00": 101.0, "10:04": 102.0, "10:05": 103.0, "12:29": 104.0},
                {"14:27": 104.0, "14:30": 105.0, "16:29": 106.0}, atc=106.0)
    b = bars.build_bars(m1, 5)
    assert list(b["bucket"]) == [600, 605, 745, 870, 985]           # 09:57 folded into the 10:00 bucket
    assert list(b["n_1m"]) == [3, 1, 1, 2, 1]
    assert b["ret"].notna().all()
    assert np.isclose(b.loc[1, "ret"], np.log(103 / 102))


def test_first_bar_of_each_half_returns_open_to_close():
    m1 = m1_day(date(2022, 6, 6), {"10:00": 101.0, "10:05": 102.0}, {"14:30": 95.0, "14:35": 96.0}, atc=96.0)
    m1.loc[0, "open"], m1.loc[2, "open"] = 100.0, 94.0             # opening auction prices of the morning and the afternoon
    b = bars.build_bars(m1, 5)
    assert np.allclose(b["ret"], [np.log(101 / 100), np.log(102 / 101), np.log(95 / 94), np.log(96 / 95)])
    f = bars.day_facts(m1, [5])
    assert np.isclose(f["rv_5"].iloc[0], (b["ret"] ** 2).sum())   # the lunch gap 101 -> 94 stays out


def test_afternoon_nominal_open_moves_on_2024_03_25():
    old = m1_day(date(2024, 3, 22), {"10:00": 1.0}, {"14:30": 1.0, "14:35": 1.0}, atc=1.0)
    new = m1_day(date(2024, 3, 25), {"10:00": 1.0}, {"13:57": 1.0, "14:00": 1.0, "14:05": 1.0}, atc=1.0)
    assert list(bars.build_bars(old, 5).query("half == 'pm'")["bucket"]) == [870, 875]
    assert list(bars.build_bars(new, 5).query("half == 'pm'")["bucket"]) == [840, 845]


def test_day_facts_realized_variance_skips_lunch_and_atc():
    m1 = m1_day(date(2022, 6, 6), {"10:00": 100.0, "10:01": 101.0}, {"14:30": 90.0, "14:31": 91.0}, atc=200.0)
    f = bars.day_facts(m1, [1])
    assert np.isclose(f.loc[date(2022, 6, 6), "rv_1"], np.log(101 / 100) ** 2 + np.log(91 / 90) ** 2)
    assert f.loc[date(2022, 6, 6), "atc_close"] == 200.0 and f.loc[date(2022, 6, 6), "P_last"] == 91.0
    assert np.isclose(f.loc[date(2022, 6, 6), "r_lunch"], np.log(90 / 101))


def _base(closes, divs=None, opens=None):
    idx = pd.to_datetime([f"2022-06-{d:02d}" for d in range(1, len(closes) + 1)]).date
    n = len(closes)
    b = pd.DataFrame({"C": closes, "O": opens or closes, "P_last": closes, "H": np.array(closes) * 1.01, "L": np.array(closes) * 0.99,
                      "D": divs or [0.0] * n, "rv_5": [1e-4] * n, "volume_cont": [1e6] * n, "day_ok": True, "cont_ok": True,
                      "has_1m": True, "has_am": True, "has_pm": True, "atc_close": closes, "atc_match": True}, index=idx)
    b.index.name = "trade_date"
    return b


def test_label_adds_the_dividend_back_on_the_xd_day_and_v_uses_next_open():
    base = _base([100.0, 98.0, 99.0], divs=[0.0, 2.0, 0.0], opens=[100.0, 98.0, 99.0])
    lab = labels.add_labels(base, [5])
    assert np.isclose(lab["y"].iloc[0], np.log((98 + 2) / 100)) and np.isclose(lab["y"].iloc[1], np.log(99 / 98))
    assert np.isnan(lab["y"].iloc[2])                                  # no t+1 -> no label, never a guess
    assert np.isclose(lab["v_5"].iloc[0], np.log((98 + 2) / 100) ** 2 + 1e-4)
    assert lab["y_ok"].tolist() == [True, True, False]


def test_features_return_across_xd_matches_the_label_convention_and_looks_back_only():
    closes = [100.0 + i for i in range(30)]
    divs = [0.0] * 30
    divs[10] = 3.0
    base = _base(closes, divs)
    f = features.n0(base, 5)
    assert np.isclose(f["r_cc"].iloc[10], np.log((closes[10] + 3.0) / closes[9]))
    assert np.isclose(f["r_5d"].iloc[12], f["r_cc"].iloc[8:13].sum())
    assert f["lrv_m"].iloc[:21].isna().all() and f["lrv_m"].iloc[21:].notna().all()
    assert f["vol_z"].iloc[:20].isna().all()
    changed = base.copy()
    changed.iloc[20:, changed.columns.get_loc("C")] *= 3        # alter the future of day 15
    assert features.n0(changed, 5).iloc[:20].equals(f.iloc[:20])  # nothing before it moves

