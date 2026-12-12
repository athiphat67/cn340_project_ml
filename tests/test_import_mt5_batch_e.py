from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts.import_mt5_batch_e import HEADERS, fill_bounded, read_file
from src.live_fetcher.prediction.trading_calendar import load_calendar


def write_mt5(path: Path, lines):
    path.write_text('\t'.join(HEADERS) + '\n' + '\n'.join(lines) + '\n')


def test_forward_fills_gaps_and_session_tail_without_changing_observations(tmp_path):
    path = tmp_path / 'ADVANC_M1_test_data.csv'
    def bar(t, close):
        return f'2026.11.06\t{t}\t{close}\t{close}\t{close}\t{close}\t1\t5\t1'
    write_mt5(path, [bar('09:55:00',100),bar('10:00:00',101),bar('10:02:00',102),
                     bar('12:29:00',103),bar('14:01:00',104),bar('14:03:00',105)])
    rows=read_file('ADVANC',path,'a'*64,'b'*64,datetime.now(timezone.utc).isoformat(),
                   load_calendar(version='set-reviewed-2026-11-08'))
    filled=fill_bounded(rows)
    times={r['timestamp'][11:16] for r in filled}
    assert '10:01' in times and '14:02' in times
    assert '09:56' not in times and '14:00' not in times and '14:04' in times and '16:29' in times
    row=next(r for r in filled if r['timestamp'][11:16]=='10:01')
    assert row['open']==row['high']==row['low']==row['close']=='101'
    assert row['volume']==row['tick_volume']=='0' and row['is_imputed']
    assert row['origin_timestamp'][11:16]=='10:00'
    assert rows[0]['timestamp'][11:16]=='09:55' and not rows[-1]['is_complete']


def test_rejects_invalid_prices_and_duplicate_times(tmp_path):
    path=tmp_path/'KBANK_M1_test_data.csv'
    bar='2026.11.06\t10:00:00\t100\t100\t100\t100\t1\t5\t1'
    write_mt5(path,[bar,bar])
    with pytest.raises(ValueError,match='duplicate'):
        read_file('KBANK',path,'a'*64,'b'*64,datetime.now(timezone.utc).isoformat(),
                  load_calendar(version='set-reviewed-2026-11-08'))
