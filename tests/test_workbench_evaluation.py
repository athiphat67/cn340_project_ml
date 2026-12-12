import math
import json
import re
from io import BytesIO
from uuid import uuid4

from src.live_fetcher.operations import workbench_evaluation
from src.live_fetcher.operations.workbench_evaluation import _catch_up_set_history, _metrics, _prediction, _resolution_key
from src.live_fetcher.prediction.prediction_schedule import THAI
from datetime import date, datetime


def test_task2_metrics_keep_actual_rows_and_columns_explicit():
    samples = ([{"task": "task2", "actual": "Up", "prediction": "Up"}] * 15 +
               [{"task": "task2", "actual": "Not Up", "prediction": "Up"}] * 15)
    result = _metrics(samples)
    assert result["sample_size"] == 30
    assert result["metric_status"] == "ELIGIBLE"
    assert result["accuracy"] == 0.5
    assert result["confusion_matrix"] == {
        "labels": ["Not Up", "Up"], "rows_are": "actual", "columns_are": "predicted",
        "values": [[0, 15], [0, 15]],
    }


def test_task3_metrics_are_empty_without_samples_and_use_thb_values():
    assert _metrics([])["sample_size"] == 0
    samples = ([{"task": "task3", "actual": 100.0, "prediction": 102.0}] * 15 +
               [{"task": "task3", "actual": 104.0, "prediction": 100.0}] * 15)
    result = _metrics(samples)
    assert result["sample_size"] == 30
    assert result["mae"] == 3.0
    assert result["rmse"] == math.sqrt(10)


def test_small_or_single_class_samples_do_not_publish_performance_values():
    small = _metrics([{"task": "task2", "actual": "Not Up", "prediction": "Not Up"}] * 29)
    assert small["sample_size"] == small["unique_target_count"] == 29
    assert small["metric_status"] == "SMALL_SAMPLE" and small["accuracy"] == 1.0
    assert small["balanced_accuracy"] is None
    assert small["balanced_accuracy_reason"] == "both_actual_classes_required"
    one_class = _metrics([{"task": "task2", "actual": "Not Up", "prediction": "Up"}] * 30)
    assert one_class["metric_status"] == "ELIGIBLE"
    assert one_class["accuracy"] == 0.0
    assert one_class["balanced_accuracy"] is None


def test_single_target_metrics_report_defined_errors_and_null_reason_for_undefined_f1():
    regression = _metrics([{"task": "task3", "trade_date": "2026-11-09",
        "actual": 100.0, "prediction": 102.5}])
    assert regression["sample_size"] == regression["unique_target_count"] == 1
    assert regression["metric_status"] == "SMALL_SAMPLE"
    assert regression["mae"] == regression["rmse"] == 2.5
    assert regression["sample_errors"] == [{"trade_date": "2026-11-09", "signed_error": 2.5,
        "absolute_error": 2.5, "candidate_at": None, "candidate_time_source": None, "recorded_at": None}]
    classification = _metrics([{"task": "task2", "actual": "Not Up", "prediction": "Not Up"}])
    assert classification["accuracy"] == 1.0
    assert classification["precision_up"] is None and classification["precision_up_reason"] == "no_predicted_up"
    assert classification["f1_up"] is None and classification["f1_up_reason"] == "no_actual_or_predicted_up"
    assert classification["balanced_accuracy"] is None


def test_task2_precision_recall_specificity_and_probability_rmse_use_up_semantics():
    samples = [
        {"task": "task2", "actual": "Up", "prediction": "Up", "probability_up": 0.8},
        {"task": "task2", "actual": "Not Up", "prediction": "Up", "probability_up": 0.7},
        {"task": "task2", "actual": "Not Up", "prediction": "Not Up", "probability_up": 0.1},
    ]
    result = _metrics(samples)
    assert result["accuracy"] == 2 / 3
    assert result["precision_up"] == 0.5
    assert result["recall_up"] == 1.0
    assert result["specificity"] == 0.5
    assert result["balanced_accuracy"] == 0.75
    assert result["f1_up"] == 2 / 3
    assert [row["correct"] for row in result["sample_results"]] == [True, False, True]
    assert abs(result["probability_rmse"] - math.sqrt(0.18)) < 1e-12
    assert "not a price RMSE" in result["probability_rmse_semantics"]
    missing_score = _metrics([{**samples[0], "probability_up": None}])
    assert missing_score["probability_rmse"] is None
    assert missing_score["probability_rmse_reason"] == "probability_up_not_stored_for_all_samples"


def test_replay_prediction_requires_release_snapshot_but_is_not_live():
    attempt = {"status": "PASS", "slot": {"task": "task2"}, "result": {
        "inference": "PASS", "release_id": "release-a", "snapshot_id": "snapshot-a",
        "output": {"label": "Up"}, "verified_live_eligible": False,
    }}
    assert _prediction(attempt, "HISTORICAL_REPLAY")[:2] == ("Up", True)
    attempt["result"]["snapshot_id"] = None
    assert _prediction(attempt, "HISTORICAL_REPLAY")[1] is False


def test_sync_payload_summary_includes_the_same_read_only_dashboard_projection():
    summary = workbench_evaluation.summarize_payload({
        "runs": [], "attempts": [], "selection_events": [], "outcomes": [],
    })
    assert summary["dashboard"]["selection"] == "current_selected_including_replay"
    assert summary["dashboard"]["slots"] == []
    assert summary["dashboard"]["overview"]["coverage"]["total"] == 0


def test_revised_provenance_creates_a_distinct_immutable_outcome_revision():
    base = {"outcome": {"trade_date": "2026-11-09", "actual_value": 100,
        "provenance": {"content_hash": "a" * 64}}}
    revised = {"outcome": {"trade_date": "2026-11-09", "actual_value": 101,
        "provenance": {"content_hash": "b" * 64}}}
    assert _resolution_key(base) != _resolution_key(revised)


