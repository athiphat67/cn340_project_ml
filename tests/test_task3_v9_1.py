"""Task 3 v9.1 (tickets/T00 §6): the runner reproduces v9, and every input builder is point-in-time.

    OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_task3_v9_1.py -q      # ~minutes (test 1 refits v9 models)
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from src.task3.versions9 import features as F
from src.task3.versions9 import ladder as L
from src.task3.versions9_1 import inputs as I
from src.task3.versions9_1 import zoo as Z

V9 = {"morning": L.OUT / "v9-morning-20261028-a", "afternoon": L.OUT / "v9-afternoon-20261028-a"}
REPRO = {"R1": "mean", "R2": "ridge"}


@pytest.fixture(scope="module", params=["morning", "afternoon"])
def rnd_t(request):
    return request.param, I.table(request.param)


# 1 · the runner is v9's walk-forward: R1-R3 match the selection runs to the last bit (R4, the 1D-CNN, takes ~1 h:
#     checked by the logged R run instead)
def test_runner_reproduces_v9(rnd_t):
    rnd, t = rnd_t
    old = pd.read_parquet(V9[rnd] / "preds.parquet")
    reg = Z.registry(rnd)
    weeks = sorted(set(t.loc[(t["date"] >= Z.START) & (t["date"] <= dt.date(2022, 12, 31)), "week"]))
    for k, v9name in {**REPRO, "R3": Z.PICK[rnd]}.items():
        new = Z.walk(k, reg[k], t, rnd, weeks, {})
        o = old[old["spec"] == v9name].merge(new, on=["date", "stock"], suffixes=("_v9", ""))
        assert len(o) == len(new) == (old["spec"] == v9name).sum(), (k, len(o), len(new))
        assert np.array_equal(o["yhat_v9"].to_numpy(), o["yhat"].to_numpy()), k


# 2 · windows never see row d or later
def test_windows_point_in_time(rnd_t):
    rnd, t = rnd_t
    c = I.cols(rnd, None, "pooled")
    full = I.windows(t, c)
    ok = np.flatnonzero(np.isfinite(full).all(axis=(1, 2)))
    rng = np.random.default_rng(340)
    for i in rng.choice(ok, 50, replace=False):
        d, s = t.at[i, "date"], t.at[i, "stock"]
        cut = t[(t["stock"] != s) | (t["date"] <= d)].copy()
        cut.loc[cut.index == i, [*c, "y_m_", "y_a_"]] = np.nan          # row d's own values are invisible
        w = I.windows(cut, c)[list(cut.index).index(i)]
        assert np.array_equal(w, full[i]), (d, s)
    j = ok[ok + 1 < len(t)][0]
    assert t.at[j, "stock"] == t.at[j + 1, "stock"]
    assert np.array_equal(full[j + 1][-1], t.loc[j, [*c, "y_m_", "y_a_"]].to_numpy(float))   # last step = day d-1
    assert np.array_equal(full[j + 1][-2], full[j][-1])                  # the window slides one day


@pytest.fixture(scope="module")
def raw():
    return F.raw_inputs("KBANK")


# 3 · half-day candles rebuilt from data cut at a cutoff equal the full build up to that cutoff
def test_session_candles_point_in_time(raw):
    full = I.session_candles(raw)
    am_days = full.loc[full["half"] == "am", "date"]
    days = [am_days[am_days >= d].iloc[0] for d in (dt.date(2019, 6, 14), dt.date(2022, 3, 2), dt.date(2025, 7, 10))]
    for d in days:
        for t_ in (F.CUTOFF["morning"], F.CUTOFF["afternoon"]):
            cutoff = pd.Timestamp(dt.datetime.combine(d, t_), tz=F.BKK)
            c = I.session_candles(F.truncate(raw, cutoff))
            a = full[full["known_at"] <= cutoff].reset_index(drop=True)
            b = c[c["known_at"] <= cutoff].reset_index(drop=True)
            pd.testing.assert_frame_equal(a, b)
            last = a.iloc[-1]
            assert (last["date"], last["half"]) == ((d, "am") if t_ == F.CUTOFF["afternoon"] else (a.iloc[-1]["date"], "pm"))
            assert last["date"] < d or t_ == F.CUTOFF["afternoon"]


def test_session_candles_match_store(raw):
    c = I.session_candles(raw).set_index(["date", "half"])["close"]
    s = pd.read_parquet(F.STORE / "afternoon.parquet").query("stock == 'KBANK'").set_index("date")
    am = c.xs("am", level="half").reindex(s.index)
    pm = c.xs("pm", level="half").reindex(s.index)
    both = s["P"].notna() & am.notna()
    assert np.allclose(am[both], s.loc[both, "P"])
    both = s["C"].notna() & pm.notna()
    assert np.allclose(pm[both], s.loc[both, "C"])


# 4 · XD back-adjustment: the last close before an XD morning becomes its anchor C_{d-1} - D_d
def test_adjust_xd():
    t = I.table("afternoon")
    k = t[t["stock"] == "KBANK"].reset_index(drop=True)
    G = I.xd_log_factor(t, "KBANK")
    xd = k[k["D"] > 0].iloc[-1]
    prev = k[k["date"] < xd["date"]].iloc[-1]
    adj = I.adjust_xd([prev["date"]], np.array([xd["C_prev"]]), G, xd["date"])
    assert np.isclose(adj[0], xd["C_prev"] - xd["D"])
    same = I.adjust_xd([xd["date"]], np.array([100.0]), G, xd["date"])
    assert same[0] == 100.0                                              # the XD day itself is already ex-dividend
    before = I.adjust_xd([prev["date"]], np.array([xd["C_prev"]]), G, prev["date"])
    assert before[0] == xd["C_prev"]                                     # an XD after `asof` is not known yet


# 5 · same inputs, same forecasts (pooled HGB uses a fixed seed)
def test_repeatable():
    t = I.table("afternoon")
    reg = Z.registry("afternoon")
    weeks = sorted(set(t.loc[(t["date"] >= Z.START) & (t["date"] <= dt.date(2019, 2, 28)), "week"]))
    a = Z.walk("R3", reg["R3"], t, "afternoon", weeks, {})
    b = Z.walk("R3", reg["R3"], t, "afternoon", weeks, {})
    assert len(a) > 0 and np.array_equal(a["yhat"].to_numpy(), b["yhat"].to_numpy())


# 6 · the registry holds every ticket spec (T00 §2: 38 / 41 with D01 computed in T05) and implemented ones run
def test_registry_complete():
    for rnd, n in (("morning", 37), ("afternoon", 40)):
        reg = Z.registry(rnd)
        assert sum(m["group"] != "R" for m in reg.values()) == n, rnd
    assert {"R0", "R1", "R2", "R3", "R4"} <= set(Z.registry("afternoon"))
    assert all(m["pooled"] for k, m in Z.registry("afternoon").items() if m["group"] == "E")   # T04 §1.3


def test_smoke_implemented():
    out = Z.main(["afternoon", "--group", "R", "--smoke", "--only", "R0", "R1", "R2", "R3"])
    assert all(v > 0 for v in out["counts"].values()), out


# ---------------------------------------------------------------- T01 group A (tickets/T01 §3)

from src.task3.versions9_1 import models_tab as A  # noqa: E402


def _toy(n=400, p=6, seed=340):
    rng = np.random.default_rng(seed)
    X = rng.standard_normal((n, p))
    return X, X @ rng.standard_normal(p) * 0.1 + rng.standard_normal(n) * 0.01


def test_lasso_near_zero_alpha_is_ols():
    X, y = _toy()
    ols = L.train("ols", X, y, None)(X)
    lasso = A.TRAIN["A01"](X, y, 1e-10)(X)
    assert np.allclose(lasso / y.std(), ols / y.std(), atol=1e-6)


def test_pcr_all_components_is_ols():
    X, y = _toy()
    assert np.allclose(A.TRAIN["A04"](X, y, X.shape[1])(X), L.train("ols", X, y, None)(X), atol=1e-10)


@pytest.mark.parametrize("k", ["A09", "A10", "A11"])
def test_booster_curve_matches_refit(k):
    X, y = _toy()
    tr, va = slice(0, 300), slice(300, 400)
    _, best, v = A.TRAIN[k](X[tr], y[tr], Z.MODELS[k]["grid"][0], val=(X[va], y[va]))
    f = A.TRAIN[k](X[tr], y[tr], Z.MODELS[k]["grid"][0], n_iter=best)
    assert np.isclose(v, ((y[va] - f(X[va])) ** 2).mean(), rtol=1e-5), (k, best)


def test_nn_repeatable():
    X, y = _toy()
    a = A.TRAIN["A12"](X, y, 1e-3, n_iter=5)(X)
    b = A.TRAIN["A12"](X, y, 1e-3, n_iter=5)(X)
    assert np.array_equal(a, b)


@pytest.mark.parametrize("k", [f"A{i:02d}" for i in range(1, 14)])
def test_predict_uses_training_window_only(k):
    X, y = _toy()
    hp = Z.MODELS[k]["grid"][0]
    f = A.TRAIN[k](X, y, hp, n_iter=5 if Z.MODELS[k]["iterative"] else None)
    Q = X[:10]
    extreme = np.vstack([Q, np.full((1, X.shape[1]), 1e6)])
    assert np.allclose(f(Q), f(extreme)[:10], rtol=0, atol=1e-12), k


# ---------------------------------------------------------------- T02 group B (tickets/T02 §5)

import torch  # noqa: E402

from src.task3.versions9_1 import models_seq as B  # noqa: E402

ENC = {"B02": lambda c, n, px: B.Last(torch.nn.LSTM, c, n, px), "B03": lambda c, n, px: B.Last(torch.nn.GRU, c, n, px),
       "B04": B.TCN, "B05": B.Trans, "B06": B.PatchTST, "B07": B.ITrans, "B08": B.DLinear, "B09": B.NHiTS,
       "B10": B.TFT, "B11": B.XLSTM, "B06m": lambda c, n, px: B.PatchTST(c, n, px, patch=15)}


# 1 · every encoder sees the latest day; the TCN's receptive field reaches the first day of the window
@pytest.mark.parametrize("k", list(ENC))
def test_encoder_sees_last_step(k):
    n = 155 if k == "B06m" else 20
    torch.manual_seed(340)
    enc = ENC[k](5, n, 3).eval()
    w, x = torch.randn(4, n, 5), torch.randn(4, 3)
    with torch.no_grad():
        h = enc(w, x)
        for step in ([-1, 0] if k == "B04" else [-1]):
            w2 = w.clone()
            w2[:, step] += 1.0
            assert h.shape == (4, B.H) and not torch.allclose(h, enc(w2, x)), (k, step)


# 2 · ARIMAX: one pass over the week's rows = refiltering the longer series with the same parameters, day by day;
#     a day's forecast never uses that day's y
def test_arimax_append_matches_refilter():
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    rng = np.random.default_rng(340)
    n, m = 300, 10
    e = rng.standard_normal((n, 2))
    y = np.zeros(n)
    for i in range(1, n):
        y[i] = 0.3 * y[i - 1] + e[i] @ [0.5, -0.2] + rng.standard_normal() * 0.5
    B.CTX.update(y=y, stock=np.array(["KBANK"] * n))
    X = np.column_stack([np.arange(n, dtype=float), e])
    f = B.arimax("test")(X[:n - m], y[:n - m], (1, 1))
    got = f(X[n - m:])
    ex = B._scale(e, f.scale).astype(float)
    for k in range(m):
        mod = SARIMAX(y[:n - m + k + 1], exog=ex[:n - m + k + 1], order=(1, 0, 1), trend="c").filter(f.res.params)
        assert np.isclose(got[k], mod.predict(start=n - m + k, end=n - m + k)[0], atol=1e-8), k
    y2 = y.copy()
    y2[n - 1] += 10.0
    B.CTX["y"] = y2
    assert np.array_equal(f(X[n - m:]), got)                              # the last day's own y is not used


# 3 · DLinear's trend with equal weights is the hand-computed 5-day moving average (ends repeated)
def test_dlinear_trend_is_moving_average():
    w = torch.randn(2, 20, 3, dtype=torch.float64)
    trend, rest = B.decompose(w)
    a = w.numpy()
    pad = np.concatenate([a[:, :1].repeat(2, 1), a, a[:, -1:].repeat(2, 1)], axis=1)
    hand = np.stack([pad[:, i:i + 5].mean(1) for i in range(20)], axis=1).transpose(0, 2, 1)
    assert np.allclose(trend.numpy(), hand) and torch.allclose(trend + rest, w.transpose(1, 2))


# ---------------------------------------------------------------- T03 group C (tickets/T03 §4; §4.2 = test_session_candles_match_store)

from src.task3.versions9_1 import models_fm as C  # noqa: E402


# 1 · a series context never holds day d's own y; Kronos's afternoon context ends with d's morning candle
def test_series_context_point_in_time():
    t = I.table("morning")
    y, st = t["y_m"].to_numpy(float), t["stock"].to_numpy()
    rows = np.flatnonzero((t["date"] >= dt.date(2021, 3, 1)).to_numpy())[:40]
    a = C.contexts(y, st, rows)
    y2 = y.copy()
    y2[rows] += 1.0                                                      # change day d's own y
    b = C.contexts(y2, st, rows[:1])
    assert np.array_equal(a[0], b[0]) and len(a[0]) == C.N_CTX
    i = rows[0]
    prev = np.flatnonzero((st == st[i]) & np.isfinite(y) & (np.arange(len(y)) < i))[-1]
    assert a[0][-1] == y[prev]


@pytest.mark.parametrize("rnd", ["morning", "afternoon"])
def test_kronos_context_point_in_time(rnd):
    t = I.table(rnd)
    i = int(np.flatnonzero(((t["date"] >= dt.date(2022, 6, 1)) & (t["stock"] == "KBANK")).to_numpy())[0])
    (x, ts), = C.kronos_inputs(t, rnd, np.array([i]))
    d = t.at[i, "date"]
    last = x.iloc[-1]
    assert len(x) == C.N_CTX and ts.date() == d
    if rnd == "morning":
        assert last["date"] < d and last["half"] == "pm"
        assert np.isclose(last["close"], t.at[i, "C_prev"] - t.at[i, "D"])  # XD-adjusted anchor
    else:
        assert (last["date"], last["half"]) == (d, "am") and np.isclose(last["close"], t.at[i, "P"])


# 3 · a constant series forecasts that constant (checks the API's units)
@pytest.mark.parametrize("k", ["C01", "C02", "C03"])
def test_constant_series(k):
    ctx = [np.full(n, 0.001) for n in (512, 300)]
    assert np.allclose(C.SERIES[k](ctx), 0.001, atol=1e-4), k


# ---------------------------------------------------------------- T04 group E (tickets/T04 §4.1, §4.2, §8)

from src.task3.versions9_1 import images as IM  # noqa: E402
from src.task3.versions9_1 import models_cnn as E  # noqa: E402


# 1 · one known bar lands on the right pixels: open left, high-low centre, close right, volume bottom, MA centre
def test_draw_known_bar():
    nan = np.nan
    img = IM.draw(np.array([10.0, 11.0]), np.array([12.0, 12.0]), np.array([8.0, 9.0]), np.array([11.0, 10.0]),
                  np.array([50.0, 100.0]), np.array([nan, 10.0]))
    assert img.shape == (64, 6) and set(np.unique(img)) <= {0, 255}
    row = lambda p: int(np.rint((12 - p) / 4 * 50))  # noqa: E731   high 12, low 8 -> rows 0..50
    assert img[row(10), 0] == 255 and img[:row(10), 0].sum() == 0               # open = one pixel, left column
    assert (img[row(12):row(8) + 1, 1] == 255).all() and img[row(8) + 1:52, 1].sum() == 0   # high-low line
    assert img[row(11), 2] == 255 and img[:51, 2].sum() == 255                  # close = one pixel, right column
    assert (img[58:, 1] == 255).all() and img[57, 1] == 0                       # volume 50/100 -> 6 of 12 rows
    assert (img[52:, 4] == 255).all() and img[51].sum() == 0                    # full volume bar; gap row empty
    assert img[row(10), 4] == 255                                               # the MA point, centre column


# 2 · day d's chart never sees day d (morning) or bars after 12:30 (afternoon)
def test_images_point_in_time(raw):
    t = I.table("morning")
    day, G = I.daily_ohlc(raw), I.xd_log_factor(t, "KBANK")
    d = dt.date(2022, 6, 1)
    a = IM.daily_image(day, G, d)
    day2 = day.copy()
    day2.loc[day2["date"] >= d, ["open", "high", "low", "close", "volume"]] *= 3
    assert a.shape == (64, 60) and np.array_equal(a, IM.daily_image(day2, G, d))
    m1 = raw["m1"]
    on = m1["trade_date"] == d
    late = on & (m1["bar_end"].dt.tz_convert(F.BKK).dt.time > dt.time(12, 30))
    m2 = m1.copy()
    m2.loc[late, ["open", "high", "low", "close", "volume"]] *= 3
    b = [IM.intraday_image(F.morning_bars(x)[F.morning_bars(x)["trade_date"] == d]) for x in (m1, m2)]
    assert late.any() and b[0].shape == (64, 90) and np.array_equal(*b)


# 3 · 5-minute bars: 09:56-10:00 join the first bar, 12:30 is the last
def test_five_minute_bins():
    ts = pd.to_datetime(["2022-06-01 09:56", "2022-06-01 10:00", "2022-06-01 10:05", "2022-06-01 10:06",
                         "2022-06-01 12:30"]).tz_localize(F.BKK)
    am = pd.DataFrame({"bar_end": ts, "open": [1, 2, 3, 4, 5.0], "high": [1, 2, 3, 4, 5.0], "low": [1, 2, 3, 4, 5.0],
                       "close": [1, 2, 3, 4, 5.0], "volume": [1, 1, 1, 1, 1.0]})
    x = IM.five_minute(am)
    assert list(x.index) == [0, 1, 29] and x.loc[0, "open"] == 1 and x.loc[0, "close"] == 3 and x.loc[0, "volume"] == 3


# 4 · JKX flat size is 46,080 for a 64 x 60 image (T04 §4.2)
def test_jkx_flatten():
    net = E.JKXNet(1, 60)
    assert net.out == 46080 and net(torch.zeros(2, 1, 64, 60)).shape == (2, 46080)
    assert E.JKXNet(1, 90)(torch.zeros(1, 1, 64, 90)).shape[1] == 256 * 3 * 90


# 5 · spectrogram: 17 bins x 16 frames; the signed channel follows the direction, the power channel does not
def test_spectrogram():
    rng = np.random.default_rng(340)
    S = np.zeros((2, 155, 2), np.float32)
    S[0, :, 0] = rng.standard_normal(155) * 1e-3
    S[1, :, 0] = -S[0, :, 0]
    sp = IM.spectrogram(S)
    assert sp.shape == (2, 2, 17, 16)
    assert np.allclose(sp[0, 0], sp[1, 0]) and np.allclose(sp[0, 1], -sp[1, 1])
    assert np.isclose(sp[0, 1, 0, 3], S[0, 24:56, 0].sum())


# 6 · every E encoder keeps >= 5 time steps or a causal last step, and its output moves with the latest step
@pytest.mark.parametrize("k", ["E01", "E02", "E03", "E04", "E05"])
@pytest.mark.parametrize("n,c", [(20, 6), (155, 2)])
def test_e_encoder_sees_last_step(k, n, c):
    torch.manual_seed(340)
    enc = getattr(E, k)(c, n).eval()
    w = torch.randn(4, n, c)
    with torch.no_grad():
        h = enc(w)
        w2 = w.clone()
        w2[:, -1] += 1.0
        assert h.shape == (4, enc.out) and not torch.allclose(h, enc(w2)), k
