"""T1 unit tests for Task 3 v3 module M3 — registered features.

Coverage follows ``core_structure.md`` section 9 and protocol 03a sections
5.2-5.14: one callable per registered feature, exact F0/F0C/F1/F2/F3 formulas,
per-feature information edges, destructive daily ``t`` exclusion, family caps,
symbol scope and causal peer/wavelet inputs.

Run with ``python -m pytest tests/test_task3_v3_features.py``.
"""

from __future__ import annotations

import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pywt
from pandas.testing import assert_frame_equal

from src.task3.versions3.pipeline.build import cutoff
from src.task3.versions3.pipeline.build.features import f0, f0c, f1, f2, f3
from src.task3.versions3.pipeline.build.features.registry import (
    FeatureContext,
    assert_feature_edges,
    build_feature_values,
    compose_feature_set,
    registered_functions,
    validate_feature_registry,
)
from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.io.registries import load_feature_registry

BANGKOK = "Asia/Bangkok"
REPO = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO / "src/task3/versions3/docs/feature_registry.yaml"


def _stamp(day: date, hour: int, minute: int) -> pd.Timestamp:
    return pd.Timestamp(
        year=day.year,
        month=day.month,
        day=day.day,
        hour=hour,
        minute=minute,
        tz=BANGKOK,
    )


def _bars(day: date) -> pd.DataFrame:
    rows: list[dict] = []
    first = _stamp(day, 12, 30)
    closes = 100.0 * np.exp(0.01 * np.arange(20, dtype="float64"))
    for index, close in enumerate(closes):
        start = first + pd.Timedelta(minutes=10 * index)
        rows.append(
            {
                "symbol": "KBANK",
                "trade_date": day,
                "timestamp": start,
                "bar_end": start + pd.Timedelta(minutes=10),
                "session": "afternoon",
                "open": close / np.exp(0.002),
                "high": close * 1.003,
                "low": close * 0.997,
                "close": close,
            }
        )
    return pd.DataFrame(rows)


def _peer_bars(symbol: str, day: date, drift: float) -> pd.DataFrame:
    bars = _bars(day).copy()
    bars["symbol"] = symbol
    scale = np.exp(drift * np.arange(len(bars), dtype="float64"))
    for column in ("open", "high", "low", "close"):
        bars[column] = bars[column].to_numpy(dtype="float64") * scale
    return bars


def _daily(day: date) -> pd.DataFrame:
    days = pd.bdate_range(end=pd.Timestamp(day) - pd.offsets.BDay(1), periods=70)
    prices = 80.0 * np.exp(0.005 * np.arange(70, dtype="float64"))
    gaps = 0.001 * ((np.arange(70) % 5) - 2)
    return pd.DataFrame(
        {
            "trade_date": [stamp.date() for stamp in days],
            "P": prices,
            "L": prices / np.exp(gaps),
            "H": prices * 1.012,
            "Lo": prices * 0.988,
            "dividend": np.zeros(70, dtype="float64"),
            "xd_unknown": np.zeros(70, dtype="bool"),
            "feature_edge_ts": [
                _stamp(stamp.date(), 16, 30) for stamp in days
            ],
        }
    )


def _context() -> FeatureContext:
    day = date(2025, 1, 31)
    daily = _daily(day)
    peer_daily = {}
    for symbol, base, drift in (("BBL", 120.0, 0.003), ("KTB", 20.0, 0.007)):
        steps = np.arange(len(daily), dtype="float64")
        values = base * np.exp(np.cumsum(drift + 0.001 * np.sin(steps / 3.0)))
        peer_daily[symbol] = pd.DataFrame(
            {
                "trade_date": daily["trade_date"],
                "L": values,
                "feature_edge_ts": daily["feature_edge_ts"],
            }
        )
    return FeatureContext(
        symbol="KBANK",
        trade_date=day,
        c_t=_stamp(day, 15, 59),
        bars=_bars(day),
        daily=daily,
        L_lag_bars=0,
        current_dividend=0.0,
        current_is_xd=False,
        current_xd_unknown=False,
        current_ca_edge_ts=_stamp(day, 9, 0),
        peer_bars={
            "BBL": _peer_bars("BBL", day, 0.001),
            "KTB": _peer_bars("KTB", day, -0.001),
        },
        peer_daily=peer_daily,
    )


def _daily_rho(frame: pd.DataFrame) -> np.ndarray:
    prices = frame["P"].to_numpy(dtype="float64")
    dividends = frame["dividend"].to_numpy(dtype="float64")
    return np.log((prices[1:] + dividends[1:]) / prices[:-1])


class RegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = load_feature_registry(REGISTRY_PATH)

    def test_registry_has_exactly_one_callable_per_registered_feature(self) -> None:
        functions = registered_functions()
        validate_feature_registry(self.registry, functions)
        self.assertEqual(len(functions), 45)
        self.assertEqual(tuple(functions), self.registry.ids())
        for feature_id, function in functions.items():
            with self.subTest(feature=feature_id):
                self.assertEqual(function.__name__, feature_id)

    def test_family_counts_equal_the_registered_caps(self) -> None:
        expected = {"F0": 5, "F0C": 6, "F1": 21, "F2": 8, "F3": 5}
        for family, count in expected.items():
            with self.subTest(family=family):
                self.assertEqual(len(self.registry.ids(family)), count)
                self.assertEqual(self.registry.cap(family), count)

    def test_fs0_to_fs3_follow_registry_order(self) -> None:
        fs0 = compose_feature_set(self.registry, "KBANK", "FS0")
        fs1 = compose_feature_set(self.registry, "KBANK", "FS1")
        fs2 = compose_feature_set(self.registry, "KBANK", "FS2")
        fs3_kbank = compose_feature_set(self.registry, "KBANK", "FS3")
        fs3_advanc = compose_feature_set(self.registry, "ADVANC", "FS3")
        self.assertEqual(fs0, self.registry.ids("F0") + self.registry.ids("F0C"))
        self.assertEqual(fs1, fs0 + self.registry.ids("F1"))
        self.assertEqual(fs2, fs1 + self.registry.ids("F2"))
        self.assertEqual(fs3_kbank, fs2 + self.registry.ids("F3"))
        self.assertEqual(fs3_advanc, fs1 + self.registry.ids("F3"))
        self.assertEqual(len(fs0), 11)
        self.assertEqual(len(fs1), 32)
        self.assertEqual(len(fs2), 40)
        self.assertEqual(len(fs3_kbank), 45)
        self.assertEqual(len(fs3_advanc), 37)

    def test_f2_is_kbank_only(self) -> None:
        self.assertEqual(self.registry.symbol_scope("F2"), "KBANK")
        with self.assertRaises(ContractError) as caught:
            compose_feature_set(self.registry, "ADVANC", "FS2")
        self.assertEqual(caught.exception.first_bad_key, "F2")
        self.assertEqual(caught.exception.expected, "KBANK")
        self.assertEqual(caught.exception.actual, "ADVANC")

    def test_every_f2_and_f3_callable_returns_a_scalar(self) -> None:
        context = _context()
        for feature_id in self.registry.ids("F2") + self.registry.ids("F3"):
            with self.subTest(feature=feature_id):
                result = registered_functions()[feature_id](context)
                self.assertIsInstance(result.value, float)
                self.assertLessEqual(result.edge_ts, context.c_t)


class F2FormulaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.context = _context()

    def test_peer_and_relative_formulas(self) -> None:
        current = []
        for peer in ("BBL", "KTB"):
            bars = self.context.peer_bars[peer]
            current.append(np.log(float(bars.iloc[-1]["close"]) / float(bars.iloc[0]["open"])))
        peer_mean = float(np.mean(current))
        own = np.log(
            float(self.context.bars.iloc[-1]["close"])
            / float(self.context.bars.iloc[0]["open"])
        )
        self.assertAlmostEqual(f2.f2_peer_ret_intraday(self.context).value, peer_mean, places=12)
        self.assertAlmostEqual(f2.f2_rel_ret_intraday(self.context).value, own - peer_mean, places=12)
        self.assertAlmostEqual(f2.f2_peer_disp(self.context).value, np.std(current, ddof=1), places=12)

    def test_peer_momentum_beta_corr_and_residual(self) -> None:
        for days, function in ((5, f2.f2_peer_dret_5d), (22, f2.f2_peer_dret_22d)):
            expected = np.mean(
                [
                    np.log(
                        float(self.context.peer_bars[peer].iloc[-1]["close"])
                        / float(self.context.peer_daily[peer].iloc[-days]["L"])
                    )
                    for peer in ("BBL", "KTB")
                ]
            )
            self.assertAlmostEqual(function(self.context).value, expected, places=12)

        own = np.diff(np.log(self.context.daily["L"].to_numpy(dtype="float64")[-61:]))
        peer = np.mean(
            [
                np.diff(np.log(self.context.peer_daily[name]["L"].to_numpy(dtype="float64")[-61:]))
                for name in ("BBL", "KTB")
            ],
            axis=0,
        )
        beta = np.cov(own, peer, ddof=1)[0, 1] / np.var(peer, ddof=1)
        corr = np.corrcoef(own, peer)[0, 1]
        self.assertAlmostEqual(f2.f2_beta_60d(self.context).value, beta, places=12)
        self.assertAlmostEqual(f2.f2_corr_60d(self.context).value, corr, places=12)
        current_peer = f2.f2_peer_ret_intraday(self.context).value
        own_current = np.log(
            float(self.context.bars.iloc[-1]["close"])
            / float(self.context.bars.iloc[0]["open"])
        )
        self.assertAlmostEqual(
            f2.f2_resid_intraday(self.context).value,
            own_current - beta * current_peer,
            places=12,
        )


