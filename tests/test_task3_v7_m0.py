from __future__ import annotations

from datetime import date, time

import numpy as np
import pandas as pd
import pytest

from src.task3.versions7.pipeline.features import FEATURE_NAMES, build_f0
from src.task3.versions7.pipeline.images import ImageSpec, day_window, spectrogram_image
from src.task3.versions7.pipeline.xd import amounts

DAY = "2024-03-01"


def _bars(day: str, rows: list[tuple[str, float, str]]) -> pd.DataFrame:
    start = pd.to_datetime([f"{day} {hm}" for hm, _, _ in rows]).tz_localize("Asia/Bangkok")
    return pd.DataFrame({
        "timestamp": start, "bar_end": start + pd.Timedelta(minutes=1),
        "trade_date": date.fromisoformat(day),
        "open": [p for _, p, _ in rows], "high": [p for _, p, _ in rows],
        "low": [p for _, p, _ in rows], "close": [p for _, p, _ in rows],
        "session": [s for _, _, s in rows], "is_complete": True, "is_set_trading_window": True,
    })


def _session(day: str, first: str, last: str, session: str, price) -> pd.DataFrame:
    minutes = pd.date_range(f"{day} {first}", f"{day} {last}", freq="1min")
    values = price(len(minutes)) if callable(price) else [price] * len(minutes)
    return _bars(day, [(m.strftime("%H:%M"), p, session) for m, p in zip(minutes, values)])


def _full_day(day: str = DAY, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    walk = lambda n: list(100 * np.exp(np.cumsum(rng.normal(0, 0.002, n))))
    return pd.concat([_session(day, "10:00", "12:29", "morning", walk),
                      _session(day, "14:00", "16:29", "afternoon", walk)], ignore_index=True)


@pytest.mark.parametrize("variant,shape", [("raw", (17, 27)), ("A", (17, 27)), ("C", (5, 21))])
def test_image_shapes_follow_e7(variant: str, shape: tuple[int, int]) -> None:
    spec = ImageSpec(variant=variant)
    assert spec.shape == shape
    image = spectrogram_image(day_window(_full_day(), spec).returns, spec)
    assert image.shape == shape and np.isfinite(image).all()


@pytest.mark.parametrize("variant", ["raw", "A", "C"])
def test_image_ends_at_1630_and_ignores_atc_and_next_day(variant: str) -> None:
    spec = ImageSpec(variant=variant)
    day = _full_day()
    base = spectrogram_image(day_window(day, spec).returns, spec)
    atc = _bars(DAY, [("16:39", 999.0, "closing_label")])
    next_day = _full_day("2024-03-04", seed=7)
    noisy = pd.concat([day, atc, next_day], ignore_index=True)
    noisy = noisy[noisy["trade_date"] == date.fromisoformat(DAY)]
    assert np.array_equal(spectrogram_image(day_window(noisy, spec).returns, spec), base)
    assert day_window(day, spec).last_close == pytest.approx(day["close"].iloc[-1])  # the 16:29 bar


def test_no_return_across_lunch_break() -> None:
    day = pd.concat([_session(DAY, "10:00", "12:29", "morning", 100.0),
                     _session(DAY, "14:00", "16:29", "afternoon", 200.0)], ignore_index=True)
    for variant in ("raw", "A", "C"):
        assert not day_window(day, ImageSpec(variant=variant)).returns.any()


def test_variant_c_is_block_mean_returns() -> None:
    # morning: 150 minutes in 30 blocks; afternoon: 150 minutes in 30 blocks
    price = lambda n: list(100 + np.arange(n) * 0.01)
    day = pd.concat([_session(DAY, "10:00", "12:29", "morning", price),
                     _session(DAY, "14:00", "16:29", "afternoon", price)], ignore_index=True)
    win = day_window(day, ImageSpec(variant="C"))
    assert win.n_available == 58 and win.n_pad == 0 and len(win.returns) == 48
    log = np.log(day["close"].to_numpy()[150:]).reshape(30, 5).mean(axis=1)  # afternoon blocks
    assert np.allclose(win.returns[-29:], np.diff(log))


def test_variant_a_is_trailing_five_minute_mean() -> None:
    price = lambda n: list(100 + np.arange(n) ** 1.2 * 0.01)
    day = pd.concat([_session(DAY, "10:00", "12:29", "morning", price),
                     _session(DAY, "14:00", "16:29", "afternoon", price)], ignore_index=True)
    win = day_window(day, ImageSpec(variant="A"))
    log = np.log(day["close"].to_numpy()[150:])
    ma = pd.Series(log).rolling(5, min_periods=1).mean().to_numpy()
    assert np.allclose(win.returns[-149:], np.diff(ma))


def test_short_day_is_left_padded_with_zeros() -> None:
    day = _session(DAY, "16:00", "16:29", "afternoon", lambda n: list(100 + np.arange(n) * 0.1))
    win = day_window(day, ImageSpec(variant="raw"))
    assert win.n_pad == 240 - 29 and not win.returns[:win.n_pad].any()


def test_f0_uses_1630_cutoff_and_atc_jump_from_official_close() -> None:
    days = ["2024-02-28", "2024-02-29", DAY]
    bars = pd.concat([_full_day(d, seed=i) for i, d in enumerate(days)], ignore_index=True)
    trade_dates = [date.fromisoformat(d) for d in days]
    daily = pd.DataFrame({"symbol": "X", "trade_date": trade_dates, "close": [100.0, 101.0, 105.0]})
    f0 = build_f0(bars, daily, "X", time(16, 30))
    last = bars[bars["trade_date"] == trade_dates[-1]]["close"].iloc[-1]
    row = f0.loc[trade_dates[-1]]
    assert list(f0.columns) == FEATURE_NAMES + ["cutoff_price"]
    assert row["cutoff_price"] == pytest.approx(last)
    assert row["atc_jump"] == pytest.approx(np.log(105.0 / last))
    assert row["overnight_gap"] == pytest.approx(last / 101.0 - 1.0)


def _ledger(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["symbol", "xd_date", "dividend_thb", "announce_date", "offset_usable"])


def test_xd_amounts_sum_same_day_and_respect_announcement() -> None:
    origins = [date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6)]
    targets = [date(2024, 3, 5), date(2024, 3, 6), date(2024, 3, 7)]
    ledger = _ledger([
        ("X", date(2024, 3, 5), 2.0, date(2024, 2, 20), True),
        ("X", date(2024, 3, 5), 0.5, date(2024, 2, 20), True),   # same XD day: summed
        ("X", date(2024, 3, 6), 3.0, date(2024, 3, 5), False),   # announced on origin day: not usable
        ("X", date(2024, 3, 7), 1.0, None, False),               # no announcement date
        ("Y", date(2024, 3, 7), 9.0, date(2024, 1, 1), True),    # other symbol
    ])
    out = amounts(ledger, "X", origins, targets)
    assert out["all_thb"].tolist() == [2.5, 3.0, 1.0]
    assert out["offset_thb"].tolist() == [2.5, 0.0, 0.0]
    assert out["flag_mismatch"].tolist() == [False, False, False]


