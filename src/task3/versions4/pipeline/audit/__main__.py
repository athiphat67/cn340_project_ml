"""Audit CLI: ``preflight`` (no rows) and ``run`` (IMPLEMENTATION.md §4.3, §9).

``preflight`` settles the manifest, the snapshot state and Q01 from metadata
alone. ``run`` repeats it and then decodes only what a read plan allows; it
needs an authorisation argument of its own, separate from approving the config.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median, quantiles
from typing import Any

from ..snapshot.spec import SnapshotError
from .ca import CASH_TOLERANCE_THB, RATIO_TOLERANCE_LOG, q10_corporate_actions
from .checks import (AuditState, q02_schema_lineage, q03_timezone_session,
                     q04_keys_order_duplicates, q05_invariants, q06_coverage, q07_origin,
                     q08_label_provenance, q09_common_dates, scan_labels, scan_structure)
from .config import load_config
from .manifest import load_manifest, validate_manifest
from .reader import assert_snapshot_ready, plan_read
from .report import CheckResult, code_state, new_run_dir, write_run

PURPOSES = ("STRUCTURE", "ORIGIN", "LABEL", "CA")
EXIT_STOPPED = 2


def _preflight(config_path: Path) -> tuple[Any, dict, dict, CheckResult]:
    cfg = load_config(config_path)
    manifest = load_manifest(cfg.manifest_path)
    blocker = validate_manifest(cfg, manifest)
    if blocker is not None:
        raise SnapshotError("preflight", blocker.reason_code, detail=blocker.detail)
    blocker = assert_snapshot_ready(cfg.snapshot)
    if blocker is not None:
        raise SnapshotError("preflight", blocker.reason_code, detail=blocker.detail)

    plans: dict[str, Any] = {}
    for purpose in PURPOSES:
        plan = plan_read(cfg, purpose)
        if not hasattr(plan, "units"):
            raise SnapshotError("preflight", plan.reason_code, detail=plan.detail)
        plans[purpose] = plan
    q01 = CheckResult(
        "Q01", {"purposes": {name: plan.proof for name, plan in plans.items()}}, "PASS",
        "BLOCKER", sum(len(plan.units) for plan in plans.values()), 0, (),
        "every read unit proved its symbol, date and cutoff partition from its path before "
        "any decode", ())
    return cfg, manifest, plans, q01


def _percentiles(values: list[float]) -> dict[str, float | None]:
    clean = sorted(value for value in values if value is not None)
    if not clean:
        return {"n": 0, "min": None, "p05": None, "p50": None, "p95": None, "p99": None,
                "max": None}
    cuts = quantiles(clean, n=100, method="inclusive") if len(clean) > 1 else [clean[0]] * 99
    return {"n": len(clean), "min": clean[0], "p05": cuts[4], "p50": median(clean),
            "p95": cuts[94], "p99": cuts[98], "max": clean[-1]}


def _report_md(cfg, state: AuditState, results: list[CheckResult], run_dir: Path) -> str:
    ages = _percentiles([row["origin_age_seconds"] for row in state.ledgers["origins"]])
    bars = _percentiles([row["bars"] for row in state.ledgers["coverage"]])
    gaps = _percentiles([row["interior_missing_minutes"] for row in state.ledgers["coverage"]])
    unknown = sum(1 for row in state.ledgers["ca_ledger"] if row["verdict"] == "XD_UNKNOWN")
    lines = [
        f"# Task 3 v4 — M1 S1 training audit · {run_dir.name}",
        "",
        f"Scope: {cfg.scope} · {cfg.audit_train_start}..{cfg.audit_train_end} inclusive · "
        f"snapshot `{cfg.snapshot.name}`",
        "Validation and the final test were not read. Every number below comes from the "
        "training window only.",
        "",
        "## Check results",
        "",
        "| Check | Status | Severity | Checked | Affected | Blocked by |",
        "|---|---|---|---|---|---|",
    ]
    lines += [f"| {r.check_id} | {r.status} | {r.severity} | {r.checked_count} | "
              f"{r.affected_count} | {','.join(r.blocked_by) or '—'} |" for r in results]
    codes: dict[str, int] = {}
    for row in state.ledgers["issues"]:
        codes[row["reason_code"]] = codes.get(row["reason_code"], 0) + 1
    if codes:
        lines += [
            "",
            "## What blocks M1 today",
            "",
            *[f"- `{code}` × {count}" for code, count in sorted(codes.items())],
            "",
            "`SOURCE_TIMEZONE_ABSENT` is the one that matters: the intraday README records that the "
            "raw CSV carries no timezone metadata, so `source_timezone` is null and "
            "`timezone_verified` attests to a normalisation that was applied, not to a timezone "
            "checked against the source. While Q03 is unsettled, Q06 stays BLOCKED and every Q10 "
            "event stays XD_UNKNOWN.",
            "",
            "What would settle it, either one:",
            "",
            "1. External SET trading-calendar and session evidence for the window.",
            "2. Corroborating the intraday close at the cutoff against the SETSMART daily close for "
            "the same date. IMPLEMENTATION.md §4.3 item 5 forbids joining daily labels into "
            "intraday inside the audit, so this needs the owner to authorise it as its own step.",
        ]
    lines += [
        "",
        "## Coverage and origin (reported, no threshold applied)",
        "",
        f"- symbol-days: {len(state.days)} · bars per day min/p50/p95/max: "
        f"{bars['min']}/{bars['p50']}/{bars['p95']}/{bars['max']}",
        f"- origin_age seconds min/p50/p95/p99/max: {ages['min']}/{ages['p50']}/{ages['p95']}/"
        f"{ages['p99']}/{ages['max']}",
        f"- days with no valid origin: "
        f"{sum(1 for row in state.ledgers['origins'] if row['status'] == 'NO_VALID_ORIGIN')}",
        f"- interior missing minutes per day, p50 {gaps['p50']} / max {gaps['max']}. Read this "
        "with care: with no approved session schedule, the midday break sits inside the observed "
        "span and counts as missing. The number is an upper bound on real gaps, not a measure "
        "of them, which is why Q06 stays BLOCKED behind Q03.",
        "",
        "## Proposed dispositions (for approval, not applied)",
        "",
        *([f"- exclude `{row['trade_date']}` for {row['symbol']}: {row['bars']} bars and no bar "
           f"at or before the cutoff" for row in sorted(
               state.ledgers["coverage"], key=lambda item: item["bars"])[:8]
           if row["bars"] < 60] or ["- none proposed"]),
        "",
        "## Proposals for the owner (S18 item 12) — none of these is applied",
        "",
        f"1. Staleness threshold (S11): propose p99 of origin_age = {ages['p99']} s. "
        "Measured on training only; validation is scored with whatever value is approved.",
        f"2. `min_coverage` (Q06): propose the p05 of bars per day = {bars['p05']}. Interior gaps stay "
        "UNKNOWN_GAP until a session schedule is approved, so this is a floor on observed "
        "bars, not on a session-derived expectation.",
        "3. `label_lag`: neither source carries arrival evidence, so it cannot be measured "
        "here. Under S10 the development stand-in is bar-end availability; the owner has to "
        "approve the value and the disclosure that it is an assumption.",
        f"4. Q10 tolerances: cash cross-check ±{CASH_TOLERANCE_THB} THB, ratio "
        f"{RATIO_TOLERANCE_LOG} in log space. Both are declared, not approved.",
        "",
        "## Corporate actions",
        "",
        f"- events in ledger: {len(state.ledgers['ca_ledger'])} · XD_UNKNOWN: {unknown}",
        f"- non-cash suspects: {len(state.ledgers['ca_ratio_anomalies'])}",
        f"- `prior` semantics per symbol: "
        f"{next((r.scope.get('prior_semantics') for r in results if r.check_id == 'Q10'), None)}. "
        "`PREVIOUS_CLOSE` means the SETSMART cash cross-check is not available from that field, "
        "so §6 step 2 falls back to Yahoo alone rather than reporting a mismatch it cannot "
        "substantiate.",
        "- SET's adjusted series tracks splits and par changes, not cash dividends, so the "
        "adjusted-to-unadjusted ratio is expected to hold flat; every move is a non-cash suspect.",
        "- absence of an event is not evidence of no dividend outside the ledger's coverage.",
        "",
        "## Limits",
        "",
        "- `READY` on the snapshot and `PASS` here are not an M1 acceptance; S16 acceptance "
        "is the owner's decision.",
        "- S0 was not read. An `A2_S0S1` arm needs its own snapshot and approval.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audit", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("preflight", "run"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        if name == "run":
            command.add_argument("--run-authorized-by", required=True,
                                 help="who authorised this run; recorded in the run manifest")
    args = parser.parse_args(argv)

    try:
        cfg, manifest, plans, q01 = _preflight(args.config)
        if args.command == "preflight":
            print("PREFLIGHT PASS · " + " ".join(
                f"{name}={len(plan.units)}" for name, plan in plans.items()))
            return 0

        state = AuditState(cfg=cfg, plans=plans, manifest=manifest)
        results = [q01, q02_schema_lineage(state)]
        scan_structure(state)
        results += [q03_timezone_session(state), q04_keys_order_duplicates(state),
                    q05_invariants(state), q06_coverage(state), q07_origin(state)]
        scan_labels(state)
        results += [q08_label_provenance(state), q09_common_dates(state),
                    q10_corporate_actions(state)]

        run_dir = new_run_dir(cfg.output_root)
        run_manifest = {
            "run_id": run_dir.name,
            "run_authorized_by": args.run_authorized_by,
            "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "protocol_revision": cfg.protocol_revision,
            "scope": cfg.scope,
            "bounds": {"start": cfg.audit_train_start, "end": cfg.audit_train_end,
                       "inclusive": True},
            "config_sha256": cfg.config_sha256,
            "snapshot": str(cfg.snapshot),
            "inputs": [{"role": entry["role"], "path": entry["path"], "sha256": entry["sha256"]}
                       for entry in manifest["inputs"]],
            "code": code_state(),
            "read_plans": {name: plan.proof for name, plan in plans.items()},
        }
        write_run(run_dir, run_manifest, results, dict(state.ledgers),
                  _report_md(cfg, state, results, run_dir))
        failed = [result.check_id for result in results if result.status != "PASS"]
        print(f"AUDIT WRITTEN {run_dir} · checks not PASS: {failed or 'none'}")
        return 0
    except SnapshotError as error:
        print(json.dumps(error.to_record(), sort_keys=True), file=sys.stderr)
        return EXIT_STOPPED


if __name__ == "__main__":
    raise SystemExit(main())
