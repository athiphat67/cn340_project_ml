"""Independent oracle for FEATURES.md §11 — regenerates every published number.

No project data is read: synthetic inputs only. Nothing here imports the v4
pipeline, so it stays usable as the expected-value source for §12 tests
(PROTOCOL.md §10.2 forbids generating expected values with the implementation
under test). Run: python3 research/worked_examples.py
"""
import numpy as np

RTOL = ATOL = 1e-12
ok = lambda got, want, name: (
    np.testing.assert_allclose(got, want, rtol=RTOL, atol=ATOL, err_msg=name),
    print(f"{name:24s} {got!r}"),
)

# --- 11.1 returns and range -------------------------------------------------
ok(np.log((100.0 + 0.50) / 99.0), 0.015037877364540502, "f0_ret_prev_open")
ok(np.log(101.0 / 100.0), 0.009950330853168092, "f0_ret_30m")
ok((102.0 - 98.0) / 101.0, 0.039603960396039604, "f0_range_intraday")
ok(np.log((99.0 + 1.0) / 100.0), 0.0, "total_return_zero")

# --- 11.2 four volatility quantities that must not alias ---------------------
r = np.array([0.01, -0.01])
ok((r ** 2).sum(), 2e-4, "RV")
ok(np.sqrt((r ** 2).sum()), 0.01414213562373095, "RVol")
ok(np.sqrt((r ** 2).mean()), 0.01, "RMS")
ok(r.std(ddof=1), 0.01414213562373095, "sample_sd_ddof1")

