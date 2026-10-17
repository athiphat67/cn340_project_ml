from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.task3.versions6.pipeline.images import ImageSpec, day_window, spectrogram_image

SPEC = ImageSpec()


def _bars(day: str, rows: list[tuple[str, float, str]]) -> pd.DataFrame:
    start = pd.to_datetime([f"{day} {hm}" for hm, _, _ in rows]).tz_localize("Asia/Bangkok")
    return pd.DataFrame({
        "timestamp": start,
        "bar_end": start + pd.Timedelta(minutes=1),
        "close": [price for _, price, _ in rows],
        "session": [session for _, _, session in rows],
        "is_complete": True,
        "is_set_trading_window": True,
    })


def _session(day: str, first: str, last: str, session: str, prices) -> pd.DataFrame:
    minutes = pd.date_range(f"{day} {first}", f"{day} {last}", freq="1min")
    values = prices(len(minutes)) if callable(prices) else [prices] * len(minutes)
    return _bars(day, [(m.strftime("%H:%M"), p, session) for m, p in zip(minutes, values)])


def _full_day(day: str = "2024-03-01", seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    walk = lambda n: list(100 * np.exp(np.cumsum(rng.normal(0, 0.002, n))))
    return pd.concat([
        _session(day, "10:00", "12:29", "morning", walk),
        _session(day, "14:00", "15:58", "afternoon", walk),
    ], ignore_index=True)


def test_image_shape_is_17_by_27() -> None:
    assert SPEC.shape == (17, 27)
    image = spectrogram_image(day_window(_full_day(), SPEC).returns, SPEC)
    assert image.shape == (17, 27)
    assert np.isfinite(image).all()


def test_image_ignores_bars_after_cutoff_and_next_day() -> None:
    day = _full_day()
    base = spectrogram_image(day_window(day, SPEC).returns, SPEC)
    late = _session("2024-03-01", "15:59", "16:29", "afternoon", 999.0)
    next_day = _full_day("2024-03-04", seed=7)
    noisy = pd.concat([day, late, next_day], ignore_index=True)
    noisy = noisy[noisy["timestamp"].dt.date == pd.Timestamp("2024-03-01").date()]
    assert np.array_equal(spectrogram_image(day_window(noisy, SPEC).returns, SPEC), base)
    incomplete = day.copy()
    incomplete.loc[incomplete.index[-1], ["close", "is_complete"]] = [999.0, False]
    assert day_window(incomplete, SPEC).last_close != 999.0


def test_no_return_across_lunch_break() -> None:
    day = pd.concat([
        _session("2024-03-01", "10:00", "12:29", "morning", 100.0),
        _session("2024-03-01", "14:00", "15:58", "afternoon", 110.0),
    ], ignore_index=True)
    window = day_window(day, SPEC)
    assert np.all(window.returns == 0.0)
    assert window.last_close == 110.0


def test_missing_minutes_carry_previous_close_and_grid_reaches_cutoff() -> None:
    day = pd.concat([
        _session("2024-03-01", "10:00", "12:29", "morning", 100.0),
        _bars("2024-03-01", [("14:00", 100.0, "afternoon"), ("14:10", 101.0, "afternoon")]),
    ], ignore_index=True)
    window = day_window(day, SPEC)
    # 14:01-14:09 and 14:11-15:58 have no bar; only 14:10 moves the price.
    assert window.filled_minutes == 9 + 108
    assert np.count_nonzero(window.returns) == 1
    assert window.returns[-(15 * 60 + 58 - (14 * 60 + 10)) - 1] == pytest.approx(np.log(1.01))
    assert window.last_close == 101.0


def test_short_day_is_left_padded_with_zeros() -> None:
    day = _session("2024-03-01", "14:00", "15:58", "afternoon", lambda n: list(100 + np.arange(n) * 0.5))
    window = day_window(day, SPEC)
    assert window.n_available == 118
    assert window.n_pad == SPEC.window - 118
    assert np.all(window.returns[: window.n_pad] == 0.0)
    assert np.all(window.returns[window.n_pad:] > 0.0)


def test_direction_row_keeps_sign_that_power_drops() -> None:
    up = np.full(SPEC.window, 0.001)
    down = -up
    image_up, image_down = spectrogram_image(up, SPEC), spectrogram_image(down, SPEC)
    assert np.all(image_up[0] > 0) and np.all(image_down[0] < 0)
    assert np.allclose(image_up[1:], image_down[1:])
