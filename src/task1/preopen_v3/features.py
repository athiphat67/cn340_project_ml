"""Causal daily feature extraction shared by research and deployment."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import date_value
from .target import close_parity, integer_baht

FAMILIES = ("position", "history", "dynamics", "liquidity", "context", "intraday")
COMPACT_PROFILES = {
    "phase2": ("position_mod2_sin", "position_mod2_cos"),
    "phase3": ("position_mod2_sin", "position_mod2_cos", "atr_baht_20"),
}
BALANCED_CORE = (
    "position_mod2_sin", "position_mod2_cos", "atr_baht_20",
    "previous_move_atr20", "momentum5_atr20", "previous_close_location",
    "relative_log_volume20", "odd_balance20",
)
BALANCED_EXTRA = ("previous_body_atr20", "volatility_ratio5_20")
BALANCED_PROFILES = {
    "balanced8": BALANCED_CORE,
    "balanced10": BALANCED_CORE + BALANCED_EXTRA,
    "balanced12": BALANCED_CORE + BALANCED_EXTRA + ("parity_switch20", "peer_momentum5_atr20"),
}
PROFILE_FAMILIES = {
    "position": ("position",),
    "history": ("position", "history"),
    "dynamics": ("position", "history", "dynamics", "liquidity"),
    "context": ("position", "history", "dynamics", "liquidity", "context"),
    "intraday": FAMILIES,
}
MINUTE_FEATURE_NAMES = (
    "intraday_return_observed", "intraday_range_observed", "intraday_realized_vol_observed",
    "intraday_return_last30", "intraday_last30_coverage", "intraday_staleness_minutes",
    "intraday_observed_bars",
)


def _empty_minute_summary(config):
    return pd.DataFrame({"symbol": pd.Series(dtype=str),
                         "feature_date": pd.Series(dtype="datetime64[ns]"),
                         **{name: pd.Series(dtype=float) for name in MINUTE_FEATURE_NAMES},
                         "intraday_max_used_at": pd.DatetimeIndex([], tz=config["timezone"])})


def _divide(a, b):
    return a / b.replace(0, np.nan)


def minute_summary(bars: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Describe only observed completed bars through prior-session 15:45.

    The existing source stops at 15:45; this is NOT a closing-auction signal.
    Missing minutes are not filled and volume is not treated as exchange volume.
    """
    required = {"symbol", "trade_date", "bar_end", "open", "high", "low", "close", "fully_observed"}
    if not required.issubset(bars.columns):
        raise ValueError("Missing minute input schema")
    if bars.empty:
        return _empty_minute_summary(config)
    if bars.duplicated(["symbol", "bar_end"]).any():
        raise ValueError("Duplicate minute timestamps")
    bars = bars.copy()
    bars["trade_date"] = pd.to_datetime(bars.trade_date)
    ends = pd.to_datetime(bars.bar_end)
    if ends.dt.tz is None:
        raise ValueError("Minute bar_end must be timezone-aware")
    ends = ends.dt.tz_convert(config["timezone"])
    cutoff = bars.trade_date.dt.tz_localize(config["timezone"]) + pd.Timedelta(config["minute_cutoff"])
    start = bars.trade_date.dt.tz_localize(config["timezone"]) + pd.Timedelta("09:55:00")
    prices = bars[["open", "high", "low", "close"]].astype(float)
    valid = (bars.fully_observed.eq(True) & (ends <= cutoff) & (ends >= start)
             & ends.dt.tz_localize(None).dt.normalize().eq(bars.trade_date)
             & np.isfinite(prices).all(axis=1) & (prices > 0).all(axis=1)
             & (prices.high >= prices.max(axis=1)) & (prices.low <= prices.min(axis=1)))
    bars = bars.loc[valid].copy()
    bars["bar_end"] = ends.loc[valid]
    records = []
    for (symbol, day), group in bars.groupby(["symbol", "trade_date"], sort=True):
        group = group.sort_values("bar_end")
        cut = day.tz_localize(config["timezone"]) + pd.Timedelta(config["minute_cutoff"])
        last = group.loc[group.bar_end > cut - pd.Timedelta(minutes=30)]
        if len(group) < config["minimum_minute_bars"] or last.empty:
            continue
        close = group.close.astype(float)
        log_moves = np.log(close).diff()
        row = {
            "symbol": symbol, "feature_date": day,
            "intraday_return_observed": float(close.iloc[-1] / float(group.open.iloc[0]) - 1),
            "intraday_range_observed": float((group.high.max() - group.low.min()) / close.iloc[-1]),
            "intraday_realized_vol_observed": float(np.sqrt(np.square(log_moves).sum())),
            "intraday_return_last30": float(last.close.iloc[-1] / last.open.iloc[0] - 1),
            "intraday_last30_coverage": len(last) / 30,
            "intraday_staleness_minutes": (cut - group.bar_end.iloc[-1]).total_seconds() / 60,
            "intraday_observed_bars": len(group),
            "intraday_max_used_at": group.bar_end.max(),
        }
        if "available_at" in group:
            available = pd.to_datetime(group.available_at)
            if available.dt.tz is None or available.isna().any() or (available < group.bar_end).any():
                raise ValueError("Invalid minute publication timestamps")
            row["intraday_max_used_at"] = max(row["intraday_max_used_at"], available.max())
        records.append(row)
    return pd.DataFrame(records) if records else _empty_minute_summary(config)


