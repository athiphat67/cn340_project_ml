"""Task 3 v8.2a stage 1: a small CNN that corrects log-HAR's log-variance forecast (K14, card v8.2a, DATA_SPEC §5).

    log vhat = h_HAR + g(x),   loss = v * exp(-log vhat) + log vhat   (QLIKE up to constants)

`h_HAR` is the daily-refit log-HAR forecast at Δ = 30 (the R0 comparator, so every row's value saw only the past),
`v` the Δ = 30 variance label. g's last layer starts at zero, so an untrained g is exactly log-HAR.

Input of day t (never anything after cutoff A): intraday bar returns on a fixed clock grid, morning 10:00-12:30 and
afternoon 14:30-16:30. From 2024-03-25 the afternoon opens at 14:00; those first 30 minutes are left out so every day has
the same grid (the 14:30 bar still returns from the 14:25 close). A grid slot with no bar has return 0.
- spectrogram: STFT of the day's (or the last 5 days') return series, Hann window W, hop W/4, log(power + 1e-10);
  frequency rows are channels.
- raw control: the Δ = 5 series itself, channels r, |r|, volume share of the bar.
Every normalising constant comes from the training rows of the fit (L03); early stopping uses the last 20% of the
training window by time with a 5-session gap (PROTOCOL §4, L06).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from src.task3.versions8.pipeline import linear, load

TARGET_DELTA = 30                      # R0 choice; h_HAR and v are at this interval
GRID = ((600, 750), (870, 990))        # minutes of day [start, end) of the two half-day grids
EPS = 1e-10
MAX_EPOCHS, PATIENCE, BATCH, CLIP = 200, 20, 64, 1.0
VAL_SHARE, VAL_GAP = 0.2, 5
MIN_NORM_ROWS = 50                     # v8.2c: fewer fit rows of a stock than this -> pooled normalising constants
MAX_LEN = 5                            # longest input (days); rows need this many days so every config scores the same rows
# v8.2b image variants (card, declared before the run)
OHLC_DAYS, OHLC_PRICE_ROWS, OHLC_VOL_ROWS = 20, 51, 12   # JKX 20-day chart 64 x 60: price, 1 blank row, volume; no moving average
SCALO_SCALES = np.geomspace(2, 128, 32)                   # Morlet scales; power averaged over windows of `window` bars, hop window/4


@dataclass(frozen=True)
class Config:
    kind: str = "spec"                 # "spec", "raw"; v8.2b: "phase", "ohlc", "scalo"
    delta: int = 5
    window: int = 8
    days: int = 1
    depth: int = 2
    width: int = 16
    pool: int = 1
    lr: float = 1e-3
    wd: float = 0.0
    dropout: float = 0.0

    def name(self) -> str:
        if self.kind == "raw":
            return f"raw_d{self.depth}w{self.width}_lr{self.lr:g}_wd{self.wd:g}_do{self.dropout:g}"
        if self.kind == "ohlc":
            return f"ohlc_{OHLC_DAYS}d_lr{self.lr:g}_wd{self.wd:g}_do{self.dropout:g}"
        if self.kind in ("phase", "scalo"):
            return f"{self.kind}_D{self.delta}W{self.window}L{self.days}_d{self.depth}w{self.width}p{self.pool}_lr{self.lr:g}_wd{self.wd:g}_do{self.dropout:g}"
        return f"spec_D{self.delta}W{self.window}L{self.days}_d{self.depth}w{self.width}p{self.pool}_lr{self.lr:g}_wd{self.wd:g}_do{self.dropout:g}"


# ---------------------------------------------------------------- inputs

def slots(delta: int) -> np.ndarray:
    return np.concatenate([np.arange(a, b, delta) for a, b in GRID])


def day_series(symbol: str, delta: int, store_dir: Path | None = None) -> tuple[pd.DatetimeIndex, np.ndarray, np.ndarray]:
    """Per trading day with any bar: returns and volume shares on the fixed grid, shape (days, slots)."""
    b = pd.read_parquet((store_dir or load.ROOT / load.cfg()["store"]) / f"bars_{symbol}_{delta}m.parquet")
    s = slots(delta)
    b = b[b["bucket"].isin(s)]
    ret = b.pivot_table(index="trade_date", columns="bucket", values="ret", aggfunc="first").reindex(columns=s).fillna(0.0)
    vol = b.pivot_table(index="trade_date", columns="bucket", values="volume", aggfunc="first").reindex(columns=s).fillna(0.0)
    share = vol.to_numpy() / np.maximum(vol.to_numpy().sum(axis=1, keepdims=True), 1.0)
    return pd.to_datetime(ret.index), ret.to_numpy(), share


def spectrogram(series: np.ndarray, window: int) -> np.ndarray:
    """(n, T) -> (n, window//2 + 1, frames): log power of a Hann-windowed STFT with hop window/4."""
    hop = max(1, window // 4)
    frames = np.lib.stride_tricks.sliding_window_view(series, window, axis=1)[:, ::hop]   # (n, frames, window)
    power = np.abs(np.fft.rfft(frames * np.hanning(window), axis=2)) ** 2
    return np.log(power + EPS).transpose(0, 2, 1).astype(np.float32)


def phase_spectrogram(series: np.ndarray, window: int) -> np.ndarray:
    """v8.2b ①: log power plus cos and sin of the STFT phase, frequency rows as channels: (n, 3F, frames)."""
    hop = max(1, window // 4)
    frames = np.lib.stride_tricks.sliding_window_view(series, window, axis=1)[:, ::hop]
    z = np.fft.rfft(frames * np.hanning(window), axis=2)
    ang = np.angle(z)
    out = np.concatenate([np.log(np.abs(z) ** 2 + EPS), np.cos(ang), np.sin(ang)], axis=2)
    return out.transpose(0, 2, 1).astype(np.float32)


def scalogram(series: np.ndarray, window: int) -> np.ndarray:
    """v8.2b ③: Morlet CWT log power, averaged over the same time windows as the STFT: (n, scales, frames)."""
    import pywt
    hop = max(1, window // 4)
    out = []
    for x in series:
        coef, _ = pywt.cwt(x, SCALO_SCALES, "morl")
        power = np.lib.stride_tricks.sliding_window_view(np.abs(coef) ** 2, window, axis=1)[:, ::hop].mean(axis=2)
        out.append(np.log(power + EPS))
    return np.stack(out).astype(np.float32)


def ohlc_images(symbol: str) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """v8.2b ②: 20-day black-and-white chart of day t-19..t, 3 pixels per day (open tick, high-low bar, close tick),
    price scaled to the window's low..high, volume bars scaled to the window's largest volume. Days without a bar
    stay blank. Close = official close, else the last continuous price."""
    lab = pd.read_parquet(load.ROOT / load.cfg()["store"] / f"labels_{symbol}.parquet")
    lab.index = pd.to_datetime(lab.index)
    o, h, l = lab["O"].to_numpy(), lab["H"].to_numpy(), lab["L"].to_numpy()
    c = lab["C"].fillna(lab["P_last"]).to_numpy()
    vol = lab["volume"].to_numpy()
    n, rows = len(lab), OHLC_PRICE_ROWS + 1 + OHLC_VOL_ROWS
    img = np.zeros((n, 1, rows, 3 * OHLC_DAYS), dtype=np.float32)
    for i in range(OHLC_DAYS - 1, n):
        sl = slice(i - OHLC_DAYS + 1, i + 1)
        lo, hi, vmax = np.nanmin(l[sl]), np.nanmax(h[sl]), np.nanmax(vol[sl])
        if not np.isfinite(lo) or hi <= lo:
            continue
        y = lambda p: (OHLC_PRICE_ROWS - 1 - np.round((p - lo) / (hi - lo) * (OHLC_PRICE_ROWS - 1))).astype(int)
        for k, j in enumerate(range(sl.start, sl.stop)):
            if np.isnan(h[j]) or np.isnan(l[j]):
                continue
            img[i, 0, y(np.array(h[j])):y(np.array(l[j])) + 1, 3 * k + 1] = 1
            if np.isfinite(o[j]):
                img[i, 0, y(np.array(o[j])), 3 * k] = 1
            if np.isfinite(c[j]):
                img[i, 0, y(np.array(c[j])), 3 * k + 2] = 1
            if np.isfinite(vol[j]) and vmax > 0:
                hgt = int(np.round(vol[j] / vmax * OHLC_VOL_ROWS))
                if hgt:
                    img[i, 0, rows - hgt:, 3 * k + 1] = 1
    return lab.index, img


def stack_days(x: np.ndarray, days: int) -> np.ndarray:
    """Row i -> concatenation of days i-days+1 .. i along time; rows without enough history are NaN."""
    out = np.full((len(x), x.shape[1] * days), np.nan, dtype=float)
    for i in range(days - 1, len(x)):
        out[i] = x[i - days + 1:i + 1].reshape(-1)
    return out


def build_inputs(cfg: Config, symbols: list[str], store_dir: Path | None = None) -> dict[tuple[str, pd.Timestamp], np.ndarray]:
    """Unnormalised input of every (stock, day) that has MAX_LEN days of history."""
    out = {}
    for s in symbols:
        if cfg.kind == "ohlc":
            dates, img = ohlc_images(s)
            for i in range(OHLC_DAYS - 1, len(dates)):
                out[(s, dates[i])] = img[i]
            continue
        dates, ret, share = day_series(s, cfg.delta, store_dir)
        if cfg.kind == "raw":
            x = np.stack([ret, np.abs(ret), share], axis=1).astype(np.float32)                 # (days, 3, slots)
            ok = np.arange(len(dates)) >= MAX_LEN - 1
        else:
            series = stack_days(ret, cfg.days)
            ok = np.arange(len(dates)) >= MAX_LEN - 1
            make = {"spec": spectrogram, "phase": phase_spectrogram, "scalo": scalogram}[cfg.kind]
            spec = make(np.nan_to_num(series[ok]), cfg.window)
            x = np.empty((len(dates),) + spec.shape[1:], dtype=np.float32)
            x[ok] = spec
        for i in np.flatnonzero(ok):
            out[(s, dates[i])] = x[i]
    return out


# ---------------------------------------------------------------- rows

def stage1_rows(with_predict_rows: bool = False):
    """Δ = 30 variance rows (ok_v) with the walk-forward log-HAR forecast `h_har` (= log of the R0 forecast). With
    `with_predict_rows`, also every price row (ok_y) with h_har from that day's HAR fit: a forecast needs no label, so
    stage 2 gets s_cnn on days whose next-day variance label is missing."""
    panel = linear.load_panel(TARGET_DELTA)
    rows = panel.rows
    dates = sorted(rows.loc[rows["ok_v"], "date"].unique())
    har, models = linear.log_har(panel, dates, "D")
    r = rows[rows["ok_v"]].merge(har.rename(columns={"pred": "har"}), on=["stock", "date"])
    r["h_har"] = np.log(r["har"])
    cols = ["stock", "date", "label_date", "segment", "y", "v", "h_har"]
    r = r[cols].sort_values(["date", "stock"]).reset_index(drop=True)
    if not with_predict_rows:
        return r, panel.calendar
    p = rows[rows["ok_y"] & rows["date"].isin(list(models))].sort_values(["date", "stock"]).reset_index(drop=True)
    p["h_har"] = np.concatenate([np.log(linear.predict_har(models[d], g)) for d, g in p.groupby("date")])
    return r, panel.calendar, p[["stock", "date", "label_date", "segment", "y", "h_har"]]


# ---------------------------------------------------------------- network

class Net(nn.Module):
    def __init__(self, c_in: int, cfg: Config):
        super().__init__()
        if cfg.kind == "ohlc":   # JKX-style, two blocks of 5 x 3 convolutions, 32 -> 64 channels
            self.body = nn.Sequential(nn.Conv2d(c_in, 32, (5, 3), padding=(2, 1)), nn.ReLU(), nn.MaxPool2d((2, 1)),
                                      nn.Conv2d(32, 64, (5, 3), padding=(2, 1)), nn.ReLU(), nn.MaxPool2d((2, 1)))
            self.drop = nn.Dropout(cfg.dropout)
            self.head = nn.Linear(128, 1)
            nn.init.zeros_(self.head.weight)
            nn.init.zeros_(self.head.bias)
            return
        layers, c = [], c_in
        for i in range(cfg.depth):
            dil = 2 ** i if cfg.kind == "raw" else 1
            layers += [nn.ConstantPad1d((2 * dil, 0), 0.0)] if cfg.kind == "raw" else []   # causal for the raw control
            layers += [nn.Conv1d(c, cfg.width, 3, dilation=dil), nn.ReLU()]
            if cfg.pool > 1 and i == 0:
                layers.append(nn.AvgPool1d(cfg.pool, ceil_mode=True))
            c = cfg.width
        self.body = nn.Sequential(*layers)
        self.drop = nn.Dropout(cfg.dropout)
        self.head = nn.Linear(2 * cfg.width, 1)
        nn.init.zeros_(self.head.weight)
        nn.init.zeros_(self.head.bias)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        z = self.body(x)
        if z.dim() == 4:          # 2-D image: [mean over the image, mean of the last column (= day t)]
            z = torch.cat([z.mean(dim=(2, 3)), z[:, :, :, -1].mean(dim=2)], dim=1)
        else:
            z = torch.cat([z.mean(dim=2), z[:, :, -1]], dim=1)
        return self.head(self.drop(z)).squeeze(1)


def qlike_loss(logv_hat: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
    return (v * torch.exp(-logv_hat) + logv_hat).mean()


def normaliser(x: np.ndarray, kind: str) -> tuple[np.ndarray, np.ndarray]:
    """Per channel mean/SD over samples and time (spectrogram: per frequency row). Binary 2-D charts are left as they are."""
    if x.ndim == 4:
        return np.zeros((1,) + (1,) * (x.ndim - 2), dtype=np.float32), np.ones((1,) + (1,) * (x.ndim - 2), dtype=np.float32)
    mu = x.mean(axis=(0, 2), keepdims=True)[0]
    sd = x.std(axis=(0, 2), keepdims=True)[0]
    return mu, np.where(sd > 0, sd, 1.0)


def train_one(x_fit, h_fit, v_fit, x_val, h_val, v_val, cfg: Config, seed: int, batch: int = BATCH) -> tuple[Net, dict]:
    torch.manual_seed(seed)
    net = Net(x_fit.shape[1], cfg)
    opt = torch.optim.AdamW(net.parameters(), lr=cfg.lr, weight_decay=cfg.wd)
    xf, hf, vf = map(torch.from_numpy, (x_fit, h_fit.astype(np.float32), v_fit.astype(np.float32)))
    xv, hv, vv = map(torch.from_numpy, (x_val, h_val.astype(np.float32), v_val.astype(np.float32)))
    gen = torch.Generator().manual_seed(seed)
    best, best_state, best_epoch, bad = np.inf, None, 0, 0
    with torch.no_grad():
        net.eval()
        best = float(qlike_loss(hv + net(xv), vv))                                   # epoch 0 = log-HAR itself
        best_state = {k: t.clone() for k, t in net.state_dict().items()}
    for epoch in range(1, MAX_EPOCHS + 1):
        net.train()
        for idx in torch.randperm(len(xf), generator=gen).split(batch):
            opt.zero_grad()
            loss = qlike_loss(hf[idx] + net(xf[idx]), vf[idx])
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), CLIP)
            opt.step()
        net.eval()
        with torch.no_grad():
            val = float(qlike_loss(hv + net(xv), vv))
        if val < best - 1e-7:
            best, best_state, best_epoch, bad = val, {k: t.clone() for k, t in net.state_dict().items()}, epoch, 0
        else:
            bad += 1
            if bad >= PATIENCE:
                break
    net.load_state_dict(best_state)
    net.eval()
    return net, {"best_epoch": best_epoch, "val_loss": best, "epochs_run": epoch}


# ---------------------------------------------------------------- walk-forward

def split_fit_val(train: pd.DataFrame, calendar: np.ndarray) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Last 20% of the training window by date is validation; fit rows have labels at least 5 sessions before it."""
    days = np.sort(train["date"].unique())
    v0 = days[int(np.floor(len(days) * (1 - VAL_SHARE)))]
    cut = linear.cut_date(calendar, v0, VAL_GAP)
    return train[train["label_date"] <= cut], train[train["date"] >= v0]


def fit_dates(rows: pd.DataFrame, lo: str, hi: str, every: str) -> list[pd.Timestamp]:
    """First origin of each year ("Y") or quarter ("Q") inside [lo, hi]."""
    d = pd.Series(sorted(rows.loc[(rows["date"] >= lo) & (rows["date"] <= hi), "date"].unique()))
    key = d.dt.year if every == "Y" else d.dt.year * 10 + d.dt.quarter
    return list(d.groupby(key).min())


def walk_forward(rows: pd.DataFrame, calendar: np.ndarray, inputs: dict, cfg: Config, starts: list[pd.Timestamp],
                 end: pd.Timestamp, seeds: list[int], predict_rows: pd.DataFrame | None = None, batch: int = BATCH,
                 norm_by_stock: bool = False) -> tuple[pd.DataFrame, list[dict]]:
    """Fit at each start date on rows whose label is known at the purge cut; predict origins until the next start
    (the last block runs to `end`) on `predict_rows` (default: `rows`). Returns per (stock, date, seed) g and a log per fit.
    `norm_by_stock` (v8.2c panel): each stock's input is normalised with its own fit rows (pooled fit rows when a stock
    has fewer than MIN_NORM_ROWS of them)."""
    has = lambda r: r[[(s, d) in inputs for s, d in zip(r["stock"], r["date"])]]
    rows = has(rows)
    targets = rows if predict_rows is None else has(predict_rows)
    preds, log = [], []
    bounds = list(starts) + [end + pd.Timedelta(days=1)]
    for f0, f1 in zip(bounds[:-1], bounds[1:]):
        train = rows[rows["label_date"] <= linear.cut_date(calendar, f0)]
        score = targets[(targets["date"] >= f0) & (targets["date"] < f1)]
        if len(score) == 0:
            continue
        fit, val = split_fit_val(train, calendar)
        X = lambda r: np.stack([inputs[(s, d)] for s, d in zip(r["stock"], r["date"])])
        x_fit, x_val, x_sc = X(fit), X(val), X(score)
        pooled = normaliser(x_fit, cfg.kind)
        by_stock = {s: normaliser(x_fit[(fit["stock"] == s).to_numpy()], cfg.kind) for s in fit["stock"].unique()
                    if norm_by_stock and (fit["stock"] == s).sum() >= MIN_NORM_ROWS}

        def nz(a: np.ndarray, r: pd.DataFrame) -> np.ndarray:
            if not by_stock:
                return ((a - pooled[0]) / pooled[1]).astype(np.float32)
            out = np.empty(a.shape, dtype=np.float32)
            for s in r["stock"].unique():
                sel = (r["stock"] == s).to_numpy()
                mu, sd = by_stock.get(s, pooled)
                out[sel] = (a[sel] - mu) / sd
            return out

        xf_n, xv_n, xs_n = nz(x_fit, fit), nz(x_val, val), nz(x_sc, score)
        for seed in seeds:
            net, info = train_one(xf_n, fit["h_har"].to_numpy(), fit["v"].to_numpy(),
                                  xv_n, val["h_har"].to_numpy(), val["v"].to_numpy(), cfg, seed, batch)
            with torch.no_grad():
                g = net(torch.from_numpy(xs_n)).numpy()
            preds.append(pd.DataFrame({"stock": score["stock"].to_numpy(), "date": score["date"].to_numpy(), "seed": seed, "g": g}))
            log.append({"fit_date": str(f0.date()), "seed": seed, "fit_rows": len(fit), "val_rows": len(val), **info})
    return pd.concat(preds, ignore_index=True), log


def torch_single_thread() -> None:
    torch.set_num_threads(1)
    os.environ.setdefault("OMP_NUM_THREADS", "1")