class F3FormulaTest(unittest.TestCase):
    def test_wavelet_formulas(self) -> None:
        context = _context()
        close = context.bars["close"].to_numpy(dtype="float64")[-17:]
        returns = np.diff(np.log(close))
        c_a2, c_d2, c_d1 = pywt.wavedec(
            returns, "db2", mode="symmetric", level=2
        )
        total = np.square(c_a2).sum() + np.square(c_d2).sum() + np.square(c_d1).sum()
        expected = {
            "f3_wav_a2_last": c_a2[-1],
            "f3_wav_a2_slope": np.polyfit(np.arange(len(c_a2)), c_a2, 1)[0],
            "f3_wav_re_d1": np.square(c_d1).sum() / total,
            "f3_wav_re_d2": np.square(c_d2).sum() / total,
            "f3_wav_d1_std": np.std(c_d1, ddof=1),
        }
        for feature_id, value in expected.items():
            with self.subTest(feature=feature_id):
                self.assertAlmostEqual(getattr(f3, feature_id)(context).value, value, places=12)


class F0FormulaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.context = _context()
        self.close = self.context.bars["close"].to_numpy(dtype="float64")
        self.open = float(self.context.bars.iloc[0]["open"])
        self.previous_close = float(self.context.daily.iloc[-1]["P"])

    def test_f0_formulas(self) -> None:
        returns = np.diff(np.log(self.close))
        expected = {
            "f0_ret_prev_open": np.log(self.open / self.previous_close),
            "f0_ret_open_L": np.log(self.close[-1] / self.open),
            "f0_ret_30m": np.log(self.close[-1] / self.close[-4]),
            "f0_range_intraday": (
                self.context.bars["high"].max() - self.context.bars["low"].min()
            )
            / self.close[-1],
            "f0_rv_intraday": np.sqrt(np.square(returns).sum()) / np.sqrt(len(self.close)),
        }
        for feature_id, value in expected.items():
            with self.subTest(feature=feature_id):
                result = getattr(f0, feature_id)(self.context)
                self.assertAlmostEqual(result.value, value, places=12)
                expected_edge = (
                    self.context.bars.iloc[0]["timestamp"]
                    if feature_id == "f0_ret_prev_open"
                    else self.context.bars.iloc[-1]["bar_end"]
                )
                self.assertEqual(result.edge_ts, expected_edge)


class F0CFormulaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.context = _context()

    def test_f0c_formulas(self) -> None:
        dow = self.context.trade_date.weekday()
        expected = {
            "f0c_dow_sin": np.sin(2.0 * np.pi * dow / 5.0),
            "f0c_dow_cos": np.cos(2.0 * np.pi * dow / 5.0),
            "f0c_n_bars": 20.0,
            "f0c_L_lag_bars": 0.0,
            "f0c_is_xd": 0.0,
            "f0c_ca_window_open": 0.0,
        }
        for feature_id, value in expected.items():
            with self.subTest(feature=feature_id):
                result = getattr(f0c, feature_id)(self.context)
                self.assertAlmostEqual(result.value, value, places=12)