def test_set_actual_catchup_is_append_only_idempotent_and_readback_verified():
    class Store:
        def __init__(self): self.rows = {}; self.inserted = []
        def daily_market_rows(self, symbol, start, end, **_kwargs):
            row = self.rows.get(symbol)
            return [row] if row else []
        def insert_daily_market_history_if_absent(self, rows):
            self.inserted.extend(rows)
            for row in rows: self.rows.setdefault(row['symbol'], row)

    day = date(2026, 11, 9)
    records = [dict(symbol=symbol, trade_date=day.isoformat(), source='set_web_daily',
        provider_symbol=symbol, price_basis='as_published', received_at='2026-11-10T01:00:00+00:00',
        content_hash=(symbol[0].lower() * 64), fields={'open': 100., 'high': 102., 'low': 99.,
            'close': 101., 'volume': 10.}) for symbol in ('ADVANC', 'KBANK')]
    store = Store()
    now = datetime(2026, 11, 10, 9, tzinfo=THAI)
    fetcher = lambda: (records, [])
    assert _catch_up_set_history(store, day, now, fetcher=fetcher) == {'status': 'READBACK_VERIFIED', 'rows': 2}
    saved = store.rows['ADVANC']
    assert len(store.inserted) == 2
    assert _catch_up_set_history(store, day, now, fetcher=fetcher) == {'status': 'READBACK_VERIFIED', 'rows': 2}
    assert len(store.inserted) == 2 and store.rows['ADVANC']['retrieved_at'] == saved['retrieved_at']


def test_set_actual_changed_target_value_is_reported_as_source_revision_without_overwrite():
    class Store:
        def __init__(self): self.rows = {}; self.inserted = []
        def daily_market_rows(self, symbol, start, end, **_kwargs):
            return [self.rows[symbol]] if symbol in self.rows else []
        def insert_daily_market_history_if_absent(self, rows):
            self.inserted.extend(rows)
            for row in rows: self.rows.setdefault(row['symbol'], row)

    day = date(2026, 11, 9)
    stored = {'source': 'set_web_daily', 'symbol': 'ADVANC', 'source_symbol': 'ADVANC',
        'raw_sha256': 'a'*64, 'open': 100., 'high': 102., 'low': 99., 'close': 101., 'volume': 10.}
    store = Store(); store.rows['ADVANC'] = stored
    records = [dict(symbol=symbol, trade_date=day.isoformat(), source='set_web_daily',
        provider_symbol=symbol, price_basis='as_published', received_at='2026-11-10T01:00:00+00:00',
        content_hash='b'*64, fields={'open': 100., 'high': 104., 'low': 99., 'close': 103., 'volume': 10.})
        for symbol in ('ADVANC', 'KBANK')]
    result = _catch_up_set_history(store, day, datetime(2026, 11, 10, 9, tzinfo=THAI),
                                   fetcher=lambda: (records, []))
    assert result['status'] == 'SOURCE_REVISION'
    assert result['revisions'][0]['symbol'] == 'ADVANC'
    assert result['fresh_records'][0]['fields']['close'] == 103.
    assert store.rows['ADVANC'] == stored
    assert [row['symbol'] for row in store.inserted] == ['KBANK']
    assert store.rows['KBANK']['close'] == 103.


def test_set_same_target_values_ignore_changed_page_hash_and_keep_original_receipt():
    class Store:
        def __init__(self): self.rows = {}; self.inserted = []
        def daily_market_rows(self, symbol, start, end, **_kwargs):
            return [self.rows[symbol]] if symbol in self.rows else []
        def insert_daily_market_history_if_absent(self, rows):
            self.inserted.extend(rows)
            for row in rows: self.rows.setdefault(row['symbol'], row)

    day = date(2026, 11, 9)
    fields = {'open': 100., 'high': 102., 'low': 99., 'close': 101., 'volume': 10.}
    store = Store()
    for symbol in ('ADVANC', 'KBANK'):
        store.rows[symbol] = {'source': 'set_web_daily', 'symbol': symbol, 'source_symbol': symbol,
            'price_basis': 'as_published', 'raw_sha256': 'a' * 64, 'retrieved_at': '2026-11-10T01:00:00+00:00',
            **fields}
    records = [dict(symbol=symbol, trade_date=day.isoformat(), source='set_web_daily',
        provider_symbol=symbol, price_basis='as_published', received_at='2026-11-10T02:00:00+00:00',
        content_hash='b'*64, fields=fields) for symbol in ('ADVANC', 'KBANK')]
    result = _catch_up_set_history(store, day, datetime(2026, 11, 10, 9, tzinfo=THAI),
                                   fetcher=lambda: (records, []))
    assert result == {'status': 'READBACK_VERIFIED', 'rows': 2}
    assert store.inserted == []
    assert all(row['raw_sha256'] == 'a' * 64 and row['retrieved_at'] == '2026-11-10T01:00:00+00:00'
               for row in store.rows.values())


