"""Fail-closed exception taxonomy (core_structure section 11).

Exit codes are part of the stage contract: a stage that cannot honour a pin, a
gate, the search budget, the ledger rule or artifact immutability must raise and
leave no partial artifact behind (protocol 12.2).

Every error carries the fields the incident ledger needs (protocol 10.3):
``gate_id``, ``run_id``, ``first_bad_key``, ``expected``, ``actual``.

``FALLBACK_RW`` and ``FALLBACK_PREVCLOSE`` are row flags (protocol 4.5), not
errors: they must reach the metric panel, never this taxonomy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_UNEXPECTED = 1


def _plain(value: Any) -> Any:
    """Reduce a value to something a JSON ledger record can hold."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    return repr(value)


class Task3Error(Exception):
    """Base class for every deliberate stop in the Task 3 v3 pipeline."""

    exit_code = EXIT_UNEXPECTED

    def __init__(
        self,
        message: str,
        *,
        gate_id: str | None = None,
        run_id: str | None = None,
        first_bad_key: Any = None,
        expected: Any = None,
        actual: Any = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.gate_id = gate_id
        self.run_id = run_id
        self.first_bad_key = first_bad_key
        self.expected = expected
        self.actual = actual
        self.context = dict(context or {})

    def to_record(self) -> dict[str, Any]:
        """Return the incident-ledger record for this error (protocol 10.3)."""
        return {
            "error_type": type(self).__name__,
            "exit_code": self.exit_code,
            "message": self.message,
            "gate_id": self.gate_id,
            "run_id": self.run_id,
            "first_bad_key": _plain(self.first_bad_key),
            "expected": _plain(self.expected),
            "actual": _plain(self.actual),
            "context": _plain(self.context),
        }

    def __str__(self) -> str:
        parts = [self.message]
        for name in ("gate_id", "run_id", "first_bad_key", "expected", "actual"):
            value = getattr(self, name)
            if value is not None:
                parts.append(f"{name}={_plain(value)!r}")
        return " · ".join(parts)


class ContractError(Task3Error):
    """Hash, schema or pin does not match what was declared."""

    exit_code = 2


class SchemaError(ContractError):
    """A frame does not match its declared schema (core_structure section 5)."""


class RuntimeContractError(ContractError):
    """The execution environment does not match protocol 12.1."""


class GateFailure(Task3Error):
    """A leakage gate (T10-G*) or negative control (NC*) did not pass."""

    exit_code = 3


class BudgetError(Task3Error):
    """The per-symbol config budget (KBANK 20 / ADVANC 18) is exhausted."""

    exit_code = 4


class LedgerError(Task3Error):
    """A metric was about to be read without its validation-ledger record."""

    exit_code = 5


class ArtifactExistsError(Task3Error):
    """An artifact path already exists; artifacts are immutable."""

    exit_code = 6


EXIT_CODES: dict[str, int] = {
    "Task3Error": Task3Error.exit_code,
    "ContractError": ContractError.exit_code,
    "SchemaError": SchemaError.exit_code,
    "RuntimeContractError": RuntimeContractError.exit_code,
    "GateFailure": GateFailure.exit_code,
    "BudgetError": BudgetError.exit_code,
    "LedgerError": LedgerError.exit_code,
    "ArtifactExistsError": ArtifactExistsError.exit_code,
}


def exit_code_for(error: BaseException) -> int:
    """Map an exception to the process exit code of the stage contract."""
    if isinstance(error, Task3Error):
        return error.exit_code
    return EXIT_UNEXPECTED
