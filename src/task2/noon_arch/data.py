"""Immutable-source validation and one shared trading clock for all durations."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd

from next_day_arch.comparison import build_development_folds
from .target import build_outcomes, daily_prices


def frame_hash(frame: pd.DataFrame) -> str:
    return hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()


def prepare_source(frame: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    required = {"timestamp", "bar_end", "symbol", "open", "high", "low", "close", "volume"}
    if not required.issubset(frame):
        raise ValueError(f"source lacks {sorted(required - set(frame))}")
    source = frame.loc[:, sorted(required)].copy()
    if not isinstance(source.timestamp.dtype, pd.DatetimeTZDtype):
        raise ValueError("source timestamp requires timezone evidence/normalization")
    source["timestamp"] = source.timestamp.dt.tz_convert(cfg["session"]["timezone"])
    source["bar_end"] = pd.to_datetime(source.bar_end).dt.tz_convert(cfg["session"]["timezone"])
    if len(source.symbol.unique()) != 1 or source.timestamp.duplicated().any():
        raise ValueError("source must contain one symbol without duplicate timestamps")
    if not source.bar_end.eq(source.timestamp + pd.Timedelta(minutes=1)).all():
        raise ValueError("source must be start-labelled complete one-minute bars")
    for name in ["open", "high", "low", "close", "volume"]:
        source[name] = source[name].astype(float)
    values = source[["open", "high", "low", "close", "volume"]]
    if not np.isfinite(values.to_numpy()).all() or (values.iloc[:, :4] <= 0).any().any() or (source.volume < 0).any():
        raise ValueError("source prices/volumes must be finite, positive/nonnegative")
    if ((source.low > source[["open", "close"]].min(axis=1)) |
            (source.high < source[["open", "close"]].max(axis=1))).any():
        raise ValueError("source OHLC invariant failed")
    source = source.sort_values("timestamp", kind="stable").reset_index(drop=True)
    source["trade_date"] = source.timestamp.dt.tz_localize(None).dt.normalize()
    return source


def build_clock(source: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Keep absent open-session minutes; remove only lunch/overnight closures.

    Auction uncertainty windows remain on the clock. Afternoon includes the
    closing auction; the day ends at its recorded final minute if complete.
    Thus every duration ends at exactly the same information timestamp.
    """
    daily = daily_prices(source, cfg)
    settings = cfg["session"]
    chunks, cursor = [], 0
    for number, (date, day) in enumerate(source.groupby("trade_date", sort=True)):
        stamp = pd.Timestamp(date).tz_localize(settings["timezone"])
        afternoon = settings["afternoon_after"] if date >= pd.Timestamp(settings["change_date"]) else settings["afternoon_before"]
        final_end = daily.last_bar_end.iloc[number] if daily.complete.iloc[number] else stamp + pd.Timedelta(settings["day_end"] + ":00")
        phases = [("morning", settings["morning_start"], stamp + pd.Timedelta(settings["morning_end"] + ":00")),
                  ("afternoon", afternoon, final_end)]
        indexed = day.set_index("timestamp")
        represented = 0
        for phase, start, end in phases:
            grid = pd.date_range(stamp + pd.Timedelta(start + ":00"), end, freq="min", inclusive="left")
            part = indexed.reindex(grid)
            present = part.close.notna().to_numpy()
            represented += int(present.sum())
            part = part[["open", "high", "low", "close", "volume"]].copy()
            part["timestamp"], part["trade_date"], part["phase"] = grid, date, phase
            part["observed"] = present
            info = daily.iloc[number]
            part["session_open"] = info.morning_open if 595 <= info.opening_minute <= 600 else np.nan
            part["session_close"] = info.day_close if info.complete else np.nan
            part["clock_end"] = np.arange(cursor + 1, cursor + len(part) + 1)
            cursor += len(part)
            chunks.append(part.reset_index(drop=True))
        if represented != len(day):
            raise ValueError(f"source rows outside configured session clock on {date.date()}")
    return pd.concat(chunks, ignore_index=True), daily


