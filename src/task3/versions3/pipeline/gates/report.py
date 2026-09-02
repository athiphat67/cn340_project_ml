"""``gate_report.json`` and the verdict it carries (protocol 10.1-10.3).

A gate never raises. It returns a :class:`GateResult`, the stage writes every
result to ``gate_report.json``, and only then does :func:`assert_all_pass` stop
the run. The order matters: protocol 10.3 requires the failure *evidence* to
survive the failure, and a gate that raised on the spot would leave the run with
nothing to show but a traceback.

Three fields keep the report honest about what was actually checked:

* ``status`` — ``PASS`` / ``FAIL`` / ``NOT_APPLICABLE`` / ``SOFT_STOP``;
* ``coverage`` — ``FULL`` when the gate ran the check protocol 10.1 describes,
  ``M5_SCOPE`` before folds, ``M6_SCOPE`` after folds, ``M7_SCOPE`` for fitted
  baselines, or ``M9_SCOPE`` for candidate models and transforms;
* ``deferred`` — the named parts that could not run yet, with the module that
  brings them. A gate is never allowed to report ``PASS`` for something it did
  not do.

``NOT_APPLICABLE`` is not a pass. It says the gate has no subject yet (there is
no fold table before M6), and :data:`PHASE5_BLOCKING` lists the gates that must
really be ``PASS`` before Phase 5 can close.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from ..errors import GateFailure

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_NOT_APPLICABLE = "NOT_APPLICABLE"
#: A soft stop investigates; it does not invalidate the run (protocol 10.1).
STATUS_SOFT_STOP = "SOFT_STOP"

#: The gate ran what protocol 10.1 describes.
COVERAGE_FULL = "FULL"
#: Only the part that exists before folds (M6) and models (M7) could run.
COVERAGE_M5 = "M5_SCOPE"
#: Registry-level fold and transform scope exists, but fitted model artifacts do not.
COVERAGE_M6 = "M6_SCOPE"
#: Fitted baselines and row-level OOF predictions exist; candidates arrive at M9.
COVERAGE_M7 = "M7_SCOPE"
#: Fitted candidates, learned transforms, and dependent inference exist.
COVERAGE_M9 = "M9_SCOPE"

#: Verdict of a run in which a blocking gate failed (protocol 10.1).
VERDICT_INVALID = "INVALID"
VERDICT_PASS = "PASS"

#: The gates that must be ``PASS`` for both symbols before Phase 5 closes
#: (core_structure section 10, exit criteria of the 5 -> 6 gate).
PHASE5_BLOCKING: tuple[str, ...] = (
    "T10-G0_CONTRACT",
    "T10-G1_CUTOFF",
    "T10-G2_INVARIANCE",
    "T10-G3_FIT_SCOPE",
    "NC1_FORBIDDEN_CANARY",
    "NC2_FUTURE_PERTURBATION",
)

#: Written into an incident record the pipeline cannot fill in by itself.
PENDING_INVESTIGATION = "UNRESOLVED_PENDING_INVESTIGATION"


@dataclass(frozen=True)
class GateCheck:
    """One assertion inside a gate."""

    name: str
    status: str
    expected: Any = None
    actual: Any = None
    first_bad_key: Any = None
    note: str = ""

    @property
    def failed(self) -> bool:
        return self.status == STATUS_FAIL

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "expected": self.expected,
            "actual": self.actual,
            "first_bad_key": self.first_bad_key,
            "note": self.note,
        }


@dataclass(frozen=True)
class GateResult:
    """The outcome of one gate or negative control."""

    gate_id: str
    status: str
    checks: tuple[GateCheck, ...] = ()
    blocking: bool = True
    coverage: str = COVERAGE_FULL
    deferred: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)

    @property
    def failed(self) -> bool:
        return self.status == STATUS_FAIL

    @property
    def failed_checks(self) -> tuple[GateCheck, ...]:
        return tuple(check for check in self.checks if check.failed)

    def as_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "status": self.status,
            "blocking": self.blocking,
            "coverage": self.coverage,
            "deferred": list(self.deferred),
            "checks": [check.as_dict() for check in self.checks],
            "evidence": dict(self.evidence),
        }


def passed(name: str, **fields: Any) -> GateCheck:
    return GateCheck(name=name, status=STATUS_PASS, **fields)


def failed(name: str, **fields: Any) -> GateCheck:
    return GateCheck(name=name, status=STATUS_FAIL, **fields)


def check(condition: bool, name: str, **fields: Any) -> GateCheck:
    """One assertion, written the way the gate reads it."""
    return GateCheck(
        name=name, status=STATUS_PASS if condition else STATUS_FAIL, **fields
    )


def result(
    gate_id: str,
    checks: Sequence[GateCheck],
    *,
    blocking: bool = True,
    coverage: str = COVERAGE_FULL,
    deferred: Sequence[str] = (),
    evidence: Mapping[str, Any] | None = None,
    soft: bool = False,
) -> GateResult:
    """Assemble a gate result; one failed check fails the gate.

    ``soft=True`` marks the correlation audit of protocol 10.1, which stops to
    investigate rather than invalidating the run.
    """
    checks = tuple(checks)
    any_failed = any(item.failed for item in checks)
    if any_failed:
        status = STATUS_SOFT_STOP if soft else STATUS_FAIL
    else:
        status = STATUS_PASS
    return GateResult(
        gate_id=gate_id,
        status=status,
        checks=checks,
        blocking=blocking and not soft,
        coverage=coverage,
        deferred=tuple(deferred),
        evidence=dict(evidence or {}),
    )


def not_applicable(
    gate_id: str, *, reason: str, owner: str, evidence: Mapping[str, Any] | None = None
) -> GateResult:
    """A gate whose subject does not exist yet (protocol 10.3 cadence)."""
    return GateResult(
        gate_id=gate_id,
        status=STATUS_NOT_APPLICABLE,
        checks=(),
        blocking=True,
        coverage=COVERAGE_M5,
        deferred=(f"{reason} ({owner})",),
        evidence=dict(evidence or {}),
    )


def incident_records(
    results: Iterable[GateResult],
    *,
    run_id: str,
    parent_run_id: str | None,
    hashes: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Protocol 10.3 incident records, one per failed check.

    ``root_cause`` and ``disposition`` are left to the investigation on purpose:
    the pipeline knows what broke, not why, and a placeholder that reads like an
    answer is worse than one that reads like a question.

    A soft stop is recorded here too — protocol 10.1 asks for an investigation,
    which needs the same evidence — and carries ``blocking: false`` so that a
    reader can tell an invalid run from one that owes an explanation.
    """
    records: list[dict[str, Any]] = []
    for gate in results:
        for item in gate.failed_checks:
            records.append(
                {
                    "gate_id": gate.gate_id,
                    "check": item.name,
                    "status": gate.status,
                    "blocking": gate.blocking,
                    "run_id": run_id,
                    "parent_run_id": parent_run_id,
                    "first_bad_key": item.first_bad_key,
                    "expected": item.expected,
                    "actual": item.actual,
                    "affected_hashes": dict(hashes),
                    "root_cause": PENDING_INVESTIGATION,
                    "disposition": PENDING_INVESTIGATION,
                    "rerun_lineage": [] if parent_run_id is None else [parent_run_id],
                }
            )
    return records


