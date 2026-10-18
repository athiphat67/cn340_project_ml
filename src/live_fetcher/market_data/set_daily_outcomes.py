"""Create append-only evaluation outcomes from completed public SET sessions."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .set_daily_history import SOURCE, fetch_public_history
from ..prediction.prediction_schedule import PRIMARY_SYMBOLS
from ..prediction.trading_calendar import SetTradingCalendar, load_calendar


THAI = ZoneInfo("Asia/Bangkok")
MAX_TARGET_DAYS = 31


def _previous_session(day: date, calendar: SetTradingCalendar) -> date:
    candidate = day - timedelta(days=1)
    for _ in range(370):
        if calendar.is_trading_day(candidate):
            return candidate
        candidate -= timedelta(days=1)
    raise ValueError(f"no prior SET trading session found before {day}")


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() and result > 0 else None


def _validated_history(rows: list[dict[str, Any]], symbol: str) -> dict[date, dict[str, Any]]:
    validated = {}
    for row in rows:
        try:
            day = date.fromisoformat(row["trade_date"])
            retrieved = datetime.fromisoformat(row["retrieved_at"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("SET outcome history has invalid date provenance") from error
        if (
            row.get("source") != SOURCE or row.get("price_basis") != "as_published"
            or row.get("symbol") != symbol or row.get("source_symbol") != symbol
            or not isinstance(row.get("raw_sha256"), str)
            or len(row["raw_sha256"]) != 64
            or any(char not in "0123456789abcdef" for char in row["raw_sha256"])
            or retrieved.tzinfo is None or retrieved.utcoffset() is None
            or _decimal(row.get("close")) is None
        ):
            raise ValueError("SET outcome history failed source, hash, or price validation")
        if day in validated:
            raise ValueError(f"SET outcome history contains duplicate session {day}")
        validated[day] = row
    return validated


def _outcomes_for_symbol(
    rows: list[dict[str, Any]], *, symbol: str, start_date: date, end_date: date,
    fetched_at: datetime, calendar: SetTradingCalendar,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    history = _validated_history(rows, symbol)
    fetched_day = fetched_at.astimezone(THAI).date()
    outcomes = []
    skipped_current = skipped_prior = 0
    for day in sorted(history):
        if not start_date <= day <= end_date or not calendar.is_trading_day(day):
            continue
        row = history[day]
        retrieved = datetime.fromisoformat(row["retrieved_at"].replace("Z", "+00:00"))
        # A past-dated row is not proof of a completed close unless this run fetched it later.
        if day >= fetched_day or retrieved.astimezone(THAI).date() <= day:
            skipped_current += 1
            continue
        if retrieved.astimezone(UTC) > fetched_at.astimezone(UTC):
            raise ValueError("SET outcome row was retrieved after this import's fetch time")
        prior_day = _previous_session(day, calendar)
        prior = history.get(prior_day)
        previous_close = _decimal(prior.get("close")) if prior else None
        if prior is None or previous_close is None:
            skipped_prior += 1
        outcomes.append({
            "symbol": symbol,
            "trade_date": day.isoformat(),
            "close": str(_decimal(row["close"])),
            "previous_close": str(previous_close) if previous_close is not None else None,
            "source": SOURCE,
            "retrieved_at": retrieved.astimezone(UTC).isoformat(),
        })
    return outcomes, {"skipped_current_or_incomplete": skipped_current, "skipped_missing_prior_session": skipped_prior}


def _same_outcome(existing: dict[str, Any], candidate: dict[str, Any]) -> bool:
    return (
        _decimal(existing.get("close")) == _decimal(candidate.get("close"))
        and _decimal(existing.get("previous_close")) == _decimal(candidate.get("previous_close"))
    )


def import_set_daily_outcomes(
    storage: Any, symbols: list[str] | tuple[str, ...], start_date: date, end_date: date, *,
    dry_run: bool = True, browser_factory: Callable[..., Any] | None = None,
    fetched_at: datetime | None = None, calendar: SetTradingCalendar | None = None,
) -> list[dict[str, Any]]:
    """Fetch, validate, and append outcomes; dry-run is the default."""
    if start_date > end_date or (end_date - start_date).days >= MAX_TARGET_DAYS:
        raise ValueError("outcome range must be at most 31 calendar days, inclusive")
    unique_symbols = list(dict.fromkeys(symbols))
    if not unique_symbols or any(symbol not in PRIMARY_SYMBOLS for symbol in unique_symbols):
        raise ValueError("outcome symbols must be ADVANC or KBANK")
    checked_at = fetched_at or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("fetched_at must be timezone-aware")
    trading_calendar = calendar or load_calendar()
    rows_by_symbol = {}
    for symbol in unique_symbols:
        rows = fetch_public_history(
            symbol, start_date, end_date, browser_factory=browser_factory, retrieved_at=checked_at,
        )
        found = {date.fromisoformat(row["trade_date"]) for row in rows}
        target_days = sorted(day for day in found if trading_calendar.is_trading_day(day))
        if target_days:
            previous_day = _previous_session(target_days[0], trading_calendar)
            if previous_day not in found:
                # Fetch the exact calendar predecessor; don't infer a prior close across a gap.
                rows.extend(fetch_public_history(
                    symbol, previous_day, previous_day, browser_factory=browser_factory,
                    retrieved_at=checked_at,
                ))
        rows_by_symbol[symbol] = rows
    candidates: list[dict[str, Any]] = []
    history_rows: list[dict[str, Any]] = []
    reports = []
    for symbol in unique_symbols:
        history_rows.extend(rows_by_symbol[symbol])
        outcomes, skipped = _outcomes_for_symbol(
            rows_by_symbol[symbol], symbol=symbol, start_date=start_date, end_date=end_date,
            fetched_at=checked_at, calendar=trading_calendar,
        )
        candidates.extend(outcomes)
        reports.append({"symbol": symbol, "history_rows": len(rows_by_symbol[symbol]),
                        "eligible_outcomes": len(outcomes), **skipped,
                        "preview": outcomes[:5]})

    new_rows = []
    inserted_by_symbol = {symbol: 0 for symbol in unique_symbols}
    duplicates_by_symbol = {symbol: 0 for symbol in unique_symbols}
    if not dry_run:
        if storage is None:
            raise ValueError("storage is required when applying outcomes")
        existing_by_key = {}
        for symbol in unique_symbols:
            existing = storage.daily_outcomes_in_range(
                symbol, start_date.isoformat(), end_date.isoformat(), source=SOURCE,
            )
            existing_by_key.update({(row["symbol"], row["trade_date"], row["source"]): row for row in existing})
        for row in candidates:
            key = (row["symbol"], row["trade_date"], row["source"])
            prior = existing_by_key.get(key)
            if prior is None:
                new_rows.append(row)
                inserted_by_symbol[row["symbol"]] += 1
            elif _same_outcome(prior, row):
                duplicates_by_symbol[row["symbol"]] += 1
            else:
                raise ValueError(f"conflicting stored SET outcome for {row['symbol']} on {row['trade_date']}")
        # All symbols and conflicts are preflighted before either table is changed.
        storage.upsert_daily_market_history(history_rows)
        storage.insert_daily_outcomes(new_rows)
    for report in reports:
        symbol = report["symbol"]
        report["status"] = "dry_run" if dry_run else "imported"
        report["inserted_outcomes"] = inserted_by_symbol[symbol]
        report["exact_duplicates"] = duplicates_by_symbol[symbol]
    return reports