def aggregate_clock(clock: pd.DataFrame, interval: int) -> pd.DataFrame:
    if interval not in {30, 15, 10, 5, 1}:
        raise ValueError("unsupported interval")
    parts = []
    for (_, _), phase in clock.groupby(["trade_date", "phase"], sort=False):
        bucket = np.arange(len(phase)) // interval
        grouped = phase.groupby(bucket, sort=True)
        result = grouped.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                             close=("close", "last"), clock_end=("clock_end", "last"),
                             timestamp=("timestamp", "last"), trade_date=("trade_date", "first"),
                             session_open=("session_open", "first"), session_close=("session_close", "first"),
                             observed_minutes=("observed", "sum"), expected_minutes=("observed", "size"))
        result["volume"] = grouped.volume.sum(min_count=1)
        result["timestamp"] += pd.Timedelta(minutes=1)
        parts.append(result)
    return pd.concat(parts, ignore_index=True)


@dataclass
class CampaignData:
    symbol: str
    identity: pd.DataFrame
    inputs: dict
    folds: list
    identity_hash: str
    exclusions: dict


def prepare_data(source: pd.DataFrame, symbol: str, cfg: dict, interval: int) -> CampaignData:
    from .features import build_features

    clock, daily = build_clock(source, cfg)
    outcomes = build_outcomes(daily)
    bounds = cfg["split_boundaries"][symbol]
    dates = outcomes.outcome_date
    outcomes["split"] = np.select([dates.le(pd.Timestamp(bounds["train_end"])),
                                    dates.le(pd.Timestamp(bounds["valid_end"]))], ["train", "valid"], default="test")
    end_positions = clock.groupby("trade_date", sort=True).clock_end.max().to_numpy()
    eligible = (daily.complete.to_numpy() & outcomes.target.notna().to_numpy() &
                (end_positions >= cfg["warmup_minutes"]))
    reference = outcomes.loc[eligible].reset_index(drop=True)
    folds = build_development_folds(reference.outcome_date, reference.split, cfg["n_folds"],
                                    cfg["initial_fraction"], cfg["purge_rows"])
    development = eligible & outcomes.split.ne("test").to_numpy()
    # No test-session source row is needed for feature building. Outcome prices
    # were constructed separately, and never join the input frame.
    last_prediction = outcomes.loc[development, "prediction_date"].max()
    cutoff_clock = clock.loc[clock.trade_date.le(last_prediction)].copy()
    all_inputs = build_features(aggregate_clock(cutoff_clock, interval), cutoff_clock, cfg)
    daily_positions = np.flatnonzero(development[:len(all_inputs["dates"])])
    identity = outcomes.loc[development].reset_index(drop=True)
    inputs = {key: value[daily_positions] for key, value in all_inputs.items() if key != "dates"}
    known_morning = daily.morning_close.gt(daily.morning_open).where(daily.morning_valid).ffill()
    inputs["previous_direction"] = known_morning.loc[development].to_numpy(dtype=float)
    for fold in folds:
        if identity.outcome_date.iloc[fold.train].max() >= identity.prediction_date.iloc[fold.valid[0]]:
            raise ValueError("unresolved training outcome at outer boundary")
    excluded = []
    for position in np.flatnonzero(~eligible):
        reasons = []
        if not daily.complete.iloc[position]:
            reasons.append("incomplete_prediction_session")
        if end_positions[position] < cfg["warmup_minutes"]:
            reasons.append("insufficient_common_warmup")
        if position + 1 == len(daily):
            reasons.append("no_next_observed_session")
        else:
            if not daily.opening_valid.iloc[position + 1]:
                reasons.append("invalid_next_session_open_0955_1000")
            if not daily.noon_valid.iloc[position + 1]:
                reasons.append("missing_or_invalid_next_session_1229_close")
        outcome = outcomes.outcome_date.iloc[position]
        excluded.append({"prediction_date": str(outcomes.prediction_date.iloc[position].date()),
                         "outcome_date": None if pd.isna(outcome) else str(outcome.date()), "reasons": reasons})
    return CampaignData(symbol, identity, inputs, folds, frame_hash(identity),
                        {"observed_sessions": len(daily), "invalid_morning_outcomes": int((~daily.morning_valid).sum()),
                         "incomplete_prediction_sessions": int((~daily.complete).sum()),
                         "warmup_sessions": int((end_positions < cfg["warmup_minutes"]).sum()),
                         "development_samples": len(identity), "boundaries": bounds,
                         "excluded_sessions": excluded,
                         "missing_source_minutes": int((~clock.observed).sum())})
