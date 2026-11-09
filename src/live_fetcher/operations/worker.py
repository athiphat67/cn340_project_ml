"""Prediction and slot-manifest clock (Asia/Bangkok)."""

from __future__ import annotations

from datetime import UTC, datetime
import logging
import time as clock_time

from .runtime import missing_environment, observe_prediction_slots, run_predict, two_round_runtime_enabled
from ..prediction.prediction_schedule import THAI, due_jobs, due_rounds, load_round_policy, round_slots_for_date
from ..prediction.trading_calendar import load_calendar


LOG = logging.getLogger(__name__)


def tick(now: datetime, completed: set[str], *, predict=run_predict,
         observe=None, manifest_cache: dict | None = None, round_mode: bool | None = None) -> dict:
    """Attempt each due job once; storage keys make a restart safe to repeat."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("worker clock must be timezone-aware")
    enabled = round_mode if round_mode is not None else two_round_runtime_enabled()
    if enabled:
        return _tick_rounds(now, completed, predict=predict)
    report: dict = {
        "status": "ok", "jobs": [], "slot_manifest": [], "missed_slots": [],
    }
    local = now.astimezone(THAI)
    day = local.date().isoformat()
    if not load_calendar().is_trading_day(local.date()):
        report["status"] = "market_closed"
        return report
    # Score first at 15:59 so a slow provider request cannot consume the deadline.
    manifests: dict[str, dict] = {}
    manifest_cache = manifest_cache if manifest_cache is not None else {}
    for name, horizons, tasks in due_jobs(local):
        key = f"{day}:{name}"
        if key not in completed:
            result = predict(horizons=horizons, tasks=tasks)
            report["jobs"].append({"name": name, "status": result["status"],
                                   "rows_created": result["rows_created"],
                                   "slots_already_present": result.get("slots_already_present", 0)})
            for manifest in result.get("slot_manifest", ()):
                manifests[manifest["target_trade_date"]] = manifest
            if manifests:
                # Runner results are a complete bounded snapshot around this
                # origin date; replace older cache entries instead of growing
                # stale MISSED slots across day rollovers.
                manifest_cache.clear()
                manifest_cache.update(manifests)
            if result["rows_created"] + result.get("slots_already_present", 0) == result["expected_slots"]:
                completed.add(key)
            else:
                report["status"] = "error"
                LOG.error("Prediction job incomplete: %s, errors=%s", key, result.get("errors"))
    # Later ticks keep returning the last storage observation, and refresh it
    # at most once per minute. Every entry carries its observation timestamp.
    if not manifests:
        latest = max((item.get("slot_manifest_observed_at", "") for item in manifest_cache.values()), default="")
        latest_minute = latest[:16]
        current_minute = local.strftime("%Y-%m-%dT%H:%M")
        if observe is None and predict is run_predict:
            observe = observe_prediction_slots
        if observe is not None and latest_minute != current_minute:
            observed = observe(now=local)
            manifest_cache.clear()
            for manifest in observed.get("slot_manifest", ()):
                manifest_cache[manifest["target_trade_date"]] = manifest
    report["slot_manifest"] = [manifest_cache[key] for key in sorted(manifest_cache)]
    missed = [
        slot for manifest in report["slot_manifest"] for slot in manifest.get("slots", ())
        if slot.get("state") == "MISSED"
    ]
    report["missed_slots"] = missed
    if missed:
        LOG.warning("Prediction slots absent after deadline: %s", missed)
    return report


def _tick_rounds(now: datetime, completed: set[str], *, predict) -> dict:
    """Pending/blocked/failed attempts remain due; no legacy jobs run in this mode."""
    local = now.astimezone(THAI)
    policy = load_round_policy()
    slots = round_slots_for_date(local.date(), policy=policy)
    report = {"status": "ok" if slots else "market_closed", "jobs": [], "slots": []}
    for name in due_rounds(local, policy=policy):
        timing = next(item for item in policy.timings if item.name == name)
        if local < datetime.combine(local.date(), timing.inference_start, tzinfo=THAI):
            continue
        key = f"{policy.contract_version}:{local.date()}:{name}"
        if key in completed:
            continue
        result = predict(rounds=(name,))
        report["jobs"].append({"name": name, **result})
        report["slots"].extend(result["slots"])
        # Do not mistake null-output readiness observations for completed work.
        if result["slots"] and all(
            row["execution_status"] == "SUCCEEDED"
            and row.get("persisted") is True
            and row.get("result_availability") == "PERSISTED_ON_TIME"
            for row in result["slots"]
        ):
            completed.add(key)
    return report


def main() -> None:
    invalid = missing_environment(require_endpoint_secret=False)
    if invalid:
        raise SystemExit("Cloud worker configuration is incomplete: " + ", ".join(invalid))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    completed: set[str] = set()
    manifest_cache: dict = {}
    while True:
        now = datetime.now(UTC)
        if len(completed) > 1000:
            today = now.astimezone(THAI).date().isoformat()
            completed = {item for item in completed if item.startswith(today)}
        try:
            tick(now, completed, manifest_cache=manifest_cache)
        except Exception:
            LOG.exception("Worker invocation failed; retrying due predictions")
        clock_time.sleep(5)


if __name__ == "__main__":
    main()
