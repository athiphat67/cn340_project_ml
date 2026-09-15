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
from .checks import (AuditState, corroborate_clock, q02_schema_lineage, q03_timezone_session,
                     q04_keys_order_duplicates, q05_invariants, q06_coverage, q07_origin,
                     q08_label_provenance, q09_common_dates, scan_calendar_evidence,
                     scan_labels, scan_structure)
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
    gaps = _percentiles([row["missing_core_minutes"] for row in state.ledgers["coverage"]])
    accepted = cfg.accepted
    clock = next((r.scope.get("source_clock", {}) for r in results if r.check_id == "Q03"), {})
    clock_lines = [
        f"- source `{source}`: {record['matched_days']}/{record['tested_days']} days match the "
        f"independent daily close within ±{record['tolerance_thb']} THB "
        f"(rate {record['match_rate']}, tested on {', '.join(record['tested_symbols'])}) → "
        f"{'CORROBORATED' if record['corroborated'] else 'NOT CORROBORATED'}"
        for source, record in sorted(clock.items())
    ]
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
    open_codes: dict[str, int] = {}
    settled_codes: dict[str, int] = {}
    for row in state.ledgers["issues"]:
        bucket = settled_codes if row.get("disposition") else open_codes
        bucket[row["reason_code"]] = bucket.get(row["reason_code"], 0) + 1
    lines += [
        "",
        "## Findings",
        "",
        "**Open — nothing decided yet:**",
        "",
        *([f"- `{code}` × {count}" for code, count in sorted(open_codes.items())]
          or ["- none"]),
        "",
        "**Settled — the check fired and the owner has decided:**",
        "",
        *([f"- `{code}` × {count} → {row}"
           for code, count in sorted(settled_codes.items())
           for row in {next(item["disposition"] for item in state.ledgers["issues"]
                            if item["reason_code"] == code and item.get("disposition"))}]
          or ["- none"]),
        "",
        "The raw CSV carries no timezone metadata, so `timezone_verified` attests to a "
        "normalisation rather than to a check against the source. S26 supplies the outside "
        "evidence: the approved session schedule, an independent SETSMART trading calendar, "
        "and the closing price of the day.",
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
        f"- missing minutes inside the approved session, p50 {gaps['p50']} / max {gaps['max']}. "
        "The midday break is no longer counted; what is left is minutes the exchange was open "
        "and no bar arrived. Nothing separates a quiet minute from a feed failure, so short "
        "runs stay UNKNOWN_GAP (S12).",
        f"- days flagged OUTAGE_SUSPECTED: "
        f"{sum(1 for row in state.ledgers['coverage'] if row['gap_class'] == 'OUTAGE_SUSPECTED')}",
        f"- days below the approved `min_coverage`: "
        f"{sum(1 for row in state.ledgers['coverage'] if row['below_min_coverage'])}",
        "",
        "## Dispositions in force (S26, S27)",
        "",
        *([f"- excluded `{row['trade_date']}` for {row['symbol']}: {row['disposition']}"
           for row in state.ledgers["coverage"] if row["status"] == "EXCLUDED"]
          or ["- none excluded outright"]),
        f"- NO_PREDICTION (no origin, no target; bars stay in history): "
        f"{sum(1 for row in state.ledgers['coverage'] if row['status'] == 'NO_PREDICTION')} "
        "symbol-days",
        "",
        "## Clock corroboration (S26 item 3)",
        "",
        *(clock_lines or ["- not run"]),
        "",
        "Symbols without a daily series of their own inherit their feed's verdict. That is an "
        "inference about the feed, not a measurement of those symbols.",
        "",
        "## Values in force and what is still open",
        "",
        f"1. Staleness threshold (S11): **{accepted.staleness_threshold_seconds if accepted else None} s**, "
        f"approved in S26 and read from the registry. Training distribution p99 = {ages['p99']} s, "
        f"max {ages['max']} s.",
        f"2. `min_coverage` (Q06): **{accepted.min_coverage_bars if accepted else None}** bars, "
        f"approved in S26. Training distribution p05 = {bars['p05']}, p50 = {bars['p50']}.",
        f"3. `label_lag`: **{accepted.label_lag if accepted else None} trading day**, approved in "
        "S27 as an assumption under S10, not a measurement. Neither source records an arrival "
        "time, so the M5 report has to say so plainly and the value must be revisited if "
        "arrival evidence appears.",
        f"4. Declared, not approved: Q10 cash cross-check ±{CASH_TOLERANCE_THB} THB, ratio "
        f"{RATIO_TOLERANCE_LOG} in log space, outage run "
        f"{accepted.declared.get('outage_run_minutes') if accepted else None} minutes.",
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
        scan_calendar_evidence(state)
        corroborate_clock(state)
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
