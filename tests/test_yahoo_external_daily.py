import hashlib
import json
import sys

import pandas as pd
import pytest

from scripts import import_yahoo_external_daily as importer
from scripts.import_yahoo_external_daily import SYMBOLS, prepare


def test_prepare_validates_hash_and_quarantines_invalid_ohlc(tmp_path):
    entries = []
    for index, symbol in enumerate(SYMBOLS):
        path = tmp_path / f'{index}.csv'
        path.write_text('Date,Open,High,Low,Close,Volume\n2026-11-06,100,101,99,100,0\n'
                        + ('2026-11-05,100,90,99,100,0\n' if index == 0 else ''))
        entries.append({'symbol': symbol, 'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                        'retrieved_at': '2026-11-09T00:00:00+00:00', 'rows': 2 if index == 0 else 1})
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps({'source': 'yahoo_finance', 'interval': '1d', 'start': '2026-11-01',
                                    'end_exclusive': '2026-11-09', 'files': entries}))
    rows, rejected = prepare(manifest)
    assert len(rows) == 7
    assert rejected == [{'symbol': '^GSPC', 'trade_date': '2026-11-05', 'reason': 'invalid_ohlcv'}]
    (tmp_path / '0.csv').write_text('corrupted')
    with pytest.raises(ValueError, match='hash mismatch'):
        prepare(manifest)


def test_prepare_quarantines_yahoo_partial_daily_rows_without_aborting_run(tmp_path):
    entries = []
    for index, symbol in enumerate(SYMBOLS):
        path = tmp_path / f'{index}.csv'
        rows = '2026-11-06,100,101,99,100,0\n'
        if symbol in {'^N225', '^HSI'}:
            rows += '2026-11-09,101,102,100,,0\n'
        path.write_text('Date,Open,High,Low,Close,Volume\n' + rows)
        entries.append({'symbol': symbol, 'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                        'retrieved_at': '2026-11-10T01:13:00+07:00', 'rows': 2 if symbol in {'^N225', '^HSI'} else 1})
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps({'source': 'yahoo_finance', 'interval': '1d', 'start': '2026-11-01',
                                    'end_exclusive': '2026-11-10', 'files': entries}))

    rows, rejected = prepare(manifest)

    assert len(rows) == 7
    assert rejected == [
        {'symbol': '^N225', 'trade_date': '2026-11-09', 'reason': 'missing_ohlc'},
        {'symbol': '^HSI', 'trade_date': '2026-11-09', 'reason': 'missing_ohlc'},
    ]


def test_verify_readback_requires_matching_receipt_hash_and_values():
    from scripts.import_yahoo_external_daily import verify_readback

    expected = {'symbol': '^GSPC', 'trade_date': '2026-11-06', 'open': 100., 'high': 101.,
        'low': 99., 'close': 100., 'volume': None, 'source': 'yahoo_finance',
        'retrieved_at': '2026-11-09T00:00:00+00:00', 'file_sha256': 'a' * 64}

    class Store:
        rows = []

        def yahoo_external_daily_rows(self, symbols, start, end):
            assert symbols == SYMBOLS
            assert (start, end) == ('2026-11-06', '2026-11-06')
            return self.rows

    store = Store()
    store.rows = [{**expected, 'retrieved_at': '2026-11-09T00:00:00Z'}]
    assert verify_readback(store, [expected]) == 1
    store.rows[0]['close'] = 100.5
    with pytest.raises(RuntimeError, match='yahoo_external_readback_mismatch:1'):
        verify_readback(store, [expected])


def test_download_symbol_retries_transient_failure_with_bounded_backoff():
    class YF:
        def __init__(self):
            self.calls = 0

        def download(self, *_args, **kwargs):
            self.calls += 1
            assert kwargs['interval'] == '1d'
            assert kwargs['auto_adjust'] is False
            if self.calls == 1:
                raise TimeoutError('temporary')
            return pd.DataFrame({'Close': [100.0]}, index=pd.DatetimeIndex(['2026-11-06']))

    yf, sleeps = YF(), []
    frame = importer.download_symbol(yf, '^GSPC', '2026-08-01', '2026-11-10', sleeper=sleeps.append)
    assert not frame.empty
    assert yf.calls == 2
    assert sleeps == [0.5]


def test_download_symbol_does_not_retry_rate_limit():
    class RateLimitError(Exception):
        response = type('Response', (), {'status_code': 429})()

    class YF:
        calls = 0

        def download(self, *_args, **_kwargs):
            self.calls += 1
            raise RateLimitError()

    yf, sleeps = YF(), []
    with pytest.raises(RuntimeError, match='rate_limit'):
        importer.download_symbol(yf, '^GSPC', '2026-08-01', '2026-11-10', sleeper=sleeps.append)
    assert yf.calls == 1
    assert sleeps == []


def test_fetch_run_keeps_successful_symbols_when_one_series_fails(tmp_path, monkeypatch):
    class FakeYF:
        pass

    frame = pd.DataFrame(
        {'Open': [100.], 'High': [101.], 'Low': [99.], 'Close': [100.], 'Volume': [10.]},
        index=pd.DatetimeIndex(['2026-11-06'], name='Date'))
    monkeypatch.setitem(sys.modules, 'yfinance', FakeYF)

    def download(_yf, symbol, _start, _end):
        if symbol == '^IXIC':
            raise RuntimeError('Yahoo daily fetch failed for ^IXIC after 3 attempts (TimeoutError)')
        return frame

    monkeypatch.setattr(importer, 'download_symbol', download)
    manifest = importer.fetch_run(tmp_path, '2026-08-01', '2026-11-10')
    payload = json.loads(manifest.read_text())
    assert {row['symbol'] for row in payload['files']} == set(SYMBOLS) - {'^IXIC'}
    assert payload['failures'] == [{'symbol': '^IXIC', 'error': 'TimeoutError'}]
    rows, rejected = prepare(manifest)
    assert len(rows) == 6
    assert rejected == []
