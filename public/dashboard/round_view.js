function node(tag, className, value){const item=document.createElement(tag);if(className)item.className=className;if(value!==undefined)item.textContent=value;return item;}
function renderRoundSlots(payload, tradeDate, filters={}){
  const mount=document.querySelector('#round-slots');mount.replaceChildren();
  if(payload?.status==='loading'){
    mount.append(node('p','note',`${tradeDate} · Loading round slots…`));
    return;
  }
  if(!payload||payload.status!=='ok'){
    mount.append(node('p','note','Two-round contract slots are unavailable.'));
    return;
  }
  const rows=payload.slots||[];
  const counts={};for(const row of rows)counts[row.readiness_state]=(counts[row.readiness_state]||0)+1;
  const expected=(filters.symbol?1:2)*(filters.task?1:2)*(filters.round?1:2);
  mount.append(node('p','note',`${tradeDate} · ${rows.length}/${expected} slots · ${Object.entries(counts).map(([state,count])=>`${state}: ${count}`).join(' · ')||'no trading slots'}`));
  if(!rows.length){mount.append(node('p','empty-state','No scheduled slots for this date and these filters.'));return;}
  const table=node('table','round-slot-table'),head=node('thead'),header=node('tr');
  for(const title of ['Round','Symbol','Task','Model readiness','Input','Data evidence','Attempt status','Prediction','Actual','Evaluation'])header.append(node('th','',title));
  head.append(header);table.append(head);const body=node('tbody');
  for(const row of rows){const tr=node('tr');
    const latest=row.latest_attempt||{},evidence=row.prediction_attempt||latest;
    const provenance=evidence.audit?.source_provenance||[];
    const times=provenance.flatMap(item=>[item.received_at,item.ingested_at]);
    const known=times.length>0&&times.every(value=>typeof value==='string'&&/([Zz]|[+-]\d{2}:\d{2})$/.test(value)&&Number.isFinite(Date.parse(value)));
    const receipt=known?new Date(times.reduce((max,value)=>Math.max(max,Date.parse(value)),-Infinity)).toLocaleString('en-GB',{timeZone:'Asia/Bangkok'}):null;
    const fresh=receipt?`Latest receipt · ${receipt} · source freshness unknown`:provenance.length?'Evidence timestamp unknown':'No input snapshot evidence';
    const evidenceText=row.input_warning?`${fresh} · ${row.input_warning}`:fresh;
    const result=row.prediction?.label??(row.prediction?.predicted_close==null?'—':`${row.prediction.predicted_close} THB`);
    const actual=row.outcome?.value_label??(row.outcome?.actual_value==null?'Unavailable':`${row.outcome.actual_value} THB`);
    const values=[row.round,row.symbol,row.task,row.readiness_state||'Unknown',row.input_quality||latest.input_state||'Unknown',evidenceText,
      latest.execution_status||'No attempt',result,actual,eligibilityLabel(row.evaluation_eligibility)];
    for(const value of values)tr.append(node('td','',String(value)));
    body.append(tr);
  }
  table.append(body);mount.append(table);
}
function eligibilityLabel(value){return ({ELIGIBLE:'Eligible',prediction_missing:'No eligible prediction',degraded_input_excluded:'Prediction shown · degraded input, excluded from metrics',actual_missing:'No actual yet',provenance_incomplete:'Evidence incomplete',outcome_not_final:'Actual is not final',reference_unavailable:'Approved reference unavailable',contract_mismatch:'Target mismatch',invalid_actual:'Actual invalid',label_actual_mismatch:'Label does not match actual',numeric_actual_mismatch:'Value does not match actual'})[value]||value||'Unknown';}
function renderRoundMetrics(payload){
  const mount=document.querySelector('#round-metrics-results');mount.replaceChildren();
  if(!payload||payload.complete!==true||payload.contract_version!=='cn340-two-round-v1'){mount.append(node('p','note','Two-round metrics could not be read completely.'));return;}
  const groups=payload.groups||[],coverage=payload.coverage||[];
  if(!groups.length)mount.append(node('p','empty-state','No final outcome matched an on-time prediction for this round. Predictions and outcomes remain null/unscored until verified evidence is available.'));
  for(const group of groups){
    const card=node('article','metrics-group'),title=node('h3','',`${group.task} · ${group.round} · ${group.symbol} · ${group.release_id}`);card.append(title);
    const summary=group.task==='task2'
      ?`N ${group.n} · Accuracy ${pct(group.accuracy)} · Balanced accuracy ${pct(group.balanced_accuracy)} · F1 Up ${pct(group.f1_up)}`
      :`N ${group.n} · MAE ${num(group.mae)} THB · RMSE ${num(group.rmse)} THB`;
    card.append(node('p','',summary));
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
