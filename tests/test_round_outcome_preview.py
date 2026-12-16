from datetime import date, datetime

from src.live_fetcher.operations.round_outcome_preview import preview_outcomes, write_outcomes_with_readback
from src.live_fetcher.prediction.prediction_schedule import THAI


def bar(start, end, *, opening=100., close=101.):
    return dict(symbol='ADVANC', trade_date='2026-11-09', source='pi_securities_mt5', complete=True,
        is_imputed=False, event_start=f'2026-11-09T{start}:00+07:00', event_end=f'2026-11-09T{end}:00+07:00',
        received_at='2026-11-09T12:31:00+07:00', content_hash='a'*64, fields={'open': opening, 'close': close})


def test_morning_mt5_actual_and_reference_become_final_after_d1_crosscheck():
    from src.live_fetcher.dashboard.round_evaluation import validate_round_outcome
    rows = preview_outcomes([bar('10:00', '10:01'), bar('12:29', '12:30')], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI),
        d1_crosschecked_daily=[dict(symbol='ADVANC', trade_date='2026-11-09', source='mt5_1m_derived',
            event_end='2026-11-09T16:36:00+07:00', received_at='2026-11-09T16:41:00+07:00', content_hash='c'*64)])
    target = next(r for r in rows if r['task'] == 'task2' and r['symbol'] == 'ADVANC' and r['round'] == 'morning')
    assert target['actual_value'] == 101 and target['reference_value'] == 100
    assert target['status'] == 'READY' and target['reason'] == 'validated_final_candidate'
    assert target['outcome']['provenance']['finality_evidence']['event_end'] == '2026-11-09T16:36:00+07:00'
    assert validate_round_outcome(target['outcome'])[1] is None
    task3 = next(r for r in rows if r['task'] == 'task3' and r['symbol'] == 'ADVANC' and r['round'] == 'morning')
    assert task3['status'] == 'READY' and validate_round_outcome(task3['outcome'])[1] is None
    assert all(r['reason'] == 'actual_not_available' for r in rows if r['round'] == 'afternoon')


def test_missing_exact_morning_reference_is_not_substituted():
    rows = preview_outcomes([bar('10:01', '10:02'), bar('12:29', '12:30')], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI),
        d1_crosschecked_daily=[dict(symbol='ADVANC', trade_date='2026-11-09', source='mt5_1m_derived',
            event_end='2026-11-09T16:40:00+07:00', received_at='2026-11-09T16:41:00+07:00', content_hash='c'*64)])
    target = next(r for r in rows if r['task'] == 'task2' and r['symbol'] == 'ADVANC' and r['round'] == 'morning')
    assert target['reason'] == 'reference_or_coverage_missing'


def test_morning_outcome_uses_latest_received_revision_for_close_and_reference():
    older_open = {**bar('10:00', '10:01', opening=100., close=100.),
        'received_at': '2026-11-09T10:02:00+07:00', 'ingested_at': '2026-11-09T10:03:00+07:00'}
    newer_open = {**bar('10:00', '10:01', opening=101., close=101.),
        'received_at': '2026-11-09T10:04:00+07:00', 'ingested_at': '2026-11-09T10:05:00+07:00'}
    older_close = {**bar('12:29', '12:30', opening=110., close=110.),
        'received_at': '2026-11-09T12:31:00+07:00', 'ingested_at': '2026-11-09T12:32:00+07:00'}
    newer_close = {**bar('12:29', '12:30', opening=111., close=111.),
        'received_at': '2026-11-09T12:40:00+07:00', 'ingested_at': '2026-11-09T12:41:00+07:00'}
    proof = dict(symbol='ADVANC', trade_date='2026-11-09', source='mt5_1m_derived',
        event_end='2026-11-09T16:40:00+07:00', received_at='2026-11-09T16:41:00+07:00',
        content_hash='c'*64)
    rows = preview_outcomes([older_open, newer_open, older_close, newer_close], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI), d1_crosschecked_daily=[proof])
    task2 = next(r for r in rows if r['task'] == 'task2' and r['symbol'] == 'ADVANC' and r['round'] == 'morning')
    task3 = next(r for r in rows if r['task'] == 'task3' and r['symbol'] == 'ADVANC' and r['round'] == 'morning')
    assert task2['status'] == 'READY' and task2['reference_value'] == 101
    assert task3['status'] == 'READY' and task3['actual_value'] == 111


