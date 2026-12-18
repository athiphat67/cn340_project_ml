"""Isolated evidence of outbox, ledger readback, metrics API and dashboard rendering."""
from datetime import date
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from api.metrics import read_metrics
from api.rounds import read_rounds
from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox
from src.live_fetcher.prediction.prediction_runner import record_round_request
from test_round_metrics_api import POLICY, fixture_data
from test_round_evaluation import attempt as fixture_attempt, outcome as fixture_outcome


@pytest.mark.skipif(shutil.which('node') is None, reason='Node.js is required for dashboard rendering')
def test_isolated_outbox_to_final_outcome_metrics_and_dashboard(tmp_path):
    attempts, outcomes = fixture_data()
    attempt = {**attempts[0], 'request_key': 'request-one'}
    identity = tuple(attempt[k] for k in ('contract_version', 'trade_date', 'symbol', 'task', 'round'))
    request = {'request_key': 'request-one', 'attempt_id': attempt['attempt_id'],
               'slot': {k: attempt[k] for k in ('contract_version', 'trade_date', 'symbol', 'task', 'round')},
               'attempt': {'issued_at': attempt['issued_at'], 'prediction_label': 'Up'}}

    class Ledger:
        def __init__(self):
            self.attempts, self.outcomes, self.writes = [], [], 0
        def find_prediction_round_attempt(self, req):
            return next((r for r in self.attempts if r['request_key'] == req['request_key']), None)
        def record_prediction_round_attempt(self, req):
            self.writes += 1
            self.attempts.append(attempt)
            return attempt
        def prediction_round_slots(self, **kwargs):
            return []
        def prediction_round_attempts(self, **kwargs):
            return self.attempts
        def prediction_round_outcomes(self, **kwargs):
            return self.outcomes
        def complete_prediction_round_read(self, method, *, identity, **kwargs):
            return method()

    ledger = Ledger()
    outbox = DurablePredictionOutbox(tmp_path, verify=False)
    outbox.enqueue(identity, request, queued_at=attempt['issued_at'])
    saved = record_round_request(ledger, outbox.get_pending(identity))
    outbox.acknowledge(request['request_key'], acknowledged_at=attempt['created_at'], persisted_row=saved)
    assert outbox.get_pending(identity) is None
    assert record_round_request(ledger, request) == saved and ledger.writes == 1

    ledger.outcomes = outcomes  # Isolated reviewed fixture, not a production outcome.
    ledger.attempts.append(fixture_attempt('task3', 'morning', value=100.0, attempt_id='task3'))
    ledger.outcomes.append(fixture_outcome('task3', 'morning', actual=101.0))
    degraded = fixture_attempt('task2', 'morning', symbol='KBANK', value='Up', attempt_id='degraded')
    degraded['audit'] = {'input_reason': 'authorized_incomplete_inputs: fixture degraded source'}
    ledger.attempts.append(degraded)
    ledger.outcomes.append(fixture_outcome('task2', 'morning', symbol='KBANK'))
    recovered = fixture_attempt('task3', 'afternoon', symbol='KBANK', value=100.0,
                                attempt_id='recovered', created='2026-11-09T13:01:00+07:00')
    recovered['execution_mode'] = 'MANUAL_RECOVERY'
    ledger.attempts.append(recovered)
    ledger.outcomes.append(fixture_outcome('task3', 'afternoon', symbol='KBANK'))
    late = fixture_attempt('task3', 'afternoon', symbol='ADVANC', value=100.0,
                           attempt_id='late', created='2026-11-09T13:01:00+07:00')
    ledger.attempts.append(late)
    ledger.outcomes.append(fixture_outcome('task3', 'afternoon', symbol='ADVANC'))
    recovered_ontime = fixture_attempt('task2', 'afternoon', symbol='KBANK', value='Up', attempt_id='recovered-ontime')
    recovered_ontime['execution_mode'] = 'MANUAL_RECOVERY'
    ledger.attempts.append(recovered_ontime)
    ledger.outcomes.append(fixture_outcome('task2', 'afternoon', symbol='KBANK'))
    status, rounds = read_rounds(ledger, {'date': ['2026-11-09'], 'round': ['morning']})
    assert status == 200
    target = next(x for x in rounds['slots'] if x['task'] == 'task2' and x['symbol'] == 'ADVANC')
    assert target['prediction']['label'] == 'Up' and target['evaluation_eligibility'] == 'ELIGIBLE'
    assert target['result_status'] == 'ON_TIME'
    excluded = next(x for x in rounds['slots'] if x['task'] == 'task2' and x['symbol'] == 'KBANK')
    assert excluded['result_status'] == 'DEGRADED' and excluded['evaluation_eligibility'] == 'degraded_input_excluded'
    _, afternoon = read_rounds(ledger, {'date': ['2026-11-09'], 'round': ['afternoon']})
    assert next(x for x in afternoon['slots'] if x['task'] == 'task3' and x['symbol'] == 'KBANK')['result_status'] == 'RECOVERED_LATE'
    assert next(x for x in afternoon['slots'] if x['task'] == 'task3' and x['symbol'] == 'ADVANC')['result_status'] == 'LATE'
    recovered_slot = next(x for x in afternoon['slots'] if x['task'] == 'task2' and x['symbol'] == 'KBANK')
    assert recovered_slot['result_status'] == 'RECOVERED' and recovered_slot['evaluation_eligibility'] == 'prediction_missing'
    status, metrics = read_metrics(ledger, {'contract_version': [POLICY.contract_version],
        'from': ['2026-11-09'], 'to': ['2026-11-09']}, today=date(2026, 11, 9))
    assert status == 200
    groups = {group['task']: group for group in metrics['groups']}
    assert groups['task2']['accuracy'] == 1 and groups['task2']['symbol'] == 'ADVANC'
    assert groups['task3']['mae'] == 1 and groups['task3']['rmse'] == 1
    assert not any(group['symbol'] == 'KBANK' for group in metrics['groups'])

    module = (Path(__file__).resolve().parents[1] / 'public/dashboard/round_view.js').as_uri()
    script = f'''
      import assert from 'node:assert/strict'; import fs from 'node:fs';
      import {{renderRoundMetrics}} from {json.dumps(module)};
      class E {{ constructor() {{this.children=[];this.textContent='';}} append(c) {{this.children.push(c);}} replaceChildren() {{this.children=[];}} }}
      const mount=new E(); globalThis.document={{querySelector:()=>mount,createElement:()=>new E()}};
      renderRoundMetrics(JSON.parse(fs.readFileSync(0,'utf8')));
      const text=e=>e.textContent+' '+e.children.map(text).join(' ');
      assert.match(text(mount),/Accuracy 100.0%/);
      assert.match(text(mount),/MAE 1.0000 THB/);
    '''
    result = subprocess.run([shutil.which('node'), '--input-type=module', '-e', script],
                            input=json.dumps(metrics), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
