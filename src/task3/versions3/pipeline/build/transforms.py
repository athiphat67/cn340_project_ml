"""Learned transforms and the fit-scope guard (protocol 4.8, 03a 5.12).

Protocol 4.8 allows exactly three things and forbids everything else, so this
module implements exactly three:

* **constant imputation** — a value declared in advance per feature (03a 5.12).
  Nothing is fitted, the same constant is used by every model family (a tree
  that tolerates ``NaN`` would otherwise see a different information set from a
  linear model), and the raw ``NaN`` mask is kept so the imputation rate can be
  reported per feature per split (03a 5.12, protocol 8);
* **standardization** — mean and standard deviation fitted on the training
  partition of one fit block and re-fitted for every block;
* **PCA representation** — allowed for configuration ``H-M2`` only.

The rule that makes those safe is the fit scope: every learned parameter comes
from the training partition of the fit block it belongs to, never from ``S1`` as
a whole and never from a row a validation block will score. :class:`FitScope`
turns that from a convention into a precondition — a fit call is given the keys
it may see, and it verifies the frame it was handed against them before it looks
at a single value. The digest of those keys goes into the run manifest, which is
what the ``T10-G3`` fit-scope audit compares against (protocol 10.1).

Written at M4 with the sample table; exercised in full by ``T10-G3`` once M6
supplies real fit blocks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from ..contracts import sha256_canonical
from ..errors import ContractError

#: Configuration that may use a PCA representation (protocol 4.8, 11.1).
PCA_CONFIG = "H-M2"

#: Imputation constants of 03a section 5.12, one per registered feature. The
#: document declares them per *feature class*; they are expanded per feature ID
#: here so that a new feature cannot silently inherit a neighbour's constant —
#: :func:`assert_constants_cover` refuses to run when the registry and this
#: table disagree.
IMPUTATION_CONSTANTS: Mapping[str, float] = {
    # F0 — returns and intraday levels
    "f0_ret_prev_open": 0.0,
    "f0_ret_open_L": 0.0,
    "f0_ret_30m": 0.0,
    "f0_range_intraday": 0.0,
    "f0_rv_intraday": 0.0,
    # F0C — counts and flags; no NaN by construction
    "f0c_dow_sin": 0.0,
    "f0c_dow_cos": 0.0,
    "f0c_n_bars": 0.0,
    "f0c_L_lag_bars": 0.0,
    "f0c_is_xd": 0.0,
    "f0c_ca_window_open": 0.0,
    # F1 — own-price state
    "f1_ret_1b": 0.0,
    "f1_ret_6b": 0.0,
    "f1_ret_12b": 0.0,
    "f1_slope_12b": 0.0,
    "f1_trend_r2_12b": 0.0,
    "f1_loc_day": 0.5,
    "f1_z_12b": 0.0,
    "f1_rv_6b": 0.0,
    "f1_rv_ratio": 1.0,
    "f1_dret_5d": 0.0,
    "f1_dret_22d": 0.0,
    "f1_dret_60d": 0.0,
    "f1_dvol_5d": 0.0,
    "f1_dvol_22d": 0.0,
    "f1_dvol_ratio": 1.0,
    "f1_dloc_22d": 0.5,
    "f1_parkinson_5d": 0.0,
    "f1_dhl_1d": 0.0,
    "f1_gap_lag1": 0.0,
    "f1_gap_ma5": 0.0,
    "f1_gap_sd22": 0.0,
    # F2 — peer/market state (blocked until I6/I7 are pinned, 03a 5.14)
    "f2_peer_ret_intraday": 0.0,
    "f2_peer_dret_5d": 0.0,
    "f2_peer_dret_22d": 0.0,
    "f2_rel_ret_intraday": 0.0,
    "f2_peer_disp": 0.0,
    "f2_beta_60d": 1.0,
    "f2_corr_60d": 0.0,
    "f2_resid_intraday": 0.0,
    # F3 — wavelet decomposition (blocked until PyWavelets is approved)
    "f3_wav_a2_last": 0.0,
    "f3_wav_a2_slope": 0.0,
    "f3_wav_re_d1": 0.0,
    "f3_wav_re_d2": 0.0,
    "f3_wav_d1_std": 0.0,
}


def assert_constants_cover(feature_ids: Iterable[str]) -> None:
    """Stop the run when a registered feature has no declared constant (5.12)."""
    for feature_id in feature_ids:
        if str(feature_id) not in IMPUTATION_CONSTANTS:
            raise ContractError(
                "registered feature has no declared imputation constant",
                first_bad_key=str(feature_id),
                expected="an entry in 03a section 5.12",
                actual="missing",
            )


def imputation_constant(feature_id: str) -> float:
    assert_constants_cover((feature_id,))
    return float(IMPUTATION_CONSTANTS[str(feature_id)])


def impute_constants(
    frame: pd.DataFrame, feature_ids: Sequence[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply the declared constants; return the filled frame and the raw mask.

    The mask is the evidence for the imputation-rate report of 03a 5.12: a
    feature above 20% in any split is a data-quality finding, which can only be
    stated if the pipeline remembers which values were never observed.
    """
    assert_constants_cover(feature_ids)
    values = frame.loc[:, list(feature_ids)].astype("float64")
    mask = values.isna()
    filled = values.copy()
    for feature_id in feature_ids:
        filled[feature_id] = values[feature_id].fillna(
            float(IMPUTATION_CONSTANTS[str(feature_id)])
        )
    return filled, mask


