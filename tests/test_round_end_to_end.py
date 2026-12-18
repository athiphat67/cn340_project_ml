"""Batch D storage-to-API-to-dashboard acceptance with an isolated ledger fake."""

from datetime import date, datetime
import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

import pytest

from api.rounds import read_rounds
from src.live_fetcher.prediction.prediction_runner import run_round_batch


def local_outbox(path):
    from unittest.mock import patch
    from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox

    with patch("src.live_fetcher.prediction.durable_outbox.verify_persistent_directory", return_value=path):
        return DurablePredictionOutbox(path)
class RoundLedger:
    def __init__(self):
        self.rows = []

    def prediction_round_attempts(self, **_filters):
        return self.rows

    def prediction_round_slots(self, **_filters):
        return [{**{key: row[key] for key in ("contract_version", "trade_date", "symbol", "task", "round")},
                 "readiness_state": row["release_state"], "readiness_reason": row["release_reason"]}
                for row in self.rows]

    def prediction_round_outcomes(self, **_filters):
        return []

    def complete_prediction_round_read(self, method, *, identity, **filters):
        rows = getattr(self, method.__name__)()
        return [row for row in rows if all(row.get(key) == value for key, value in {
            "contract_version": filters.get("contract_version"),
            "trade_date": filters.get("trade_from"), "symbol": filters.get("symbol"),
            "task": filters.get("task"), "round": filters.get("round_name"),
        }.items() if value is not None)]

    def record_prediction_round_attempt(self, request):
        row = next((item for item in self.rows if item["request_key"] == request["request_key"]), None)
        if row is None:
            row = {**request["slot"], **request["attempt"],
                   "attempt_id": request["attempt_id"], "request_key": request["request_key"],
                   "revision_no": 0, "created_at": request["attempt"]["issued_at"]}
            self.rows.append(row)
        return row


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required for dashboard rendering")
def test_live_round_attempts_flow_through_api_to_dashboard_as_null_results(tmp_path):
    ledger = RoundLedger()
    from src.live_fetcher.prediction.prediction_schedule import THAI

    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = datetime(2026, 11, 9, 9, 22, tzinfo=THAI)
        result = run_round_batch(storage=ledger, outbox=local_outbox(tmp_path), execution_mode="LIVE", rounds=("morning",))
    assert len(ledger.rows) == result["rows_created"] == 4

    status, payload = read_rounds(ledger, {"date": ["2026-11-09"], "round": ["morning"]})
    assert status == 200 and len(payload["slots"]) == 4
    assert all(row["latest_attempt"] and row["prediction"] is None for row in payload["slots"])

    script = f"""
      import assert from 'node:assert/strict';
      import fs from 'node:fs';
      import {{renderRoundSlots,renderRoundMetrics}} from {json.dumps((Path(__file__).resolve().parents[1] / 'public/dashboard/round_view.js').as_uri())};
      class Element {{ constructor(tag) {{ this.tag=tag; this.children=[]; this.textContent=''; }}
        append(child) {{ this.children.push(child); }} replaceChildren() {{ this.children=[]; }} }}
      const mount=new Element('mount');
      globalThis.document={{querySelector:()=>mount,createElement:tag=>new Element(tag)}};
      const payload=JSON.parse(fs.readFileSync(0,'utf8'));
      renderRoundSlots(payload,'2026-11-09');
      assert.match(mount.children[0].textContent,/4\\/8 slots/);
      const all=(root,tag)=>root.children.flatMap(child=>[...(child.tag===tag?[child]:[]),...all(child,tag)]);
      const content=root=>root.textContent+' '+root.children.map(content).join(' ');
      const rows=all(mount,'tbody')[0].children;
      assert.equal(rows.length,4);
      assert(rows.every(row=>content(row).includes('Awaiting model')));
      assert(rows.every(row=>row.children[2].children[0].textContent==='—'));
      assert.deepEqual(all(mount,'thead')[0].children[0].children.map(th=>th.textContent),['Symbol','Task','Prediction','Issued (ICT)','Input quality','Status / details']);
      const malformed={{...payload,slots:[{{...payload.slots[0],latest_attempt:{{audit:{{source_provenance:[{{received_at:'invalid'}}]}}}}}}]}};
      renderRoundSlots(malformed,'2026-11-09',{{round:'morning'}});
      assert(mount.children[0].textContent.includes('1/4 slots'));
      assert(content(mount).includes('Evidence timestamp unknown'));
      const base={{...payload.slots[0],task:'task3',symbol:'KBANK'}};
      const recovered={{...base,prediction:null,latest_attempt:{{...base,execution_status:'SUCCEEDED',execution_mode:'MANUAL_RECOVERY',issued_at:'2026-11-09T02:29:05Z',created_at:'2026-11-09T02:30:37Z',deadline_at:'2026-11-09T02:30:00Z',predicted_close:241.6373930864285,audit:{{input_reason:'authorized_incomplete_inputs: fallback used'}}}}}};
      const pending={{...payload.slots[1],round:'afternoon',latest_attempt:null,prediction:null}};
      const up={{...payload.slots[0],prediction:{{label:'Up'}},input_quality:'READY'}};
      renderRoundSlots({{status:'ok',slots:[pending,recovered,up]}},'2026-11-09');
      assert.equal(all(mount,'table').length,2);
      const headings=all(mount,'h4').map(item=>item.textContent);
      assert.deepEqual(headings,['Morning','Afternoon']);
      assert(content(mount).includes('241.64 THB'));
      assert(content(mount).includes('Saved late'));
      assert(content(mount).includes('Recovered result'));
      assert(content(mount).includes('Degraded'));
      assert(content(mount).includes('09:29:05'));
      assert(content(mount).includes('09:30:37'));
      assert(all(mount,'strong').some(item=>item.textContent==='Up'&&item.className.includes('outcome-positive')));
      const mismatch={{...recovered,latest_attempt:{{...recovered.latest_attempt,symbol:'ADVANC'}}}};
      renderRoundSlots({{status:'ok',slots:[mismatch]}},'2026-11-09');
      assert(!content(mount).includes('241.64 THB'),'a different slot recovery must not be shown');
      renderRoundSlots({{status:'ok',slots:[]}},'2026-11-08');
      assert.equal(all(mount,'table').length,0);
      assert(content(mount).includes('No scheduled slots'));
      renderRoundSlots({{status:'error'}},'2026-11-09');
      assert.equal(all(mount,'table').length,0);
      assert(content(mount).includes('unavailable'));
      renderRoundMetrics({{complete:true,groups:[{{task:'task2',accuracy:1}}]}});
      assert.match(mount.children[0].textContent,/could not be read completely/,'legacy payload is never rendered as round metrics');
    """
    rendered = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script],
                              input=json.dumps(payload), capture_output=True, text=True)
    assert rendered.returncode == 0, rendered.stderr