def build_features(daily: pd.DataFrame, config: dict, *, sessions=None,
                   minutes: pd.DataFrame | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """One row per target session; all price/history input is shifted one session.

    Reindex before shifting so a quarantined session cannot silently become a
    multi-day lag. Current-session close is never used in a feature.
    """
    if config.get("feature_mode") == "balanced":
        if minutes is not None:
            raise ValueError("Balanced experiment uses daily data only")
        return build_balanced_features(daily, config, sessions=sessions)
    if config.get("feature_mode") == "compact":
        if minutes is not None:
            raise ValueError("Compact experiment uses daily data only")
        return build_compact_features(daily, config, sessions=sessions)
    if daily.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Duplicate daily rows")
    dates = pd.DatetimeIndex(sorted(set(pd.to_datetime(sessions if sessions is not None else daily.trade_date.unique()))))
    if dates.empty or dates.tz is not None or not dates.equals(dates.normalize()):
        raise ValueError("Invalid session grid")
    records, catalog = [], {}
    for symbol in config["symbols"]:
        stock = daily.loc[daily.symbol == symbol].set_index("trade_date").reindex(dates)
        f = pd.DataFrame(index=dates)
        close = stock.close.astype(float)
        prior = close.shift(1)
        ret = close.pct_change(fill_method=None)
        parity = close.map(lambda value: close_parity(value) if pd.notna(value) else np.nan)
        whole = close.map(lambda value: integer_baht(value) if pd.notna(value) else np.nan)
        change = parity.ne(parity.shift()).where(parity.notna() & parity.shift().notna()).astype(float)
        true_range = pd.concat([stock.high - stock.low, (stock.high - close.shift()).abs(), (stock.low - close.shift()).abs()], axis=1).max(axis=1).where(close.notna())

        def add(name, values, family, formula, reason):
            f[name] = values
            catalog[name] = {
                "feature": name, "family": family, "formula": formula,
                "rationale": reason,
                "availability": "Completed sessions strictly before target_date; publication time < target deadline",
            }

        add("previous_close", prior, "position", "C[t-1] (raw baht)", "Price level and price-band changes")
        add("previous_integer_parity", parity.shift(), "position", "floor(C[t-1]) mod 2", "Persistence baseline state")
        add("previous_fraction_baht", (close - whole).shift(), "position", "C[t-1] - floor(C[t-1])", "Position inside a one-baht label interval")
        add("distance_up_baht", 1 - (close - whole).shift(), "position", "floor(C[t-1])+1-C[t-1]", "Upward distance to next parity boundary")
        add("position_mod2_sin", np.sin(np.pi * prior), "position", "sin(pi*C[t-1])", "Smooth two-baht periodic position")
        add("position_mod2_cos", np.cos(np.pi * prior), "position", "cos(pi*C[t-1])", "Smooth two-baht periodic position")
        add("two_baht_tick_band", (prior >= 400).where(prior.notna()).astype(float), "position", "1[C[t-1]>=400]", "Structural even-price grid; not a guarantee price remains in this band")
        for window in config["rolling_windows"]:
            add(f"odd_share_{window}", parity.rolling(window, min_periods=window).mean().shift(), "history", f"mean(parity[t-{window}:t])", "Historical class frequency")
            add(f"switch_share_{window}", change.rolling(window, min_periods=window).mean().shift(), "history", f"mean(parity[d]!=parity[d-1]), last {window} completed sessions", "Parity switching rate")
        add("previous_parity_switch", change.shift(), "history", "parity[t-1]!=parity[t-2]", "Most recent change of integer parity")
        for lag in config["return_lags"]:
            add(f"return_{lag}", (close / close.shift(lag) - 1).shift(), "dynamics", f"C[t-1]/C[t-1-{lag}]-1", "Lagged direction and momentum")
        add("previous_body", _divide(close - stock.open, stock.open).shift(), "dynamics", "(C-O)/O on t-1", "Previous full-session buying/selling direction")
        add("previous_range", _divide(stock.high - stock.low, close).shift(), "dynamics", "(H-L)/C on t-1", "Previous full-session amplitude")
        add("previous_close_location", _divide(close - stock.low, stock.high - stock.low).shift(), "dynamics", "(C-L)/(H-L) on t-1; missing for flat bars", "Close position inside prior range")
        add("previous_open_gap", (stock.open / close.shift() - 1).shift(), "dynamics", "O[t-1]/C[t-2]-1", "Previous session overnight adjustment")
        for window in config["rolling_windows"]:
            add(f"volatility_{window}", ret.rolling(window, min_periods=window).std().shift(), "dynamics", f"std(daily return), prior {window} sessions", "Uncertainty in next-session displacement")
            add(f"ma_distance_{window}", (close / close.rolling(window, min_periods=window).mean() - 1).shift(), "dynamics", f"C/mean(C,{window})-1 at t-1", "Trend versus recent level")
            atr = true_range.rolling(window, min_periods=window).mean().shift()
            add(f"atr_baht_{window}", atr, "dynamics", f"mean(true_range,{window}) at t-1 in baht", "Typical movement relative to one-baht label intervals")
            add(f"boundary_distance_atr_{window}", _divide(np.minimum(f.previous_fraction_baht, f.distance_up_baht), atr), "dynamics", f"min(fraction,1-fraction)/ATR({window})", "Boundary proximity relative to movement size")
            add(f"relative_volume_{window}", _divide(stock.volume, stock.volume.rolling(window, min_periods=window).mean()).shift(), "liquidity", f"V/mean(V,{window}) at t-1", "Activity relative to own history")
        add("previous_log_volume", np.log1p(stock.volume).shift(), "liquidity", "log(1+V[t-1])", "Scale-stable reported exchange volume")
        add("previous_zero_volume", stock.volume.eq(0).where(stock.volume.notna()).astype(float).shift(), "liquidity", "1[V[t-1]==0]", "Observable zero-trading flag")
        add("previous_illiquidity", _divide(ret.abs(), close * stock.volume).shift() * 1e8, "liquidity", "1e8*abs(return)/(C*V) at t-1", "Daily price response per approximate traded value; not order-book depth")
        # Target-session weekday and elapsed calendar days are known in advance.
        add("target_weekday_sin", np.sin(2 * np.pi * dates.dayofweek / 5), "context", "sin(2*pi*target_weekday/5)", "Known calendar seasonality")
        add("target_weekday_cos", np.cos(2 * np.pi * dates.dayofweek / 5), "context", "cos(2*pi*target_weekday/5)", "Known calendar seasonality")
        add("calendar_gap_days", pd.Series(dates, index=dates).diff().dt.days, "context", "target_date-previous_session_date", "Weekend/holiday information delay")
        f["symbol"] = symbol
        f["target_date"] = dates
        f["feature_date"] = pd.Series(dates, index=dates).shift()
        f["history_sessions"] = close.notna().astype(int).cumsum().shift().fillna(0)
        f["max_used_at"] = pd.to_datetime(stock.available_at).cummax().shift()
        records.append(f.reset_index(drop=True))
    frame = pd.concat(records, ignore_index=True)
    # Other-stock context uses only the two verified raw-price primary stocks.
    for column in ["return_1", "return_5", "volatility_20"]:
        lookup = frame.pivot(index="target_date", columns="symbol", values=column)
        name = f"other_stock_{column}"
        for symbol in config["symbols"]:
            peer = [s for s in config["symbols"] if s != symbol]
            if len(peer) != 1:
                raise ValueError("This context contract requires exactly two primary stocks")
            mask = frame.symbol.eq(symbol)
            frame.loc[mask, name] = frame.loc[mask, "target_date"].map(lookup[peer[0]])
        catalog[name] = {"feature": name, "family": "context", "formula": f"Other primary stock's {column} from completed sessions", "rationale": "Limited two-stock context, not a SET index or sector proxy", "availability": "Both stocks' prior completed sessions"}
    frame["max_used_at"] = frame.groupby("target_date").max_used_at.transform("max")
    if minutes is not None:
        summary = minute_summary(minutes, config)
        frame = frame.merge(summary, on=["symbol", "feature_date"], how="left", validate="many_to_one")
        for name in summary:
            if name.startswith("intraday_") and name != "intraday_max_used_at":
                catalog[name] = {"feature": name, "family": "intraday", "formula": name.removeprefix("intraday_") + "; observed completed prior-session bars, 09:55..15:45", "rationale": "Prior-session observed price path; provisional source", "availability": "bar_end and (for live data) available_at before target deadline"}
        frame["max_used_at"] = frame[["max_used_at", "intraday_max_used_at"]].max(axis=1)
        frame = frame.drop(columns="intraday_max_used_at")
    feature_columns = list(catalog)
    frame[feature_columns] = frame[feature_columns].replace([np.inf, -np.inf], np.nan)
    return frame.sort_values(["target_date", "symbol"]).reset_index(drop=True), list(catalog.values())


def feature_columns(catalog: list[dict], profile: str) -> list[str]:
    explicit_profiles = {**COMPACT_PROFILES, **BALANCED_PROFILES}
    if profile in explicit_profiles:
        columns = list(explicit_profiles[profile])
        if not set(columns).issubset(row["feature"] for row in catalog):
            raise ValueError(f"Missing explicit feature schema for {profile}")
        return columns
    return [row["feature"] for row in catalog if row["family"] in PROFILE_FAMILIES[profile]]


def build_compact_features(daily: pd.DataFrame, config: dict, *, sessions=None) -> tuple[pd.DataFrame, list[dict]]:
    """Only three candidate predictors; auxiliary columns support timing and baselines.

    Phase retains a two-baht period rather than standardizing the raw price
    before computing its phase. ATR is calculated on completed raw prices in
    baht. Statistical scalers are applied later, exclusively inside model fits.
    """
    if daily.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Duplicate daily rows")
    dates = pd.DatetimeIndex(sorted(set(pd.to_datetime(sessions if sessions is not None else daily.trade_date.unique()))))
    if dates.empty or dates.tz is not None or not dates.equals(dates.normalize()):
        raise ValueError("Invalid session grid")
    frames = []
    for symbol in config["symbols"]:
        stock = daily.loc[daily.symbol == symbol].set_index("trade_date").reindex(dates)
        close = stock.close.astype(float)
        prior = close.shift()
        true_range = pd.concat([
            stock.high - stock.low,
            (stock.high - close.shift()).abs(),
            (stock.low - close.shift()).abs(),
        ], axis=1).max(axis=1).where(close.notna())
        # Argument reduction avoids price-dependent floating residue at integer
        # prices. A near-zero IQR of that residue otherwise amplifies it in a
        # RobustScaler. Snap only machine-epsilon trigonometric zeros, not prices.
        angle = np.pi * prior.mod(2)
        sine, cosine = np.sin(angle), np.cos(angle)
        epsilon = 8 * np.finfo(float).eps
        sine = sine.mask(sine.abs() < epsilon, 0.0)
        cosine = cosine.mask(cosine.abs() < epsilon, 0.0)
        frame = pd.DataFrame({
            "position_mod2_sin": sine,
            "position_mod2_cos": cosine,
            "atr_baht_20": true_range.rolling(20, min_periods=20).mean().shift(),
            "previous_close": prior,
            "previous_integer_parity": close.map(lambda value: close_parity(value) if pd.notna(value) else np.nan).shift(),
            "symbol": symbol, "target_date": dates,
            "feature_date": pd.Series(dates, index=dates).shift(),
            "calendar_gap_days": pd.Series(dates, index=dates).diff().dt.days,
            "history_sessions": close.notna().astype(int).cumsum().shift().fillna(0),
            "max_used_at": pd.to_datetime(stock.available_at).cummax().shift(),
        })
        frames.append(frame.reset_index(drop=True))
    catalog = [
        {"feature": "position_mod2_sin", "family": "position", "formula": "sin(pi*C[t-1])", "rationale": "Smooth position on the two-baht parity cycle"},
        {"feature": "position_mod2_cos", "family": "position", "formula": "cos(pi*C[t-1])", "rationale": "Paired phase coordinate; distinguishes integer-baht endpoints"},
        {"feature": "atr_baht_20", "family": "dynamics", "formula": "mean(max(H-L,abs(H-Cprev),abs(L-Cprev)),20) at t-1", "rationale": "Typical completed-session movement in baht relative to one-baht parity intervals"},
    ]
    for item in catalog:
        item["availability"] = "Completed sessions strictly before target_date; publication time < prediction deadline"
    return pd.concat(frames, ignore_index=True).sort_values(["target_date", "symbol"]).reset_index(drop=True), catalog


def build_balanced_features(daily: pd.DataFrame, config: dict, *, sessions=None) -> tuple[pd.DataFrame, list[dict]]:
    """Twelve explicit causal predictors, with nested 8/10/12-input profiles.

    Reuse the stable phase/ATR implementation. Normalize movement in historical
    ATR units, volume relative to its past mean, and volatility across past
    windows. No target-day observation or learned global scaler is consulted.
    """
    frame, catalog = build_compact_features(daily, config, sessions=sessions)
    dates = pd.DatetimeIndex(frame.target_date.unique()).sort_values()
    descriptions = {}
    for symbol in config["symbols"]:
        stock = daily.loc[daily.symbol == symbol].set_index("trade_date").reindex(dates)
        close = stock.close.astype(float)
        move = close.diff()
        parity = close.map(lambda value: close_parity(value) if pd.notna(value) else np.nan)
        switch = parity.ne(parity.shift()).where(parity.notna() & parity.shift().notna()).astype(float)
        mask = frame.symbol.eq(symbol)
        atr = pd.Series(frame.loc[mask, "atr_baht_20"].to_numpy(), index=dates)
        values = {
            "previous_move_atr20": _divide(move.shift(), atr),
            "momentum5_atr20": _divide((close - close.shift(5)).shift(), atr),
            "previous_close_location": _divide(close - stock.low, stock.high - stock.low).shift(),
            "relative_log_volume20": (np.log1p(stock.volume) - np.log1p(stock.volume.rolling(20, min_periods=20).mean())).shift(),
            "odd_balance20": (2 * parity.rolling(20, min_periods=20).mean() - 1).shift(),
            "previous_body_atr20": _divide((close - stock.open).shift(), atr),
            "volatility_ratio5_20": _divide(move.rolling(5, min_periods=5).std(), move.rolling(20, min_periods=20).std()).shift(),
            "parity_switch20": switch.rolling(20, min_periods=20).mean().shift(),
        }
        for name, values_for_symbol in values.items():
            frame.loc[mask, name] = values_for_symbol.to_numpy()
        descriptions.update({
            "previous_move_atr20": ("dynamics", "(C[t-1]-C[t-2])/ATR20[t-1]", "Latest completed move relative to typical baht movement"),
            "momentum5_atr20": ("dynamics", "(C[t-1]-C[t-6])/ATR20[t-1]", "Five-session momentum in the same volatility unit"),
            "previous_close_location": ("dynamics", "(C-L)/(H-L) at t-1; missing for flat bars", "Where the previous official close lies in its observed range"),
            "relative_log_volume20": ("liquidity", "log1p(V)-log1p(mean(V,20)) at t-1", "Trading activity relative to its own completed history"),
            "odd_balance20": ("history", "2*mean(floor(C)%2,20)-1 at t-1", "Recent integer-baht class balance on a centered scale"),
            "previous_body_atr20": ("dynamics", "(C[t-1]-O[t-1])/ATR20[t-1]", "Completed-session direction separated from the overnight gap"),
            "volatility_ratio5_20": ("dynamics", "std(price_change,5)/std(price_change,20) at t-1", "Short versus medium historical volatility regime"),
            "parity_switch20": ("history", "mean(parity[d]!=parity[d-1],20) at t-1", "Historical parity switching rather than only class frequency"),
        })
    if len(config["symbols"]) != 2:
        raise ValueError("Balanced peer context requires exactly two primary stocks")
    lookup = frame.pivot(index="target_date", columns="symbol", values="momentum5_atr20")
    for symbol in config["symbols"]:
        peer = next(value for value in config["symbols"] if value != symbol)
        mask = frame.symbol.eq(symbol)
        frame.loc[mask, "peer_momentum5_atr20"] = frame.loc[mask, "target_date"].map(lookup[peer])
    descriptions["peer_momentum5_atr20"] = ("context", "Other primary stock's completed momentum5_atr20", "Limited verified two-stock context, not a SET or sector index")
    for name, (family, formula, reason) in descriptions.items():
        catalog.append({"feature": name, "family": family, "formula": formula, "rationale": reason,
                        "availability": "Only completed sessions strictly before target_date; publication time < deadline"})
    frame["max_used_at"] = frame.groupby("target_date").max_used_at.transform("max")
    columns = [row["feature"] for row in catalog]
    frame[columns] = frame[columns].replace([np.inf, -np.inf], np.nan)
    return frame, catalog


def training_rows(daily: pd.DataFrame, frame: pd.DataFrame, config: dict) -> pd.DataFrame:
    labels = daily[["symbol", "trade_date", "close"]].rename(columns={"trade_date": "target_date"})
    labels["target"] = labels.close.map(close_parity)
    result = frame.merge(labels, on=["symbol", "target_date"], validate="one_to_one")
    deadline = result.target_date.dt.tz_localize(config["timezone"]) + pd.Timedelta(config["deadline_exclusive"])
    eligible = (result.previous_close.notna() & (result.history_sessions >= config["minimum_history"])
                & (result.target_date < date_value(config["sealed_start"]))
                & (result.max_used_at < deadline)
                & (result.calendar_gap_days <= config["max_calendar_gap_days"]))
    return result.loc[eligible].sort_values(["target_date", "symbol"]).reset_index(drop=True)
