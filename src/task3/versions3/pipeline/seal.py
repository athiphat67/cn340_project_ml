"""The one definition of the seal boundary and of what may cross it.

Protocol 3.9 seals ``S2_SEALED`` (``2025-08-26`` -> ``2026-08-25``). Before this
module the boundary was a constant repeated in ``io/registries.py`` and in
``eda/common.py``, and every reader applied it *after* materialising the whole
file. Two rules replace that:

* **The boundary is a required argument, never a default.** Readers take an
  explicit ``max_trade_date``; there is no call that means "read everything".
* **Crossing it is an act, not an omission.** A reader may only return sealed
  rows when the caller passes :func:`sealed_read` with a written reason, which
  the caller is expected to record in the run manifest (protocol 3.9).

``ACCESS_DATE_LEVEL`` names the one exemption protocol 3.9 grants: counting
``trade_date`` values reveals no row-level value, so the trading-day and
label-coverage readers may look past the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from .errors import ContractError

#: Last date whose row-level values may be read while ``S2_SEALED`` is sealed.
SEAL_BOUNDARY = date(2025, 8, 25)
#: First sealed date (protocol 3.8 ``S2_SEALED.start_date``).
SEAL_START = date(2025, 8, 26)
#: Last sealed date (protocol 3.8 ``S2_SEALED.end_date``).
SEAL_END = date(2026, 8, 25)

#: Counting ``trade_date`` only — the exemption of protocol 3.9.
ACCESS_DATE_LEVEL = "DATE_LEVEL_ONLY_SEALED"
#: Row-level access up to :data:`SEAL_BOUNDARY`.
ACCESS_PRE_SEAL = "PRE_SEAL_ROW_LEVEL"
#: Row-level access into the sealed window; only via :func:`sealed_read`.
ACCESS_SEALED = "SEALED_ROW_LEVEL"


@dataclass(frozen=True)
class SealedAccess:
    """An explicit, reasoned permission to read past :data:`SEAL_BOUNDARY`.

    The pipeline never constructs one implicitly. ``confirm-predict`` builds it
    once, after the champion is frozen, and records ``reason`` and ``approved_by``
    in the run manifest together with the opening timestamp (protocol 3.9).
    """

    reason: str
    approved_by: str
    max_trade_date: date = SEAL_END

    def __post_init__(self) -> None:
        for field in ("reason", "approved_by"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ContractError(
                    "opening the sealed window needs a written reason and approver",
                    first_bad_key=field,
                    expected="a non-empty string",
                    actual=repr(value),
                )
        if not isinstance(self.max_trade_date, date):
            raise ContractError(
                "sealed access needs an explicit last date",
                first_bad_key="max_trade_date",
                expected="datetime.date",
                actual=type(self.max_trade_date).__name__,
            )


def sealed_read(reason: str, approved_by: str, *, max_trade_date: date = SEAL_END) -> SealedAccess:
    """Build the token that lets a reader cross the boundary (protocol 3.9)."""
    return SealedAccess(reason=reason, approved_by=approved_by, max_trade_date=max_trade_date)


def resolve_bound(
    max_trade_date: date | None, sealed: SealedAccess | None, *, reader: str
) -> tuple[date, str]:
    """Return the effective last readable date and the access mode it used.

    Exactly one of ``max_trade_date`` / ``sealed`` may be given. A bare
    ``max_trade_date`` past :data:`SEAL_BOUNDARY` is refused: reaching into the
    sealed window is only ever done through :func:`sealed_read`.
    """
    if sealed is not None:
        if max_trade_date is not None:
            raise ContractError(
                "pass either a pre-seal bound or a sealed-access token, not both",
                first_bad_key=reader,
                expected="one of max_trade_date / sealed",
                actual="both",
            )
        return sealed.max_trade_date, ACCESS_SEALED
    if max_trade_date is None:
        raise ContractError(
            "reader needs an explicit last trade date",
            first_bad_key=reader,
            expected=f"a date <= {SEAL_BOUNDARY.isoformat()}, or a sealed-access token",
            actual="None",
        )
    if max_trade_date > SEAL_BOUNDARY:
        raise ContractError(
            "reading past the seal boundary needs a sealed-access token",
            gate_id="T10-G0_SEAL",
            first_bad_key=reader,
            expected=f"max_trade_date <= {SEAL_BOUNDARY.isoformat()}",
            actual=max_trade_date.isoformat(),
        )
    return max_trade_date, ACCESS_PRE_SEAL


def is_sealed(trade_date: Any) -> bool:
    """Whether a date falls inside the sealed window."""
    day = trade_date if isinstance(trade_date, date) else date.fromisoformat(str(trade_date))
    return day > SEAL_BOUNDARY