# --- 11.3 OLS on trading minutes, minute 3 missing ---------------------------
def ols(x, y):
    b = ((x - x.mean()) * (y - y.mean())).sum() / ((x - x.mean()) ** 2).sum()
    a = y.mean() - b * x.mean()
    r2 = 1 - ((y - a - b * x) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return b, a, r2

x = np.array([0.0, 1, 2, 4, 5])
y = 2.0 + 0.01 * x
b, a, r2 = ols(x, y)
ok(b, 0.01, "slope_per_tmin"); ok(r2, 1.0, "trend_r2")
b_rows, _, _ = ols(np.arange(5.0), y)
ok(b_rows, 0.012999999999999989, "slope_row_index_WRONG")
assert not np.isclose(b, b_rows), "row-index slope must differ from timestamp slope"

# --- 11.4 location and z-score ----------------------------------------------
ok((98.0 - 98.0) / (102.0 - 98.0), 0.0, "loc_at_low")
ok((102.0 - 98.0) / (102.0 - 98.0), 1.0, "loc_at_high")
c = np.array([100.0, 101.0, 102.0, 101.0, 100.5])
ok((102.0 - c.mean()) / c.std(ddof=1), 1.4832396974191249, "z_ddof1")
ok((102.0 - c.mean()) / c.std(ddof=0), 1.6583123951776912, "z_ddof0_WRONG")

# --- 11.5 Parkinson ----------------------------------------------------------
var_p = (np.full(5, 0.02) ** 2).sum() / (4 * np.log(2) * 5)
ok(var_p, 0.00014426950408889634, "parkinson_var")
ok(np.sqrt(var_p), 0.012011224087864498, "parkinson_sd")

# --- 11.6 peer beta / correlation / hedged ----------------------------------
xp, yp = np.array([-1.0, 0, 1]), np.array([-1.0, 1, 3])
beta, alpha, _ = ols(xp, yp)
rho = ((xp - xp.mean()) * (yp - yp.mean())).sum() / np.sqrt(
    ((xp - xp.mean()) ** 2).sum() * ((yp - yp.mean()) ** 2).sum())
ok(beta, 2.0, "beta"); ok(alpha, 1.0, "alpha"); ok(rho, 1.0, "corr")
ok(yp[2] - alpha - beta * xp[2], 0.0, "ols_residual")
ok(yp[2] - beta * xp[2], 1.0, "beta_hedged_move")   # FR-07: not the residual
pj = np.array([0.004, -0.002])
ok(pj.std(ddof=1), abs(pj[0] - pj[1]) / np.sqrt(2), "peer_disp_2peers")

# --- 11.7 db2 ---------------------------------------------------------------
s3 = np.sqrt(3)
H = np.array([1 - s3, 3 - s3, 3 + s3, 1 + s3]) / (4 * np.sqrt(2))
G = np.array([(-1) ** (l + 1) * H[3 - l] for l in range(4)])
ok(H.sum(), np.sqrt(2), "sum_h"); ok(G.sum(), 0.0, "sum_g")
ok((H ** 2).sum(), 1.0, "sum_h2"); ok((G ** 2).sum(), 1.0, "sum_g2")
ok((H * G).sum(), 0.0, "sum_hg")

def dwt(x, pad=3):
    """One db2 level, mode='symmetric' (half-sample reflection). W2/W4 phase."""
    e = np.concatenate([x[:pad][::-1], x, x[-pad:][::-1]])
    n = (len(x) + 3) // 2
    A = np.array([sum(H[l] * e[pad + 2 * k + 1 - l] for l in range(4)) for k in range(n)])
    D = np.array([sum(G[l] * e[pad + 2 * k + 1 - l] for l in range(4)) for k in range(n)])
    return A, D

_, d_lin = dwt(0.5 + 0.001 * np.arange(16.0))     # 2 vanishing moments
ok(d_lin[1:-1], np.zeros(7), "d1_interior_linear_input")
assert abs(d_lin[0]) > 1e-6 and abs(d_lin[-1]) > 1e-6, "edge artifacts expected [W4]"

x16 = np.tile(np.array([3.0, 7, 1, 1, -2, 5, 4, 6]), 2)
a1, d1 = dwt(x16); a2, d2 = dwt(a1)
assert (len(d1), len(d2), len(a2)) == (9, 6, 6)
T = (a2 ** 2).sum() + (d2 ** 2).sum() + (d1 ** 2).sum()
k = np.arange(len(a2), dtype=float)
ok(a2[-1], 10.982050807568873, "f3_wav_a2_last")
ok(ols(k, a2)[0], 0.07782058738203322, "f3_wav_a2_slope")
ok((d1 ** 2).sum() / T, 0.12705013554028544, "f3_wav_re_d1")
ok((d2 ** 2).sum() / T, 0.07806966999204687, "f3_wav_re_d2")
ok(d1.std(ddof=1), 1.8797329197725505, "f3_wav_d1_std")
ok(T, 471.55320323027524, "T")
assert not np.isclose(T, (x16 ** 2).sum()), "symmetric mode is not energy preserving [W4]"
a1c, d1c = dwt(3.0 * x16); a2c, d2c = dwt(a1c)
Tc = (a2c ** 2).sum() + (d2c ** 2).sum() + (d1c ** 2).sum()
ok((d1c ** 2).sum() / Tc, 0.12705013554028544, "re_d1_scale_invariant")

# --- 3.1 trading-minute clock ------------------------------------------------
# synthetic schedule: morning 10:01-12:30, afternoon 14:31-16:30, cutoff 15:59
M = [(10, m) for m in range(1, 60)] + [(11, m) for m in range(60)] + [(12, m) for m in range(31)]
A = [(14, m) for m in range(31, 60)] + [(15, m) for m in range(60)]
Mt = [u for u in M + A if u <= (15, 59)]
assert len(Mt) == 239
m_theta = len(Mt) - 1                                    # theta = 15:59

def at(k):
    j = m_theta - k
    if j < 0:
        raise IndexError("WINDOW_UNDERFLOW")             # FR-03: never wrap
    return Mt[j]

for k, want in [(1, (15, 58)), (10, (15, 49)), (30, (15, 29)), (60, (14, 59)),
                (88, (14, 31)), (89, (12, 30)), (120, (11, 59))]:
    assert at(k) == want, (k, at(k))
try:
    at(239); raise AssertionError("k=239 must raise WINDOW_UNDERFLOW")
except IndexError:
    pass
print(f"{'at(k) table':24s} ok (incl. k=89,120 crossing the lunch break)")

# 10-tm grid per session segment, never crossing the break (FR-04/FR-05)
grid = lambda seg: [seg[len(seg) - 1 - 10 * j] for j in range((len(seg) - 1) // 10 + 1)][::-1]
aft = grid([u for u in A if u <= (15, 59)]); mor = grid(M)
assert aft[-1] == (15, 59) and aft[0] == (14, 39) and len(aft) - 1 == 8
assert mor[-1] == (12, 30) and len(mor) - 1 == 14
print(f"{'G10 returns':24s} morning 14 + afternoon 8 = 22, none spanning the break")
print("\nall worked examples reproduced")
