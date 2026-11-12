"""Inspect candidate actuals without approving or writing canonical outcomes."""
from __future__ import annotations

from datetime import datetime, time

from ..prediction.prediction_schedule import THAI, load_round_policy, round_slots_for_date
from ..dashboard.round_evaluation import build_round_outcome


def _latest_bar_revisions(bars, symbol, day):
    revisions = {}
    for row in bars:
        if (row['symbol'] != symbol or row['trade_date'] != day.isoformat()
                or row['source'] != 'pi_securities_mt5' or not row['complete'] or row['is_imputed']):
            continue
        event = datetime.fromisoformat(row['event_start']).astimezone(THAI)
        received = datetime.fromisoformat(row['received_at']).astimezone(THAI)
        ingested = datetime.fromisoformat(row.get('ingested_at', row['received_at'])).astimezone(THAI)
        current = revisions.get(event)
        if current is None or (received, ingested) > current[0]:
            revisions[event] = ((received, ingested), row)
    return [item[1] for _, item in sorted(revisions.items())]


def preview_outcomes(bars, daily, day, now, *, d1_crosschecked_daily=()):
    """Build provisional or final outcomes from exact bar and source evidence."""
    policy = load_round_policy()
    results = []
    for slot in round_slots_for_date(day, policy=policy):
        candidates = _latest_bar_revisions(bars, slot.symbol, day)
        end = datetime.combine(day, time(12, 30) if slot.round == 'morning' else time(16, 30), tzinfo=THAI)
        result = {'contract_version': slot.contract_version, 'trade_date': slot.trade_date.isoformat(),
                  'task': slot.task, 'symbol': slot.symbol, 'round': slot.round,
                  'target_definition_id': slot.target_definition_id, 'status': 'BLOCKED', 'reason': 'actual_not_available'}
        if now <= end:
            result['reason'] = 'target_not_finished'
            results.append(result)
            continue
        actual = None
        preliminary = False
        finality_evidence = None
        if slot.round == 'morning':
            actual = next((r for r in candidates if datetime.fromisoformat(r['event_end']) == end
                           and datetime.fromisoformat(r['received_at']) > end), None)
            verified = next((r for r in d1_crosschecked_daily if r['symbol'] == slot.symbol
                             and r['trade_date'] == day.isoformat()
                             and r['source'] == 'mt5_1m_derived'), None)
            finality_at = datetime.combine(day, time(16, 40), tzinfo=THAI)
            verified_event_end = (datetime.fromisoformat(verified['event_end']).astimezone(THAI)
                                  if verified and verified.get('event_end') else None)
            verified_receipt = (datetime.fromisoformat(verified['received_at']).astimezone(THAI)
                                if verified and verified.get('received_at') else None)
            preliminary = bool(actual is not None and (verified_event_end is None or verified_event_end < end
                or verified_receipt is None or verified_receipt <= finality_at or now <= finality_at))
            if not preliminary and actual is not None:
                finality_evidence = {'source': verified['source'], 'received_at': verified['received_at'],
                                     'content_hash': verified['content_hash'], 'event_end': verified['event_end']}
        else:
            actuals = [r for r in daily if r['symbol'] == slot.symbol and r['trade_date'] == day.isoformat()
                       and r['source'] == 'set_web_daily'
                       and datetime.fromisoformat(r['received_at']).astimezone(THAI) > end]
            actual = max(actuals, key=lambda r: (datetime.fromisoformat(r['received_at']).astimezone(THAI),
                datetime.fromisoformat(r.get('ingested_at', r['received_at'])).astimezone(THAI)), default=None)
            if actual is None:
                verified = next((r for r in d1_crosschecked_daily if r['symbol'] == slot.symbol
                    and r['trade_date'] == day.isoformat() and r['source'] == 'mt5_1m_derived'), None)
                finality_at = datetime.combine(day, time(16, 40), tzinfo=THAI)
                verified_event_end = (datetime.fromisoformat(verified['event_end']).astimezone(THAI)
                                      if verified and verified.get('event_end') else None)
                verified_receipt = (datetime.fromisoformat(verified['received_at']).astimezone(THAI)
                                    if verified and verified.get('received_at') else None)
                if (verified_event_end is not None and verified_event_end >= end and verified_receipt is not None
                        and verified_receipt > finality_at and now > finality_at):
                    if not isinstance(verified.get('fields'), dict) or 'close' not in verified['fields']:
                        verified = None
                if verified is not None and verified_event_end is not None and verified_event_end >= end and verified_receipt is not None \
                        and verified_receipt > finality_at and now > finality_at:
                    actual = {'symbol': slot.symbol, 'trade_date': day.isoformat(), 'source': 'mt5_1m_derived',
                        'received_at': verified['received_at'], 'content_hash': verified['content_hash'],
                        'fields': verified['fields']}
                    preliminary = True
                    finality_evidence = {'source': verified['source'], 'received_at': verified['received_at'],
                                         'content_hash': verified['content_hash'], 'event_end': verified['event_end']}
        if actual is None:
            results.append(result)
            continue
        result.update(actual_value=actual['fields']['close'], actual_source=actual['source'],
                      actual_received_at=actual['received_at'], actual_hash=actual['content_hash'])
        ref = None
        reference_coverage = None
        if slot.task == 'task2':
            if slot.round == 'morning':
                eligible = [r for r in candidates if time(10) <= datetime.fromisoformat(r['event_start']).astimezone(THAI).time() < time(12, 30)]
                ref = eligible[0] if eligible else None
                if ref is not None and datetime.fromisoformat(ref['event_start']).astimezone(THAI).time() != time(10):
                    ref = None
            else:
                eligible = [r for r in candidates if time(13, 55) <= datetime.fromisoformat(r['event_start']).astimezone(THAI).time() < time(16, 30)]
                # A bounded historical fetch must reach before the search window.
                covered = any(datetime.fromisoformat(r['event_start']).astimezone(THAI).time() < time(13, 55) for r in candidates)
                ref = eligible[0] if eligible and covered else None
                reference_coverage = {
                    'window_start': datetime.combine(day, time(13, 55), tzinfo=THAI).isoformat(),
                    'window_end': end.isoformat(), 'pre_window_observed': covered,
                    'observed_in_window': len(eligible),
                    'first_observed_start': eligible[0]['event_start'] if eligible else None,
                }
            if ref is None:
                result['reason'] = 'reference_or_coverage_missing'
                results.append(result)
                continue
            result.update(reference_value=ref['fields']['open'], reference_start=ref['event_start'],
                          reference_source=ref['source'], reference_received_at=ref['received_at'],
                          reference_hash=ref['content_hash'])
            if reference_coverage is not None:
                result['reference_coverage'] = reference_coverage
        if preliminary:
            result.update(status='PRELIMINARY', reason='official_finality_pending',
                provenance={'source': actual['source'], 'received_at': actual['received_at'],
                    'content_hash': actual['content_hash'], 'finality': 'provisional',
                    'actual_approved': False, 'policy_version': policy.contract_version,
                    'reference_coverage': reference_coverage})
            if slot.task == 'task2':
                result['provenance'].update(reference_approved=True, reference_source=ref['source'],
                    reference_received_at=ref['received_at'], reference_content_hash=ref['content_hash'],
                    reference_bar_start=ref['event_start'], reference_field='open')
            result['evidence'] = {key: result[key] for key in (
                'actual_value', 'actual_source', 'actual_received_at', 'actual_hash',
                'reference_value', 'reference_start', 'reference_source', 'reference_received_at', 'reference_hash',
                'reference_coverage', 'provenance') if key in result}
            results.append(result)
            continue
        target = policy.target(slot.task, slot.round)
        provenance = {'source': actual['source'], 'received_at': actual['received_at'],
            'content_hash': actual['content_hash'], 'finality': 'final',
            'finality_basis': ('Pi MT5 M1/D1 OHLCV parity verified after 16:40 ICT'
                               if slot.round == 'morning' else 'official SET daily close'),
            'policy_version': policy.contract_version, 'actual_approved': True,
            'finality_evidence': finality_evidence,
            'reference_coverage': reference_coverage}
        if slot.task == 'task2':
            provenance.update(reference_approved=True, reference_source=ref['source'],
                reference_received_at=ref['received_at'], reference_content_hash=ref['content_hash'],
                reference_bar_start=ref['event_start'], reference_field='open')
        try:
            outcome = build_round_outcome(trade_date=day.isoformat(), symbol=slot.symbol,
                task=slot.task, round_name=slot.round, actual_value=actual['fields']['close'],
                reference_value=ref['fields']['open'] if slot.task == 'task2' else None,
                reference_kind=target.reference_kind if slot.task == 'task2' else None,
                provenance=provenance, policy=policy)
        except (KeyError, ValueError, TypeError) as error:
            result['reason'] = 'outcome_contract_rejected:' + type(error).__name__
            results.append(result)
            continue
        result.update(status='READY', reason='validated_final_candidate', outcome=outcome)
        results.append(result)
    return results


def write_outcomes_with_readback(storage, rows):
    """Write idempotently through the existing RPC and verify each exact row."""
    results = []
    for row in rows:
        outcome = row['outcome']
        try:
            saved = None
            for attempt in range(2):
                try:
                    saved = storage.record_prediction_round_outcome(outcome)
                    break
                except Exception:
                    if attempt:
                        raise
            readback = storage.prediction_round_outcomes(contract_version=outcome['contract_version'],
                trade_from=outcome['trade_date'], trade_to=outcome['trade_date'],
                symbol=outcome['symbol'], task=outcome['task'], round_name=outcome['round'], limit=10)
            fields = ('contract_version', 'trade_date', 'symbol', 'task', 'round', 'target_definition_id',
                      'actual_value', 'value_label', 'value_numeric', 'reference_kind', 'reference_value', 'provenance')
            matches = [item for item in readback if all(item.get(key) == outcome.get(key) for key in fields)]
            if len(matches) != 1:
                raise RuntimeError('round outcome database readback mismatch')
            results.append({**saved, 'readback': 'PASS'})
        except Exception as error:
            results.append({'task': outcome['task'], 'symbol': outcome['symbol'],
                'round': outcome['round'], 'status': 'FAILED', 'reason': type(error).__name__})
    return results
