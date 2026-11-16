"""Feature formulas F0/F0C/F1/F2/F3 (FEATURES.md, D06).

One rule shapes every function here: a feature of day ``t`` sees the bars of
day ``t`` up to the origin ``theta`` and the daily history strictly before
``t`` whose label has already arrived. Nothing reads ``P_t`` or ``g_t``, and a
value that cannot be computed carries a reason code out of the formula and is
only then replaced by the registered constant (FR-12).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Sequence

import numpy as np

from .clock import SessionClock

# --------------------------------------------------------------------- reasons

MISSING_ENDPOINT = "MISSING_ENDPOINT"
WINDOW_UNDERFLOW = "WINDOW_UNDERFLOW"
LOW_COVERAGE = "LOW_COVERAGE"
UNDEFINED_ZERO_DENOM = "UNDEFINED_ZERO_DENOM"
UNDEFINED_ZERO_VARIANCE = "UNDEFINED_ZERO_VARIANCE"
UNDEFINED_ZERO_VOLUME = "UNDEFINED_ZERO_VOLUME"
UNDEFINED_ZERO_TURNOVER = "UNDEFINED_ZERO_TURNOVER"
UNDEFINED_NEGATIVE_VARIANCE = "UNDEFINED_NEGATIVE_VARIANCE"
ZERO_COEFFICIENT_ENERGY = "ZERO_COEFFICIENT_ENERGY"
LABEL_UNAVAILABLE = "LABEL_UNAVAILABLE"
PEER_UNAVAILABLE = "PEER_UNAVAILABLE"
CA_UNKNOWN = "CA_UNKNOWN"

# ------------------------------------------------------------------- registry

F0 = ("f0_ret_prev_open", "f0_ret_open_L", "f0_ret_30m", "f0_range_intraday", "f0_rms_intraday")
F0C = ("f0c_dow_sin", "f0c_dow_cos", "f0c_cover_day", "f0c_origin_age", "f0c_is_xd",
       "f0c_ca_window_open")
F1 = ("f1_ret_10m", "f1_ret_60m", "f1_ret_120m",
      "f1_slope_120m", "f1_trend_r2_120m",
      "f1_loc_day", "f1_z_120m",
      "f1_rms_60m", "f1_rms_ratio",
      "f1_dret_5d", "f1_dret_22d", "f1_dret_60d",
      "f1_dvol_5d", "f1_dvol_22d", "f1_dvol_ratio", "f1_dloc_22d",
      "f1_parkinson_5d", "f1_dhl_1d",
      "f1_gap_lag1", "f1_gap_ma5", "f1_gap_sd22")
F2 = ("f2_peer_ret_intraday", "f2_peer_dret_5d", "f2_peer_dret_22d", "f2_rel_ret_intraday",
      "f2_beta_60d", "f2_corr_60d", "f2_hedged_intraday")
F3 = ("f3_wav_a2_last", "f3_wav_a2_slope", "f3_wav_re_d1", "f3_wav_re_d2", "f3_wav_d1_std")

# FEATURES.md section F4 (S30). Five families registered on mechanism, plus the
# f4q_* set, which is the k=1 snap applied to three existing formulas and to F3
# — new IDs competing head to head with the originals, never an edit to them.
F4A = ("f4a_ret_first30m", "f4a_ret_1m", "f4a_ret_5m", "f4a_ret_close30m_prev")
F4B = ("f4b_vwap_dev_day", "f4b_vwap_dev_60m", "f4b_loc_5d")
F4C = ("f4c_semivar_up", "f4c_semivar_dn", "f4c_semivar_skew", "f4c_bipower",
       "f4c_jump_share", "f4c_gk_vol")
F4D = ("f4d_amihud_5d", "f4d_vol_share_30m", "f4d_ofi_ohlc", "f4d_turnover_z")
F4E = ("f4e_is_month_end", "f4e_is_quarter_end", "f4e_days_to_month_end")
F4 = F4A + F4B + F4C + F4D + F4E
F4Q = ("f4q_rms_intraday", "f4q_rms_60m", "f4q_rms_ratio",
       "f4q_wav_a2_last", "f4q_wav_a2_slope", "f4q_wav_re_d1", "f4q_wav_re_d2", "f4q_wav_d1_std")

#: Which f4q_* ID replaces which original inside FSQ (FEATURES.md §F4.0.2).
SNAP_REPLACES = {
    "f0_rms_intraday": "f4q_rms_intraday", "f1_rms_60m": "f4q_rms_60m",
    "f1_rms_ratio": "f4q_rms_ratio",
    **{f"f3_wav_{tail}": f"f4q_wav_{tail}"
       for tail in ("a2_last", "a2_slope", "re_d1", "re_d2", "d1_std")},
}

FAMILIES = {"F0": F0, "F0C": F0C, "F1": F1, "F2": F2, "F3": F3,
            "F4A": F4A, "F4B": F4B, "F4C": F4C, "F4D": F4D, "F4E": F4E, "F4Q": F4Q}
ALL_FEATURES = F0 + F0C + F1 + F2 + F3 + F4 + F4Q

#: FEATURES.md §10 and §F4.7. F2 exists for KBANK only (FR-10), so a set that
#: contains it is simply shorter for ADVANC — the membership rule is the same
#: for both. FS10 is chosen by inner CV inside a fit block, so it has no fixed
#: membership here and is assembled by the M4 selector.
FEATURE_SETS = {
    "FS0": F0 + F0C,
    "FS1": F0 + F0C + F1,
    "FS2": F0 + F0C + F1 + F2,
    "FS3": F0 + F0C + F1 + F3,
    "FS4": F0 + F0C + F1 + F2 + F3,
    "FS5": F0 + F0C + F1 + F4A,
    "FS6": F0 + F0C + F1 + F4B,
    "FS7": F0 + F0C + F1 + F4C,
    "FS8": F0 + F0C + F1 + F4D,
    "FS9": F0 + F0C + F1 + F4E,
    "FSQ": tuple(SNAP_REPLACES.get(name, name) for name in F0 + F0C + F1),
}

#: FEATURES.md §9 — part of the specification, never estimated from data.
IMPUTATION: dict[str, float] = {
    **{name: 0.0 for name in (
        "f0_ret_prev_open", "f0_ret_open_L", "f0_ret_30m",
        "f1_ret_10m", "f1_ret_60m", "f1_ret_120m", "f1_slope_120m",
        "f1_dret_5d", "f1_dret_22d", "f1_dret_60d", "f1_z_120m",
        "f1_gap_lag1", "f1_gap_ma5",
        "f2_peer_ret_intraday", "f2_peer_dret_5d", "f2_peer_dret_22d",
        "f2_rel_ret_intraday", "f2_hedged_intraday",
        "f3_wav_a2_last", "f3_wav_a2_slope",
        "f1_trend_r2_120m", "f3_wav_re_d1", "f3_wav_re_d2",
        "f0_range_intraday", "f0_rms_intraday", "f1_rms_60m",
        "f1_dvol_5d", "f1_dvol_22d", "f1_gap_sd22", "f1_parkinson_5d", "f1_dhl_1d",
        "f3_wav_d1_std", "f2_corr_60d")},
    "f1_rms_ratio": 1.0,
    "f1_dvol_ratio": 1.0,
    "f1_loc_day": 0.5,
    "f1_dloc_22d": 0.5,
    "f2_beta_60d": 1.0,
    **{name: 0.0 for name in F0C},
    # F4: every constant is the neutral value of the quantity, declared here and
    # never estimated from data (FEATURES.md §9, inherited by §F4.0).
    **{name: 0.0 for name in F4A + F4C + F4D + F4E},
    "f4b_vwap_dev_day": 0.0, "f4b_vwap_dev_60m": 0.0, "f4b_loc_5d": 0.5,
    # The snapped IDs inherit the constant of the formula they replace.
    **{new: 1.0 if old == "f1_rms_ratio" else 0.0 for old, new in SNAP_REPLACES.items()},
}

TICKS_PER_GRID = 10


@dataclass(frozen=True)
class Value:
    """A feature before imputation: a number, or the reason there is none."""

    value: float | None = None
    reason: str | None = None
    n_obs: int | None = None
    n_sched: int | None = None

    @classmethod
    def missing(cls, reason: str, n_obs: int | None = None, n_sched: int | None = None) -> "Value":
        return cls(None, reason, n_obs, n_sched)


@dataclass(frozen=True)
class DailyRow:
    """One historical trading day of one symbol, as the daily formulas see it."""

    day: object
    label: float | None       # P_d from the arm's label source
    origin: float | None      # L_d, the close of the last bar at or before the cutoff
    high: float | None        # H_d over B_d
    low: float | None         # Lambda_d over B_d
    dividend: float           # delta_d, 0.0 when the ledger covers the day and holds no event
    xd_known: bool


def _sd(values: Sequence[float]) -> float | None:
    """Sample standard deviation, ``ddof=1`` (FR-11). ``None`` below two values."""
    if len(values) < 2:
        return None
    return float(np.std(np.asarray(values, dtype=float), ddof=1))


def _log_ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or numerator <= 0 or denominator <= 0:
        return None
    return math.log(numerator / denominator)


def _ols(x: Sequence[float], y: Sequence[float]) -> tuple[float, float] | None:
    """Slope and R² of ``y = a + b x``. ``None`` when x has no spread."""
    xs, ys = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    sxx = float(((xs - xs.mean()) ** 2).sum())
    if sxx == 0.0:
        return None
    slope = float(((xs - xs.mean()) * (ys - ys.mean())).sum() / sxx)
    sst = float(((ys - ys.mean()) ** 2).sum())
    if sst == 0.0:
        return slope, float("nan")  # R² undefined; the caller raises the reason code
    intercept = float(ys.mean() - slope * xs.mean())
    sse = float(((ys - intercept - slope * xs) ** 2).sum())
    return slope, 1.0 - sse / sst


# ------------------------------------------------------------------ intraday

#: Window families the coverage floor is measured against (FEATURES.md §3.4).
DAY_GRID, GRID_60M, BARS_120M = "day_grid", "grid_60m", "bars_120m"


class IntradayView:
    """The bars of one day up to the origin, with the clock that indexes them."""

    def __init__(self, day, clock: SessionClock, min_coverage: float,
                 thresholds: dict[str, float] | None = None, snap: int = 0):
        self.day = day
        self.clock = clock
        self.min_coverage = min_coverage
        #: Per-window floors override the single ratio when the calibrated rule
        #: is in force; an empty mapping keeps the reference behaviour.
        self.thresholds = thresholds or {}
        #: Grid tolerance k (FEATURES.md §F4.0.2). ``0`` is the original
        #: sampling; the f4q_* set builds a second view with ``snap=1``.
        self.snap = snap
        self.snapped: dict[int, int] = {}
        self.theta = day.theta
        self.origin = day.origin

    def close_on_grid(self, minute: int) -> float | None:
        """Close at a grid point, accepting a bar within ``snap`` trading minutes.

        Older side first when both sides exist, and never across a segment
        boundary: a snap that crossed the midday break would silently measure a
        different interval than the formula names. Every substitution is
        recorded so the sidecar can say which minute was actually used.
        """
        close = self.day.closes.get(minute)
        if close is not None or self.snap == 0:
            return close
        index = self.clock.index_of(minute)
        segment = self.clock.segment_of(minute)
        if index is None or segment is None:
            return None
        minutes = self.clock.minutes
        for distance in range(1, self.snap + 1):
            for position in (index - distance, index + distance):
                if not 0 <= position < len(minutes):
                    continue
                candidate = minutes[position]
                if self.clock.segment_of(candidate) != segment:
                    continue
                close = self.day.closes.get(candidate)
                if close is not None:
                    self.snapped[minute] = candidate
                    return close
        return None

    def close_at(self, k: int) -> tuple[float | None, str | None]:
        """``c(at(k))`` with the reason it is absent (FR-03)."""
        if self.theta is None:
            return None, MISSING_ENDPOINT
        minute = self.clock.at(self.theta, k)
        if minute is None:
            return None, WINDOW_UNDERFLOW
        close = self.day.closes.get(minute)
        return (close, None) if close is not None else (None, MISSING_ENDPOINT)

    def ret(self, k: int) -> Value:
        close, reason = self.close_at(k)
        if reason is not None:
            return Value.missing(reason)
        value = _log_ratio(self.origin, close)
        return Value(value) if value is not None else Value.missing(MISSING_ENDPOINT)

    def grid_returns(self) -> tuple[list[float], list[tuple[int, int]], int]:
        """``G^(10)``: realised returns, their endpoint pairs and the scheduled count."""
        pairs = self.clock.grid_pairs(self.theta) if self.theta is not None else ()
        returns: list[float] = []
        used: list[tuple[int, int]] = []
        for start, end in pairs:
            value = _log_ratio(self.close_on_grid(end), self.close_on_grid(start))
            if value is not None:
                returns.append(value)
                used.append((start, end))
        return returns, used, len(pairs)

    def window_bars(self, k: int) -> tuple[list[int], list[float], int] | None:
        """Scheduled minutes of ``[at(k), theta]`` and the closes that exist."""
        if self.theta is None:
            return None
        minutes = self.clock.window_minutes(self.theta, k)
        if minutes is None:
            return None
        offsets, closes = [], []
        for offset, minute in enumerate(minutes):
            close = self.day.closes.get(minute)
            if close is not None:
                offsets.append(offset)
                closes.append(close)
        return offsets, closes, len(minutes)

    def covered(self, n_obs: int, n_sched: int, family: str) -> bool:
        floor = self.thresholds.get(family, self.min_coverage)
        return n_sched > 0 and n_obs / n_sched >= floor


# ------------------------------------------------------------------- families

def build_f0(view: IntradayView, prev: DailyRow | None, dividend_today: float | None,
             xd_known_today: bool) -> dict[str, Value]:
    """F0 — the five controls that also carry ``B2_OLS_F0`` (FEATURES.md §4)."""
    out: dict[str, Value] = {}
    origin, opens = view.origin, view.day.open_first

    if not xd_known_today:
        out["f0_ret_prev_open"] = Value.missing(CA_UNKNOWN)
    elif prev is None or prev.label is None:
        out["f0_ret_prev_open"] = Value.missing(LABEL_UNAVAILABLE)
    elif opens is None:
        out["f0_ret_prev_open"] = Value.missing(MISSING_ENDPOINT)
    else:
        value = _log_ratio(opens + (dividend_today or 0.0), prev.label)
        out["f0_ret_prev_open"] = (Value(value) if value is not None
                                   else Value.missing(MISSING_ENDPOINT))

    value = _log_ratio(origin, opens)
    out["f0_ret_open_L"] = Value(value) if value is not None else Value.missing(MISSING_ENDPOINT)
    out["f0_ret_30m"] = view.ret(30)

    high, low = view.day.high, view.day.low
    if origin is None or high is None or low is None:
        out["f0_range_intraday"] = Value.missing(MISSING_ENDPOINT)
    else:
        out["f0_range_intraday"] = Value((high - low) / origin)

    returns, _, n_sched = view.grid_returns()
    if not returns:
        out["f0_rms_intraday"] = Value.missing(WINDOW_UNDERFLOW, 0, n_sched)
    elif not view.covered(len(returns), n_sched, DAY_GRID):
        out["f0_rms_intraday"] = Value.missing(LOW_COVERAGE, len(returns), n_sched)
    else:
        rms = math.sqrt(sum(r * r for r in returns) / len(returns))
        out["f0_rms_intraday"] = Value(rms, None, len(returns), n_sched)
    return out


def build_f0c(view: IntradayView, is_xd: bool, ca_window_open: bool) -> dict[str, Value]:
    """F0C — calendar, session and quality controls (FEATURES.md §5)."""
    dow = view.day.day.weekday()
    age = view.day.origin_age_tm(view.clock)
    return {
        "f0c_dow_sin": Value(math.sin(2 * math.pi * dow / 5)),
        "f0c_dow_cos": Value(math.cos(2 * math.pi * dow / 5)),
        "f0c_cover_day": Value(view.day.n_obs / view.clock.scheduled_count,
                               None, view.day.n_obs, view.clock.scheduled_count),
        "f0c_origin_age": Value(float(age)) if age is not None
        else Value.missing(MISSING_ENDPOINT),
        "f0c_is_xd": Value(1.0 if is_xd else 0.0),
        "f0c_ca_window_open": Value(1.0 if ca_window_open else 0.0),
    }


def build_f1(view: IntradayView, history: Sequence[DailyRow], rho_today: float | None,
             rho_history: Sequence[float | None], gaps: Sequence[float | None],
             ca_clean: Callable[[int], bool], day_rms: Value,
             labels_current: bool) -> dict[str, Value]:
    """F1 — own-price state across horizons (FEATURES.md §6).

    ``history`` is the destructive daily frame: it has no row for ``t`` at all
    (§3.6), so no formula here can reach today's label by shifting. It carries
    the intraday facts of past days, which are available on the day itself;
    ``labels_current`` says whether ``P_{t-1}`` has arrived under ``label_lag``.
    A window that would have to skip a day whose label has not arrived is
    LABEL_UNAVAILABLE, never a window silently stretched further back (§3.6).
    """
    out: dict[str, Value] = {}
    out["f1_ret_10m"] = view.ret(10)
    out["f1_ret_60m"] = view.ret(60)
    out["f1_ret_120m"] = view.ret(120)

    window = view.window_bars(120)
    if window is None:
        out["f1_slope_120m"] = Value.missing(WINDOW_UNDERFLOW)
        out["f1_trend_r2_120m"] = Value.missing(WINDOW_UNDERFLOW)
        out["f1_z_120m"] = Value.missing(WINDOW_UNDERFLOW)
    else:
        offsets, closes, n_sched = window
        if not view.covered(len(closes), n_sched, BARS_120M):
            reason = Value.missing(LOW_COVERAGE, len(closes), n_sched)
            out["f1_slope_120m"] = out["f1_trend_r2_120m"] = out["f1_z_120m"] = reason
        else:
            logs = [math.log(close) for close in closes]
            fit = _ols(offsets, logs)
            if fit is None:
                out["f1_slope_120m"] = Value.missing(UNDEFINED_ZERO_VARIANCE, len(closes), n_sched)
                out["f1_trend_r2_120m"] = Value.missing(UNDEFINED_ZERO_VARIANCE, len(closes),
                                                        n_sched)
            else:
                slope, r2 = fit
                out["f1_slope_120m"] = Value(slope, None, len(closes), n_sched)
                out["f1_trend_r2_120m"] = (Value(r2, None, len(closes), n_sched)
                                           if not math.isnan(r2)
                                           else Value.missing(UNDEFINED_ZERO_VARIANCE,
                                                              len(closes), n_sched))
            spread = _sd(closes)
            if spread is None:
                out["f1_z_120m"] = Value.missing(WINDOW_UNDERFLOW, len(closes), n_sched)
            elif spread == 0.0:
                out["f1_z_120m"] = Value.missing(UNDEFINED_ZERO_VARIANCE, len(closes), n_sched)
            else:
                mean = sum(closes) / len(closes)
                out["f1_z_120m"] = Value((view.origin - mean) / spread, None, len(closes), n_sched)

    high, low, origin = view.day.high, view.day.low, view.origin
    if high is None or low is None or origin is None:
        out["f1_loc_day"] = Value.missing(MISSING_ENDPOINT)
    elif high == low:
        out["f1_loc_day"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        out["f1_loc_day"] = Value((origin - low) / (high - low))

    returns, pairs, _ = view.grid_returns()
    at60 = view.clock.at(view.theta, 60) if view.theta is not None else None
    if at60 is None:
        out["f1_rms_60m"] = Value.missing(WINDOW_UNDERFLOW, None, 6)
    else:
        inside = [value for value, (start, end) in zip(returns, pairs) if start >= at60]
        if not view.covered(len(inside), 6, GRID_60M):
            out["f1_rms_60m"] = Value.missing(LOW_COVERAGE, len(inside), 6)
        else:
            out["f1_rms_60m"] = Value(math.sqrt(sum(r * r for r in inside) / 6), None,
                                      len(inside), 6)
    hour_rms = out["f1_rms_60m"]
    if hour_rms.value is None or day_rms.value is None:
        out["f1_rms_ratio"] = Value.missing(hour_rms.reason or day_rms.reason or WINDOW_UNDERFLOW)
    elif day_rms.value == 0.0:
        out["f1_rms_ratio"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        out["f1_rms_ratio"] = Value(hour_rms.value / day_rms.value)

    # ---- daily families. `history` never contains row t.
    def daily_sum(days: int) -> Value:
        """rho over [t-days+1, t], today's partial-day return included."""
        needed = days - 1
        if len(rho_history) < needed or rho_today is None:
            return Value.missing(LABEL_UNAVAILABLE)
        window_rhos = list(rho_history[len(rho_history) - needed:]) if needed else []
        if any(value is None for value in window_rhos):
            return Value.missing(LABEL_UNAVAILABLE)
        if not ca_clean(days):
            return Value.missing(CA_UNKNOWN)
        return Value(float(sum(window_rhos) + rho_today))

    out["f1_dret_5d"] = daily_sum(5)
    out["f1_dret_22d"] = daily_sum(22)
    out["f1_dret_60d"] = daily_sum(60)

    def daily_vol(days: int) -> Value:
        if len(rho_history) < days:
            return Value.missing(WINDOW_UNDERFLOW)
        window_rhos = list(rho_history[len(rho_history) - days:])
        if any(value is None for value in window_rhos):
            return Value.missing(LABEL_UNAVAILABLE)
        if not ca_clean(days + 1):
            return Value.missing(CA_UNKNOWN)
        spread = _sd(window_rhos)
        return Value(spread) if spread is not None else Value.missing(WINDOW_UNDERFLOW)

    out["f1_dvol_5d"] = daily_vol(5)
    out["f1_dvol_22d"] = daily_vol(22)
    short, long = out["f1_dvol_5d"], out["f1_dvol_22d"]
    if short.value is None or long.value is None:
        out["f1_dvol_ratio"] = Value.missing(short.reason or long.reason or WINDOW_UNDERFLOW)
    elif long.value == 0.0:
        out["f1_dvol_ratio"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        out["f1_dvol_ratio"] = Value(short.value / long.value)

    out["f1_dloc_22d"] = _dloc_22d(rho_history, rho_today, ca_clean)

    out["f1_parkinson_5d"] = _parkinson(history)
    if not labels_current or not history or history[-1].label is None \
            or history[-1].high is None or history[-1].low is None:
        out["f1_dhl_1d"] = Value.missing(LABEL_UNAVAILABLE)
    else:
        prev = history[-1]
        out["f1_dhl_1d"] = Value((prev.high - prev.low) / prev.label)

    out["f1_gap_lag1"] = (Value(gaps[-1]) if gaps and gaps[-1] is not None
                          else Value.missing(LABEL_UNAVAILABLE))

    def gap_window(days: int, statistic: str) -> Value:
        if len(gaps) < days:
            return Value.missing(LABEL_UNAVAILABLE)
        window_gaps = list(gaps[len(gaps) - days:])
        if any(value is None for value in window_gaps):
            return Value.missing(LABEL_UNAVAILABLE)
        if statistic == "mean":
            return Value(float(sum(window_gaps) / days))
        spread = _sd(window_gaps)
        return Value(spread) if spread is not None else Value.missing(WINDOW_UNDERFLOW)

    out["f1_gap_ma5"] = gap_window(5, "mean")
    out["f1_gap_sd22"] = gap_window(22, "sd")
    return out


def _dloc_22d(rho_history: Sequence[float | None], rho_today: float | None,
              ca_clean: Callable[[int], bool]) -> Value:
    """Location of ``l_t`` in the 22-day range of the adjusted cumulative log price."""
    if rho_today is None or len(rho_history) < 21:
        return Value.missing(LABEL_UNAVAILABLE)
    window_rhos = list(rho_history[len(rho_history) - 21:])
    if any(value is None for value in window_rhos):
        return Value.missing(LABEL_UNAVAILABLE)
    if not ca_clean(22):
        return Value.missing(CA_UNKNOWN)
    levels, running = [], 0.0
    for value in window_rhos + [rho_today]:
        running += value
        levels.append(running)
    low, high = min(levels), max(levels)
    if high == low:
        return Value.missing(UNDEFINED_ZERO_DENOM)
    return Value((levels[-1] - low) / (high - low))


def _parkinson(history: Sequence[DailyRow]) -> Value:
    """Partial-window range statistic over the five previous days (FEATURES.md §6.7)."""
    if len(history) < 5:
        return Value.missing(WINDOW_UNDERFLOW)
    window = history[-5:]
    total = 0.0
    for row in window:
        if row.high is None or row.low is None or row.low <= 0:
            return Value.missing(WINDOW_UNDERFLOW)
        total += math.log(row.high / row.low) ** 2
    return Value(math.sqrt(total / (4.0 * math.log(2.0) * 5.0)))


def build_f2(view: IntradayView, own_open: float | None, peer_intraday: dict[str, object],
             peer_daily: dict[str, Sequence[float | None]],
             own_daily_origin: Sequence[float | None]) -> dict[str, Value]:
    """F2 — bank peer and relative state, KBANK only (FEATURES.md §7).

    ``peer_intraday`` maps peer symbol to that peer's day record; every peer
    close is taken at or before the *own* origin ``theta`` (§3.7 rule 1), which
    is stricter than the cutoff and keeps both sides on the same window.
    """
    out: dict[str, Value] = {}
    theta = view.theta
    unavailable = {name: Value.missing(PEER_UNAVAILABLE) for name in F2}
    if theta is None or not peer_intraday:
        return unavailable

    peer_returns: list[float] = []
    for day in peer_intraday.values():
        minutes = [minute for minute in day.closes if minute <= theta]
        if not minutes or day.open_first is None:
            return unavailable
        value = _log_ratio(day.closes[max(minutes)], day.open_first)
        if value is None:
            return unavailable
        peer_returns.append(value)
    basket = sum(peer_returns) / len(peer_returns)
    out["f2_peer_ret_intraday"] = Value(basket)

    def peer_dret(days: int) -> Value:
        values = []
        for series in peer_daily.values():
            if len(series) <= days or series[-1] is None or series[-1 - days] is None:
                return Value.missing(PEER_UNAVAILABLE)
            value = _log_ratio(series[-1], series[-1 - days])
            if value is None:
                return Value.missing(PEER_UNAVAILABLE)
            values.append(value)
        return Value(sum(values) / len(values))

    out["f2_peer_dret_5d"] = peer_dret(5)
    out["f2_peer_dret_22d"] = peer_dret(22)

    own_intraday = _log_ratio(view.origin, own_open)
    if own_intraday is None:
        out["f2_rel_ret_intraday"] = Value.missing(MISSING_ENDPOINT)
    else:
        out["f2_rel_ret_intraday"] = Value(own_intraday - basket)

    # The regression index set is I = [t-60, t-1] (FEATURES.md §7), so today's
    # origin is dropped from both sides before it is fitted. L_t is known at the
    # cutoff, so this is fidelity to the registered window, not a leak.
    beta, corr = _peer_regression({name: series[:-1] for name, series in peer_daily.items()},
                                  own_daily_origin[:-1])
    out["f2_beta_60d"], out["f2_corr_60d"] = beta, corr
    if own_intraday is None or beta.value is None:
        out["f2_hedged_intraday"] = Value.missing(beta.reason or MISSING_ENDPOINT)
    else:
        out["f2_hedged_intraday"] = Value(own_intraday - beta.value * basket)
    return out


def _peer_regression(peer_daily: dict[str, Sequence[float | None]],
                     own_daily_origin: Sequence[float | None]) -> tuple[Value, Value]:
    """Rolling causal beta and correlation over ``I = [t-60, t-1]`` (FR-08).

    Recomputed from the rows this one row may see, never fitted once per block.
    """
    needed = 61  # 60 returns need 61 origins
    if len(own_daily_origin) < needed:
        return Value.missing(WINDOW_UNDERFLOW), Value.missing(WINDOW_UNDERFLOW)
    own_window = list(own_daily_origin[-needed:])
    peers = {name: list(series[-needed:]) for name, series in peer_daily.items()
             if len(series) >= needed}
    if len(peers) != len(peer_daily) or not peers:
        return Value.missing(PEER_UNAVAILABLE), Value.missing(PEER_UNAVAILABLE)

    xs: list[float] = []
    ys: list[float] = []
    for index in range(1, needed):
        own = _log_ratio(own_window[index], own_window[index - 1])
        peer_values = [_log_ratio(series[index], series[index - 1]) for series in peers.values()]
        if own is None or any(value is None for value in peer_values):
            continue  # the index set stays identical on both sides (§3.7 rule 4)
        ys.append(own)
        xs.append(sum(peer_values) / len(peer_values))
    if len(xs) < 2:
        return Value.missing(PEER_UNAVAILABLE), Value.missing(PEER_UNAVAILABLE)

    x, y = np.asarray(xs), np.asarray(ys)
    sxx = float(((x - x.mean()) ** 2).sum())
    syy = float(((y - y.mean()) ** 2).sum())
    sxy = float(((x - x.mean()) * (y - y.mean())).sum())
    beta = (Value(sxy / sxx) if sxx > 0 else Value.missing(UNDEFINED_ZERO_VARIANCE))
    corr = (Value(sxy / math.sqrt(sxx * syy)) if sxx > 0 and syy > 0
            else Value.missing(UNDEFINED_ZERO_VARIANCE))
    return beta, corr


def build_f3(view: IntradayView) -> dict[str, Value]:
    """F3 — causal db2 wavelet on the last 16 grid returns (FEATURES.md §8)."""
    import pywt

    returns, _, _ = view.grid_returns()
    if len(returns) < 16:
        return {name: Value.missing(WINDOW_UNDERFLOW) for name in F3}
    window = np.asarray(returns[-16:], dtype=float)
    a2, d2, d1 = pywt.wavedec(window, "db2", mode="symmetric", level=2)
    total = float((a2 ** 2).sum() + (d2 ** 2).sum() + (d1 ** 2).sum())
    out: dict[str, Value] = {
        "f3_wav_a2_last": Value(float(a2[-1])),
        "f3_wav_d1_std": (Value(_sd(d1.tolist())) if _sd(d1.tolist()) is not None
                          else Value.missing(WINDOW_UNDERFLOW)),
    }
    fit = _ols(range(len(a2)), a2.tolist())
    out["f3_wav_a2_slope"] = (Value(fit[0]) if fit is not None
                              else Value.missing(UNDEFINED_ZERO_VARIANCE))
    if total == 0.0:
        out["f3_wav_re_d1"] = Value.missing(ZERO_COEFFICIENT_ENERGY)
        out["f3_wav_re_d2"] = Value.missing(ZERO_COEFFICIENT_ENERGY)
    else:
        out["f3_wav_re_d1"] = Value(float((d1 ** 2).sum()) / total)
        out["f3_wav_re_d2"] = Value(float((d2 ** 2).sum()) / total)
    return out


# ------------------------------------------------------------------------ F4

MU1 = math.sqrt(2.0 / math.pi)


def _vwap(view: IntradayView, minutes: Sequence[int]) -> float | None:
    """Volume-weighted mean over the bars that exist in ``minutes``.

    The denominator is the volume of those bars only — never the whole day's
    volume, and never a missing bar filled in (FEATURES.md §F4.2).
    """
    numerator = denominator = 0.0
    for minute in minutes:
        close, volume = view.day.closes.get(minute), view.day.volumes.get(minute)
        if close is None or volume is None:
            continue
        numerator += close * volume
        denominator += volume
    return numerator / denominator if denominator > 0 else None


def _bipower(returns: Sequence[float]) -> float | None:
    """``BV`` over consecutive pairs; ``None`` below two returns."""
    n = len(returns)
    if n < 2:
        return None
    pairs = sum(abs(returns[i]) * abs(returns[i - 1]) for i in range(1, n))
    return (MU1 ** -2) * (n / (n - 1)) * pairs


def build_f4(view: IntradayView, history: Sequence[DailyRow], prev_day_closes: dict[int, float],
             prev_theta: int | None, turnovers_labelled: Sequence[float | None],
             turnovers_past: Sequence[float | None], turnover_today: float | None,
             rho_history: Sequence[float | None], calendar: Sequence[Any], index: int,
             labels_current: bool) -> dict[str, Value]:
    """F4 — the five families of FEATURES.md section F4.

    ``history`` is the same label-cut daily frame F1 receives, so nothing here
    can reach ``P_t``. The daily high/low/open of *today* come from the bars up
    to theta and never from a daily OHLC row, which would carry the whole
    session across the cutoff (§F4.0.1).

    Turnover arrives twice on purpose. ``turnovers_labelled`` is cut at the
    label horizon and pairs with ``rho_history`` for Amihud, which needs a
    return and therefore a label. ``turnovers_past`` is the intraday-only
    history, available on the day itself, which is what the turnover z-score
    is measured against.
    """
    out: dict[str, Value] = {}
    clock, theta, origin = view.clock, view.theta, view.origin

    # -- F4a: intraday momentum and reversal
    first = min(view.day.closes) if view.day.closes else None
    open_first = view.day.open_first
    if first is None or theta is None:
        out["f4a_ret_first30m"] = Value.missing(WINDOW_UNDERFLOW)
    else:
        start = clock.index_of(first)
        target = clock.index_of(theta)
        minutes = clock.minutes
        if start is None or target is None or start + 30 > target:
            out["f4a_ret_first30m"] = Value.missing(WINDOW_UNDERFLOW)
        else:
            close = view.day.closes.get(minutes[start + 30])
            value = _log_ratio(close, open_first)
            out["f4a_ret_first30m"] = (Value(value) if value is not None
                                       else Value.missing(MISSING_ENDPOINT))
    out["f4a_ret_1m"] = view.ret(1)
    out["f4a_ret_5m"] = view.ret(5)

    previous = history[-1] if labels_current and history else None
    if previous is None or previous.label is None:
        out["f4a_ret_close30m_prev"] = Value.missing(LABEL_UNAVAILABLE)
    elif prev_theta is None:
        out["f4a_ret_close30m_prev"] = Value.missing(MISSING_ENDPOINT)
    else:
        minute = clock.at(prev_theta, 30)
        close = prev_day_closes.get(minute) if minute is not None else None
        if minute is None:
            out["f4a_ret_close30m_prev"] = Value.missing(WINDOW_UNDERFLOW)
        else:
            value = _log_ratio(previous.label, close)
            out["f4a_ret_close30m_prev"] = (Value(value) if value is not None
                                            else Value.missing(MISSING_ENDPOINT))

    # -- F4b: reference price and pull-back
    day_minutes = [minute for minute in view.day.closes if theta is None or minute <= theta]
    vwap_day = _vwap(view, day_minutes)
    out["f4b_vwap_dev_day"] = (Value((origin - vwap_day) / vwap_day)
                               if vwap_day and origin is not None
                               else Value.missing(UNDEFINED_ZERO_VOLUME))
    window = view.window_bars(60)
    if window is None:
        out["f4b_vwap_dev_60m"] = Value.missing(WINDOW_UNDERFLOW)
    else:
        offsets, closes, n_sched = window
        minutes = clock.window_minutes(theta, 60) or ()
        if not view.covered(len(closes), n_sched, BARS_120M):
            out["f4b_vwap_dev_60m"] = Value.missing(LOW_COVERAGE, len(closes), n_sched)
        else:
            vwap_60 = _vwap(view, minutes)
            out["f4b_vwap_dev_60m"] = (Value((origin - vwap_60) / vwap_60)
                                       if vwap_60 and origin is not None
                                       else Value.missing(UNDEFINED_ZERO_VOLUME))

    recent = [row for row in history[-5:]]
    highs = [row.high for row in recent if row.high is not None]
    lows = [row.low for row in recent if row.low is not None]
    if not labels_current or len(highs) < 5 or len(lows) < 5 or origin is None:
        out["f4b_loc_5d"] = Value.missing(LABEL_UNAVAILABLE if not labels_current
                                          else WINDOW_UNDERFLOW)
    elif max(highs) - min(lows) == 0:
        out["f4b_loc_5d"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        out["f4b_loc_5d"] = Value((origin - min(lows)) / (max(highs) - min(lows)))

    # -- F4c: signed volatility and jumps, on the same grid as f0_rms_intraday
    returns, _, _ = view.grid_returns()
    n = len(returns)
    rv = sum(value * value for value in returns)
    if n == 0:
        for name in ("f4c_semivar_up", "f4c_semivar_dn"):
            out[name] = Value.missing(LOW_COVERAGE, 0, 0)
    else:
        out["f4c_semivar_up"] = Value(math.sqrt(sum(v * v for v in returns if v > 0) / n))
        out["f4c_semivar_dn"] = Value(math.sqrt(sum(v * v for v in returns if v < 0) / n))
    if rv == 0.0:
        out["f4c_semivar_skew"] = Value.missing(UNDEFINED_ZERO_DENOM)
        out["f4c_jump_share"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        up = sum(v * v for v in returns if v > 0)
        down = sum(v * v for v in returns if v < 0)
        out["f4c_semivar_skew"] = Value((up - down) / rv)
    bv = _bipower(returns)
    if bv is None:
        out["f4c_bipower"] = Value.missing(WINDOW_UNDERFLOW, n, n)
    else:
        out["f4c_bipower"] = Value(math.sqrt(bv / n))
    if rv != 0.0:
        out["f4c_jump_share"] = (Value(max(rv - bv, 0.0) / rv) if bv is not None
                                 else Value.missing(WINDOW_UNDERFLOW, n, n))

    high, low = view.day.high, view.day.low
    if high is None or low is None or origin is None or open_first is None:
        out["f4c_gk_vol"] = Value.missing(MISSING_ENDPOINT)
    else:
        variance = (0.5 * _log_ratio(high, low) ** 2
                    - (2.0 * math.log(2.0) - 1.0) * _log_ratio(origin, open_first) ** 2)
        out["f4c_gk_vol"] = (Value(math.sqrt(variance)) if variance >= 0
                             else Value.missing(UNDEFINED_NEGATIVE_VARIANCE))

    # -- F4d: liquidity and trading-pressure proxies
    past_turnovers = list(turnovers_labelled[-5:])
    past_returns = list(rho_history[-5:])
    if not labels_current or len(past_turnovers) < 5 or len(past_returns) < 5 \
            or any(value is None for value in past_returns):
        out["f4d_amihud_5d"] = Value.missing(LABEL_UNAVAILABLE)
    elif any(not value for value in past_turnovers):
        out["f4d_amihud_5d"] = Value.missing(UNDEFINED_ZERO_TURNOVER)
    else:
        out["f4d_amihud_5d"] = Value(sum(abs(r) / (t / 1e6) for r, t
                                         in zip(past_returns, past_turnovers)) / 5)

    total_volume = sum(view.day.volumes.get(minute, 0.0) for minute in day_minutes)
    window30 = clock.window_minutes(theta, 30) if theta is not None else None
    if window30 is None:
        out["f4d_vol_share_30m"] = Value.missing(WINDOW_UNDERFLOW)
    elif total_volume <= 0:
        out["f4d_vol_share_30m"] = Value.missing(UNDEFINED_ZERO_VOLUME)
    else:
        inside = sum(view.day.volumes.get(minute, 0.0) for minute in window30)
        out["f4d_vol_share_30m"] = Value(inside / total_volume)

    numerator = denominator = 0.0
    for minute in day_minutes:
        volume = view.day.volumes.get(minute)
        close = view.day.closes.get(minute)
        bar_high, bar_low = view.day.highs.get(minute), view.day.lows.get(minute)
        if volume is None or close is None or bar_high is None or bar_low is None:
            continue
        denominator += volume
        if bar_high == bar_low:
            continue  # a flat bar carries no direction; it is skipped, not zeroed
        numerator += volume * (2 * close - bar_high - bar_low) / (bar_high - bar_low)
    out["f4d_ofi_ohlc"] = (Value(numerator / denominator) if denominator > 0
                           else Value.missing(UNDEFINED_ZERO_VOLUME))

    past22 = [value for value in turnovers_past[-22:] if value is not None]
    spread = _sd(past22)
    if len(past22) < 22 or turnover_today is None:
        out["f4d_turnover_z"] = Value.missing(WINDOW_UNDERFLOW, len(past22), 22)
    elif not spread:
        out["f4d_turnover_z"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        out["f4d_turnover_z"] = Value((turnover_today - sum(past22) / len(past22)) / spread)

    # -- F4e: closing-pressure calendar, from trade_date alone
    today = calendar[index]
    following = calendar[index + 1] if index + 1 < len(calendar) else None
    out["f4e_is_month_end"] = Value(float(following is None or following.month != today.month))
    out["f4e_is_quarter_end"] = Value(float(
        following is None or (following.month - 1) // 3 != (today.month - 1) // 3))
    ahead = 0
    for day in calendar[index + 1:]:
        if day.month != today.month:
            break
        ahead += 1
    out["f4e_days_to_month_end"] = Value(float(ahead))
    return out


def build_f4q(view: IntradayView) -> dict[str, Value]:
    """The k=1 snap set: the same formulas, on a view that accepts a neighbour.

    ``view`` must already carry ``snap=1``; the caller builds a second view so
    the originals keep their own sampling and the two compete head to head. The
    ratio divides the snapped hour by the snapped day, never by the original —
    mixing the two would compare different samplings inside one number.
    """
    returns, pairs, n_sched = view.grid_returns()
    out: dict[str, Value] = {}
    if not returns:
        day_snap = Value.missing(WINDOW_UNDERFLOW, 0, n_sched)
    elif not view.covered(len(returns), n_sched, DAY_GRID):
        day_snap = Value.missing(LOW_COVERAGE, len(returns), n_sched)
    else:
        day_snap = Value(math.sqrt(sum(r * r for r in returns) / len(returns)),
                         None, len(returns), n_sched)
    out["f4q_rms_intraday"] = day_snap

    hour = _hour_rms(view, returns, pairs)
    out["f4q_rms_60m"] = hour
    if hour.value is None or day_snap.value is None:
        out["f4q_rms_ratio"] = Value.missing(hour.reason or day_snap.reason or WINDOW_UNDERFLOW)
    elif day_snap.value == 0.0:
        out["f4q_rms_ratio"] = Value.missing(UNDEFINED_ZERO_DENOM)
    else:
        out["f4q_rms_ratio"] = Value(hour.value / day_snap.value)

    for name, value in build_f3(view).items():
        out[SNAP_REPLACES[name]] = value
    return out


def _hour_rms(view: IntradayView, returns: Sequence[float],
              pairs: Sequence[tuple[int, int]]) -> Value:
    """``f1_rms_60m`` on whatever grid ``view`` sampled — six 10-tm returns."""
    if view.theta is None:
        return Value.missing(WINDOW_UNDERFLOW, None, 6)
    start = view.clock.at(view.theta, 60)
    if start is None:
        return Value.missing(WINDOW_UNDERFLOW, None, 6)
    inside = [value for value, (left, _) in zip(returns, pairs) if left >= start]
    if not view.covered(len(inside), 6, GRID_60M):
        return Value.missing(LOW_COVERAGE, len(inside), 6)
    return Value(math.sqrt(sum(r * r for r in inside) / 6), None, len(inside), 6)


def impute(values: dict[str, Value]) -> tuple[dict[str, float], dict[str, str]]:
    """Replace missing values by the registered constants, keeping the reasons.

    Imputation never erases a reason code: the ledger of what was imputed is
    what the build report counts (FEATURES.md §9).
    """
    numbers: dict[str, float] = {}
    reasons: dict[str, str] = {}
    for name, item in values.items():
        if item.value is None or (isinstance(item.value, float) and math.isnan(item.value)):
            numbers[name] = IMPUTATION[name]
            reasons[name] = item.reason or "UNKNOWN"
        else:
            numbers[name] = float(item.value)
    return numbers, reasons