def build_report(
    *,
    stage: str,
    run_id: str,
    parent_run_id: str | None,
    symbols: Sequence[str],
    results: Sequence[GateResult],
    hashes: Mapping[str, Any],
    metrics_opened: bool = False,
    inherited_phase5: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Assemble ``gate_report.json`` (core_structure section 4).

    ``metrics_opened`` is written as a fact, not as a promise: stage ``audit``
    computes no metric of any model (protocol 12.2), and the report says so
    where a reader will look for it.
    """
    by_id = {gate.gate_id: gate for gate in results}
    if len(by_id) != len(results):
        seen: set[str] = set()
        duplicate = next(
            gate.gate_id for gate in results if gate.gate_id in seen or seen.add(gate.gate_id)
        )
        raise GateFailure(
            "a gate reported twice in one run",
            gate_id=duplicate,
            run_id=run_id,
            first_bad_key=duplicate,
            expected="one result per gate id",
            actual=len(results),
        )
    blocking_failures = sorted(
        gate.gate_id for gate in results if gate.blocking and gate.failed
    )
    inherited = dict(inherited_phase5 or {})
    effective_status = {
        gate_id: by_id[gate_id].status if gate_id in by_id else inherited.get(gate_id)
        for gate_id in PHASE5_BLOCKING
    }
    missing = [gate_id for gate_id, status in effective_status.items() if status is None]
    not_passed = [
        gate_id
        for gate_id in PHASE5_BLOCKING
        if effective_status[gate_id] is not None and effective_status[gate_id] != STATUS_PASS
    ]
    return {
        "stage": stage,
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "symbols": list(symbols),
        "verdict": VERDICT_INVALID if blocking_failures else VERDICT_PASS,
        "blocking_failures": blocking_failures,
        "metrics_opened": bool(metrics_opened),
        "phase5_exit": {
            "required": list(PHASE5_BLOCKING),
            "missing": missing,
            "not_passed": not_passed,
            "status": STATUS_PASS if not (missing or not_passed) else STATUS_FAIL,
            "inherited": {
                gate_id: inherited[gate_id]
                for gate_id in PHASE5_BLOCKING
                if gate_id in inherited and gate_id not in by_id
            },
        },
        "gates": {gate.gate_id: gate.as_dict() for gate in results},
        "incidents": incident_records(
            results, run_id=run_id, parent_run_id=parent_run_id, hashes=hashes
        ),
    }


def assert_all_pass(document: Mapping[str, Any]) -> None:
    """Stop the run when a blocking gate failed (protocol 10.1).

    Called *after* the report is written: a hard gate failure makes the run
    ``INVALID``, and the evidence of why is the point of the record.
    """
    failures = list(document.get("blocking_failures") or [])
    if not failures:
        return
    gate = document["gates"][failures[0]]
    first_failed = next(
        (item for item in gate["checks"] if item["status"] == STATUS_FAIL), None
    )
    raise GateFailure(
        "a blocking leakage gate failed; the run is INVALID before any metric",
        gate_id=failures[0],
        run_id=document.get("run_id"),
        first_bad_key=None if first_failed is None else first_failed["first_bad_key"],
        expected=None if first_failed is None else first_failed["expected"],
        actual=None if first_failed is None else first_failed["actual"],
        context={"blocking_failures": failures, "verdict": document.get("verdict")},
    )
