"""OOF baseline and candidate runners for Task 3 v3 (protocol sections 6-9)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..build import target
from ..build.completeness import FALLBACK_PREVCLOSE, FALLBACK_RW
from ..contracts import sha256_bytes, sha256_canonical
from ..errors import ContractError, LedgerError
from ..govern.ledger import ValidationPermit, assert_permit
from ..schemas import PREDICTION_FRAME, SCORE_FRAME
from ..seeds import derive_seed
from . import baselines, folds, models


@dataclass(frozen=True)
class BaselineRun:
    """Predictions and fitted-baseline evidence for one configuration."""

    predictions: pd.DataFrame
    fits: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class CandidateRun:
    """Predictions, fitted evidence, and serialized M9 block artifacts."""

    predictions: pd.DataFrame
    fits: tuple[Mapping[str, Any], ...]
    model_artifacts: Mapping[str, bytes]
    transform_artifacts: Mapping[str, bytes]


def _one_symbol(frame: pd.DataFrame) -> str:
    symbols = tuple(sorted(str(value) for value in frame["symbol"].unique()))
    if len(symbols) != 1:
        raise ContractError(
            "the M7 runner scores one symbol at a time",
            first_bad_key="symbol",
            expected="one symbol",
            actual=list(symbols),
        )
    return symbols[0]


def _assert_registered_permit(
    permit: ValidationPermit, *, config_id: str, model_variant: str
) -> None:
    """Require the permit to pin the frozen baseline tuple before OOF access."""
    expected_spec = baselines.specification(config_id, model_variant)
    expected_hash = baselines.specification_sha256(config_id, model_variant)
    if (
        permit.config_sha256 != expected_hash
        or permit.feature_set != str(expected_spec["feature_set"])
    ):
        raise LedgerError(
            "validation permit does not pin the requested baseline specification",
            first_bad_key=[config_id, model_variant],
            expected=[expected_hash, expected_spec["feature_set"]],
            actual=[permit.config_sha256, permit.feature_set],
        )


def _assert_candidate_permit(
    permit: ValidationPermit,
    *,
    config_sha256: str,
    feature_set: str,
    config_id: str,
    model_variant: str,
) -> None:
    """Require the permit to pin the resolved symbol-specific candidate."""
    if permit.config_sha256 != config_sha256 or permit.feature_set != feature_set:
        raise LedgerError(
            "validation permit does not pin the requested candidate specification",
            first_bad_key=[config_id, model_variant],
            expected=[config_sha256, feature_set],
            actual=[permit.config_sha256, permit.feature_set],
        )


def _previous_close(frame: pd.DataFrame, dates: set[Any] | None = None) -> dict[Any, Any]:
    """Read only the prior labels needed by layer-3 fallback rows."""
    wanted = set(dates or ())
    if not wanted:
        return {}
    if "P" not in frame.columns:
        raise ContractError(
            "previous-close fallback requires official historical closes",
            first_bad_key="P",
            expected="P[s,t-1] for each layer-3 row",
            actual="missing",
        )
    ordered = frame.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    positions = {day: index for index, day in enumerate(ordered["trade_date"])}
    output: dict[Any, Any] = {}
    for day in wanted:
        position = positions.get(day)
        if position is not None and position > 0:
            output[day] = ordered.at[position - 1, "P"]
    return output


def _prediction_rows(
    evaluation: pd.DataFrame,
    gaps: pd.Series,
    *,
    block: Mapping[str, Any],
    config_id: str,
    model_variant: str,
    run_id: str,
    previous_close: Mapping[Any, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for position, row in enumerate(evaluation.itertuples(index=False)):
        layer = int(row.fallback_layer)
        if layer == 1:
            y_hat = float(gaps.iloc[position])
            price = target.predicted_close(row.L, y_hat)
            flag = ""
        elif layer == 2:
            y_hat = 0.0
            price = target.predicted_close(row.L, y_hat)
            flag = FALLBACK_RW
        elif layer == 3:
            previous = previous_close.get(row.trade_date)
            if previous is None or pd.isna(previous):
                raise ContractError(
                    "previous-close fallback has no prior official close",
                    first_bad_key=[str(row.symbol), str(row.trade_date)],
                    expected="P[s,t-1]",
                    actual="missing",
                )
            price = target.round2(previous, field="previous_close")
            y_hat = float(price - target.as_decimal(row.L, field="L"))
            flag = FALLBACK_PREVCLOSE
        else:
            raise ContractError(
                "prediction row has an unknown fallback layer",
                first_bad_key=[str(row.symbol), str(row.trade_date)],
                expected=[1, 2, 3],
                actual=layer,
            )
        rows.append(
            {
                "symbol": str(row.symbol),
                "trade_date": row.trade_date,
                "config_id": str(config_id),
                "model_variant": str(model_variant),
                "y_hat": float(y_hat),
                "P_hat_raw": float(price),
                "P_hat_snap": float(target.snap_to_tick(price)),
                "fallback_flag": flag,
                "block_id": str(block["block_id"]),
                "run_id": str(run_id),
            }
        )
    return rows


def run_oof_predictions(
    frame: pd.DataFrame,
    fold_section: Mapping[str, Any],
    *,
    config_id: str,
    model_variant: str,
    run_id: str,
    permit: ValidationPermit,
) -> BaselineRun:
    """Fit/predict all 24 blocks without reading validation labels."""
    symbol = _one_symbol(frame)
    variant = str(model_variant).upper()
    assert_permit(
        permit,
        symbol=symbol,
        config_id=config_id,
        model_variant=variant,
        run_id=run_id,
    )
    _assert_registered_permit(permit, config_id=config_id, model_variant=variant)
    blocks = tuple(fold_section.get("fit_blocks") or ())
    if len(blocks) != 24:
        raise ContractError(
            "M7 requires the registered 24 fit blocks",
            gate_id="T10-G4_TIME_SPLIT",
            first_bad_key="fit_blocks",
            expected=24,
            actual=len(blocks),
        )

    evaluations = [folds.prediction_partition(frame, block) for block in blocks]
    layer3_dates = {
        row.trade_date
        for evaluation in evaluations
        for row in evaluation.loc[
            evaluation["fallback_layer"].astype("int64").eq(3)
        ].itertuples(index=False)
    }
    prior = _previous_close(frame, layer3_dates)
    output: list[dict[str, Any]] = []
    fits: list[Mapping[str, Any]] = []
    for block, evaluation in zip(blocks, evaluations):
        if config_id == "C00":
            training = frame.iloc[:0]
            scope = None
        else:
            training = folds.training_partition(frame, block, model_variant=variant)
            scope = folds.fit_scope(frame, block, model_variant=variant)
        model = baselines.fit_baseline(
            training,
            config_id=config_id,
            model_variant=variant,
            scope=scope,
        )
        gaps = baselines.predict_gap(model, evaluation)
        output.extend(
            _prediction_rows(
                evaluation,
                gaps,
                block=block,
                config_id=config_id,
                model_variant=variant,
                run_id=run_id,
                previous_close=prior,
            )
        )
        model_bytes = baselines.serialize_fitted(model)
        fits.append(
            {
                **model.as_dict(),
                "asof_ts": str(block["asof_ts"]),
                "model_sha256": sha256_bytes(model_bytes),
                "params_sha256": sha256_canonical(model.params),
            }
        )

    predictions = pd.DataFrame.from_records(output)
    for column in ("symbol", "config_id", "model_variant", "fallback_flag", "block_id", "run_id"):
        predictions[column] = predictions[column].astype("string")
    for column in ("y_hat", "P_hat_raw", "P_hat_snap"):
        predictions[column] = predictions[column].astype("float64")
    predictions = predictions.sort_values(
        ["symbol", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)
    PREDICTION_FRAME.validate(predictions)
    if len(predictions) != 510:
        raise ContractError(
            "OOF prediction population is incomplete",
            gate_id="T10-G4_TIME_SPLIT",
            first_bad_key=symbol,
            expected=510,
            actual=len(predictions),
        )
    return BaselineRun(predictions=predictions, fits=tuple(fits))


def _shift_training_target(training: pd.DataFrame, positions: int) -> pd.DataFrame:
    """Circular-shift the training target inside one fit block (protocol 10.2).

    Features, row identity and row order are untouched, so the fit scope hash
    still matches and only the *pairing* between features and target is
    destroyed. A circular shift is used rather than a shuffle on purpose: it
    keeps the target's own distribution and serial dependence intact, which
    makes the placebo a harder null than a reshuffle would.
    """
    if positions == 0:
        return training
    shifted = training.copy()
    values = training["y"].to_numpy(dtype="float64")
    shifted["y"] = np.roll(values, positions % len(values) if len(values) else 0)
    return shifted


def _fit_and_predict_blocks(
    frame: pd.DataFrame,
    blocks: Sequence[Mapping[str, Any]],
    *,
    specification: Mapping[str, Any],
    symbol: str,
    config_id: str,
    variant: str,
    run_id: str,
    seed_stage: str,
    target_shift: int = 0,
) -> tuple[
    list[dict[str, Any]], list[Mapping[str, Any]], dict[str, bytes], dict[str, bytes]
]:
    """Refit and predict across every fit block.

    ``target_shift`` is 0 for a real candidate and ``22 * k`` for an NC3
    placebo; both paths share this loop so the control can never drift away
    from the run it is supposed to be controlling.
    """
    evaluations = [folds.prediction_partition(frame, block) for block in blocks]
    layer3_dates = {
        row.trade_date
        for evaluation in evaluations
        for row in evaluation.loc[
            evaluation["fallback_layer"].astype("int64").eq(3)
        ].itertuples(index=False)
    }
    prior = _previous_close(frame, layer3_dates)
    output: list[dict[str, Any]] = []
    fits: list[Mapping[str, Any]] = []
    model_artifacts: dict[str, bytes] = {}
    transform_artifacts: dict[str, bytes] = {}
    for block, evaluation in zip(blocks, evaluations):
        block_id = str(block["block_id"])
        training = folds.training_partition(frame, block, model_variant=variant)
        scope = folds.fit_scope(frame, block, model_variant=variant)
        random_state = derive_seed(symbol, config_id, variant, block_id, seed_stage)
        model = models.fit_candidate(
            _shift_training_target(training, target_shift),
            specification=specification,
            scope=scope,
            random_state=random_state,
        )
        gaps = models.predict_gap(model, evaluation)
        output.extend(
            _prediction_rows(
                evaluation,
                gaps,
                block=block,
                config_id=config_id,
                model_variant=variant,
                run_id=run_id,
                previous_close=prior,
            )
        )
        model_bytes = models.serialize_fitted(model)
        transform_bytes = models.serialize_transforms(model)
        model_artifacts[block_id] = model_bytes
        transform_artifacts[block_id] = transform_bytes
        fits.append(
            {
                **model.as_dict(),
                "asof_ts": str(block["asof_ts"]),
                "model_sha256": sha256_bytes(model_bytes),
                "transform_sha256": sha256_bytes(transform_bytes),
                "params_sha256": sha256_canonical(model.params),
            }
        )
    return output, fits, model_artifacts, transform_artifacts


def run_candidate_oof_predictions(
    frame: pd.DataFrame,
    fold_section: Mapping[str, Any],
    *,
    feature_registry: Any,
    config_id: str,
    model_variant: str,
    run_id: str,
    permit: ValidationPermit,
) -> CandidateRun:
    """Fit and predict one frozen M9 candidate over all 24 OOF blocks."""
    symbol = _one_symbol(frame)
    config_id = str(config_id).upper()
    variant = str(model_variant).upper()
    if config_id not in models.CANDIDATE_REGISTRY:
        raise ContractError(
            "candidate runner accepts only C05-C19",
            first_bad_key=config_id,
            expected=list(models.CANDIDATE_REGISTRY),
            actual=config_id,
        )
    specification = models.specification(
        config_id,
        variant,
        symbol=symbol,
        feature_registry=feature_registry,
    )
    models.assert_runnable(specification)
    specification_hash = models.specification_sha256(
        config_id,
        variant,
        symbol=symbol,
        feature_registry=feature_registry,
    )
    assert_permit(
        permit,
        symbol=symbol,
        config_id=config_id,
        model_variant=variant,
        run_id=run_id,
    )
    _assert_candidate_permit(
        permit,
        config_sha256=specification_hash,
        feature_set=str(specification["feature_set"]),
        config_id=config_id,
        model_variant=variant,
    )
    blocks = tuple(fold_section.get("fit_blocks") or ())
    if len(blocks) != 24:
        raise ContractError(
            "M9 requires the registered 24 fit blocks",
            gate_id="T10-G4_TIME_SPLIT",
            first_bad_key="fit_blocks",
            expected=24,
            actual=len(blocks),
        )

    output, fits, model_artifacts, transform_artifacts = _fit_and_predict_blocks(
        frame,
        blocks,
        specification=specification,
        symbol=symbol,
        config_id=config_id,
        variant=variant,
        run_id=run_id,
        seed_stage="develop",
    )

    predictions = pd.DataFrame.from_records(output)
    for column in (
        "symbol",
        "config_id",
        "model_variant",
        "fallback_flag",
        "block_id",
        "run_id",
    ):
        predictions[column] = predictions[column].astype("string")
    for column in ("y_hat", "P_hat_raw", "P_hat_snap"):
        predictions[column] = predictions[column].astype("float64")
    predictions = predictions.sort_values(
        ["symbol", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)
    PREDICTION_FRAME.validate(predictions)
    if len(predictions) != 510:
        raise ContractError(
            "candidate OOF prediction population is incomplete",
            gate_id="T10-G4_TIME_SPLIT",
            first_bad_key=symbol,
            expected=510,
            actual=len(predictions),
        )
    return CandidateRun(
        predictions=predictions,
        fits=tuple(fits),
        model_artifacts=model_artifacts,
        transform_artifacts=transform_artifacts,
    )


#: One fit block is 22 trading days, so a whole-block shift keeps monthly
#: structure aligned while breaking the day-to-day feature/target pairing.
NC3_SHIFT_UNIT = 22
NC3_SHIFTS: tuple[int, ...] = tuple(range(1, 21))


def run_nc3_placebo(
    frame: pd.DataFrame,
    fold_section: Mapping[str, Any],
    *,
    feature_registry: Any,
    config_id: str,
    model_variant: str,
    shift_k: int,
    run_id: str,
    permit: ValidationPermit,
) -> CandidateRun:
    """Refit the frozen champion against a circular-shifted target (NC3).

    Everything except the training target is the champion's own run: same
    features, same hyperparameters, same 24 fit blocks, same OOF rows. If a
    placebo still clears the protocol 9.1 gate, the measured skill was never
    skill, and the champion is not defensible.
    """
    symbol = _one_symbol(frame)
    config_id = str(config_id).upper()
    variant = str(model_variant).upper()
    if int(shift_k) not in NC3_SHIFTS:
        raise ContractError(
            "NC3 runs only the registered shift set",
            gate_id="NC3_SHIFTED_TARGET",
            first_bad_key="shift_k",
            expected=list(NC3_SHIFTS),
            actual=shift_k,
        )
    if permit.run_role != "negative_control":
        raise LedgerError(
            "an NC3 placebo must be ledgered as a negative control",
            first_bad_key="run_role",
            expected="negative_control",
            actual=permit.run_role,
        )
    specification = models.specification(
        config_id, variant, symbol=symbol, feature_registry=feature_registry
    )
    models.assert_runnable(specification)
    assert_permit(
        permit,
        symbol=symbol,
        config_id=permit.config_id,
        model_variant=variant,
        run_id=run_id,
    )
    blocks = tuple(fold_section.get("fit_blocks") or ())
    if len(blocks) != 24:
        raise ContractError(
            "NC3 requires the registered 24 fit blocks",
            gate_id="T10-G4_TIME_SPLIT",
            first_bad_key="fit_blocks",
            expected=24,
            actual=len(blocks),
        )
    output, fits, model_artifacts, transform_artifacts = _fit_and_predict_blocks(
        frame,
        blocks,
        specification=specification,
        symbol=symbol,
        config_id=config_id,
        variant=variant,
        run_id=run_id,
        seed_stage=f"nc3_shift_{int(shift_k):02d}",
        target_shift=NC3_SHIFT_UNIT * int(shift_k),
    )
    predictions = pd.DataFrame.from_records(output)
    for column in (
        "symbol",
        "config_id",
        "model_variant",
        "fallback_flag",
        "block_id",
        "run_id",
    ):
        predictions[column] = predictions[column].astype("string")
    for column in ("y_hat", "P_hat_raw", "P_hat_snap"):
        predictions[column] = predictions[column].astype("float64")
    predictions = predictions.sort_values(
        ["symbol", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)
    PREDICTION_FRAME.validate(predictions)
    if len(predictions) != 510:
        raise ContractError(
            "NC3 placebo OOF population is incomplete",
            gate_id="NC3_SHIFTED_TARGET",
            first_bad_key=symbol,
            expected=510,
            actual=len(predictions),
        )
    return CandidateRun(
        predictions=predictions,
        fits=tuple(fits),
        model_artifacts=model_artifacts,
        transform_artifacts=transform_artifacts,
    )


def build_row_scores(
    predictions: pd.DataFrame,
    sample: pd.DataFrame,
    fold_section: Mapping[str, Any],
    *,
    permit: ValidationPermit,
    specification_sha256: str | None = None,
    feature_set: str | None = None,
) -> pd.DataFrame:
    """Join labels only after prediction construction and return row errors."""
    PREDICTION_FRAME.validate(predictions)
    identities = predictions.loc[
        :, ["symbol", "config_id", "model_variant", "run_id"]
    ].drop_duplicates()
    if len(identities) != 1:
        raise ContractError(
            "row scoring requires one prediction identity",
            first_bad_key="prediction_identity",
            expected=1,
            actual=int(len(identities)),
        )
    identity = identities.iloc[0]
    assert_permit(
        permit,
        symbol=str(identity["symbol"]),
        config_id=str(identity["config_id"]),
        model_variant=str(identity["model_variant"]),
        run_id=str(identity["run_id"]),
    )
    if specification_sha256 is None and feature_set is None:
        _assert_registered_permit(
            permit,
            config_id=str(identity["config_id"]),
            model_variant=str(identity["model_variant"]),
        )
    elif specification_sha256 is None or feature_set is None:
        raise ContractError(
            "candidate row scoring needs both specification hash and feature set",
            first_bad_key="candidate_permit",
            expected=["specification_sha256", "feature_set"],
            actual={
                "specification_sha256": specification_sha256,
                "feature_set": feature_set,
            },
        )
    else:
        _assert_candidate_permit(
            permit,
            config_sha256=specification_sha256,
            feature_set=feature_set,
            config_id=str(identity["config_id"]),
            model_variant=str(identity["model_variant"]),
        )

    expected = pd.concat(
        [folds.prediction_partition(sample, block) for block in fold_section["fit_blocks"]],
        ignore_index=True,
    )
    expected_keys = set(
        (str(row.symbol), row.trade_date) for row in expected.itertuples(index=False)
    )
    prediction_keys = set(
        (str(row.symbol), row.trade_date) for row in predictions.itertuples(index=False)
    )
    if prediction_keys != expected_keys or len(predictions) != len(expected_keys):
        raise ContractError(
            "prediction keys do not equal the registered OOF population",
            gate_id="T10-G4_TIME_SPLIT",
            first_bad_key="prediction_keys",
            expected=len(expected_keys),
            actual=len(prediction_keys),
        )

    score_metadata = [
        "session_schedule_v",
        "calendar_authority",
        "label_source",
        "feature_history_tier",
        "fallback_layer",
        "tick_band",
        "SHORT_SESSION",
        "DATA_INCOMPLETE",
        "XD_OFFICIAL",
        "XD_UNVERIFIED",
        "XD_UNKNOWN",
        "L_lag_bars",
        "f0c_ca_window_open",
    ]
    labels = sample.loc[
        :, ["symbol", "trade_date", "y", "P", "L", "split_id", *score_metadata]
    ].copy()
    labels["symbol"] = labels["symbol"].astype("string")
    joined = predictions.merge(
        labels,
        on=["symbol", "trade_date"],
        how="left",
        validate="one_to_one",
        sort=False,
    )
    if joined[["y", "P", "L", "split_id", *score_metadata]].isna().any().any():
        raise ContractError(
            "an OOF prediction has no score row",
            gate_id="T10-G5_TARGET_FALLBACK",
            first_bad_key="score_join",
            expected="one label row per prediction key",
            actual="missing",
        )

    blocks = {str(block["block_id"]): block for block in fold_section["fit_blocks"]}
    fold_by_block = {
        str(block["block_id"]): str(block["fold_id"])
        for block in fold_section["fit_blocks"]
    }
    calendar = tuple(
        sorted(
            sample.loc[sample["split_id"].astype(str).eq(folds.S1), "trade_date"].tolist()
        )
    )
    positions = {day: index for index, day in enumerate(calendar)}

    layer3_dates = set(
        joined.loc[
            joined["fallback_flag"].astype(str).eq(FALLBACK_PREVCLOSE), "trade_date"
        ].tolist()
    )
    prior = _previous_close(sample, layer3_dates)
    p_hat_b0: list[float] = []
    staleness: list[int] = []
    ticks: list[float] = []
    for row in joined.itertuples(index=False):
        if str(row.fallback_flag) == FALLBACK_PREVCLOSE:
            previous = prior.get(row.trade_date)
            if previous is None or pd.isna(previous):
                raise ContractError(
                    "B0 previous-close fallback has no prior official close",
                    gate_id="T10-G5_TARGET_FALLBACK",
                    first_bad_key=[str(row.symbol), str(row.trade_date)],
                    expected="P[s,t-1]",
                    actual="missing",
                )
            b0 = target.round2(previous, field="previous_close")
        else:
            b0 = target.predicted_close(row.L, 0.0)
        p_hat_b0.append(float(b0))
        block = blocks[str(row.block_id)]
        train_end = date.fromisoformat(str(block["train_end"]))
        staleness.append(positions[row.trade_date] - positions[train_end])
        ticks.append(float(target.tick_size(row.L)))

    joined["P_hat_B0"] = pd.Series(p_hat_b0, dtype="float64")
    joined["fold_id"] = joined["block_id"].astype(str).map(fold_by_block).astype("string")
    joined["staleness_days"] = pd.Series(staleness, dtype="int64")
    joined["tick"] = pd.Series(ticks, dtype="float64")
    for column in ("y", "P", "L"):
        joined[column] = joined[column].astype("float64")
    joined["error"] = joined["P"] - joined["P_hat_raw"]
    joined["error"] = joined["error"].astype("float64")
    joined["squared_error"] = joined["error"].pow(2).astype("float64")
    joined["absolute_error"] = joined["error"].abs().astype("float64")
    b0_error = joined["P"] - joined["P_hat_B0"]
    joined["b0_squared_error"] = b0_error.pow(2).astype("float64")
    joined["loss_diff_B0"] = (
        joined["squared_error"] - joined["b0_squared_error"]
    ).astype("float64")
    joined["split_id"] = joined["split_id"].astype("string")
    for column in (
        "session_schedule_v",
        "calendar_authority",
        "label_source",
        "feature_history_tier",
        "tick_band",
    ):
        joined[column] = joined[column].astype("string")
    for column in (
        "SHORT_SESSION",
        "DATA_INCOMPLETE",
        "XD_OFFICIAL",
        "XD_UNVERIFIED",
        "XD_UNKNOWN",
    ):
        joined[column] = joined[column].astype("bool")
    for column in ("fallback_layer", "L_lag_bars"):
        joined[column] = joined[column].astype("int64")
    joined["f0c_ca_window_open"] = joined["f0c_ca_window_open"].astype("float64")

    columns = [spec.name for spec in SCORE_FRAME.columns]
    scores = joined.loc[:, columns].sort_values(
        ["symbol", "trade_date"], kind="mergesort"
    ).reset_index(drop=True)
    SCORE_FRAME.validate(scores)
    return scores
