function node(tag, className, value){const item=document.createElement(tag);if(className)item.className=className;if(value!==undefined)item.textContent=value;return item;}
function roundTime(value){
  return value&&Number.isFinite(Date.parse(value))?new Date(value).toLocaleTimeString('en-GB',{timeZone:'Asia/Bangkok',hour12:false}):'—';
}
function displayedRoundResult(row){
  if(row.prediction){const attempt=row.prediction_attempt||row.latest_attempt||{};
    return {prediction:row.prediction,attempt,recovered:attempt.execution_mode==='MANUAL_RECOVERY'};}
  const attempt=row.latest_attempt;
  // Recovered outputs stay visible with their actual save time; this does not change metrics.
  if(attempt?.execution_status==='SUCCEEDED'&&attempt.execution_mode==='MANUAL_RECOVERY'
      &&Number.isFinite(Date.parse(attempt.created_at))
      &&['contract_version','trade_date','symbol','task','round'].every(key=>attempt[key]===row[key])){
    if(row.task==='task3'&&Number.isFinite(Number(attempt.predicted_close))&&Number(attempt.predicted_close)>0)
      return {prediction:{predicted_close:Number(attempt.predicted_close)},attempt,recovered:true};
    if(row.task==='task2'&&['Up','Not Up'].includes(attempt.prediction_label))
      return {prediction:{label:attempt.prediction_label},attempt,recovered:true};
  }
  return {prediction:null,attempt:row.latest_attempt||{},recovered:false};
}
function roundResultDetails(row, result, warning){
  const attempt=result.attempt,details=node('details','history-detail round-result-details');
  details.append(node('summary','','Details'));
  const list=node('dl');
  const fields=[['Model',attempt.release_id||'Not registered'],['Model readiness',row.readiness_state||'Unknown'],
    ['Issued at (ICT)',roundTime(attempt.issued_at)],['Saved at (ICT)',roundTime(attempt.created_at)],
    ['Deadline (ICT)',roundTime(attempt.deadline_at||row.deadline_at)],['Execution mode',attempt.execution_mode||'No attempt'],
    ['Inference status',row.inference_status||attempt.execution_status||'NOT_RUN'],
    ['Persistence status',row.persistence_status||'NOT_ATTEMPTED'],['Deadline status',row.deadline_status||'UNKNOWN']];
  const provenance=attempt.audit?.source_provenance||[];
  const times=provenance.flatMap(item=>[item.received_at,item.ingested_at]);
  const known=times.length>0&&times.every(value=>typeof value==='string'&&/([Zz]|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value)));
  fields.push(['Input receipt',known?new Date(times.reduce((max,value)=>Math.max(max,Date.parse(value)),-Infinity)).toLocaleString('en-GB',{timeZone:'Asia/Bangkok'}):provenance.length?'Evidence timestamp unknown':'No input snapshot evidence']);
  for(const [label,value] of fields){list.append(node('dt','',label));list.append(node('dd','',value));}
  details.append(list);
  if(warning)details.append(node('p','note',warning));
  const reason=attempt.audit?.reason||row.readiness_reason;
  if(reason)details.append(node('p','note',reason));
  return details;
}
function renderRoundSlots(payload, tradeDate, filters={}){
  const mount=document.querySelector('#round-slots');mount.replaceChildren();
  if(payload?.status==='loading'){mount.append(node('p','note',`${tradeDate} · Loading predictions…`));return;}
  if(!payload||payload.status!=='ok'){mount.append(node('p','note','Two-round contract slots are unavailable.'));return;}
  const rows=payload.slots||[];
  const expected=(filters.symbol?1:2)*(filters.task?1:2)*(filters.round?1:2);
  mount.append(node('p','note',`${tradeDate} · ${rows.length}/${expected} slots · All times ICT · Use Refresh to load updates`));
  if(!rows.length){mount.append(node('p','empty-state','No scheduled slots for this date and these filters.'));return;}
  for(const round of ['morning','afternoon']){
    const entries=rows.filter(row=>row.round===round).sort((a,b)=>a.symbol.localeCompare(b.symbol)||a.task.localeCompare(b.task));
    if(!entries.length)continue;
    const section=node('section',`prediction-task-sheet-group round-prediction-group round-${round}`);
    const heading=node('div','round-prediction-heading');
    heading.append(node('h4','',round==='morning'?'Morning':'Afternoon'));
    const completed=entries.filter(row=>displayedRoundResult(row).prediction).length;
    heading.append(node('span','prediction-horizon-count',`${completed}/${entries.length} results · Before ${round==='morning'?'09:30':'13:00'} ICT`));
    section.append(heading);
    const wrap=node('div','prediction-task-sheet-wrap');
    const table=node('table','prediction-task-sheet-table round-slot-table');
    const head=node('thead'),header=node('tr');
    for(const title of ['Symbol','Task','Prediction','Issued (ICT)','Input quality','Status / details']){const th=node('th','',title);th.scope='col';header.append(th);}
    head.append(header);table.append(head);const body=node('tbody');
    for(const row of entries){
      const tr=node('tr','round-prediction-row'),result=displayedRoundResult(row),attempt=result.attempt;
      const warning=row.input_warning||attempt.audit?.input_reason||'';
      const degraded=row.input_quality==='DEGRADED'||warning.startsWith('authorized_incomplete_inputs:');
      const saved=Date.parse(attempt.created_at),deadline=Date.parse(attempt.deadline_at||row.deadline_at);
      const late=Number.isFinite(saved)&&Number.isFinite(deadline)&&saved>=deadline;
      const symbol=node('th','round-symbol',row.symbol);symbol.scope='row';tr.append(symbol);
      const task=node('td');task.append(node('strong','',row.task==='task2'?'Task 2':'Task 3'));task.append(node('small','round-cell-meta',row.task==='task2'?'Up / Not Up':'Price · THB'));tr.append(task);
      const cell=node('td'),prediction=result.prediction;
      const value=prediction?.label??(prediction?.predicted_close==null?'—':`${Number(prediction.predicted_close).toFixed(2)} THB`);
      const outcome=prediction?.label==='Up'?'positive':prediction?.label==='Not Up'?'negative':'neutral';
      cell.append(node('strong',`task-sheet-result outcome-${outcome}`,value));
      if(result.recovered)cell.append(node('small','round-cell-meta','Recovered result'));
      tr.append(cell);tr.append(node('td','round-timestamp',roundTime(attempt.issued_at)));
      const quality=node('td');quality.append(node('span',`status-pill ${degraded?'status-warn':(row.input_quality||attempt.input_state)==='READY'?'status-good':'status-neutral'}`,degraded?'Degraded':(row.input_quality||attempt.input_state)==='READY'?'Ready':attempt.input_state==='BLOCKED'?'Blocked':'Unknown'));tr.append(quality);
      const status=node('td');
      const unresolved=['UNRESOLVED','OUTBOX_UNAVAILABLE','UNCONFIRMED'].includes(row.persistence_status);
      const label=prediction?(row.result_status==='RECOVERED_LATE'||(result.recovered&&late)?'Recovered · Saved late':result.recovered?'Recovered':row.result_status==='LATE'||late?'Saved late':row.result_status==='DEGRADED'?'Saved · degraded':'Saved on time'):
        unresolved?(row.persistence_status==='UNCONFIRMED'?'Persistence unconfirmed':'Persistence unresolved'):attempt.execution_status==='SUCCEEDED'?'Output unavailable':attempt.execution_status==='FAILED'?'Failed':attempt.execution_status==='DEADLINE_MISSED'?'Deadline missed':attempt.execution_status==='LATE'?'Late':row.readiness_state==='BLOCKED'?'Blocked':row.readiness_state==='PENDING_HANDOFF'?'Awaiting model':attempt.execution_status==='SCHEDULED'?'Scheduled':'Not run';
      status.append(node('span',`status-pill ${late||result.recovered||unresolved||row.result_status==='DEGRADED'?'status-warn':prediction?'status-good':['Failed','Blocked','Deadline missed'].includes(label)?'status-error':'status-neutral'}`,label));
      status.append(roundResultDetails(row,result,warning));tr.append(status);body.append(tr);
    }
    table.append(body);wrap.append(table);section.append(wrap);mount.append(section);
  }
}
function renderRoundMetrics(payload){
  const mount=document.querySelector('#round-metrics-results');mount.replaceChildren();
  if(!payload||payload.complete!==true||payload.contract_version!=='cn340-two-round-v1'){mount.append(node('p','note','Two-round metrics could not be read completely.'));return;}
  const groups=payload.groups||[],coverage=payload.coverage||[];
  if(payload.data_scope==='local_workbench_experimental')mount.append(node('p','note','Local experimental metrics · grouped by selection timing, model, and input path · not canonical LIVE results.'));
  if(!groups.length)mount.append(node('p','empty-state',payload.data_scope==='local_workbench_experimental'
    ?'No selected candidate has a scoreable actual in this range. Pending and unselected slots remain unscored.'
    :'No final outcome matched an on-time prediction for this round. Predictions and outcomes remain null/unscored until verified evidence is available.'));
  for(const group of groups){
    const card=node('article','metrics-group'),title=node('h3','',`${group.cohort?`${group.cohort.replaceAll('_',' ')} · `:''}${group.task} · ${group.round} · ${group.symbol} · ${group.release_id}${group.actual_model?` · ${group.actual_model}`:''}${group.input_path?` · ${group.input_path}`:''}`);card.append(title);
    const summary=group.task==='task2'
      ?`N ${group.n??group.sample_size} · ${group.metric_status||'Scored'} · Accuracy ${pct(group.accuracy)} · Balanced accuracy ${pct(group.balanced_accuracy)} · F1 Up ${pct(group.f1_up)}`
      :`N ${group.n??group.sample_size} · ${group.metric_status||'Scored'} · MAE ${num(group.mae)} THB · RMSE ${num(group.rmse)} THB`;
    card.append(node('p','',summary));
    if(payload.data_scope==='local_workbench_experimental')card.append(node('p','note',`Actual: ${group.actual_source||'unknown source'} · ${group.actual_finality||'unknown finality'}`));
    if(group.confusion_matrix){const matrix=node('p','note',`Confusion matrix (actual rows, predicted columns): ${group.confusion_matrix.values.map(row=>row.join(' / ')).join(' · ')}`);card.append(matrix);}
    mount.append(card);
  }
  const coverageCard=node('section','metrics-population');coverageCard.append(node('h3','','Round coverage and missing evidence'));
  for(const row of coverage){coverageCard.append(node('p','note',`${row.task} · ${row.round} · ${row.symbol}: ${row.scored}/${row.slots} scored · ${row.predictions} predictions · ${row.outcomes} final outcomes`));}
  const reasons=Object.entries(payload.excluded||{});
  if(reasons.length)coverageCard.append(node('p','note',`Unscored slots: ${reasons.map(([reason,count])=>`${reason} ${count}`).join(' · ')}`));
  if(coverage.length||reasons.length)mount.append(coverageCard);
}
function pct(value){return value==null?'—':`${(Number(value)*100).toFixed(1)}%`;}
function num(value){return value==null?'—':Number(value).toFixed(4);}
export {renderRoundSlots,renderRoundMetrics};
