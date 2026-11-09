"""Build cutoff-safe M1 spectrograms with `python -m src.task2.build_session_stft`.

The inputs are the ADVANC and KBANK M1 master CSVs. Each archive contains
features and timing metadata keyed by prediction date and session.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd


SYMBOLS = ("ADVANC", "KBANK")
TIMEZONE = "Asia/Bangkok"
MINUTE = pd.Timedelta(minutes=1)
FS = 1.0  # Samples per minute for the validated M1 grid.


@dataclass(frozen=True)
class Settings:
    lookback: int = 96
    window: int = 32
    hop: int = 8
    max_gap: int = 2
    min_observed: float = 0.90

    def __post_init__(self) -> None:
        if not (2 <= self.window <= self.lookback <= 119 and 1 <= self.hop <= self.window):
            raise ValueError("Require 2 <= window <= lookback <= 119 and 1 <= hop <= window")
        if self.max_gap < 0 or not 0 < self.min_observed <= 1:
            raise ValueError("Require max_gap >= 0 and 0 < min_observed <= 1")


class InsufficientHistory(ValueError):
    """The requested feature block did not meet the observation rules."""


def session_returns(
    closes: pd.Series,
    *,
    block_start: pd.Timestamp,
    history_end: pd.Timestamp,
    cutoff: pd.Timestamp,
    settings: Settings,
) -> tuple[np.ndarray, pd.DatetimeIndex, np.ndarray]:
    """Return one-minute log returns in bps, their end times and the close mask.

    `closes` contains finalized prices indexed by timezone-aware bar end.
    The caller supplies bounds for one continuous trading block.
    """
    grid = pd.date_range(end=history_end, periods=settings.lookback + 1, freq=MINUTE)
    if history_end > cutoff or grid[0] - MINUTE < block_start:
        raise ValueError("Lookback must fit in the trading block and finish by cutoff")
    if not isinstance(closes.index, pd.DatetimeIndex) or closes.index.tz is None:
        raise ValueError("Closes need a timezone-aware bar-end index")
    selected = closes.loc[(closes.index >= grid[0]) & (closes.index <= history_end)]
    if selected.index.has_duplicates or not selected.index.isin(grid).all():
        raise ValueError("Duplicate or off-grid bar endings in the lookback")
    if not np.isfinite(selected).all() or (selected <= 0).any():
        raise ValueError("Observed close prices must be finite and positive")

    regular = selected.reindex(grid)
    observed = regular.notna().to_numpy()
    if not (observed[0] and observed[-1]):
        raise InsufficientHistory("missing lookback endpoint")
    if observed.mean() < settings.min_observed:
        raise InsufficientHistory("too few observed closes")
    if settings.max_gap:
        regular = regular.ffill(limit=settings.max_gap)
    if regular.isna().any():
        raise InsufficientHistory("gap exceeds max_gap")

    returns_bps = 10_000 * np.diff(np.log(regular.to_numpy(dtype=np.float64)))
    return returns_bps, grid[1:], observed


def stft_coefficients(returns_bps: np.ndarray, settings: Settings) -> np.ndarray:
    """Transform one or more return series along the last axis."""
    window, hop = settings.window, settings.hop
    # Align the final complete frame to the last visible return, without padding.
    trim = (settings.lookback - window) % hop
    frames = np.lib.stride_tricks.sliding_window_view(returns_bps[..., trim:], window, axis=-1)[..., ::hop, :]
    hann = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(window) / window)
    return (np.fft.rfft(frames * hann, axis=-1) / hann.sum()).swapaxes(-2, -1)


def session_stft(
    closes: pd.Series,
    *,
    block_start: pd.Timestamp,
    history_end: pd.Timestamp,
    cutoff: pd.Timestamp,
    settings: Settings,
) -> tuple[np.ndarray, pd.DatetimeIndex, np.ndarray]:
    """Return complex STFT, frame completion times and observed-close mask."""
    returns_bps, return_ends, observed = session_returns(
        closes, block_start=block_start, history_end=history_end, cutoff=cutoff, settings=settings,
    )
    z = stft_coefficients(returns_bps, settings)
    return z, return_ends[-1 - (z.shape[-1] - 1) * settings.hop :: settings.hop], observed


def read_master(path: Path, symbol: str) -> tuple[pd.Series, pd.DatetimeIndex]:
    bars = pd.read_csv(
        path, usecols=["timestamp", "bar_end", "symbol", "close", "is_complete"],
        dtype={"close": float, "is_complete": bool},
    )
    if bars.empty or not bars["symbol"].eq(symbol).all():
        raise ValueError(f"Expected one nonempty {symbol} master in {path}")
    fmt = "%Y-%m-%dT%H:%M:%S%z"
    start = pd.DatetimeIndex(pd.to_datetime(bars["timestamp"], format=fmt, utc=True))
    end = pd.DatetimeIndex(pd.to_datetime(bars["bar_end"], format=fmt, utc=True)).tz_convert(TIMEZONE)
    if not (end - start == MINUTE).all() or not (end == end.floor("min")).all() or end.has_duplicates:
        raise ValueError(f"Expected unique, minute-aligned M1 bars in {path}")
    complete = bars["is_complete"].to_numpy()
    return pd.Series(bars["close"].to_numpy()[complete], index=end[complete]), start.tz_convert(TIMEZONE).normalize().unique()


def read_masters(input_dir: Path) -> tuple[dict[str, Path], dict[str, pd.Series], pd.DatetimeIndex]:
    sources, histories = {}, {}
    dates = pd.DatetimeIndex([], tz=TIMEZONE)
    for symbol in SYMBOLS:
        matches = sorted(input_dir.glob(f"{symbol}_1M_*.csv"))
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {symbol}_1M_*.csv in {input_dir}")
        sources[symbol] = matches[0]
        histories[symbol], observed_dates = read_master(matches[0], symbol)
        dates = dates.union(observed_dates)
    return sources, histories, dates.sort_values()


def build_features(
    closes: pd.Series, dates: pd.DatetimeIndex, settings: Settings, *, include_returns: bool = False,
) -> dict[str, np.ndarray]:
    by_day = {day: group for day, group in closes.groupby(closes.index.normalize())}
    empty = closes.iloc[:0]
    records, returns, frame_times, masks, skipped = [], [], [], [], []
    for i, day in enumerate(dates):
        blocks = [("afternoon", day, "10:00", "12:30", "14:29")]
        if i:
            blocks.insert(0, ("morning", dates[i - 1], "14:30", "16:30", "09:59"))
        else:
            skipped.append((day.date().isoformat(), "morning", "no prior trading date"))
        for session, history_day, start, end, decision in blocks:
            date = day.date().isoformat()
            cutoff = day + pd.Timedelta(f"{decision}:00")
            try:
                returns_bps, return_ends, observed = session_returns(
                    by_day.get(history_day, empty), settings=settings, cutoff=cutoff,
                    block_start=history_day + pd.Timedelta(f"{start}:00"),
                    history_end=history_day + pd.Timedelta(f"{end}:00"),
                )
            except InsufficientHistory as exc:
                skipped.append((date, session, str(exc)))
                continue
            records.append((date, session, cutoff.isoformat()))
            returns.append(returns_bps)
            frame_times.append(return_ends)
            masks.append(observed)

    if not returns:
        raise ValueError("No feature windows passed the observation rules")
    date, session, cutoff = np.asarray(records, dtype=str).T
    skip_date, skip_session, skip_reason = np.asarray(skipped, dtype=str).reshape(-1, 3).T
    returns_bps = np.stack(returns)
    z = stft_coefficients(returns_bps, settings)
    first_frame = settings.lookback - 1 - (z.shape[-1] - 1) * settings.hop
    features = {
        "date": date, "target_session": session, "cutoff": cutoff,
        "power": np.log1p(np.abs(z) ** 2).astype(np.float32)[:, None, :, :],
        "signed": np.stack((z.real, z.imag), axis=1).astype(np.float32),
        "frame_end": np.asarray([
            [stamp.isoformat() for stamp in ends[first_frame :: settings.hop]] for ends in frame_times
        ]),
        "observed_close": np.stack(masks),
        "frequencies_cycles_per_minute": np.fft.rfftfreq(settings.window, d=1 / FS),
        "skipped_date": skip_date, "skipped_session": skip_session, "skip_reason": skip_reason,
    }
    if include_returns:
        features["returns_bps"] = returns_bps
    return features


@contextmanager
def atomic_output(path: Path):
    """Publish a complete file and allow regeneration at the same output path."""
    temp = NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False)
    temp_path = Path(temp.name)
    try:
        with temp:
            yield temp
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--input-dir", required=True, type=Path, help="Directory containing both M1 CSVs")
    parser.add_argument("--output-dir", required=True, type=Path)
    defaults = Settings()
    help_text = {
        "lookback": "number of one-minute returns per example",
        "window": "number of returns per Hann frame",
        "hop": "frame step in minutes",
        "max_gap": "maximum consecutive missing closes eligible for forward fill",
        "min_observed": "minimum observed fraction of the lookback closes",
    }
    for name, value in asdict(defaults).items():
        parser.add_argument(f"--{name.replace('_', '-')}", type=type(value), default=value, help=help_text[name])
    args = parser.parse_args()
    settings = Settings(**{name: getattr(args, name) for name in asdict(defaults)})

    sources, histories, dates = read_masters(args.input_dir)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for symbol in SYMBOLS:
        features = build_features(histories[symbol], dates, settings)
        path = args.output_dir / f"{symbol}.npz"
        with atomic_output(path) as output:
            np.savez_compressed(
                output, **features, **asdict(settings), symbol=symbol,
                source_file=sources[symbol].name, sampling_frequency=FS,
            )
        counts = {session: int((features["target_session"] == session).sum()) for session in ("morning", "afternoon")}
        print(f"{symbol}  morning {counts['morning']}/{len(dates)}  "
              f"afternoon {counts['afternoon']}/{len(dates)}  {path}")


if __name__ == "__main__":
    main()