def test_xd_event_off_the_target_grid_raises() -> None:
    ledger = _ledger([("X", date(2024, 3, 6), 1.0, date(2024, 2, 1), True)])
    with pytest.raises(ValueError):
        amounts(ledger, "X", [date(2024, 3, 4), date(2024, 3, 7)], [date(2024, 3, 5), date(2024, 3, 8)])


def test_extension_never_copies_rows_on_or_after_the_boundary(tmp_path) -> None:
    from src.task3.versions7.pipeline.data_extension import extract

    days = [date(2020, 12, 30), date(2021, 1, 4), date(2026, 9, 7)]
    pd.DataFrame({"trade_date": days, "close": [1.0, 2.0, 3.0]}).to_parquet(tmp_path / "src.parquet")
    meta = extract(tmp_path / "src.parquet", date(2021, 1, 4), tmp_path / "out.parquet")
    out = pd.read_parquet(tmp_path / "out.parquet")
    assert meta["rows"] == 1 and meta["end"] == "2020-12-30"
    assert out["close"].tolist() == [1.0]


def test_extension_population_keeps_only_days_where_sources_agree() -> None:
    from src.task3.versions7.pipeline.m0 import extension_population

    days = ["2017-05-03", "2017-05-04", "2017-05-05", "2017-05-08", "2017-05-09", "2017-05-10", "2021-01-04"]
    atc_close = [10.0, 11.0, 12.0, 13.0, 14.0, 99.0, 16.0]
    bars = pd.concat([pd.concat([_session(d, "10:00", "10:05", "morning", 10.0),
                                 _bars(d, [("16:39", c, "closing_label")])]) for d, c in zip(days, atc_close)],
                     ignore_index=True)
    official = {"2017-05-03": 10.0, "2017-05-04": 11.0,  # 2017-05-05 missing from the daily source
                "2017-05-08": 13.0, "2017-05-09": 14.0, "2017-05-10": 15.0, "2021-01-04": 16.0}
    close = pd.Series(official.values(), index=[date.fromisoformat(d) for d in official])
    kept, dropped = extension_population(bars, close, date(2021, 1, 4))
    assert [str(t) for t in kept["origin"]] == ["2017-05-03", "2017-05-08"]
    assert set(dropped) == {"2017-05-04", "2017-05-05", "2017-05-09", "2017-05-10"}
    assert "next session" in dropped["2017-05-04"] and dropped["2017-05-05"] == "no daily close"
    assert "ATC" in dropped["2017-05-09"] and "ATC" in dropped["2017-05-10"]