def imputation_rates(mask: pd.DataFrame) -> dict[str, float]:
    """Share of imputed rows per feature, in registry order."""
    if mask.empty:
        return {str(column): 0.0 for column in mask.columns}
    return {
        str(column): float(mask[column].mean()) for column in mask.columns
    }


@dataclass(frozen=True)
class FitScope:
    """The rows one fit is allowed to see (protocol 4.8).

    ``keys`` are the ``(symbol, trade_date)`` pairs of the **training partition
    of one fit block**. A transform fitted with this scope records
    :attr:`sha256`, which the ``T10-G3`` audit compares with the fold registry.
    """

    block_id: str
    symbol: str
    keys: frozenset[tuple[str, date]]
    partition: str = "train"

    def __post_init__(self) -> None:
        if not self.keys:
            raise ContractError(
                "a transform cannot be fitted on an empty training partition",
                gate_id="T10-G3",
                first_bad_key=self.block_id,
                expected="at least one training row",
                actual=0,
            )

    @property
    def sha256(self) -> str:
        """Digest of the exact rows the fit was allowed to see."""
        return sha256_canonical(
            {
                "block_id": self.block_id,
                "symbol": self.symbol,
                "partition": self.partition,
                "keys": sorted(
                    [symbol, day.isoformat()] for symbol, day in self.keys
                ),
            }
        )

    def assert_within(self, frame: pd.DataFrame) -> None:
        """Refuse a frame that carries a row outside the training partition."""
        for column in ("symbol", "trade_date"):
            if column not in frame.columns:
                raise ContractError(
                    "fit input is missing a key column",
                    gate_id="T10-G3",
                    first_bad_key=column,
                    expected=["symbol", "trade_date"],
                    actual=sorted(str(name) for name in frame.columns),
                )
        for row in frame.itertuples(index=False):
            key = (str(row.symbol), row.trade_date)
            if key not in self.keys:
                raise ContractError(
                    "a transform was about to be fitted outside its fit block",
                    gate_id="T10-G3",
                    first_bad_key=[key[0], str(key[1])],
                    expected=f"a row of the {self.partition} partition of {self.block_id}",
                    actual="outside the fit scope",
                )

    def select(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Return the training rows of ``frame``, in their original order."""
        keep = [
            (str(row.symbol), row.trade_date) in self.keys
            for row in frame.itertuples(index=False)
        ]
        return frame.loc[pd.Series(keep, index=frame.index)]


@dataclass(frozen=True)
class FittedTransform:
    """A transform and the scope its parameters came from (protocol 12.3)."""

    name: str
    features: tuple[str, ...]
    scope_sha256: str
    block_id: str
    params: Mapping[str, Any] = field(default_factory=dict)
    _state: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def as_dict(self) -> dict[str, Any]:
        """Manifest record of this transform (protocol 12.3)."""
        return {
            "name": self.name,
            "block_id": self.block_id,
            "features": list(self.features),
            "fit_scope_sha256": self.scope_sha256,
            "params": dict(self.params),
        }


def fit_standardizer(
    frame: pd.DataFrame, features: Sequence[str], scope: FitScope
) -> FittedTransform:
    """Fit mean/standard deviation on the training partition only (4.8)."""
    training = scope.select(frame)
    scope.assert_within(training)
    values = training.loc[:, list(features)].astype("float64")
    mean = values.mean(axis=0)
    std = values.std(axis=0, ddof=0)
    # A constant column has no scale to divide by; leaving it at 1.0 keeps the
    # column centred instead of turning it into NaN or inf.
    scale = std.where(std > 0.0, 1.0)
    return FittedTransform(
        name="standardize",
        features=tuple(str(name) for name in features),
        scope_sha256=scope.sha256,
        block_id=scope.block_id,
        params={
            "mean": {str(name): float(mean[name]) for name in features},
            "scale": {str(name): float(scale[name]) for name in features},
            "n_fit_rows": int(len(training)),
        },
    )


def apply_standardizer(
    frame: pd.DataFrame, transform: FittedTransform
) -> pd.DataFrame:
    """Transform every partition with parameters fitted on the training one."""
    if transform.name != "standardize":
        raise ContractError(
            "transform is not a standardizer",
            first_bad_key=transform.name,
            expected="standardize",
            actual=transform.name,
        )
    values = frame.loc[:, list(transform.features)].astype("float64")
    mean = transform.params["mean"]
    scale = transform.params["scale"]
    out = values.copy()
    for name in transform.features:
        out[name] = (values[name] - float(mean[name])) / float(scale[name])
    return out


def fit_pca(
    frame: pd.DataFrame,
    features: Sequence[str],
    scope: FitScope,
    *,
    config_id: str,
    n_components: int,
    random_state: int,
) -> FittedTransform:
    """Fit a PCA representation for ``H-M2`` only (protocol 4.8).

    The number of components and the loadings come from the training partition
    of this fit block; choosing either by looking at a validation score is the
    exact failure protocol 4.8 forbids, which is why the count is an argument
    here and never a search inside this function.
    """
    if config_id != PCA_CONFIG:
        raise ContractError(
            "PCA is allowed for one configuration only",
            gate_id="T10-G3",
            first_bad_key=config_id,
            expected=PCA_CONFIG,
            actual=config_id,
        )
    training = scope.select(frame)
    scope.assert_within(training)
    if n_components < 1 or n_components > len(features):
        raise ContractError(
            "PCA component count is outside the feature matrix",
            first_bad_key="n_components",
            expected=f"1..{len(features)}",
            actual=n_components,
        )
    from sklearn.decomposition import PCA  # imported here: L2 stays import-cheap

    matrix = training.loc[:, list(features)].astype("float64").to_numpy()
    model = PCA(n_components=n_components, random_state=random_state)
    model.fit(matrix)
    return FittedTransform(
        name="pca",
        features=tuple(str(name) for name in features),
        scope_sha256=scope.sha256,
        block_id=scope.block_id,
        params={
            "config_id": config_id,
            "n_components": int(n_components),
            "random_state": int(random_state),
            "explained_variance_ratio": [
                float(value) for value in model.explained_variance_ratio_
            ],
            "n_fit_rows": int(len(training)),
        },
        _state={"model": model},
    )


def apply_pca(frame: pd.DataFrame, transform: FittedTransform) -> np.ndarray:
    """Project any partition with loadings fitted on the training one."""
    if transform.name != "pca":
        raise ContractError(
            "transform is not a PCA representation",
            first_bad_key=transform.name,
            expected="pca",
            actual=transform.name,
        )
    model = transform._state["model"]
    matrix = frame.loc[:, list(transform.features)].astype("float64").to_numpy()
    return model.transform(matrix)
