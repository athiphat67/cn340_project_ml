"""Task 3 v8 leakage tests T1, T3, T5, T6 (docs/05_LEAKAGE.md). T2 and T4 arrive with the walk-forward engine in M2.

T1, T3, T6 and the real-file part of T5 read the repo's data and skip when it is absent. T5 also runs on a
fabricated file with rows past the cutoff, so the guard is tested without the data.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.task3.versions8.pipeline import load, splits, store

BLOCKED = date(2026, 9, 5)
HAVE_DATA = load.path("one_min_main").exists() and load.path("futures").exists() and load.path("official_daily").exists()
needs_data = pytest.mark.skipif(not HAVE_DATA, reason="repo data not present")
DELTAS = load.cfg()["deltas"]
OB = load.cfg()["orderbook_known_at_close"]


@pytest.fixture(scope="module")
def world():
    raw, calendar = store.load_raw(load.cfg()["symbols"])
    full = {s: store.build_symbol(raw[s], DELTAS, OB) for s in raw}
    return raw, calendar, full


# ---------------------------------------------------------------- T1: future perturbation

def window(raw: dict, t: date, back: int = 60, fwd: int = 15) -> dict:
    """Raw rows of the sessions [t-back, t+fwd]; windows only need to be longer than the longest lookback (22)."""
    cal = raw["calendar"]
    i = cal.index(t)
    days = set(cal[max(0, i - back): i + fwd + 1])
    lo, hi = min(days), max(days)
    return {**raw,
            "m1": raw["m1"][raw["m1"]["trade_date"].isin(days)].reset_index(drop=True),
            "official": raw["official"][raw["official"]["trade_date"].isin(days)].reset_index(drop=True),
            "setsmart": raw["setsmart"][raw["setsmart"]["trade_date"].isin(days)].reset_index(drop=True),
            "futures": raw["futures"][raw["futures"]["trade_date"].isin(days)].reset_index(drop=True),
            "ledger": raw["ledger"][(raw["ledger"]["xd_date"] >= lo) & (raw["ledger"]["xd_date"] <= hi + timedelta(days=5))].reset_index(drop=True),
            "calendar": [d for d in cal if lo <= d <= hi]}


def perturb_after(raw: dict, t: date, cutoff: str, rng: np.random.Generator) -> dict:
    """Randomise every raw value whose knowledge time is after the cutoff of day t (DATA_SPEC §2)."""
    out = {**raw}
    m1 = raw["m1"].copy()
    late = (m1["trade_date"] > t).to_numpy()
    k = rng.uniform(0.5, 2.0, late.sum())
    for c in ("open", "high", "low", "close"):
        m1.loc[late, c] = m1.loc[late, c].to_numpy() * k
    m1.loc[late, "volume"] = rng.uniform(1e3, 1e7, late.sum())
    out["m1"] = m1[~(late & (rng.random(len(m1)) < 0.2))].reset_index(drop=True)      # and lose a fifth of the later bars
    off = raw["official"].copy()
    late = (off["trade_date"] > t).to_numpy()
    for c in ("open", "high", "low", "close"):
        off.loc[late, c] = off.loc[late, c].to_numpy() * rng.uniform(0.5, 2.0, late.sum())
    out["official"] = off
    led = raw["ledger"].copy()
    late = (led["xd_date"] > t).to_numpy()          # includes the XD of t+1: the features may not use it (only the label does)
    led.loc[late, "dividend_thb"] = led.loc[late, "dividend_thb"].to_numpy() * rng.uniform(2, 9, late.sum())
    out["ledger"] = led
    ss = raw["setsmart"].copy()
    late = (ss["trade_date"] > t).to_numpy()
    for c in ("bid", "offer", "close", "prior"):
        ss.loc[late, c] = ss.loc[late, c].to_numpy() * rng.uniform(0.5, 2.0, late.sum())
    out["setsmart"] = ss
    fut = raw["futures"].copy()
    late = (fut["trade_date"] >= t).to_numpy() if cutoff == "A" else (fut["trade_date"] > t).to_numpy()
    for c in ("fut_1645", "fut_1655", "post_close_logret", "basis", "volume_post"):
        fut.loc[late, c] = fut.loc[late, c].to_numpy() * rng.uniform(0.5, 2.0, late.sum()) + rng.normal(size=late.sum())
    out["futures"] = fut
    return out


def pick_days(full: dict, raw: dict, n_random: int = 5) -> list[date]:
    lab = full["labels"]
    origins = [d for d in lab.index[lab["origin_5"]] if d >= date(2017, 8, 1)]
    rng = np.random.default_rng(340)
    days = list(rng.choice(np.array(origins, dtype=object), n_random, replace=False))
    days += [origins[0], lab.index[lab["origin_y"]].max()]
    for xd in raw["ledger"]["xd_date"]:
        if xd in lab.index and date(2019, 1, 1) <= xd <= date(2026, 6, 1):
            i = list(lab.index).index(xd)
            days += [lab.index[i - 1], xd]                    # the origin whose label day is XD, and the XD day itself
            break
    return sorted(set(days))


@needs_data
@pytest.mark.parametrize("symbol", load.cfg()["symbols"])
def test_T1_features_of_day_t_ignore_everything_after_the_cutoff(world, symbol):
    raw, _, full = world
    rng = np.random.default_rng(1)
    for t in pick_days(full[symbol], raw[symbol]):
        w = window(raw[symbol], t)
        for cutoff in ("A", "B"):
            before = store.build_symbol(w, DELTAS, OB)
            after = store.build_symbol(perturb_after(w, t, cutoff, rng), DELTAS, OB)
            pd.testing.assert_series_equal(before["features"][cutoff].loc[t], after["features"][cutoff].loc[t], check_exact=True,
                                           obj=f"{symbol} {t} cutoff {cutoff}")
            # the perturbation must bite: the label of t (it reads t+1) moves, so an unchanged feature is a real result
            if before["labels"].loc[t, "y_ok"]:
                assert before["labels"].loc[t, "y"] != after["labels"].loc[t, "y"], f"{symbol} {t}: perturbation did not reach the label"


@needs_data
def test_T1_cutoff_B_does_see_the_futures_of_day_t(world):
    """Counter-test: B's fut_post of day t must change when day t's own futures row changes, or the test above proves nothing."""
    raw, _, full = world
    s = load.cfg()["symbols"][0]
    t = date(2024, 6, 10)
    w = window(raw[s], t)
    changed = {**w, "futures": w["futures"].assign(post_close_logret=lambda d: np.where(d["trade_date"] == t, 0.5, d["post_close_logret"]))}
    assert store.build_symbol(changed, DELTAS, OB)["features"]["B"].loc[t, "fut_post"] == 0.5
    assert store.build_symbol(changed, DELTAS, OB)["features"]["A"].equals(store.build_symbol(w, DELTAS, OB)["features"]["A"])


# ---------------------------------------------------------------- T3: split invariants

def test_T3_segments_are_ordered_disjoint_and_end_where_the_dev_data_ends():
    names = list(splits.SEGMENTS)
    for a, b in zip(names, names[1:]):
        assert splits.SEGMENTS[a][1] < splits.SEGMENTS[b][0], f"{a} overlaps {b}"
    assert splits.SEGMENTS["reuse"][1] == load.cfg()["last_origin"]
    assert splits.SEGMENTS["test"][0] == load.cfg()["last_origin"] + timedelta(days=1)
    assert splits.segment(date(2022, 12, 31)) == "select" and splits.segment(date(2023, 1, 2)) == "confirm"
    assert splits.segment(date(2025, 8, 22)) == "confirm" and splits.segment(date(2025, 8, 25)) == "reuse"
    assert splits.segment(date(2026, 9, 4)) == "test"


def test_T3_purge_keeps_label_days_five_sessions_before_the_first_origin_of_the_step():
    cal = [date(2022, 1, 3) + timedelta(days=i) for i in range(40)]
    origins, label_dates = cal[:-1], cal[1:]
    train = splits.train_origins(origins, label_dates, cal, cal[20])
    assert max(label_dates[origins.index(s)] for s in train) == cal[15]
    assert cal[19] not in train and cal[14] in train and cal[15] not in train
    with pytest.raises(ValueError, match="sessions after the calendar start"):   # would wrap to the end of the calendar
        splits.train_origins(origins, label_dates, cal, cal[3])


@needs_data
@pytest.mark.parametrize("symbol", load.cfg()["symbols"])
def test_T3_every_step_of_the_real_label_table_respects_the_purge(world, symbol):
    raw, calendar, full = world
    lab = full[symbol]["labels"]
    origins = [d for d in lab.index[lab["origin_5"]]]
    label_dates = [lab.loc[d, "next_date"] for d in origins]
    assert len(set(origins)) == len(origins)
    assert max(origins) == load.cfg()["last_origin"]
    assert all(splits.segment(d) in ("warmup", "select", "confirm", "reuse") for d in origins), "an origin sits in the test segment"
    assert all(lab.loc[d, "segment"] != "test" for d in lab.index if lab.loc[d, "origin_y"])
    for t0 in origins[50::25] + origins[-3:]:
        train = splits.train_origins(origins, label_dates, calendar, t0)
        cut = calendar[calendar.index(t0) - splits.PURGE]
        assert train and max(lab.loc[s, "next_date"] for s in train) <= cut
        assert all(s < t0 for s in train) and t0 not in train
        assert not set(train) & {d for d in origins if d >= t0}


# ---------------------------------------------------------------- T5: data window guard

def test_T5_loader_cuts_rows_in_the_blocked_window_of_a_fabricated_file(tmp_path, monkeypatch):
    days = [date(2026, 9, 3), date(2026, 9, 4), date(2026, 9, 7), date(2026, 9, 10)]
    ts = pd.to_datetime([f"{d} 10:00" for d in days]).tz_localize("Asia/Bangkok")
    t = pa.table({"timestamp": pa.array(ts), "trade_date": pa.array(days, pa.date32()), "is_complete": [True] * 4,
                  "session": ["morning"] * 4, "open": pa.array([1] * 4, pa.decimal128(38, 15)), "high": pa.array([1] * 4, pa.decimal128(38, 15)),
                  "low": pa.array([1] * 4, pa.decimal128(38, 15)), "close": pa.array([1] * 4, pa.decimal128(38, 15)),
                  "volume": pa.array([1] * 4, pa.decimal128(38, 6))})
    pq.write_table(t, tmp_path / "ZZZ_1M_20260903_20260910.parquet")
    monkeypatch.setattr(load, "path", lambda key: tmp_path if key == "one_min_peers" else tmp_path / "none")
    monkeypatch.setattr(load, "ROOT", tmp_path)
    df = load.load_1m("ZZZ")
    assert list(df["trade_date"]) == [date(2026, 9, 3), date(2026, 9, 4)]
    assert load.WINDOWS["1m:ZZZ"]["rows_cut"] == 2
    for bad in (date(2026, 9, 5), date(2026, 9, 7), date(2026, 9, 10)):
        with pytest.raises(ValueError, match="blocked"):
            load.load_1m("ZZZ", end=bad)
    assert load.load_1m("ZZZ", end=date(2026, 9, 3))["trade_date"].max() == date(2026, 9, 3)


@needs_data
def test_T5_every_real_source_stops_before_2026_09_05_and_the_origin_table_ends_on_09_03(world):
    raw, _, full = world
    for s in load.cfg()["symbols"]:
        for name in ("m1", "official", "setsmart", "futures"):
            col = "trade_date"
            assert raw[s][name][col].max() < BLOCKED, f"{s} {name}"
        assert raw[s]["ledger"]["xd_date"].max() < BLOCKED
        assert full[s]["labels"].index.max() < BLOCKED
        assert full[s]["labels"].index[full[s]["labels"]["origin_y"]].max() == date(2026, 9, 3)
    for peer in load.cfg()["peers_main"] + load.cfg()["peers_tertiary"]:
        assert load.load_1m(peer)["trade_date"].max() < BLOCKED
    tertiary = [w for k, w in load.WINDOWS.items() if k.startswith("1m:") and k[3:] in load.cfg()["peers_tertiary"]]
    assert tertiary and all(w["rows_cut"] > 0 for w in tertiary), "S8 files run to 2026-09-10 so the cut must have removed rows"
    with pytest.raises(ValueError, match="blocked"):
        load.load_1m(load.cfg()["peers_tertiary"][0], end=date(2026, 9, 10))
    assert load.load_calendar_2021()[-1] < BLOCKED and all(w["last"] < str(BLOCKED) for k, w in load.WINDOWS.items() if "last" in w)


# ---------------------------------------------------------------- T6: timing of external fields

@needs_data
def test_T6_fut_post_comes_from_the_bar_starting_16_45_and_no_futures_bar_starts_later():
    fut = load.load_futures_bars(30)
    start = fut["bar_start"]
    hm = start.dt.strftime("%H:%M")
    assert hm.max() <= "16:45", "a futures bar starts after 16:45: TFEX is open past 16:55?"
    last = fut[hm == "16:45"].set_index("trade_date")["close"]
    before = fut[hm == "16:15"].set_index("trade_date")["close"]          # bar 16:15-16:45
    daily = load.load_futures_daily(30).set_index("trade_date")
    both = daily.join(pd.concat([before.rename("b"), last.rename("a")], axis=1), how="inner")
    assert len(both) == len(daily)
    np.testing.assert_allclose(both["fut_1655"], both["a"])
    np.testing.assert_allclose(both["fut_1645"], both["b"])
    np.testing.assert_allclose(both["post_close_logret"], np.log(both["a"] / both["b"]))
    assert load.cfg()["blocked_from"] > both.index.max()


@needs_data
def test_T6_cutoff_A_has_no_futures_column_and_B_adds_exactly_fut_post(world):
    _, _, full = world
    for s, built in full.items():
        a, b = built["features"]["A"], built["features"]["B"]
        assert not [c for c in a.columns if "fut" in c or "post_close" in c or "basis" in c]
        assert set(b.columns) - set(a.columns) == {"fut_post"} and set(a.columns) <= set(b.columns)
        assert a.equals(b[a.columns])
        daily = load.load_futures_daily(30).set_index("trade_date")["post_close_logret"]
        ok = b["fut_post"].notna()
        np.testing.assert_allclose(b.loc[ok, "fut_post"], daily.reindex(b.index[ok]))   # same day t, never t+1