class F1FormulaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.context = _context()
        self.close = self.context.bars["close"].to_numpy(dtype="float64")
        self.high = self.context.bars["high"].to_numpy(dtype="float64")
        self.low = self.context.bars["low"].to_numpy(dtype="float64")
        self.returns = np.diff(np.log(self.close))
        self.daily = self.context.daily
        self.rho = _daily_rho(self.daily)
        self.rho_t = np.log(self.close[-1] / float(self.daily.iloc[-1]["P"]))

    def test_intraday_f1_formulas(self) -> None:
        x = np.arange(12, dtype="float64")
        y = np.log(self.close[-12:])
        slope, intercept = np.polyfit(x, y, 1)
        fitted = intercept + slope * x
        r2 = 1.0 - np.square(y - fitted).sum() / np.square(y - y.mean()).sum()
        rv6 = np.sqrt(np.square(self.returns[-6:]).sum() / 6.0)
        rv_all = np.sqrt(np.square(self.returns).sum()) / np.sqrt(len(self.close))
        expected = {
            "f1_ret_1b": np.log(self.close[-1] / self.close[-2]),
            "f1_ret_6b": np.log(self.close[-1] / self.close[-7]),
            "f1_ret_12b": np.log(self.close[-1] / self.close[-13]),
            "f1_slope_12b": slope,
            "f1_trend_r2_12b": r2,
            "f1_loc_day": (self.close[-1] - self.low.min())
            / (self.high.max() - self.low.min()),
            "f1_z_12b": (self.close[-1] - self.close[-12:].mean())
            / self.close[-12:].std(ddof=1),
            "f1_rv_6b": rv6,
            "f1_rv_ratio": rv6 / rv_all,
        }
        for feature_id, value in expected.items():
            with self.subTest(feature=feature_id):
                result = getattr(f1, feature_id)(self.context)
                self.assertAlmostEqual(result.value, value, places=12)

    def test_daily_momentum_and_volatility_formulas(self) -> None:
        expected = {
            "f1_dret_5d": self.rho_t + self.rho[-4:].sum(),
            "f1_dret_22d": self.rho_t + self.rho[-21:].sum(),
            "f1_dret_60d": self.rho_t + self.rho[-59:].sum(),
            "f1_dvol_5d": self.rho[-5:].std(ddof=1),
            "f1_dvol_22d": self.rho[-22:].std(ddof=1),
            "f1_dvol_ratio": self.rho[-5:].std(ddof=1)
            / self.rho[-22:].std(ddof=1),
        }
        for feature_id, value in expected.items():
            with self.subTest(feature=feature_id):
                result = getattr(f1, feature_id)(self.context)
                if np.isnan(value):
                    self.assertTrue(np.isnan(result.value))
                else:
                    self.assertAlmostEqual(result.value, value, places=12)

    def test_daily_location_range_and_lagged_gap_formulas(self) -> None:
        local_returns = np.concatenate((self.rho[-20:], [self.rho_t]))
        ell = np.concatenate(([0.0], np.cumsum(local_returns)))
        previous = self.daily.iloc[-1]
        gaps = np.log(
            self.daily["P"].to_numpy(dtype="float64")
            / self.daily["L"].to_numpy(dtype="float64")
        )
        parkinson = np.sqrt(
            np.square(
                np.log(
                    self.daily["H"].to_numpy(dtype="float64")[-5:]
                    / self.daily["Lo"].to_numpy(dtype="float64")[-5:]
                )
            ).sum()
            / (4.0 * np.log(2.0) * 5.0)
        )
        expected = {
            "f1_dloc_22d": (ell[-1] - ell.min()) / (ell.max() - ell.min()),
            "f1_parkinson_5d": parkinson,
            "f1_dhl_1d": (previous["H"] - previous["Lo"]) / previous["P"],
            "f1_gap_lag1": gaps[-1],
            "f1_gap_ma5": gaps[-5:].mean(),
            "f1_gap_sd22": gaps[-22:].std(ddof=1),
        }
        for feature_id, value in expected.items():
            with self.subTest(feature=feature_id):
                result = getattr(f1, feature_id)(self.context)
                self.assertAlmostEqual(result.value, value, places=12)


