"""Masked morning-shape inputs and a small CPU TCN comparator."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin

from .contract import ContractError
from .data import KEY, morning_bars, read_development


def add_sequences(dataset: pd.DataFrame, contract, bin_minutes: int) -> tuple[pd.DataFrame, list[str]]:
    """Aggregate observed M1 values; empty bins are zero-encoded with mask=0."""
    columns = [*KEY, "timestamp", "bar_end", "open", "high", "low", "close", "is_complete"]
    minute = morning_bars(read_development(contract.input_path("minute"), contract, columns), contract)
    start = contract.clock("morning_start")
    stop = contract.clock("morning_end")
    start_minute, stop_minute = start.hour*60+start.minute, stop.hour*60+stop.minute
    duration = stop_minute - start_minute
    if bin_minutes <= 0 or duration % bin_minutes:
        raise ContractError("Sequence bins must partition the morning feature clock")
    bins = duration // bin_minutes
    names = [f"amseq_{b:02d}_{c}" for b in range(bins) for c in range(4)]
    wanted = set(map(tuple, dataset[KEY].itertuples(index=False, name=None)))
    rows = []
    for (symbol, day), group in minute.groupby(KEY, sort=True):
        if (symbol, day) not in wanted:
            continue
        first = float(group.open.iloc[0])
        local = group.timestamp.dt.tz_convert(contract.settings["timezone"])
        bin_id = ((local.dt.hour*60+local.dt.minute-start_minute)//bin_minutes).to_numpy()
        values = np.zeros((bins, 4), dtype=float)
        for index in np.unique(bin_id):
            observed = group.iloc[np.flatnonzero(bin_id == index)]
            opening, closing = float(observed.open.iloc[0]), float(observed.close.iloc[-1])
            values[index] = [np.log(closing/first), np.log(float(observed.high.max())/float(observed.low.min())),
                             np.log(closing/opening), len(observed)/bin_minutes]
        rows.append({"symbol": symbol, "trade_date": day, **dict(zip(names, values.ravel()))})
    shape = pd.DataFrame(rows)
    result = dataset.merge(shape, on=KEY, how="left", validate="one_to_one")
    if not np.isfinite(result[names].to_numpy(dtype=float)).all():
        raise ContractError("Missing sequence input; evaluated population cannot shrink silently")
    return result, names


class SmallTCNClassifier(ClassifierMixin, BaseEstimator):
    """Train-only scaling, causal convolutions, chronological early stopping."""

    def __init__(self, n_base_features=12, n_bins=31, channels=12, kernel_size=3,
                 max_epochs=100, patience=12, validation_sessions=60, batch_size=64,
                 learning_rate=.001, weight_decay=.01, dropout=.2, gradient_clip=5.,
                 early_stop_gap=1, random_state=340, threads=2):
        self.n_base_features = n_base_features
        self.n_bins = n_bins
        self.channels = channels
        self.kernel_size = kernel_size
        self.max_epochs = max_epochs
        self.patience = patience
        self.validation_sessions = validation_sessions
        self.batch_size = batch_size
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay
        self.dropout = dropout
        self.gradient_clip = gradient_clip
        self.early_stop_gap = early_stop_gap
        self.random_state = random_state
        self.threads = threads

    def fit(self, X, y):
        import torch
        from torch import nn
        X, y = np.asarray(X, dtype=float), np.asarray(y, dtype=float)
        if X.shape[1] != self.n_base_features + self.n_bins*4:
            raise ContractError("TCN feature shape disagrees with registered bins")
        split = len(X) - self.validation_sessions
        fit_end = split - self.early_stop_gap
        if fit_end < self.validation_sessions:
            raise ContractError("Too few rows for chronological TCN early stopping")
        torch.set_num_threads(self.threads)
        torch.manual_seed(self.random_state)
        torch.use_deterministic_algorithms(True)
        self.mean_ = X[:fit_end].mean(axis=0)
        self.scale_ = X[:fit_end].std(axis=0)
        self.scale_[self.scale_ < 1e-12] = 1.
        values = ((X-self.mean_)/self.scale_).astype("float32")
        self.state_ = None
        model = self._network()
        optimizer = torch.optim.AdamW(model.parameters(), lr=self.learning_rate, weight_decay=self.weight_decay)
        criterion = nn.BCEWithLogitsLoss()
        tensor, labels = torch.from_numpy(values), torch.from_numpy(y.astype("float32"))
        mask = torch.from_numpy((X[:, self.n_base_features:].reshape(-1, self.n_bins, 4)[:, :, 3] > 0).astype("float32"))
        rng = np.random.default_rng(self.random_state)
        best, remaining = float("inf"), self.patience
        self.loss_history_ = []
        for epoch in range(self.max_epochs):
            model.train()
            # Batches shuffle within the chronological training portion only.
            order = rng.permutation(fit_end)
            for offset in range(0, fit_end, self.batch_size):
                indices = order[offset:offset+self.batch_size]
                optimizer.zero_grad()
                loss = criterion(model(tensor[indices], mask[indices]), labels[indices])
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), self.gradient_clip)
                optimizer.step()
            model.eval()
            with torch.no_grad():
                val = float(criterion(model(tensor[split:], mask[split:]), labels[split:]))
            self.loss_history_.append(val)
            if val < best:
                best, remaining = val, self.patience
                self.state_ = {k: v.detach().clone() for k, v in model.state_dict().items()}
                self.best_epoch_ = epoch+1
            else:
                remaining -= 1
                if remaining == 0:
                    break
        self.classes_ = np.array([0, 1])
        self.n_features_in_ = X.shape[1]
        self.scaler_fit_rows_ = fit_end
        return self

    def _network(self):
        import torch
        from torch import nn
        base, bins, width, kernel, dropout = self.n_base_features, self.n_bins, self.channels, self.kernel_size, self.dropout

        class Network(nn.Module):
            def __init__(self):
                super().__init__()
                self.first = nn.Conv1d(4, width, kernel)
                self.second = nn.Conv1d(width, width, kernel, dilation=2)
                self.dropout = nn.Dropout(dropout)
                self.output = nn.Sequential(nn.Linear(width+base, width), nn.ReLU(), nn.Linear(width, 1))

            def forward(self, x, mask):
                sequence = x[:, base:].reshape(-1, bins, 4).transpose(1, 2)
                sequence = sequence * mask[:, None, :]
                sequence = torch.relu(self.first(torch.nn.functional.pad(sequence, (kernel-1, 0))))
                sequence = self.dropout(sequence)
                sequence = torch.relu(self.second(torch.nn.functional.pad(sequence, (2*(kernel-1), 0))))
                pooled = (sequence*mask[:, None, :]).sum(-1)/mask.sum(-1).clamp_min(1)[:, None]
                return self.output(torch.cat([pooled, x[:, :base]], dim=1)).squeeze(-1)

        return Network()

    def predict_proba(self, X):
        import torch
        X = np.asarray(X, dtype=float)
        model = self._network()
        model.load_state_dict(self.state_)
        model.eval()
        values = torch.from_numpy(((X-self.mean_)/self.scale_).astype("float32"))
        mask = torch.from_numpy((X[:, self.n_base_features:].reshape(-1, self.n_bins, 4)[:, :, 3] > 0).astype("float32"))
        with torch.no_grad():
            probability = torch.sigmoid(model(values, mask)).numpy()
        return np.column_stack([1-probability, probability])
