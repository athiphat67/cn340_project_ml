"""Short in-memory activity log for the dashboard's mini terminal.

The Predict page polls ``since(seq)`` while a click runs, so the person sees each
step (Yahoo refresh, each slot, saving) as it happens. Lines live only in this
process and the newest ``MAX_LINES`` are kept; the full evidence stays in the
run logs under ``outputs/local_fallback``.
"""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from datetime import datetime
import itertools
import threading
from typing import Any, Iterator

from ..prediction.prediction_schedule import THAI

MAX_LINES = 300
TASK_NAMES = {"task2": "Direction", "task3": "Close price"}

_lines: deque[dict[str, Any]] = deque(maxlen=MAX_LINES)
_seq = itertools.count(1)
_lock = threading.Lock()
_job = threading.local()


def log(text: str, level: str = "info", *, source: str = "predict") -> int:
    """Add one line; level is info, ok, warn or error. Returns its sequence number."""
    with _lock:
        seq = next(_seq)
        _lines.append({"seq": seq, "at": datetime.now(THAI).strftime("%H:%M:%S"),
                       "level": level, "source": source, "text": str(text)[:300]})
        return seq


def since(seq: int = 0, limit: int = 200) -> dict[str, Any]:
    """Lines newer than ``seq`` (oldest first) and the newest sequence number."""
    with _lock:
        lines = [line for line in _lines if line["seq"] > seq][-limit:]
        last = _lines[-1]["seq"] if _lines else 0
    return {"lines": lines, "last": last}


@contextmanager
def job(name: str) -> Iterator[None]:
    """Mark this thread as running a Predict click, so slot steps are logged."""
    _job.name = name
    try:
        yield
    finally:
        _job.name = None


def active() -> bool:
    return bool(getattr(_job, "name", None))


def slot_label(row: dict[str, Any]) -> str:
    return f"{row.get('symbol')} {TASK_NAMES.get(row.get('task'), row.get('task'))} ({row.get('round')})"


def slot_started(row: dict[str, Any]) -> None:
    if active():
        log(f"{slot_label(row)}: reading inputs and running the model…")


def slot_finished(row: dict[str, Any], seconds: float) -> None:
    if not active():
        return
    output = row.get("output") or {}
    if row.get("inference") == "PASS":
        if "predicted_close" in output:
            value = f"{output['predicted_close']:.2f} THB"
        elif "label" in output:
            probability = output.get("probability_up")
            value = output["label"] + (f" (P(Up) {probability:.2f})" if probability is not None else "")
        else:
            value = "done"
        warning = row.get("warning")
        log(f"{slot_label(row)} -> {value} · {seconds:.1f} s" + (f" · warning: {warning}" if warning else ""),
            "warn" if warning else "ok")
    elif row.get("inference") == "NOT_RUN":
        log(f"{slot_label(row)}: inputs ready · {seconds:.1f} s")
    else:
        log(f"{slot_label(row)}: not predicted · {row.get('reason') or 'blocked'}", "error")


def describe_yahoo(result: dict[str, Any] | None) -> tuple[str, str]:
    """One line for the click-time Yahoo refresh result of ``auto_backfill.refresh_yahoo_now``."""
    if not result:
        return "Yahoo: not refreshed (not today)", "info"
    if result.get("error"):
        return f"Yahoo refresh failed, using stored bars: {result['error']}", "warn"
    if result.get("skipped") == "not_a_trading_day":
        return "Yahoo: market closed today, using stored bars", "info"
    if result.get("skipped") == "still_refreshing":
        return "Yahoo: refresh still running after 25 s, using stored bars", "warn"
    bars = result.get("bars_1m") or {}
    if bars.get("skipped") == "refreshed_recently":
        text = "Yahoo: bars refreshed less than 60 s ago, reusing them"
    else:
        text = f"Yahoo: {bars.get('appended', 0)} new 1-minute bars (from {bars.get('from')})"
    if result.get("external_daily"):
        text += f"; overseas indices refreshed ({result['external_daily'].get('rows', 0)} rows)"
    return text, "info"


def describe_settrade(result: dict[str, Any] | None) -> str:
    if not result or result.get("skipped") == "not_configured" or result.get("settrade_status") == "NOT_CONFIGURED":
        return "Settrade: not configured, skipped"
    if result.get("error"):
        return f"Settrade: failed ({result['error']}), using Yahoo only"
    if result.get("skipped"):
        return f"Settrade: skipped ({result['skipped']})"
    return f"Settrade: {result.get('settrade_status', 'done')}"


def describe_set_web(result: dict[str, Any] | None) -> tuple[str, str]:
    if not result:
        return "SET web: not used", "info"
    if result.get("error"):
        return f"SET web: failed ({result['error']}), using Yahoo only", "warn"
    if result.get("skipped"):
        return f"SET web: skipped ({result['skipped'].replace('_', ' ')})", "info"
    symbols = result.get("symbols") or {}
    bad = [name for name, item in symbols.items() if item.get("status") != "PASS"]
    last = (result.get("last_bar") or "")[11:16]
    text = f"SET web: {result.get('appended', 0)} new bars" + (f", up to {last}" if last else "")
    if bad:
        return f"{text}; not used for {', '.join(bad)}", "warn"
    return text, "info"


def describe_check(label: str, result: dict[str, Any], seconds: float) -> str:
    slots = result.get("slots") or []
    ready = sum(1 for row in slots if row.get("readiness") in ("GOOD", "DEGRADED"))
    return f"Readiness check {label}: {ready}/{len(slots)} ready · {seconds:.1f} s"


def describe_saved(result: dict[str, Any], seconds: float) -> tuple[str, str]:
    slots = result.get("slots") or []
    predicted = sum(1 for row in slots if row.get("inference") == "PASS")
    status = result.get("save_status")
    if status == "SAVED":
        return f"Saved {predicted}/{len(slots)} predictions · total {seconds:.1f} s", "ok" if predicted == len(slots) else "warn"
    return f"{predicted}/{len(slots)} predicted but saving failed: {result.get('save_error')} · {seconds:.1f} s", "error"
