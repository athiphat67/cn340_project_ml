import { text, statusThai, sourceThai, sourceClass, taskThai, horizonThai, captureDisclosureState, restoreDisclosureState, candleIntervalLabel, qualityFlagsLabel } from './format.js';
import { healthStatusRows } from './api.js';
import { symbolIdentity } from './symbol_identity.js';

function candleReadyLabel(ready){return ready==null?'Unknown status':ready?'Ready to aggregate':'No bars are available.';}

function detailList(entries){
  const list=document.createElement('dl');list.className='diagnostic-list';
  for(const [label,value] of entries){const term=document.createElement('dt');term.textContent=label;const description=document.createElement('dd');description.textContent=value==null||value===''?'—':String(value);list.append(term,description);}
  return list;
}

function intervalCards(info,diagnostic=false){
  const grid=document.createElement('div');grid.className='interval-quality-grid';
  for(const interval of ['5m','10m','15m','30m']){
    const candle=info.candles[interval],item=document.createElement('article');item.className='interval-quality';
    const title=document.createElement('strong');title.textContent=`${interval.slice(0,-1)} minutes`;
    const quality=candleIntervalLabel(candle);
    const state=document.createElement('span');state.className=`status-pill ${candle.health==='healthy'?'status-good':candle.health==='invalid'?'status-error':candle.health==='degraded'?'status-warn':'status-neutral'}`;state.textContent=quality;
    const count=document.createElement('small');count.textContent=candle.expected_observations==null||candle.actual_observations==null?'Point count unknown':`${candle.actual_observations}/${candle.expected_observations} points`;
    item.append(title,state,count);
    if(diagnostic){const coverage=candle.coverage_ratio==null?'Unknown':`${(Number(candle.coverage_ratio)*100).toFixed(1)}%`;item.append(detailList([['Missing points',candle.missing_observations],['Coverage',coverage],['Latest bar',text(candle.last_candle_bar_end,true)],['Latest complete bar',text(candle.last_complete_bar_end,true)],['Quality flags',qualityFlagsLabel(candle.quality_flags)]]));}
    grid.append(item);
  }
  return grid;
}

function renderHealthRows(data,symbols){
  const healthRows=document.querySelector('#health-cards'),dataRows=document.querySelector('#data-cards');
  const healthDisclosureState=captureDisclosureState(healthRows),dataDisclosureState=captureDisclosureState(dataRows);
  healthRows.replaceChildren();dataRows.replaceChildren();
  if(!symbols.length){const healthEmpty=document.createElement('p');healthEmpty.className='empty-state';healthEmpty.textContent='Feed status is unavailable until the symbol catalog loads.';healthRows.append(healthEmpty);const dataEmpty=document.createElement('p');dataEmpty.className='empty-state';dataEmpty.textContent='Data coverage is unavailable until the symbol catalog loads.';dataRows.append(dataEmpty);return;}
  for(const info of healthStatusRows(data,symbols)){
    const healthCard=document.createElement('article');healthCard.className='card diagnostic-card';
    const header=document.createElement('div');header.className='diagnostic-card-head';const identity=document.createElement('div');const title=symbolIdentity(info.symbol);const source=document.createElement('span');source.className=`source-pill ${sourceClass(info.source)}`;source.textContent=sourceThai(info.source);identity.append(title,source);
    const state=document.createElement('span');state.className=`status-pill ${info.status==='HEALTHY'?'status-good':info.status==='ERROR'?'status-error':['STALE','NO_DATA','DELAYED','FALLBACK'].includes(info.status)?'status-warn':'status-neutral'}`;state.textContent=statusThai(info.status);header.append(identity,state);
    const summary=detailList([['Source price time',text(info.last_source_data_time,true)],['Stale data',info.data_delay_seconds==null?'—':`${info.data_delay_seconds} seconds`]]);summary.classList.add('diagnostic-summary');
    const disclosure=document.createElement('details');disclosure.className='diagnostic-details';disclosure.dataset.disclosureKey=`health:${info.symbol}`;const summaryLabel=document.createElement('summary');summaryLabel.textContent='Connection and bar details';summaryLabel.dataset.focusKey=`health:${info.symbol}`;disclosure.append(summaryLabel,detailList([['Received at',text(info.last_observation_time,true)],['Last updated',text(info.last_successful_received_time,true)],['Response time',info.latency_ms==null?'—':`${info.latency_ms} ms`],['Latest bar',text(info.last_complete_bar_end,true)],['10-minute bar readiness',candleReadyLabel(info.candle_ready)],['Latest error',info.latestRecordedError||'—']]));
    healthCard.append(header,summary,disclosure);healthRows.append(healthCard);

    const dataCard=document.createElement('article');dataCard.className='card diagnostic-card';
    const dataHead=document.createElement('div');dataHead.className='diagnostic-card-head';const dataTitle=symbolIdentity(info.symbol);const updated=document.createElement('span');updated.className='muted';updated.textContent=`Updated ${text(info.last_successful_received_time,true)}`;dataHead.append(dataTitle,updated);
    const freshness=detailList([['Source price time',text(info.last_source_data_time,true)],['Data delay',info.data_delay_seconds==null?'—':`${info.data_delay_seconds} seconds`]]);freshness.classList.add('diagnostic-summary');
    const quality=intervalCards(info,true),dataDisclosure=document.createElement('details');dataDisclosure.className='diagnostic-details';dataDisclosure.dataset.disclosureKey=`data:${info.symbol}`;const dataSummary=document.createElement('summary');dataSummary.textContent='Data received and bar readiness';dataSummary.dataset.focusKey=`data:${info.symbol}`;dataDisclosure.append(dataSummary,detailList([['Received at',text(info.last_observation_time,true)],['Response time',info.latency_ms==null?'—':`${info.latency_ms} ms`],['10-minute bar readiness',candleReadyLabel(info.candle_ready)],['Latest error',info.latestRecordedError||'—']]));
    dataCard.append(dataHead,freshness,quality,dataDisclosure);dataRows.append(dataCard);
  }
  restoreDisclosureState(healthRows,healthDisclosureState);restoreDisclosureState(dataRows,dataDisclosureState);
}

