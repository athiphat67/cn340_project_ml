"""Registered M7 baselines for Task 3 v3 (protocol section 7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Mapping

import joblib
import numpy as np
import pandas as pd

from ..build.transforms import FitScope
from ..contracts import sha256_canonical
from ..errors import ContractError

F0_FEATURES: tuple[str, ...] = (
    "f0_ret_prev_open",
    "f0_ret_open_L",
    "f0_ret_30m",
    "f0_range_intraday",
    "f0_rv_intraday",
)

CONFIG_VARIANTS: Mapping[str, tuple[str, str]] = {
    "C00": ("B0_RW", "NONE"),
    "C01": ("B1_DRIFT", "A"),
    "C02": ("B1_DRIFT", "B"),
    "C03": ("B2_OLS_F0", "A"),
    "C04": ("B2_OLS_F0", "B"),
}


def specification(config_id: str, model_variant: str) -> dict[str, Any]:
    """Return the frozen baseline tuple whose hash is ledgered before OOF."""
    variant = str(model_variant).upper()
    registered = CONFIG_VARIANTS.get(str(config_id))
    if registered is None or registered[1] != variant:
        raise ContractError(
            "baseline configuration does not match the registry",
            first_bad_key=config_id,
            expected={key: value[1] for key, value in CONFIG_VARIANTS.items()},
            actual=f"{config_id}/{model_variant}",
        )
    algorithm = registered[0]
    if algorithm == "B0_RW":
        feature_set, features, parameters = "NONE", [], {"y_hat": 0.0}
    elif algorithm == "B1_DRIFT":
        feature_set, features, parameters = "NONE", ["y"], {"statistic": "mean"}
    else:
        feature_set, features, parameters = (
            "F0",
            list(F0_FEATURES),
            {
                "fit_intercept": True,
                "solver": "moore_penrose_pseudoinverse",
                "standardize": False,
                "regularize": False,
            },
        )
    return {
        "config_id": str(config_id),
        "algorithm": algorithm,
        "model_variant": variant,
        "feature_set": feature_set,
        "features": features,
        "target": "arithmetic_closing_gap",
        "parameters": parameters,
    }


def specification_sha256(config_id: str, model_variant: str) -> str:
    return sha256_canonical(specification(config_id, model_variant))


@dataclass(frozen=True)
class FittedBaseline:
    """One baseline fitted for one M6 fit block."""

    config_id: str
    algorithm: str
    model_variant: str
    block_id: str
    fit_scope_sha256: str
    params: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "config_id": self.config_id,
            "algorithm": self.algorithm,
            "model_variant": self.model_variant,
            "block_id": self.block_id,
            "fit_scope_sha256": self.fit_scope_sha256,
            "params": dict(self.params),
        }


def fit_baseline(
    training: pd.DataFrame,
    *,
    config_id: str,
    model_variant: str,
    scope: FitScope | None,
) -> FittedBaseline:
    """Fit one registered baseline using only its declared training scope."""
    registered = specification(config_id, model_variant)
    variant = str(registered["model_variant"])
    algorithm = str(registered["algorithm"])
    if algorithm == "B0_RW":
        return FittedBaseline(
            config_id="C00",
            algorithm=algorithm,
            model_variant="NONE",
            block_id="NO_FIT",
            fit_scope_sha256="NOT_APPLICABLE",
            params={"n_fit_rows": 0},
        )
    if scope is None:
        raise ContractError(
            "a learned baseline requires a fit scope",
            gate_id="T10-G3_FIT_SCOPE",
            first_bad_key=config_id,
            expected="FitScope",
            actual=None,
        )
    scope.assert_within(training)
    actual_keys = [
        (str(row.symbol), row.trade_date) for row in training.itertuples(index=False)
    ]
    if frozenset(actual_keys) != scope.keys or len(actual_keys) != len(scope.keys):
        raise ContractError(
            "baseline training rows do not equal the exact fit scope",
            gate_id="T10-G3_FIT_SCOPE",
            first_bad_key=scope.block_id,
            expected={"n_rows": len(scope.keys), "scope_sha256": scope.sha256},
            actual={"n_rows": len(actual_keys)},
        )
    if training.empty:
        raise ContractError(
            "a learned baseline cannot fit an empty partition",
            gate_id="T10-G3_FIT_SCOPE",
            first_bad_key=scope.block_id,
            expected="at least one row",
            actual=0,
        )
    if algorithm == "B1_DRIFT":
        params: dict[str, Any] = {
            "mean_gap": float(training["y"].astype("float64").mean()),
            "n_fit_rows": int(len(training)),
        }
    else:
        missing = [name for name in F0_FEATURES if name not in training.columns]
        if missing:
            raise ContractError(
                "B2 training frame is missing an F0 feature",
                first_bad_key=missing[0],
                expected=list(F0_FEATURES),
                actual=sorted(str(name) for name in training.columns),
            )
        values = training.loc[:, list(F0_FEATURES)].astype("float64").to_numpy()
        design = np.column_stack((np.ones(len(values), dtype="float64"), values))
        target = training["y"].astype("float64").to_numpy()
        coefficients = np.linalg.pinv(design) @ target
        params = {
            "coefficients": {
                "intercept": float(coefficients[0]),
                **{
                    feature: float(coefficients[index + 1])
                    for index, feature in enumerate(F0_FEATURES)
                },
            },
            "n_fit_rows": int(len(training)),
        }
    return FittedBaseline(
        config_id=str(config_id),
        algorithm=algorithm,
        model_variant=variant,
        block_id=scope.block_id,
        fit_scope_sha256=scope.sha256,
        params=params,
    )


def predict_gap(model: FittedBaseline, frame: pd.DataFrame) -> pd.Series:
    """Return arithmetic closing-gap predictions in frame order."""
    if model.algorithm == "B0_RW":
        value = 0.0
    elif model.algorithm == "B1_DRIFT":
        value = float(model.params["mean_gap"])
    elif model.algorithm == "B2_OLS_F0":
        missing = [name for name in F0_FEATURES if name not in frame.columns]
        if missing:
            raise ContractError(
                "B2 prediction frame is missing an F0 feature",
                first_bad_key=missing[0],
                expected=list(F0_FEATURES),
                actual=sorted(str(name) for name in frame.columns),
            )
        coefficients = model.params["coefficients"]
        prediction = pd.Series(
            float(coefficients["intercept"]),
            index=frame.index,
            dtype="float64",
            name="y_hat",
        )
        for feature in F0_FEATURES:
            prediction = prediction + (
                frame[feature].astype("float64") * float(coefficients[feature])
            )
        prediction.name = "y_hat"
        return prediction
    else:
        raise ContractError(
            "baseline algorithm is not implemented",
            first_bad_key=model.algorithm,
            expected=["B0_RW", "B1_DRIFT", "B2_OLS_F0"],
            actual=model.algorithm,
        )
    return pd.Series(value, index=frame.index, dtype="float64", name="y_hat")


def serialize_fitted(model: FittedBaseline) -> bytes:
    """Serialize a fitted baseline with the pinned joblib/pickle protocol."""
    stream = BytesIO()
    joblib.dump(model, stream, compress=0, protocol=5)
    return stream.getvalue()


def deserialize_fitted(payload: bytes) -> FittedBaseline:
    """Load a verified fitted-baseline payload."""
    model = joblib.load(BytesIO(payload))
    if not isinstance(model, FittedBaseline):
        raise ContractError(
            "model artifact is not a fitted M7 baseline",
            first_bad_key="model_artifact",
            expected="FittedBaseline",
            actual=type(model).__name__,
        )
    return model
