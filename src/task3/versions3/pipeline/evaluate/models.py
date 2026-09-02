"""Pre-registered M9 candidate models for Task 3 v3 (protocol section 11).

This module owns the fixed ``C05``-``C19`` registry and the fit/predict
contract for one M6 fit block.  It performs no I/O and never chooses a
hyperparameter from validation results.  Learned preprocessing is fitted
through :mod:`..build.transforms`, which binds every learned value to the exact
training-row digest of its block.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from math import floor
from typing import Any, Mapping, Sequence

import joblib
import numpy as np
import pandas as pd

from ..build import transforms
from ..contracts import sha256_canonical
from ..errors import ContractError
from . import baselines

TARGET = "arithmetic_closing_gap"
STANDARDIZED_CONFIGS = frozenset(
    {"C05", "C06", "C07", "C08", "C09", "C10", "C11", "C12", "C13", "C14", "C19"}
)
BLOCKED_DEPENDENCIES: Mapping[str, str] = {
    "F2": "peer inputs I6/I7 are not approved and pinned",
    "F3": "PyWavelets is not approved and version-pinned",
}

# config_id -> (algorithm, feature_set, fixed history variant or H*)
CANDIDATE_REGISTRY: Mapping[str, tuple[str, str, str]] = {
    "C05": ("Ridge", "FS0", "A"),
    "C06": ("Ridge", "FS0", "B"),
    "C07": ("Ridge", "FS1", "A"),
    "C08": ("Ridge", "FS1", "B"),
    "C09": ("Ridge", "FS2", "A"),
    "C10": ("Ridge", "FS2", "B"),
    "C11": ("Ridge", "FS3", "A"),
    "C12": ("Ridge", "FS3", "B"),
    "C13": ("PCA_Ridge", "FS3", "H*"),
    "C14": ("SVR_RBF", "FS3", "H*"),
    "C15": ("ExtraTreesRegressor", "FS3", "H*"),
    "C16": ("ExtraTreesRegressor", "FS3", "H*"),
    "C17": ("HistGradientBoostingRegressor", "FS3", "H*"),
    "C18": ("HistGradientBoostingRegressor", "FS3", "H*"),
    "C19": ("MLPRegressor", "FS3", "H*"),
}


def _features(feature_registry: Any, symbol: str, feature_set: str) -> tuple[str, ...]:
    """Resolve the normative FS0-FS3 composition without opening a dependency.

    Resolving a specification is not permission to run it.  ``blockers()`` is
    the separate fail-closed runtime check, allowing the complete C05-C19
    registry to remain inspectable while F2/F3 are blocked.
    """
    symbol = str(symbol)
    if symbol not in {"ADVANC", "KBANK"}:
        raise ContractError(
            "candidate symbol is outside Task 3 v3",
            first_bad_key=symbol,
            expected=["ADVANC", "KBANK"],
            actual=symbol,
        )
    fs0 = tuple(feature_registry.ids("F0")) + tuple(feature_registry.ids("F0C"))
    fs1 = fs0 + tuple(feature_registry.ids("F1"))
    if feature_set == "FS0":
        return fs0
    if feature_set == "FS1":
        return fs1
    if feature_set == "FS2":
        if symbol != "KBANK":
            raise ContractError(
                "FS2 is registered for KBANK only",
                first_bad_key=[symbol, feature_set],
                expected="KBANK",
                actual=symbol,
            )
        return fs1 + tuple(feature_registry.ids("F2"))
    if feature_set == "FS3":
        peer = tuple(feature_registry.ids("F2")) if symbol == "KBANK" else ()
        return fs1 + peer + tuple(feature_registry.ids("F3"))
    raise ContractError(
        "unknown candidate feature set",
        first_bad_key=feature_set,
        expected=["FS0", "FS1", "FS2", "FS3"],
        actual=feature_set,
    )


def _registered_parameters(config_id: str, feature_count: int) -> dict[str, Any]:
    if config_id in {"C05", "C06", "C07", "C08", "C09", "C10", "C11", "C12"}:
        return {"alpha": 10.0, "fit_intercept": True, "solver": "svd"}
    if config_id == "C13":
        return {
            "n_components": floor(feature_count / 2),
            "svd_solver": "full",
            "ridge": {"alpha": 10.0, "fit_intercept": True, "solver": "svd"},
        }
    if config_id == "C14":
        return {"C": 1.0, "epsilon": 0.05, "gamma": "scale", "kernel": "rbf"}
    if config_id == "C15":
        return {
            "n_estimators": 500,
            "max_features": 1.0,
            "min_samples_leaf": 5,
            "bootstrap": False,
            "n_jobs": 1,
        }
    if config_id == "C16":
        return {
            "n_estimators": 500,
            "max_features": "sqrt",
            "min_samples_leaf": 10,
            "bootstrap": False,
            "n_jobs": 1,
        }
    if config_id == "C17":
        return {
            "max_iter": 200,
            "learning_rate": 0.03,
            "max_leaf_nodes": 7,
            "min_samples_leaf": 20,
            "l2_regularization": 1.0,
            "early_stopping": False,
        }
    if config_id == "C18":
        return {
            "max_iter": 200,
            "learning_rate": 0.05,
            "max_leaf_nodes": 15,
            "min_samples_leaf": 20,
            "l2_regularization": 5.0,
            "early_stopping": False,
        }
    if config_id == "C19":
        return {
            "hidden_layer_sizes": (32, 16),
            "activation": "relu",
            "solver": "adam",
            "alpha": 0.01,
            "learning_rate_init": 0.001,
            "batch_size": 64,
            "max_iter": 500,
            "tol": 1e-6,
            "n_iter_no_change": 50,
            "shuffle": False,
            "early_stopping": False,
        }
    raise ContractError(
        "candidate configuration is not registered",
        first_bad_key=config_id,
        expected=list(CANDIDATE_REGISTRY),
        actual=config_id,
    )


def specification(
    config_id: str,
    model_variant: str,
    *,
    symbol: str,
    feature_registry: Any,
) -> dict[str, Any]:
    """Return the frozen C00-C19 tuple used by the validation ledger."""
    config_id = str(config_id).upper()
    variant = str(model_variant).upper()
    if config_id in baselines.CONFIG_VARIANTS:
        return baselines.specification(config_id, variant)
    registered = CANDIDATE_REGISTRY.get(config_id)
    if registered is None:
        raise ContractError(
            "candidate configuration is not registered",
            first_bad_key=config_id,
            expected=[*baselines.CONFIG_VARIANTS, *CANDIDATE_REGISTRY],
            actual=config_id,
        )
    algorithm, feature_set, registered_variant = registered
    if registered_variant == "H*":
        if variant not in {"A", "B"}:
            raise ContractError(
                "H* candidate needs the frozen A/B history variant",
                first_bad_key=[config_id, model_variant],
                expected=["A", "B"],
                actual=model_variant,
            )
    elif variant != registered_variant:
        raise ContractError(
            "candidate model variant differs from the fixed registry",
            first_bad_key=[config_id, model_variant],
            expected=registered_variant,
            actual=variant,
        )
    features = _features(feature_registry, str(symbol), feature_set)
    return {
        "config_id": config_id,
        "algorithm": algorithm,
        "model_variant": variant,
        "feature_set": feature_set,
        "features": list(features),
        "target": TARGET,
        "standardize": config_id in STANDARDIZED_CONFIGS,
        "parameters": _registered_parameters(config_id, len(features)),
    }


def specification_sha256(
    config_id: str,
    model_variant: str,
    *,
    symbol: str,
    feature_registry: Any,
) -> str:
    return sha256_canonical(
        specification(
            config_id,
            model_variant,
            symbol=symbol,
            feature_registry=feature_registry,
        )
    )


def blockers(spec: Mapping[str, Any]) -> tuple[str, ...]:
    """Return unresolved dependency families for this candidate."""
    feature_set = str(spec["feature_set"])
    blocked: list[str] = []
    if feature_set in {"FS2", "FS3"} and any(str(name).startswith("f2_") for name in spec["features"]):
        blocked.append(f"F2: {BLOCKED_DEPENDENCIES['F2']}")
    if feature_set == "FS3":
        blocked.append(f"F3: {BLOCKED_DEPENDENCIES['F3']}")
    return tuple(blocked)


def assert_runnable(spec: Mapping[str, Any]) -> None:
    unresolved = blockers(spec)
    if unresolved:
        raise ContractError(
            "candidate is blocked by unresolved registered dependencies",
            first_bad_key=str(spec["config_id"]),
            expected="all feature dependencies approved and pinned",
            actual="BLOCKED",
            context={"blockers": list(unresolved)},
        )


def _make_estimator(spec: Mapping[str, Any], random_state: int) -> Any:
    config_id = str(spec["config_id"])
    algorithm = str(spec["algorithm"])
    parameters = dict(spec["parameters"])
    if algorithm in {"Ridge", "PCA_Ridge"}:
        from sklearn.linear_model import Ridge

        ridge = dict(parameters.get("ridge", parameters))
        return Ridge(**ridge)
    if algorithm == "SVR_RBF":
        from sklearn.svm import SVR

        return SVR(**parameters)
    if algorithm == "ExtraTreesRegressor":
        from sklearn.ensemble import ExtraTreesRegressor

        return ExtraTreesRegressor(**parameters, random_state=int(random_state))
    if algorithm == "HistGradientBoostingRegressor":
        from sklearn.ensemble import HistGradientBoostingRegressor

        return HistGradientBoostingRegressor(**parameters, random_state=int(random_state))
    if algorithm == "MLPRegressor":
        from sklearn.neural_network import MLPRegressor

        return MLPRegressor(**parameters, random_state=int(random_state))
    raise ContractError(
        "candidate estimator factory has no registered algorithm",
        first_bad_key=config_id,
        expected=sorted({row[0] for row in CANDIDATE_REGISTRY.values()}),
        actual=algorithm,
    )


@dataclass(frozen=True)
class FittedCandidate:
    """One candidate fitted on one exact M6 training partition."""

    config_id: str
    algorithm: str
    model_variant: str
    feature_set: str
    features: tuple[str, ...]
    block_id: str
    fit_scope_sha256: str
    random_state: int
    estimator: Any = field(repr=False)
    transforms: tuple[transforms.FittedTransform, ...] = field(default_factory=tuple, repr=False)
    params: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "config_id": self.config_id,
            "algorithm": self.algorithm,
            "model_variant": self.model_variant,
            "feature_set": self.feature_set,
            "features": list(self.features),
            "block_id": self.block_id,
            "fit_scope_sha256": self.fit_scope_sha256,
            "random_state": int(self.random_state),
            "params": dict(self.params),
            "transforms": [transform.as_dict() for transform in self.transforms],
        }


def _exact_scope(training: pd.DataFrame, scope: transforms.FitScope) -> None:
    scope.assert_within(training)
    keys = [(str(row.symbol), row.trade_date) for row in training.itertuples(index=False)]
    if len(keys) != len(scope.keys) or frozenset(keys) != scope.keys:
        raise ContractError(
            "candidate training rows do not equal the exact fit scope",
            gate_id="T10-G3_FIT_SCOPE",
            first_bad_key=scope.block_id,
            expected={"n_rows": len(scope.keys), "scope_sha256": scope.sha256},
            actual={"n_rows": len(keys)},
        )


def _matrix(
    frame: pd.DataFrame,
    fitted_transforms: Sequence[transforms.FittedTransform],
    features: Sequence[str],
) -> np.ndarray:
    values = frame.loc[:, list(features)].astype("float64")
    for fitted in fitted_transforms:
        if fitted.name == "standardize":
            values = transforms.apply_standardizer(frame, fitted)
        elif fitted.name == "pca":
            return transforms.apply_pca(values, fitted)
        else:  # defensive: serialized artifacts are untrusted until verified
            raise ContractError(
                "candidate carries an unknown learned transform",
                first_bad_key=fitted.name,
                expected=["standardize", "pca"],
                actual=fitted.name,
            )
    return values.to_numpy(dtype="float64")


def fit_candidate(
    training: pd.DataFrame,
    *,
    specification: Mapping[str, Any],
    scope: transforms.FitScope,
    random_state: int,
) -> FittedCandidate:
    """Fit one frozen candidate without reading any validation row."""
    assert_runnable(specification)
    _exact_scope(training, scope)
    features = tuple(str(name) for name in specification["features"])
    missing = [name for name in features if name not in training.columns]
    if missing:
        raise ContractError(
            "candidate training frame is missing a registered feature",
            first_bad_key=missing[0],
            expected=list(features),
            actual=sorted(str(name) for name in training.columns),
        )
    values = training.loc[:, list(features)].astype("float64")
    if not np.isfinite(values.to_numpy()).all():
        raise ContractError(
            "candidate feature matrix contains a non-finite value after imputation",
            first_bad_key=str(specification["config_id"]),
            expected="finite float64 feature matrix",
            actual="NaN or infinity",
        )
    fitted_transforms: list[transforms.FittedTransform] = []
    matrix: np.ndarray
    if bool(specification["standardize"]):
        standardizer = transforms.fit_standardizer(training, features, scope)
        fitted_transforms.append(standardizer)
        standardized = transforms.apply_standardizer(training, standardizer)
        matrix = standardized.to_numpy(dtype="float64")
    else:
        standardized = values
        matrix = values.to_numpy(dtype="float64")
    if str(specification["config_id"]) == "C13":
        keyed = training.loc[:, ["symbol", "trade_date"]].reset_index(drop=True)
        keyed.loc[:, list(features)] = standardized.reset_index(drop=True)
        pca = transforms.fit_pca(
            keyed,
            features,
            scope,
            config_id=transforms.PCA_CONFIG,
            n_components=int(specification["parameters"]["n_components"]),
            random_state=int(random_state),
        )
        fitted_transforms.append(pca)
        matrix = transforms.apply_pca(standardized, pca)
    target = training["y"].astype("float64").to_numpy()
    if not np.isfinite(target).all():
        raise ContractError(
            "candidate training target contains a non-finite value",
            first_bad_key="y",
            expected="finite arithmetic closing gap",
            actual="NaN or infinity",
        )
    estimator = _make_estimator(specification, int(random_state))
    estimator.fit(matrix, target)
    resolved = estimator.get_params(deep=False)
    params = {
        "registered": dict(specification["parameters"]),
        "resolved": dict(resolved),
        "n_fit_rows": int(len(training)),
    }
    return FittedCandidate(
        config_id=str(specification["config_id"]),
        algorithm=str(specification["algorithm"]),
        model_variant=str(specification["model_variant"]),
        feature_set=str(specification["feature_set"]),
        features=features,
        block_id=scope.block_id,
        fit_scope_sha256=scope.sha256,
        random_state=int(random_state),
        estimator=estimator,
        transforms=tuple(fitted_transforms),
        params=params,
    )


def predict_gap(model: FittedCandidate, frame: pd.DataFrame) -> pd.Series:
    missing = [name for name in model.features if name not in frame.columns]
    if missing:
        raise ContractError(
            "candidate prediction frame is missing a registered feature",
            first_bad_key=missing[0],
            expected=list(model.features),
            actual=sorted(str(name) for name in frame.columns),
        )
    matrix = _matrix(frame, model.transforms, model.features)
    prediction = np.asarray(model.estimator.predict(matrix), dtype="float64")
    if prediction.shape != (len(frame),) or not np.isfinite(prediction).all():
        raise ContractError(
            "candidate returned an invalid prediction vector",
            first_bad_key=model.config_id,
            expected={"shape": [len(frame)], "finite": True},
            actual={"shape": list(prediction.shape), "finite": bool(np.isfinite(prediction).all())},
        )
    return pd.Series(prediction, index=frame.index, dtype="float64", name="y_hat")


def serialize_fitted(model: FittedCandidate) -> bytes:
    stream = BytesIO()
    joblib.dump(model, stream, compress=0, protocol=5)
    return stream.getvalue()


def deserialize_fitted(payload: bytes) -> FittedCandidate:
    model = joblib.load(BytesIO(payload))
    if not isinstance(model, FittedCandidate):
        raise ContractError(
            "model artifact is not a fitted M9 candidate",
            first_bad_key="model_artifact",
            expected="FittedCandidate",
            actual=type(model).__name__,
        )
    return model


def serialize_transforms(model: FittedCandidate) -> bytes:
    stream = BytesIO()
    joblib.dump(model.transforms, stream, compress=0, protocol=5)
    return stream.getvalue()