def test_morning_candidate_is_not_final_before_daily_close_crosscheck():
    rows = preview_outcomes([bar('10:00', '10:01'), bar('12:29', '12:30')], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 13, tzinfo=THAI))
    target = next(r for r in rows if r['task'] == 'task3' and r['symbol'] == 'ADVANC' and r['round'] == 'morning')
    assert target['status'] == 'PRELIMINARY'
    assert target['reason'] == 'official_finality_pending'
    assert target['evidence']['provenance']['finality'] == 'provisional'
    classification = next(r for r in rows if r['task'] == 'task2' and r['symbol'] == 'ADVANC'
                          and r['round'] == 'morning')
    assert classification['status'] == 'PRELIMINARY'
    assert classification['reference_source'] == 'pi_securities_mt5'
    assert classification['evidence']['provenance']['reference_source'] == 'pi_securities_mt5'
    assert classification['evidence']['provenance']['reference_bar_start'] == '2026-11-09T10:00:00+07:00'
    assert classification['evidence']['provenance']['reference_content_hash'] == 'a' * 64


def test_same_day_daily_close_requires_a_post_close_receipt():
    daily = [dict(symbol='ADVANC', trade_date='2026-11-09', source='set_web_daily',
                  received_at='2026-11-09T16:20:00+07:00', content_hash='b'*64, fields={'close': 100.})]
    rows = preview_outcomes([bar('10:00', '10:01')], daily, date(2026, 11, 9),
                            datetime(2026, 11, 9, 17, tzinfo=THAI))
    target = next(r for r in rows if r['task'] == 'task3' and r['symbol'] == 'ADVANC' and r['round'] == 'afternoon')
    assert target['reason'] == 'actual_not_available'


def test_official_same_day_set_close_supersedes_mt5_preliminary():
    d1 = dict(symbol='ADVANC', trade_date='2026-11-09', source='mt5_1m_derived',
        event_end='2026-11-09T16:40:00+07:00', received_at='2026-11-09T16:41:00+07:00',
        content_hash='c'*64, fields={'close': 100.})
    official = dict(symbol='ADVANC', trade_date='2026-11-09', source='set_web_daily',
        received_at='2026-11-09T17:00:00+07:00', content_hash='b'*64, fields={'close': 101.})
    rows = preview_outcomes([bar('13:55', '13:56'), bar('16:35', '16:36', close=103.)], [official], date(2026, 11, 9),
        datetime(2026, 11, 9, 17, 30, tzinfo=THAI), d1_crosschecked_daily=[d1])
    target = next(r for r in rows if r['task'] == 'task3' and r['symbol'] == 'ADVANC' and r['round'] == 'afternoon')
    assert target['status'] == 'READY' and target['actual_source'] == 'set_web_daily'
    assert target['actual_value'] == 101 and target['outcome']['provenance']['finality'] == 'final'


