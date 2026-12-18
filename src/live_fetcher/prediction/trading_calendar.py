"""Small, explicit SET trading-calendar reader for prediction scheduling."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
from typing import Any


class CalendarError(ValueError):
    """The calendar is malformed or does not cover the requested year."""


class CalendarUnavailable(CalendarError):
    """No reviewed calendar snapshot exists for the requested year."""


@dataclass(frozen=True)
class SetTradingCalendar:
    market: str
    timezone: str
    source: str
    holidays_by_year: dict[int, frozenset[date]]
    version: str = "set-legacy-2026-v1"

    def _holidays(self, year: int) -> frozenset[date]:
        try:
            return self.holidays_by_year[year]
        except KeyError as error:
            raise CalendarUnavailable(f"SET calendar is unavailable for {year}") from error

    def is_trading_day(self, day: date) -> bool:
        if not isinstance(day, date):
            raise CalendarError("day must be a date")
        holidays = self._holidays(day.year)
        return day.weekday() < 5 and day not in holidays

    def next_trading_day(self, origin: date) -> date:
        if not isinstance(origin, date):
            raise CalendarError("origin must be a date")
        candidate = origin + timedelta(days=1)
        for _ in range(370):
            if self.is_trading_day(candidate):
                return candidate
            candidate += timedelta(days=1)
        raise CalendarError("could not find a SET trading day within one year")


def default_calendar_path() -> Path:
    return Path(__file__).resolve().parents[3] / "configs" / "set_trading_calendar.json"


def _parse_year(raw_year: str, raw: Any) -> tuple[int, frozenset[date]]:
    try:
        year = int(raw_year)
    except (TypeError, ValueError) as error:
        raise CalendarError("calendar year must be an integer") from error
    if not isinstance(raw, dict) or not isinstance(raw.get("closed_dates"), list):
        raise CalendarError(f"calendar entry for {year} is invalid")
    holidays: set[date] = set()
    for value in raw["closed_dates"]:
        try:
            holiday = date.fromisoformat(value)
        except (TypeError, ValueError) as error:
            raise CalendarError(f"invalid SET holiday: {value!r}") from error
        if holiday.year != year:
            raise CalendarError(f"holiday {holiday} is outside calendar year {year}")
        holidays.add(holiday)
    return year, frozenset(holidays)


def load_calendar(path: str | Path | None = None, *, version: str | None = None) -> SetTradingCalendar:
    calendar_path = Path(path) if path else default_calendar_path()
    try:
        payload = json.loads(calendar_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CalendarError(f"cannot read SET calendar: {calendar_path}") from error
    if not isinstance(payload, dict):
        raise CalendarError("SET calendar must be a JSON object")
    if payload.get("market") != "SET" or not payload.get("timezone") or not payload.get("source"):
        raise CalendarError("SET calendar metadata is incomplete")
    selected_version = payload.get("version", "set-legacy-2026-v1")
    selected = payload
    if version is not None and version != selected_version:
        selected = payload.get("versions", {}).get(version)
        if not isinstance(selected, dict):
            raise CalendarUnavailable(f"SET calendar version is unavailable: {version}")
        selected_version = version
    years = selected.get("years")
    if not isinstance(years, dict) or not years:
        raise CalendarError("SET calendar has no year entries")
    parsed = dict(_parse_year(raw_year, raw) for raw_year, raw in years.items())
    return SetTradingCalendar(
        market="SET",
        timezone=str(payload["timezone"]),
        source=str(payload["source"]),
        holidays_by_year=parsed,
        version=selected_version,
    )


def next_set_trading_day(origin: date, *, calendar: SetTradingCalendar | None = None) -> date:
    """Return the next known SET session, failing closed if its year is unknown."""
    return (calendar or load_calendar()).next_trading_day(origin)
