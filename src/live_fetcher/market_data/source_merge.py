"""Join Pi MT5 history with Yahoo minute bars, one source per symbol and trade date.

Contract ``yahoo_with_mt5_history`` (approved 2026-12-11): a day that has Pi MT5
regular-session bars uses MT5 only; any other day uses Yahoo only. Every record
keeps its real ``source``.

Settrade tail (2026-12-12): Settrade Open API bars, verified against Yahoo before
storage, fill only the minutes after the day's last primary (MT5/Yahoo) bar, so
the ~30-minute Yahoo delay does not cut the end of a round. A day with no primary
bars uses Settrade for the whole day.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping

MERGED_SOURCE = "yahoo_with_mt5_history"
MT5_SOURCE = "pi_securities_mt5"
YAHOO_SOURCE = "yahoo_chart_1m"
SETTRADE_SOURCE = "settrade_open_api_1m"
MEMBER_SOURCES = frozenset({MT5_SOURCE, YAHOO_SOURCE, SETTRADE_SOURCE})
_REGULAR_SESSIONS = frozenset({"morning", "afternoon"})


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def latest_mt5_revisions(records: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Keep the latest received MT5 revision per symbol and bar, across import datasets."""
    latest: dict[tuple[str, datetime], Mapping[str, Any]] = {}
    for record in records:
        key = (record["symbol"], _instant(record["event_start"]))
        rank = (_instant(record["received_at"]), _instant(record["ingested_at"]), str(record["revision_id"]))
        current = latest.get(key)
        if current is None or rank > (_instant(current["received_at"]), _instant(current["ingested_at"]),
                                      str(current["revision_id"])):
            latest[key] = record
    return list(latest.values())


def merge_by_trade_date(mt5: Iterable[Mapping[str, Any]],
                        yahoo: Iterable[Mapping[str, Any]],
                        settrade: Iterable[Mapping[str, Any]] = ()) -> tuple[Mapping[str, Any], ...]:
    """MT5 for days MT5 covers, Yahoo otherwise, then Settrade after the last primary bar."""
    mt5 = latest_mt5_revisions(mt5)
    mt5_days = {(r["symbol"], r["trade_date"]) for r in mt5 if r.get("session") in _REGULAR_SESSIONS}
    chosen = [r for r in mt5 if (r["symbol"], r["trade_date"]) in mt5_days]
    chosen.extend(r for r in yahoo if (r["symbol"], r["trade_date"]) not in mt5_days)
    last_primary: dict[tuple[str, str], datetime] = {}
    for r in chosen:
        key, start = (r["symbol"], r["trade_date"]), _instant(r["event_start"])
        if key not in last_primary or start > last_primary[key]:
            last_primary[key] = start
    chosen.extend(r for r in settrade
                  if (r["symbol"], r["trade_date"]) not in last_primary
                  or _instant(r["event_start"]) > last_primary[(r["symbol"], r["trade_date"])])
    return tuple(sorted(chosen, key=lambda r: (r["symbol"], _instant(r["event_start"]), str(r["source"]))))
