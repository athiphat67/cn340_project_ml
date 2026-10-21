"""Train-only imputation, standardization and supervised image selection."""
from __future__ import annotations

import warnings

import numpy as np
from sklearn.feature_selection import f_classif, mutual_info_classif

from .features import filter_bank


class ImagePreprocessor:
    def __init__(self, architecture: str, cfg: dict):
        self.architecture, self.cfg = architecture, cfg

    def fit(self, X: np.ndarray, y: np.ndarray | None = None) -> ImagePreprocessor:
        X = np.asarray(X, dtype=float)
        if np.isinf(X).any():
            raise ValueError("infinite features are not permitted")
        axes = (0, 3) if self.architecture == "jia" else (0,)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            median = np.nanmedian(X, axis=axes, keepdims=True)
        self.median = np.nan_to_num(median, nan=0.0)
        clean = np.where(np.isnan(X), self.median, X)
        self.mean = clean.mean(axis=axes, keepdims=True)
        self.std = np.maximum(clean.std(axis=axes, keepdims=True), self.cfg["preprocessing"]["std_floor"])
        self.selected = None
        self.intersection_k = None
        if self.architecture == "tatane":
            if y is None or len(y) != len(X) or len(np.unique(y)) != 2:
                raise ValueError("feature selection requires aligned binary training labels")
            normalized = (clean - self.mean) / self.std
            count = self.cfg["representation"]["tatane"]["selected_features"]
            if normalized.ndim != 2 or normalized.shape[1] < count:
                raise ValueError("insufficient indicator candidates")
            active = np.flatnonzero(clean.std(axis=0) > self.cfg["preprocessing"]["std_floor"])
            if len(active) < count:
                raise ValueError("fewer than 225 nonconstant training candidates")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                anova = f_classif(normalized[:, active], y)[0]
            info = mutual_info_classif(
                normalized[:, active], y, random_state=self.cfg["seed"],
                n_neighbors=self.cfg["representation"]["tatane"]["mutual_info_neighbors"],
            )
            ranks = []
            for score in (anova, info):
                order = np.argsort(-np.nan_to_num(score, nan=-np.inf), kind="stable")
                rank = np.empty(len(active), dtype=int)
                rank[order] = np.arange(len(active))
                ranks.append(rank)
            # Smallest common top-k containing at least 225 candidates.
            # Joint rank, then original index, resolve excess intersection ties.
            for k in range(count, len(active) + 1):
                common = np.flatnonzero((ranks[0] < k) & (ranks[1] < k))
                if len(common) >= count:
                    chosen = sorted(common, key=lambda i: (ranks[0][i] + ranks[1][i], active[i]))[:count]
                    self.selected = np.sort(active[chosen])
                    self.intersection_k = k
                    break
        self.fit_samples = len(X)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype=float)
        clean = np.where(np.isnan(X), self.median, X)
        value = (clean - self.mean) / self.std
        if self.architecture == "jia":
            # Applying fixed weights before per-band standardization cancels them.
            _, weights = filter_bank(self.cfg["representation"]["jia"])
            value = value * weights[None, None, :, None]
        elif self.architecture == "tatane":
            value = value[:, self.selected].reshape(-1, 1, 15, 15)
            value = np.repeat(value, 3, axis=1)
        if not np.isfinite(value).all():
            raise ValueError("nonfinite transformed features")
        return value.astype(np.float32)

    def state(self) -> dict:
        return {"architecture": self.architecture, "median": self.median, "mean": self.mean,
                "std": self.std, "selected": self.selected, "intersection_k": self.intersection_k,
                "fit_samples": self.fit_samples}

    @classmethod
    def restore(cls, state: dict, cfg: dict) -> ImagePreprocessor:
        obj = cls(state["architecture"], cfg)
        for key, value in state.items():
            if key != "architecture":
                setattr(obj, key, value)
        return obj
