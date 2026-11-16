"""One-shot builder for the point-in-time session-schedule registry.

Kept next to the artifact it writes, because it is not part of any pipeline
stage: the registry changes only when SET publishes a schedule change, and the
change has to be reviewed as a cross-team data/split change (AGENTS.md).

Run from the repository root:

    .venv/bin/python -m src.task3.versions3.registries.build_session_schedule
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..pipeline import paths as pipeline_paths
from ..pipeline.io import writers

REGISTRY_NAME = "session_schedule_registry.json"

DOCUMENT = {
    "registry_version": "task3-v3",
    "protocol_version": "task3-v3",
    "rule": (
        "c_t = min(wall_cutoff, scheduled_close(t) - cutoff_lead_minutes). Both "
        "terms are functions of trade_date and of this artifact, so c_t is known "
        "before day t trades (protocol 4.2 steps 2-3)."
    ),
    "wall_cutoff": "15:59:00",
    "cutoff_lead_minutes": 10,
    "regimes": [
        {
            "session_schedule_v": "A",
            "effective_from": None,
            "effective_to": "2024-03-22",
            "scheduled_close": "16:30:00",
            "as_of": "2017-04-07",
            "source": "SET trading hours (https://www.set.or.th/th/market/information/trading-procedure/trading-hours)",
        },
        {
            "session_schedule_v": "B",
            "effective_from": "2024-03-25",
            "effective_to": None,
            "scheduled_close": "16:30:00",
            "as_of": "2024-03-25",
            "source": "SET trading hours; structural break of protocol 3.6/3.8",
        },
    ],
    "special_sessions": [],
    "special_sessions_status": "NO_POINT_IN_TIME_SOURCE",
    "special_sessions_note": (
        "The project has no advance-published half-day / halt calendar. Until one "
        "is pinned, every observed early close is unscheduled and the day fails "
        "closed (E4, protocol 3.6). Adding an entry here is a cross-team change: "
        "it moves c_t and therefore changes which bars a day may see."
    ),
    "blind_window_check": {
        "checked_on": "2026-09-02",
        "window": {"start": "2026-09-26", "end": "2026-10-25"},
        "why": (
            "A live half-day inside S4_BLIND with no entry here means the model "
            "fails closed and submits the previous close on a real submission "
            "day. That is the only window where the missing half-day calendar "
            "costs anything, so it is checked before deployment."
        ),
        "full_closures_from_I5": ["2026-10-13", "2026-10-16", "2026-10-23"],
        "half_days_found": [],
        "source_status": (
            "UNVERIFIED — the SET holiday API (www.set.or.th/api/cms/v1/holidays) "
            "returns HTTP 403 to this environment and the site is a JS SPA, so "
            "only I5 (full closures) could be read. I5 lists no half-day at all: "
            "it is a full-closure calendar by construction."
        ),
        "residual_action": (
            "Owner re-checks the SET event calendar by hand before 2026-09-26. "
            "If a half-day is announced inside the window, add it to "
            "special_sessions with as_of = the SET announcement date (strictly "
            "before the trade_date; SpecialSession refuses anything later), "
            "rebuild this registry and re-pin it in the frozen config. "
            "If none is announced, this stays empty and no action is needed."
        ),
    },
    "unscheduled_early_close_action": "FAIL_CLOSED",
    "observed_early_closes_pre_seal_diagnostic": {
        "note": (
            "Documentation only. The reader never parses this block; using it to "
            "set c_t would restore the cutoff's dependence on the bars, which is "
            "the leak this registry exists to remove. Both dates are pre-seal "
            "observations from S1_GOLD_DEV."
        ),
        "days": [
            {"trade_date": "2021-03-31", "observed_close": "15:40:00", "symbols": ["ADVANC", "KBANK"]},
            {"trade_date": "2025-03-28", "observed_close": "14:10:00", "symbols": ["ADVANC", "KBANK"]},
        ],
    },
}


def main() -> int:
    root = pipeline_paths.repo_root()
    target = root / "src/task3/versions3/registries" / REGISTRY_NAME
    document = dict(DOCUMENT)
    document["created_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    if target.exists():
        target.unlink()
        writers.sidecar_path(target).unlink(missing_ok=True)
    result = writers.write_json(target, document)
    print(f"{result.path}  sha256={result.sha256}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
