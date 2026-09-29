"""Point-in-time input loading and development-window isolation for Task 1 V2."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from ..data import assert_parquet_signature, sha256_file, validate_master_frame
from ..intraday import validate_intraday_frame
from ..market_context import validate_market_context_frame
from .contracts import V2Settings


V2_CONTEXT_CORE = frozenset({"SET", "SET50", "BANK", "ICT"})
V2_CONTEXT_10M_EXTRA = frozenset({"BBL", "KTB", "SCB", "TRUE", "S50F"})


def _validate_v2_intraday(frame: pd.DataFrame, settings: V2Settings) -> pd.DataFrame:
    """Use the legacy validator for 30m and a strict local contract for 10m."""

    if settings.bar_minutes == 30:
        return validate_intraday_frame(frame, timezone=settings.timezone)
    required = {
        "timestamp", "trade_date", "symbol", "source", "source_symbol",
        "market", "currency", "interval", "open", "high", "low", "close",
        "volume", "is_complete", "retrieved_at", "raw_record_id",
    }
    return _validate_v2_bars(
        frame,
        settings=settings,
        required=required,
        key_column="symbol",
        expected_symbols=frozenset({"ADVANC", "KBANK"}),
        allowed_markets=frozenset({"SET"}),
        require_volume=True,
    )


def _validate_v2_context(frame: pd.DataFrame, settings: V2Settings) -> pd.DataFrame:
    if settings.bar_minutes == 30:
        return validate_market_context_frame(frame, timezone=settings.timezone)
    required = {
        "timestamp", "trade_date", "context_symbol", "source", "source_symbol",
        "market", "currency", "interval", "open", "high", "low", "close",
        "volume", "has_volume", "asset_type", "is_complete", "retrieved_at",
        "raw_record_id",
    }
    return _validate_v2_bars(
        frame,
        settings=settings,
        required=required,
        key_column="context_symbol",
        expected_symbols=V2_CONTEXT_CORE | V2_CONTEXT_10M_EXTRA,
        allowed_markets=frozenset({"SET", "TFEX"}),
        require_volume=False,
        expected_interval_minutes=settings.context_bar_minutes,
    )


def _validate_v2_bars(
    frame: pd.DataFrame,
    *,
    settings: V2Settings,
    required: set[str],
    key_column: str,
    expected_symbols: frozenset[str],
    allowed_markets: frozenset[str],
    require_volume: bool,
    expected_interval_minutes: int | None = None,
) -> pd.DataFrame:
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"V2 10m input is missing required columns: {missing}")
    if frame.loc[:, list(required)].isna().any().any():
        raise ValueError("V2 10m required columns cannot contain nulls")
    result = frame.copy()
    result["timestamp"] = pd.to_datetime(result["timestamp"], errors="raise")
    result["retrieved_at"] = pd.to_datetime(result["retrieved_at"], errors="raise", utc=True)
    if result["timestamp"].dt.tz is None:
        raise ValueError("V2 10m timestamps must be timezone-aware")
    result["timestamp"] = result["timestamp"].dt.tz_convert(settings.timezone)
    result["trade_date"] = pd.to_datetime(result["trade_date"], errors="raise").dt.normalize()
    if set(result[key_column].astype(str)) != expected_symbols:
        raise ValueError(f"Unexpected V2 10m {key_column} universe")
    interval_minutes = (
        settings.bar_minutes
        if expected_interval_minutes is None
        else expected_interval_minutes
    )
    if set(result["interval"].astype(str)) != {f"{interval_minutes}m"}:
        raise ValueError("V2 intraday interval does not match bar_minutes")
    if not set(result["market"].astype(str)) <= allowed_markets:
        raise ValueError("V2 10m input contains an unsupported market")
    if set(result["currency"].astype(str)) != {"THB"}:
        raise ValueError("V2 10m input currency must be THB")
    if not result["is_complete"].astype(bool).all():
        raise ValueError("V2 10m input cannot contain incomplete bars")
    local_dates = result["timestamp"].dt.tz_localize(None).dt.normalize()
    if not local_dates.eq(result["trade_date"]).all():
        raise ValueError("V2 10m timestamp date must equal trade_date")
    key = [key_column, "interval", "timestamp"]
    if result.duplicated(key).any() or result["raw_record_id"].duplicated().any():
        raise ValueError("V2 10m input contains duplicate keys")
    numeric_columns = ["open", "high", "low", "close", "volume"]
    numeric = result.loc[:, numeric_columns].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(numeric.to_numpy(dtype=float)).all():
        raise ValueError("V2 10m numeric fields must be finite")
    if (numeric.loc[:, ["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError("V2 10m prices must be positive")
    if require_volume and (numeric["volume"] < 0).any():
        raise ValueError("V2 10m volume cannot be negative")
    valid_range = (
        numeric["low"].le(numeric["open"])
        & numeric["open"].le(numeric["high"])
        & numeric["low"].le(numeric["close"])
        & numeric["close"].le(numeric["high"])
    )
    if not valid_range.all():
        raise ValueError("V2 10m input contains invalid OHLC ranges")
    result.loc[:, numeric_columns] = numeric
    return result.sort_values(key, kind="stable").reset_index(drop=True)


@dataclass(frozen=True)
class InputIdentity:
    path: str
    sha256: str
    rows: int
    start_date: str
    end_date: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class V2Inputs:
    daily: pd.DataFrame
    intraday: pd.DataFrame
    market_context: pd.DataFrame
    identities: dict[str, InputIdentity]


def _validated_inputs(
    *,
    daily_path: Path,
    intraday_path: Path,
    market_context_path: Path,
    settings: V2Settings,
) -> V2Inputs:
    daily_raw, daily_sha, daily_resolved = _read_parquet(daily_path)
    intraday_raw, intraday_sha, intraday_resolved = _read_parquet(intraday_path)
    context_raw, context_sha, context_resolved = _read_parquet(market_context_path)
    daily = validate_master_frame(daily_raw)
    intraday = _validate_v2_intraday(intraday_raw, settings)
    context = _validate_v2_context(context_raw, settings)
    return V2Inputs(
        daily=daily,
        intraday=intraday,
        market_context=context,
        identities={
            "daily": _identity(daily_resolved, daily_sha, daily),
            "intraday": _identity(intraday_resolved, intraday_sha, intraday),
            "market_context": _identity(context_resolved, context_sha, context),
        },
    )


def _read_parquet(path: Path) -> tuple[pd.DataFrame, str, Path]:
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(resolved)
    assert_parquet_signature(resolved)
    return parquet.read_table(resolved).to_pandas(), sha256_file(resolved), resolved


def _identity(path: Path, checksum: str, frame: pd.DataFrame) -> InputIdentity:
    dates = pd.to_datetime(frame["trade_date"], errors="raise")
    return InputIdentity(
        path=str(path),
        sha256=checksum,
        rows=len(frame),
        start_date=dates.min().date().isoformat(),
        end_date=dates.max().date().isoformat(),
    )


def load_v2_inputs(
    *,
    daily_path: Path,
    intraday_path: Path,
    market_context_path: Path,
    settings: V2Settings,
) -> V2Inputs:
    """Load canonical sources while preventing sealed-test rows entering development."""

    inputs = _validated_inputs(
        daily_path=daily_path,
        intraday_path=intraday_path,
        market_context_path=market_context_path,
        settings=settings,
    )
    daily = inputs.daily
    intraday = inputs.intraday
    context = inputs.market_context
    end = settings.development.end_date_exclusive

    # The filter is deliberately applied before target construction or feature
    # analysis. Test rows may exist in the immutable source but cannot enter V2.
    daily = daily[daily["trade_date"] < end].copy()
    intraday = intraday[intraday["trade_date"] < end].copy()
    context = context[context["trade_date"] < end].copy()
    for name, frame in (
        ("daily", daily),
        ("intraday", intraday),
        ("market_context", context),
    ):
        if frame.empty:
            raise ValueError(f"No {name} rows remain before the development boundary")
        if (frame["trade_date"] >= settings.development.sealed_test_start).any():
            raise ValueError(f"Sealed-test {name} rows entered Task 1 V2 development")

    return V2Inputs(
        daily=daily,
        intraday=intraday,
        market_context=context,
        identities={
            name: _identity(Path(inputs.identities[name].path), inputs.identities[name].sha256, frame)
            for name, frame in (
                ("daily", daily),
                ("intraday", intraday),
                ("market_context", context),
            )
        },
    )


def load_v2_prediction_inputs(
    *,
    daily_path: Path,
    intraday_path: Path,
    market_context_path: Path,
    settings: V2Settings,
    trade_date: pd.Timestamp,
) -> V2Inputs:
    """Load validated history through one requested prediction date."""

    inputs = _validated_inputs(
        daily_path=daily_path,
        intraday_path=intraday_path,
        market_context_path=market_context_path,
        settings=settings,
    )
    requested = pd.Timestamp(trade_date).normalize()
    daily = inputs.daily[inputs.daily["trade_date"] < requested].copy()
    intraday = inputs.intraday[inputs.intraday["trade_date"] <= requested].copy()
    context = inputs.market_context[
        inputs.market_context["trade_date"] <= requested
    ].copy()
    if daily.empty or intraday.empty or context.empty:
        raise ValueError("Prediction inputs do not contain sufficient prior history")
    return V2Inputs(daily, intraday, context, inputs.identities)