def test_changed_official_close_appends_outcome_and_evaluation_revisions(monkeypatch):
    from src.live_fetcher.operations.round_outcome_preview import preview_outcomes
    from src.live_fetcher.prediction.prediction_schedule import THAI

    day = date(2026, 11, 9)
    now = datetime(2026, 11, 10, 9, tzinfo=THAI)
    def official(close, content_hash, received_at):
        return {'symbol': 'ADVANC', 'trade_date': day.isoformat(), 'source': 'set_web_daily',
            'received_at': received_at, 'ingested_at': received_at, 'content_hash': content_hash,
            'fields': {'open': 100., 'high': max(102., close), 'low': 99., 'close': close, 'volume': 10.}}
    old = official(101., 'a' * 64, '2026-11-10T01:00:00+00:00')
    revised = official(103., 'b' * 64, '2026-11-10T02:00:00+00:00')
    old_row = next(row for row in preview_outcomes([], [old], day, now)
                   if row['task'] == 'task3' and row['symbol'] == 'ADVANC' and row['round'] == 'afternoon')

    class Store:
        def daily_market_rows(self, symbol, start, end, **_kwargs):
            if symbol != 'ADVANC': return []
            return [{'symbol': 'ADVANC', 'trade_date': day.isoformat(), 'source': 'set_web_daily',
                'retrieved_at': old['received_at'], 'recorded_at': old['received_at'],
                'raw_sha256': old['content_hash'], **old['fields']}]

    monkeypatch.setattr(workbench_evaluation.local_fallback, 'mt5_records_from_storage',
                        lambda *_args, **_kwargs: ([], []))
    monkeypatch.setattr(workbench_evaluation.local_fallback, 'derive_mt5_daily', lambda *_args: [])
    new_row = next(row for row in workbench_evaluation._load_truth(day, now, store=Store(),
        catch_up={'status': 'SOURCE_REVISION', 'fresh_records': [revised]})
        if row['task'] == 'task3' and row['symbol'] == 'ADVANC' and row['round'] == 'afternoon')
    assert new_row['status'] == 'READY' and new_row['actual_value'] == 103.
    assert new_row['actual_hash'] == 'b' * 64
    persisted = {}
    inserts = []
    def fake_psql(sql):
        if sql.startswith('insert into public.workbench_outcomes'):
            key = re.search(r"values \('[^']+','([0-9a-f]{64})'", sql).group(1)
            if key not in persisted:
                inserts.append(key)
                persisted[key] = {'outcome_id': str(uuid4()), 'resolution_key': key,
                    'status': 'READY', 'outcome': by_key[key]}
            return ''
        key = re.search(r"where resolution_key='([0-9a-f]{64})'", sql).group(1)
        return json.dumps(persisted[key])
    by_key = {_resolution_key(row): row['outcome'] for row in (old_row, new_row)}
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql', fake_psql)
    saved_old = workbench_evaluation._persist_outcome(old_row)
    original_outcome = json.loads(json.dumps(persisted[saved_old['resolution_key']]['outcome']))
    saved_new = workbench_evaluation._persist_outcome(new_row)
    assert saved_old['outcome']['actual_value'] == 101.
    assert saved_new['outcome']['actual_value'] == 103.
    assert len(inserts) == 2 and inserts[0] != inserts[1]
    assert persisted[saved_old['resolution_key']]['outcome'] == original_outcome

    evaluation_keys = []
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql',
        lambda sql: evaluation_keys.append(re.search(r"values \('[^']+','([0-9a-f]{64})'", sql).group(1)) or '')
    attempt = {'attempt_id': str(uuid4()), 'status': 'PASS', 'slot': {
        'contract_version': 'cn340-two-round-v1', 'trade_date': day.isoformat(), 'round': 'afternoon',
        'task': 'task3', 'symbol': 'ADVANC'}, 'result': {'inference': 'PASS', 'release_id': 'release',
        'snapshot_id': 'snapshot', 'output': {'predicted_close': 102.}}}
    run = {'run_id': str(uuid4()), 'mode': 'PREVIEW'}
    workbench_evaluation._persist_evaluation(attempt, run, new_row, saved_old)
    workbench_evaluation._persist_evaluation(attempt, run, new_row, saved_new)
    assert len(evaluation_keys) == 2 and evaluation_keys[0] != evaluation_keys[1]


def test_metrics_read_does_not_run_schema_ddl(monkeypatch):
    calls = []
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql', lambda sql: calls.append(sql) or '')
    workbench_evaluation.read('2026-11-09')
    assert calls and all(not any(token in sql.lower() for token in ('create table', 'alter table', 'update '))
                         for sql in calls)


def test_metrics_get_route_returns_read_only_evaluation_payload(monkeypatch):
    from src.live_fetcher.operations.server import Application

    monkeypatch.setattr(workbench_evaluation, 'read', lambda *filters: {
        'evaluations': [], 'evaluation_history_count': 0,
        'metrics': [{'task': 'task3', 'round': 'morning', 'sample_size': 1}],
        'metric_scope': 'experimental_only', 'verified_live_eligible': False,
    })
    app = Application(storage=None, fetch_action=None, fetch_secret='test-secret')
    status, _, body = app.handle('GET', '/api/workbench/evaluations?date=2026-11-09', {})
    payload = json.loads(body)
    assert status == 200
    assert payload['metrics'][0]['sample_size'] == 1
    assert payload['verified_live_eligible'] is False


def test_metrics_get_route_accepts_date_range_and_rejects_duplicates(monkeypatch):
    from src.live_fetcher.operations.server import Application
    calls=[]
    monkeypatch.setattr(workbench_evaluation,'read',lambda *filters: calls.append(filters) or {'metrics':[]})
    app=Application(storage=None,fetch_action=None,fetch_secret='test-secret')
    status,_,_=app.handle('GET','/api/workbench/evaluations?from=2026-11-01&to=2026-11-10',{})
    assert status==200 and calls[-1]==(None,'2026-11-01','2026-11-10')
    status,_,body=app.handle('GET','/api/workbench/evaluations?from=2026-11-01&from=2026-11-02&to=2026-11-10',{})
    assert status==400 and json.loads(body)['error']=='duplicate evaluation filter'