def test_afternoon_mt5_1635_bar_is_preliminary_without_d1_crosscheck():
    reference = {**bar('13:55', '13:56', opening=101., close=101.),
        'received_at': '2026-11-09T13:57:00+07:00'}
    early_revision = {**bar('16:35', '16:36', opening=102., close=102.),
        'received_at': '2026-11-09T17:00:00+07:00', 'content_hash': 'b'*64}
    final_revision = {**bar('16:35', '16:36', opening=102., close=103.),
        'received_at': '2026-11-09T17:04:00+07:00', 'content_hash': 'd'*64}
    rows = preview_outcomes([bar('13:54', '13:55', opening=100., close=100.), reference,
        early_revision, final_revision], [], date(2026, 11, 9), datetime(2026, 11, 9, 18, tzinfo=THAI))
    afternoon = [row for row in rows if row['round'] == 'afternoon' and row['symbol'] == 'ADVANC']
    assert all(row['status'] == 'PRELIMINARY' for row in afternoon)
    assert all(row['actual_value'] == 103. and row['actual_source'] == 'pi_securities_mt5' for row in afternoon)
    assert all(row['actual_hash'] == 'd'*64 for row in afternoon)
    assert all(row['actual_event_start'] == '2026-11-09T16:35:00+07:00'
               and row['actual_event_end'] == '2026-11-09T16:36:00+07:00' for row in afternoon)
    assert all(row['evidence']['provenance']['finality'] == 'provisional'
               and row['evidence']['provenance']['actual_event_end'] == '2026-11-09T16:36:00+07:00'
               for row in afternoon)
    task2 = next(row for row in afternoon if row['task'] == 'task2')
    assert task2['reference_value'] == 101. and task2['actual_value'] > task2['reference_value']


def test_afternoon_requires_the_exact_1635_m1_bar():
    rows = preview_outcomes([bar('13:54', '13:55'), bar('13:55', '13:56'),
        bar('16:34', '16:35'), bar('16:36', '16:37')], [], date(2026, 11, 9),
        datetime(2026, 11, 9, 18, tzinfo=THAI), d1_crosschecked_daily=[dict(
            symbol='ADVANC', trade_date='2026-11-09', source='mt5_1m_derived',
            event_end='2026-11-09T16:36:00+07:00', received_at='2026-11-09T17:04:00+07:00',
            content_hash='c'*64, fields={'close': 999.})])
    afternoon = [row for row in rows if row['round'] == 'afternoon' and row['symbol'] == 'ADVANC']
    assert all(row['status'] == 'BLOCKED' and row['reason'] == 'actual_not_available'
               for row in afternoon)


def test_outcome_rpc_readback_reconciles_exact_isolated_candidate():
    rows = preview_outcomes([bar('10:00', '10:01'), bar('12:29', '12:30')], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI),
        d1_crosschecked_daily=[dict(symbol='ADVANC', trade_date='2026-11-09', source='mt5_1m_derived',
            event_end='2026-11-09T16:40:00+07:00', received_at='2026-11-09T16:41:00+07:00', content_hash='c'*64)])
    candidate = next(row for row in rows if row['task'] == 'task2' and row['symbol'] == 'ADVANC'
                     and row['round'] == 'morning')

    class Store:
        saved = []
        def record_prediction_round_outcome(self, outcome):
            self.saved.append(outcome)
            return {key: outcome[key] for key in ('contract_version', 'trade_date', 'symbol', 'task', 'round')} | {'status': 'recorded'}
        def prediction_round_outcomes(self, **_kwargs):
            return self.saved

    store = Store()
    result = write_outcomes_with_readback(store, [candidate])
    assert result[0]['readback'] == 'PASS'
    assert result[0]['status'] == 'recorded'
    assert len(store.saved) == 1


def _yahoo(row, **fields):
    return {**row, 'source': 'yahoo_chart_1m', 'fields': {**row['fields'], **fields}}


def _slot(rows, task, round_name):
    return next(r for r in rows if (r['task'], r['symbol'], r['round']) == (task, 'ADVANC', round_name))


def test_morning_uses_yahoo_when_mt5_has_no_bars_that_day():
    from src.live_fetcher.dashboard.round_evaluation import validate_round_outcome
    rows = preview_outcomes([_yahoo(bar('10:00', '10:01')), _yahoo(bar('12:29', '12:30'))], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI))
    for task in ('task2', 'task3'):
        row = _slot(rows, task, 'morning')
        assert row['status'] == 'READY' and row['actual_value'] == 101
        assert row['actual_source'] == 'yahoo_chart_1m'
        assert 'Yahoo' in row['outcome']['provenance']['finality_basis']
        assert validate_round_outcome(row['outcome'])[1] is None
    assert _slot(rows, 'task2', 'morning')['reference_source'] == 'yahoo_chart_1m'


