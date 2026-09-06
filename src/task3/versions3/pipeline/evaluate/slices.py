"""Mandatory M8 diagnostic slices (protocol section 8.4)."""

from __future__ import annotations

from typing import Any, Iterable, Sequence

import pandas as pd

from ..errors import ContractError
from ..schemas import SCORE_FRAME
from .metrics import NA_EMPTY, base_metrics

NOT_AVAILABLE = "NOT_AVAILABLE"


def _entry(frame: pd.DataFrame, *, family: str, value: str) -> dict[str, Any]:
    return {"family": family, "value": value, **base_metrics(frame)}


def _unavailable(family: str, reason: str) -> dict[str, Any]:
    return {
        "family": family,
        "value": NOT_AVAILABLE,
        "n": 0,
        "status": NOT_AVAILABLE,
        "rmse_raw": None,
        "mae": None,
        "bias": None,
        "r2_os": None,
        "r2_os_status": NOT_AVAILABLE,
        "reason": reason,
    }


def _categorical(
    scores: pd.DataFrame,
    *,
    family: str,
    column: str,
    values: Iterable[str],
) -> list[dict[str, Any]]:
    text = scores[column].astype(str)
    return [
        _entry(scores.loc[text.eq(value)].copy(), family=family, value=value)
        for value in values
    ]


def _binary(scores: pd.DataFrame, column: str) -> list[dict[str, Any]]:
    values = scores[column].astype(bool)
    return [
        _entry(scores.loc[values].copy(), family=column, value="true"),
        _entry(scores.loc[~values].copy(), family=column, value="false"),
    ]


def mandatory_slices(
    scores: pd.DataFrame,
    *,
    extra_unavailable: Sequence[tuple[str, str]] = (),
) -> list[dict[str, Any]]:
    """Return every pre-registered slice, including empty and unavailable rows."""
    SCORE_FRAME.validate(scores)
    identities = scores.loc[
        :, ["symbol", "config_id", "model_variant", "run_id"]
    ].drop_duplicates()
    if len(identities) != 1:
        raise ContractError(
            "mandatory slices require one score identity",
            first_bad_key="score_identity",
            expected=1,
            actual=int(len(identities)),
        )
    output: list[dict[str, Any]] = [
        _entry(scores.copy(), family="main", value="ALL")
    ]
    output.extend(
        _categorical(
            scores,
            family="fold",
            column="fold_id",
            values=("F1", "F2", "F3"),
        )
    )
    years = tuple(sorted({str(day.year) for day in scores["trade_date"]}))
    year_text = scores["trade_date"].map(lambda value: str(value.year))
    output.extend(
        _entry(scores.loc[year_text.eq(year)].copy(), family="year", value=year)
        for year in years
    )
    output.extend(
        _categorical(
            scores,
            family="session_schedule_v",
            column="session_schedule_v",
            values=("A", "B"),
        )
    )
    output.extend(
        _categorical(
            scores,
            family="calendar_authority",
            column="calendar_authority",
            values=("CALENDAR_OFFICIAL", "CALENDAR_DERIVED"),
        )
    )
    output.extend(
        _categorical(
            scores,
            family="label_source",
            column="label_source",
            values=("setsmart_eod", "yahoo_chart"),
        )
    )
    output.extend(
        _categorical(
            scores,
            family="feature_history_tier",
            column="feature_history_tier",
            values=("GOLD", "MIXED", "SILVER"),
        )
    )
    abnormal_columns = (
        "SHORT_SESSION",
        "DATA_INCOMPLETE",
        "XD_OFFICIAL",
        "XD_UNVERIFIED",
        "XD_UNKNOWN",
    )
    for column in abnormal_columns:
        output.extend(_binary(scores, column))

    abnormal = pd.Series(False, index=scores.index, dtype="bool")
    for column in abnormal_columns:
        abnormal = abnormal | scores[column].astype(bool)
    output.extend(
        (
            _entry(scores.loc[~abnormal].copy(), family="normal_day", value="normal"),
            _entry(scores.loc[abnormal].copy(), family="normal_day", value="abnormal"),
        )
    )
    lag = scores["L_lag_bars"].astype("int64")
    output.extend(
        (
            _entry(scores.loc[lag.eq(0)].copy(), family="L_lag_bars", value="0"),
            _entry(scores.loc[lag.gt(0)].copy(), family="L_lag_bars", value=">0"),
        )
    )
    fallback = scores["fallback_layer"].astype("int64")
    output.extend(
        _entry(scores.loc[fallback.eq(layer)].copy(), family="fallback_layer", value=str(layer))
        for layer in (1, 2, 3)
    )
    tick_bands = tuple(sorted(set(scores["tick_band"].astype(str))))
    output.extend(
        _categorical(
            scores,
            family="tick_band",
            column="tick_band",
            values=tick_bands,
        )
    )
    ca_window = scores["f0c_ca_window_open"].astype("float64")
    output.extend(
        (
            _entry(scores.loc[ca_window.eq(0.0)].copy(), family="f0c_ca_window_open", value="0"),
            _entry(scores.loc[ca_window.eq(1.0)].copy(), family="f0c_ca_window_open", value="1"),
        )
    )
    staleness = scores["staleness_days"].astype("int64")
    buckets = (
        ("23-44", staleness.between(23, 44)),
        ("45-88", staleness.between(45, 88)),
        ("89-176", staleness.between(89, 176)),
        ("177+", staleness.ge(177)),
    )
    output.extend(
        _entry(scores.loc[mask].copy(), family="staleness", value=name)
        for name, mask in buckets
    )
    unavailable = (
        ("XR", "no verified XR ledger column in the score artifact"),
        ("ceiling_floor", "no verified ceiling/floor ledger"),
        ("intraday_halt", "no verified halt/SP ledger"),
        ("imputation_missingness", "row-level imputation masks are not persisted"),
        ("peer_xd_proxy", "F2 is blocked and no peer-XD proxy is available"),
        *extra_unavailable,
    )
    output.extend(_unavailable(family, reason) for family, reason in unavailable)
    if not output or output[0]["status"] == NA_EMPTY:
        raise ContractError(
            "mandatory slices require a non-empty score population",
            first_bad_key="scores",
            expected="> 0 rows",
            actual=0,
        )
    return output
