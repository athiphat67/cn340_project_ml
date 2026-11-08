"""Join the four cutoff-safe maps to exact session endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..build_session_stft import SYMBOLS


@dataclass
class Group:
    symbol: str
    session: str
    endpoints: pd.DataFrame
    dates: np.ndarray
    target: np.ndarray
    inputs: dict[str, np.ndarray]


def input_paths(root: Path, config: dict) -> dict[str, tuple[Path, Path, Path]]:
    folders = {name: root / path for name, path in config["inputs"].items()}
    paths = {}
    for symbol in SYMBOLS:
        masters = sorted(folders["masters"].glob(f"{symbol}_1M_*.csv"))
        if len(masters) != 1:
            raise ValueError(f"Expected one M1 master for {symbol}")
        paths[symbol] = (masters[0], folders["baseline"] / f"{symbol}.npz", folders["alternatives"] / f"{symbol}.npz")
    return paths


def endpoint_prices(bars: pd.DataFrame, session: dict, calendar: np.ndarray) -> pd.DataFrame:
    """Return exact open and close records, leaving missing endpoints as NaN."""
    start = bars["timestamp"].str.slice(11, 16)
    end = bars["bar_end"].str.slice(11, 16)
    day = bars["timestamp"].str.slice(0, 10)
    entry_end = (pd.Timestamp(f"2000-01-01 {session['entry']}") + pd.Timedelta(minutes=1)).strftime("%H:%M")
    exit_start = (pd.Timestamp(f"2000-01-01 {session['exit']}") - pd.Timedelta(minutes=1)).strftime("%H:%M")
    completed = bars["is_complete"] & day.eq(bars["bar_end"].str.slice(0, 10))
    on_grid = bars["timestamp"].str.slice(16).eq(":00+07:00") & bars["bar_end"].str.slice(16).eq(":00+07:00")
    openings = completed & on_grid & start.eq(session["entry"]) & end.eq(entry_end)
    closings = completed & on_grid & start.eq(exit_start) & end.eq(session["exit"])
    prices = pd.DataFrame({
        "open": bars.loc[openings, "open"].set_axis(day[openings]),
        "close": bars.loc[closings, "close"].set_axis(day[closings]),
    }).reindex(calendar)
    observed = prices.to_numpy()
    observed = observed[~np.isnan(observed)]
    if not np.isfinite(observed).all() or (observed <= 0).any():
        raise ValueError("Observed endpoint prices must be finite and positive")
    return prices


def load_groups(paths: dict[str, tuple[Path, Path, Path]], config: dict) -> tuple[np.ndarray, list[Group]]:
    calendar = None
    groups = []
    for symbol, (master, baseline, alternatives) in paths.items():
        with np.load(baseline, allow_pickle=False) as base, np.load(alternatives, allow_pickle=False) as alt:
            for key in ("date", "target_session", "cutoff", "frame_end", "observed_close", "skipped_date", "skipped_session"):
                np.testing.assert_array_equal(base[key], alt[key], err_msg=f"{symbol}: {key}")
            for archive in (base, alt):
                if archive["source_file"].item() != master.name or archive["symbol"].item() != symbol:
                    raise ValueError(f"{symbol}: archive source does not match the M1 master")
            date, session = base["date"], base["target_session"]
            keys = list(zip(date.tolist(), session.tolist(), strict=True))
            if len(set(keys)) != len(keys):
                raise ValueError(f"{symbol}: duplicate feature dates and sessions")
            dates = np.union1d(date, base["skipped_date"])
            if calendar is not None:
                np.testing.assert_array_equal(calendar, dates, err_msg="Feature archives have different trading calendars")
            calendar = dates
            features = {name: (base if name == "power" else alt)[name] for name in config["representations"]}
            expected = {"power": (1, 17, 9), "signed_stft": (2, 17, 9), "split_stft": (2, 17, 9), "signed_cwt": (2, 16, 96)}
            for name, array in features.items():
                if array.shape != (len(date), *expected[name]) or array.dtype != np.float32 or not np.isfinite(array).all():
                    raise ValueError(f"{symbol}: invalid {name} feature tensor")
            cutoffs, frame_ends = base["cutoff"], base["frame_end"]
            if (frame_ends > cutoffs[:, None]).any():
                raise ValueError(f"{symbol}: frame after prediction cutoff")

        bars = pd.read_csv(master, usecols=["timestamp", "bar_end", "open", "close", "symbol", "is_complete"],
                           dtype={"is_complete": bool})
        if not bars["symbol"].eq(symbol).all():
            raise ValueError(f"Unexpected symbol in {master}")
        for name, definition in config["sessions"].items():
            prices = endpoint_prices(bars, definition, calendar)
            rows = np.flatnonzero(session == name)
            row_dates = date[rows]
            expected_cutoffs = [f"{day}T{definition['cutoff']}:00+07:00" for day in row_dates]
            np.testing.assert_array_equal(cutoffs[rows], expected_cutoffs)
            if name == "morning":
                prior = np.searchsorted(calendar, row_dates) - 1
                if (prior < 0).any():
                    raise ValueError("Morning history requires the preceding trading date")
                expected_ends = [f"{day}T16:30:00+07:00" for day in calendar[prior]]
            else:
                expected_ends = [f"{day}T12:30:00+07:00" for day in row_dates]
            np.testing.assert_array_equal(frame_ends[rows, -1], expected_ends)
            aligned = prices.loc[row_dates]
            labeled = aligned.notna().all(axis=1).to_numpy()
            target = (aligned["close"] > aligned["open"]).to_numpy()[labeled].astype(np.int64)
            groups.append(Group(symbol, name, prices, row_dates[labeled], target,
                                {key: array[rows[labeled]] for key, array in features.items()}))
    assert calendar is not None
    return calendar, groups
