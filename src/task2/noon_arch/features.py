"""Causal intraday adaptations on an explicit, uncompressed trading clock.

Offset windows use trading minutes, not observed-row counts. Auction-window
gaps remain missing; only lunch and overnight closures leave the clock. EMA
decay is time-based (adjusted exponential mean), with a separate source-
coverage gate. All expensive non-linear window reductions run at daily
snapshots rather than materializing hundreds of full intraday feature columns.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from paper_cnn_arch.features import CORE, TATANE, _psar
from v3_arch.features import V3_FEATURE_ORDER


def divide(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a / b.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan)


class TradingWindows:
    def __init__(self, candles: pd.DataFrame, clock: pd.DataFrame, coverage: float):
        self.frame = candles
        self.ends = candles.clock_end.to_numpy(dtype=int)
        self.index = pd.to_timedelta(self.ends, unit="min")
        self.times = pd.Timestamp("2000-01-01") + self.index
        self.prefix = np.r_[0, np.cumsum(clock.observed.to_numpy(dtype=int))]
        self.minute_close = clock.close.to_numpy(dtype=float)
        self.minimum_coverage = coverage
        for name in ("open", "high", "low", "close", "volume"):
            setattr(self, name[0] if name != "volume" else "v",
                    pd.Series(candles[name].to_numpy(dtype=float), index=self.index))
        self.snapshots = np.r_[np.flatnonzero(candles.trade_date.to_numpy()[1:] != candles.trade_date.to_numpy()[:-1]), len(candles) - 1]

    @staticmethod
    def horizon(period: int) -> int:
        return period * 30

    def coverage(self, horizon: int) -> pd.Series:
        start = self.ends - horizon
        amount = self.prefix[self.ends] - self.prefix[np.maximum(start, 0)]
        return pd.Series(np.where(start >= 0, amount / horizon, np.nan), index=self.index)

    def gate(self, values: pd.Series, horizon: int) -> pd.Series:
        return values.where(self.coverage(horizon).ge(self.minimum_coverage))

    def rolling(self, values: pd.Series, horizon: int, operation: str) -> pd.Series:
        window = values.rolling(pd.Timedelta(minutes=horizon), min_periods=2, closed="right")
        return self.gate(getattr(window, operation)(), horizon)

    def mean(self, values: pd.Series, horizon: int) -> pd.Series:
        return self.rolling(values, horizon, "mean")

    def lag_close(self, horizon: int) -> pd.Series:
        # Every duration uses the exact M1 price at the same historical clock
        # boundary. A prior coarse endpoint would silently lengthen the return
        # horizon when a final/auction candle is partial. Missing stays missing.
        positions = self.ends - horizon - 1
        result = self.minute_close[np.maximum(positions, 0)].copy()
        result[positions < 0] = np.nan
        return pd.Series(result, index=self.index)

    def ema(self, values: pd.Series, period: int, wilder: bool = False) -> pd.Series:
        alpha = 1 / period if wilder else 2 / (period + 1)
        half_life = -30 * np.log(2) / np.log1p(-alpha)
        result = values.ewm(halflife=pd.Timedelta(minutes=half_life), times=self.times,
                            min_periods=2, adjust=True, ignore_na=False).mean()
        return self.gate(result, self.horizon(period))

    def wma(self, values: pd.Series, horizon: int) -> pd.Series:
        times = self.ends.astype(float)
        left = np.searchsorted(times, times - horizon, side="right")
        valid = values.notna().to_numpy()
        data = np.where(valid, values.to_numpy(), 0)
        def sums(array):
            prefix = np.r_[0., np.cumsum(array)]
            return prefix[np.arange(len(times)) + 1] - prefix[left]
        origin = times - horizon
        numerator = sums(data * times) - origin * sums(data)
        denominator = sums(valid * times) - origin * sums(valid)
        result = pd.Series(np.divide(numerator, denominator, out=np.full(len(times), np.nan),
                                    where=denominator > 0), index=self.index)
        return self.gate(result.where(sums(valid) >= 2), horizon)

    def snapshot_reduce(self, values: pd.Series, horizon: int, operation) -> np.ndarray:
        result = np.full(len(self.snapshots), np.nan)
        coverage = self.coverage(horizon).to_numpy()
        data = values.to_numpy()
        for row, position in enumerate(self.snapshots):
            if not coverage[position] >= self.minimum_coverage:
                continue
            left = np.searchsorted(self.ends, self.ends[position] - horizon, side="right")
            window = data[left:position + 1]
            window = window[np.isfinite(window)]
            if len(window) >= 2:
                result[row] = operation(window)
        return result

    def take(self, value: pd.Series) -> np.ndarray:
        return value.to_numpy()[self.snapshots]


def rsi(w: TradingWindows, period: int) -> pd.Series:
    change = w.c.diff()
    gain, loss = w.ema(change.clip(lower=0), period, True), w.ema((-change).clip(lower=0), period, True)
    result = 100 - 100 / (1 + divide(gain, loss))
    return result.mask(loss.eq(0) & gain.gt(0), 100).mask(loss.eq(0) & gain.eq(0), 50)


def core(w: TradingWindows, periods: list[int]) -> np.ndarray:
    returns = w.c / w.c.shift() - 1
    results = []
    for period in periods:
        horizon = w.horizon(period)
        drawdown = w.snapshot_reduce(w.c, horizon,
                    lambda x: -np.min(x / np.maximum.accumulate(x) - 1))
        values = [w.take(w.gate(divide(w.c, w.lag_close(horizon)) - 1, horizon)),
                  w.take(w.mean(returns, horizon)), w.take(w.rolling(returns, horizon, "std")),
                  w.take(w.mean(returns.gt(0).where(returns.notna()), horizon)),
                  w.take(divide(w.c, w.mean(w.c, horizon)) - 1),
                  w.take(divide(w.c, w.ema(w.c, period)) - 1),
                  w.take(rsi(w, period)), drawdown]
        results.append(np.stack(values, axis=1))
    return np.stack(results, axis=2)


def tatane(w: TradingWindows, periods: list[int]) -> np.ndarray:
    c, h, low, volume = w.c, w.h, w.l, w.v
    typical = (h + low + c) / 3
    flow = typical * volume
    previous = c.shift()
    tr = pd.concat([h - low, (h - previous).abs(), (low - previous).abs()], axis=1).max(axis=1)
    up, down = h.diff(), -low.diff()
    plus = up.where(up.gt(down) & up.gt(0), 0).where(h.notna())
    minus = down.where(down.gt(up) & down.gt(0), 0).where(low.notna())
    multiplier = divide(2 * c - h - low, h - low).mask(h.eq(low), 0)
    observed = h.notna() & low.notna()
    sar = pd.Series(np.nan, index=w.index)
    # SAR is an event-update indicator; empty clock slots do not create events.
    sar.loc[observed] = _psar(h.loc[observed].reset_index(drop=True),
                              low.loc[observed].reset_index(drop=True)).to_numpy()
    by_period = []
    for n in periods:
        horizon = w.horizon(n)
        ema = w.ema(c, n)
        ema2 = w.ema(ema, n)
        ema3 = w.ema(ema2, n)
        fast = w.ema(c, max(2, n // 2))
        positive = flow.where(typical.diff().gt(0), 0).where(typical.notna())
        negative = flow.where(typical.diff().lt(0), 0).where(typical.notna())
        positive_sum, negative_sum = w.rolling(positive, horizon, "sum"), w.rolling(negative, horizon, "sum")
        gains = w.rolling(c.diff().clip(lower=0), horizon, "sum")
        losses = w.rolling((-c.diff()).clip(lower=0), horizon, "sum")
        kst = sum(k * w.mean(divide(c, w.lag_close(k * horizon)) - 1,
                             w.horizon(max(2, n // 3))) for k in range(1, 5))
        smooth_tr = w.ema(tr, n, True)
        dmi = 100 * divide(w.ema(plus, n, True) - w.ema(minus, n, True), smooth_tr)
        mad = w.snapshot_reduce(typical, horizon, lambda x: np.mean(np.abs(x - x.mean())))
        cci_numerator = w.take(typical - w.mean(typical, horizon))
        cci = np.divide(cci_numerator, .015 * mad, out=np.full(len(mad), np.nan), where=mad > 0)
        drawdown = w.snapshot_reduce(c, horizon, lambda x: -np.min(x / np.maximum.accumulate(x) - 1))
        values = {
            "rsi": w.take(rsi(w, n)),
            "williams_r": w.take(-100 * divide(w.rolling(h, horizon, "max") - c,
                                               w.rolling(h, horizon, "max") - w.rolling(low, horizon, "min"))),
            "mfi": w.take(100 * divide(positive_sum, positive_sum + negative_sum)),
            "macd": w.take(fast - ema), "ppo": w.take(100 * (divide(fast, ema) - 1)),
            "roc": w.take(w.gate(divide(c, w.lag_close(horizon)) - 1, horizon)),
            "cmf": w.take(divide(w.rolling(multiplier * volume, horizon, "sum"), w.rolling(volume, horizon, "sum"))),
            "cmo": w.take(100 * divide(gains - losses, gains + losses)),
            "sma": w.take(w.mean(c, horizon)), "ema": w.take(ema),
            "wma": w.take(w.wma(c, horizon)),
            "hma": w.take(w.wma(2 * w.wma(c, w.horizon(max(2, n // 2))) - w.wma(c, horizon),
                                 w.horizon(max(2, int(np.sqrt(n)))))),
            "tema": w.take(3 * ema - 3 * ema2 + ema3), "cci": cci,
            "dpo": w.take(w.lag_close(w.horizon(n // 2 + 1)) - w.mean(c, horizon)),
            "kst": w.take(w.gate(kst, 4 * horizon)),
            "eom": w.take(w.mean(divide(((h + low) / 2).diff() * (h - low), volume), horizon)),
            "dmi": w.take(dmi), "psar": w.take(w.mean(divide(c, sar) - 1, horizon)),
            "volume": w.take(w.mean(volume, horizon)), "drawdown": drawdown,
        }
        by_period.append(np.stack([values[name] for name in TATANE], axis=1))
    return np.stack(by_period, axis=2).reshape(len(w.snapshots), -1)


def tabular(w: TradingWindows) -> np.ndarray:
    c, h, low, volume = w.c, w.h, w.l, w.v
    data = w.frame
    daily = data.groupby("trade_date", sort=True).agg(open=("session_open", "first"), close=("session_close", "first"))
    gap = daily.open / daily.close.shift() - 1
    previous = c.shift()
    tr = pd.concat([h - low, (h - previous).abs(), (low - previous).abs()], axis=1).max(axis=1)
    atr = pd.Series(w.take(w.ema(tr, 14, True)), index=daily.index).shift()
    returns = c / c.shift() - 1
    volatility = pd.Series(w.take(w.rolling(returns, 150, "std")), index=daily.index)
    rate = np.log1p(volume)
    mean_volume = w.mean(volume, 600)
    price_bias = (data.high + data.low) / 2
    numerator = (price_bias * data.volume).groupby(data.trade_date).sum(min_count=1)
    denominator = data.volume.groupby(data.trade_date).sum(min_count=1)
    vwap = numerator / denominator.replace(0, np.nan)
    session_coverage = data.groupby("trade_date").observed_minutes.sum() / data.groupby("trade_date").expected_minutes.sum()
    vwap = vwap.where(session_coverage.ge(w.minimum_coverage))
    result = {f"r{k}": w.take(w.gate(divide(c, w.lag_close(k * 30)) - 1, k * 30)) for k in [1, 2, 5, 20]}
    result.update({
        "mom_diff_1_5": result["r1"] - result["r5"],
        "dist_sma20": w.take(divide(c, w.mean(c, 600)) - 1),
        "rsi14": w.take(rsi(w, 14)), "rv5": volatility.to_numpy(),
        "vol_z20": w.take(divide(volume - mean_volume, w.rolling(volume, 600, "std"))),
        "vol_trend5": w.take(w.mean(rate, 150) - w.mean(rate, 600)),
        "gap": gap.to_numpy(),
        "gap_atr": (gap / (atr / daily.close.shift()).replace(0, np.nan)).to_numpy(),
        "gap_rv_ratio": (gap / (volatility.shift() + 1e-8)).to_numpy(),
        "r_open_to_cutoff": (daily.close / daily.open - 1).to_numpy(),
        "vwap_drift": (daily.close / vwap - 1).to_numpy(),
    })
    return np.stack([result[name] for name in V3_FEATURE_ORDER], axis=1)


def build_features(candles: pd.DataFrame, clock: pd.DataFrame, cfg: dict) -> dict:
    windows = TradingWindows(candles, clock, cfg["coverage"])
    periods = cfg["paper"]["representation"]
    result = {"dates": candles.trade_date.iloc[windows.snapshots].to_numpy(),
              "tabular": tabular(windows),
              "tatane": tatane(windows, periods["tatane"]["periods"]),
              "proposed": core(windows, periods["proposed"]["periods"])[:, None]}
    for name in ["tabular", "tatane", "proposed"]:
        value = result[name]
        result[name] = np.where(np.isfinite(value), value, np.nan).astype(np.float32)
    return result