def test_morning_never_mixes_yahoo_into_a_day_with_mt5_bars():
    rows = preview_outcomes([bar('10:00', '10:01'), _yahoo(bar('12:29', '12:30'), close=999.)], [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI))
    assert _slot(rows, 'task3', 'morning')['reason'] == 'actual_not_available'


def test_afternoon_reference_uses_first_yahoo_bar_when_mt5_has_none():
    official = dict(symbol='ADVANC', trade_date='2026-11-09', source='set_web_daily',
        received_at='2026-11-09T17:00:00+07:00', content_hash='b' * 64, fields={'close': 101.})
    rows = preview_outcomes([_yahoo(bar('12:29', '12:30')), {**_yahoo(bar('14:00', '14:01')),
        'received_at': '2026-11-09T14:31:00+07:00'}], [official],
        date(2026, 11, 9), datetime(2026, 11, 9, 18, tzinfo=THAI))
    row = _slot(rows, 'task2', 'afternoon')
    assert row['status'] == 'READY' and row['actual_source'] == 'set_web_daily'
    assert row['reference_source'] == 'yahoo_chart_1m' and row['reference_value'] == 100.
    assert row['reference_start'] == '2026-11-09T14:00:00+07:00'


def _yahoo_day(*minutes, close_at=None):
    rows = []
    for start in minutes:
        h, m = map(int, start.split(':'))
        end = f'{h + (m + 1) // 60:02d}:{(m + 1) % 60:02d}'
        row = _yahoo(bar(start, end, close=(close_at or {}).get(start, 101.)))
        rows.append({**row, 'received_at': '2026-11-09T14:40:00+07:00'})
    return rows


def test_morning_close_uses_last_trade_when_final_minute_has_no_bar():
    from src.live_fetcher.dashboard.round_evaluation import validate_round_outcome
    rows = preview_outcomes(_yahoo_day('10:00', '12:27', '12:28', '14:00', close_at={'12:28': 331.}), [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI))
    for task in ('task2', 'task3'):
        row = _slot(rows, task, 'morning')
        assert row['status'] == 'READY' and row['actual_value'] == 331.
        assert 'last traded Yahoo' in row['outcome']['provenance']['finality_basis']
        assert row['outcome']['provenance']['finality_evidence']['event_end'] == '2026-11-09T12:29:00+07:00'
        assert validate_round_outcome(row['outcome'])[1] is None


def test_morning_close_waits_until_afternoon_bars_show_the_morning_is_complete():
    rows = preview_outcomes(_yahoo_day('10:00', '12:28'), [],
        date(2026, 11, 9), datetime(2026, 11, 9, 13, tzinfo=THAI))
    assert _slot(rows, 'task3', 'morning')['reason'] == 'actual_not_available'


def test_morning_close_ignores_a_last_trade_older_than_ten_minutes():
    rows = preview_outcomes(_yahoo_day('10:00', '12:15', '14:00'), [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI))
    assert _slot(rows, 'task3', 'morning')['reason'] == 'actual_not_available'


def test_exact_final_minute_bar_still_wins_over_the_last_trade_rule():
    rows = preview_outcomes(_yahoo_day('10:00', '12:28', '12:29', '14:00', close_at={'12:28': 1., '12:29': 2.}), [],
        date(2026, 11, 9), datetime(2026, 11, 9, 17, tzinfo=THAI))
    row = _slot(rows, 'task3', 'morning')
    assert row['actual_value'] == 2. and 'exact completed Yahoo' in row['outcome']['provenance']['finality_basis']
