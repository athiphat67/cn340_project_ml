"""Task 3 v8 metrics and statistics (PROTOCOL §5-6, K11, K12).

Price forecasts are `C_hat = C_t * exp(lam * y_hat) - D_next`; errors are in baht. Skill is `1 - MSE_M / MSE_B`
per stock, pooled across stocks after dividing each stock's MSE by its mean price squared so both weigh alike.
Clark-West (nested models, B0+XD inside every model) and Diebold-Mariano use a Newey-West variance with lag 5;
skill CIs come from a moving-block bootstrap (blocks of 5 days, 10,000 draws, seed 340) that resamples the same
days for both stocks.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import norm

# SET tick bands (price upper bound, tick); a price on a band's upper edge takes the next band's tick.
TICKS = ((2, 0.01), (5, 0.02), (10, 0.05), (25, 0.10), (100, 0.25), (200, 0.50), (400, 1.00), (np.inf, 2.00))
HAC_LAG = 5
BOOT_BLOCK, BOOT_DRAWS, BOOT_SEED = 5, 10_000, 340


def tick_size(price: np.ndarray) -> np.ndarray:
    """SET tick of each price (same bands as versions3 `TICK_BANDS`)."""
    uppers = np.array([u for u, _ in TICKS])
    price = np.asarray(price, dtype=float)
    ticks = np.array([t for _, t in TICKS])[np.minimum(np.searchsorted(uppers, price, side="right"), len(TICKS) - 1)]
    return np.where(np.isnan(price), np.nan, ticks)


def price_forecast(c: np.ndarray, d_next: np.ndarray, y_hat: np.ndarray, lam: float | np.ndarray = 1.0) -> np.ndarray:
    return c * np.exp(lam * y_hat) - d_next


def rmse(e: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(e))))


def skill(e_m: np.ndarray, e_b: np.ndarray) -> float:
    return float(1 - np.mean(np.square(e_m)) / np.mean(np.square(e_b)))


def pooled_skill(e_m: dict[str, np.ndarray], e_b: dict[str, np.ndarray], cbar: dict[str, float]) -> float:
    """1 - sum_s MSE_M/Cbar^2 / sum_s MSE_B/Cbar^2 (PROTOCOL §5)."""
    num = sum(np.mean(np.square(e_m[s])) / cbar[s] ** 2 for s in e_m)
    den = sum(np.mean(np.square(e_b[s])) / cbar[s] ** 2 for s in e_b)
    return float(1 - num / den)


def qlike(v: np.ndarray, v_hat: np.ndarray) -> np.ndarray:
    """Per-row QLIKE loss `v/vhat - log(v/vhat) - 1`; zero when the forecast is exact."""
    r = np.asarray(v, dtype=float) / np.asarray(v_hat, dtype=float)
    return r - np.log(r) - 1


def mincer_zarnowitz(y: np.ndarray, y_hat: np.ndarray) -> dict:
    """y = a + b * y_hat. A good forecast has b near 1; b near 0 means the forecast carries nothing."""
    x = np.column_stack([np.ones(len(y_hat)), y_hat])
    a, b = np.linalg.lstsq(x, y, rcond=None)[0]
    return {"intercept": float(a), "slope": float(b), "sd_ratio": float(np.std(y_hat) / np.std(y))}


def direction_hit(c: np.ndarray, c_next: np.ndarray, c_hat: np.ndarray) -> float:
    """Share of days with the right sign of C_next - C_t, only on days where the price moved."""
    moved = c_next != c
    return float(np.mean(np.sign(c_hat[moved] - c[moved]) == np.sign(c_next[moved] - c[moved])))


def tick_share(c_hat: np.ndarray, c_ref: np.ndarray, price: np.ndarray) -> float:
    """Share of days where the forecast differs from the reference (B0+XD) by at least half a tick."""
    return float(np.mean(np.abs(c_hat - c_ref) >= tick_size(price) / 2))


def newey_west_var_of_mean(x: np.ndarray, lag: int = HAC_LAG) -> float:
    """Variance of the sample mean of x with Bartlett weights."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    xc = x - x.mean()
    s = xc @ xc / n
    for k in range(1, min(lag, n - 1) + 1):
        s += 2 * (1 - k / (lag + 1)) * (xc[k:] @ xc[:-k]) / n
    return float(s / n)


def clark_west(e_b: np.ndarray, e_m: np.ndarray, c_hat_b: np.ndarray, c_hat_m: np.ndarray) -> dict:
    """One-sided Clark-West test that model M (nesting B) beats B: f = e_b^2 - (e_m^2 - (c_hat_b - c_hat_m)^2)."""
    f = np.square(e_b) - (np.square(e_m) - np.square(c_hat_b - c_hat_m))
    t = f.mean() / np.sqrt(newey_west_var_of_mean(f))
    return {"stat": float(t), "p": float(1 - norm.cdf(t))}


def diebold_mariano(loss_a: np.ndarray, loss_b: np.ndarray) -> dict:
    """Two-sided DM on d = loss_a - loss_b; a negative stat means A has the smaller loss."""
    d = np.asarray(loss_a, dtype=float) - np.asarray(loss_b, dtype=float)
    t = d.mean() / np.sqrt(newey_west_var_of_mean(d))
    return {"stat": float(t), "p": float(2 * (1 - norm.cdf(abs(t))))}


def bootstrap_skill_ci(e_m: np.ndarray, e_b: np.ndarray, cbar: np.ndarray, draws: int = BOOT_DRAWS, block: int = BOOT_BLOCK,
                       seed: int = BOOT_SEED) -> tuple[float, float]:
    """95% CI of the pooled skill. e_m, e_b: (days, stocks) baht errors, NaN where a stock has no forecast that day.
    Whole days are resampled so both stocks move together; blocks of consecutive days keep serial dependence."""
    n = len(e_m)
    rng = np.random.default_rng(seed)
    n_blocks = -(-n // block)
    starts = rng.integers(0, n - block + 1, size=(draws, n_blocks))
    w = 1 / cbar ** 2
    have = ~np.isnan(e_m)
    sq_m, sq_b = np.nan_to_num(np.square(e_m)), np.nan_to_num(np.square(e_b))
    sk = np.empty(draws)
    for lo in range(0, draws, 500):   # chunks keep the (draws, days, stocks) gather small
        idx = (starts[lo:lo + 500, :, None] + np.arange(block)).reshape(-1, n_blocks * block)[:, :n]
        cnt = have[idx].sum(axis=1)   # per-stock days in each resample
        mse_m, mse_b = sq_m[idx].sum(axis=1) / cnt, sq_b[idx].sum(axis=1) / cnt
        sk[lo:lo + 500] = 1 - (mse_m * w).sum(axis=1) / (mse_b * w).sum(axis=1)
    return float(np.quantile(sk, 0.025)), float(np.quantile(sk, 0.975))