def test_explicit_resolver_schema_creates_only_compatible_local_set_history(monkeypatch):
    calls = []
    monkeypatch.setattr(workbench_evaluation.workbench, 'ensure_schema', lambda: None)
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql', lambda sql: calls.append(sql) or '')
    workbench_evaluation.ensure_schema()
    ddl = next(sql for sql in calls if 'create table if not exists public.daily_market_history' in sql)
    for fragment in ('source text not null default', 'symbol in (\'ADVANC\', \'KBANK\')',
        'raw_sha256 text not null', 'recorded_at timestamptz not null default clock_timestamp()',
        'primary key (source, symbol, trade_date)', 'enable row level security',
        'to service_role', "notify pgrst, 'reload schema'"):
        assert fragment in ddl
    assert 'prediction_round_slots' not in ddl and 'prediction_round_attempts' not in ddl


def test_metrics_use_explicit_deadline_and_current_candidate_and_do_not_count_revisions(monkeypatch):
    day = '2026-11-09'
    older_id, current_id = 'attempt-before-deadline', 'attempt-current-flexible'
    def attempt(attempt_id, started, predicted):
        return {'attempt_id': attempt_id, 'run_id': 'run-' + attempt_id, 'run_mode': 'PREVIEW',
            'status': 'PASS', 'slot': {'trade_date': day, 'round': 'morning', 'task': 'task3', 'symbol': 'ADVANC'},
            'result': {'inference': 'PASS', 'release_id': 'release-1', 'snapshot_id': 'snapshot-' + attempt_id,
                'attempt_started_at': started, 'attempt_finished_at': started, 'readiness': 'GOOD', 'output': {'predicted_close': predicted,
                    'model_metadata': {'actual_model': 'ols_atc', 'input_path': {
                        'equity': {'bars': {'sources': ['pi_securities_mt5'], 'qualities': ['healthy']}}}}}}}
    attempts = [attempt(older_id, '2026-11-09T09:20:00+07:00', 100.0),
        attempt(current_id, '2026-11-09T09:25:00+07:00', 101.0)]
    selections = [
        {'selection_event_id': 'selection-1', 'trade_date': day, 'round': 'morning', 'task': 'task3',
            'symbol': 'ADVANC', 'revision_no': 1, 'attempt_id': older_id, 'selected_at': '2026-11-09T09:25:00+07:00',
            'candidate_at': '2026-11-09T09:20:00+07:00', 'candidate_time_source': 'attempt_finished_at'},
        {'selection_event_id': 'selection-2', 'trade_date': day, 'round': 'morning', 'task': 'task3',
            'symbol': 'ADVANC', 'revision_no': 2, 'attempt_id': current_id, 'selected_at': '2026-11-10T01:30:00+00:00',
            'candidate_at': '2026-11-09T09:25:00+07:00', 'candidate_time_source': 'attempt_finished_at'},
    ]
    base_outcome = {'contract_version': 'cn340-two-round-v1', 'trade_date': day, 'round': 'morning',
        'task': 'task3', 'symbol': 'ADVANC', 'target_definition_id': 'task3-morning-close-1230-thb-v1',
        'status': 'READY', 'reason': 'validated_final_candidate', 'created_at': '2026-11-10T02:00:00+00:00'}
    outcomes = [
        {**base_outcome, 'outcome_id': 'preliminary-id', 'status': 'PRELIMINARY', 'created_at': '2026-11-10T01:00:00+00:00',
            'outcome': {'actual_value': 99.0, 'provenance': {'source': 'pi_securities_mt5', 'finality': 'provisional',
                'received_at': '2026-11-09T16:41:00+00:00'}}},
        {**base_outcome, 'outcome_id': 'final-old', 'outcome': {'actual_value': 100.0, 'value_numeric': 100.0,
            'provenance': {'source': 'set_web_daily', 'finality': 'final', 'received_at': '2026-11-10T01:00:00+00:00'}}},
        {**base_outcome, 'outcome_id': 'final-current', 'created_at': '2026-11-10T03:00:00+00:00',
            'outcome': {'actual_value': 102.0, 'value_numeric': 102.0,
                'provenance': {'source': 'set_web_daily', 'finality': 'final', 'received_at': '2026-11-10T02:00:00+00:00'}}},
    ]
    def fake_psql(sql):
        if "from public.workbench_baseline_evidence" in sql: return ''
        if "from public.workbench_evaluations" in sql: return ''
        if "from public.workbench_outcomes" in sql:
            return '\n'.join(json.dumps(row) for row in outcomes)
        if "from public.workbench_attempts a join" in sql:
            return '\n'.join(json.dumps(row) for row in attempts)
        if "from public.workbench_candidate_selection_events" in sql:
            return '\n'.join(json.dumps(row) for row in selections)
        raise AssertionError(f'unexpected read query: {sql}')
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql', fake_psql)
    payload = workbench_evaluation.read(day)
    assert payload['evaluation_history_count'] == 0
    metrics = payload['metrics']
    at_deadline = next(row for row in metrics if row['cohort'] == 'at_deadline' and row['actual_source'] == 'set_web_daily')
    flexible = next(row for row in metrics if row['cohort'] == 'current_flexible' and row['actual_source'] == 'set_web_daily')
    retrospective_final = next(row for row in metrics if row['cohort'] == 'retrospective' and row['actual_finality'] == 'final')
    preliminary = next(row for row in metrics if row['cohort'] == 'retrospective' and row['actual_finality'] == 'provisional')
    assert at_deadline['sample_size'] == at_deadline['unique_target_count'] == 1
    assert at_deadline['selected_attempt_ids'] == [current_id]
    assert at_deadline['mae'] == 1.0
    assert flexible['selected_attempt_ids'] == [older_id] and flexible['mae'] == 2.0
    assert flexible['sample_size'] == 1  # two SET revisions for the same target remain one sample
    # Selection followed the first official receipt but preceded its correction.
    # Classification uses the earliest receipt; scoring uses the newest actual revision.
    assert retrospective_final['selected_attempt_ids'] == [current_id] and retrospective_final['mae'] == 1.0
    assert preliminary['actual_source'] == 'pi_securities_mt5'
    assert retrospective_final['actual_source'] == 'set_web_daily'
    assert payload['metric_coverage']['at_deadline']['selected'] == 1


