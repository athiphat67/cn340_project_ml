"""Single-process cloud collector and prediction clock (Asia/Bangkok)."""

from __future__ import annotations

from datetime import UTC, datetime, time
import logging
import time as clock_time
from zoneinfo import ZoneInfo

from . import SESSIONS
from .runtime import missing_environment, run_fetch, run_predict
from .trading_calendar import load_calendar


THAI = ZoneInfo("Asia/Bangkok")
LOG = logging.getLogger(__name__)
JOBS = (
    ("intraday-task1", time(15, 46), time(16), "intraday", ("task1",)),
    ("intraday-task2", time(15, 55), time(16), "intraday", ("task2",)),
    ("intraday-task3", time(15, 59), time(16), "intraday", ("task3",)),
    ("next-day", time(17), time(23, 59, 59), "next_day", ("task1", "task2", "task3")),
)


def tick(now: datetime, completed: set[str], *, fetch=run_fetch, predict=run_predict) -> dict:
    """Attempt each due job once; storage keys make a restart safe to repeat."""
    report: dict = {"status": "ok", "jobs": [], "fetch_status": None}
    local = now.astimezone(THAI)
    day = local.date().isoformat()
    if not load_calendar().is_trading_day(local.date()):
        report["status"] = "market_closed"
        return report
    moment = local.time()
    # Score first at 15:59 so a slow provider request cannot consume the deadline.
    for name, start, end, horizon, tasks in JOBS:
        key = f"{day}:{name}"
        if start <= moment < end and key not in completed:
            result = predict(horizons=(horizon,), tasks=tasks)
            report["jobs"].append({"name": name, "status": result["status"],
                                   "rows_created": result["rows_created"],
                                   "slots_already_present": result.get("slots_already_present", 0)})
            if result["rows_created"] + result.get("slots_already_present", 0) == result["expected_slots"]:
                completed.add(key)
            else:
                report["status"] = "error"
                LOG.error("Prediction job incomplete: %s, errors=%s", key, result.get("errors"))
    if any(time.fromisoformat(start) <= moment < time.fromisoformat(end)
           for _, start, end in SESSIONS):
        key = f"{day}:fetch:{local:%H:%M}"
        if key not in completed:
            completed.add(key)  # Do not hammer Oanor repeatedly inside one minute.
            result = fetch()
            report["fetch_status"] = result.get("status")
            if result.get("status") != "ok":
                report["status"] = "error"
                LOG.warning("Fetcher result: %s", result.get("status"))
    return report


def main() -> None:
    invalid = missing_environment(require_endpoint_secret=False)
    if invalid:
        raise SystemExit("Cloud worker configuration is incomplete: " + ", ".join(invalid))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    completed: set[str] = set()
    while True:
        now = datetime.now(UTC)
        if len(completed) > 1000:
            today = now.astimezone(THAI).date().isoformat()
            completed = {item for item in completed if item.startswith(today)}
        try:
            tick(now, completed)
        except Exception:
            LOG.exception("Worker invocation failed; retrying due predictions")
        clock_time.sleep(5)


if __name__ == "__main__":
    main()
