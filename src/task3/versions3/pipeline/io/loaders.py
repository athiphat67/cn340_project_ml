"""Readers for the immutable input register I1-I5 (protocol 3.1).

Every loader verifies the SHA-256 pin of the file *before* returning data: a
mismatch stops the run, it never warns (protocol 3.10). Only the Parquet/JSON/CSV
artifacts named in protocol 3.1 may be read — ``secondary_stock/``, the CSV
convenience copies of the 10m contract and any v1/v2 artifact are out of the
universe.

Column selection is defence in depth: the bar loader hands the pipeline only the
columns the protocol allows it to see, so provenance columns banned as features
(03a 5.13) never travel further than this module.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import pyarrow.parquet as pq

from ..config import FrozenConfig
from ..contracts import Pin, verify_pin
from ..errors import ContractError
from ..schemas import BAR_FRAME

#: Symbol of each 10m bar input (protocol 3.1 table).
BAR_INPUT_BY_SYMBOL: dict[str, str] = {"ADVANC": "I1", "KBANK": "I2"}
LABEL_INPUT = "I3"
CA_LEDGER_INPUT = "I4"
HOLIDAY_INPUT = "I5"

#: Columns the pipeline is allowed to see from I1/I2 (protocol 4.2, 4.3).
BAR_COLUMNS: tuple[str, ...] = (
    "symbol",
    "trade_date",
    "timestamp",
    "bar_end",
    "session",
    "open",
    "high",
    "low",
    "close",
)
#: Columns the pipeline is allowed to see from I3. ``close`` is the target
#: :math:`P_{s,t}`; it is joined last, at construction step 8 (protocol 4.2).
LABEL_COLUMNS: tuple[str, ...] = ("symbol", "trade_date", "source", "close")


@dataclass(frozen=True)
class InputHandle:
    """A pinned input file, resolved and verified."""

    name: str
    path: Path
    sha256: str


def resolve_input(config: FrozenConfig, name: str, *, root: Path | None = None) -> Pin:
    if name not in config.inputs:
        raise ContractError(
            "input is not in the immutable register",
            first_bad_key=name,
            expected=sorted(config.inputs),
            actual=name,
        )
    return config.inputs[name]


def verified_path(config: FrozenConfig, name: str, *, root: Path | None = None) -> InputHandle:
    """Resolve one input and assert its pin before anything reads it."""
    pin = resolve_input(config, name, root=root)
    digest = verify_pin(pin, root=root)
    return InputHandle(name=name, path=pin.resolve(root), sha256=digest)


def _handle(
    config: FrozenConfig, name: str, *, root: Path | None = None, verify: bool = True
) -> InputHandle:
    """Resolve an input, verifying its pin unless the caller already did."""
    if verify:
        return verified_path(config, name, root=root)
    pin = resolve_input(config, name)
    return InputHandle(name=name, path=pin.resolve(root), sha256="UNVERIFIED")


def verify_inputs(config: FrozenConfig, *, root: Path | None = None) -> dict[str, str]:
    """Verify I1-I5 and the registries; used as the first step of every stage."""
    return config.verify_pins(root=root)


def bar_input_name(symbol: str) -> str:
    if symbol not in BAR_INPUT_BY_SYMBOL:
        raise ContractError(
            "symbol has no 10m feature source in the input register",
            first_bad_key=symbol,
            expected=sorted(BAR_INPUT_BY_SYMBOL),
            actual=symbol,
        )
    return BAR_INPUT_BY_SYMBOL[symbol]


def _as_date(value: Any) -> date:
    """Normalize to ``datetime.date`` (``pd.Timestamp`` is a ``date`` subclass)."""
    if isinstance(value, date) and not isinstance(value, pd.Timestamp):
        return value
    return pd.Timestamp(value).date()


def load_bars(
    config: FrozenConfig,
    symbol: str,
    *,
    root: Path | None = None,
    max_trade_date: date | None = None,
    min_trade_date: date | None = None,
    verify: bool = True,
) -> pd.DataFrame:
    """Load the 10m bars of one symbol as a validated ``BarFrame``.

    ``max_trade_date`` is the seal guard: a caller that must not read row-level
    values of ``S2_SEALED`` passes the last allowed date and gets nothing after
    it (protocol 3.9).
    """
    name = bar_input_name(symbol)
    handle = _handle(config, name, root=root, verify=verify)
    frame = pq.read_table(handle.path, columns=list(BAR_COLUMNS)).to_pandas()
    frame = frame.loc[frame["symbol"] == symbol]
    if min_trade_date is not None:
        frame = frame.loc[frame["trade_date"] >= _as_date(min_trade_date)]
    if max_trade_date is not None:
        frame = frame.loc[frame["trade_date"] <= _as_date(max_trade_date)]
    frame = frame.sort_values(["trade_date", "bar_end"]).reset_index(drop=True)
    if frame.empty:
        raise ContractError(
            "no bars for symbol in the requested window",
            first_bad_key=symbol,
            expected="at least one bar",
            actual=0,
            context={"input": name, "path": str(handle.path)},
        )
    BAR_FRAME.validate(frame)
    return frame


def trading_dates(
    config: FrozenConfig,
    symbol: str,
    *,
    root: Path | None = None,
    verify: bool = True,
) -> tuple[date, ...]:
    """Return the trading days of a symbol by reading **only** ``trade_date``.

    This is count-only access: it reveals no row-level value, so it is the one
    reader allowed to look past the seal boundary (protocol 3.9, and the same
    rule the EDA scripts follow).
    """
    name = bar_input_name(symbol)
    handle = _handle(config, name, root=root, verify=verify)
    column = pq.read_table(handle.path, columns=["trade_date"]).column("trade_date")
    return tuple(sorted({_as_date(value) for value in column.to_pylist()}))


def load_labels(
    config: FrozenConfig,
    *,
    root: Path | None = None,
    symbols: Iterable[str] | None = None,
    max_trade_date: date | None = None,
    verify: bool = True,
) -> pd.DataFrame:
    """Load the daily official label I3 (the target :math:`P_{s,t}`)."""
    handle = _handle(config, LABEL_INPUT, root=root, verify=verify)
    frame = pq.read_table(handle.path, columns=list(LABEL_COLUMNS)).to_pandas()
    if symbols is not None:
        frame = frame.loc[frame["symbol"].isin(list(symbols))]
    if max_trade_date is not None:
        frame = frame.loc[frame["trade_date"] <= _as_date(max_trade_date)]
    frame = frame.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    duplicated = frame.duplicated(subset=["symbol", "trade_date"])
    if duplicated.any():
        first = frame.loc[duplicated, ["symbol", "trade_date"]].iloc[0].to_dict()
        raise ContractError(
            "label table has duplicate (symbol, trade_date)",
            first_bad_key=first,
            expected="unique (symbol, trade_date)",
            actual=int(duplicated.sum()),
        )
    return frame


def label_dates(
    config: FrozenConfig,
    *,
    root: Path | None = None,
    verify: bool = True,
) -> dict[str, tuple[date, ...]]:
    """Return label coverage per symbol by reading only key columns.

    Existence of an official close is date-level metadata, so this reader may
    look past the seal boundary; the close value itself is never read here.
    """
    handle = _handle(config, LABEL_INPUT, root=root, verify=verify)
    table = pq.read_table(handle.path, columns=["symbol", "trade_date"]).to_pandas()
    return {
        str(symbol): tuple(sorted({_as_date(day) for day in group["trade_date"]}))
        for symbol, group in table.groupby("symbol")
    }


def load_holidays(
    config: FrozenConfig, *, root: Path | None = None, verify: bool = True
) -> tuple[date, ...]:
    """Load the official holiday calendar I5 (``2022-01-03`` onward)."""
    handle = _handle(config, HOLIDAY_INPUT, root=root, verify=verify)
    frame = pd.read_csv(handle.path)
    candidates = ("date", "holiday_date", "trade_date")
    column = next((name for name in candidates if name in frame), None)
    if column is None:
        raise ContractError(
            "holiday calendar has no date column",
            first_bad_key=str(handle.path),
            expected=["date", "holiday_date", "trade_date"],
            actual=sorted(str(name) for name in frame.columns),
        )
    return tuple(sorted({_as_date(value) for value in pd.to_datetime(frame[column])}))


def load_ca_ledger(
    config: FrozenConfig, *, root: Path | None = None, verify: bool = True
) -> dict[str, Any]:
    """Load the corporate-action ledger I4 (XD flags and dividend amounts)."""
    handle = _handle(config, CA_LEDGER_INPUT, root=root, verify=verify)
    payload = json.loads(handle.path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ContractError(
            "corporate-action ledger must be a JSON object",
            first_bad_key=CA_LEDGER_INPUT,
            expected="object",
            actual=type(payload).__name__,
        )
    return payload
