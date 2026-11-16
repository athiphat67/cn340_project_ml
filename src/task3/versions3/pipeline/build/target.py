"""Target, price precision and the tick grid (protocol 4.6, Pred Spec 5).

Three rules of protocol 4.6 are implemented here and nowhere else:

* the target is the **arithmetic gap** :math:`y_{s,t}=P_{s,t}-L_{s,t}` in baht.
  Option (b) of Prediction Specification 4.1 (log return with :math:`L^2`
  weights) is permanently withdrawn, so there is one parameterization and one
  inverse transform for every model and every baseline;
* :math:`L`, :math:`P` and :math:`y` are computed in :class:`decimal.Decimal`.
  The price columns of I1-I3 are ``decimal128(38, 15)``: converting them to
  binary floating point before the subtraction moves the target off the satang
  grid by an amount that is invisible in a print-out and systematic in a metric;
* the label is joined **last** (construction step 8, protocol 4.2).
  :func:`join_label` is therefore the only place in the pipeline that puts
  :math:`P` on a row, and it refuses a frame that already carries a label
  column — a second join is how a leak gets in unnoticed.

The tick grid (Prediction Specification 5) does not touch the submitted price:
the submission is the raw value rounded to two decimals, never snapped. It is
kept because the metric panel reports in tick units and because Prediction Spec
5.2 requires the snapped price as a per-row diagnostic. The band is always
chosen from :math:`L_{s,t}`, which is known before the cutoff — choosing it from
the actual close would be leakage.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd

from ..errors import ContractError

#: Two decimals: the resolution of both the submitted price and the target.
CENT = Decimal("0.01")

#: SET price bands and their tick size (Prediction Spec 5). Each entry is the
#: exclusive upper bound of the band; ``None`` closes the table. The table is
#: applied to a price, never to a symbol: Prediction Spec 5 forbids a per-symbol
#: tick constant because KBANK crosses the 200 baht line inside the sample.
TICK_BANDS: tuple[tuple[Decimal | None, Decimal], ...] = (
    (Decimal("2"), Decimal("0.01")),
    (Decimal("5"), Decimal("0.02")),
    (Decimal("10"), Decimal("0.05")),
    (Decimal("25"), Decimal("0.10")),
    (Decimal("100"), Decimal("0.25")),
    (Decimal("200"), Decimal("0.50")),
    (Decimal("400"), Decimal("1.00")),
    (None, Decimal("2.00")),
)

#: Columns that may only appear on a row after construction step 8.
LABEL_COLUMNS: tuple[str, ...] = ("P", "y", "label_source")


def as_decimal(value: Any, *, field: str = "price") -> Decimal:
    """Convert a pinned price to ``Decimal`` without going through ``float``."""
    if isinstance(value, Decimal):
        return value
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        raise ContractError(
            "price is missing",
            first_bad_key=field,
            expected="a decimal price",
            actual=repr(value),
        )
    if isinstance(value, float):
        raise ContractError(
            "price reached the target as binary floating point",
            first_bad_key=field,
            expected="decimal128 value from I1-I3 (protocol 4.6)",
            actual=repr(value),
        )
    try:
        return Decimal(str(value))
    except InvalidOperation as error:
        raise ContractError(
            "price is not a decimal",
            first_bad_key=field,
            expected="a decimal price",
            actual=repr(value),
        ) from error


def round2(value: Any, *, field: str = "price") -> Decimal:
    """``round_2`` of protocol 4.6, evaluated in decimal arithmetic."""
    return as_decimal(value, field=field).quantize(CENT)


def target_gap(P: Any, L: Any) -> Decimal:
    """``y = round_2(P - L)`` in baht (protocol 4.6)."""
    return round2(as_decimal(P, field="P") - as_decimal(L, field="L"), field="y")


def predicted_close(L: Any, y_hat: Any) -> Decimal:
    """``P_hat = round_2(L + y_hat)`` — the inverse of :func:`target_gap`.

    Every baseline and every model returns to the price through this function,
    so no configuration can be compared on a different parameterization
    (protocol 4.6).
    """
    return round2(as_decimal(L, field="L") + as_decimal(str(y_hat), field="y_hat"))


def tick_size(price: Any) -> Decimal:
    """Tick size of the SET band a price falls in (Prediction Spec 5)."""
    value = as_decimal(price, field="price")
    if value <= 0:
        raise ContractError(
            "tick size is undefined for a non-positive price",
            first_bad_key="price",
            expected="> 0",
            actual=str(value),
        )
    for upper, tick in TICK_BANDS:
        if upper is None or value < upper:
            return tick
    raise ContractError(  # pragma: no cover - the table is closed by (None, ...)
        "price falls outside the tick table",
        first_bad_key="price",
        expected="a band in TICK_BANDS",
        actual=str(value),
    )


def tick_band(price: Any) -> str:
    """Label of the tick band of a row, chosen from ``L`` (Prediction Spec 5.2).

    Metrics in tick units must be reported per band and never averaged across
    bands, so the label travels with the row.
    """
    return f"TICK_{tick_size(price):.2f}"


def snap_to_tick(price: Any) -> Decimal:
    """Nearest point of the tick grid — a diagnostic only (Pred Spec 5.1, 5.2)."""
    value = as_decimal(price, field="price")
    tick = tick_size(value)
    return (value / tick).quantize(Decimal("1")) * tick


def join_label(
    frame: pd.DataFrame, labels: pd.DataFrame, *, symbol: str
) -> pd.DataFrame:
    """Construction step 8: attach ``P``, ``label_source`` and ``y`` (4.2, 4.6).

    ``labels`` is I3 as ``loaders.load_labels`` returns it. Every row must find
    exactly one official close: a row without one is excluded as E1 before it is
    ever built (protocol 3.6), so a miss here is an integrity failure, not a
    reason to drop a row late.
    """
    present = [column for column in LABEL_COLUMNS if column in frame.columns]
    if present:
        raise ContractError(
            "the label was joined before construction step 8",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=present[0],
            expected="no label column before step 8 (protocol 4.2)",
            actual=present,
        )
    if "L" not in frame.columns:
        raise ContractError(
            "cannot build the target without the forecast origin",
            first_bad_key="L",
            expected="L on every row (protocol 4.4)",
            actual=sorted(str(column) for column in frame.columns),
        )

    wanted = labels.loc[labels["symbol"] == symbol, ["trade_date", "source", "close"]]
    lookup = {row.trade_date: row for row in wanted.itertuples(index=False)}

    prices: list[Decimal] = []
    sources: list[str] = []
    gaps: list[Decimal] = []
    for row in frame.itertuples(index=False):
        entry = lookup.get(row.trade_date)
        if entry is None:
            raise ContractError(
                "eligible row has no official close in I3",
                gate_id="E1",
                first_bad_key=str(row.trade_date),
                expected="one label row per eligible (symbol, trade_date)",
                actual="missing",
                context={"symbol": symbol},
            )
        price = as_decimal(entry.close, field="P")
        prices.append(price)
        sources.append(str(entry.source))
        gaps.append(target_gap(price, row.L))

    labelled = frame.copy()
    labelled["P"] = prices
    labelled["label_source"] = pd.array(sources, dtype="string")
    labelled["y"] = gaps
    return labelled