class LeakageAndMissingTest(unittest.TestCase):
    def test_context_rejects_same_day_daily_row(self) -> None:
        context = _context()
        leaked = pd.concat(
            [
                context.daily,
                context.daily.iloc[[-1]].assign(trade_date=context.trade_date),
            ],
            ignore_index=True,
        )
        with self.assertRaises(ContractError) as caught:
            FeatureContext(**{**context.arguments(), "daily": leaked})
        self.assertEqual(caught.exception.gate_id, "T10-G1_CUTOFF")

    def test_context_rejects_undeclared_or_banned_columns(self) -> None:
        context = _context()
        leaked = context.daily.assign(closing_label=5000.0)
        with self.assertRaises(ContractError) as caught:
            FeatureContext(**{**context.arguments(), "daily": leaked})
        self.assertEqual(caught.exception.first_bad_key, "closing_label")

    def test_context_rejects_post_cutoff_and_closing_label_bars(self) -> None:
        context = _context()
        for session in ("afternoon", "closing_label"):
            leaked = context.bars.iloc[[-1]].copy()
            leaked["timestamp"] = _stamp(context.trade_date, 16, 20)
            leaked["bar_end"] = _stamp(context.trade_date, 16, 30)
            leaked["session"] = session
            with self.subTest(session=session):
                with self.assertRaises(ContractError) as caught:
                    FeatureContext(
                        **{
                            **context.arguments(),
                            "bars": pd.concat([context.bars, leaked], ignore_index=True),
                        }
                    )
                self.assertEqual(caught.exception.gate_id, "T10-G1_CUTOFF")

    def test_all_implemented_feature_edges_are_at_or_before_cutoff(self) -> None:
        context = _context()
        registry = load_feature_registry(REGISTRY_PATH)
        results = build_feature_values(context, registry, "FS1")
        self.assertEqual(len(results), 32)
        assert_feature_edges(results, context.c_t)
        for feature_id, result in results.items():
            with self.subTest(feature=feature_id):
                self.assertLessEqual(result.edge_ts, context.c_t)

    def test_future_bar_perturbation_is_bit_invariant_after_destructive_cutoff(self) -> None:
        context = _context()
        registry = load_feature_registry(REGISTRY_PATH)
        future = context.bars.iloc[[-1]].copy()
        future["timestamp"] = _stamp(context.trade_date, 16, 20)
        future["bar_end"] = _stamp(context.trade_date, 16, 30)
        future["close"] = 5000.0
        future["high"] = 5001.0
        future["low"] = 4999.0
        full = pd.concat([context.bars, future], ignore_index=True)
        perturbed = full.copy()
        perturbed.loc[perturbed.index[-1], ["open", "high", "low", "close"]] = (
            9000.0,
            9001.0,
            8999.0,
            9000.5,
        )

        results: list[dict] = []
        for raw in (full, perturbed):
            visible = cutoff.available_bars(raw, context.c_t)
            rebuilt = FeatureContext(
                **{**context.arguments(), "bars": visible}
            )
            results.append(build_feature_values(rebuilt, registry, "FS1"))
        self.assertEqual(results[0], results[1])

    def test_features_do_not_mutate_their_inputs(self) -> None:
        context = _context()
        bars_before = context.bars.copy(deep=True)
        daily_before = context.daily.copy(deep=True)
        registry = load_feature_registry(REGISTRY_PATH)
        build_feature_values(context, registry, "FS1")
        assert_frame_equal(context.bars, bars_before)
        assert_frame_equal(context.daily, daily_before)

    def test_insufficient_history_returns_nan_without_filling(self) -> None:
        context = _context()
        short = FeatureContext(
            **{
                **context.arguments(),
                "bars": context.bars.iloc[-2:].copy(),
                "daily": context.daily.iloc[-2:].copy(),
            }
        )
        for function in (
            f0.f0_ret_30m,
            f1.f1_ret_12b,
            f1.f1_dret_60d,
            f1.f1_gap_sd22,
        ):
            with self.subTest(feature=function.__name__):
                self.assertTrue(np.isnan(function(short).value))

    def test_nonfinite_trend_input_returns_nan_without_fitting(self) -> None:
        context = _context()
        bars = context.bars.copy()
        bars.loc[bars.index[-3], "close"] = np.nan
        missing = FeatureContext(**{**context.arguments(), "bars": bars})
        self.assertTrue(np.isnan(f1.f1_slope_12b(missing).value))
        self.assertTrue(np.isnan(f1.f1_trend_r2_12b(missing).value))

    def test_xd_unknown_poisoning_is_visible_and_window_local(self) -> None:
        context = _context()
        daily = context.daily.copy()
        daily.loc[daily.index[-3], "xd_unknown"] = True
        poisoned = FeatureContext(**{**context.arguments(), "daily": daily})
        self.assertEqual(f0c.f0c_ca_window_open(poisoned).value, 1.0)
        self.assertTrue(np.isnan(f1.f1_dret_5d(poisoned).value))

        first_location_day = context.daily.copy()
        first_location_day.loc[first_location_day.index[-21], "xd_unknown"] = True
        location_poisoned = FeatureContext(
            **{**context.arguments(), "daily": first_location_day}
        )
        self.assertTrue(np.isnan(f1.f1_dloc_22d(location_poisoned).value))

    def test_current_xd_unknown_blocks_current_adjusted_returns(self) -> None:
        context = _context()
        poisoned = FeatureContext(
            **{**context.arguments(), "current_xd_unknown": True}
        )
        self.assertTrue(np.isnan(f0.f0_ret_prev_open(poisoned).value))
        self.assertTrue(np.isnan(f1.f1_dret_5d(poisoned).value))


if __name__ == "__main__":
    unittest.main()
