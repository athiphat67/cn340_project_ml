"""Local-only experimental outcome resolution and scoring for WB4."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
import hashlib
from io import BytesIO
import json
import math
import os
import subprocess
from pathlib import Path
from uuid import uuid4

from ..dashboard.round_evaluation import CLASS_LABELS, validate_round_outcome
from ..prediction.prediction_schedule import THAI, load_local_first_policy, load_round_policy
from . import local_data, local_fallback, workbench
from .round_outcome_preview import preview_outcomes

_EVALUATOR = "wb4-experimental-v1"
_MIN_METRIC_SAMPLES = 30
_ROOT = Path(__file__).resolve().parents[3]


def ensure_schema():
    """Create additive experimental tables in the existing loopback database."""
    workbench.ensure_schema()
    # daily_market_history is part of the local resolver's explicit catch-up path.
    # Keep this narrow and repeatable; do not replay the hosted prediction-ledger migration.
    workbench._psql("""create table if not exists public.daily_market_history (
        source text not null default 'set_web_daily' check (source = 'set_web_daily'),
        symbol text not null check (symbol in ('ADVANC', 'KBANK')),
        source_symbol text not null,
        market text not null default 'SET' check (market = 'SET'),
        currency text not null default 'THB' check (currency = 'THB'),
        interval text not null default '1d' check (interval = '1d'),
        trade_date date not null,
        open numeric not null check (open > 0),
        high numeric not null check (high > 0),
        low numeric not null check (low > 0),
        close numeric not null check (close > 0),
        volume numeric not null check (volume >= 0),
        price_basis text not null default 'as_published' check (price_basis = 'as_published'),
        retrieved_at timestamptz not null,
        raw_sha256 text not null check (raw_sha256 ~ '^[0-9a-f]{64}$'),
        recorded_at timestamptz not null default clock_timestamp(),
        primary key (source, symbol, trade_date),
        check (high >= greatest(open, close, low)),
        check (low <= least(open, close, high))
      );
      alter table public.daily_market_history add column if not exists recorded_at
        timestamptz not null default clock_timestamp();
      create index if not exists daily_market_history_chart_idx
        on public.daily_market_history (source, symbol, trade_date asc);
      alter table public.daily_market_history enable row level security;
      revoke all on table public.daily_market_history from public, anon, authenticated;
      grant select, insert, update, delete on table public.daily_market_history to service_role;
      notify pgrst, 'reload schema';
    """)
    workbench._psql("""create table if not exists public.workbench_outcomes(
      outcome_id uuid primary key, resolution_key text not null unique,
      contract_version text not null, trade_date date not null, round text not null,
      task text not null, symbol text not null, target_definition_id text not null,
      status text not null, reason text, outcome jsonb, created_at timestamptz not null default clock_timestamp());
      create index if not exists workbench_outcomes_slot_idx on public.workbench_outcomes
        (contract_version,trade_date,round,task,symbol,created_at desc);
      create table if not exists public.workbench_evaluations(
      evaluation_id uuid primary key, evaluation_key text not null unique,
      attempt_id uuid not null references public.workbench_attempts(attempt_id),
      run_id uuid not null references public.workbench_runs(run_id),
      outcome_id uuid references public.workbench_outcomes(outcome_id),
      contract_version text not null, trade_date date not null, round text not null,
      task text not null, symbol text not null, release_id text, snapshot_id text,
      run_mode text not null, status text not null, reason text, predicted_value jsonb,
      readiness text, verified_live_eligible boolean not null default false,
      evaluator_version text not null, created_at timestamptz not null default clock_timestamp());
      alter table public.workbench_evaluations add column if not exists run_id uuid references public.workbench_runs(run_id);
      create index if not exists workbench_evaluations_slot_idx on public.workbench_evaluations
        (trade_date,round,task,symbol,release_id,created_at desc);
      update public.workbench_evaluations e set run_id=a.run_id from public.workbench_attempts a
        where e.attempt_id=a.attempt_id and e.run_id is null;
      alter table public.workbench_evaluations alter column run_id set not null;
    """)


def _sql(value):
    return str(value).replace("'", "''")


def _json(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _resolution_key(row):
    payload = row.get("outcome") or row.get("evidence") or {key: row.get(key) for key in (
        "contract_version", "trade_date", "round", "task", "symbol", "target_definition_id", "status", "reason")}
    return hashlib.sha256(_json(payload).encode()).hexdigest()


def _same_set_row(existing: dict, candidate: dict) -> bool:
    return (existing.get("source") == candidate.get("source") == "set_web_daily"
        and existing.get("symbol") == candidate.get("symbol")
        and existing.get("source_symbol") == candidate.get("source_symbol")
        and existing.get("price_basis", "as_published") == candidate.get("price_basis", "as_published")
        and all(float(existing[name]) == float(candidate[name])
                for name in ("open", "high", "low", "close", "volume")))


def _catch_up_set_history(store, day: date, now: datetime, *, fetcher=None):
    """Fetch only from the explicit resolver action; append missing rows and verify local readback."""
    final_cutoff = datetime.combine(day, datetime.min.time(), tzinfo=THAI).replace(hour=16, minute=30)
    if now.astimezone(THAI) <= final_cutoff:
        return {"status": "NOT_DUE"}
    fetcher = fetcher or (lambda: local_fallback.fetch_set_daily(
        os.environ.get("CN340_SET_PYTHON") or str(_ROOT / ".venv-collector/bin/python"), through_date=day))
    try:
        records, errors = fetcher()
    except Exception as error:
        return {"status": "FETCH_FAILED", "reason": type(error).__name__}
    if errors:
        return {"status": "FETCH_PARTIAL", "errors": errors}
    fetched = {}
    for record in records:
        if record.get("source") == "set_web_daily" and record.get("trade_date") == day.isoformat():
            fetched[record["symbol"]] = record
    if set(fetched) != {"ADVANC", "KBANK"}:
        return {"status": "FETCH_PARTIAL", "missing_symbols": sorted({"ADVANC", "KBANK"} - fetched.keys())}
    candidates = []
    revised = []
    for symbol, record in fetched.items():
        row = {"source": "set_web_daily", "symbol": symbol, "source_symbol": record["provider_symbol"],
            "market": "SET", "currency": "THB", "interval": "1d", "trade_date": day.isoformat(),
            **record["fields"], "price_basis": record["price_basis"],
            "retrieved_at": record["received_at"], "raw_sha256": record["content_hash"]}
        existing = store.daily_market_rows(symbol, day.isoformat(), day.isoformat(), limit=1)
        if existing:
            if not any(_same_set_row(old, row) for old in existing):
                revised.append({"symbol": symbol,
                    "existing_hashes": [old.get("raw_sha256") for old in existing], "record": record})
        else:
            candidates.append(row)
    if candidates:
        store.insert_daily_market_history_if_absent(candidates)
    if revised:
        for row in candidates:
            readback = store.daily_market_rows(row["symbol"], day.isoformat(), day.isoformat(), limit=1)
            if len(readback) != 1 or not any(_same_set_row(item, row) for item in readback):
                return {"status": "READBACK_FAILED", "symbol": row["symbol"]}
        return {"status": "SOURCE_REVISION", "revisions": [
            {"symbol": item["symbol"], "existing_hashes": item["existing_hashes"],
             "fetched_hash": item["record"]["content_hash"]} for item in revised],
            "fresh_records": [item["record"] for item in revised]}
    for symbol, record in fetched.items():
        expected = {"source": "set_web_daily", "symbol": symbol,
            "source_symbol": record["provider_symbol"], "raw_sha256": record["content_hash"], **record["fields"]}
        readback = store.daily_market_rows(symbol, day.isoformat(), day.isoformat(), limit=1)
        if len(readback) != 1 or not any(_same_set_row(item, expected) for item in readback):
            return {"status": "READBACK_FAILED", "symbol": symbol}
    return {"status": "READBACK_VERIFIED", "rows": len(fetched)}


def _stored_set_history_is_final(store, day: date) -> bool:
    """Use already-imported official closes before starting another browser fetch."""
    for symbol in ("ADVANC", "KBANK"):
        rows = store.daily_market_rows(symbol, day.isoformat(), day.isoformat(), limit=1)
        if len(rows) != 1:
            return False
        row = rows[0]
        try:
            received = datetime.fromisoformat(row["retrieved_at"].replace("Z", "+00:00"))
            close = float(row["close"])
        except (KeyError, TypeError, ValueError):
            return False
        if (row.get("source") != "set_web_daily" or row.get("price_basis") != "as_published"
                or len(row.get("raw_sha256") or "") != 64 or not math.isfinite(close) or close <= 0
                or received.astimezone(THAI).date() <= day):
            return False
    return True


def _stored_yahoo_bars(store, day: date, now: datetime):
    """Stored Yahoo minute bars for one day; preview_outcomes decides whether they may be used."""
    if not hasattr(store, "read_bars"):
        return []
    start = datetime.combine(day, datetime.min.time(), THAI)
    return store.read_bars(("ADVANC", "KBANK"), "1m", (start, start + timedelta(days=1)), now,
                           source="yahoo_chart_1m").records


def _load_truth(day: date, now: datetime, *, store=None, catch_up=None):
    """Use stored minute bars (MT5, plus Yahoo for days MT5 does not cover) and official SET daily rows."""
    store = store or local_data.local_storage()
    bars, d1 = local_fallback.mt5_records_from_storage(store, now=now,
        date_from=day.isoformat(), date_to=day.isoformat())
    derived = local_fallback.derive_mt5_daily(bars, d1)
    bars = [*bars, *_stored_yahoo_bars(store, day, now)]
    daily = []
    daily_error = None
    for symbol in ("ADVANC", "KBANK"):
        cursor = day - timedelta(days=30)
        end = day
        try:
            while cursor <= end:
                chunk = min(end, cursor + timedelta(days=30))
                for row in store.daily_market_rows(symbol, cursor.isoformat(), chunk.isoformat(), limit=31):
                    daily.append({"symbol": row["symbol"], "trade_date": row["trade_date"],
                        "source": row["source"], "received_at": row["retrieved_at"],
                        "ingested_at": row.get("recorded_at", row["retrieved_at"]),
                        "content_hash": row["raw_sha256"], "fields": {key: row[key] for key in
                            ("open", "high", "low", "close", "volume")}})
                cursor = chunk + timedelta(days=1)
        except Exception as error:
            # Missing local official-close storage must produce an unavailable outcome,
            # never trigger a remote read or substitute another source.
            daily_error = type(error).__name__
    if catch_up and catch_up.get("status") in {"CONFLICT", "READBACK_FAILED"}:
        daily = []
    if catch_up and catch_up.get("status") == "SOURCE_REVISION":
        daily.extend({"symbol": row["symbol"], "trade_date": row["trade_date"],
            "source": row["source"], "received_at": row["received_at"],
            "ingested_at": row["ingested_at"], "content_hash": row["content_hash"],
            "fields": row["fields"]} for row in catch_up["fresh_records"])
    rows = preview_outcomes(bars, daily, day, now.astimezone(THAI), d1_crosschecked_daily=derived)
    for row in rows:
        if row["reason"] == "target_not_finished":
            row["status"] = "WAITING"
        row["actual_catch_up"] = catch_up
    if daily_error:
        for row in rows:
            if row["round"] == "afternoon" and row["reason"] == "actual_not_available":
                row["reason"] = "trusted_official_daily_source_unavailable:" + daily_error
    return rows


def _prediction(attempt, mode):
    slot, result = attempt.get("slot") or {}, attempt.get("result") or {}
    task = slot.get("task")
    output = result.get("output") if isinstance(result.get("output"), dict) else {}
    valid = (attempt.get("status") == "PASS" and result.get("inference") == "PASS"
             and isinstance(result.get("release_id"), str) and bool(result.get("release_id"))
             and isinstance(result.get("snapshot_id"), str) and bool(result.get("snapshot_id")))
    if task == "task2":
        value = output.get("label")
        valid = valid and value in CLASS_LABELS
    elif task == "task3":
        value = output.get("predicted_close")
        try:
            valid = valid and not isinstance(value, bool) and math.isfinite(float(value)) and float(value) > 0
        except (TypeError, ValueError):
            valid = False
    else:
        value = None
        valid = False
    return value, valid, result


def _persist_outcome(row):
    policy = load_round_policy()
    candidate = row.get("outcome")
    if candidate:
        _, reason = validate_round_outcome(candidate, policy=policy)
        if reason:
            row = {**row, "status": "BLOCKED", "reason": "contract_rejected:" + reason, "outcome": None}
    key = _resolution_key(row)
    outcome_id = str(uuid4())
    evidence = row.get("outcome") or row.get("evidence")
    payload = "null" if evidence is None else "'" + _sql(_json(evidence)) + "'::jsonb"
    workbench._psql("insert into public.workbench_outcomes(outcome_id,resolution_key,contract_version,trade_date,round,task,symbol,target_definition_id,status,reason,outcome) values "+
        f"('{outcome_id}','{key}','{_sql(row['contract_version'])}','{row['trade_date']}','{_sql(row['round'])}','{_sql(row['task'])}','{_sql(row['symbol'])}','{_sql(row['target_definition_id'])}','{_sql(row['status'])}','{_sql(row.get('reason') or '')}',{payload}) on conflict(resolution_key) do nothing")
    value = workbench._psql(f"select json_build_object('outcome_id',outcome_id,'resolution_key',resolution_key,'status',status,'reason',reason,'outcome',outcome,'created_at',created_at) from public.workbench_outcomes where resolution_key='{key}'")
    return json.loads(value)


def _persist_evaluation(attempt, run, row, outcome_row=None):
    slot = attempt["slot"]
    predicted, eligible, result = _prediction(attempt, run["mode"])
    outcome_id = outcome_row.get("outcome_id") if outcome_row else None
    status = "SCORED" if eligible and outcome_row and outcome_row.get("status") == "READY" else "INELIGIBLE" if not eligible else row["status"]
    reason = None if status == "SCORED" else "prediction_not_eligible" if status == "INELIGIBLE" else row.get("reason")
    key_basis = f"{attempt['attempt_id']}:{outcome_id or row['resolution_key']}:{_EVALUATOR}"
    evaluation_key = hashlib.sha256(key_basis.encode()).hexdigest()
    evaluation_id = str(uuid4())
    predicted_json = "null" if predicted is None else "'" + _sql(_json(predicted)) + "'::jsonb"
    workbench._psql("insert into public.workbench_evaluations(evaluation_id,evaluation_key,attempt_id,run_id,outcome_id,contract_version,trade_date,round,task,symbol,release_id,snapshot_id,run_mode,status,reason,predicted_value,readiness,verified_live_eligible,evaluator_version) values "+
        f"('{evaluation_id}','{evaluation_key}','{attempt['attempt_id']}','{run['run_id']}',{('null' if not outcome_id else chr(39)+outcome_id+chr(39))},'{_sql(slot.get('contract_version') or 'cn340-two-round-v1')}','{slot['trade_date']}','{slot['round']}','{slot['task']}','{slot['symbol']}','{_sql(result.get('release_id') or '')}','{_sql(result.get('snapshot_id') or '')}','{run['mode']}','{status}','{_sql(reason or '')}',{predicted_json},'{_sql(result.get('readiness') or result.get('input_quality') or 'UNKNOWN')}',{str(result.get('verified_live_eligible') is True).lower()},'{_EVALUATOR}') on conflict(evaluation_key) do update set status=excluded.status,reason=excluded.reason,run_id=excluded.run_id")


def resolve(day_text: str, round_name: str = "both", *, refresh_bars=False):
    day = date.fromisoformat(day_text)
    if day.isoformat() != day_text or round_name not in {"morning", "afternoon", "both"}:
        raise ValueError("invalid evaluation date or round")
    ensure_schema()
    now = datetime.now(UTC)
    bar_refresh = {"status": "NOT_REQUESTED"}
    if refresh_bars:
        try:
            fetched = subprocess.run([workbench._project_python(), '-m',
                'src.live_fetcher.operations.local_data', 'fetch', '--date', day_text, '--round', round_name],
                cwd=_ROOT, capture_output=True, text=True, timeout=180)
            stages = [json.loads(line) for line in fetched.stdout.splitlines() if line.startswith('{')]
            report = next((row for row in stages if row.get('stage') == 'MT5_PERSIST_READBACK'), {})
            bar_refresh = {"status": "READBACK_VERIFIED" if fetched.returncode == 0 and report.get('status') == 'PASS'
                else "FETCH_FAILED", "readback_rows": report.get('readback_rows')}
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            bar_refresh = {"status": "FETCH_FAILED", "reason": type(error).__name__}
    store = local_data.local_storage()
    if round_name in {"afternoon", "both"} and _stored_set_history_is_final(store, day):
        catch_up = {"status": "READBACK_VERIFIED", "rows": 2, "source": "stored_set_daily_history"}
    else:
        catch_up = (_catch_up_set_history(store, day, now)
                    if round_name in {"afternoon", "both"} else {"status": "NOT_REQUESTED"})
    outcomes = _load_truth(day, now, store=store, catch_up=catch_up)
    if round_name != "both":
        outcomes = [row for row in outcomes if row["round"] == round_name]
    persisted = {}
    for row in outcomes:
        persisted[(row["round"], row["task"], row["symbol"])] = _persist_outcome(row)
    runs = workbench.read(day_text, limit=1000)
    count = 0
    for run in runs:
        for attempt in run.get("attempts", []):
            slot = attempt.get("slot") or {}
            if round_name != "both" and slot.get("round") != round_name:
                continue
            key = (slot.get("round"), slot.get("task"), slot.get("symbol"))
            row = next((item for item in outcomes if (item["round"], item["task"], item["symbol"]) == key), None)
            if row is None:
                continue
            _persist_evaluation(attempt, run, persisted[key], persisted[key])
            count += 1
    catch_up_report = {key: value for key, value in catch_up.items() if key != "fresh_records"}
    return {"date": day_text, "round": round_name, "resolution_count": len(outcomes),
        "evaluation_count": count, "outcomes": list(persisted.values()),
        "actual_catch_up": catch_up_report, "bar_refresh": bar_refresh, "verified_live_eligible": False}


def _metrics(samples, *, task=None, pending_reason=None):
    """Calculate defined metrics at any N; small cohorts are labeled descriptive."""
    task = task or (samples[0].get("task") if samples else None)
    n = len(samples)
    result = {"sample_size": n, "unique_target_count": n,
        "metric_status": "PENDING" if not n else "SMALL_SAMPLE" if n < _MIN_METRIC_SAMPLES else "ELIGIBLE"}
    if n < _MIN_METRIC_SAMPLES:
        result["required_sample_size"] = _MIN_METRIC_SAMPLES
        result["small_sample_note"] = f"Descriptive only: {n} unique target(s); {_MIN_METRIC_SAMPLES} are recommended."
    if not n:
        result["pending_reason"] = pending_reason or "no_selected_candidate_or_actual"
        return result
    if task == "task2":
        matrix = {actual: {pred: 0 for pred in CLASS_LABELS} for actual in CLASS_LABELS}
        for sample in samples:
            matrix[sample["actual"]][sample["prediction"]] += 1
        total = sum(matrix[a][p] for a in CLASS_LABELS for p in CLASS_LABELS)
        tp = matrix["Up"]["Up"]
        fp = matrix["Not Up"]["Up"]
        fn = matrix["Up"]["Not Up"]
        tn = matrix["Not Up"]["Not Up"]
        precision_denominator = tp + fp
        recall_denominator = tp + fn
        specificity_denominator = tn + fp
        f1_denominator = 2 * tp + fp + fn
        positive_actual = sum(matrix["Up"].values())
        negative_actual = sum(matrix["Not Up"].values())
        probabilities = [sample.get("probability_up") for sample in samples]
        valid_probabilities = all(not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(value) and 0 <= value <= 1
            for value in probabilities)
        probability_rmse = (math.sqrt(sum((float(probability) - (sample["actual"] == "Up")) ** 2
            for sample, probability in zip(samples, probabilities)) / n) if valid_probabilities else None)
        result.update(accuracy=sum(matrix[label][label] for label in CLASS_LABELS) / total,
            confusion_matrix={"labels": list(CLASS_LABELS), "rows_are": "actual", "columns_are": "predicted",
                "values": [[matrix[a][p] for p in CLASS_LABELS] for a in CLASS_LABELS]},
            sample_results=[{"trade_date": sample.get("trade_date"), "actual": sample["actual"],
                "prediction": sample["prediction"], "correct": sample["actual"] == sample["prediction"],
                "probability_up": sample.get("probability_up"), "candidate_at": sample.get("candidate_at"),
                "candidate_time_source": sample.get("candidate_time_source"),
                "recorded_at": sample.get("recorded_at")} for sample in samples],
            precision_up=(tp / precision_denominator if precision_denominator else None),
            precision_up_reason=None if precision_denominator else "no_predicted_up",
            recall_up=(tp / recall_denominator if recall_denominator else None),
            recall_up_reason=None if recall_denominator else "no_actual_up",
            specificity=(tn / specificity_denominator if specificity_denominator else None),
            specificity_reason=None if specificity_denominator else "no_actual_not_up",
            f1_up=(2 * tp / f1_denominator if f1_denominator else None),
            f1_up_reason=None if f1_denominator else "no_actual_or_predicted_up",
            balanced_accuracy=((tp / positive_actual + matrix["Not Up"]["Not Up"] / negative_actual) / 2
                if positive_actual and negative_actual else None),
            balanced_accuracy_reason=None if positive_actual and negative_actual else "both_actual_classes_required",
            probability_rmse=probability_rmse,
            probability_rmse_reason=None if valid_probabilities else "probability_up_not_stored_for_all_samples",
            probability_rmse_semantics="RMSE of stored P(Up) scores against the binary Up indicator; not a price RMSE or calibration claim.")
        return result
    errors = [float(item["prediction"]) - float(item["actual"]) for item in samples]
    result.update(mae=sum(abs(error) for error in errors) / n, mse=sum(error * error for error in errors) / n,
        rmse=math.sqrt(sum(error * error for error in errors) / n),
        sample_errors=[{"trade_date": sample.get("trade_date"), "signed_error": error,
            "absolute_error": abs(error), "candidate_at": sample.get("candidate_at"),
            "candidate_time_source": sample.get("candidate_time_source"),
            "recorded_at": sample.get("recorded_at")} for sample, error in zip(samples, errors)])
    return result


def _parse_instant(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo and parsed.utcoffset() is not None else None


def _input_profile(result):
    output = result.get("output") if isinstance(result.get("output"), dict) else {}
    metadata = result.get("model_metadata") or output.get("model_metadata") or {}
    path = metadata.get("input_path") or result.get("input_path") or result.get("source_provenance") or {}
    omit = {"received_at", "latest_received_at", "latest_event_at", "latest_event", "latest_receipt",
        "created_at", "recorded_at", "timestamp", "event_start", "event_end", "count", "records",
        "content_hash", "raw_sha256", "hash", "trade_date"}
    def stable(value):
        if isinstance(value, dict):
            return {key: stable(child) for key, child in sorted(value.items()) if key not in omit}
        if isinstance(value, list):
            return sorted((stable(child) for child in value), key=lambda item: json.dumps(item, sort_keys=True))
        return value if isinstance(value, (str, int, float, bool)) or value is None else str(value)
    stable_path = stable(path)
    signature = hashlib.sha256(_json(stable_path).encode()).hexdigest()[:12] if path else "unknown"
    def labels(value):
        if isinstance(value, dict):
            found = []
            for key, child in value.items():
                if key in {"sources", "source", "state", "quality", "qualities", "reason", "field"}:
                    found.extend([str(item) for item in child] if isinstance(child, list) else [str(child)] if child else [])
                else:
                    found.extend(labels(child))
            return found
        if isinstance(value, list):
            return [item for child in value for item in labels(child)]
        return []
    label = ", ".join(dict.fromkeys(labels(stable_path))) if path else "Input path unspecified"
    text = json.dumps(stable_path, sort_keys=True).lower()
    profile = "substituted" if any(token in text for token in ("substitution", "missing", "unverified", "fallback")) \
        else "full" if path else "unknown"
    actual_model = (metadata.get("actual_model") or metadata.get("model_name") or metadata.get("model")
        or output.get("actual_model") or output.get("model") or result.get("actual_model") or "unknown")
    return str(actual_model), signature, label, profile


def _actual_variants(outcomes):
    variants = {}
    for item in outcomes:
        if item.get("status") not in {"READY", "PRELIMINARY"}:
            continue
        evidence = item.get("outcome") if isinstance(item.get("outcome"), dict) else {}
        provenance = evidence.get("provenance") if isinstance(evidence.get("provenance"), dict) else {}
        actual = evidence.get("actual_value", evidence.get("value_numeric"))
        if actual is None:
            continue
        source = provenance.get("source") or evidence.get("actual_source") or "unknown"
        finality = provenance.get("finality") or ("final" if item.get("status") == "READY" else "provisional")
        variants.setdefault((source, finality), item)
    return list(variants.items())


def _actual_receipts(outcomes):
    receipts = []
    for item in outcomes:
        if item.get("status") not in {"READY", "PRELIMINARY"}:
            continue
        evidence = item.get("outcome") if isinstance(item.get("outcome"), dict) else {}
        if evidence.get("actual_value", evidence.get("value_numeric")) is None:
            continue
        provenance = evidence.get("provenance") if isinstance(evidence.get("provenance"), dict) else {}
        received = _parse_instant(provenance.get("received_at") or evidence.get("actual_received_at"))
        if received:
            receipts.append(received)
    return receipts


def _candidate_at(event):
    return _parse_instant(event.get("candidate_at"))


def _recorded_at(event):
    return _parse_instant(event.get("recorded_at") or event.get("selected_at"))


def _is_retrospective(attempt, recorded_at, deadline, actual_receipts):
    result = attempt.get("result") or {}
    finished = _parse_instant(result.get("attempt_finished_at") or result.get("execution_finished_at")
        or attempt.get("attempt_saved_at"))
    if (attempt.get("run_mode") == "HISTORICAL_REPLAY" or result.get("temporal_classification") == "RETROSPECTIVE"
            or (result.get("temporal_classification") in {"LATE_ROUND_AS_OF", "LATE_EXPLORATORY"})
            or (finished and finished >= deadline)):
        return True
    return bool(recorded_at and any(recorded_at >= received for received in actual_receipts))


def _cohort_metrics(day, attempt_rows, selection_rows, outcome_rows):
    """Score only explicitly selected attempts, with separate timing/finality cohorts."""
    policy = load_local_first_policy()
    attempts = {row["attempt_id"]: row for row in attempt_rows}
    slots = set()
    outcomes_by_slot = defaultdict(list)
    selections_by_slot = defaultdict(list)
    for row in attempt_rows:
        slot = row.get("slot") or {}
        key = tuple(slot.get(name) for name in ("trade_date", "round", "task", "symbol"))
        if all(key): slots.add(key)
    for row in outcome_rows:
        key = tuple(row.get(name) for name in ("trade_date", "round", "task", "symbol"))
        if all(key):
            slots.add(key)
            outcomes_by_slot[key].append(row)
    for row in selection_rows:
        key = tuple(row.get(name) for name in ("trade_date", "round", "task", "symbol"))
        if all(key):
            slots.add(key)
            selections_by_slot[key].append(row)

    cohort_names = ("at_deadline", "current_flexible", "retrospective")
    coverage = {cohort: {"target_slots": 0, "selected": 0, "with_actual": 0,
        "pending": 0, "unselected": 0, "excluded_retrospective": 0} for cohort in cohort_names}
    groups = {}
    def add(key, sample=None, pending_reason=None, attempt_id=None):
        group = groups.setdefault(key, {"samples": {}, "pending_reasons": defaultdict(int), "attempt_ids": set()})
        if sample:
            group["samples"].setdefault(sample["target_key"], sample)
            group["attempt_ids"].add(sample["selected_attempt_id"])
        elif pending_reason:
            group["pending_reasons"][pending_reason] += 1
        if attempt_id:
            group["attempt_ids"].add(attempt_id)

    for slot_key in sorted(slots):
        trade_date, round_name, task, symbol = slot_key
        if day and trade_date != day.isoformat():
            continue
        if round_name not in {"morning", "afternoon"}:
            continue
        event_rows = sorted(selections_by_slot.get(slot_key, []), key=lambda event: (
            int(event.get("revision_no", 0)), event.get("selected_at", "")))
        slot_day = date.fromisoformat(trade_date)
        deadline = policy.deadline_at(slot_day, round_name)
        outcomes = sorted(outcomes_by_slot.get(slot_key, []), key=lambda row: row.get("created_at", ""), reverse=True)
        actuals = _actual_variants(outcomes)
        actual_receipts = _actual_receipts(outcomes)
        before_deadline = []
        flexible_events = []
        for event in event_rows:
            candidate_at = _candidate_at(event)
            recorded_at = _recorded_at(event)
            attempt = attempts.get(event.get("attempt_id"))
            if (candidate_at and candidate_at < deadline and attempt
                    and attempt.get("run_mode") != "HISTORICAL_REPLAY"):
                before_deadline.append(event)
            if (candidate_at and candidate_at < deadline and attempt
                    and attempt.get("run_mode") != "HISTORICAL_REPLAY"
                    and (not actual_receipts or (recorded_at and recorded_at < min(actual_receipts)))):
                flexible_events.append(event)
        latest_event = event_rows[-1] if event_rows else None
        cohort_events = {
            "at_deadline": before_deadline[-1] if before_deadline else None,
            "current_flexible": flexible_events[-1] if flexible_events else None,
            "retrospective": latest_event,
        }
        for cohort in cohort_names:
            coverage[cohort]["target_slots"] += 1
            event = cohort_events[cohort]
            attempt = attempts.get(event.get("attempt_id")) if event else None
            candidate_at = _candidate_at(event) if event else None
            recorded_at = _recorded_at(event) if event else None
            result = (attempt.get("result") if attempt and isinstance(attempt.get("result"), dict) else {})
            pending_reason = None
            if cohort == "at_deadline" and event is None:
                pending_reason = "unselected_at_deadline"
            elif cohort == "current_flexible" and event is None:
                latest_attempt = attempts.get(latest_event.get("attempt_id")) if latest_event else None
                latest_candidate_at = _candidate_at(latest_event) if latest_event else None
                latest_recorded_at = _recorded_at(latest_event) if latest_event else None
                if latest_event is None:
                    pending_reason = "candidate_not_selected"
                elif latest_attempt is None:
                    pending_reason = "selected_attempt_missing"
                elif latest_attempt.get("run_mode") == "HISTORICAL_REPLAY":
                    pending_reason = "replay_candidate_in_retrospective_cohort"
                elif latest_recorded_at and actual_receipts and latest_recorded_at >= min(actual_receipts):
                    pending_reason = "selected_after_actual_available_retrospective_cohort"
                elif not latest_candidate_at:
                    pending_reason = "candidate_output_time_missing"
                elif latest_candidate_at >= deadline:
                    pending_reason = "late_candidate_in_retrospective_cohort"
                else:
                    pending_reason = "no_pre_actual_flexible_selection"
            elif cohort == "retrospective" and event is None:
                pending_reason = "no_retrospective_selection"
            elif attempt is None:
                pending_reason = "selected_attempt_missing"
            elif cohort == "current_flexible" and attempt.get("run_mode") == "HISTORICAL_REPLAY":
                pending_reason = "replay_candidate_in_retrospective_cohort"
            elif cohort == "current_flexible" and not candidate_at:
                pending_reason = "candidate_output_time_missing"
            elif cohort == "current_flexible" and candidate_at >= deadline:
                pending_reason = "late_candidate_in_retrospective_cohort"
            elif cohort == "retrospective" and not _is_retrospective(attempt, recorded_at, deadline, actual_receipts):
                pending_reason = "candidate_not_retrospective"

            if pending_reason:
                if pending_reason in {"selected_after_actual_available_retrospective_cohort",
                        "replay_candidate_in_retrospective_cohort", "late_candidate_in_retrospective_cohort"}:
                    coverage[cohort]["excluded_retrospective"] += 1
                else:
                    coverage[cohort]["unselected"] += 1
                group_key = (cohort, task, symbol, round_name, "unknown", "unknown", "unknown",
                    "Input path unavailable", "unknown", "unavailable", "unknown")
                add(group_key, pending_reason=pending_reason)
                continue

            coverage[cohort]["selected"] += 1
            model, path_id, path_label, input_profile = _input_profile(result)
            prediction, prediction_ok, _ = _prediction({"status": attempt.get("status"),
                "slot": attempt.get("slot") or {}, "result": result}, attempt.get("run_mode") or "PREVIEW")
            readiness = result.get("readiness") or result.get("input_quality") or "unknown"
            if not actuals:
                coverage[cohort]["pending"] += 1
                reason = (outcomes[0].get("reason") if outcomes else None) or "actual_not_available"
                group_key = (cohort, task, symbol, round_name, result.get("release_id") or "unknown",
                    model, path_id, path_label, "unknown", "unavailable", input_profile)
                add(group_key, pending_reason=reason, attempt_id=event["attempt_id"])
                continue

            coverage[cohort]["with_actual"] += 1
            for (source, finality), outcome_row in actuals:
                evidence = outcome_row.get("outcome") or {}
                provenance = evidence.get("provenance") or {}
                actual = evidence.get("actual_value", evidence.get("value_numeric"))
                if task == "task2":
                    label = evidence.get("value_label")
                    if label not in CLASS_LABELS and evidence.get("reference_value") is not None:
                        label = "Up" if float(actual) > float(evidence["reference_value"]) else "Not Up"
                    actual = label
                group_key = (cohort, task, symbol, round_name, result.get("release_id") or "unknown",
                    model, path_id, path_label, source, finality, input_profile)
                if not prediction_ok or actual is None or (task == "task2" and actual not in CLASS_LABELS):
                    coverage[cohort]["pending"] += 1
                    add(group_key, pending_reason="selected_prediction_or_actual_not_scoreable",
                        attempt_id=event["attempt_id"])
                    continue
                add(group_key, sample={"target_key": slot_key, "trade_date": trade_date,
                    "task": task, "actual": actual, "prediction": prediction,
                    "probability_up": (result.get("output") or {}).get("probability_up") if task == "task2" else None,
                    "selected_attempt_id": event["attempt_id"], "selection_event_id": event.get("selection_event_id"),
                    "selection_revision": event.get("revision_no"),
                    "candidate_at": candidate_at.isoformat() if candidate_at else None,
                    "candidate_time_source": event.get("candidate_time_source") or "legacy_selected_at",
                    "recorded_at": recorded_at.isoformat() if recorded_at else None,
                    "selected_at": event.get("selected_at"),
                    "actual_received_at": provenance.get("received_at") or evidence.get("actual_received_at"),
                    "outcome_id": outcome_row.get("outcome_id"), "readiness": readiness})

    metrics = []
    for key, value in sorted(groups.items()):
        (cohort, task, symbol, round_name, release_id, model, path_id, path_label,
            actual_source, actual_finality, input_profile) = key
        samples = list(value["samples"].values())
        metric = _metrics(samples, task=task,
            pending_reason=", ".join(sorted(value["pending_reasons"])) or "no_scoreable_selected_samples")
        metric.update(cohort=cohort, task=task, symbol=symbol, round=round_name, release_id=release_id,
            actual_model=model, input_path_id=path_id, input_path=path_label,
            input_profile=input_profile, actual_source=actual_source, actual_finality=actual_finality,
            selected_attempt_ids=sorted(value["attempt_ids"]),
            pending_reasons=dict(value["pending_reasons"]))
        metrics.append(metric)
    return metrics, coverage


def summarize_payload(payload: dict):
    """Calculate Local-First review metrics from an immutable sync payload."""
    runs = {row["run_id"]: row for row in payload.get("runs", [])}
    latest_baseline = {}
    for evidence in payload.get("baseline_evidence", []):
        if not isinstance(evidence, dict) or not evidence.get("attempt_id"):
            continue
        try:
            revision = int(evidence.get("revision_no", 0))
        except (TypeError, ValueError):
            continue
        rank = (revision, str(evidence.get("created_at") or ""))
        previous = latest_baseline.get(evidence["attempt_id"])
        if previous is None or rank > previous[0]:
            latest_baseline[evidence["attempt_id"]] = (rank, evidence)
    attempts = []
    for row in payload.get("attempts", []):
        run = runs.get(row.get("run_id"), {})
        evidence_entry = latest_baseline.get(row.get("attempt_id"))
        result = row.get("result")
        if evidence_entry and (row.get("slot") or {}).get("task") == "task3":
            result = {**(result if isinstance(result, dict) else {}),
                "retrospective_baseline": evidence_entry[1]}
        attempts.append({**row, "result": result,
            "run_mode": run.get("mode"), "run_created_at": run.get("created_at")})
    metrics, coverage = _cohort_metrics(None, attempts,
        payload.get("selection_events", []), payload.get("outcomes", []))
    return {"metrics": metrics, "coverage": coverage,
        "dashboard": _dashboard_summary(attempts, payload.get("selection_events", []), payload.get("outcomes", []))}


def _baseline_info(result, task, round_name):
    if task == "task2":
        return {"value": "Not Up", "status": "CAPTURED", "anchor_source": "fixed baseline"}
    output = result.get("output") or {}
    metadata = result.get("model_metadata") or output.get("model_metadata") or {}
    baseline = metadata.get("baseline") or {}
    value = baseline.get("value")
    if (baseline.get("definition") == "no_change_tick_v1"
            and baseline.get("round") == round_name
            and baseline.get("snapshot_id") == result.get("snapshot_id")
            and result.get("snapshot_id") and not isinstance(value, bool)
            and isinstance(value, (int, float)) and math.isfinite(value) and value > 0):
        return {"value": value, "status": "CAPTURED", "anchor_source": "prediction metadata",
            "anchor_event_at": baseline.get("event_cutoff_at"),
            "anchor_received_at": baseline.get("receipt_cutoff_at"),
            "baseline_id": baseline.get("definition")}
    reconstructed = result.get("retrospective_baseline") or {}
    reconstructed_value = reconstructed.get("baseline_value")
    if (reconstructed.get("baseline_id") == "no_change_tick_v1"
            and reconstructed.get("round") == round_name
            and reconstructed.get("evidence_status") == "RECONSTRUCTED_RETROSPECTIVE"
            and not isinstance(reconstructed_value, bool)
            and isinstance(reconstructed_value, (int, float))
            and math.isfinite(reconstructed_value) and reconstructed_value > 0):
        return {"value": float(reconstructed_value), "status": "RECONSTRUCTED_RETROSPECTIVE",
            "anchor_source": reconstructed.get("anchor_source"),
            "anchor_event_at": reconstructed.get("anchor_event_at"),
            "anchor_event_time_rule": reconstructed.get("anchor_event_time_rule"),
            "anchor_received_at": reconstructed.get("source_received_at"),
            "baseline_id": reconstructed.get("baseline_id"),
            "baseline_reason": reconstructed.get("reason"),
            "source_hash": reconstructed.get("source_hash")}
    if reconstructed.get("evidence_status") == "UNAVAILABLE":
        return {"value": None, "status": "UNAVAILABLE",
            "baseline_reason": reconstructed.get("reason"),
            "anchor_source": reconstructed.get("anchor_source"),
            "baseline_id": reconstructed.get("baseline_id")}
    return {"value": None, "status": None}


def _baseline_value(result, task, round_name):
    return _baseline_info(result, task, round_name).get("value")


def _dashboard_totals(rows):
    """One selected target once, with the same samples on both sides of a comparison."""
    counts = {status: sum(row["status"] == status for row in rows) for status in
        ("scored", "awaiting_actual", "incomplete_prediction", "unselected")}
    counts.update(total=len(rows), selected=sum(row["status"] != "unselected" for row in rows),
        provisional=sum(row["status"] == "scored" and row["actual_finality"] == "provisional" for row in rows))
    included_replays = {tuple(row.get(key) for key in ("trade_date", "round", "task", "symbol"))
        for task in ("task2", "task3") for row in rows if row["task"] == task
        and row["status"] == "incomplete_prediction" and row["replay"] and row["actual"] is not None
        and row["prediction"] is not None
        and (row["actual"] in CLASS_LABELS and row["prediction"] in CLASS_LABELS if task == "task2" else
             all(isinstance(row[name], (int, float)) and not isinstance(row[name], bool)
                 and math.isfinite(row[name]) for name in ("actual", "prediction")))}
    counts["replay_included"] = len(included_replays)
    tasks = {}
    for task in ("task2", "task3"):
        verified = [row for row in rows if row["task"] == task and row["status"] == "scored"]
        unverified = [row for row in rows if row["task"] == task
            and row["status"] == "incomplete_prediction" and row["replay"]
            and row["actual"] is not None and row["prediction"] is not None]
        if task == "task2":
            unverified = [row for row in unverified if row["actual"] in CLASS_LABELS
                          and row["prediction"] in CLASS_LABELS]
        else:
            unverified = [row for row in unverified if all(
                isinstance(row[name], (int, float)) and not isinstance(row[name], bool)
                and math.isfinite(row[name]) for name in ("actual", "prediction"))]
        samples = verified + unverified
        paired = [row for row in samples if row["baseline"] is not None]
        model = _metrics(samples, task=task)
        paired_model = _metrics(paired, task=task)
        baseline = _metrics([{**row, "prediction": row["baseline"], "probability_up": None}
                             for row in paired], task=task)
        comparison = {"name": "Always Not Up" if task == "task2" else "No-change · SET tick",
            "paired_n": len(paired), "unavailable_n": len(samples)-len(paired),
            "model": paired_model, "baseline": baseline}
        if task == "task3":
            comparison["captured_n"] = sum(row.get("baseline_status") == "CAPTURED" for row in paired)
            comparison["reconstructed_n"] = sum(
                row.get("baseline_status") == "RECONSTRUCTED_RETROSPECTIVE" for row in paired)
            reasons = defaultdict(int)
            for row in samples:
                if row["baseline"] is None:
                    reasons[row.get("baseline_reason") or "anchor_evidence_missing"] += 1
            comparison["unavailable_reasons"] = dict(reasons)
        if task == "task2":
            comparison["accuracy_delta_pp"] = (100 * (paired_model["accuracy"]-baseline["accuracy"]) if paired else None)
        else:
            mse0 = baseline.get("mse")
            comparison["mse_improvement_pct"] = 100 * (1-paired_model["mse"]/mse0) if mse0 else None
            comparison["improvement_reason"] = ("no_paired_samples" if not paired else
                "baseline_mse_zero" if not mse0 else None)
        tasks[task] = {**model, "comparison": comparison,
            "verified_sample_size": len(verified), "unverified_replay_sample_size": len(unverified)}
    return {"coverage": counts, **tasks}


def _dashboard_summary(attempt_rows, selection_rows, outcome_rows):
    """Compact project review; existing timing/model/source cohorts remain available."""
    key = lambda row: tuple(row.get(name) for name in ("trade_date", "round", "task", "symbol"))
    attempts = {row["attempt_id"]: row for row in attempt_rows}
    slots = {key(row.get("slot") or {}) for row in attempt_rows} | {key(row) for row in selection_rows}
    slots |= {key(row) for row in outcome_rows}
    selections, outcomes = {}, defaultdict(list)
    for row in selection_rows:
        previous = selections.get(key(row))
        if previous is None or row.get("revision_no", 0) > previous.get("revision_no", 0):
            selections[key(row)] = row
    for row in outcome_rows:
        outcomes[key(row)].append(row)
    rows = []
    for identity in sorted(slots, key=lambda values: tuple(str(value or "") for value in values)):
        day, round_name, task, symbol = identity
        if not day or round_name not in {"morning", "afternoon"} or task not in {"task2", "task3"} or symbol not in {"ADVANC", "KBANK"}:
            continue
        event = selections.get(identity)
        attempt = attempts.get(event.get("attempt_id")) if event else None
        result = (attempt or {}).get("result") or {}
        prediction, valid, _ = _prediction(attempt, attempt.get("run_mode")) if attempt else (None, False, {})
        if attempt and key(attempt.get("slot") or {}) != identity:
            valid = False
        candidates = _actual_variants(sorted(outcomes[identity], key=lambda x: x.get("created_at", ""), reverse=True))
        # Prefer final to provisional; official SET close supersedes the afternoon estimate.
        candidates.sort(key=lambda x: (x[0][1] != "final",
            round_name == "afternoon" and x[0][0] != "set_web_daily"))
        selected_actual = candidates[0] if candidates else None
        evidence = selected_actual[1].get("outcome") or {} if selected_actual else {}
        provenance = evidence.get("provenance") or {}
        actual = evidence.get("actual_value", evidence.get("value_numeric"))
        if task == "task2":
            label = evidence.get("value_label")
            if not label and evidence.get("reference_value") is not None and actual is not None:
                label = "Up" if float(actual) > float(evidence["reference_value"]) else "Not Up"
            actual = label
            actual_valid = actual in CLASS_LABELS
        else:
            actual_valid = isinstance(actual, (int, float)) and not isinstance(actual, bool) and math.isfinite(actual) and actual > 0
        status = ("unselected" if not event else "incomplete_prediction" if not valid else
                  "awaiting_actual" if not actual_valid else "scored")
        model, _, path, profile = _input_profile(result)
        raw_prediction = (result.get("output") or {}).get("label" if task == "task2" else "predicted_close")
        baseline_info = _baseline_info(result, task, round_name)
        row = {"trade_date": day, "round": round_name, "task": task, "symbol": symbol,
            "status": status, "reason": (None if status == "scored" else
                "prediction_release_or_snapshot_missing" if status == "incomplete_prediction" else
                "candidate_not_selected" if status == "unselected" else
                (outcomes[identity][0].get("reason") if outcomes[identity] else None) or "actual_not_available"),
            "prediction": prediction if valid else raw_prediction, "actual": actual,
            "baseline": baseline_info["value"], "baseline_status": baseline_info.get("status"),
            "baseline_source": baseline_info.get("anchor_source"),
            "baseline_event_at": baseline_info.get("anchor_event_at"),
            "baseline_event_time_rule": baseline_info.get("anchor_event_time_rule"),
            "baseline_received_at": baseline_info.get("anchor_received_at"),
            "baseline_hash": baseline_info.get("source_hash"),
            "baseline_reason": baseline_info.get("baseline_reason"),
            "probability_up": (result.get("output") or {}).get("probability_up"),
            "actual_source": selected_actual[0][0] if selected_actual else None,
            "actual_finality": selected_actual[0][1] if selected_actual else None,
            "actual_received_at": provenance.get("received_at") or evidence.get("actual_received_at"),
            "actual_event_end": (provenance.get("finality_evidence") or {}).get("event_end") or evidence.get("actual_event_end"),
            "actual_hash": provenance.get("content_hash") or evidence.get("actual_hash"),
            "reference_value": evidence.get("reference_value"),
            "reference_start": evidence.get("reference_start") or provenance.get("reference_bar_start"),
            "reference_source": provenance.get("reference_source") or evidence.get("reference_source"),
            "reference_received_at": provenance.get("reference_received_at") or evidence.get("reference_received_at"),
            "reference_hash": provenance.get("reference_content_hash") or evidence.get("reference_hash"),
            "outcome_id": selected_actual[1].get("outcome_id") if selected_actual else None,
            "attempt_id": (attempt or {}).get("attempt_id"), "release_id": result.get("release_id"),
            "snapshot_id": result.get("snapshot_id"), "actual_model": model, "input_path": path,
            "input_profile": profile, "candidate_at": (event or {}).get("candidate_at"),
            "candidate_time_source": (event or {}).get("candidate_time_source"),
            "recorded_at": (event or {}).get("recorded_at") or (event or {}).get("selected_at"),
            "replay": (attempt or {}).get("run_mode") == "HISTORICAL_REPLAY"}
        if status == "scored":
            row.update(correct=prediction == actual if task == "task2" else None,
                signed_error=float(prediction)-float(actual) if task == "task3" else None,
                absolute_error=abs(float(prediction)-float(actual)) if task == "task3" else None)
        rows.append(row)
    return {"selection": "current_selected_including_replay", "overview": _dashboard_totals(rows),
        "symbols": {symbol: _dashboard_totals([row for row in rows if row["symbol"] == symbol])
                    for symbol in ("ADVANC", "KBANK")},
        "daily": [{"trade_date": day, **_dashboard_totals([row for row in rows if row["trade_date"] == day])}
                  for day in sorted({row["trade_date"] for row in rows})],
        "groups": [{"round": rnd, "symbol": symbol, **_dashboard_totals(
            [row for row in rows if row["round"] == rnd and row["symbol"] == symbol])}
            for rnd in ("morning", "afternoon") for symbol in ("ADVANC", "KBANK")],
        "slots": rows}


def metrics_xlsx(dashboard: dict) -> bytes:
    """Build a compact workbook from the same selected-slot rows used by Metrics."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    rows = [row for row in dashboard.get("slots", []) if row.get("status") != "unselected"]
    rows.sort(key=lambda row: (row.get("trade_date") or "", row.get("round") or "",
                              row.get("symbol") or "", row.get("task") or ""))
    anchors = {(row.get("trade_date"), row.get("round"), row.get("symbol")): row
               for row in rows if row.get("task") == "task2"}
    closes = {(row.get("trade_date"), row.get("round"), row.get("symbol")): row
              for row in rows if row.get("task") == "task3"}

    workbook = Workbook()
    daily = workbook.active
    daily.title = "Daily"
    daily_headers = ["Date", "Session", "Symbol", "Task", "Prediction", "Actual", "Metric result",
        "Signed error (THB)", "Absolute error (THB)", "Session reference open / anchor (THB)", "Actual bar close (THB)", "Baseline", "Status", "Evidence", "Actual source",
        "Actual finality", "Actual bar end", "Actual received at", "Reference source", "Reference time", "Replay",
        "Candidate output time", "Recorded at", "Reason", "Model", "Input path", "Attempt ID",
        "Release ID", "Snapshot ID", "Actual SHA-256", "Reference SHA-256", "Daily Task 2 accuracy",
        "Daily Task 2 balanced accuracy", "Daily Task 3 MAE (THB)", "Daily Task 3 RMSE (THB)",
        "Daily Task 3 MSE improvement (%)", "Baseline evidence status", "Baseline source",
        "Anchor event time", "Anchor event rule", "Anchor received at", "Baseline source SHA-256",
        "Baseline note"]
    daily.append(daily_headers)
    daily_totals = {day: _dashboard_totals([row for row in rows if row.get("trade_date") == day])
                    for day in {row.get("trade_date") for row in rows}}
    for row in rows:
        identity = (row.get("trade_date"), row.get("round"), row.get("symbol"))
        anchor = anchors.get(identity, {})
        close = closes.get(identity, {})
        task = row.get("task")
        prediction, actual = row.get("prediction"), row.get("actual")
        scoreable = row.get("status") == "scored" or (row.get("replay") and actual is not None and prediction is not None)
        if task == "task2":
            metric_result = ("Correct" if prediction == actual else "Incorrect") if scoreable and prediction in {"Up", "Not Up"} and actual in {"Up", "Not Up"} else None
        else:
            numeric_pair = all(isinstance(value, (int, float)) and not isinstance(value, bool)
                               and math.isfinite(value) for value in (prediction, actual))
            metric_result = abs(float(prediction) - float(actual)) if scoreable and numeric_pair else None
        signed_error = float(prediction) - float(actual) if task == "task3" and metric_result is not None else None
        daily.append([row.get("trade_date"), row.get("round"), row.get("symbol"), task,
            prediction, actual, metric_result, signed_error, metric_result if task == "task3" else None,
            anchor.get("reference_value"), close.get("actual"),
            row.get("baseline"), row.get("status"), "Replay / incomplete" if row.get("replay") and row.get("status") != "scored" else row.get("status"),
            row.get("actual_source"), row.get("actual_finality"), row.get("actual_event_end"), row.get("actual_received_at"),
            anchor.get("reference_source"), anchor.get("reference_start"), bool(row.get("replay")),
            row.get("candidate_at"), row.get("recorded_at"), row.get("reason"), row.get("actual_model"),
            row.get("input_path"), row.get("attempt_id"), row.get("release_id"), row.get("snapshot_id"),
            row.get("actual_hash"), anchor.get("reference_hash"),
            daily_totals[row.get("trade_date")]["task2"].get("accuracy"),
            daily_totals[row.get("trade_date")]["task2"].get("balanced_accuracy"),
            daily_totals[row.get("trade_date")]["task3"].get("mae"),
            daily_totals[row.get("trade_date")]["task3"].get("rmse"),
            daily_totals[row.get("trade_date")]["task3"]["comparison"].get("mse_improvement_pct"),
            row.get("baseline_status"), row.get("baseline_source"), row.get("baseline_event_at"),
            row.get("baseline_event_time_rule"), row.get("baseline_received_at"), row.get("baseline_hash"),
            row.get("baseline_reason")])

    cumulative = workbook.create_sheet("Cumulative")
    summary_headers = ["Scope", "Symbol", "Session", "Task", "N included in metric", "N selected", "N waiting actual",
        "N incomplete evidence", "N replay included", "Accuracy", "Balanced accuracy", "Precision (Up)",
        "Recall (Up)", "F1 (Up)", "MAE (THB)", "RMSE (THB)", "MSE improvement vs baseline (%)",
        "Baseline accuracy", "Baseline MAE (THB)", "Baseline RMSE (THB)", "Paired N",
        "Captured anchor N", "Retrospective anchor N", "Unpaired N"]
    cumulative.append(summary_headers)
    group_specs = [("Overall", None, None)]
    group_specs.extend(("Symbol", symbol, None) for symbol in ("ADVANC", "KBANK"))
    group_specs.extend(("Symbol/session", symbol, session) for symbol in ("ADVANC", "KBANK")
                       for session in ("morning", "afternoon"))
    for scope, symbol, session in group_specs:
        subset = [row for row in rows if (symbol is None or row.get("symbol") == symbol)
                  and (session is None or row.get("round") == session)]
        for task in ("task2", "task3"):
            task_rows = [row for row in subset if row.get("task") == task]
            totals = _dashboard_totals(task_rows)
            metric = totals[task]
            coverage = totals["coverage"]
            comparison = metric.get("comparison", {})
            baseline = comparison.get("baseline", {})
            cumulative.append([scope, symbol or "All", session or "All", task, metric.get("sample_size", 0),
                coverage.get("selected", 0), coverage.get("awaiting_actual", 0),
                coverage.get("incomplete_prediction", 0), metric.get("unverified_replay_sample_size", 0),
                metric.get("accuracy"), metric.get("balanced_accuracy"), metric.get("precision_up"),
                metric.get("recall_up"), metric.get("f1_up"), metric.get("mae"), metric.get("rmse"),
                comparison.get("mse_improvement_pct"), baseline.get("accuracy"), baseline.get("mae"),
                baseline.get("rmse"), comparison.get("paired_n", 0), comparison.get("captured_n", 0),
                comparison.get("reconstructed_n", 0), comparison.get("unavailable_n", 0)])

    for sheet in (daily, cumulative):
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = PatternFill("solid", fgColor="17365D")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.row_dimensions[1].height = 32
        for index, column in enumerate(sheet.columns, start=1):
            values = [str(cell.value or "") for cell in list(column)[:200]]
            sheet.column_dimensions[get_column_letter(index)].width = min(max(max(map(len, values), default=8) + 2, 12), 34)
        for row_cells in sheet.iter_rows(min_row=2):
            for cell in row_cells:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
    for column in ("J", "K", "L", "M", "N", "R"):
        for cell in cumulative[column][1:]:
            if cell.value is not None and isinstance(cell.value, (int, float)):
                cell.number_format = "0.0%"
    for cell in cumulative["Q"][1:]:
        if cell.value is not None:
            cell.number_format = '0.0"%"'
    for column in ("AF", "AG"):
        for cell in daily[column][1:]:
            if cell.value is not None:
                cell.number_format = "0.0%"
    for column in ("AH", "AI"):
        for cell in daily[column][1:]:
            if cell.value is not None:
                cell.number_format = "0.00"
    for cell in daily["AJ"][1:]:
        if cell.value is not None:
            cell.number_format = '0.0"%"'
    for column in ("H", "I", "J", "K", "L"):
        for cell in daily[column][1:]:
            if cell.value is not None and isinstance(cell.value, (int, float)):
                cell.number_format = "0.00"
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def read(day_text: str | None = None, from_text: str | None = None, to_text: str | None = None,
         *, through_text: str | None = None):
    day = date.fromisoformat(day_text) if day_text else None
    if day is not None and day.isoformat() != day_text:
        raise ValueError("invalid evaluation date")
    start = date.fromisoformat(from_text) if from_text else None
    end_text = to_text or through_text
    end = date.fromisoformat(end_text) if end_text else None
    if ((start and start.isoformat() != from_text) or (to_text and end.isoformat() != to_text)
            or (through_text and (to_text or start or end.isoformat() != through_text))
            or (day and (start or end)) or (bool(start) != bool(to_text)) or (start and start > end)):
        raise ValueError("invalid evaluation date range")
    date_filter = (f" where e.trade_date='{day.isoformat()}'" if day else
        f" where e.trade_date between '{start.isoformat()}' and '{end.isoformat()}'" if start else
        f" where e.trade_date<='{end.isoformat()}'" if through_text else "")
    row_filter = (f" where trade_date='{day.isoformat()}'" if day else
        f" where trade_date between '{start.isoformat()}' and '{end.isoformat()}'" if start else
        f" where trade_date<='{end.isoformat()}'" if through_text else "")
    attempt_filter = (f"where a.slot->>'trade_date'='{day.isoformat()}'" if day else
        f"where a.slot->>'trade_date' between '{start.isoformat()}' and '{end.isoformat()}'" if start else
        f"where a.slot->>'trade_date'<='{end.isoformat()}'" if through_text else "")
    evaluation_sql = ("select json_build_object('evaluation_id',e.evaluation_id,'attempt_id',e.attempt_id,'run_id',e.run_id,'run_created_at',r.created_at,'outcome_id',e.outcome_id,'contract_version',e.contract_version,'trade_date',e.trade_date,'round',e.round,'task',e.task,'symbol',e.symbol,'release_id',e.release_id,'snapshot_id',e.snapshot_id,'run_mode',e.run_mode,'status',e.status,'reason',e.reason,'prediction',e.predicted_value,'readiness',e.readiness,'verified_live_eligible',e.verified_live_eligible,'evaluator_version',e.evaluator_version,'created_at',e.created_at,'outcome',o.outcome,'outcome_status',o.status,'outcome_reason',o.reason,'outcome_created_at',o.created_at,'attempt_result',a.result,'slot',a.slot) "
        "from public.workbench_evaluations e join public.workbench_runs r on r.run_id=e.run_id "
        "left join public.workbench_attempts a on a.attempt_id=e.attempt_id "
        "left join public.workbench_outcomes o on o.outcome_id=e.outcome_id" + date_filter + " order by r.created_at desc,e.created_at desc")
    evaluations = [json.loads(line) for line in workbench._psql(evaluation_sql).splitlines() if line]

    outcome_filter = row_filter
    outcome_sql = ("select json_build_object('outcome_id',outcome_id,'contract_version',contract_version,'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,'target_definition_id',target_definition_id,'status',status,'reason',reason,'outcome',outcome,'created_at',created_at) "
        "from public.workbench_outcomes" + outcome_filter + " order by created_at desc")
    outcome_rows = [json.loads(line) for line in workbench._psql(outcome_sql).splitlines() if line]
    latest_outcomes = {}
    for item in outcome_rows:
        key = tuple(item[name] for name in ("contract_version", "trade_date", "round", "task", "symbol"))
        latest_outcomes.setdefault(key, item)

    attempt_sql = ("select json_build_object('attempt_id',a.attempt_id,'run_id',a.run_id,'slot',a.slot,'status',a.status,'result',a.result,'attempt_saved_at',a.created_at,'run_mode',r.mode,'run_created_at',r.created_at) "
        "from public.workbench_attempts a join public.workbench_runs r on r.run_id=a.run_id " + attempt_filter + " order by a.created_at desc")
    attempt_rows = [json.loads(line) for line in workbench._psql(attempt_sql).splitlines() if line]
    baseline_sql = ("select json_build_object('baseline_evidence_id',baseline_evidence_id,'attempt_id',attempt_id,"
        "'contract_version',contract_version,'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,"
        "'baseline_id',baseline_id,'baseline_version',baseline_version,'revision_no',revision_no,"
        "'baseline_value',baseline_value,'evidence_status',evidence_status,'derivation_version',derivation_version,"
        "'anchor_source',anchor_source,'source_record_id',source_record_id,'source_hash',source_hash,"
        "'anchor_trade_date',anchor_trade_date,'anchor_event_at',anchor_event_at,"
        "'anchor_event_time_rule',anchor_event_time_rule,'source_received_at',source_received_at,"
        "'reason',reason,'details',details,'created_at',created_at) "
        "from public.workbench_baseline_evidence" + row_filter + " order by attempt_id,revision_no desc,created_at desc")
    baseline_rows = [json.loads(line) for line in workbench._psql(baseline_sql).splitlines() if line]
    latest_baseline_by_attempt = {}
    for item in baseline_rows:
        latest_baseline_by_attempt.setdefault(item["attempt_id"], item)
    for attempt in attempt_rows:
        sidecar = latest_baseline_by_attempt.get(attempt["attempt_id"])
        if sidecar and attempt.get("slot", {}).get("task") == "task3":
            (attempt.get("result") or {})["retrospective_baseline"] = sidecar
    selection_filter = row_filter
    selection_sql = ("select json_build_object('selection_event_id',selection_event_id,'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,'revision_no',revision_no,'attempt_id',attempt_id,'selected_at',selected_at,'recorded_at',coalesce(recorded_at,selected_at),'candidate_at',candidate_at,'candidate_time_source',candidate_time_source) "
        "from public.workbench_candidate_selection_events " + selection_filter + " order by trade_date,round,task,symbol,revision_no")
    selection_rows = [json.loads(line) for line in workbench._psql(selection_sql).splitlines() if line]
    metrics, coverage = _cohort_metrics(day, attempt_rows, selection_rows, outcome_rows)

    # Keep historical evaluation rows visible, but never infer a candidate from
    # run order. Selected-candidate metrics are computed from explicit events above.
    latest_rows = {}
    for row in evaluations:
        key = (row["trade_date"], row["round"], row["task"], row["symbol"], row["release_id"])
        latest_rows.setdefault(key, row)
    display = list(latest_rows.values())
    evaluated_slots = {(row["contract_version"], row["trade_date"], row["round"], row["task"], row["symbol"])
        for row in display}
    for key, item in latest_outcomes.items():
        if key in evaluated_slots:
            continue
        display.append({"evaluation_id": None, "attempt_id": None, "run_id": None,
            "outcome_id": item["outcome_id"], "contract_version": item["contract_version"],
            "trade_date": item["trade_date"], "round": item["round"], "task": item["task"],
            "symbol": item["symbol"], "release_id": None, "snapshot_id": None,
            "run_mode": "No prediction", "status": item["status"], "reason": item["reason"],
            "prediction": None, "readiness": None, "verified_live_eligible": False,
            "outcome": item["outcome"], "outcome_status": item["status"],
            "outcome_reason": item["reason"], "created_at": item["created_at"]})
    return {"evaluations": display, "evaluation_history_count": len(evaluations),
        "dashboard": _dashboard_summary(attempt_rows, selection_rows, outcome_rows),
        "metrics": metrics, "metric_coverage": coverage,
        "metric_cohorts": ["at_deadline", "current_flexible", "retrospective"],
        "metric_scope": "experimental_only", "verified_live_eligible": False}