def test_metrics_show_pending_reason_when_no_candidate_was_selected(monkeypatch):
    day = '2026-11-09'
    def fake_psql(sql):
        if "from public.workbench_evaluations" in sql: return ''
        if "from public.workbench_outcomes" in sql:
            return json.dumps({'contract_version': 'cn340-two-round-v1', 'trade_date': day, 'round': 'afternoon',
                'task': 'task3', 'symbol': 'KBANK', 'target_definition_id': 'task3-official-daily-close-thb-v1',
                'outcome_id': 'blocked-outcome', 'status': 'BLOCKED', 'reason': 'actual_not_available',
                'outcome': None, 'created_at': day})
        return ''
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql', fake_psql)
    payload = workbench_evaluation.read(day)
    pending = next(row for row in payload['metrics'] if row['cohort'] == 'current_flexible')
    assert pending['sample_size'] == pending['unique_target_count'] == 0
    assert pending['metric_status'] == 'PENDING'
    assert pending['pending_reason'] == 'candidate_not_selected'
    assert payload['metric_coverage']['current_flexible']['unselected'] == 1


def test_candidate_output_time_drives_deadline_cohort_while_recorded_time_stays_auditable():
    day='2026-11-10'
    aid='imported-preview-attempt'
    attempt={'attempt_id':aid,'run_id':'imported-run','run_mode':'PREVIEW','status':'PASS',
        'slot':{'trade_date':day,'round':'morning','task':'task3','symbol':'KBANK'},
        'attempt_saved_at':'2026-11-11T10:00:00+07:00',
        'result':{'inference':'PASS','release_id':'task3-v9-prereg-2026-11-09','snapshot_id':'snapshot',
            'readiness':'DEGRADED','output':{'predicted_close':243.0}}}
    event={'selection_event_id':'imported-selection','trade_date':day,'round':'morning','task':'task3',
        'symbol':'KBANK','revision_no':1,'attempt_id':aid,
        'candidate_at':'2026-11-10T09:12:45+07:00','candidate_time_source':'source_file_mtime_proxy',
        'selected_at':'2026-11-11T10:00:00+07:00','recorded_at':'2026-11-11T10:00:00+07:00'}
    outcome={'trade_date':day,'round':'morning','task':'task3','symbol':'KBANK','status':'READY',
        'outcome_id':'actual','created_at':'2026-11-10T13:00:00+07:00',
        'outcome':{'actual_value':245.0,'provenance':{'source':'set_web_daily','finality':'final',
            'received_at':'2026-11-10T13:00:00+07:00'}}}
    metrics,coverage=workbench_evaluation._cohort_metrics(date.fromisoformat(day),[attempt],[event],[outcome])
    at_deadline=next(row for row in metrics if row['cohort']=='at_deadline' and row['sample_size'])
    flexible=next(row for row in metrics if row['cohort']=='current_flexible')
    retrospective=next(row for row in metrics if row['cohort']=='retrospective' and row['sample_size'])
    assert at_deadline['sample_size']==1 and at_deadline['mae']==2.0
    assert at_deadline['sample_errors'][0]['candidate_time_source']=='source_file_mtime_proxy'
    assert at_deadline['sample_errors'][0]['recorded_at']=='2026-11-11T10:00:00+07:00'
    assert flexible['sample_size']==0
    assert retrospective['selected_attempt_ids']==[aid]
    assert coverage['at_deadline']['selected']==1


def test_nonflexible_selection_reasons_distinguish_late_replay_and_missing_clock():
    day = date(2026, 11, 9)
    outcome = {'outcome_id': 'actual', 'contract_version': 'cn340-two-round-v1',
        'trade_date': day.isoformat(), 'round': 'morning', 'task': 'task3', 'symbol': 'ADVANC',
        'status': 'READY', 'created_at': '2026-11-10T01:00:00+00:00',
        'outcome': {'actual_value': 100.0, 'provenance': {'source': 'set_web_daily',
            'finality': 'final', 'received_at': '2026-11-10T01:00:00+00:00'}}}
    cases = [
        ('late', 'PREVIEW', '2026-11-09T09:40:00+07:00', 'late_candidate_in_retrospective_cohort'),
        ('replay', 'HISTORICAL_REPLAY', '2026-11-09T09:20:00+07:00', 'replay_candidate_in_retrospective_cohort'),
        ('missing-clock', 'PREVIEW', None, 'candidate_output_time_missing'),
    ]
    for attempt_id, mode, finished, expected in cases:
        result = {'inference': 'PASS', 'release_id': 'release', 'snapshot_id': 'snapshot',
            'output': {'predicted_close': 101.}}
        if finished:
            result['attempt_finished_at'] = finished
        attempt = {'attempt_id': attempt_id, 'run_id': 'run-' + attempt_id, 'run_mode': mode,
            'status': 'PASS', 'slot': {'trade_date': day.isoformat(), 'round': 'morning',
                'task': 'task3', 'symbol': 'ADVANC'}, 'result': result}
        selection = {'selection_event_id': 'selection-' + attempt_id, 'trade_date': day.isoformat(),
            'round': 'morning', 'task': 'task3', 'symbol': 'ADVANC', 'revision_no': 1,
            'attempt_id': attempt_id, 'selected_at': '2026-11-09T10:00:00+07:00',
            'recorded_at': '2026-11-09T10:00:00+07:00', 'candidate_at': finished,
            'candidate_time_source': 'attempt_finished_at' if finished else 'output_time_unavailable'}
        metrics, _ = workbench_evaluation._cohort_metrics(day, [attempt], [selection], [outcome])
        flexible = next(row for row in metrics if row['cohort'] == 'current_flexible')
        assert flexible['pending_reason'] == expected


