import { text, num, sourceThai, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai, predictionDetailKey } from './format.js';

function showPredictionHistory(data,{page=1,onData=()=>{}}={}){
  onData(data);
  const node=document.querySelector('#prediction-history-table'),records=[...(data.predictions||[])],sort=document.querySelector('#history-sort').value,group=document.querySelector('#history-group').value,openDetails=new Set([...node.querySelectorAll('details[data-detail-key][open]')].map(item=>item.dataset.detailKey)),focusedKey=document.activeElement?.dataset?.focusKey;
  records.sort((a,b)=>{const groupDelta=group?String(a[group]||'Unknown').localeCompare(String(b[group]||'Unknown')):0;if(groupDelta)return groupDelta;const delta=Date.parse(a.issued_at||'')-Date.parse(b.issued_at||'');return (sort==='asc'?delta:-delta)||String(a.prediction_id||'').localeCompare(String(b.prediction_id||''));});
  node.replaceChildren();
  if(!records.length){const empty=document.createElement('p');empty.className='history-empty';empty.textContent='No saved prediction records match these filters.';node.append(empty);}
  else{
    const table=document.createElement('table');table.className='prediction-ledger';const head=document.createElement('thead'),header=document.createElement('tr');
    for(const label of ['Issued at','Symbol','Task','Type','Model version','Result','Status']){const th=document.createElement('th');th.scope='col';th.textContent=label;header.append(th);}head.append(header);table.append(head);
    const body=document.createElement('tbody');let previousGroup=null;
    for(const row of records){
      const groupValue=group?row[group]||'Unknown':'',groupKey=group?`${group}:${groupValue}`:null;
      if(groupKey&&groupKey!==previousGroup){const groupRow=document.createElement('tr'),cell=document.createElement('td');groupRow.className='history-group-row';cell.colSpan=7;cell.textContent=`${group.replace('_',' ')} · ${groupValue}`;groupRow.append(cell);body.append(groupRow);previousGroup=groupKey;}
      const tr=document.createElement('tr');
      const issued=document.createElement('td');issued.dataset.label='Issued at';issued.textContent=text(row.issued_at,true);tr.append(issued);
      for(const [label,value] of [['Symbol',row.symbol],['Task',taskThai(row.task)],['Type',horizonThai(row.prediction_type||row.prediction_horizon)],['Model version',row.model_version||'Unknown']]){const td=document.createElement('td');td.dataset.label=label;td.textContent=value||'—';tr.append(td);}
      const resultCell=document.createElement('td');resultCell.dataset.label='Result';const kind=document.createElement('span');kind.className=`status-pill ${row.display_kind==='REAL_MODEL'?'status-good':row.display_kind==='BASELINE'?'status-neutral':row.display_kind==='FALLBACK'?'status-warn':'status-neutral'}`;kind.textContent=row.display_kind==='REAL_MODEL'?'Model':row.display_kind==='BASELINE'?'Baseline':row.display_kind==='FALLBACK'?'Fallback':row.display_kind||'Unknown';const value=document.createElement('div');value.textContent=row.prediction_label??(row.prediction_value==null?'No output':`${num(row.prediction_value)} THB`);const recordKey=predictionDetailKey(row),detail=document.createElement('details');detail.className='history-detail';detail.dataset.detailKey=recordKey;detail.open=openDetails.has(recordKey);const summary=document.createElement('summary');summary.textContent='Details';summary.dataset.focusKey=recordKey;detail.append(summary);const audit=row.prediction_audit||{},auditEntries=[['Source',sourceThai(row.source)],['Result type',predictionSourceThai(row.prediction_source)],['Input quality',qualityThai(row.input_quality)],['Model version',row.model_version],['Run ID',row.input_quality_details?.run_id],['Input cutoff',text(row.feature_cutoff_at,true)],['Origin date',row.origin_trade_date],['Target date',row.target_trade_date],['Deadline',text(row.deadline_at,true)],['Saved at',text(row.created_at,true)],['Saved before deadline',row.persisted_before_deadline===true?'Yes':row.persisted_before_deadline===false?'No':'Unknown'],['Evaluation eligibility',row.real_model_accuracy_eligible?'Eligible':'Ineligible'],['Audit status',audit.quality_status],['Fallback used',audit.fallback_used==null?'Unknown':audit.fallback_used?'Yes':'No'],['Fallback reason',audit.fallback_reason||row.input_quality_details?.reason],['Error',row.error_message]];const dl=document.createElement('dl');for(const [label,valueText] of auditEntries){const dt=document.createElement('dt');dt.textContent=label;const dd=document.createElement('dd');dd.textContent=valueText||'Unknown';dl.append(dt,dd);}detail.append(dl);resultCell.append(kind,value,detail);tr.append(resultCell);
      const statusCell=document.createElement('td');statusCell.dataset.label='Status';const status=document.createElement('span');status.className=`status-pill ${predictionStatusClass(row.status)}`;status.textContent=predictionStatusThai(row.status);statusCell.append(status);tr.append(statusCell);body.append(tr);
    }
    table.append(body);node.append(table);
  }
  if(focusedKey)node.querySelector(`[data-focus-key="${CSS.escape(focusedKey)}"]`)?.focus();
  const history=data.history||{page,page_size:records.length,has_more:false};
  document.querySelector('#history-state').textContent=`${records.length} saved attempts · ${history.has_more?'more available':'end of results'}`;
  document.querySelector('#history-page').textContent=`Page ${history.page}`;
  document.querySelector('#history-previous').disabled=history.page<=1;
  document.querySelector('#history-next').disabled=!history.has_more;
}

export { showPredictionHistory };