function renderReadiness(releases){
  const root=document.querySelector('#readiness-cards');root.replaceChildren();
  for(const item of releases){
    const card=document.createElement('article');card.className='card readiness-card';
    const heading=document.createElement('div');heading.className='diagnostic-card-head';const title=document.createElement('h3');title.textContent=`${taskThai(item.task)} · ${horizonThai(item.horizon)}`;
    const release=document.createElement('span');release.className=`status-pill ${item.release_available?'status-good':'status-warn'}`;release.textContent=item.release_available?'Release available':'Release unavailable';heading.append(title,release);card.append(heading);
    const state=detailList([['Model version',item.model_version],['Required interval',item.input_interval],['Input eligibility',item.input_eligibility==='runtime_gated'?'Runtime gated':'Unknown'],['Baseline',item.baseline?'Yes':'No'],['Execution status','Unknown until observed'],['Prediction targets',(item.symbols||[]).join(', ')||'None configured']]);card.append(state);root.append(card);
  }
}

function renderRoundReadiness(payload,date){
  const root=document.querySelector('#round-readiness-cards');root.replaceChildren();
  if(payload?.status==='loading'){root.textContent=`Loading readiness for ${date}…`;return;}
  if(payload?.status!=='ok'||payload.contract_version!=='cn340-two-round-v1'||!Array.isArray(payload.readiness)){
    root.textContent='Round readiness unavailable.';return;
  }
  if(!payload.readiness.length){root.textContent=`No scheduled slots for ${date}. Choose a reviewed trading date.`;return;}
  for(const item of payload.readiness){
    const card=document.createElement('article');card.className='card readiness-card';
    const title=document.createElement('h3');title.textContent=`${item.symbol} · ${taskThai(item.task)} · ${item.round==='morning'?'Morning':'Afternoon'}`;
    card.append(title,detailList([['Session date',date],['Release readiness',item.release_state||'Unknown'],
      ['Reason',item.release_reason||'—'],['Execution','Unknown until observed']]));root.append(card);
  }
}

function clearHealthStatus(reason='Unable to refresh status'){
  document.querySelector('#overall').textContent=`Feed data status: unavailable`;
  document.querySelector('#overall').dataset.status='unknown';
  document.querySelector('#database').textContent='Unknown status';
  document.querySelector('#updated').textContent='Status check failed';
  document.querySelector('#sidebar-status').textContent='Unavailable';
  document.querySelector('#sidebar-updated').textContent=reason;
  document.querySelector('#sidebar-dot').classList.add('is-error');
  document.querySelector('#market-label').textContent='SET collection status unknown';
  document.querySelector('#market-session').textContent='';
  document.querySelector('#market-dot').classList.add('unknown');document.querySelector('#market-dot').classList.remove('closed');
  document.querySelector('#health-service').textContent='Unknown status';
  document.querySelector('#health-database').textContent='Unknown status';
  document.querySelector('#health-session').textContent='Unknown status';
  document.querySelector('#health-source').textContent='Unknown';document.querySelector('#health-source').className='source-pill source-neutral';
  document.querySelector('#data-source').textContent='Unknown';document.querySelector('#data-source').className='source-pill source-neutral';
  document.querySelector('#health-checked-at').textContent=`Unable to check · ${reason}`;
  document.querySelector('#health-cards').replaceChildren();
  document.querySelector('#data-cards').replaceChildren();
}

export { renderHealthRows, renderReadiness, renderRoundReadiness, clearHealthStatus };
