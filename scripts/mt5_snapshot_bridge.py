"""Read closed Pi demo M1 bars through the existing Windows MT5 connector."""
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe_pi_mt5 import Observations

THAI = ZoneInfo('Asia/Bangkok')


def rates(mt5, symbol, timeframe, count, start_env):
    raw_start = os.environ.get(start_env)
    if raw_start:
        start = datetime.fromtimestamp(int(raw_start), UTC)
        # Pi MT5 encodes Bangkok broker-wall bars in the epoch's UTC clock.
        end = datetime.now(UTC) + timedelta(hours=7)
        return mt5.copy_rates_range(symbol, timeframe, start, end)
    return mt5.copy_rates_from_pos(symbol, timeframe, 0, count)


def main():
    import MetaTrader5 as mt5

    path = os.environ.get('MT5_TERMINAL_PATH') or r'C:\Program Files\MetaTrader 5\terminal64.exe'
    if not mt5.initialize(path=path, timeout=30000):
        error = mt5.last_error()
        code = error[0] if isinstance(error, tuple) and error else 'unknown'
        raise RuntimeError(f'MT5 initialization failed; last_error_code={code}')
    try:
        account, terminal = mt5.account_info(), mt5.terminal_info()
        if not account or not terminal or not terminal.connected or account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
            raise RuntimeError('connected demo account required')
        if account.company != 'Pi Securities Public Company Limited':
            raise RuntimeError('connected demo broker is not Pi Securities')
        observer = Observations('broker-wall-bangkok')
        for symbol in ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TTB', 'KKP', 'TISCO'):
            if not mt5.symbol_select(symbol, True):
                raise RuntimeError('required symbol unavailable: ' + symbol)
            minute_rates = rates(mt5, symbol, mt5.TIMEFRAME_M1,
                10000 if symbol in ('ADVANC', 'KBANK') else 2000, 'CN340_MT5_M1_FROM_EPOCH')
            daily_rates = (rates(mt5, symbol, mt5.TIMEFRAME_D1, 121, 'CN340_MT5_D1_FROM_EPOCH')
                           if symbol in ('ADVANC', 'KBANK') else ())
            received = datetime.now(UTC)
            if minute_rates is None or not len(minute_rates):
                raise RuntimeError('no bars: ' + symbol)
            events = observer.observe(symbol, minute_rates, received, 180)
            quality = events[-1]
            if quality.get('invalid_rows') or not quality.get('closed_bars'):
                raise RuntimeError('invalid bars: ' + symbol)
            daily_rows = [{'timestamp_bangkok': datetime.fromtimestamp(int(row['time']), UTC).replace(tzinfo=THAI).isoformat(),
                'bar_end_bangkok': (datetime.fromtimestamp(int(row['time']), UTC).replace(tzinfo=THAI)
                                    + timedelta(days=1)).isoformat(),
                'trade_date': datetime.fromtimestamp(int(row['time']), UTC).date().isoformat(),
                'open': float(row['open']), 'high': float(row['high']), 'low': float(row['low']),
                'close': float(row['close']), 'real_volume': int(row['real_volume']),
                'tick_volume': int(row['tick_volume']), 'spread': int(row['spread']),
                'received_at_utc': received.isoformat()} for row in (daily_rates if daily_rates is not None else ())]
            print(json.dumps({'symbol': symbol, 'received_at': received.isoformat(),
                              'rows': [r for r in events if r['type'] == 'bar_observation'],
                              'daily_rows': daily_rows}), flush=True)
    finally:
        mt5.shutdown()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('MT5 bridge failed: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
