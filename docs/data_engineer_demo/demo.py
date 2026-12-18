"""Build the offline Data Engineer walkthrough from its bundled JSON data."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo


HERE = Path(__file__).resolve().parent


def load_examples() -> dict:
    payload = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))
    if not payload.get("steps") or not payload.get("scenarios"):
        raise ValueError("examples.json must contain steps and scenarios")
    step_ids = [item["id"] for item in payload["steps"]]
    scenario_ids = [item["id"] for item in payload["scenarios"]]
    if len(step_ids) != len(set(step_ids)) or len(scenario_ids) != len(set(scenario_ids)):
        raise ValueError("step and scenario IDs must be unique")
    for scenario in payload["scenarios"]:
        if set(scenario["state"]) != set(step_ids):
            raise ValueError(f"scenario {scenario['id']} must describe every step")
    feature_counts = {
        round_name: sum(item.get("round") == round_name for item in payload.get("feature_registry", []))
        for round_name in ("morning", "afternoon")
    }
    if feature_counts != {"morning": 14, "afternoon": 24}:
        raise ValueError(f"feature registry must match the pinned primary contracts: {feature_counts}")
    task2_counts = {name: len(payload.get("task2_registry", {}).get(name, [])) for name in ("morning", "afternoon")}
    if task2_counts != {"morning": 7, "afternoon": 43}:
        raise ValueError(f"Task 2 registry must match the pinned input contracts: {task2_counts}")
    trace = payload.get("actual_trace")
    if not isinstance(trace, dict) or trace.get("data_scope") != "local_workbench_experimental":
        raise ValueError("examples.json must identify its bundled evidence as local experimental readback")
    return payload


def _local_json(path: str) -> dict:
    """Read an existing local-workbench view. This helper only issues HTTP GET."""
    with urlopen("http://127.0.0.1:7860" + path, timeout=4) as response:
        value = json.loads(response.read().decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("local workbench returned a non-object response")
    if value.get("data_scope") != "local_workbench_experimental" or value.get("complete") is not True:
        raise ValueError("refusing to bundle data that is not a complete local experimental readback")
    return value


def _pick(record: dict, names: tuple[str, ...]) -> dict:
    return {name: record[name] for name in names if name in record}


def capture_local_evidence(payload: dict, trade_date: str, task: str, symbol: str, round_name: str) -> None:
    """Embed a sanitized read-only snapshot of an already-saved local attempt."""
    filters = urlencode({
        "date": trade_date, "task": task, "symbol": symbol, "round": round_name,
        "page_size": "100",
    })
    slot_response = _local_json(f"/api/rounds?{filters}&view=slots")
    history_response = _local_json(f"/api/rounds?{filters}&view=history")
    slots = slot_response.get("slots", [])
    if not slots:
        raise ValueError(f"no local workbench slot found for {trade_date} {task} {symbol} {round_name}")
    slot = slots[0]
    attempts = history_response.get("attempts", [])
    attempts.sort(key=lambda item: str(item.get("created_at", "")))
    latest = attempts[-1] if attempts else None
    result = (latest or {}).get("result") or {}

    requirement_fields = (
        "kind", "source", "symbols", "interval", "fields", "units", "optional",
        "sessions", "qualities", "min_records", "lookback_days", "price_bases",
        "allow_same_day", "reference_kind",
    )
    diagnostic_fields = (
        "kind", "source", "symbol", "interval", "fields", "status", "optional",
        "min_records", "observed_records", "degraded_records", "imputed_records",
        "latest_event", "latest_receipt", "source_accepted",
        "missing_records_to_minimum", "unaccepted_quality_records", "freshness_reason",
    )
    source_provenance = result.get("source_provenance")
    if not isinstance(source_provenance, dict):
        source_provenance = {}
    model = result.get("model_metadata")
    if not isinstance(model, dict):
        output_meta = (result.get("output") or {}).get("model_metadata")
        model = output_meta if isinstance(output_meta, dict) else {}
    output = result.get("output") or {}
    baseline = model.get("baseline") if isinstance(model.get("baseline"), dict) else {}
    trace = {
        "captured_at": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(timespec="seconds"),
        "source": "GET http://127.0.0.1:7860/api/rounds",
        "data_scope": "local_workbench_experimental",
        "complete": True,
        "slot": _pick(slot, (
            "contract_version", "calendar_version", "trade_date", "symbol", "task", "round",
            "target_definition_id", "preparation_at", "event_cutoff_at", "receipt_cutoff_at",
            "inference_start_at", "deadline_at", "readiness_state", "readiness_reason",
            "input_state", "inference_status", "persistence_status", "deadline_status",
            "result_status", "evaluation_eligibility",
        )),
        "attempt": None,
        "evidence_note": (
            "Persisted local preview evidence only. It is not a canonical LIVE submission. "
            "Raw selected rows and the numeric feature vector were not persisted in this attempt."
        ),
    }
    if latest is not None:
        provenance = {}
        for source, item in source_provenance.items():
            if isinstance(item, dict):
                provenance[source] = {
                    key: value for key, value in item.items()
                    if key in {"count", "symbols", "qualities", "latest_event", "latest_receipt",
                               "latest_trade_date", "substitution"}
                }
        trace["attempt"] = {
            **_pick(latest, ("attempt_id", "run_id", "status", "run_mode", "run_status", "created_at")),
            **_pick(result, (
                "mode", "execution_mode", "execution_started_at", "execution_finished_at",
                "attempt_started_at", "attempt_finished_at", "input_policy", "input_quality",
                "readiness", "freshness", "snapshot", "snapshot_id", "records",
                "input_event_cutoff_at", "input_receipt_cutoff_at", "operational_deadline_at",
                "inference", "fallback_used", "verified_live_eligible", "warning",
            )),
            "release_id": result.get("release_id") or model.get("release_id"),
            "required_inputs": [
                _pick(item, requirement_fields)
                for item in result.get("required_inputs", []) if isinstance(item, dict)
            ],
            "input_diagnostics": [
                _pick(item, diagnostic_fields)
                for item in result.get("input_diagnostics", []) if isinstance(item, dict)
            ],
            "source_provenance": provenance,
            "local_input_read": result.get("local_input_read"),
            "model": {
                **_pick(model, ("release_id", "actual_model", "model_file", "model_file_sha256")),
                "baseline": _pick(baseline, ("definition", "value", "anchor", "inputs",
                                              "event_cutoff_at", "receipt_cutoff_at")),
                "input_path": model.get("input_path", {}),
            },
            "output": _pick(output, ("predicted_close", "prediction_label", "probability_up",
                                     "input_warning", "warning")),
            "actual": None,
            "selection": None,
            "delivery": None,
            "sync": None,
        }
    payload["actual_trace"] = trace


def build_site() -> Path:
    payload = load_examples()
    template = (HERE / "site_template.html").read_text(encoding="utf-8")
    marker = "/* WALKTHROUGH_DATA */ null"
    if template.count(marker) != 1:
        raise ValueError("HTML template must contain exactly one data marker")
    output = HERE / "data_engineer.html"
    embedded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    output.write_text(template.replace(marker, embedded), encoding="utf-8")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", action="store_true", help="generate the standalone HTML")
    parser.add_argument("--list", action="store_true", help="list bundled walkthrough scenarios")
    parser.add_argument(
        "--capture-local",
        metavar="YYYY-MM-DD",
        help="read an already-saved slot from the local workbench using GET only",
    )
    parser.add_argument("--task", choices=("task2", "task3"), default="task3")
    parser.add_argument("--symbol", choices=("ADVANC", "KBANK"), default="ADVANC")
    parser.add_argument("--round", choices=("morning", "afternoon"), default="morning")
    args = parser.parse_args()
    payload = load_examples()
    if args.capture_local:
        try:
            datetime.strptime(args.capture_local, "%Y-%m-%d")
            capture_local_evidence(payload, args.capture_local, args.task, args.symbol, args.round)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            parser.error(f"could not capture local read-only evidence: {error}")
        (HERE / "examples.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"captured local read-only evidence for {args.capture_local} {args.task} {args.symbol} {args.round}")
    if args.list:
        for scenario in payload["scenarios"]:
            print(f"{scenario['id']}: {scenario['name']} — {scenario['summary']}")
    if args.site or not args.list:
        print(build_site())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

