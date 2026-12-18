"""Mathematically documented, cutoff-safe Task 1 V2 feature engineering."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from ..target import SET_TICK_BANDS, add_close_tick_parity, as_decimal, tick_index
from .contracts import V2Settings


SECTOR_BY_SYMBOL = {"ADVANC": "ICT", "KBANK": "BANK"}
PEERS_BY_SYMBOL = {"ADVANC": ("TRUE",), "KBANK": ("BBL", "KTB", "SCB")}
METADATA_COLUMNS = ("symbol", "trade_date", "target", "target_source")


@dataclass(frozen=True)
class FeatureDefinition:
    name: str
    family: str
    formula: str
    rationale: str
    availability: str


@dataclass(frozen=True)
class V2FeatureSet:
    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    catalog: pd.DataFrame
    cutoff_audit: pd.DataFrame


def global_tick_coordinate(price: Any) -> int:
    """Map a legal SET price to one continuous coordinate across tick bands."""

    value = as_decimal(price)
    coordinate = Decimal("0")
    for band in SET_TICK_BANDS:
        if band.upper_exclusive is None or value < band.upper_exclusive:
            steps = (value - band.lower_inclusive) / band.tick_size
            integral = steps.to_integral_value()
            if steps != integral:
                raise ValueError(f"Price {value} is not aligned to its SET tick band")
            return int(coordinate + integral)
        width = band.upper_exclusive - band.lower_inclusive
        coordinate += width / band.tick_size
    raise ValueError(f"No SET tick coordinate for {value}")


def _band_state(price: Any) -> tuple[float, float, float, float]:
    value = as_decimal(price)
    for band_number, band in enumerate(SET_TICK_BANDS):
        if band.upper_exclusive is None or value < band.upper_exclusive:
            lower_ticks = float((value - band.lower_inclusive) / band.tick_size)
            if band.upper_exclusive is None:
                upper_ticks = 1000.0
                position = 0.0
            else:
                width_ticks = float(
                    (band.upper_exclusive - band.lower_inclusive) / band.tick_size
                )
                upper_ticks = width_ticks - lower_ticks
                position = lower_ticks / width_ticks
            return float(band_number), float(band.tick_size), position, min(
                upper_ticks, 1000.0
            )
    raise ValueError(f"No SET tick band for {value}")


def _grid_distance(tick: int, modulus: int) -> float:
    remainder = tick % modulus
    return float(min(remainder, modulus - remainder) / modulus)


def _safe_ratio(numerator: float, denominator: float, default: float = 0.0) -> float:
    return float(numerator / denominator) if denominator else float(default)


def _reversal_ratio(moves: np.ndarray) -> float:
    signs = np.sign(moves[moves != 0])
    if len(signs) < 2:
        return 0.0
    return float(np.not_equal(signs[1:], signs[:-1]).mean())


def _signed_terminal_run(moves: np.ndarray) -> float:
    signs = np.sign(moves[moves != 0])
    if not len(signs):
        return 0.0
    last = signs[-1]
    length = 1
    for value in signs[-2::-1]:
        if value != last:
            break
        length += 1
    return float(last * length)


def _trailing_return(prices: np.ndarray, bars: int, first_open: float) -> float:
    if len(prices) > bars:
        anchor = float(prices[-(bars + 1)])
    else:
        anchor = first_open
    return float(prices[-1] / anchor - 1.0)


def _stock_intraday_row(
    usable: pd.DataFrame,
    *,
    cutoff_at: pd.Timestamp,
    assumed_close_at: pd.Timestamp,
    bar_minutes: int,
) -> dict[str, float]:
    closes = np.asarray([global_tick_coordinate(v) for v in usable["close"]])
    opens = np.asarray([global_tick_coordinate(v) for v in usable["open"]])
    highs = np.asarray([global_tick_coordinate(v) for v in usable["high"]])
    lows = np.asarray([global_tick_coordinate(v) for v in usable["low"]])
    moves = np.diff(closes).astype(float)
    abs_moves = np.abs(moves)
    bar_ranges = (highs - lows).astype(float)
    bodies = np.abs(closes - opens).astype(float)
    last_three_variation = float(abs_moves[-3:].sum()) if len(abs_moves) else 0.0
    total_variation = float(abs_moves.sum())
    early_moves = abs_moves[:-3]
    recent_mean = float(abs_moves[-3:].mean()) if len(abs_moves) else 0.0
    early_mean = float(early_moves.mean()) if len(early_moves) else recent_mean
    activity_acceleration = (recent_mean + 1.0) / (early_mean + 1.0)

    prices = usable["close"].astype(float).to_numpy()
    log_returns = np.diff(np.log(prices))
    bipower = (
        float(np.pi / 2.0 * np.sum(np.abs(moves[1:]) * np.abs(moves[:-1])))
        if len(moves) > 1
        else 0.0
    )
    volume = (
        usable["volume"].astype(float).to_numpy()
        if "volume" in usable.columns
        else np.zeros(len(usable), dtype=float)
    )
    volume_sum = float(volume.sum())
    weights = volume / volume_sum if volume_sum else np.zeros_like(volume)
    bar_sign = np.sign(closes - opens)
    first_open = float(usable.iloc[0]["open"])
    latest_close = float(usable.iloc[-1]["close"])
    high_price = float(usable["high"].max())
    low_price = float(usable["low"].min())
    width = high_price - low_price
    parities = np.asarray(
        [
            tick_index(value, trade_date=trade_date) % 2
            for value, trade_date in zip(
                usable["close"], usable["trade_date"], strict=True
            )
        ],
        dtype=float,
    )
    latest_end = pd.Timestamp(usable.iloc[-1]["bar_end"])
    observed_bar_minutes = max(float(bar_minutes), float(len(usable) * bar_minutes))
    remaining_minutes = max(
        0.0, float((assumed_close_at - latest_end).total_seconds() / 60.0)
    )
    activity_rate = total_variation / observed_bar_minutes
    poisson_lambda = min(20.0, activity_rate * remaining_minutes)
    poisson_even = 0.5 * (1.0 + float(np.exp(-2.0 * poisson_lambda)))
    if len(abs_moves):
        ages = np.arange(len(abs_moves) - 1, -1, -1, dtype=float)
        recency_weights = np.power(0.5, ages * bar_minutes / 30.0)
        ewma_move_rate = float(
            np.average(abs_moves, weights=recency_weights) / bar_minutes
        )
        move_mean = float(abs_moves.mean())
        move_variance = float(abs_moves.var(ddof=1)) if len(abs_moves) > 1 else move_mean
    else:
        ewma_move_rate = 0.0
        move_mean = 0.0
        move_variance = 0.0
    expected_remaining_moves = min(50.0, ewma_move_rate * remaining_minutes)
    if move_variance > move_mean + 1e-12 and move_mean > 0.0:
        dispersion_size = min(1e6, move_mean * move_mean / (move_variance - move_mean))
        parity_moment = (1.0 + 2.0 * expected_remaining_moves / dispersion_size) ** (
            -dispersion_size
        )
    else:
        dispersion_size = 1e6
        parity_moment = float(np.exp(-2.0 * expected_remaining_moves))
    negative_binomial_even = 0.5 * (1.0 + parity_moment)
    recent_volume = volume[-3:]
    early_volume = volume[:-3]
    recent_volume_mean = float(recent_volume.mean()) if len(recent_volume) else 0.0
    early_volume_mean = float(early_volume.mean()) if len(early_volume) else recent_volume_mean
    early_volume_std = float(early_volume.std(ddof=1)) if len(early_volume) > 1 else 0.0
    volume_acceleration = (recent_volume_mean + 1.0) / (early_volume_mean + 1.0)
    late_volume_zscore = (
        (recent_volume_mean - early_volume_mean) / early_volume_std
        if early_volume_std > 0.0
        else 0.0
    )
    first_open_tick = global_tick_coordinate(usable.iloc[0]["open"])
    path_variation = total_variation + abs(float(closes[0] - first_open_tick))
    price_efficiency = abs(float(closes[-1] - first_open_tick)) / max(path_variation, 1.0)
    realized_tick_variance = float(np.square(moves).sum())
    jump_ratio = max(0.0, realized_tick_variance - bipower) / max(
        realized_tick_variance, 1.0
    )
    return {
        "cutoff_price": latest_close,
        "cutoff_tick_coordinate": float(closes[-1]),
        "cutoff_tick_parity": float(parities[-1]),
        "intraday_first_open": first_open,
        "intraday_return_from_open": latest_close / first_open - 1.0,
        "intraday_range_ticks": float(highs.max() - lows.min()),
        "intraday_sum_bar_range_ticks": float(bar_ranges.sum()),
        "intraday_total_variation_ticks": total_variation,
        "intraday_realized_variance_ticks": float(np.square(moves).sum()),
        "intraday_bipower_variation_ticks": bipower,
        "intraday_total_body_ticks": float(bodies.sum()),
        "intraday_last_move_ticks": float(moves[-1] if len(moves) else 0.0),
        "intraday_last_bar_return": float(usable.iloc[-1]["close"] / usable.iloc[-1]["open"] - 1.0),
        "intraday_last_30m_return": _trailing_return(prices, max(1, 30 // bar_minutes), first_open),
        "intraday_last_60m_return": _trailing_return(prices, max(1, 60 // bar_minutes), first_open),
        "intraday_last3_variation_share": _safe_ratio(
            last_three_variation, total_variation
        ),
        "intraday_activity_acceleration": float(activity_acceleration),
        "intraday_zero_move_ratio": float((moves == 0).mean()) if len(moves) else 1.0,
        "intraday_reversal_ratio": _reversal_ratio(moves),
        "intraday_signed_terminal_run": _signed_terminal_run(moves),
        "intraday_price_efficiency": price_efficiency,
        "intraday_jump_ratio": jump_ratio,
        "intraday_close_location": _safe_ratio(latest_close - low_price, width, 0.5),
        "intraday_bar_count": float(len(usable)),
        "intraday_minutes_stale": float(
            (cutoff_at - latest_end).total_seconds() / 60.0
        ),
        "intraday_parity_switch_ratio": (
            float(np.not_equal(parities[1:], parities[:-1]).mean())
            if len(parities) > 1
            else 0.0
        ),
        "intraday_odd_ratio": float(parities.mean()),
        "intraday_log_cumulative_volume": float(np.log1p(volume_sum)),
        "intraday_late_volume_share": float(weights[-3:].sum()),
        "intraday_volume_acceleration": float(volume_acceleration),
        "intraday_late_volume_zscore": float(late_volume_zscore),
        "intraday_volume_hhi": float(np.square(weights).sum()),
        "intraday_signed_volume_proxy": _safe_ratio(
            float(np.sum(volume * bar_sign)), volume_sum
        ),
        "intraday_volume_per_range_tick": float(
            np.log1p(volume_sum / max(1.0, float(bar_ranges.sum())))
        ),
        "intraday_amihud_proxy": abs(latest_close / first_open - 1.0)
        / max(volume_sum, 1.0),
        "poisson_lambda_proxy": poisson_lambda,
        "poisson_even_probability": poisson_even,
        "ewma_tick_move_rate": ewma_move_rate,
        "expected_remaining_tick_moves": expected_remaining_moves,
        "negative_binomial_dispersion": float(np.log1p(dispersion_size)),
        "negative_binomial_even_probability": negative_binomial_even,
        "intraday_log_return_variance": float(np.square(log_returns).sum()),
    }


def _build_stock_intraday(
    frame: pd.DataFrame, settings: V2Settings
) -> tuple[pd.DataFrame, pd.DataFrame]:
    working = frame.copy()
    working["bar_end"] = working["timestamp"] + pd.Timedelta(
        minutes=settings.bar_minutes
    )
    rows: list[dict[str, Any]] = []
    audits: list[dict[str, Any]] = []
    for (symbol, trade_date), group in working.groupby(
        ["symbol", "trade_date"], sort=True
    ):
        date = pd.Timestamp(trade_date)
        cutoff_at = date.tz_localize(settings.timezone) + pd.Timedelta(
            settings.prediction_time
        )
        close_at = date.tz_localize(settings.timezone) + pd.Timedelta(
            settings.assumed_market_close_time
        )
        group = group.sort_values("timestamp", kind="stable")
        usable = group[group["bar_end"] <= cutoff_at]
        audits.append(
            {
                "symbol": str(symbol),
                "trade_date": date,
                "source_rows": len(group),
                "usable_rows": len(usable),
                "excluded_after_cutoff": len(group) - len(usable),
                "last_usable_bar_end": (
                    pd.NaT if usable.empty else usable["bar_end"].max()
                ),
                "cutoff_at": cutoff_at,
            }
        )
        if usable.empty:
            continue
        row: dict[str, Any] = {"symbol": str(symbol), "trade_date": date}
        row.update(
            _stock_intraday_row(
                usable, cutoff_at=cutoff_at, assumed_close_at=close_at
                , bar_minutes=settings.bar_minutes
            )
        )
        rows.append(row)
    return pd.DataFrame(rows), pd.DataFrame(audits)


def _daily_history_features(
    daily: pd.DataFrame,
    *,
    target_dates: pd.DataFrame | None = None,
) -> pd.DataFrame:
    labeled = add_close_tick_parity(daily)
    parts: list[pd.DataFrame] = []
    for _, group in labeled.groupby("symbol", sort=False):
        group = group.sort_values("trade_date", kind="stable").copy()
        close = group["close"].astype(float)
        volume = group["volume"].astype(float)
        returns = close.pct_change(fill_method=None)
        high_coord = np.asarray([global_tick_coordinate(v) for v in group["high"]])
        low_coord = np.asarray([global_tick_coordinate(v) for v in group["low"]])
        previous_volume = volume.shift(1)
        result = group[["symbol", "trade_date", "source", "target"]].rename(
            columns={"source": "target_source"}
        )
        result["previous_close"] = close.shift(1)
        result["previous_close_tick_coordinate"] = pd.Series(
            [global_tick_coordinate(v) for v in close], index=group.index
        ).shift(1)
        result["previous_target"] = group["target"].shift(1)
        result["previous_daily_return"] = returns.shift(1)
        result["previous_daily_range_ticks"] = pd.Series(
            high_coord - low_coord, index=group.index, dtype=float
        ).shift(1)
        result["previous_daily_log_volume"] = np.log1p(previous_volume)
        result["daily_realized_volatility_5"] = returns.shift(1).rolling(
            5, min_periods=5
        ).std(ddof=1)
        result["daily_realized_volatility_20"] = returns.shift(1).rolling(
            20, min_periods=20
        ).std(ddof=1)
        result["daily_volume_ratio_20"] = previous_volume / previous_volume.rolling(
            20, min_periods=20
        ).mean()
        result["days_since_previous_trade"] = group["trade_date"].diff().dt.days
        parts.append(result)
    result = pd.concat(parts, ignore_index=True)
    if target_dates is None:
        return result

    existing = set(
        zip(result["symbol"], result["trade_date"], strict=True)
    )
    additions: list[dict[str, Any]] = []
    labeled_by_symbol = {
        str(symbol): group.sort_values("trade_date", kind="stable")
        for symbol, group in labeled.groupby("symbol", sort=False)
    }
    for item in target_dates[["symbol", "trade_date"]].drop_duplicates().itertuples(
        index=False
    ):
        symbol = str(item.symbol)
        date = pd.Timestamp(item.trade_date)
        if (symbol, date) in existing:
            continue
        history = labeled_by_symbol[symbol]
        history = history[history["trade_date"] < date]
        if len(history) < 21:
            continue
        close = history["close"].astype(float)
        volume = history["volume"].astype(float)
        returns = close.pct_change(fill_method=None).dropna()
        last = history.iloc[-1]
        additions.append(
            {
                "symbol": symbol,
                "trade_date": date,
                "target_source": "UNAVAILABLE_AT_PREDICTION",
                "target": np.nan,
                "previous_close": float(last["close"]),
                "previous_close_tick_coordinate": float(
                    global_tick_coordinate(last["close"])
                ),
                "previous_target": float(last["target"]),
                "previous_daily_return": float(returns.iloc[-1]),
                "previous_daily_range_ticks": float(
                    global_tick_coordinate(last["high"])
                    - global_tick_coordinate(last["low"])
                ),
                "previous_daily_log_volume": float(np.log1p(last["volume"])),
                "daily_realized_volatility_5": float(
                    returns.tail(5).std(ddof=1)
                ),
                "daily_realized_volatility_20": float(
                    returns.tail(20).std(ddof=1)
                ),
                "daily_volume_ratio_20": float(
                    volume.iloc[-1] / volume.tail(20).mean()
                ),
                "days_since_previous_trade": float(
                    (date - pd.Timestamp(last["trade_date"])).days
                ),
            }
        )
    if additions:
        result = pd.concat([result, pd.DataFrame(additions)], ignore_index=True)
    return result


def _add_lattice_features(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    band_state = [_band_state(value) for value in result["cutoff_price"]]
    result["cutoff_tick_band"] = [item[0] for item in band_state]
    result["cutoff_tick_size"] = [item[1] for item in band_state]
    result["cutoff_band_position"] = [item[2] for item in band_state]
    result["cutoff_distance_to_lower_band_ticks"] = [
        float((as_decimal(value) - SET_TICK_BANDS[int(state[0])].lower_inclusive)
              / SET_TICK_BANDS[int(state[0])].tick_size)
        for value, state in zip(result["cutoff_price"], band_state, strict=True)
    ]
    result["cutoff_distance_to_upper_band_ticks"] = [item[3] for item in band_state]
    local_ticks = np.asarray(
        [
            tick_index(value, trade_date=date)
            for value, date in zip(
                result["cutoff_price"], result["trade_date"], strict=True
            )
        ],
        dtype=int,
    )
    for modulus in (4, 5, 10):
        angle = 2.0 * np.pi * (local_ticks % modulus) / modulus
        result[f"cutoff_mod{modulus}_sin"] = np.sin(angle)
        result[f"cutoff_mod{modulus}_cos"] = np.cos(angle)
    for modulus in (5, 10, 20):
        result[f"cutoff_distance_to_grid_{modulus}"] = [
            _grid_distance(int(value), modulus) for value in local_ticks
        ]
    result["cutoff_vs_previous_close_ticks"] = (
        result["cutoff_tick_coordinate"]
        - result["previous_close_tick_coordinate"]
    )
    return result


def _add_transition_features(frame: pd.DataFrame) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    for _, group in frame.groupby("symbol", sort=False):
        group = group.sort_values("trade_date", kind="stable").copy()
        target = group["target"].astype(float)
        flip = target.ne(group["cutoff_tick_parity"]).astype(float)
        flip[target.isna()] = np.nan
        prior_target = target.shift(1)
        prior_flip = flip.shift(1)
        for window in (20, 60, 250):
            odd_sum = prior_target.rolling(window, min_periods=1).sum()
            odd_count = prior_target.rolling(window, min_periods=1).count()
            flip_sum = prior_flip.rolling(window, min_periods=1).sum()
            flip_count = prior_flip.rolling(window, min_periods=1).count()
            group[f"odd_posterior_{window}"] = (odd_sum + 1.0) / (
                odd_count + 2.0
            )
            group[f"flip_posterior_{window}"] = (flip_sum + 1.0) / (
                flip_count + 2.0
            )
        flip_probability = group["flip_posterior_60"]
        group["transition_odd_probability_60"] = np.where(
            group["cutoff_tick_parity"].eq(1.0),
            1.0 - flip_probability,
            flip_probability,
        )
        group["poisson_odd_probability"] = np.where(
            group["cutoff_tick_parity"].eq(1.0),
            group["poisson_even_probability"],
            1.0 - group["poisson_even_probability"],
        )
        group["negative_binomial_odd_probability"] = np.where(
            group["cutoff_tick_parity"].eq(1.0),
            group["negative_binomial_even_probability"],
            1.0 - group["negative_binomial_even_probability"],
        )
        parts.append(group)
    return pd.concat(parts, ignore_index=True)


def _context_base_row(usable: pd.DataFrame, *, bar_minutes: int) -> dict[str, float]:
    prices = usable["close"].astype(float).to_numpy()
    log_returns = np.diff(np.log(prices))
    absolute = np.abs(log_returns)
    recent = float(absolute[-3:].mean()) if len(absolute) else 0.0
    early = float(absolute[:-3].mean()) if len(absolute) > 3 else recent
    first_open = float(usable.iloc[0]["open"])
    latest_close = float(usable.iloc[-1]["close"])
    realized_variance = float(np.square(log_returns).sum())
    bipower = (
        float(np.pi / 2.0 * np.sum(absolute[1:] * absolute[:-1]))
        if len(absolute) > 1
        else 0.0
    )
    volume = (
        usable["volume"].astype(float).to_numpy()
        if "volume" in usable.columns
        else np.zeros(len(usable), dtype=float)
    )
    recent_volume = float(volume[-3:].mean()) if len(volume) else 0.0
    early_volume = float(volume[:-3].mean()) if len(volume) > 3 else recent_volume
    return {
        "return_from_open": latest_close / first_open - 1.0,
        "range_pct": float(usable["high"].max() / usable["low"].min() - 1.0),
        "realized_variance": realized_variance,
        "last_bar_return": float(
            usable.iloc[-1]["close"] / usable.iloc[-1]["open"] - 1.0
        ),
        "last_30m_return": _trailing_return(
            prices, max(1, 30 // bar_minutes), first_open
        ),
        "last_60m_return": _trailing_return(
            prices, max(1, 60 // bar_minutes), first_open
        ),
        "jump_ratio": max(0.0, realized_variance - bipower)
        / max(realized_variance, 1e-12),
        "activity_acceleration": (recent + 1e-8) / (early + 1e-8),
        "volume_acceleration": (recent_volume + 1.0) / (early_volume + 1.0),
    }


def _build_context(frame: pd.DataFrame, settings: V2Settings) -> pd.DataFrame:
    working = frame.copy()
    # A source-provided bar_end preserves the real cadence when context is
    # coarser than the stock (for example, 10m context with 5m stock bars).
    if "bar_end" in working.columns:
        working["bar_end"] = pd.to_datetime(working["bar_end"], errors="raise")
    else:
        working["bar_end"] = working["timestamp"] + pd.Timedelta(
            minutes=settings.context_bar_minutes
        )
    rows: list[dict[str, Any]] = []
    for (context_symbol, trade_date), group in working.groupby(
        ["context_symbol", "trade_date"], sort=True
    ):
        date = pd.Timestamp(trade_date)
        cutoff_at = date.tz_localize(settings.timezone) + pd.Timedelta(
            settings.prediction_time
        )
        usable = group[group["bar_end"] <= cutoff_at].sort_values(
            "timestamp", kind="stable"
        )
        if usable.empty:
            continue
        row: dict[str, Any] = {
            "context_symbol": str(context_symbol),
            "trade_date": date,
        }
        row.update(
            _context_base_row(usable, bar_minutes=settings.context_bar_minutes)
        )
        row["minutes_stale"] = float(
            (cutoff_at - usable["bar_end"].max()).total_seconds() / 60.0
        )
        rows.append(row)
    base = pd.DataFrame(rows)
    indexed = {
        str(name): group.set_index("trade_date")
        for name, group in base.groupby("context_symbol", sort=False)
    }
    stock_rows: list[dict[str, Any]] = []
    for symbol, sector in SECTOR_BY_SYMBOL.items():
        required = ("SET", "SET50", sector)
        shared = set(indexed[required[0]].index)
        for name in required[1:]:
            shared &= set(indexed[name].index)
        for date in sorted(shared):
            row = {"symbol": symbol, "trade_date": pd.Timestamp(date)}
            for alias, name in (("set", "SET"), ("set50", "SET50"), ("sector", sector)):
                values = indexed[name].loc[date]
                for feature in (
                    "return_from_open",
                    "range_pct",
                    "realized_variance",
                    "last_bar_return",
                    "last_30m_return",
                    "last_60m_return",
                    "jump_ratio",
                    "activity_acceleration",
                    "minutes_stale",
                ):
                    row[f"context_{alias}_{feature}"] = float(values[feature])
            peer_values = [
                indexed[name].loc[date]
                for name in PEERS_BY_SYMBOL[symbol]
                if name in indexed and date in indexed[name].index
            ]
            if peer_values:
                peer_returns = np.asarray(
                    [float(values["return_from_open"]) for values in peer_values]
                )
                peer_last_returns = np.asarray(
                    [float(values["last_bar_return"]) for values in peer_values]
                )
                peer_activity = np.asarray(
                    [float(values["activity_acceleration"]) for values in peer_values]
                )
                peer_volume = np.asarray(
                    [float(values["volume_acceleration"]) for values in peer_values]
                )
                row.update(
                    {
                        "peer_return_mean": float(peer_returns.mean()),
                        "peer_return_dispersion": float(peer_returns.std(ddof=0)),
                        "peer_positive_breadth": float((peer_returns > 0.0).mean()),
                        "peer_last_bar_return_mean": float(peer_last_returns.mean()),
                        "peer_activity_acceleration_mean": float(peer_activity.mean()),
                        "peer_volume_acceleration_mean": float(peer_volume.mean()),
                        "peer_coverage_ratio": len(peer_values)
                        / len(PEERS_BY_SYMBOL[symbol]),
                    }
                )
            else:
                row.update(
                    {
                        "peer_return_mean": 0.0,
                        "peer_return_dispersion": 0.0,
                        "peer_positive_breadth": 0.0,
                        "peer_last_bar_return_mean": 0.0,
                        "peer_activity_acceleration_mean": 0.0,
                        "peer_volume_acceleration_mean": 0.0,
                        "peer_coverage_ratio": 0.0,
                    }
                )
            if "S50F" in indexed and date in indexed["S50F"].index:
                future = indexed["S50F"].loc[date]
                row.update(
                    {
                        "futures_available": 1.0,
                        "futures_return_from_open": float(future["return_from_open"]),
                        "futures_last_bar_return": float(future["last_bar_return"]),
                        "futures_last_30m_return": float(future["last_30m_return"]),
                        "futures_last_60m_return": float(future["last_60m_return"]),
                        "futures_realized_variance": float(future["realized_variance"]),
                        "futures_activity_acceleration": float(future["activity_acceleration"]),
                        "futures_minutes_stale": float(future["minutes_stale"]),
                        "spot_futures_divergence_30m": float(
                            future["last_30m_return"]
                            - indexed["SET50"].loc[date]["last_30m_return"]
                        ),
                    }
                )
            else:
                row.update(
                    {
                        "futures_available": 0.0,
                        "futures_return_from_open": 0.0,
                        "futures_last_bar_return": 0.0,
                        "futures_last_30m_return": 0.0,
                        "futures_last_60m_return": 0.0,
                        "futures_realized_variance": 0.0,
                        "futures_activity_acceleration": 0.0,
                        "futures_minutes_stale": 0.0,
                        "spot_futures_divergence_30m": 0.0,
                    }
                )
            stock_rows.append(row)
    return pd.DataFrame(stock_rows)


def _add_calendar_features(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    dates = pd.to_datetime(result["trade_date"])
    angle = 2.0 * np.pi * dates.dt.dayofweek / 5.0
    result["day_of_week_sin"] = np.sin(angle)
    result["day_of_week_cos"] = np.cos(angle)
    result["is_month_end"] = dates.dt.is_month_end.astype(float)
    result["is_quarter_end"] = dates.dt.is_quarter_end.astype(float)
    return result


def _definition(
    name: str, family: str, formula: str, rationale: str, availability: str
) -> FeatureDefinition:
    return FeatureDefinition(name, family, formula, rationale, availability)


def feature_catalog(feature_columns: tuple[str, ...]) -> pd.DataFrame:
    """Return a complete formula/rationale/availability record for every feature."""

    definitions: dict[str, FeatureDefinition] = {}

    def add(names: list[str], family: str, formula: str, rationale: str, availability: str) -> None:
        for name in names:
            definitions[name] = _definition(name, family, formula, rationale, availability)

    add(
        [
            "cutoff_tick_parity", "cutoff_tick_band", "cutoff_tick_size",
            "cutoff_band_position", "cutoff_distance_to_lower_band_ticks",
            "cutoff_distance_to_upper_band_ticks", "cutoff_mod4_sin",
            "cutoff_mod4_cos", "cutoff_mod5_sin", "cutoff_mod5_cos",
            "cutoff_mod10_sin", "cutoff_mod10_cos", "cutoff_distance_to_grid_5",
            "cutoff_distance_to_grid_10", "cutoff_distance_to_grid_20",
            "cutoff_vs_previous_close_ticks",
        ],
        "lattice",
        "q(P_cutoff), q mod m, and distances measured on the official SET tick lattice",
        "Represents the exact state whose future parity determines the target and round-price clustering.",
        "Latest complete stock bar with bar_end <= 15:45 plus previous completed daily close.",
    )
    add(
        [
            "intraday_return_from_open", "intraday_range_ticks",
            "intraday_sum_bar_range_ticks", "intraday_total_variation_ticks",
            "intraday_realized_variance_ticks", "intraday_bipower_variation_ticks",
            "intraday_total_body_ticks", "intraday_last_move_ticks",
            "intraday_last_bar_return", "intraday_last_30m_return",
            "intraday_last_60m_return",
            "intraday_last3_variation_share", "intraday_activity_acceleration",
            "intraday_zero_move_ratio", "intraday_reversal_ratio",
            "intraday_signed_terminal_run", "intraday_price_efficiency",
            "intraday_jump_ratio",
            "intraday_close_location", "intraday_bar_count", "intraday_minutes_stale",
            "intraday_parity_switch_ratio", "intraday_odd_ratio",
            "intraday_log_return_variance",
        ],
        "activity",
        "OHLC path statistics: sum|Delta q|, sum(Delta q)^2, ranges, reversals, and recency ratios",
        "Proxies the intensity and regime of price changes still likely before the closing auction.",
        "Complete stock bars with bar_end <= 15:45 only.",
    )
    add(
        [
            "intraday_log_cumulative_volume", "intraday_late_volume_share",
            "intraday_volume_acceleration", "intraday_late_volume_zscore",
            "intraday_volume_hhi", "intraday_signed_volume_proxy",
            "intraday_volume_per_range_tick", "intraday_amihud_proxy",
        ],
        "volume",
        "log(1+V), late V/V, sum(V_j/V)^2, signed-volume proxy, and return/volume ratios",
        "Measures activity, concentration, and a deliberately labelled OHLC volume-pressure proxy.",
        "Per-bar volume from complete stock bars with bar_end <= 15:45.",
    )
    add(
        [
            "previous_target", "odd_posterior_20", "odd_posterior_60",
            "odd_posterior_250", "flip_posterior_20", "flip_posterior_60",
            "flip_posterior_250", "transition_odd_probability_60",
            "poisson_lambda_proxy", "poisson_even_probability",
            "poisson_odd_probability", "ewma_tick_move_rate",
            "expected_remaining_tick_moves", "negative_binomial_dispersion",
            "negative_binomial_even_probability",
            "negative_binomial_odd_probability",
        ],
        "transition",
        "Beta(1,1) rolling posteriors and P[N even]=(1+exp(-2 lambda))/2",
        "Models prior cutoff-to-close parity transitions with smoothing and an activity-count approximation.",
        "Current cutoff bars plus targets strictly shifted from earlier completed trading days.",
    )
    add(
        [
            "previous_daily_return", "previous_daily_range_ticks",
            "previous_daily_log_volume", "daily_realized_volatility_5",
            "daily_realized_volatility_20", "daily_volume_ratio_20",
            "days_since_previous_trade",
        ],
        "daily_regime",
        "Lagged daily return, tick range, volume, rolling volatility, and trading-day gap",
        "Controls slower liquidity and volatility regimes without using target-day close.",
        "Daily observations completed strictly before the target trading day.",
    )
    context_columns = [
        f"context_{alias}_{feature}"
        for alias in ("set", "set50", "sector")
        for feature in (
            "return_from_open", "range_pct", "realized_variance",
            "last_bar_return", "last_30m_return", "last_60m_return",
            "jump_ratio", "activity_acceleration", "minutes_stale",
        )
    ] + [
        "relative_return_vs_set", "relative_return_vs_set50",
        "relative_return_vs_sector", "relative_return_vs_peers",
        "peer_return_mean", "peer_return_dispersion",
        "peer_positive_breadth", "peer_last_bar_return_mean",
        "peer_activity_acceleration_mean", "peer_volume_acceleration_mean",
        "peer_coverage_ratio", "futures_available", "futures_return_from_open",
        "futures_last_bar_return", "futures_last_30m_return",
        "futures_last_60m_return", "futures_realized_variance",
        "futures_activity_acceleration", "futures_minutes_stale",
        "spot_futures_divergence_30m",
    ]
    add(
        context_columns,
        "context",
        "Cutoff-safe market/sector OHLC returns, realized variance, range and stock-minus-context return",
        "Controls common market and sector activity that may alter late-session transition intensity.",
        "SET, SET50, sector, peer-stock and S50F bars with bar_end <= 15:45.",
    )
    add(
        ["day_of_week_sin", "day_of_week_cos", "is_month_end", "is_quarter_end"],
        "calendar_control",
        "Cyclic weekday encoding and calendar boundary indicators",
        "A control family for periodic auction/order-flow effects; retained only if OOF evidence supports it.",
        "Known before the trading day begins.",
    )
    # The final 10-minute candidate pool receives one explicit equation per
    # feature.  Group descriptions above remain useful for the wider research
    # catalog, while these overrides make the deployed mathematical contract
    # independently auditable.
    exact_formulas = {
        "cutoff_tick_parity": "q_c mod 2, where q_c is the official band-local SET tick index of C_J",
        "cutoff_mod4_sin": "sin(2*pi*(q_c mod 4)/4)",
        "cutoff_mod4_cos": "cos(2*pi*(q_c mod 4)/4)",
        "cutoff_vs_previous_close_ticks": "Q(C_J) - Q(C_previous_day), using the continuous cross-band tick coordinate Q",
        "intraday_last_move_ticks": "d_J = Q(C_J) - Q(C_{J-1})",
        "intraday_last_bar_return": "C_J/O_J - 1",
        "intraday_last_30m_return": "C_J/C_{J-k} - 1 where k is the configured 30-minute bar count (fall back to C_J/O_1 - 1 if history is shorter)",
        "intraday_signed_terminal_run": "sign(d_J) times the number of consecutive non-zero terminal d_j with sign(d_j)=sign(d_J)",
        "intraday_price_efficiency": "|Q(C_J)-Q(O_1)| / max(|Q(C_1)-Q(O_1)| + sum_{j=2..J}|d_j|, 1)",
        "intraday_jump_ratio": "max(0, RV-BPV)/max(RV,1), RV=sum d_j^2, BPV=(pi/2)sum |d_j||d_{j-1}|",
        "ewma_tick_move_rate": "sum w_j|d_j|/(10*sum w_j), w_j=0.5^(age_j*10/30), ticks per minute",
        "expected_remaining_tick_moves": "min(50, ewma_tick_move_rate * minutes_from_last_complete_bar_to_16:40)",
        "negative_binomial_odd_probability": "if cutoff parity is even: (1-G(-1))/2; if odd: (1+G(-1))/2, G(-1)=(1+2*m/k)^(-k), m=expected_remaining_tick_moves, k=mu^2/(variance-mu); Poisson limit if variance<=mu",
        "poisson_odd_probability": "if cutoff parity is even: (1-exp(-2*lambda))/2; if odd: (1+exp(-2*lambda))/2, lambda=(sum|d_j|/observed_minutes)*remaining_minutes",
        "flip_posterior_60": "(1 + sum_{i=t-60}^{t-1} 1[target_i != cutoff_parity_i]) / (2 + number of observed prior days), Beta(1,1) posterior",
    }
    exact_rationales = {
        "cutoff_tick_parity": "The close is odd exactly when the remaining displacement preserves or flips this parity.",
        "cutoff_mod4_sin": "Represents four-tick price clustering without imposing a discontinuous ordinal code.",
        "cutoff_mod4_cos": "Completes the two-dimensional cyclic representation of four-tick clustering.",
        "cutoff_vs_previous_close_ticks": "Measures signed same-day displacement on the true SET lattice, including tick-band crossings.",
        "intraday_last_move_ticks": "Captures the direction and size of the most recent completed tick displacement.",
        "intraday_last_bar_return": "Captures the latest configured-cadence candle direction and magnitude.",
        "intraday_last_30m_return": "Separates very recent momentum or reversal from the full-session path.",
        "intraday_signed_terminal_run": "Measures persistence of the latest non-zero tick direction while retaining its sign.",
        "intraday_price_efficiency": "Distinguishes directional paths from noisy paths with the same net displacement.",
        "intraday_jump_ratio": "Estimates the discontinuous share of tick variation relative to bipower variation.",
        "ewma_tick_move_rate": "Estimates current tick-event intensity with a 30-minute half-life.",
        "expected_remaining_tick_moves": "Scales recent intensity to the information gap before the conservative auction endpoint.",
        "negative_binomial_odd_probability": "Allows over-dispersed remaining tick counts when Poisson variance is too restrictive.",
        "poisson_odd_probability": "Converts an estimated remaining event count directly into final odd-parity probability.",
        "flip_posterior_60": "Regularizes the historical cutoff-to-close parity flip rate without using the current label.",
    }
    for name, formula in exact_formulas.items():
        base = definitions[name]
        definitions[name] = _definition(
            name,
            base.family,
            formula,
            exact_rationales[name],
            base.availability,
        )
    missing = sorted(set(feature_columns) - set(definitions))
    if missing:
        raise ValueError(f"Feature catalog is missing definitions: {missing}")
    return pd.DataFrame(
        [definitions[column].__dict__ for column in feature_columns]
    )


def _assemble_feature_rows(
    *,
    daily: pd.DataFrame,
    intraday: pd.DataFrame,
    market_context: pd.DataFrame,
    settings: V2Settings,
) -> tuple[pd.DataFrame, tuple[str, ...], pd.DataFrame]:
    """Assemble labeled history and optional unlabeled prediction dates."""

    stock, audit = _build_stock_intraday(intraday, settings)
    daily_features = _daily_history_features(
        daily, target_dates=stock[["symbol", "trade_date"]]
    )
    combined = stock.merge(
        daily_features,
        on=["symbol", "trade_date"],
        how="inner",
        validate="one_to_one",
    )
    combined = _add_lattice_features(combined)
    combined = _add_transition_features(combined)
    context = _build_context(market_context, settings)
    combined = combined.merge(
        context,
        on=["symbol", "trade_date"],
        how="inner",
        validate="one_to_one",
    )
    combined["relative_return_vs_set"] = (
        combined["intraday_return_from_open"]
        - combined["context_set_return_from_open"]
    )
    combined["relative_return_vs_set50"] = (
        combined["intraday_return_from_open"]
        - combined["context_set50_return_from_open"]
    )
    combined["relative_return_vs_sector"] = (
        combined["intraday_return_from_open"]
        - combined["context_sector_return_from_open"]
    )
    combined["relative_return_vs_peers"] = (
        combined["intraday_return_from_open"] - combined["peer_return_mean"]
    )
    combined = _add_calendar_features(combined)

    excluded = {
        *METADATA_COLUMNS,
        "cutoff_price",
        "cutoff_tick_coordinate",
        "intraday_first_open",
        "previous_close",
        "previous_close_tick_coordinate",
    }
    feature_columns = tuple(
        column for column in combined.columns if column not in excluded
    )
    combined = combined.sort_values(
        ["symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    return combined, feature_columns, audit


def build_v2_features(
    *,
    daily: pd.DataFrame,
    intraday: pd.DataFrame,
    market_context: pd.DataFrame,
    settings: V2Settings,
) -> V2FeatureSet:
    """Build one finite, leakage-safe Development row per symbol/trade date."""

    combined, feature_columns, audit = _assemble_feature_rows(
        daily=daily,
        intraday=intraday,
        market_context=market_context,
        settings=settings,
    )
    development = settings.development
    combined = combined[
        (combined["trade_date"] >= development.start_date)
        & (combined["trade_date"] < development.end_date_exclusive)
        & combined["target"].notna()
    ].copy()
    bad_sources = sorted(
        set(combined["target_source"].astype(str))
        - {development.required_target_source}
    )
    if bad_sources:
        raise ValueError(
            "Development target source is not homogeneous: " f"{bad_sources}"
        )
    combined["target"] = combined["target"].astype(int)
    combined = combined.dropna(subset=list(feature_columns))
    matrix = combined.loc[:, feature_columns].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError("Task 1 V2 feature matrix contains non-finite values")
    if (combined["trade_date"] >= development.sealed_test_start).any():
        raise ValueError("Sealed Test rows entered the Task 1 V2 feature frame")
    combined = combined.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    return V2FeatureSet(
        frame=combined,
        feature_columns=feature_columns,
        catalog=feature_catalog(feature_columns),
        cutoff_audit=audit,
    )


def build_v2_prediction_features(
    *,
    daily: pd.DataFrame,
    intraday: pd.DataFrame,
    market_context: pd.DataFrame,
    settings: V2Settings,
    trade_date: pd.Timestamp,
) -> V2FeatureSet:
    """Build unlabeled features for one date without reading its closing target."""

    requested = pd.Timestamp(trade_date).normalize()
    combined, feature_columns, audit = _assemble_feature_rows(
        daily=daily[daily["trade_date"] < requested].copy(),
        intraday=intraday[intraday["trade_date"] <= requested].copy(),
        market_context=market_context[
            market_context["trade_date"] <= requested
        ].copy(),
        settings=settings,
    )
    selected = combined[combined["trade_date"] == requested].copy()
    if set(selected["symbol"].astype(str)) != set(SECTOR_BY_SYMBOL):
        raise ValueError(
            f"Prediction date {requested.date()} does not contain both Task 1 symbols"
        )
    matrix = selected.loc[:, feature_columns].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError("Task 1 V2 prediction features contain non-finite values")
    selected["target"] = pd.NA
    selected["target_source"] = "UNAVAILABLE_AT_PREDICTION"
    selected = selected.sort_values("symbol", kind="stable").reset_index(drop=True)
    prediction_audit = audit[audit["trade_date"] == requested].copy()
    return V2FeatureSet(
        frame=selected,
        feature_columns=feature_columns,
        catalog=feature_catalog(feature_columns),
        cutoff_audit=prediction_audit,
    )
