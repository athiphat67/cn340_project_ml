"""Task 3 v8 M2 tests: metrics and statistics, the walk-forward engine, the linear models, and leakage tests T2 and T4
(docs/05_LEAKAGE.md). Unit tests run on synthetic data; T2 and T4 read the M1 feature store and skip without it."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy.signal import lfilter

from src.task3.versions8.pipeline import evaluate as ev
from src.task3.versions8.pipeline import linear, load

HAVE_STORE = (load.ROOT / load.cfg()["store"] / "manifest.json").exists()
needs_store = pytest.mark.skipif(not HAVE_STORE, reason="M1 feature store not built")


# ---------------------------------------------------------------- metrics and statistics

def test_price_forecast_and_skill():
    c, d, y_hat = np.array([100.0, 50.0]), np.array([0.0, 2.0]), np.array([0.01, 0.0])
    assert np.allclose(ev.price_forecast(c, d, y_hat), [100 * np.exp(0.01), 48.0])
    assert np.isclose(ev.skill(np.array([1.0, 1.0]), np.array([2.0, 2.0])), 0.75)
    assert np.isclose(ev.pooled_skill({"a": np.array([1.0]), "b": np.array([10.0])}, {"a": np.array([2.0]), "b": np.array([20.0])},
                                      {"a": 1.0, "b": 10.0}), 0.75)


def test_tick_size_band_edges_and_tick_share():
    assert ev.tick_size(np.array([1.99, 2.0, 99.75, 100.0, 400.0])).tolist() == [0.01, 0.02, 0.25, 0.50, 2.00]
    assert ev.tick_share(np.array([100.0, 100.0]), np.array([100.0, 100.25]), np.array([100.0, 100.0])) == 0.5  # 0.25 is a half tick of 0.50


def test_qlike_is_zero_at_truth_and_positive_elsewhere():
    v = np.array([1.0, 2.0, 3.0])
    assert np.allclose(ev.qlike(v, v), 0.0) and (ev.qlike(v, v * 1.5) > 0).all() and (ev.qlike(v, v / 1.5) > 0).all()


def test_newey_west_matches_iid_variance_and_grows_with_autocorrelation():
    rng = np.random.default_rng(0)
    iid = rng.normal(size=4000)
    assert np.isclose(ev.newey_west_var_of_mean(iid), iid.var() / len(iid), rtol=0.15)
    ar = np.zeros(4000)
    for i in range(1, 4000):
        ar[i] = 0.7 * ar[i - 1] + rng.normal()
    assert ev.newey_west_var_of_mean(ar) > 2 * ar.var() / len(ar)


def test_clark_west_rejects_a_useful_signal_and_not_an_irrelevant_one():
    rng = np.random.default_rng(1)
    n = 3000
    x, noise = rng.normal(size=n), rng.normal(size=n)
    y = 0.3 * x + noise
    c_b = np.zeros(n)
    useful = ev.clark_west(y - c_b, y - 0.3 * x, c_b, 0.3 * x)
    irrelevant = ev.clark_west(y - c_b, y - 0.3 * rng.normal(size=n), c_b, 0.3 * rng.normal(size=n))
    assert useful["p"] < 1e-6 and irrelevant["p"] > 0.01


def test_diebold_mariano_sign():
    rng = np.random.default_rng(2)
    a, b = rng.normal(size=2000) ** 2, 2 * rng.normal(size=2000) ** 2
    assert ev.diebold_mariano(a, b)["stat"] < -3


def test_bootstrap_ci_is_deterministic_and_brackets_the_point_estimate():
    rng = np.random.default_rng(3)
    e_b = rng.normal(size=(600, 2)) * 2
    e_m = e_b * 0.9 + rng.normal(size=(600, 2)) * 0.2
    cbar = np.array([100.0, 50.0])
    lo, hi = ev.bootstrap_skill_ci(e_m, e_b, cbar, draws=2000)
    assert (lo, hi) == ev.bootstrap_skill_ci(e_m, e_b, cbar, draws=2000)
    point = ev.pooled_skill({"a": e_m[:, 0], "b": e_m[:, 1]}, {"a": e_b[:, 0], "b": e_b[:, 1]}, {"a": 100.0, "b": 50.0})
    assert lo < point < hi


def test_mincer_zarnowitz_recovers_slope():
    rng = np.random.default_rng(4)
    x = rng.normal(size=5000)
    mz = ev.mincer_zarnowitz(2 * x + 0.1 * rng.normal(size=5000), x)
    assert np.isclose(mz["slope"], 2.0, atol=0.02) and np.isclose(mz["intercept"], 0.0, atol=0.01)


# ---------------------------------------------------------------- engine and models on synthetic rows

def synthetic_rows(n_days: int = 700, seed: int = 0) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    cal = pd.bdate_range("2018-01-01", periods=n_days + 1).to_numpy()
    frames = []
    for s in load.cfg()["symbols"]:
        x = rng.normal(size=(n_days, len(linear.FEATS)))
        df = pd.DataFrame(x, columns=linear.FEATS)
        df["y"] = 0.5 * x[:, 0] + rng.normal(size=n_days) * 0.5
        df["v"] = np.exp(0.8 * x[:, linear.FEATS.index("lrv_d")] + rng.normal(size=n_days) * 0.3 - 8)
        df["C"], df["D_next"] = 100.0, 0.0
        df["C_next"] = df["C"] * np.exp(df["y"])
        df["date"], df["label_date"], df["stock"] = cal[:-1], cal[1:], s
        df["segment"], df["ok_y"], df["ok_v"] = "select", True, True
        frames.append(df)
    return pd.concat(frames, ignore_index=True).sort_values(["date", "stock"]).reset_index(drop=True), cal


def test_engine_trains_only_on_labels_known_five_sessions_before_the_origin():
    rows, cal = synthetic_rows()
    seen = []

    def fit(train):
        seen.append(train)
        return linear.fit_ols(train)

    dates = sorted(rows["date"].unique())[300:340]
    _, models = linear.walk_forward(rows, cal, dates, fit, linear.predict_ols, "ok_y")
    assert len(seen) == len(dates) == len(models)
    for d, train in zip(dates, seen):
        assert train["label_date"].max() <= linear.cut_date(cal, d)
        assert train["label_date"].max() == cal[list(cal).index(d) - 5]
    assert [len(t) for t in seen] == sorted(len(t) for t in seen)   # expanding window


def test_engine_quarterly_refit_fits_once_per_quarter():
    rows, cal = synthetic_rows()
    dates = [d for d in sorted(rows["date"].unique()) if d >= np.datetime64("2019-01-01")]
    _, models = linear.walk_forward(rows, cal, dates, linear.fit_ols, linear.predict_ols, "ok_y", every="Q")
    assert len(models) == len({(pd.Timestamp(d).year, pd.Timestamp(d).quarter) for d in dates})


def test_cut_date_refuses_to_wrap_around_the_calendar():
    cal = pd.bdate_range("2020-01-01", periods=30).to_numpy()
    with pytest.raises(ValueError, match="fewer than 5 sessions"):
        linear.cut_date(cal, cal[3])


def test_ols_recovers_the_signal_and_standardises_on_the_training_window():
    rows, _ = synthetic_rows()
    m = linear.fit_ols(rows)
    pred = linear.predict_ols(m, rows)
    assert np.corrcoef(pred, rows["y"])[0, 1] > 0.6
    assert np.allclose(m.mu, rows[linear.FEATS].mean())


def test_har_is_nearly_unbiased_after_smearing():
    rows, _ = synthetic_rows()
    m = linear.fit_har(rows)
    assert np.isclose(linear.predict_har(m, rows).mean() / rows["v"].mean(), 1.0, atol=0.05)


def test_lambda_is_zero_without_evidence_and_shrinks_an_overconfident_forecast():
    cut = np.datetime64("2020-01-01")
    few = pd.DataFrame({"label_date": [np.datetime64("2019-12-01")] * 10, "y": [1.0] * 10, "pred": [1.0] * 10})
    assert linear.choose_lambda(few, cut) == 0.0
    rng = np.random.default_rng(5)
    y = rng.normal(size=500)
    oos = pd.DataFrame({"label_date": np.datetime64("2019-06-01"), "y": y, "pred": y * 0.5 + rng.normal(size=500) * 2})  # too large and noisy
    assert linear.choose_lambda(oos, cut) < 1.0


def test_garch_fit_recovers_parameters():
    rng = np.random.default_rng(6)
    omega, alpha, beta, n = 0.05, 0.08, 0.90, 6000
    r, h = np.empty(n), omega / (1 - alpha - beta)
    for t in range(n):
        r[t] = np.sqrt(h) * rng.normal()
        h = omega + alpha * r[t] ** 2 + beta * h
    th = linear.fit_garch(r)
    assert np.isclose(th[1] + th[2], alpha + beta, atol=0.03) and np.isclose(th[1], alpha, atol=0.04)
    # the filter equals the plain recursion
    h_filter = linear._garch_h(r[:50], *th, float(np.var(r)))
    rec, hh = [], float(np.var(r))
    for t in range(50):
        rec.append(hh)
        hh = th[0] + th[1] * r[t] ** 2 + th[2] * hh
    assert np.allclose(h_filter, rec)
    assert lfilter is not None


@needs_store
def test_garch_fit_is_not_trapped_by_a_warm_start_on_the_near_integrated_ridge():
    """R0 run -a: fitting KBANK to 2022-12-31 gave persistence 0.9993 and a daily warm start never left it."""
    r = linear.load_panel(30).returns["KBANK"]
    x = r[r.index <= "2025-08-22"].to_numpy() * linear.GARCH_SCALE
    cold = linear.fit_garch(x)
    trapped = linear.fit_garch(x, np.array([0.1083, 0.1405, 0.8588]))
    assert cold[1] + cold[2] < 0.998 and np.allclose(cold, trapped, atol=1e-3)
    h0 = float(np.var(x))
    assert linear._garch_nll(trapped, x, h0) <= linear._garch_nll(cold, x, h0) + 1e-9


# ---------------------------------------------------------------- T4: fit-only-on-train (needs the store)

@pytest.fixture(scope="module")
def panel():
    return linear.load_panel(30)   # the interval R0 chose


def perturb_after_cut(p: linear.Panel, d: pd.Timestamp, seed: int = 7) -> linear.Panel:
    """Scramble features, labels and returns of every row the origin d may not train on (label day after the cut)."""
    cut = linear.cut_date(p.calendar, d)
    rows, rng = p.rows.copy(), np.random.default_rng(seed)
    late = (rows["label_date"] > cut) | rows["label_date"].isna()
    for c in linear.FEATS + ["y", "C_next"]:
        rows.loc[late, c] = rows.loc[late, c].to_numpy() * rng.uniform(0.2, 5, late.sum()) + rng.normal(size=late.sum())
    rows.loc[late, "v"] = rows.loc[late, "v"].to_numpy() * rng.uniform(0.2, 5, late.sum())
    return linear.Panel(rows, p.calendar, p.returns)


@needs_store
@pytest.mark.parametrize("when", ["2019-06-14", "2023-03-02", "2026-02-12"])
def test_T4_models_and_lambda_at_an_origin_ignore_everything_after_the_purge_cut(panel, when):
    d = pd.Timestamp(when)
    d = panel.rows.loc[panel.rows["date"] >= d, "date"].iloc[0]
    changed = perturb_after_cut(panel, d)
    for p in (panel, changed):
        assert p.rows["ok_y"].sum() == panel.rows["ok_y"].sum()
    outs = []
    for p in (panel, changed):
        dates = [x for x in sorted(p.rows.loc[p.rows["ok_y"], "date"].unique()) if x <= d]
        oos, models = linear.walk_forward(p.rows, p.calendar, dates, linear.fit_ols, linear.predict_ols, "ok_y")
        oos = oos.merge(p.rows[["stock", "date", "y", "label_date"]], on=["stock", "date"])
        har, hmodels = linear.walk_forward(p.rows, p.calendar, [d], linear.fit_har, linear.predict_har, "ok_v")
        outs.append((models[d], linear.choose_lambda(oos, linear.cut_date(p.calendar, d)), hmodels.get(d)))
    (m0, lam0, h0), (m1, lam1, h1) = outs
    assert np.array_equal(m0.beta, m1.beta) and m0.mu.equals(m1.mu) and m0.sd.equals(m1.sd)
    assert lam0 == lam1
    if h0 is not None:
        assert all(np.array_equal(h0.coef[s][0], h1.coef[s][0]) and h0.coef[s][1] == h1.coef[s][1] for s in h0.coef)


@needs_store
def test_T4_garch_parameters_ignore_returns_after_the_cut(panel):
    d = panel.rows.loc[panel.rows["date"] >= pd.Timestamp("2022-05-10"), "date"].iloc[0]
    cut = linear.cut_date(panel.calendar, d)
    s = load.cfg()["symbols"][0]
    r = panel.returns[s]
    r2 = r.copy()
    r2[r2.index > cut] *= 3.0
    fit = lambda x: linear.fit_garch(x[: int(np.searchsorted(x.index.to_numpy(), cut, side="right"))].to_numpy() * linear.GARCH_SCALE)
    assert np.array_equal(fit(r), fit(r2))


# ---------------------------------------------------------------- T2: label shuffle (needs the store)

def _pooled_skill_and_ci(scored: pd.DataFrame, y_hat_col: str) -> tuple[float, float, float]:
    sel = scored[scored["segment"] == "select"]
    stocks = sorted(sel["stock"].unique())
    cbar = {s: float(sel.loc[sel["stock"] == s, "C"].mean()) for s in stocks}
    err = lambda s, fc: (sel.loc[sel["stock"] == s, "C_next_true"] - fc(sel[sel["stock"] == s])).to_numpy()
    e_m = {s: err(s, lambda g: ev.price_forecast(g["C"], g["D_next"], g[y_hat_col])) for s in stocks}
    e_b = {s: err(s, lambda g: g["C"] - g["D_next"]) for s in stocks}
    cols = lambda e: pd.DataFrame({s: pd.Series(v, index=sel.loc[sel["stock"] == s, "date"].to_numpy()) for s, v in e.items()})
    lo, hi = ev.bootstrap_skill_ci(cols(e_m).to_numpy(), cols(e_b).reindex(cols(e_m).index).to_numpy(), np.array([cbar[s] for s in stocks]), draws=1000)
    return ev.pooled_skill(e_m, e_b, cbar), lo, hi


@needs_store
def test_T2_shuffled_training_labels_give_no_skill_over_b0_plus_xd(panel):
    """Train (and choose lambda) on y permuted within each stock, score against the true prices. Two views: the
    model as run (lambda by K20 must shrink to B0+XD) and the unshrunk model (pure fit-on-noise: never significantly > 0)."""
    rows = panel.rows.copy()
    rng = np.random.default_rng(340)
    shuffled = rows.copy()
    for _, g in rows[rows["ok_y"]].groupby("stock"):
        shuffled.loc[g.index, "y"] = rng.permutation(g["y"].to_numpy())
    scored, _, lam_by_date = linear.n0_ols(linear.Panel(shuffled, panel.calendar, panel.returns), pd.Timestamp("2019-01-01"))
    truth = rows.set_index(["stock", "date"])[["C_next"]].rename(columns={"C_next": "C_next_true"})
    scored = scored.set_index(["stock", "date"]).join(truth).reset_index()
    sk, lo, hi = _pooled_skill_and_ci(scored, "y_hat")
    sk1, lo1, hi1 = _pooled_skill_and_ci(scored, "pred")
    assert lo <= 0 <= hi and abs(sk) < 0.005, f"as run: skill {sk:.4f} CI [{lo:.4f}, {hi:.4f}]"
    assert np.mean([v == 0.0 for v in lam_by_date.values()]) > 0.5, "lambda should mostly shrink to 0 when labels carry no signal"
    assert lo1 <= 0 and sk1 < 0.005, f"unshrunk: skill {sk1:.4f} CI [{lo1:.4f}, {hi1:.4f}] is significantly positive on shuffled labels"