def test_metrics_range_api_reads_all_ledgers_with_date_bounds(monkeypatch):
    calls=[]
    monkeypatch.setattr(workbench_evaluation.workbench,'_psql',lambda sql: calls.append(sql) or '')
    payload=workbench_evaluation.read(None,'2026-11-09','2026-11-10')
    assert payload['metrics']==[] and payload['metric_coverage']['current_flexible']['target_slots']==0
    assert len(calls)==5
    assert all("between '2026-11-09' and '2026-11-10'" in sql for sql in calls)


def test_all_history_metrics_are_computed_from_the_local_selection_ledger(monkeypatch):
    monkeypatch.setattr(workbench_evaluation.workbench, '_psql', lambda _sql: '')
    marker = {'cohort': 'current_flexible', 'task': 'task2', 'symbol': 'ADVANC', 'round': 'morning'}
    coverage = {'current_flexible': {'target_slots': 1, 'selected': 0, 'with_actual': 0,
        'pending': 1, 'unselected': 1, 'excluded_retrospective': 0}}
    monkeypatch.setattr(workbench_evaluation, '_cohort_metrics', lambda *_args: ([marker], coverage))
    payload = workbench_evaluation.read()
    assert payload['metrics'] == [marker]
    assert payload['metric_coverage'] == coverage


def test_all_time_local_metrics_apply_an_inclusive_through_date(monkeypatch):
    calls=[]
    monkeypatch.setattr(workbench_evaluation.workbench,'_psql',lambda sql: calls.append(sql) or '')
    payload=workbench_evaluation.read(through_text='2026-11-11')
    assert payload['metrics']==[]
    assert len(calls)==5
    assert all("<='2026-11-11'" in sql for sql in calls)


def test_metrics_range_rejects_incomplete_or_reversed_ranges():
    import pytest
    with pytest.raises(ValueError,match='date range'):
        workbench_evaluation.read(None,'2026-11-10',None)
    with pytest.raises(ValueError,match='date range'):
        workbench_evaluation.read(None,'2026-11-10','2026-11-09')
    with pytest.raises(ValueError,match='date range'):
        workbench_evaluation.read('2026-11-10','2026-11-10','2026-11-11')


def test_cohort_metrics_combines_selected_targets_across_requested_range():
    attempts=[];selections=[]
    for day,attempt_id in [('2026-11-09','a'),('2026-11-10','b')]:
        attempts.append({'attempt_id':attempt_id,'run_id':'run-'+attempt_id,'run_mode':'PREVIEW','status':'PASS',
            'slot':{'trade_date':day,'round':'morning','task':'task2','symbol':'ADVANC'},
            'result':{'inference':'PASS','release_id':'r','snapshot_id':'s','attempt_finished_at':day+'T08:00:00+07:00',
                'output':{'label':'Up','probability_up':0.7}}})
        selections.append({'selection_event_id':'selection-'+attempt_id,'trade_date':day,'round':'morning',
            'task':'task2','symbol':'ADVANC','revision_no':1,'attempt_id':attempt_id,
                'selected_at':day+'T08:01:00+07:00','recorded_at':day+'T08:01:00+07:00',
                'candidate_at':day+'T08:00:00+07:00','candidate_time_source':'attempt_finished_at'})
    outcomes=[]
    for day,actual in [('2026-11-09','Up'),('2026-11-10','Not Up')]:
        outcomes.append({'outcome_id':'o-'+day,'trade_date':day,'round':'morning','task':'task2','symbol':'ADVANC',
            'status':'READY','created_at':day+'T20:00:00+00:00','outcome':{'actual_value':100.0,'value_label':actual,
                'provenance':{'source':'set_mt5','finality':'final','received_at':day+'T20:00:00+00:00'}}})
    metrics,coverage=workbench_evaluation._cohort_metrics(None,attempts,selections,outcomes)
    metric=next(row for row in metrics if row['cohort']=='current_flexible')
    assert metric['sample_size']==2 and metric['accuracy']==0.5
    assert coverage['current_flexible']['with_actual']==2


def test_dashboard_classification_and_fixed_baseline_hand_checked():
    rows = [dict(task='task2', status='scored', actual=a, prediction=p,
                 baseline='Not Up', actual_finality='final') for a, p in
        [('Up','Up'), ('Up','Up'), ('Up','Not Up'), ('Not Up','Not Up')]]
    r = workbench_evaluation._dashboard_totals(rows)['task2']
    assert r['sample_size'] == 4 and r['accuracy'] == .75
    assert math.isclose(r['balanced_accuracy'], 5/6)
    assert r['precision_up'] == 1 and r['recall_up'] == 2/3 and r['f1_up'] == .8
    assert r['confusion_matrix']['values'] == [[1,0],[1,2]]
    b = r['comparison']
    assert b['paired_n'] == 4 and b['baseline']['accuracy'] == .25
    assert b['baseline']['balanced_accuracy'] == .5 and b['accuracy_delta_pp'] == 50


