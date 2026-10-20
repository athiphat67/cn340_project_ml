"""Task 3 v8 walk-forward engine and the linear models of R0: N0-OLS, log-HAR, GARCH(1,1) (PROTOCOL §3-4, K09, K20).

Every forecast for origin t comes from a model fitted on rows whose label day is at least `PURGE` sessions before t,
and every constant (mean, SD, coefficients, smearing factor, GARCH parameters, lambda) is computed from that
training window only (T4). Linear models refit daily; `every="Q"` refits at the start of each quarter instead.

Rows: a stock-day is usable for the price target when `ok_y` and for the variance target when `ok_v` (needs t+1
continuous trading and v > 0). The training and scored rows of a model are the same flag.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.signal import lfilter

from src.task3.versions8.pipeline import features, load, splits

FEATS = [c for c in features.N0 if not c.startswith("lrv_")] + ["lrv_d", "lrv_w", "lrv_m"]
LAMBDAS = (0.0, 0.25, 0.5, 0.75, 1.0)   # K20
MIN_LAMBDA_ROWS = 60                    # fewer out-of-sample rows than this: no evidence for any shrinkage level, lambda = 0
MIN_TRAIN_ROWS = 250                    # about a year of the two stocks; no forecast before this
GARCH_SCALE = 100.0                     # fit on percent returns so omega is O(1)


@dataclass
class Panel:
    rows: pd.DataFrame            # one row per stock-day: FEATS, C, D_next, C_next, y, v, label_date, segment, ok_y, ok_v
    calendar: np.ndarray          # sorted trading days, datetime64[ns]
    returns: dict[str, pd.Series] # close-to-close return (dividend added back) per stock, every usable day


def load_panel(delta: int, store_dir: Path | None = None) -> Panel:
    """Rows of the two stocks at bar interval `delta` from the M1 feature store."""
    d = Path(store_dir) if store_dir else load.ROOT / load.cfg()["store"]
    last = pd.Timestamp(load.cfg()["last_origin"])
    frames, days, rets = [], set(), {}
    for s in load.cfg()["symbols"]:
        lab = pd.read_parquet(d / f"labels_{s}.parquet")
        f = pd.read_parquet(d / f"features_A_{s}.parquet")
        lab.index, f.index = pd.to_datetime(lab.index), pd.to_datetime(f.index)
        days |= set(lab.index)
        rets[s] = f["r_cc"].dropna()
        x = f[[c for c in FEATS if not c.startswith("lrv_")] + [f"lrv_{k}_{delta}" for k in "dwm"]]
        x = x.rename(columns={f"lrv_{k}_{delta}": f"lrv_{k}" for k in "dwm"})
        df = x.join(lab[["C", "D_next", "C_next", "y", "next_date", "segment", "y_ok", "v_ok", f"v_{delta}"]])
        df = df.rename(columns={f"v_{delta}": "v", "next_date": "label_date"})
        df["label_date"] = pd.to_datetime(df["label_date"])
        df["stock"] = s
        df["date"] = df.index
        frames.append(df)
    p = pd.concat(frames, ignore_index=True)
    p["ok_y"] = p["y_ok"].astype(bool) & p[FEATS].notna().all(axis=1) & (p["date"] <= last)
    p["ok_v"] = p["ok_y"] & p["v_ok"].astype(bool) & (p["v"] > 0)
    return Panel(p.sort_values(["date", "stock"]).reset_index(drop=True), np.array(sorted(days), dtype="datetime64[ns]"), rets)


def cut_date(calendar: np.ndarray, d, purge: int = splits.PURGE) -> np.datetime64:
    """Last label day allowed in the training window of origin d."""
    i = int(np.searchsorted(calendar, np.datetime64(d)))
    if i >= len(calendar) or calendar[i] != np.datetime64(d):
        raise ValueError(f"{d} is not a trading day of the calendar")
    if i < purge:
        raise ValueError(f"{d} is fewer than {purge} sessions after the calendar start")
    return calendar[i - purge]


def _refit_due(d: pd.Timestamp, last: pd.Timestamp | None, every: str) -> bool:
    return last is None or every == "D" or (d.year, d.quarter) != (last.year, last.quarter)


def walk_forward(rows: pd.DataFrame, calendar: np.ndarray, dates, fit, predict, ok: str, every: str = "D",
                 purge: int = splits.PURGE) -> tuple[pd.DataFrame, dict]:
    """Forecast every `ok` row on `dates`. Returns (stock, date, pred) and the fitted model by fit date (T4 reads these)."""
    use = rows[rows[ok]]
    label = use["label_date"].to_numpy()
    by_date = {d: g for d, g in use.groupby("date")}
    out, models, model, last = [], {}, None, None
    for d in dates:
        g = by_date.get(d)
        if g is None:
            continue
        if _refit_due(d, last, every):
            train = use[label <= cut_date(calendar, d, purge)]
            if len(train) < MIN_TRAIN_ROWS:
                continue
            model, last = fit(train), d
            models[d] = model
        if model is not None:
            out.append(pd.DataFrame({"stock": g["stock"].to_numpy(), "date": g["date"].to_numpy(), "pred": predict(model, g)}))
    return (pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["stock", "date", "pred"])), models


# ---------------------------------------------------------------- N0-OLS (pooled, one intercept per stock)

@dataclass
class OlsModel:
    mu: pd.Series
    sd: pd.Series
    beta: np.ndarray
    stocks: list[str]
    feats: list[str]


def _design(df: pd.DataFrame, mu: pd.Series, sd: pd.Series, stocks: list[str]) -> np.ndarray:
    z = ((df[list(mu.index)] - mu) / sd).to_numpy()
    dummies = np.column_stack([(df["stock"] == s).to_numpy(float) for s in stocks])
    return np.hstack([z, dummies])


def fit_ols(train: pd.DataFrame, feats: list[str] = FEATS) -> OlsModel:
    """`feats` defaults to N0; a round adds its columns (v8.3: FEATS + ['fut_post'])."""
    stocks = list(load.cfg()["symbols"])
    mu, sd = train[feats].mean(), train[feats].std(ddof=0).replace(0, 1.0)
    beta = np.linalg.lstsq(_design(train, mu, sd, stocks), train["y"].to_numpy(), rcond=None)[0]
    return OlsModel(mu, sd, beta, stocks, list(feats))


def predict_ols(m: OlsModel, g: pd.DataFrame) -> np.ndarray:
    return _design(g, m.mu, m.sd, m.stocks) @ m.beta


def choose_lambda(oos: pd.DataFrame, cut: np.datetime64) -> float:
    """K20: the shrinkage level with the smallest squared error on out-of-sample forecasts whose label is already
    known at the purge cut. Without enough such rows the answer is 0 (forecast B0+XD)."""
    r = oos[oos["label_date"] <= cut]
    if len(r) < MIN_LAMBDA_ROWS:
        return 0.0
    mse = [float(np.mean((r["y"] - lam * r["pred"]) ** 2)) for lam in LAMBDAS]
    return LAMBDAS[int(np.argmin(mse))]


def n0_ols(panel: Panel, eval_from: pd.Timestamp, every: str = "D", feats: list[str] = FEATS,
           ok: str = "ok_y") -> tuple[pd.DataFrame, dict, dict]:
    """Walk-forward N0-OLS from the first date with enough training rows; the out-of-sample forecasts before
    `eval_from` exist only to choose lambda. Returns scored rows (with `pred`, `lam`, `y_hat`), models, lambda by date.
    A round passes its own `feats` and the row flag `ok` that says those columns exist."""
    rows = panel.rows
    dates = sorted(rows.loc[rows[ok], "date"].unique())
    oos, models = walk_forward(rows, panel.calendar, dates, lambda t: fit_ols(t, feats), predict_ols, ok, every)
    oos = oos.merge(rows[["stock", "date", "y", "label_date", "C", "D_next", "C_next", "segment"]], on=["stock", "date"])
    lam_by_date = {d: choose_lambda(oos, cut_date(panel.calendar, d)) for d in sorted(oos["date"].unique()) if d >= eval_from}
    scored = oos[oos["date"] >= eval_from].copy()
    scored["lam"] = scored["date"].map(lam_by_date)
    scored["y_hat"] = scored["lam"] * scored["pred"]
    return scored, models, lam_by_date


# ---------------------------------------------------------------- log-HAR (per stock, Duan smearing)

@dataclass
class HarModel:
    coef: dict[str, tuple[np.ndarray, float]]   # stock -> (beta, smearing factor)


def _har_x(g: pd.DataFrame) -> np.ndarray:
    return np.column_stack([np.ones(len(g)), g["lrv_d"], g["lrv_w"], g["lrv_m"]])


def fit_har(train: pd.DataFrame) -> HarModel:
    coef = {}
    for s, g in train.groupby("stock"):
        x, y = _har_x(g), np.log(g["v"].to_numpy())
        beta = np.linalg.lstsq(x, y, rcond=None)[0]
        coef[s] = (beta, float(np.mean(np.exp(y - x @ beta))))
    return HarModel(coef)


def predict_har(m: HarModel, g: pd.DataFrame) -> np.ndarray:
    """Variance forecast: exp(log-linear prediction) times the training-window smearing factor."""
    out = np.empty(len(g))
    for s in g["stock"].unique():
        sel = (g["stock"] == s).to_numpy()
        beta, smear = m.coef[s]
        out[sel] = smear * np.exp(_har_x(g[sel]) @ beta)
    return out


def log_har(panel: Panel, dates, every: str = "D") -> tuple[pd.DataFrame, dict]:
    return walk_forward(panel.rows, panel.calendar, dates, fit_har, predict_har, "ok_v", every)


# ---------------------------------------------------------------- GARCH(1,1) by Gaussian MLE (scipy)

def _garch_h(r: np.ndarray, omega: float, alpha: float, beta: float, h0: float) -> np.ndarray:
    """Conditional variances h_t = omega + alpha r_{t-1}^2 + beta h_{t-1}, h_0 = h0, as a linear filter."""
    x = np.empty(len(r))
    x[0] = h0
    x[1:] = omega + alpha * r[:-1] ** 2
    return lfilter([1.0], [1.0, -beta], x)


def _garch_nll(theta: np.ndarray, r: np.ndarray, h0: float) -> float:
    omega, alpha, beta = theta
    if alpha + beta >= 0.9999:
        return 1e10
    h = np.maximum(_garch_h(r, omega, alpha, beta, h0), 1e-12)
    return float(0.5 * np.sum(np.log(h) + r ** 2 / h))


def fit_garch(r: np.ndarray, x0: np.ndarray | None = None) -> np.ndarray:
    """(omega, alpha, beta) on percent returns `r`. Starts from the default point and, when given, from `x0` (the
    previous day's fit, which saves iterations) and keeps whichever reaches the lower likelihood: a warm start alone
    can stay on the near-integrated ridge that a 2020-sized spike creates and never leave it (R0 run -a, KBANK)."""
    h0 = float(np.var(r))
    starts = [np.array([0.05 * h0, 0.05, 0.90])] + ([x0] if x0 is not None else [])
    fits = [minimize(_garch_nll, st, args=(r, h0), method="L-BFGS-B", bounds=[(1e-8, None), (1e-6, 0.6), (1e-6, 0.9995)]) for st in starts]
    return min(fits, key=lambda f: f.fun).x


def garch_forecasts(panel: Panel) -> pd.DataFrame:
    """Daily-refit GARCH(1,1) per stock: parameters from returns dated up to the purge cut of the origin, variance
    filtered through the origin's own return, forecast for the next day in squared-return units. Scored rows are
    the `ok_v` rows of the panel (same rows as log-HAR at that interval)."""
    rows = panel.rows[panel.rows["ok_v"]]
    out = []
    for s, g in rows.groupby("stock"):
        r_all = panel.returns[s]
        idx, vals = r_all.index.to_numpy(), r_all.to_numpy() * GARCH_SCALE
        theta, h_pred = None, []
        for d in g["date"]:
            cut = cut_date(panel.calendar, d)
            n_fit = int(np.searchsorted(idx, cut, side="right"))
            n_all = int(np.searchsorted(idx, np.datetime64(d), side="right"))
            if n_fit < MIN_TRAIN_ROWS // 2:
                h_pred.append(np.nan)
                continue
            fit_r = vals[:n_fit]
            theta = fit_garch(fit_r, theta)
            h = _garch_h(vals[:n_all], *theta, float(np.var(fit_r)))
            h_pred.append((theta[0] + theta[1] * vals[n_all - 1] ** 2 + theta[2] * h[-1]) / GARCH_SCALE ** 2)
        out.append(pd.DataFrame({"stock": s, "date": g["date"].to_numpy(), "pred": h_pred}))
    return pd.concat(out, ignore_index=True).dropna()
