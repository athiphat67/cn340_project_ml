"""Fetch official SET daily history without any database writes."""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.live_fetcher.market_data.set_daily_history import fetch_public_history
from src.live_fetcher.prediction.prediction_schedule import load_round_policy
from src.live_fetcher.prediction.trading_calendar import load_calendar


def main():
    end = date.fromisoformat(sys.argv[1])
    policy = load_round_policy()
    calendar = load_calendar(version=policy.calendar_version)
    expected_latest = end
    while not calendar.is_trading_day(expected_latest):
        expected_latest -= timedelta(days=1)
    for symbol in ('ADVANC', 'KBANK'):
        current = end
        for chunk in range(2):
            start = current - timedelta(days=30)
            for attempt in range(2):
                try:
                    rows = fetch_public_history(symbol, start, current,
                        expected_latest_date=expected_latest if chunk == 0 else None)
                    print(json.dumps({'symbol': symbol, 'rows': rows}, separators=(',', ':')), flush=True)
                    break
                except Exception as error:
                    if attempt == 1 or 'HTTP 403' in str(error) or 'HTTP 429' in str(error):
                        print(json.dumps({'symbol': symbol, 'error': type(error).__name__,
                                          'start': start.isoformat(), 'end': current.isoformat()}), flush=True)
                        break
                    time.sleep(2)
            current = start - timedelta(days=1)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('SET daily fetch failed: ' + type(error).__name__, file=sys.stderr)
        raise SystemExit(1)