def test_dashboard_regression_uses_paired_mse_not_mean_daily_rmse():
    rows = [dict(task='task3', status='scored', actual=100., prediction=p,
                 baseline=b, actual_finality='final') for p,b in [(101.,102.),(97.,96.),(105.,None)]]
    r = workbench_evaluation._dashboard_totals(rows)['task3']
    assert r['sample_size'] == 3 and r['mae'] == 3 and r['mse'] == 35/3
    c = r['comparison']
    assert c['paired_n'] == 2 and c['unavailable_n'] == 1
    assert c['model']['mae'] == 2 and c['model']['rmse'] == math.sqrt(5)
    assert c['baseline']['mse'] == 10 and c['mse_improvement_pct'] == 50
    assert workbench_evaluation._dashboard_totals(rows[:1])['task3']['comparison']['mse_improvement_pct'] == 75
    # 50% is computed from pooled squared errors, not the average of daily improvements.
    assert workbench_evaluation._dashboard_totals(rows[1:2])['task3']['comparison']['mse_improvement_pct'] == 43.75


def test_dashboard_zero_baseline_and_empty_samples_remain_defined():
    empty = workbench_evaluation._dashboard_totals([])
    assert empty['task2']['sample_size'] == empty['task3']['sample_size'] == 0
    assert 'accuracy' not in empty['task2']
    row = dict(task='task3', status='scored', actual=100., prediction=101., baseline=100., actual_finality='final')
    c = workbench_evaluation._dashboard_totals([row])['task3']['comparison']
    assert c['mse_improvement_pct'] is None and c['improvement_reason'] == 'baseline_mse_zero'
    row['baseline'] = 99.5
    assert workbench_evaluation._dashboard_totals([row])['task3']['comparison']['mse_improvement_pct'] == -300


def test_provisional_task2_reference_provenance_survives_metrics_read():
    slot = dict(trade_date='2026-11-11', round='morning', task='task2', symbol='ADVANC')
    attempt = dict(attempt_id='attempt-1', slot=slot, status='PASS', run_mode='PREVIEW', result={
        'inference':'PASS', 'release_id':'release-1', 'snapshot_id':'snapshot-1',
        'output':{'label':'Up'}})
    selection = dict(**slot, revision_no=1, attempt_id='attempt-1',
        candidate_at='2026-11-11T08:55:00+07:00', candidate_time_source='attempt_finished_at',
        recorded_at='2026-11-11T08:56:00+07:00')
    outcome = dict(**slot, status='PRELIMINARY', created_at='2026-11-11T13:00:00+07:00',
        outcome_id='outcome-1', outcome={'actual_value':101.0, 'reference_value':100.0,
            'reference_start':'2026-11-11T10:00:00+07:00', 'reference_hash':'a'*64,
            'provenance':{'source':'pi_securities_mt5', 'finality':'provisional',
                'reference_source':'pi_securities_mt5', 'reference_received_at':'2026-11-11T10:01:00+07:00',
                'reference_bar_start':'2026-11-11T10:00:00+07:00', 'reference_content_hash':'a'*64}})

    row = workbench_evaluation._dashboard_summary([attempt], [selection], [outcome])['slots'][0]
    assert row['reference_source'] == 'pi_securities_mt5'
    assert row['reference_received_at'] == '2026-11-11T10:01:00+07:00'
    assert row['reference_start'] == '2026-11-11T10:00:00+07:00'
    assert row['reference_hash'] == 'a'*64


def test_no_change_baseline_requires_matching_snapshot_and_round():
    result = {'snapshot_id':'s1','output':{'model_metadata':{'baseline':{
        'definition':'no_change_tick_v1','snapshot_id':'s1','round':'morning','value':99.}}}}
    assert workbench_evaluation._baseline_value(result,'task3','morning') == 99
    assert workbench_evaluation._baseline_value(result,'task3','afternoon') is None
    result['snapshot_id'] = 'another'
    assert workbench_evaluation._baseline_value(result,'task3','morning') is None
    assert workbench_evaluation._baseline_value({},'task3','morning') is None
    assert workbench_evaluation._baseline_value({},'task2','morning') == 'Not Up'


def test_dashboard_latest_candidate_and_final_actual_count_once():
    slot = dict(trade_date='2026-11-10',round='morning',task='task3',symbol='ADVANC')
    attempt = dict(attempt_id='a',slot=slot,status='PASS',run_mode='PREVIEW',result={
        'inference':'PASS','release_id':'r','snapshot_id':'s','output':{'predicted_close':102.}})
    events = [dict(**slot,revision_no=1,attempt_id='old'),dict(**slot,revision_no=2,attempt_id='a')]
    outcomes = [dict(**slot,status=status,created_at=created,outcome_id=oid,
        outcome={'actual_value':value,'provenance':{'source':'pi_securities_mt5','finality':finality}})
        for status,created,oid,value,finality in [('READY','2','new',101.,'final'),
        ('READY','1','old',100.,'final'),('PRELIMINARY','3','pre',105.,'provisional')]]
    data = workbench_evaluation._dashboard_summary([attempt],events,outcomes)
    row = data['slots'][0]
    assert row['actual'] == 101 and row['outcome_id'] == 'new' and row['absolute_error'] == 1
    assert data['overview']['coverage']['scored'] == data['overview']['task3']['sample_size'] == 1
    assert data['daily'][0]['task3']['sample_size'] == 1
    assert data['overview']['task3']['comparison']['paired_n'] == 0
    assert data['overview']['task3']['comparison']['unavailable_n'] == 1
    assert data['symbols']['ADVANC']['task3']['sample_size'] == 1
    # Missing release/snapshot keeps a known actual out of scores, never a wrong result.
    attempt['result']['release_id'] = None
    attempt['run_mode'] = 'HISTORICAL_REPLAY'
    data = workbench_evaluation._dashboard_summary([attempt],events,outcomes)
    assert data['overview']['coverage']['incomplete_prediction'] == 1
    assert data['overview']['coverage']['replay_included'] == 1
    assert data['overview']['task3']['sample_size'] == 1
    assert data['overview']['task3']['verified_sample_size'] == 0
    assert data['overview']['task3']['unverified_replay_sample_size'] == 1
    assert data['overview']['task3']['mae'] == 1


