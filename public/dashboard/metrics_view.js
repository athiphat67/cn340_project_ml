import { num, sourceThai, predictionSourceThai, taskThai, horizonThai } from './format.js';

function renderMetrics(data){
  const badge=document.querySelector('#metrics-status-badge'),message=document.querySelector('#metrics-status'),table=document.querySelector('#metrics-results');
  const status=data.status||'unavailable',reason=data.reason||'';
  const reasons={verified_set_closes_unavailable:'No verified SET daily closes are available for this period.',no_matched_eligible_predictions:'No eligible live predictions match the available SET closes.',prediction_history_limit_reached:'Results are partial because the prediction history limit was reached.',database_unavailable:'Database unavailable. Metric data could not be checked.'};
  badge.className=`status-pill ${status==='available'?'status-good':status==='partial'?'status-warn':'status-neutral'}`;badge.textContent=status==='available'?'Available':status==='partial'?'Partial':'Unavailable';
  message.textContent=`${reasons[reason]||'Metrics use matched eligible predictions only.'} ${data.window?`${data.window.from} to ${data.window.to}`:''}`.trim();
  table.replaceChildren();
  if(!data.groups?.length){const empty=document.createElement('p');empty.className='empty-state';empty.textContent='No evaluated prediction records for the selected period.';table.append(empty);return;}
  const wrapper=document.createElement('div');wrapper.className='table-scroll';const grid=document.createElement('table');grid.className='metrics-table';
  const head=document.createElement('thead'),header=document.createElement('tr');
  for(const label of ['Task','Symbol','Horizon','Model version','Prediction method','Input source','Actual source','n','Score']){const th=document.createElement('th');th.textContent=label;header.append(th);}head.append(header);grid.append(head);
  const body=document.createElement('tbody');
  for(const row of data.groups){
    const tr=document.createElement('tr');const values=[taskThai(row.task),row.symbol,horizonThai(row.horizon),row.model_version,predictionSourceThai(row.prediction_method),sourceThai(row.input_source),sourceThai(row.actual_source),String(row.n)];
    for(const value of values){const td=document.createElement('td');td.textContent=value;tr.append(td);}
    const score=document.createElement('td');
    if(row.accuracy!=null){
      const accuracy=document.createElement('div');accuracy.textContent=`Accuracy ${(row.accuracy*100).toFixed(1)}%`;score.append(accuracy);
      const macro=document.createElement('div');macro.className='muted';macro.textContent=row.f1_macro==null?'Macro F1 unavailable':`Macro F1 ${(row.f1_macro*100).toFixed(1)}%`;score.append(macro);
      const details=document.createElement('details');details.className='metric-details';const summary=document.createElement('summary');summary.textContent='Class scores and confusion matrix';details.append(summary);
      const f1=document.createElement('p');f1.textContent=(row.confusion_matrix?.labels||[]).map(label=>`${label} F1 ${row.f1_by_class?.[label]==null?'unavailable':`${(row.f1_by_class[label]*100).toFixed(1)}%`} · support ${row.support_by_class?.[label]??'—'}`).join(' · ');details.append(f1);
      const matrix=row.confusion_matrix;const matrixTable=document.createElement('table');matrixTable.className='confusion-matrix';
      if(matrix?.labels?.length&&Array.isArray(matrix.values)){
        const caption=document.createElement('caption');caption.textContent='Rows: actual class; columns: predicted class';matrixTable.append(caption);
        const headRow=document.createElement('tr');const corner=document.createElement('th');corner.scope='col';corner.textContent='Actual ↓ / Predicted →';headRow.append(corner);
        for(const label of matrix.labels){const th=document.createElement('th');th.scope='col';th.textContent=label;headRow.append(th);}const thead=document.createElement('thead');thead.append(headRow);matrixTable.append(thead);
        const tbody=document.createElement('tbody');matrix.labels.forEach((label,index)=>{const line=document.createElement('tr'),th=document.createElement('th');th.scope='row';th.textContent=label;line.append(th);for(const value of matrix.values[index]||[]){const cell=document.createElement('td');cell.textContent=String(value);line.append(cell);}tbody.append(line);});matrixTable.append(tbody);details.append(matrixTable);
      }
      score.append(details);
    }else if(row.rmse!=null){score.textContent=`RMSE ${num(row.rmse)} · MAE ${num(row.mae)}`;}else{score.textContent='Unavailable';}
    tr.append(score);body.append(tr);
  }
  grid.append(body);wrapper.append(grid);table.append(wrapper);
}

export { renderMetrics };