def test_dashboard_pending_and_unselected_counts_partition_targets():
    slots = [dict(trade_date='2026-11-11',round='morning',task='task2',symbol=s) for s in ('ADVANC','KBANK')]
    attempts = [dict(attempt_id=str(i),slot=s,status='PASS',run_mode='PREVIEW',result={
        'inference':'PASS','release_id':'r','snapshot_id':'s','output':{'label':'Up'}}) for i,s in enumerate(slots)]
    data = workbench_evaluation._dashboard_summary(attempts,[dict(**slots[0],revision_no=1,attempt_id='0')],[])
    c = data['overview']['coverage']
    assert c['total'] == 2 and c['awaiting_actual'] == 1 and c['unselected'] == 1
    assert c['total'] == sum(c[s] for s in ('scored','awaiting_actual','unselected','incomplete_prediction'))
    assert data['overview']['task2']['sample_size'] == 0


def test_regression_boolean_is_not_a_numeric_prediction():
    attempt = {'status':'PASS','slot':{'task':'task3'},'result':{
        'inference':'PASS','release_id':'r','snapshot_id':'s','output':{'predicted_close':True}}}
    assert _prediction(attempt,'PREVIEW')[1] is False


def test_resolver_api_refresh_flag_is_explicit_and_boolean(monkeypatch):
    from src.live_fetcher.operations.server import Application
    calls=[]
    monkeypatch.setattr(workbench_evaluation,'resolve',lambda day,rnd,**kw: calls.append((day,rnd,kw)) or {'ok':True})
    app=Application(storage=None,fetch_action=None,fetch_secret='test-secret')
    headers={'origin':'http://127.0.0.1:7860'}
    status,_,_=app.handle('POST','/api/workbench/evaluations/resolve',headers,
        json.dumps({'date':'2026-11-11','round':'both','refresh_bars':True}).encode())
    assert status==200 and calls==[('2026-11-11','both',{'refresh_bars':True})]
    status,_,_=app.handle('POST','/api/workbench/evaluations/resolve',headers,
        json.dumps({'date':'2026-11-11','refresh_bars':'true'}).encode())
    assert status==400 and len(calls)==1


def test_metrics_xlsx_keeps_selected_replay_with_incomplete_evidence(monkeypatch):
    from openpyxl import load_workbook

    rows = [
        {'trade_date':'2026-11-09','round':'morning','task':'task2','symbol':'ADVANC',
         'status':'incomplete_prediction','prediction':'Up','actual':'Not Up','baseline':'Not Up',
         'actual_finality':'provisional','actual_source':'pi_securities_mt5','actual_received_at':'2026-11-10T02:00:00Z',
         'reference_value':100.0,'reference_start':'2026-11-09T09:00:00+07:00','reference_source':'pi_securities_mt5',
         'reference_hash':'a'*64,'attempt_id':'replay-t2','replay':True,'candidate_at':None,'recorded_at':'2026-11-12T01:00:00Z'},
        {'trade_date':'2026-11-09','round':'morning','task':'task3','symbol':'ADVANC',
         'status':'incomplete_prediction','prediction':101.5,'actual':100.0,'baseline':100.5,
         'actual_finality':'provisional','actual_source':'pi_securities_mt5','actual_hash':'b'*64,
         'attempt_id':'replay-t3','replay':True,'candidate_at':None,'recorded_at':'2026-11-12T01:00:00Z'},
        {'trade_date':'2026-11-10','round':'afternoon','task':'task3','symbol':'KBANK',
         'status':'scored','prediction':110.0,'actual':100.0,'baseline':100.0,
         'actual_finality':'final','actual_source':'set_web_daily','attempt_id':'live-t3','replay':False},
        {'trade_date':'2026-11-10','round':'morning','task':'task2','symbol':'KBANK','status':'unselected'},
    ]
    payload=workbench_evaluation._dashboard_summary([],[],[])
    payload['slots']=rows
    workbook=load_workbook(BytesIO(workbench_evaluation.metrics_xlsx(payload)),data_only=True)
    assert workbook.sheetnames==['Daily','Cumulative']
    daily=workbook['Daily']
    headers=[cell.value for cell in daily[1]]
    assert daily.max_row==4  # all three selected candidates, including both replay slots
    replay_rows=[dict(zip(headers,[cell.value for cell in daily[row]])) for row in (2,3)]
    assert all(row['Evidence']=='Replay / incomplete' for row in replay_rows)
    assert {row['Attempt ID'] for row in replay_rows}=={'replay-t2','replay-t3'}
    assert next(row for row in replay_rows if row['Task']=='task2')['Session reference open / anchor (THB)']==100.0
    assert next(row for row in replay_rows if row['Task']=='task3')['Actual bar close (THB)']==100.0
    cumulative=workbook['Cumulative']
    ch=[cell.value for cell in cumulative[1]]
    overall_task3=dict(zip(ch,[cell.value for cell in cumulative[3]]))
    assert overall_task3['N included in metric']==2
    assert overall_task3['N replay included']==1
    assert overall_task3['MAE (THB)']==5.75
    from src.live_fetcher.operations.server import Application
    seen=[]
    monkeypatch.setattr(workbench_evaluation,'read',lambda **kwargs: seen.append(kwargs) or {'dashboard':payload})
    app=Application(storage=None,fetch_action=None,fetch_secret='test-secret')
    status,content_type,body=app.handle('GET','/api/workbench/metrics-export.xlsx?through=2026-11-11',{})
    assert status==200 and content_type=='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    assert seen==[{'through_text':'2026-11-11'}] and body[:2]==b'PK'
