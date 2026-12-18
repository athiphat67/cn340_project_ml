import { text, num, thaiDate, todayThai, statusThai, sourceThai, sourceClass, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai, predictionDetailKey, priceHistoryLabel, createRefreshCoordinator } from './format.js';
import { drawChart } from './charts.js';
import { fetchJson, getCandles, loadPredictions, loadPredictionHistory, loadCapabilities, loadMetrics, loadRoundSlots, loadBatchEReplay, loadReview, settleApis, validTradeDate, validHistoryRange, isCurrentRefresh, filterPredictionSlots, predictionStateOptions } from './api.js';
import { pageInfo, readRoute } from './router.js';
import { reviewDeployment, reviewModules, reviewSymbols } from './deploy_config.js';
import { renderCandidateHistory, resetCandidateHistoryPage } from './review_view.js';
import { stockBadge } from './stock.js';
import { attachChartInteractions } from './chart_interactions.js';
import { showPredictionHistory } from './predictions_view.js';
import { renderMetrics, renderMetricsPending, renderMetricsRangeNeeded, redrawMetrics } from './metrics_view.js';
import { renderRoundMetrics, renderRoundSlots } from './round_view.js';
import { renderBatchEReplay } from './replay_view.js';
import { symbolIdentity } from './symbol_identity.js';
let symbols=[],predictionSymbols=[],researchPeerSymbols=[],tasks=[],horizons=[];
const fields=[['Source price time','last_source_data_time',true],['Received at','last_observation_time',true],['Last updated','last_successful_received_time',true],['Response time','latency_ms',false,' ms'],['Stale data','data_delay_seconds',false,' seconds']];
const chartViews=new Map();
function disposeChartInteractions(root){root?.querySelectorAll('.chart').forEach(chart=>chart.dashboardDestroy?.());}
let predictionData=null,predictionDate=null,predictionHistoryData=null,catalogLoading=false,historyPage=1,predictionHistoryView='table';
function metric(label,value){const box=document.createElement('div');box.className='metric';box.innerHTML=`<span>${label}</span><strong>${value}</strong>`;return box;}
function sourcePill(source){const badge=document.createElement('span');badge.className=`source-pill ${sourceClass(source)}`;badge.textContent=sourceThai(source);return badge;}
const predictionStateThai=predictionStatusThai;
function candleReadyThai(ready){return ready==null?'Unknown status':ready?'Ready to aggregate':'No bars are available.';}
function renderPredictionHistory(data){showPredictionHistory(data,{page:historyPage,view:predictionHistoryView,onData:value=>{predictionHistoryData=value;}});}
function showPredictions(data,tradeDate){
  const selectedSource=document.querySelector('#prediction-source').value,rows=(data.predictions||[]).filter(row=>!selectedSource||row.source===selectedSource);
  const node=document.querySelector('#predictions'),openDetails=new Set([...node.querySelectorAll('details[open]')].map(item=>item.dataset.detailKey)),focusedKey=document.activeElement?.dataset?.focusKey;node.replaceChildren();
  document.querySelector('#prediction-state').textContent=`${rows.length} prediction records`;
  const manifests=(data.slot_manifest||[]).map(manifest=>({...manifest,slots:(manifest.slots||[]).filter(slot=>slot.origin_trade_date===tradeDate)})).filter(manifest=>manifest.slots.length&&(!selectedSource||manifest.source===selectedSource));
  const slots=manifests.flatMap(manifest=>manifest.slots.map(slot=>({...slot,manifest_source:manifest.source,schedule_applicable:manifest.schedule_applicable})));
  const observed=data.slot_manifest_observed_at,age=observed?Date.now()-Date.parse(observed):Infinity,slotNode=document.querySelector('#slot-state');
  if(!slots.length)slotNode.textContent='No schedule status is available for the selected date.';
  else if(!Number.isFinite(age)||age>180000)slotNode.textContent=`Schedule status last updated ${text(observed,true)}`;
  else{const counts={};for(const slot of slots)counts[slot.state]=(counts[slot.state]||0)+1;slotNode.textContent=`${slots.length} scheduled slots · ${Object.entries(counts).map(([state,count])=>`${predictionStateThai(state)} ${count}`).join(' · ')}`;}
  const stale=!Number.isFinite(age)||age>180000;
  predictionData=data;predictionDate=tradeDate;
  const allSlots=[];
  for(const symbol of predictionSymbols)for(const task of tasks)for(const horizon of horizons){
    const matches=item=>item.symbol===symbol&&item.task===task&&item.prediction_horizon===horizon&&item.origin_trade_date===tradeDate;
    const saved=rows.filter(matches),manifestSlot=slots.find(item=>matches(item)&&item.schedule_applicable)||slots.find(matches),slotState=stale&&manifestSlot?'STALE':manifestSlot?.state||'UNKNOWN';
    allSlots.push({symbol,task,horizon,saved,manifestSlot,states:[slotState,...saved.map(row=>row.status||'UNKNOWN'),saved.length?'PRESENT':'NO_RECORD'],sources:[...new Set([...saved.map(row=>row.source),manifestSlot?.manifest_source].filter(Boolean))]});
  }
  const stateSelect=document.querySelector('#prediction-state-filter'),selectedState=stateSelect.value,stateOptions=predictionStateOptions(allSlots.flatMap(slot=>slot.states),selectedState);
  stateSelect.replaceChildren(new Option('All statuses',''),...stateOptions.map(state=>new Option(predictionStateThai(state),state)));
  stateSelect.value=selectedState;
  const visibleSlots=filterPredictionSlots(allSlots,{symbol:document.querySelector('#prediction-symbol-filter').value,task:document.querySelector('#prediction-task-filter').value,horizon:document.querySelector('#prediction-horizon-filter').value,state:stateSelect.value,source:selectedSource});
  const outcomeState=document.querySelector('#outcome-state');
  outcomeState.textContent='Evaluation results appear in Metrics when verified closing prices are available.';
  for(const logicalSlot of visibleSlots){
    const {symbol,task,horizon,saved,manifestSlot}=logicalSlot,key=`${symbol}:${task}:${horizon}`,card=document.createElement('article');card.className='prediction-item';
    const head=document.createElement('div');head.className='prediction-item-head';const title=document.createElement('h3');title.textContent=`${taskThai(task)} · ${horizonThai(horizon)}`;head.append(symbolIdentity(symbol),title);
    const slotStatus=stale&&manifestSlot?'STALE':manifestSlot?.state||'UNKNOWN',slotState=document.createElement('span');slotState.className=`status-pill ${predictionStatusClass(slotStatus)}`;slotState.textContent=`Schedule · ${predictionStateThai(slotStatus)}`;head.append(slotState);card.append(head);
    const target=document.createElement('p');target.className='prediction-target';target.textContent=`Target date · ${saved[0]?.target_trade_date||manifestSlot?.target_trade_date||'Not specified'}`;card.append(target);
    if(!saved.length){const missing=document.createElement('p');missing.className='prediction-missing';missing.textContent='No saved prediction record.';card.append(missing);}
    for(const row of saved){
      const audit=row.prediction_audit||{},details=row.input_quality_details||{},result=document.createElement('div');result.className='prediction-result';
      const output=document.createElement('strong');output.className='prediction-output';output.textContent=row.prediction_label??`${num(row.prediction_value)} THB`;
      const status=document.createElement('span');status.className=`status-pill ${predictionStatusClass(row.status)}`;status.textContent=predictionStatusThai(row.status);result.append(output,status);
      const source=document.createElement('p');source.className='prediction-provenance';source.textContent=`${sourceThai(row.source)} · ${predictionSourceThai(row.prediction_source)}${row.real_model_accuracy_eligible?' · Eligible input for evaluation':' · Excluded from real-model metrics'}`;result.append(source);
      const recordKey=predictionDetailKey(row),disclosure=document.createElement('details');disclosure.className='prediction-details';disclosure.dataset.detailKey=recordKey;disclosure.open=openDetails.has(recordKey);const summary=document.createElement('summary');summary.textContent='Result and input details';summary.dataset.focusKey=recordKey;disclosure.append(summary);
      const detailList=document.createElement('dl');detailList.className='prediction-detail-list';
      const detailRows=[['Input source',sourceThai(row.source)],['Result type',predictionSourceThai(row.prediction_source)],['Input quality',qualityThai(row.input_quality)],['Audit status',audit.quality_status||'Unknown'],['Fallback',audit.fallback_used==null?'Unknown':audit.fallback_used?'Yes':'No'],['Model version',row.model_version||'Unspecified'],['Run ID',details.run_id||'Unspecified'],['Input cutoff',text(row.feature_cutoff,true)],['Issued at',text(row.issued_at,true)],['Model execution time',text(row.generated_at,true)],['Deadline',text(row.deadline_at,true)],['Target',row.target_trade_date||'Unspecified'],['Saved at',text(row.persisted_at||row.created_at,true)],['Saved before deadline',row.persisted_before_deadline===true?'Yes':row.persisted_before_deadline===false?'No':'Unknown'],['Evaluation eligibility',row.real_model_accuracy_eligible?'Eligible':'Ineligible']];
      if(row.prediction_probability!=null&&task==='task2')detailRows.push(['Probability of price increase',`${num(Number(row.prediction_probability)*100)}%`]);
      if(details.execution_mode)detailRows.push(['Execution mode',details.execution_mode]);
      for(const [label,value] of detailRows){const dt=document.createElement('dt');dt.textContent=label;const dd=document.createElement('dd');dd.textContent=value;detailList.append(dt,dd);}
      disclosure.append(detailList);const reason=audit.fallback_reason||details.reason||details.feature_snapshot_error;if(reason){const reasonNode=document.createElement('p');reasonNode.className='prediction-reason';reasonNode.textContent=`Reason / limitation: ${reason}`;disclosure.append(reasonNode);}result.append(disclosure);card.append(result);
    }
    const outcome=document.createElement('a');outcome.className='prediction-outcome';outcome.href='#/analysis';outcome.textContent='View evaluation metrics';card.append(outcome);node.append(card);
  }
  document.querySelector('#prediction-state').textContent=visibleSlots.length?`${rows.length} prediction records · showing ${visibleSlots.length} of 8 slots`:'No records match these filters.';
  if(focusedKey){[...node.querySelectorAll('[data-focus-key]')].find(item=>item.dataset.focusKey===focusedKey)?.focus();}
}
function showPredictionLoading(tradeDate){predictionData=null;predictionDate=tradeDate;document.querySelector('#predictions').replaceChildren();document.querySelector('#prediction-state').textContent=`Loading records for ${tradeDate}…`;document.querySelector('#slot-state').textContent='Checking prediction schedule…';document.querySelector('#outcome-state').textContent='Evaluation results appear in Metrics when verified closing prices are available.';}
function clearPredictionCoverage(reason){
  predictionData=null;
  document.querySelector('#predictions').replaceChildren();
  document.querySelector('#prediction-state').textContent=`Could not load records · ${reason}`;
  document.querySelector('#slot-state').textContent='Schedule status could not be checked.';
  document.querySelector('#outcome-state').textContent='Evaluation results appear in Metrics when verified closing prices are available.';
}
function clearPredictionHistory(reason){
  predictionHistoryData=null;document.querySelector('#prediction-history-table').replaceChildren();
  document.querySelector('#history-state').textContent=`Could not load prediction history · ${reason}`;
  document.querySelector('#history-previous').disabled=true;document.querySelector('#history-next').disabled=true;
}
function clearPredictionView(reason){clearPredictionCoverage(reason);clearPredictionHistory(reason);}
function historyFiltersFromControls(){
  const from=document.querySelector('#history-issued-from').value,to=document.querySelector('#history-issued-to').value;
  return {page:historyPage,source:document.querySelector('#prediction-source').value,
    symbol:document.querySelector('#prediction-symbol-filter').value,task:document.querySelector('#prediction-task-filter').value,
    prediction_type:document.querySelector('#prediction-horizon-filter').value,
    model_version:document.querySelector('#history-model').value.trim(),
    prediction_source:document.querySelector('#history-kind').value,status:document.querySelector('#history-status').value,
    sort:document.querySelector('#history-sort').value,
    issued_from:from?`${from}T00:00:00+07:00`:'',issued_to:to?`${to}T23:59:59.999+07:00`:'',
  };
}
async function buildCard(symbol,health,interval,tradeDate,loadedRows,historyStart,historyEnd,sourceMode='auto'){
  const card=document.createElement('section');card.className='card';
  const daily=interval==='1d',sourceChoice=daily?'set_web_daily':sourceMode,historyLabel=priceHistoryLabel(interval,tradeDate,todayThai()),rangeKey=daily?`${historyStart}:${historyEnd}`:tradeDate,rangeLabel=daily?`${historyStart} → ${historyEnd}`:thaiDate(tradeDate);
  const head=document.createElement('div');head.className='card-head';const identity=document.createElement('div');const title=symbolIdentity(symbol,'h2');const link=document.createElement('a');link.className='card-link';link.href=`#/stock/${symbol}`;link.textContent='Open symbol chart ↗';identity.append(title,link);const headBadges=document.createElement('div');headBadges.className='card-head-badges';const sourceBadge=sourcePill(sourceChoice==='auto'?health.source:sourceChoice);const badge=document.createElement('span');badge.className=`badge ${historyLabel?'HISTORICAL':health.status||'ERROR'}`;badge.textContent=historyLabel||`Auto feed · ${statusThai(health.status)}`;headBadges.append(sourceBadge,badge);head.append(identity,headBadges);card.append(head);
  const intervalThai=interval==='5m'?'5 minutes':interval==='10m'?'10 minutes':interval==='15m'?'15 minutes':'30 minutes';
  const chartLabel=daily?'Daily close · SET':interval==='1m'?'1-minute prices':`Aggregated price · ${intervalThai}`;
  const wrap=document.createElement('div');wrap.className='chart-wrap';const chartTitle=document.createElement('div');chartTitle.className='chart-title';chartTitle.innerHTML=`<strong>${chartLabel}</strong><span class="muted">${rangeLabel}</span>`;wrap.append(chartTitle);const tools=document.createElement('div');tools.className='chart-tools';const chart=document.createElement('div');chart.className='chart';const hover=document.createElement('div');hover.className='chart-hover';hover.hidden=true;const viewKey=`${symbol}:${interval}:${rangeKey}:${sourceMode}`,view=chartViews.get(viewKey)||{start:0,count:0,zoom:1,zoomed:false,followLatest:true};chartViews.set(viewKey,view);const candles=[];wrap.append(tools,chart,hover);card.append(wrap);
  const chartController=attachChartInteractions({chart,tools,hover,rows:candles,view,redraw:rows=>{if(chart.dataset.apiStatus==='unavailable')return;drawChart(chart,rows,interval,tradeDate,view);},formatPoint:candle=>interval==='1m'&&candle.close==null?`${text(candle.timestamp||candle.observation_time,true)} · Sampled price ${num(candle.price)}`:`${interval==='1d'?candle.trade_date:text(candle.timestamp||candle.observation_time,true)} · O ${num(candle.open)} · H ${num(candle.high)} · L ${num(candle.low)} · C ${num(candle.close)}`});
  try{const loaded=loadedRows===undefined?await getCandles(symbol,interval,tradeDate,historyStart,historyEnd,undefined,sourceMode):loadedRows;if(loaded===null)throw Error();chartController.setRows(loaded);const inferredSource=sourceChoice==='auto'&&(historyLabel||interval==='15m')?'yahoo_chart_1m':health.source;const actualSource=loaded.at(-1)?.source||(sourceChoice==='auto'?inferredSource:sourceChoice);sourceBadge.replaceWith(sourcePill(actualSource));if(interval==='1m')chartTitle.querySelector('strong').textContent=loaded.length?(loaded.every(row=>row.close==null)?'1-minute sampled prices':'1-minute OHLC candles'):actualSource==='settrade_web'?'1-minute sampled prices':'1-minute OHLC candles';else if(interval==='15m'&&actualSource==='settrade_web')chartTitle.querySelector('strong').textContent='15-minute provider bars unavailable for snapshot source';else if(actualSource==='settrade_web')chartTitle.querySelector('strong').textContent=`Snapshot-derived OHLC · ${intervalThai}`;}catch(_){chartController.clear('Chart data could not be loaded.','unavailable');}
  if(daily&&!['ADVANC','KBANK'].includes(symbol))chartController.clear('No daily history is available for this symbol.');
  const latest=candles[candles.length-1],latestPrice=latest?.price??latest?.close;const quote=document.createElement('div');quote.className='quote';quote.innerHTML=`<div class="price">${num(latestPrice)}</div><div class="quote-time">${daily?'Latest close in selected range':historyLabel?'Historical price for selected date':interval==='1m'?'Latest minute price':'Latest price for selected date'}<br>${daily?(latest?.trade_date||'—'):text(latest?.timestamp,true)}</div>`;card.insertBefore(quote,wrap);
  const ohlc=document.createElement('div');ohlc.className='ohlc';renderQuoteMetrics(ohlc,latest,interval);card.append(ohlc);
  chart.dataset.chartKey=viewKey;let healthBox=null;
  chart.dashboardUpdate=(rows,nextHealth={})=>{if(rows===null)chartController.clear('Chart data could not be loaded.','unavailable');else chartController.setRows(rows||[]);const current=rows?.at(-1),price=current?.price??current?.close;quote.querySelector('.price').textContent=num(price);quote.querySelector('.quote-time').innerHTML=`${daily?'Latest close in selected range':historyLabel?'Historical price for selected date':interval==='1m'?'Latest minute price':'Latest price for selected date'}<br>${daily?(current?.trade_date||'—'):text(current?.timestamp,true)}`;renderQuoteMetrics(ohlc,current,interval);const badge=card.querySelector('.card-head .badge'),presentation=stockBadge(nextHealth.status,historyLabel);if(badge){badge.textContent=historyLabel||`Auto feed · ${statusThai(nextHealth.status)}`;badge.className=presentation.className;}const actualSource=interval==='15m'&&sourceChoice==='auto'?'yahoo_chart_1m':current?.source||(sourceChoice==='auto'?nextHealth.source:sourceChoice);card.querySelector('.card-head .source-pill')?.replaceWith(sourcePill(actualSource));chartTitle.querySelector('strong').textContent=interval==='1m'?(rows?.length?(rows.every(row=>row.close==null)?'1-minute sampled prices':'1-minute OHLC candles'):actualSource==='settrade_web'?'1-minute sampled prices':'1-minute OHLC candles'):interval==='15m'&&actualSource==='settrade_web'?'15-minute provider bars unavailable for snapshot source':actualSource==='settrade_web'?`Snapshot-derived OHLC · ${intervalThai}`:chartLabel;if(healthBox)renderStockHealth(healthBox,nextHealth);};
  if(daily){const provenance=document.createElement('p');provenance.className='note';provenance.textContent=`SET daily history · ${candles.length} sessions · updated ${text(latest?.retrieved_at,true)}`;card.append(provenance);return card;}
  if(historyLabel){const source=latest?.source||(sourceChoice==='auto'?'yahoo_chart_1m':sourceChoice),provenance=document.createElement('p');provenance.className='note';provenance.textContent=source==='yahoo_chart_1m'?`Provider OHLCV · Unverified · ${sourceThai(source)} · source time ${text(latest?.timestamp,true)} · received ${text(latest?.received_at,true)}`:`Historical source · ${sourceThai(source)}`;card.append(provenance);return card;}
  healthBox=document.createElement('div');healthBox.className='health';renderStockHealth(healthBox,health);card.append(healthBox);return card;
}

function renderQuoteMetrics(node,row,interval){
  if(interval==='1m'&&row?.close==null)node.replaceChildren(metric('Sampled price',num(row?.price)),metric('Observed at',text(row?.timestamp,true)));
  else node.replaceChildren(...[['Open',row?.open],['High',row?.high],['Low',row?.low],['Close',row?.close]].map(([label,value])=>metric(label,num(value))));
}

function renderStockHealth(healthBox,health={}){
  const list=document.createElement('dl');const sourceTitle=document.createElement('dt'),sourceValue=document.createElement('dd');sourceTitle.textContent='Data source';sourceValue.append(sourcePill(health.source));list.append(sourceTitle,sourceValue);for(const [label,key,date,suffix] of fields){const dt=document.createElement('dt');dt.textContent=label;const dd=document.createElement('dd');dd.textContent=text(health[key],date,suffix);list.append(dt,dd);}const candlesBox=document.createElement('div');candlesBox.className='candles';const candlesTitle=document.createElement('div');candlesTitle.className='candles-title';candlesTitle.textContent='Candle coverage';candlesBox.append(candlesTitle);for(const item of ['5m','10m','15m','30m']){const row=document.createElement('div');row.className='row';const info=health.candles?.[item]||{};const label=document.createElement('span');label.textContent=`${item.slice(0,-1)} minutes`;const quality=document.createElement('span');quality.className=info.available&&info.health==='healthy'?'ready':'missing';const count=`${info.actual_observations??'—'}/${info.expected_observations??'—'} points`;quality.textContent=info.available?`${info.health==='healthy'?'Complete':info.health==='degraded'?(health.source==='yahoo_chart_1m'?'Unverified provider':'Snapshot-derived · partial'):'Invalid data'} ${count} · ${text(info.last_candle_bar_end,true)}`:info.known===false||!Object.keys(info).length?'Status unknown':item==='15m'?'No provider 15-minute bars are available.':'No bars are available.';row.append(label,quality);candlesBox.append(row);}const children=[list,candlesBox];if(health.error){const err=document.createElement('div');err.className='note';err.textContent=`Latest error: ${health.error}`;children.push(err);}healthBox.replaceChildren(...children);
}
function buildSparkline(rows){
  const points=rows.slice(-36).map(row=>Number(row.price??row.close)).filter(Number.isFinite);
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 240 56');svg.setAttribute('role','img');svg.setAttribute('aria-label','Recent price trend');
  if(points.length<2)return svg;
  const min=Math.min(...points),span=Math.max(...points)-min||1;
  const path=document.createElementNS(svg.namespaceURI,'polyline');
  path.setAttribute('points',points.map((value,index)=>`${index/(points.length-1)*236+2},${50-(value-min)/span*44}`).join(' '));
  path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','2.5');path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');svg.append(path);return svg;
}

async function buildOverviewCard(symbol,health,interval,tradeDate,loadedRows,historyStart,historyEnd,sourceMode='auto'){
  const card=document.createElement('article');card.className='summary-card';
  const historyLabel=priceHistoryLabel(interval,tradeDate,todayThai()),sourceChoice=interval==='1d'?'set_web_daily':sourceMode;
  const head=document.createElement('div');head.className='summary-head';
  const identity=document.createElement('div');
  const title=symbolIdentity(symbol,'h3');identity.append(title);
  const badge=document.createElement('span');badge.className=`badge ${historyLabel?'HISTORICAL':health.status||'ERROR'}`;badge.textContent=historyLabel||`Auto feed · ${statusThai(health.status)}`;head.append(identity,badge);
  const content=document.createElement('div');content.className='summary-content';
  try{
    const rows=loadedRows===undefined?await getCandles(symbol,interval,tradeDate,historyStart,historyEnd,undefined,sourceMode):loadedRows;if(rows===null)throw Error();const latest=rows.at(-1);content.dataset.apiStatus=latest?'ok':'empty';
    const price=document.createElement('strong');price.className='summary-price';price.textContent=num(latest?.price??latest?.close);
    const time=document.createElement('span');time.className='summary-time';time.textContent=latest?`${historyLabel||(interval==='1m'&&latest.close==null?'Sampled':'Updated')} ${interval==='1d'?latest.trade_date:text(latest.timestamp||latest.observation_time,true)}`:interval==='1d'&&!['ADVANC','KBANK'].includes(symbol)?'No daily data for this symbol.':'No price data is available for the selected date.';
    const spark=buildSparkline(rows);spark.classList.add('summary-sparkline');
    const intervalLabel=document.createElement('small');intervalLabel.className='muted';intervalLabel.textContent=`${interval==='1d'?'Daily':interval==='1m'?(latest?.close==null?'Sampled prices':'OHLC bars'):'Aggregated '+interval.replace('m',' minutes')} · ${rows.length} points`;
    const actualSource=interval==='15m'&&sourceChoice==='auto'?'yahoo_chart_1m':latest?.source||(sourceChoice==='auto'?health.source:sourceChoice);
    content.append(price,time,spark,intervalLabel,sourcePill(actualSource));
  }catch(_){
    content.dataset.apiStatus='unavailable';
    const unavailable=document.createElement('p');unavailable.className='summary-unavailable';unavailable.textContent='Price data could not be loaded.';content.append(unavailable);
  }
  const link=document.createElement('a');link.className='summary-link';link.href=`#/stock/${symbol}`;link.textContent='Open symbol chart ↗';card.append(head,content,link);return card;
}

let refreshRequest=0;
const refreshCoordinator=createRefreshCoordinator(busy=>{const button=document.querySelector('#refresh-button');button.disabled=busy;button.setAttribute('aria-busy',String(busy));button.setAttribute('aria-label',busy?'Refreshing dashboard':'Refresh dashboard');button.title=busy?'Refreshing dashboard':'Refresh dashboard';button.classList.toggle('is-refreshing',busy);},()=>{refreshRequest++;});
let currentPage={name:'overview',symbol:'ADVANC'};
let metricsPage=1;
let customMetricsRangeReady=true;

function metricsFiltersFromControls(){
  const period=document.querySelector('#metrics-window').value,activeTask=document.querySelector('[role="tab"][aria-selected="true"][data-metrics-task]')?.dataset.metricsTask||'';
  return {period,from:document.querySelector('#metrics-from').value,to:document.querySelector('#metrics-to').value,
    task:activeTask,symbol:document.querySelector('#metrics-symbol').value,horizon:document.querySelector('#metrics-horizon').value,
    include_fallback:document.querySelector('#metrics-include-fallback').checked,
    include_degraded:document.querySelector('#metrics-include-degraded').checked,
    scope:document.querySelector('#metrics-scope').value,model:document.querySelector('#metrics-model').value,
    source:document.querySelector('#metrics-source').value,page:metricsPage,page_size:100};
}

function roundMetricsFiltersFromControls(){
  return {period:document.querySelector('#round-metrics-window').value,
    from:document.querySelector('#round-metrics-from').value,to:document.querySelector('#round-metrics-to').value,
    symbol:document.querySelector('#round-metrics-symbol').value,task:document.querySelector('#round-metrics-task').value,
    round:document.querySelector('#round-metrics-round').value,contract_version:'cn340-two-round-v1'};
}

const workbenchTime=value=>{const date=new Date(value);return value&&!Number.isNaN(date.valueOf())?new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',timeZone:'Asia/Bangkok'}).format(date)+' ICT (UTC+7)':'—';};
function createMetricModeSwitch(group,left,right,selectedLeft,onChange){
  const control=document.createElement('div');control.className='metric-mode-control';control.setAttribute('role','group');
  const name=document.createElement('span');name.className='metric-mode-name';name.textContent=group;
  const leftOption=document.createElement('span');leftOption.className='metric-mode-option';leftOption.textContent=left;
  const button=document.createElement('button');button.type='button';button.className='metric-mode-switch';button.setAttribute('role','switch');
  button.setAttribute('aria-label',`${group}: ${left} or ${right}`);
  const thumb=document.createElement('span');thumb.className='metric-mode-switch-thumb';thumb.setAttribute('aria-hidden','true');button.append(thumb);
  const rightOption=document.createElement('span');rightOption.className='metric-mode-option';rightOption.textContent=right;
  const setSelected=value=>{selectedLeft=value;button.setAttribute('aria-checked',String(!value));button.setAttribute('aria-label',`${group}: ${value?left:right}`);leftOption.classList.toggle('is-selected',value);rightOption.classList.toggle('is-selected',!value);};
  button.addEventListener('click',()=>{const nextLeft=button.getAttribute('aria-checked')==='true';setSelected(nextLeft);onChange(nextLeft);});
  control.append(name,leftOption,button,rightOption);setSelected(selectedLeft);
  return {element:control,setSelected};
}
let metricsMode='daily',metricsOverviewView='cards',metricsKpiMode='combined',metricsDashboard=null;
function localMetricsFiltersFromControls(){
  const day=document.querySelector('#metrics-date').value;
  return metricsMode==='daily'?{from:day,to:day}:{from:document.querySelector('#local-metrics-from').value,to:document.querySelector('#local-metrics-to').value};
}
function localMetricsRangeError(){
  const {from,to}=localMetricsFiltersFromControls(),error=document.querySelector('#local-metrics-range-error');
  const invalid=!validTradeDate(from)||!validTradeDate(to)||from>to||to>todayThai();
  error.textContent=invalid?'Choose valid dates, through today.':'';
  if(invalid)document.querySelector('#local-metrics-results').replaceChildren();
  return invalid;
}
function renderLocalMetrics(data){
  const mount=document.querySelector('#local-metrics-results'),d=data.dashboard;
  if(!d){mount.textContent='Selected metrics are unavailable. Refresh after the backend is updated.';return;}
  metricsDashboard=d;
  const el=(tag,cls,value)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(value!=null)n.textContent=String(value);return n;};
  const pct=v=>v==null?'—':`${(v*100).toFixed(1)}%`,money=v=>v==null?'—':`${v.toFixed(2)} THB`;
  const signed=(v,unit='%')=>v==null?'—':`${v>=0?'+':''}${v.toFixed(1)}${unit}`;
  const reason=r=>({actual_not_available:'Waiting for market actual',reference_or_coverage_missing:'Opening reference or bar coverage missing',official_finality_pending:'Waiting for final source confirmation',prediction_release_or_snapshot_missing:'Prediction evidence incomplete (release / snapshot)',candidate_not_selected:'No candidate selected',target_not_finished:'Market session has not finished'}[r]||r||'Waiting for source evidence');
  const disclosure=(label,content)=>{const n=el('details','metric-disclosure');n.append(el('summary','',label),content);return n;};
  const table=(labels,values,label)=>{const wrap=el('div','metric-table-wrap'),t=el('table','metric-table');t.setAttribute('aria-label',label);const head=el('thead'),hr=el('tr');for(const x of labels){const th=el('th','',x);th.scope='col';hr.append(th);}head.append(hr);const body=el('tbody');for(const cells of values){const tr=el('tr');cells.forEach((cell,i)=>{const td=el('td');td.dataset.label=labels[i];if(cell instanceof Node)td.append(cell);else td.textContent=String(cell??'—');tr.append(td);});body.append(tr);}t.append(head,body);wrap.append(t);return wrap;};
  const c=d.overview.coverage,bar=el('div','metric-coverage');
  bar.append(el('strong','',`${c.scored}/${c.total} evidence complete`),el('span','',`${c.replay_included} replay slots included in metrics`),el('span','',`${c.awaiting_actual} waiting for actual`),el('span','',`${c.incomplete_prediction} incomplete evidence`));
  if(c.unselected)bar.append(el('span','',`${c.unselected} unselected`));
  if(c.provisional)bar.append(el('span','metric-badge',`${c.provisional} provisional`));
  const replay=d.slots.filter(s=>s.replay).length;if(replay)bar.append(el('span','metric-badge',`${replay} replay selections`));
  const buildKpis=summary=>{
    const cards=el('div','metric-kpis');
    for(const task of ['task2','task3']){
      const m=summary[task],b=m.comparison,card=el('section',`metric-kpi ${task}`);
      card.append(el('h3','',task==='task2'?'Task 2 · Direction':'Task 3 · Price'));
      const stats=el('div','metric-stats');
      for(const [label,value] of task==='task2'?[['Accuracy',pct(m.accuracy)],['Balanced accuracy',pct(m.balanced_accuracy)]]:[['MAE',money(m.mae)],['RMSE',money(m.rmse)]]){
        const box=el('div');box.append(el('span','metric-label',label),el('strong','metric-number',value));stats.append(box);
      }
      const replayNote=m.unverified_replay_sample_size?` · includes ${m.unverified_replay_sample_size} replay with incomplete evidence`:'';
      card.append(stats,el('p','metric-caption',task==='task2'?(m.sample_size?`${m.confusion_matrix.values[0][0]+m.confusion_matrix.values[1][1]}/${m.sample_size} correct · N=${m.sample_size}${replayNote}`:'No scoreable direction results · N=0'):`N=${m.sample_size} · lower price error is better${replayNote}`));
      const base=el('div','metric-baseline');base.append(el('strong','',b.name));
      const anchorNote=task==='task3'&&b.reconstructed_n?` · ${b.reconstructed_n} retrospective anchors`:'';
      if(b.paired_n){
        base.append(el('span','',task==='task2'?`Accuracy ${pct(b.baseline.accuracy)} · Balanced ${pct(b.baseline.balanced_accuracy)}`:`MAE ${money(b.baseline.mae)} · RMSE ${money(b.baseline.rmse)}`));
        if(task==='task2')base.append(el('span',b.accuracy_delta_pp>0?'metric-positive':b.accuracy_delta_pp<0?'metric-negative':'',`${signed(b.accuracy_delta_pp,' pp')} vs baseline`));
        if(b.paired_n!==m.sample_size)base.append(el('span','',`Compared on ${b.paired_n}/${m.sample_size} paired samples · paired model ${task==='task2'?pct(b.model.accuracy):money(b.model.mae)}${anchorNote}`));
        else base.append(el('span','',`Same ${b.paired_n} samples on both sides${anchorNote}`));
      }else base.append(el('span','',m.sample_size?'No saved baseline anchor for these historical outputs':'Waiting for scoreable samples'));
      card.append(base);cards.append(card);
    }
    return cards;
  };
  const kpiView=el('div','metric-kpi-view');
  const renderKpiMode=()=>{
    groupingSwitch.setSelected(metricsKpiMode==='combined');
    if(metricsKpiMode==='combined')kpiView.replaceChildren(buildKpis(d.overview));
    else{
      const symbols=el('div','metric-symbol-kpis');
      for(const symbol of ['ADVANC','KBANK']){
        const card=el('section','metric-symbol-kpi');card.append(el('h3',`wb-symbol-tag wb-symbol-tag--${symbol.toLowerCase()}`,symbol));
        card.append(buildKpis(d.symbols[symbol]));symbols.append(card);
      }
      kpiView.replaceChildren(symbols);
    }
  };
  const controls=el('div','metric-mode-controls');
  const viewSwitch=createMetricModeSwitch('View','Cards','Table',metricsOverviewView==='cards',selected=>{metricsOverviewView=selected?'cards':'table';renderOverviewView();});
  const groupingSwitch=createMetricModeSwitch('Cards','Combined','By symbol',metricsKpiMode==='combined',selected=>{metricsKpiMode=selected?'combined':'symbols';renderKpiMode();});
  controls.append(viewSwitch.element,groupingSwitch.element);
  renderKpiMode();
  const comparison=el('section','metric-section');
  const comparisonTitle=metricsMode==='daily'?`Daily breakdown · ${thaiDate(d.slots[0]?.trade_date||document.querySelector('#metrics-date').value)}`:`Period breakdown · ${thaiDate(document.querySelector('#local-metrics-from').value)} – ${thaiDate(document.querySelector('#local-metrics-to').value)}`;
  comparison.append(el('h3','',comparisonTitle));
  const cells=d.groups.map(g=>{
    const stock=el('div','metric-stock');stock.append(el('span',`wb-symbol-tag wb-symbol-tag--${g.symbol.toLowerCase()}`,g.symbol),el('span','metric-caption',g.round==='morning'?'Morning':'Afternoon'));
    const t2=g.task2,t3=g.task3,b=t3.comparison,improve=el('div');
    improve.append(el('strong',b.mse_improvement_pct>0?'metric-positive':b.mse_improvement_pct<0?'metric-negative':'',signed(b.mse_improvement_pct)));
    improve.append(el('small','metric-caption',b.paired_n?`Paired N=${b.paired_n}${b.improvement_reason==='baseline_mse_zero'?' · baseline MSE is zero':''}`:'Baseline unavailable'));
    const direction=el('div');direction.append(el('strong','',`${pct(t2.accuracy)} · N=${t2.sample_size}`),el('small','metric-caption',`Balanced ${pct(t2.balanced_accuracy)} · Base ${pct(t2.comparison.baseline.accuracy)}`));
    const price=el('div');price.append(el('strong','',`${money(t3.mae)} MAE · N=${t3.sample_size}`),el('small','metric-caption',`RMSE ${money(t3.rmse)}`));
    if(b.paired_n)price.append(el('small','metric-caption',`Base MAE ${money(b.baseline.mae)}${b.paired_n!==t3.sample_size?' · paired model '+money(b.model.mae):''}${b.reconstructed_n?' · '+b.reconstructed_n+' retrospective anchors':''}`));
    return [stock,direction,price,improve];
  });comparison.append(table(['Stock / session','Direction accuracy','Price error','MSE improvement'],cells,'Metrics by stock and session'));
  const overviewBody=el('div','metric-overview-body');
  const renderOverviewView=()=>{
    viewSwitch.setSelected(metricsOverviewView==='cards');
    groupingSwitch.element.hidden=metricsOverviewView!=='cards';
    overviewBody.replaceChildren(...(metricsOverviewView==='cards'?[kpiView,comparison]:[comparison]));
  };
  renderOverviewView();
  const details=el('div','metric-detail-grid');
  const stats=el('div','metric-detail-body'),m=d.overview.task2;
  stats.append(table(['Metric','Value'],[['Precision · Up',pct(m.precision_up)],['Recall · Up',pct(m.recall_up)],['F1 · Up',pct(m.f1_up)]],'Direction statistics'));
  if(m.confusion_matrix){const v=m.confusion_matrix.values;stats.append(el('p','metric-caption','Confusion matrix · actual rows / predicted columns'),table(['Actual / Predicted','Not Up','Up'],[['Not Up',v[0][0],v[0][1]],['Up',v[1][0],v[1][1]]],'Confusion matrix'));}
  stats.append(el('p','metric-caption','— means undefined or insufficient classes. Small N is descriptive; scores are not evidence of general forecasting skill.'));
  details.append(disclosure('Direction statistics',stats));
  const results=el('div','metric-detail-body');
  for(const row of d.slots){
    const item=el('article','metric-result');item.append(el('strong','',`${thaiDate(row.trade_date)} · ${row.symbol} · ${row.round} · ${row.task==='task2'?'Direction':'Price'}`));
    item.append(el('p','',`Predict ${row.prediction??'—'} → Actual ${row.actual??'—'} · ${row.status==='scored'?(row.task==='task2'?(row.correct?'Correct':'Incorrect'):`Error ${signed(row.signed_error,' THB')}`):reason(row.reason)}`));
    if(row.actual_finality)item.append(el('span','metric-caption',`${row.actual_source} · ${row.actual_finality}`));
    const proof=el('p','metric-evidence',`Model: ${row.actual_model} · ${row.release_id||'unknown'}\nAttempt: ${row.attempt_id||'—'}\nSnapshot: ${row.snapshot_id||'—'}\nOutcome: ${row.outcome_id||'—'}\nCandidate output: ${workbenchTime(row.candidate_at)} (${row.candidate_time_source||'unknown'})\nRecorded: ${workbenchTime(row.recorded_at)}\nActual received: ${workbenchTime(row.actual_received_at)}\nBaseline: ${row.baseline??'unavailable'} (${row.baseline_status||'no evidence'})\nAnchor source: ${row.baseline_source||'—'} · event ${workbenchTime(row.baseline_event_at)}\nAnchor rule: ${row.baseline_event_time_rule||'—'} · source received ${workbenchTime(row.baseline_received_at)}\nBaseline note: ${row.baseline_reason||'—'}\nInput path: ${row.input_path}`);
    item.append(disclosure('Evidence',proof));results.append(item);
  }
  const predictionDetails=disclosure(`Prediction vs actual · ${d.slots.length}`,results);
  predictionDetails.open=d.slots.some(row=>row.status==='incomplete_prediction');
  details.append(predictionDetails);
  const pending=el('div','metric-detail-body'),unscored=d.slots.filter(row=>row.status!=='scored');
  for(const row of unscored)pending.append(el('p','',`${thaiDate(row.trade_date)} · ${row.symbol} · ${row.round} · ${row.task}: ${reason(row.reason)}`));
  if(!unscored.length)pending.append(el('p','','All selected targets in this range have been evaluated.'));
  details.append(disclosure(`Needs attention · ${unscored.length}`,pending));
  mount.replaceChildren(bar,el('p','metric-caption','Project review · current selected results, including replay · reconstructed session anchors are labeled retrospective'),controls,overviewBody);
  if(metricsMode==='cumulative'){
    const daily=el('section','metric-section');daily.append(el('h3','','Daily results'));
    daily.append(table(['Date','Direction accuracy','Price MAE','Evidence complete / replay'],d.daily.map(day=>{
      const b=el('button','metric-day-link',thaiDate(day.trade_date));b.type='button';b.addEventListener('click',()=>{document.querySelector('#metrics-date').value=day.trade_date;setMetricsMode('daily');});
      return [b,`${pct(day.task2.accuracy)} · N=${day.task2.sample_size}`,`${money(day.task3.mae)} · N=${day.task3.sample_size}`,`${day.coverage.scored} / ${day.coverage.replay_included}`];
    }),'Daily cumulative results'));mount.append(daily);
  }
  mount.append(details);
  document.querySelector('#metrics-next').disabled=document.querySelector('#metrics-date').value>=todayThai();
  document.querySelector('#metrics-collect').disabled=!d.slots.some(row=>row.status!=='unselected'&&(row.actual==null||row.actual_finality==='provisional'));
  maybeAutoCollectActuals();
}
function setMetricsMode(mode){
  metricsMode=mode;document.querySelector('#metrics-day-controls').hidden=mode!=='daily';document.querySelector('#metrics-range-controls').hidden=mode!=='cumulative';
  document.querySelector('#metrics-daily').setAttribute('aria-pressed',String(mode==='daily'));document.querySelector('#metrics-cumulative').setAttribute('aria-pressed',String(mode==='cumulative'));refresh();
}
async function loadLocalEvaluationMetrics(){
  const {from,to}=localMetricsFiltersFromControls();return fetchJson(`/api/workbench/evaluations?${new URLSearchParams({from,to})}`);
}

function roundSlotsFiltersFromControls(){
  return {symbol:document.querySelector('#round-slot-symbol').value,task:document.querySelector('#round-slot-task').value,
    round:document.querySelector('#round-slot-round').value};
}

function roundMetricsRangeError(){
  const filters=roundMetricsFiltersFromControls(),error=document.querySelector('#round-metrics-range-error');
  const invalid=filters.period==='custom'&&(!validTradeDate(filters.from)||!validTradeDate(filters.to)||filters.from>filters.to||filters.to>todayThai());
  error.textContent=invalid?'Choose valid ordered dates for round metrics.':'';
  if(invalid){document.querySelector('#page-api-status').textContent='Data: Select a valid date range';const mount=document.querySelector('#round-metrics-results');mount.replaceChildren();const note=document.createElement('p');note.className='note';note.textContent='Choose a valid date range to load contract metrics.';mount.append(note);}
  return invalid;
}

function metricsPeriodDescription(){
  const period=document.querySelector('#metrics-window').value;
  const from=document.querySelector('#metrics-from').value,to=document.querySelector('#metrics-to').value;
  return period==='all_time'?'All history':period==='custom'?from&&to?`${from} to ${to}`:'Custom range · choose both dates':`Rolling ${period} days`;
}

function metricsPopulationDescription(){
  const fallback=document.querySelector('#metrics-include-fallback').checked,degraded=document.querySelector('#metrics-include-degraded').checked;
  const scope=document.querySelector('#metrics-scope').value==='system'
    ?`System outputs${fallback?' + operational fallback':''} · intentional baselines`
    :fallback?'ML + operational fallback':'Genuine ML';
  return `${scope}${degraded?' including degraded inputs':''}`;
}

function metricsCustomRangePending(){
  return currentPage.name==='analysis'&&document.querySelector('#view-analysis .legacy-archive').open
    &&document.querySelector('#metrics-window').value==='custom'&&!customMetricsRangeReady;
}

function metricsRefreshBlockedByCustomRange(){
  if(!metricsCustomRangePending())return false;
  renderMetricsRangeNeeded();
  return true;
}

function invalidateMetricsFilters({load=true,resetPage=true}={}){
  refreshRequest++;
  if(resetPage)metricsPage=1;
  document.querySelector('#metrics-filter-summary').textContent=`${metricsPeriodDescription()} · ${metricsPopulationDescription()}`;
  if(currentPage.name==='analysis'){
    if(!metricsRefreshBlockedByCustomRange())renderMetricsPending();
    if(load)refresh();
  }
}

function applyMetricsDateRange(from,to,error){
  if(!validTradeDate(from)||!validTradeDate(to)||from>to||to>todayThai()){
    error.textContent='Choose a valid range ending today or earlier.';
    return false;
  }
  error.textContent='';
  customMetricsRangeReady=true;
  invalidateMetricsFilters();
  return true;
}

function selectMetricsTask(button){
  document.querySelectorAll('[data-metrics-task]').forEach(tab=>{
    const selected=tab===button;tab.setAttribute('aria-selected',String(selected));tab.tabIndex=selected?0:-1;
  });
  document.querySelector('#metrics-results').setAttribute('aria-labelledby',button.id);
  invalidateMetricsFilters();
}

function handleMetricsTaskKeydown(event,tab){
  const tabs=[...document.querySelectorAll('[data-metrics-task]')],index=tabs.indexOf(tab);let next=null;
  if(event.key==='ArrowRight')next=tabs[(index+1)%tabs.length];
  else if(event.key==='ArrowLeft')next=tabs[(index-1+tabs.length)%tabs.length];
  else if(event.key==='Home')next=tabs[0];else if(event.key==='End')next=tabs.at(-1);
  if(next){event.preventDefault();next.focus();selectMetricsTask(next);}
}

function applyRoute(){
  currentPage=readRoute(location.hash,symbols,reviewDeployment,reviewModules);
  const moduleForPage={overview:'overview',stock:'stocks',analysis:'metrics',candidates:'candidate_history'};
  document.querySelectorAll('[data-view]').forEach(view=>{
    const allowed=view.dataset.view==='predictions'?!reviewDeployment:reviewModules.has(moduleForPage[view.dataset.view]||'');
    view.hidden=view.dataset.view!==currentPage.name||!allowed;
  });
  const primaryNav=document.querySelector('.primary-nav');
  document.querySelectorAll('[data-nav]').forEach(link=>{
    const moduleForNav={overview:'overview',stock:'stocks',analysis:'metrics',candidates:'candidate_history'};
    link.hidden=link.dataset.nav==='predictions'?reviewDeployment:!reviewModules.has(moduleForNav[link.dataset.nav]||'');
    const active=link.dataset.nav===currentPage.name||(currentPage.name==='stock'&&link.dataset.nav==='stock');
    link.classList.toggle('is-active',active);
    if(active){link.setAttribute('aria-current','page');revealPrimaryNavLink(primaryNav,link);}else link.removeAttribute('aria-current');
  });
  document.querySelector('#page-title').textContent=pageInfo[currentPage.name].title;
  if(reviewDeployment){document.querySelector('#sidebar-status').textContent='Read-only review';document.querySelector('#sidebar-updated').textContent='Local-First data · Supabase';}
  document.querySelector('#market-eyebrow').textContent='SET market';
  document.querySelector('#interval-control').hidden=!['overview','stock'].includes(currentPage.name);
  const chartPage=['overview','stock'].includes(currentPage.name),dailyRange=chartPage&&document.querySelector('#interval').value==='1d';
  document.querySelector('#market-source-control').hidden=!(chartPage&&!dailyRange);
  const predictionPage=currentPage.name==='predictions';
  document.querySelector('#view-controls-title').hidden=predictionPage;
  document.querySelector('#prediction-filter-title').hidden=!predictionPage;
  document.querySelector('#prediction-filter-summary').hidden=true;
  document.querySelector('.toolbar').setAttribute('aria-label',predictionPage?'Prediction filters':'Page filters');
  document.querySelector('#prediction-symbol-control').hidden=!predictionPage;
  document.querySelector('#prediction-advanced-filters').hidden=!predictionPage;
  document.querySelector('#trade-date-control').hidden=!(predictionPage||(chartPage&&!dailyRange));
  document.querySelector('#prediction-date-pagination').hidden=!predictionPage;
  updatePredictionDatePagination();
  document.querySelector('#history-range-control').hidden=!dailyRange;
  document.querySelector('#stock-control').hidden=currentPage.name!=='stock';
  if(reviewDeployment){
    const chartPage=['overview','stock'].includes(currentPage.name);
    document.querySelector('#refresh-button').hidden=true;
    document.querySelector('.toolbar').hidden=!chartPage;
    document.querySelector('#market-source-control').hidden=true;
    if(document.querySelector('#interval').options.length>2)document.querySelector('#interval').replaceChildren(new Option('1 minute','1m'),new Option('Daily','1d'));
    document.querySelector('#metrics-collect').hidden=true;
    document.querySelector('#round-metrics-diagnostics').hidden=true;
    document.querySelectorAll('#view-analysis > .legacy-archive').forEach(node=>node.hidden=true);
    document.querySelector('#metrics-day-controls').hidden=true;
    document.querySelector('#metrics-range-controls').hidden=false;
    document.querySelector('.metric-tabs').hidden=true;
  }
  const stockSelect=document.querySelector('#stock-symbol');
  if(stockSelect.value!==currentPage.symbol)stockSelect.value=currentPage.symbol;
}

function updatePredictionDatePagination(){
  const next=document.querySelector('#prediction-date-next');
  if(next)next.disabled=dateInput.value>=todayThai();
}

function revealPrimaryNavLink(nav,link){
  if(!nav||!link)return;
  const left=link.getBoundingClientRect().left-nav.getBoundingClientRect().left+nav.scrollLeft;
  const target=Math.max(0,left-(nav.clientWidth-link.offsetWidth)/2);
  nav.scrollTo({left:target,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
}

document.querySelectorAll('.primary-nav').forEach(nav=>nav.addEventListener('focusin',event=>{
  const link=event.target.closest('[data-nav]');
  if(link)revealPrimaryNavLink(event.currentTarget,link);
}));

function applyTheme(theme,persist=true){
  const selected=theme==='light'?'light':'dark';
  document.documentElement.dataset.theme=selected;
  const toggle=document.querySelector('#theme-toggle');
  const isDark=selected==='dark';
  toggle.setAttribute('aria-pressed',String(isDark));
  toggle.title='Dark theme';
  if(persist){try{localStorage.setItem('dashboard-theme',selected);}catch(_){}}
}

function updateMarketStatus(data){
  const overall=data.status==='healthy'?'Healthy':data.status==='degraded'?'Degraded':'Error';
  document.querySelector('#overall').textContent=`Feed data status: ${overall}`;
  document.querySelector('#overall').dataset.status=data.status==='healthy'?'good':data.status==='degraded'?'warning':'error';
  document.querySelector('#database').textContent=['ok','connected'].includes(data.database)?'Available':data.database||'—';
  document.querySelector('#updated').textContent=text(data.checked_at,true);
  const knownMarket=typeof data.market_open==='boolean',isOpen=data.market_open===true;
  document.querySelector('#market-dot').classList.toggle('unknown',!knownMarket||!isOpen);document.querySelector('#market-dot').classList.remove('closed');
  document.querySelector('#market-label').textContent=knownMarket&&isOpen?'SET collection window active':'Outside SET collection window · exchange state unknown';
  document.querySelector('#market-session').textContent=data.session_label??(data.market_session==='morning'?'Morning · 09:30–12:30':data.market_session==='afternoon'?'Afternoon · 13:30–16:40':'');
}

function clearStatusBanner(){
  document.querySelector('#overall').textContent='Feed data status: unavailable';
  document.querySelector('#overall').dataset.status='error';
  document.querySelector('#database').textContent='—';
  document.querySelector('#updated').textContent='—';
  document.querySelector('#market-label').textContent='Market status unavailable';
  document.querySelector('#market-session').textContent='Exchange session unknown';
  document.querySelector('#market-dot').classList.add('unknown');
}

function updateLocalWorkbenchStatus(data){
  const available=data.backend==='AVAILABLE'&&data.database==='AVAILABLE';
  document.querySelector('#sidebar-status').textContent=available?'Local Workbench available':'Local Workbench unavailable';
  document.querySelector('#sidebar-updated').textContent=`Local database ${data.database||'unknown'}${data.reason?` · ${data.reason}`:''}`;
  document.querySelector('#sidebar-dot').classList.toggle('is-error',!available);
}

async function refreshLocalWorkbenchStatus(){
  if(reviewDeployment)return;
  try{updateLocalWorkbenchStatus(await fetchJson('/api/workbench/health'));}
  catch(error){updateLocalWorkbenchStatus({backend:'UNAVAILABLE',database:'UNAVAILABLE',reason:error?.message||'Workbench API unavailable'});}
}

function renderCurrentMetricsResult(request,result){
  if(!isCurrentRefresh(request,refreshRequest))return false;
  if(result.status==='fulfilled'){
    if(result.value.preview_label)document.querySelector('#metrics-filter-summary').textContent=`${metricsPeriodDescription()} · Development fixture`;
    renderMetrics(result.value);
    if(result.value.preview_label)document.querySelector('.metrics-delivery-note')?.remove();
  }
  else renderMetrics({status:'unavailable',complete:false,reason:'database_unavailable'});
  return true;
}

async function performRefresh(){
  if(!reviewDeployment)refreshLocalWorkbenchStatus();
  if(!symbols.length)return;
  const request=++refreshRequest;
  const roundMetricsInvalid=currentPage.name==='analysis'&&roundMetricsRangeError();
  const localMetricsInvalid=currentPage.name==='analysis'&&localMetricsRangeError();
  const tradeDate=document.querySelector('#trade-date').value,dateError=document.querySelector('#date-error');
  const interval=document.querySelector('#interval').value,chartPage=['overview','stock'].includes(currentPage.name),dailyRange=chartPage&&interval==='1d';
  const historyStart=document.querySelector('#history-from').value,historyEnd=document.querySelector('#history-to').value;
  const validSelection=dailyRange?validHistoryRange(historyStart,historyEnd):!chartPage&&currentPage.name!=='predictions'?true:validTradeDate(tradeDate);
  if(!validSelection){
    if(dailyRange)document.querySelector('#history-error').textContent='Choose an ordered date range of up to 31 days.';
    else dateError.textContent='Select a valid date';
    if(currentPage.name==='overview')document.querySelector('#cards').replaceChildren();
    if(currentPage.name==='stock'){const mount=document.querySelector('#stock-card');disposeChartInteractions(mount);mount.replaceChildren();}
    if(currentPage.name==='predictions')clearPredictionView('Select a valid date');
    if(currentPage.name==='predictions')renderRoundSlots(null,tradeDate,roundSlotsFiltersFromControls());
    document.querySelector('#page-api-status').textContent='Check the selected date';
    return;
  }
  dateError.textContent='';document.querySelector('#history-error').textContent='';
  const healthRequest=reviewDeployment?Promise.resolve(null):fetchJson('/api/health');
  const sourceMode=document.querySelector('#market-data-source').value;
  if(currentPage.name==='predictions')renderRoundSlots({status:'loading'},tradeDate,roundSlotsFiltersFromControls());
  if(currentPage.name==='analysis'&&!localMetricsInvalid){metricsDashboard=null;document.querySelector('#metrics-collect').disabled=true;document.querySelector('#local-metrics-results').textContent='Loading selected results…';}
  if(currentPage.name==='analysis'&&!roundMetricsInvalid){const mount=document.querySelector('#round-metrics-results');mount.replaceChildren();const note=document.createElement('p');note.className='note';note.textContent='Loading contract metrics…';mount.append(note);}
  const reviewFrom=document.querySelector('#local-metrics-from').value,reviewThrough=document.querySelector('#local-metrics-to').value;
  const pageRequest=currentPage.name==='overview'?Promise.all(symbols.map(async symbol=>[symbol,await getCandles(symbol,interval,tradeDate,historyStart,historyEnd,undefined,sourceMode).catch(()=>null)])):currentPage.name==='stock'?getCandles(currentPage.symbol,interval,tradeDate,historyStart,historyEnd,undefined,sourceMode).catch(()=>null):currentPage.name==='candidates'?loadReview(document.querySelector('#review-history-from').value,document.querySelector('#review-history-through').value):currentPage.name==='predictions'?Promise.allSettled([loadRoundSlots(tradeDate,roundSlotsFiltersFromControls()),loadBatchEReplay(),...(document.querySelector('#view-predictions .legacy-archive').open?[loadPredictions(tradeDate),loadPredictionHistory(historyFiltersFromControls())]:[])]):currentPage.name==='analysis'?(reviewDeployment?loadReview(reviewFrom,reviewThrough):Promise.allSettled([roundMetricsInvalid?Promise.reject(new Error('invalid round metrics range')):document.querySelector('#round-metrics-diagnostics').open?loadMetrics(roundMetricsFiltersFromControls()):Promise.resolve(null),localMetricsInvalid?Promise.reject(new Error('invalid local metrics range')):loadLocalEvaluationMetrics(),...(document.querySelector('#view-analysis .legacy-archive').open&&!metricsCustomRangePending()?[loadMetrics(metricsFiltersFromControls())]:[])])):Promise.resolve(null);
  const [healthResult,pageResult]=await settleApis(healthRequest,pageRequest);
  if(!isCurrentRefresh(request,refreshRequest))return;
  if(!reviewDeployment){if(healthResult.status==='fulfilled')updateMarketStatus(healthResult.value);else clearStatusBanner();}
  const healthData=healthResult.status==='fulfilled'?(healthResult.value||{}):{};
  if(reviewDeployment&&['overview','stock'].includes(currentPage.name)){
    const rows=currentPage.name==='overview'&&pageResult.status==='fulfilled'?pageResult.value.flatMap(([,items])=>items||[]):currentPage.name==='stock'&&pageResult.status==='fulfilled'?pageResult.value||[]:[];
    const received=rows.map(row=>row.received_at).filter(Boolean).sort().at(-1);
    document.querySelector('#overall').textContent='Local-First review data';document.querySelector('#database').textContent='Supabase';
    document.querySelector('#updated').textContent=received?text(received,true):'—';
  }
  if(currentPage.name==='overview'&&pageResult.status==='fulfilled'){
    const cards=await Promise.all(pageResult.value.map(([symbol,rows])=>buildOverviewCard(symbol,healthData.symbols?.[symbol]||{},interval,tradeDate,rows,historyStart,historyEnd,sourceMode)));
    if(!isCurrentRefresh(request,refreshRequest))return;
    document.querySelector('#cards').replaceChildren(...cards);
  }
  if(currentPage.name==='stock'){
    const mount=document.querySelector('#stock-card'),rangeKey=interval==='1d'?`${historyStart}:${historyEnd}`:tradeDate,chartKey=`${currentPage.symbol}:${interval}:${rangeKey}:${sourceMode}`,existing=mount.querySelector('.chart');
    if(existing?.dataset.chartKey===chartKey&&typeof existing.dashboardUpdate==='function')existing.dashboardUpdate(pageResult.status==='fulfilled'?pageResult.value:null,healthData.symbols?.[currentPage.symbol]||{});
    else{const card=await buildCard(currentPage.symbol,healthData.symbols?.[currentPage.symbol]||{},interval,tradeDate,pageResult.status==='fulfilled'?pageResult.value:null,historyStart,historyEnd,sourceMode);if(!isCurrentRefresh(request,refreshRequest)){disposeChartInteractions(card);return;}disposeChartInteractions(mount);mount.replaceChildren(card);}
  }
  if(currentPage.name==='predictions'){
    const [roundResult,replayResult,legacyResult,historyResult]=pageResult.status==='fulfilled'?pageResult.value:[];
    renderRoundSlots(roundResult?.status==='fulfilled'?roundResult.value:null,tradeDate,roundSlotsFiltersFromControls());
    renderBatchEReplay(replayResult?.status==='fulfilled'?replayResult.value:null);
    if(legacyResult){if(legacyResult.status==='fulfilled')showPredictions(legacyResult.value,tradeDate);else clearPredictionCoverage('Legacy archive unavailable');}
    if(historyResult){if(historyResult.status==='fulfilled')renderPredictionHistory(historyResult.value);else clearPredictionHistory('Legacy archive unavailable');}
  }
  if(currentPage.name==='analysis'){
    if(reviewDeployment){
      if(pageResult.status==='fulfilled'){metricsMode='cumulative';renderLocalMetrics({dashboard:pageResult.value.dashboard});const stamp=pageResult.value.source_updated_at;document.querySelector('#updated').textContent=stamp?text(stamp,true):'—';document.querySelector('#database').textContent='Supabase';document.querySelector('#overall').textContent='Local-First review data';}
      else document.querySelector('#local-metrics-results').textContent='Review metrics are unavailable.';
    }else{
    const [roundResult,localResult,legacyResult]=pageResult.status==='fulfilled'?pageResult.value:[];
    if(!roundMetricsInvalid&&document.querySelector('#round-metrics-diagnostics').open)renderRoundMetrics(roundResult?.status==='fulfilled'?roundResult.value:null);
    if(localResult?.status==='fulfilled')renderLocalMetrics(localResult.value);
    else if(!localMetricsInvalid)document.querySelector('#local-metrics-results').textContent='Local prediction metrics are unavailable.';
    if(legacyResult)renderCurrentMetricsResult(request,legacyResult);
    }
  }
  if(currentPage.name==='candidates'){
    if(pageResult.status==='fulfilled'){
      const filters={
        round:document.querySelector('#review-history-round').value,
        symbol:document.querySelector('#review-history-symbol').value,
        task:document.querySelector('#review-history-task').value,
        selection:document.querySelector('#review-history-selection').value,
        mode:document.querySelector('#review-history-mode').value,
        actual:document.querySelector('#review-history-actual').value,
      };
      renderCandidateHistory(document.querySelector('#review-history-results'),document.querySelector('#review-history-summary'),pageResult.value,filters);
      const count=pageResult.value.history?.length||0;document.querySelector('#review-history-status').textContent=`${count} selection revisions · read-only · ${pageResult.value.source_updated_at?`latest source record ${text(pageResult.value.source_updated_at,true)}`:'source update time unavailable'}`;
      document.querySelector('#updated').textContent=pageResult.value.source_updated_at?text(pageResult.value.source_updated_at,true):'—';document.querySelector('#database').textContent=reviewDeployment?'Supabase':'Local';document.querySelector('#overall').textContent='Local-First review data';
    }else{document.querySelector('#review-history-results').textContent='Candidate history is unavailable.';document.querySelector('#review-history-summary').replaceChildren();document.querySelector('#review-history-status').textContent='Data unavailable';}
  }
  let pageStatus=pageResult.status==='fulfilled'?'OK':'unavailable';
  if(currentPage.name==='analysis'&&pageResult.status==='fulfilled')pageStatus=reviewDeployment?'OK':pageResult.value[1]?.status==='fulfilled'?'OK':'unavailable';
  if(currentPage.name==='predictions'&&pageResult.status==='fulfilled')pageStatus=pageResult.value[0]?.status==='fulfilled'?(pageResult.value[0].value.status||'unavailable'):'unavailable';
  if(['overview','stock'].includes(currentPage.name)&&pageResult.status==='fulfilled'){
    const selector=currentPage.name==='overview'?'.summary-content':'#stock-card .chart',states=[...document.querySelectorAll(selector)].map(node=>node.dataset.apiStatus);
    pageStatus=states.length&&states.every(state=>state==='ok')?'OK':states.some(state=>state==='ok')?'partial':states.length&&states.every(state=>state==='empty')?'no price data':'unavailable';
  }
  const available=pageStatus==='OK'||pageStatus==='ok'||pageStatus==='available';
  document.querySelector('#page-api-status').textContent=`Data: ${available?'Available':pageStatus==='partial'?'Partial':pageStatus==='no price data'?'No price data':'Unavailable'}`;
}
function refresh(){return refreshCoordinator.run(performRefresh);}
let metricsResizeFrame=null;
window.addEventListener('resize',()=>{
  if(currentPage.name!=='analysis')return;
  if(metricsResizeFrame!==null)cancelAnimationFrame(metricsResizeFrame);
  metricsResizeFrame=requestAnimationFrame(()=>{
    metricsResizeFrame=null;
    if(currentPage.name==='analysis')redrawMetrics();
  });
});

const stockSelect=document.querySelector('#stock-symbol');
const dateInput=document.querySelector('#trade-date');
dateInput.value=todayThai();
dateInput.max=todayThai();
const historyTo=document.querySelector('#history-to'),historyFrom=document.querySelector('#history-from');
historyTo.value=todayThai();historyTo.max=todayThai();
const historyStartDate=new Date(`${todayThai()}T00:00:00Z`);historyStartDate.setUTCDate(historyStartDate.getUTCDate()-30);
historyFrom.value=historyStartDate.toISOString().slice(0,10);historyFrom.max=todayThai();
document.querySelector('#interval').addEventListener('change',()=>{applyRoute();refresh();});
document.querySelector('#market-data-source').addEventListener('change',refresh);
document.querySelector('#prediction-source').addEventListener('change',refresh);
document.querySelector('#refresh-button').addEventListener('click',()=>symbols.length?refresh():initializeCatalog());
document.querySelector('#prediction-clear').addEventListener('click',()=>{
  for(const id of ['round-slot-symbol','round-slot-task','round-slot-round','prediction-source','prediction-symbol-filter','prediction-task-filter','prediction-horizon-filter','prediction-state-filter'])document.querySelector(`#${id}`).value='';
  for(const id of ['history-issued-from','history-issued-to','history-model','history-kind','history-status'])document.querySelector(`#${id}`).value='';
  document.querySelector('#history-sort').value='desc';
  document.querySelectorAll('.prediction-filter-panel').forEach(panel=>panel.open=false);
  historyPage=1;
  if(predictionData)showPredictions(predictionData,predictionDate);
  refresh();
});
document.querySelectorAll('.legacy-archive').forEach(archive=>archive.addEventListener('toggle',()=>{if(archive.open)refresh();}));
for(const id of ['prediction-symbol-filter','prediction-task-filter','prediction-horizon-filter','prediction-state-filter'])document.querySelector(`#${id}`).addEventListener('change',()=>{historyPage=1;if(predictionData)showPredictions(predictionData,predictionDate);refresh();});
document.querySelector('#history-apply').addEventListener('click',()=>{historyPage=1;refresh();});
document.querySelector('#history-previous').addEventListener('click',()=>{historyPage=Math.max(1,historyPage-1);refresh();});
document.querySelector('#history-next').addEventListener('click',()=>{historyPage++;refresh();});
document.querySelector('#history-sort').addEventListener('change',()=>{historyPage=1;refresh();});
document.querySelectorAll('[data-history-view]').forEach(button=>button.addEventListener('click',()=>{
  predictionHistoryView=button.dataset.historyView;
  document.querySelectorAll('[data-history-view]').forEach(option=>option.setAttribute('aria-pressed',String(option===button)));
  if(predictionHistoryData)renderPredictionHistory(predictionHistoryData);
}));
dateInput.addEventListener('change',refresh);
historyFrom.addEventListener('change',refresh);historyTo.addEventListener('change',refresh);
stockSelect.addEventListener('change',()=>{location.hash=`#/stock/${stockSelect.value}`;});
window.addEventListener('hashchange',()=>{applyRoute();refresh();});
document.querySelector('#theme-toggle').addEventListener('click',()=>{
  applyTheme(document.documentElement.dataset.theme==='dark'?'light':'dark');
});
for(const id of ['round-slot-symbol','round-slot-task','round-slot-round'])document.querySelector(`#${id}`).addEventListener('change',()=>refresh());
const roundMetricsWindow=document.querySelector('#round-metrics-window');
document.querySelector('#round-metrics-from').max=todayThai();document.querySelector('#round-metrics-to').max=todayThai();
document.querySelector('#round-metrics-from').disabled=true;document.querySelector('#round-metrics-to').disabled=true;
roundMetricsWindow.addEventListener('change',()=>{document.querySelector('#round-metrics-from').disabled=roundMetricsWindow.value!=='custom';document.querySelector('#round-metrics-to').disabled=roundMetricsWindow.value!=='custom';document.querySelector('#round-metrics-range-error').textContent='';refresh();});
for(const id of ['round-metrics-from','round-metrics-to','round-metrics-symbol','round-metrics-task','round-metrics-round'])document.querySelector(`#${id}`).addEventListener('change',()=>refresh());
const localMetricsFrom=document.querySelector('#local-metrics-from'),localMetricsTo=document.querySelector('#local-metrics-to'),metricsDate=document.querySelector('#metrics-date');
localMetricsFrom.max=todayThai();localMetricsTo.max=todayThai();localMetricsTo.value=todayThai();metricsDate.max=todayThai();metricsDate.value=todayThai();
const localMetricsStart=new Date(`${todayThai()}T00:00:00Z`);localMetricsStart.setUTCDate(localMetricsStart.getUTCDate()-2);localMetricsFrom.value=localMetricsStart.toISOString().slice(0,10);
if(reviewDeployment){
  const reviewStart=new Date(`${todayThai()}T00:00:00Z`);reviewStart.setUTCDate(reviewStart.getUTCDate()-30);localMetricsFrom.value=reviewStart.toISOString().slice(0,10);
}
const candidateFrom=document.querySelector('#review-history-from'),candidateThrough=document.querySelector('#review-history-through');
const candidateStart=new Date(`${todayThai()}T00:00:00Z`);candidateStart.setUTCDate(candidateStart.getUTCDate()-30);
candidateThrough.value=todayThai();candidateThrough.max=todayThai();candidateFrom.value=candidateStart.toISOString().slice(0,10);candidateFrom.max=todayThai();
document.querySelector('#review-history-apply').addEventListener('click',()=>{resetCandidateHistoryPage();refresh();});
document.querySelector('#review-history-reset').addEventListener('click',()=>{
  resetCandidateHistoryPage();
  candidateThrough.value=todayThai();
  const start=new Date(`${todayThai()}T00:00:00Z`);start.setUTCDate(start.getUTCDate()-30);
  candidateFrom.value=start.toISOString().slice(0,10);
  for(const id of ['review-history-round','review-history-symbol','review-history-task','review-history-selection','review-history-mode','review-history-actual'])document.querySelector(`#${id}`).value='';
  refresh();
});
for(const id of ['local-metrics-from','local-metrics-to','metrics-date'])document.querySelector(`#${id}`).addEventListener('change',()=>refresh());
document.querySelector('#metrics-daily').addEventListener('click',()=>setMetricsMode('daily'));
document.querySelector('#metrics-cumulative').addEventListener('click',()=>setMetricsMode('cumulative'));
for(const [id,delta] of [['metrics-prev',-1],['metrics-next',1]])document.querySelector(`#${id}`).addEventListener('click',()=>{const day=new Date(`${metricsDate.value}T00:00:00Z`);day.setUTCDate(day.getUTCDate()+delta);metricsDate.value=day.toISOString().slice(0,10);refresh();});
document.querySelector('#round-metrics-diagnostics').addEventListener('toggle',event=>{if(event.target.open)refresh();});
// After the session closes, opening Metrics collects missing actuals once per day per page load.
const autoCollectedDays=new Set();
function sessionClosed(day){const now=new Date(),ict=new Date(now.getTime()+7*3600000),hhmm=ict.getUTCHours()*100+ict.getUTCMinutes();return day<todayThai()||(day===todayThai()&&hhmm>=1645);}
function maybeAutoCollectActuals(){
  if(reviewDeployment||currentPage.name!=='analysis')return;
  const days=[...new Set((metricsDashboard?.slots||[]).filter(row=>row.status!=='unselected'&&(row.actual==null||row.actual_finality==='provisional')).map(row=>row.trade_date))].filter(day=>sessionClosed(day)&&!autoCollectedDays.has(day));
  if(!days.length)return;days.forEach(day=>autoCollectedDays.add(day));collectActuals(days,true);
}
async function collectActuals(days,auto=false){
  const button=document.querySelector('#metrics-collect'),status=document.querySelector('#metrics-action-status');
  if(!days.length)return;
  button.disabled=true;if(auto)status.textContent='Market closed · collecting actuals automatically…';
  const reports=[];
  try{
    for(let i=0;i<days.length;i++){
      status.textContent=`Collecting market actuals · ${thaiDate(days[i])} · ${i+1}/${days.length}…`;
      const response=await fetch('/api/workbench/evaluations/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:days[i],round:'both',refresh_bars:false})});
      const result=await response.json();if(!response.ok)throw Error(result.error||'Actual collection failed');
      reports.push(`${days[i]}: SET actuals ${result.actual_catch_up?.status||'checked'}`);
    }
    status.textContent=reports.join(' · ');await refresh();
  }catch(error){status.textContent=`${error.message}. Saved results remain available; retry collection when the source is available.`;}
  finally{button.disabled=false;}
}
if(!reviewDeployment)document.querySelector('#metrics-collect').addEventListener('click',()=>collectActuals([...new Set((metricsDashboard?.slots||[]).filter(row=>row.status!=='unselected'&&(row.actual==null||row.actual_finality==='provisional')).map(row=>row.trade_date))]));
document.querySelector('#metrics-export').addEventListener('click',async()=>{
  const button=document.querySelector('#metrics-export'),status=document.querySelector('#metrics-action-status');
  const through=metricsMode==='daily'?metricsDate.value:localMetricsTo.value;
  const from=localMetricsFrom.value;
  if(!validTradeDate(through)||through>todayThai()||(reviewDeployment&&(!validTradeDate(from)||from>through||(Date.parse(`${through}T00:00:00Z`)-Date.parse(`${from}T00:00:00Z`))/86400000>366))){status.textContent='Choose a valid metrics date range before exporting.';return;}
  button.disabled=true;status.textContent='Preparing workbook with all selected candidates…';
  try{
    const query=reviewDeployment?new URLSearchParams({from,through,format:'xlsx'}):new URLSearchParams({through});
    const endpoint=reviewDeployment?'/api/review':'/api/workbench/metrics-export.xlsx';
    const response=await fetch(`${endpoint}?${query}`);
    if(!response.ok){let message='XLSX export failed';try{message=(await response.json()).error||message;}catch{}throw Error(message);}
    const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download=`cn340-metrics-${reviewDeployment?'from-'+from+'-':''}through-${through}.xlsx`;link.click();URL.revokeObjectURL(url);
    status.textContent=`Workbook exported through ${thaiDate(through)} · includes replay and incomplete-evidence candidates.`;
  }catch(error){status.textContent=`${error.message}. Retry after the backend is available.`;}
  finally{button.disabled=false;}
});
const metricsWindow=document.querySelector('#metrics-window'),metricsCustomRange=document.querySelector('#metrics-custom-range');
document.querySelector('#metrics-from').max=todayThai();document.querySelector('#metrics-to').max=todayThai();
metricsWindow.addEventListener('change',()=>{
  metricsCustomRange.hidden=metricsWindow.value!=='custom';
  customMetricsRangeReady=metricsWindow.value!=='custom';
  document.querySelector('#metrics-range-error').textContent='';
  invalidateMetricsFilters({load:metricsWindow.value!=='custom'});
});
for(const id of ['metrics-from','metrics-to'])document.querySelector(`#${id}`).addEventListener('change',()=>{customMetricsRangeReady=false;invalidateMetricsFilters({load:false});});
document.querySelector('#metrics-apply-range').addEventListener('click',()=>{
  const from=document.querySelector('#metrics-from').value,to=document.querySelector('#metrics-to').value,error=document.querySelector('#metrics-range-error');
  applyMetricsDateRange(from,to,error);
});
for(const id of ['metrics-symbol','metrics-horizon','metrics-include-fallback','metrics-include-degraded','metrics-scope','metrics-model','metrics-source'])document.querySelector(`#${id}`).addEventListener('change',()=>invalidateMetricsFilters());
document.querySelector('#round-metrics-round').addEventListener('change',()=>invalidateMetricsFilters());
document.querySelectorAll('[data-metrics-task]').forEach(tab=>{
  tab.addEventListener('click',()=>selectMetricsTask(tab));
  tab.addEventListener('keydown',event=>handleMetricsTaskKeydown(event,tab));
});
document.querySelector('#metrics-results').addEventListener('click',event=>{
  const button=event.target.closest('[data-metrics-page]');if(!button||button.disabled)return;
  metricsPage=Number(button.dataset.metricsPage);refreshRequest++;refresh();
});
let savedTheme='dark';
try{savedTheme=localStorage.getItem('dashboard-theme')||'dark';}catch(_){}
applyTheme(savedTheme,false);
if(!location.hash)history.replaceState(null,'','#/overview');
async function initializeCatalog(){
  if(catalogLoading)return;catalogLoading=true;
  try{
    if(reviewDeployment){
      symbols=[...reviewSymbols];stockSelect.replaceChildren(...symbols.map(symbol=>new Option(symbol,symbol)));
      document.querySelector('#symbol-count').textContent=`${symbols.length} Local-First symbols`;
      document.querySelector('#research-coverage').textContent='Market bars are shown only when the selected Local data has been synced.';
      document.querySelector('#market-label').textContent='Local-First market data';document.querySelector('#market-session').textContent='Read-only · Supabase';
      document.querySelector('#overall').textContent='Local-First review data';document.querySelector('#database').textContent='Supabase';
      applyRoute();await refresh();return;
    }
    const catalog=await loadCapabilities();
    symbols=(catalog.symbols||[]).filter(item=>item.quote_configured).map(item=>item.symbol);
    predictionSymbols=catalog.prediction_targets||[];researchPeerSymbols=catalog.research_peer_symbols||[];
    tasks=catalog.prediction_tasks||[];horizons=catalog.prediction_horizons||[];
    stockSelect.replaceChildren(...symbols.map(symbol=>new Option(symbol,symbol)));
    document.querySelector('#prediction-symbol-filter').replaceChildren(new Option('All symbols',''),...predictionSymbols.map(symbol=>new Option(symbol,symbol)));
    document.querySelector('#symbol-count').textContent=`${symbols.length} live symbols`;
    const overlaps=researchPeerSymbols.filter(symbol=>symbols.includes(symbol));
    document.querySelector('#research-coverage').textContent=`Task 3 research: ${researchPeerSymbols.length} peers (${researchPeerSymbols.length-overlaps.length} research-only; ${overlaps.join(', ')||'none'} also monitored live). Peer symbols are not prediction targets.`;
    if(!symbols.length)throw Error('No live symbols are configured');
    applyRoute();await refresh();
  }catch(_){
    document.querySelector('#symbol-count').textContent='Symbol catalog unavailable';
    document.querySelector('#research-coverage').textContent='Symbol coverage could not be loaded.';
    document.querySelector('#overall').textContent='Dashboard configuration unavailable';
    document.querySelector('#page-api-status').textContent='Could not load symbol and prediction coverage';
    document.querySelector('#cards').replaceChildren();
    document.querySelector('#predictions').replaceChildren();document.querySelector('#slot-state').textContent='Schedule status unavailable because dashboard configuration could not be loaded.';document.querySelector('#prediction-state').textContent='Prediction coverage unavailable.';
    const historyMessage=document.createElement('p');historyMessage.className='empty-state';historyMessage.textContent='Prediction records could not be loaded because dashboard configuration is unavailable.';document.querySelector('#prediction-history-table').replaceChildren(historyMessage);document.querySelector('#history-state').textContent='Unavailable · dashboard configuration could not be loaded';
    document.querySelector('#metrics-status-badge').className='status-pill status-neutral';document.querySelector('#metrics-status-badge').textContent='Unavailable';document.querySelector('#metrics-status').textContent='Evaluation metrics could not be checked because dashboard configuration is unavailable.';document.querySelector('#metrics-results').textContent='No verified evaluation data could be loaded.';
    document.querySelector('#market-label').textContent='Market status unavailable';document.querySelector('#market-session').textContent='Exchange session unknown';document.querySelector('#market-dot').classList.add('unknown');
  }finally{catalogLoading=false;}
}
applyRoute();
if(!reviewDeployment)refreshLocalWorkbenchStatus();
initializeCatalog();

const wbDate=document.querySelector('#wb-date');
if(wbDate&&!reviewDeployment){
  wbDate.value=dateInput.value||todayThai();
  const wbMessage=document.querySelector('#wb-message'),wbRuns=document.querySelector('#wb-runs');
  const wbDataJobs=document.querySelector('#wb-data-jobs'),wbReadiness=document.querySelector('#wb-readiness-results'),wbHealth=document.querySelector('#wb-health');
  const wbOneClickJobs=document.querySelector('#wb-one-click-jobs'),wbDeliveryRows=document.querySelector('#wb-delivery-rows'),wbOneClickButton=document.querySelector('#wb-one-click');
  const wbActivity=document.querySelector('#wb-activity'),wbActivityTitle=document.querySelector('#wb-activity-title'),wbActivityDetail=document.querySelector('#wb-activity-detail'),wbActivityPercent=document.querySelector('#wb-activity-percent'),wbActivityBar=document.querySelector('#wb-activity-bar'),wbActivitySteps=document.querySelector('#wb-activity-steps'),wbActivityLog=document.querySelector('#wb-activity-log'),wbActivityLogCount=document.querySelector('#wb-activity-log-count');
  const wbEvaluationMessage=document.querySelector('#wb-evaluation-message'),wbEvaluationRows=document.querySelector('#wb-evaluation-rows'),wbEvaluationMetrics=document.querySelector('#wb-evaluation-metrics'),wbCandidates=document.querySelector('#wb-candidates');
  const workbenchSelection=()=>({date:wbDate.value,round:document.querySelector('#wb-round').value,mode:document.querySelector('#wb-mode').value,input_policy:document.querySelector('#wb-input-policy').value,tasks:['task2','task3'],symbols:['ADVANC','KBANK']});
  const localPredictionSelection=()=>{const chosen=document.querySelector('#wb-mode').value,mode=chosen==='AUTO'?(wbDate.value<todayThai()?'HISTORICAL_REPLAY':'PREVIEW'):chosen==='HISTORICAL_REPLAY'?'HISTORICAL_REPLAY':'PREVIEW';return {...workbenchSelection(),mode};};
  let checkedInputs=null;
  function clearInputCheck(){checkedInputs=null;wbReadiness.replaceChildren();}
  document.querySelectorAll('#wb-date,#wb-round,#wb-mode,#wb-input-policy').forEach(control=>control.addEventListener('change',clearInputCheck));
  document.querySelector('#wb-mode').addEventListener('change',()=>checkInputs());
  document.querySelector('#wb-input-policy').addEventListener('change',()=>checkInputs());
  document.querySelector('#wb-input-policy').addEventListener('change',event=>{document.querySelector('#wb-data-mode-note').textContent=event.target.value==='LATEST_AVAILABLE'?'Predict now runs locally with later available inputs; the result is retrospective and never Canonical LIVE.':"Predict now runs locally using available inputs, capped by each model's information boundary.";});
  let activityFetchJobs=[],activityRuns=[],activityOneClickJobs=[],currentPreview=null;const activityLogs=new Map();
  function addActivityLog(id,message){
    if(!message)return;let entries=activityLogs.get(id);if(!entries){entries=[];activityLogs.set(id,entries);}
    if(entries.some(entry=>entry.message===message))return;entries.push({at:new Date().toISOString(),message});if(entries.length>36)entries.splice(0,entries.length-36);
  }
  function renderActivityLog(id){
    const entries=activityLogs.get(id)||[];wbActivityLogCount.textContent=String(entries.length);
    wbActivityLog.replaceChildren(...entries.slice().reverse().map(entry=>{const row=document.createElement('li'),time=document.createElement('time');time.dateTime=entry.at;time.textContent=new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'Asia/Bangkok'}).format(new Date(entry.at));const message=document.createElement('span');message.textContent=entry.message;row.append(time,message);return row;}));
  }
  function renderActivity(job,kind,fetchJob=null,run=null){
    if(!job){wbActivity.hidden=true;return;}
    const terminal=!['QUEUED','RUNNING','CANCELLING'].includes(job.status);wbActivity.hidden=terminal;wbActivity.dataset.active=String(!terminal);wbActivity.dataset.outcome=job.status||'';
    const progress=job.progress||{},steps=[];let percent=0,detail='',headline='';
    const sourceLabel={pi_mt5:'Pi MT5',yahoo:'Yahoo daily'};
    if(kind==='one-click'){
      const stage=job.stage||'QUEUED',selectedSources=job.sources||[],sourceProgress=fetchJob?.progress||progress.fetch_progress||{};
      const sourceStates=selectedSources.map(source=>{const value=sourceProgress[source];return {source,state:typeof value==='string'?value:(value?.status||'QUEUED'),info:value||{}};});
      const finishedSources=sourceStates.filter(item=>['PASS','BLOCKED','FAILED','NOT_SELECTED'].includes(item.state)).length;
      const fetchDone=['COMPLETE','PARTIAL','FAILED','CANCELLED'].includes(fetchJob?.status);
      const targets=Math.max(1,(job.tasks||[]).length*(job.symbols||[]).length*((job.round||'').toLowerCase()==='both'?2:1));
      const attempts=run?.attempts||[];const completedAttempts=attempts.length;
      const localExecution=job.mode!=='LIVE'||['LOCAL_PREVIEW','HISTORICAL_REPLAY'].includes(progress.execution_mode);
      const live=job.mode==='LIVE'&&!localExecution,liveSlots=progress.slots||[],liveFinished=liveSlots.filter(item=>item.execution_status&&item.execution_status!=='RUNNING').length;
      if(stage==='FETCH'||stage==='QUEUED')percent=fetchDone?25:25*finishedSources/Math.max(1,selectedSources.length);
      else if(stage==='READINESS'||stage==='LIVE_ELIGIBILITY')percent=25;
      else if(stage==='PREDICTION')percent=35+50*Math.min(1,completedAttempts/targets);
      else if(stage==='LOCAL_READBACK')percent=85;
      else if(stage==='WAITING_FOR_RECEIPT_REFRESH')percent=20;
      else if(stage==='RECEIPT_REFRESH')percent=25;
      else if(stage==='WAITING_FOR_INFERENCE_WINDOW')percent=40;
      else if(stage==='READINESS_PREDICTION')percent=45+45*Math.min(1,liveFinished/targets);
      if(terminal)percent=100;
      const phaseIndex=localExecution?({QUEUED:0,FETCH:0,PREDICTION:1,LOCAL_READBACK:2,LOCAL_COMPLETE:2,LOCAL_PARTIAL:2,FAILED:2,BLOCKED:2,CANCELLED:2}[stage]??0):
        ({QUEUED:0,FETCH:0,LIVE_ELIGIBILITY:1,WAITING_FOR_RECEIPT_REFRESH:1,RECEIPT_REFRESH:1,WAITING_FOR_INFERENCE_WINDOW:1,READINESS_PREDICTION:2,LIVE_COMPLETE:3,LIVE_PARTIAL:3,AWAITING_APPROVAL:3,BLOCKED:3,FAILED:3,CANCELLED:3}[stage]??0);
      const stepState=(index)=>{
        if(terminal&&['LOCAL_COMPLETE','LOCAL_PARTIAL','LIVE_COMPLETE'].includes(job.status))return 'complete';
        if(index<phaseIndex)return 'complete';if(index>phaseIndex)return 'pending';return terminal?'error':'active';
      };
      const stepLabels=localExecution?['Fetch & validate','Predict selected slots · input diagnostics per slot','Save & read back']:
        ['Fetch & validate','Canonical LIVE eligibility','Predict & record LIVE slots','Save & read back'];
      steps.push(...stepLabels.map((label,index)=>({label,state:stepState(index)})));
      const activeSource=sourceStates.find(item=>['RUNNING','QUEUED'].includes(item.state));
      headline=terminal?`One-click ${job.status==='LOCAL_COMPLETE'||job.status==='LIVE_COMPLETE'?'finished':job.status==='LOCAL_PARTIAL'||job.status==='LIVE_PARTIAL'?'finished with partial results':job.status==='AWAITING_APPROVAL'?'awaiting separate Hosted-write approval':'stopped · '+job.status}`:stage==='FETCH'?`Fetching ${activeSource?sourceLabel[activeSource.source]||activeSource.source:'selected sources'}`:stage==='LIVE_ELIGIBILITY'?'Checking Canonical LIVE eligibility':stage==='WAITING_FOR_RECEIPT_REFRESH'?'Waiting for the final receipt-window refresh':stage==='RECEIPT_REFRESH'?'Refreshing inputs before receipt cutoff':stage==='READINESS'?'Checking persisted input readiness':stage==='WAITING_FOR_INFERENCE_WINDOW'?'Waiting for the inference window':stage==='PREDICTION'?'Running selected predictions with per-slot diagnostics':stage==='READINESS_PREDICTION'?'Checking LIVE inputs and predicting':'Saving results and verifying readback';
      detail=terminal?`${job.trade_date} · ${job.round} · execution ${progress.execution_mode||job.mode} · canonical ${progress.canonical_submission_eligibility||'not eligible'} · inference ${progress.inference_pass??0}/${progress.attempted??targets} PASS · ${live?`delivery ${progress.delivery_status||'pending'} · verified-live ${progress.verified_live_eligible?'eligible':'not eligible'}`:'Hosted write not sent'}`:stage==='PREDICTION'?`${completedAttempts}/${targets} prediction slots returned · loading persisted Local inputs and running inference`:stage==='READINESS_PREDICTION'?`${liveFinished}/${targets} LIVE slots finished · ${progress.receipt_cutoff_at?`receipt cutoff ${workbenchTime(progress.receipt_cutoff_at)}`:''}`:stage.startsWith('WAITING_')?`${progress.remaining_seconds??'—'} seconds · until ${progress.waiting_until?workbenchTime(progress.waiting_until):'scheduled window'}`:(activeSource?.info?.readback_rows!=null?`${activeSource.info.readback_rows} rows persisted and read back`:`${job.trade_date} · ${job.round}`);
      addActivityLog(job.job_id,`Request ${job.status} · ${job.trade_date} · ${job.round}`);
      if(stage)addActivityLog(job.job_id,`Current step: ${stage.replaceAll('_',' ').toLowerCase()}`);
      for(const item of sourceStates){const rows=item.info.readback_rows??item.info.rows;addActivityLog(job.job_id,`${sourceLabel[item.source]||item.source}: ${item.state}${rows!=null?` · ${rows} rows validated${item.info.readback_rows!=null?` / ${item.info.readback_rows} read back`:''}`:''}${item.info.rejected!=null?` · ${item.info.rejected} rejected`:''}${item.info.reason?` · ${item.info.reason}`:''}`);}
      const readiness=progress.readiness;if(readiness?.counts)addActivityLog(job.job_id,`Readiness · GOOD ${readiness.counts.GOOD||0} · DEGRADED ${readiness.counts.DEGRADED||0} · BLOCKED ${readiness.counts.BLOCKED||0}`);else if(readiness?.preflight==='DEFERRED_TO_SLOT_EXECUTION')addActivityLog(job.job_id,'Separate readiness preflight skipped; input quality is recorded per prediction slot.');
      for(const attempt of attempts){const slot=attempt.slot||{},result=attempt.result||{},inputRead=result.local_input_read;addActivityLog(job.job_id,`${slot.task||result.task||'Prediction'} ${slot.symbol||result.symbol||''}: ${attempt.status}${result.readiness?` · ${result.readiness}`:''}${result.input_quality?` · input ${result.input_quality}`:''}${result.fallback_used==null?'':` · fallback ${result.fallback_used?'used':'not used'}`}${inputRead?` · Local M1 read ${inputRead.mt5_history_read_seconds}s / ${inputRead.m1_rows} bars`:''}${result.run_timing_status?` · ${result.run_timing_status}/${result.temporal_classification||'—'}`:''}${result.reason?` · ${result.reason}`:''}`);}
      for(const slot of liveSlots)addActivityLog(job.job_id,`${slot.task||'Prediction'} ${slot.symbol||''}: ${slot.execution_status||slot.status||'RUNNING'} · ${slot.input_quality||slot.input_state||'readiness pending'} · Hosted ${slot.hosted_delivery||'pending'}${slot.reason?` · ${slot.reason}`:''}`);
      if(terminal)addActivityLog(job.job_id,live?`LIVE result readback · ${progress.delivered||0}/${progress.attempted||0} delivered · awaiting approval ${progress.awaiting_approval||0} · verified-live ${progress.verified_live_eligible?'eligible':'not eligible'}`:`Local result readback · ${progress.delivery_rows||0} outbox rows · Hosted write NOT SENT`);
    }else if(kind==='fetch'){
      const selected=job.sources||[],stateBySource=job.progress||{};const states=selected.map(source=>({source,value:stateBySource[source],state:typeof stateBySource[source]==='string'?stateBySource[source]:(stateBySource[source]?.status||'QUEUED')}));
      const complete=states.filter(item=>['PASS','BLOCKED','FAILED','NOT_SELECTED'].includes(item.state)).length;percent=terminal?100:100*complete/Math.max(1,states.length);
      const current=states.find(item=>['RUNNING','QUEUED'].includes(item.state));headline=terminal?`Fetch ${job.status==='COMPLETE'?'finished':'stopped · '+job.status}`:`Fetching ${current?sourceLabel[current.source]||current.source:'selected sources'}`;
      const currentInfo=current?.value||{};detail=currentInfo.readback_rows!=null?`${currentInfo.readback_rows} rows read back`:`${complete}/${states.length} sources finished`;
      steps.push(...['Fetch selected sources','Validate & persist','Readback complete'].map((label,index)=>({label,state:job.status==='COMPLETE'?'complete':job.status==='PARTIAL'?index===0?'complete':index===1?'error':'pending':terminal?index===0?'error':'pending':index===0?'active':'pending'})));
      headline=terminal?`Fetch ${job.status==='COMPLETE'?'finished':job.status==='PARTIAL'?'finished with source errors':'stopped · '+job.status}`:headline;
      addActivityLog(job.job_id,`Fetch ${job.status} · ${job.trade_date} · ${job.round}`);
      for(const item of states){const info=typeof item.value==='object'?item.value:{};addActivityLog(job.job_id,`${sourceLabel[item.source]||item.source}: ${item.state}${info.readback_rows!=null?` · ${info.readback_rows} rows read back`:''}${info.reason?` · ${info.reason}`:''}`);}
      if(job.error)addActivityLog(job.job_id,job.error);
    }else{
      const tasks=job.tasks||[],symbols=job.symbols||[],targets=Math.max(1,tasks.length*symbols.length*((job.round||'').toLowerCase()==='both'?2:1)),attempts=job.attempts||[];
      percent=terminal?100:Math.min(95,5+90*attempts.length/targets);headline=terminal?`Prediction ${job.status==='COMPLETE'?'finished':'stopped · '+job.status}`:`Predicting · ${attempts.length}/${targets} slots`;
      detail=`${job.trade_date} · ${job.round}`;steps.push(...['Prepare inputs','Run predictions','Persist results','Read back results'].map((label,index)=>({label,state:terminal?'complete':index===1?'active':index===0?'complete':'pending'})));
      addActivityLog(job.run_id,`Prediction ${job.status} · ${job.trade_date} · ${job.round}`);
      for(const attempt of attempts){const slot=attempt.slot||{},result=attempt.result||{};addActivityLog(job.run_id,`${slot.task||result.task||'Prediction'} ${slot.symbol||result.symbol||''}: ${attempt.status}${result.readiness?` · ${result.readiness}`:''}${result.reason?` · ${result.reason}`:''}`);}
      renderActivityLog(job.run_id);wbActivityTitle.textContent=headline;wbActivityDetail.textContent=detail;wbActivityPercent.textContent=`${Math.round(percent)}%`;wbActivityBar.setAttribute('aria-valuenow',String(Math.round(percent)));wbActivityBar.setAttribute('aria-valuetext',`${Math.round(percent)}% · ${headline} · ${detail}`);wbActivityBar.firstElementChild.style.width=`${percent}%`;wbActivitySteps.replaceChildren(...steps.map(step=>{const li=document.createElement('li');li.dataset.state=step.state;li.textContent=`${step.state==='complete'?'✓':step.state==='active'?'●':'○'} ${step.label}`;return li;}));return;
    }
    renderActivityLog(job.job_id);wbActivityTitle.textContent=headline;wbActivityDetail.textContent=detail;wbActivityPercent.textContent=`${Math.round(percent)}%`;wbActivityBar.setAttribute('aria-valuenow',String(Math.round(percent)));wbActivityBar.setAttribute('aria-valuetext',`${Math.round(percent)}% · ${headline} · ${detail}`);wbActivityBar.firstElementChild.style.width=`${percent}%`;
    wbActivitySteps.replaceChildren(...steps.map(step=>{const li=document.createElement('li');li.dataset.state=step.state;li.textContent=`${step.state==='complete'?'✓':step.state==='active'?'●':'○'} ${step.label}`;return li;}));
  }
  function refreshActivityPanel(){
    const active=status=>['QUEUED','RUNNING','CANCELLING'].includes(status);
    const oneClick=activityOneClickJobs.find(job=>active(job.status));
    if(oneClick)return renderActivity(oneClick,'one-click',activityFetchJobs.find(job=>job.job_id===oneClick.fetch_job_id),activityRuns.find(run=>run.run_id===oneClick.run_id));
    const fetch=activityFetchJobs.find(job=>active(job.status));if(fetch)return renderActivity(fetch,'fetch');
    const run=activityRuns.find(item=>active(item.status));if(run)return renderActivity(run,'run');
    const candidates=[...activityOneClickJobs.map(job=>({job,kind:'one-click'})),...activityFetchJobs.map(job=>({job,kind:'fetch'})),...activityRuns.map(job=>({job,kind:'run'}))].sort((a,b)=>String(b.job.created_at||'').localeCompare(String(a.job.created_at||'')));
    if(!candidates.length)return renderActivity(null);
    const latest=candidates[0];return renderActivity(latest.job,latest.kind,latest.kind==='one-click'?activityFetchJobs.find(job=>job.job_id===latest.job.fetch_job_id):null,latest.kind==='one-click'?activityRuns.find(item=>item.run_id===latest.job.run_id):null);
  }
  const overview=document.querySelector('#prediction-overview');let overviewRuns=[],marketPrices={};
  function renderPredictionOverview(){
    if(!overview)return;
    overview.replaceChildren(...['ADVANC','KBANK'].map(symbol=>{
      const card=document.createElement('article');card.className='prediction-overview-item';
      const name=document.createElement('h3');name.textContent=symbol;card.append(name);
      const quote=marketPrices[symbol],label=document.createElement('p');label.className='prediction-overview-label';label.textContent=quote?.daily?'Latest available daily close':'Latest market price · today';card.append(label);
      const price=document.createElement('strong');price.className='prediction-overview-price';price.textContent=quote?.value!=null?`${num(quote.value)} THB`:'Unavailable';card.append(price);
      const time=document.createElement('p');time.className='prediction-overview-meta';time.textContent=quote?.daily?`Trade date ${quote.day} · ${quote.source||'Daily feed'}`:quote?.time?`Observed ${workbenchTime(quote.time)} · ${quote.source||'Market feed'}`:'No market price available';card.append(time);
      const latest=overviewRuns[0],attempts=(latest?.attempts||[]).filter(item=>item.slot?.symbol===symbol),prediction=attempts.filter(item=>item.slot?.task==='task3').at(-1),direction=attempts.filter(item=>item.slot?.task==='task2').at(-1);
      const result=document.createElement('p');result.className='prediction-overview-result';
      const predicted=prediction?.result?.output?.predicted_close,trend=direction?.result?.output?.label;
      const quality=prediction?.result?.readiness||prediction?.result?.input_quality||'Unknown';
      result.textContent=predicted!=null?`Predicted close: ${Number(predicted).toFixed(2)} THB · ${prediction.slot.round} · ${quality==='DEGRADED'?'Check inputs':quality}`:'No predicted close in latest run';card.append(result);
      const context=document.createElement('p');context.className='prediction-overview-meta';context.textContent=latest?`${latest.mode==='HISTORICAL_REPLAY'?'Historical replay':'Preview'} · trade date ${latest.trade_date} · submitted ${workbenchTime(latest.created_at)}`:`No run for trade date ${wbDate.value}`;card.append(context);
      if(trend){const trendNode=document.createElement('span');trendNode.className=`prediction-overview-direction ${trend==='Up'?'is-up':trend==='Not Up'?'is-down':''}`;trendNode.textContent=`Task 2: ${trend} · ${direction.slot.round}`;card.append(trendNode);}
      return card;
    }));
  }
  async function loadWorkbenchPrices(){
    if(!overview)return;
    const symbols=['ADVANC','KBANK'],today=todayThai(),startDate=new Date(`${today}T00:00:00Z`);startDate.setUTCDate(startDate.getUTCDate()-30);const start=startDate.toISOString().slice(0,10);
    const results=await Promise.allSettled(symbols.map(async symbol=>{let row;try{row=(await getCandles(symbol,'1m',today))?.at(-1);}catch(_){}if(row?.price!=null||row?.close!=null)return {value:row.price??row.close,time:row.timestamp||row.observation_time,source:row.source};try{row=(await getCandles(symbol,'1d',today,start,today))?.at(-1);}catch(_){}return row?.close!=null?{value:row.close,day:row.trade_date,source:row.source,daily:true}:null;}));
    marketPrices=Object.fromEntries(results.map((result,index)=>[symbols[index],result.status==='fulfilled'?result.value:null]));renderPredictionOverview();
  }
  async function refreshDataJobs(){
    const data=await fetchJson(`/api/workbench/data-jobs?date=${encodeURIComponent(wbDate.value)}`);
    activityFetchJobs=data.jobs;refreshActivityPanel();
    const historyOpen=wbDataJobs.querySelector('details')?.open;
    const rows=data.jobs.map(job=>{const container=document.createElement('div');container.className='workbench-job-row';const row=document.createElement('p');row.className='workbench-run-meta';const sources=Object.entries(job.progress||{}).map(([name,value])=>`${name==='pi_mt5'?'Pi MT5':'Yahoo'}: ${typeof value==='string'?value:value.status}${value?.reason?` — ${value.reason}`:''}${value?.readback_rows!=null?` · ${value.readback_rows} rows`:''}`).join(' · ');row.textContent=`Fetch ${job.status} · ${workbenchTime(job.created_at)}${job.recovery_note?` · ${job.recovery_note}`:''}${job.error?` · ${job.error}`:''} · ${sources}`;container.append(row);const actions=document.createElement('div');actions.className='workbench-actions';if(['QUEUED','RUNNING','CANCELLING'].includes(job.status)){const cancel=document.createElement('button');cancel.type='button';cancel.className='button-secondary';cancel.textContent=job.status==='CANCELLING'?'Cancelling…':'Cancel';cancel.disabled=job.status==='CANCELLING';cancel.addEventListener('click',()=>cancelWorkbench('fetch',job.job_id));actions.append(cancel);}if(['FAILED','PARTIAL','INTERRUPTED','CANCELLED'].includes(job.status)){const retry=document.createElement('button');retry.type='button';retry.className='button-secondary';retry.textContent='Retry same fetch';retry.addEventListener('click',()=>retryFetch(job));actions.append(retry);for(const source of job.sources||[]){const value=job.progress?.[source],state=typeof value==='string'?value:value?.status;if(!['PASS','NOT_SELECTED'].includes(state)){const retrySource=document.createElement('button');retrySource.type='button';retrySource.className='button-secondary';retrySource.textContent=`Retry ${source==='pi_mt5'?'Pi MT5':'Yahoo'} only`;retrySource.addEventListener('click',()=>retryFetch(job,[source]));actions.append(retrySource);}}}if(actions.childElementCount)container.append(actions);return container;});
    wbDataJobs.replaceChildren();
    if(rows.length){const latest=document.createElement('p');latest.className='workbench-intro';latest.textContent=['pi_mt5','yahoo'].map(source=>{const job=data.jobs.find(item=>item.progress?.[source]?.status==='PASS');return `${source==='pi_mt5'?'Pi MT5':'Yahoo'} last successful fetch: ${job?workbenchTime(job.finished_at||job.created_at):'not available'}`;}).join(' · ');wbDataJobs.append(latest,rows[0]);}
    if(rows.length>1){const history=document.createElement('details'),summary=document.createElement('summary');history.className='workbench-details';history.open=!!historyOpen;summary.textContent=`Earlier fetches (${rows.length-1})`;history.append(summary,...rows.slice(1));wbDataJobs.append(history);}
  }
  async function refreshOneClick(){
    const data=await fetchJson(`/api/workbench/one-click?date=${encodeURIComponent(wbDate.value)}`);
    activityOneClickJobs=data.jobs;refreshActivityPanel();
    wbOneClickJobs.replaceChildren(...data.jobs.map(job=>{
      const row=document.createElement('div');row.className='workbench-job-row';const text=document.createElement('p');text.className='workbench-run-meta';
      const progress=job.progress||{},ready=progress.readiness?.counts,fetchState=activityFetchJobs.find(item=>item.job_id===job.fetch_job_id);
      const readinessSummary=ready?`Readiness GOOD ${ready.GOOD||0} / DEGRADED ${ready.DEGRADED||0} / BLOCKED ${ready.BLOCKED||0}`:
        progress.readiness?.preflight==='DEFERRED_TO_SLOT_EXECUTION'?'Readiness assessed per slot':'Readiness pending';
      const inputRead=progress.local_input_read;
      const inputReadSummary=inputRead?` · Local M1 read ${inputRead.mt5_history_read_seconds}s (${inputRead.m1_rows} bars · ${(inputRead.mt5_symbols||[]).join(', ')})`:'';
      const timing=progress.timing_by_slot?.map(slot=>`${slot.round} ${slot.task} ${slot.symbol}: ${slot.run_timing_status||'—'}/${slot.temporal_classification||'—'}`).join('; ');
      text.textContent=`One-click ${job.status} · requested ${job.mode} · execution ${progress.execution_mode||'pending'} · canonical ${progress.canonical_submission_eligibility||'not determined'}${progress.canonical_submission_reason?` (${progress.canonical_submission_reason})`:''}${timing?` · timing ${timing}`:''} · ${job.stage} · ${job.trade_date} ${job.round} · ${workbenchTime(job.created_at)} · Fetch ${progress.fetch_status||fetchState?.status||'pending'} · ${readinessSummary}${inputReadSummary} · Inference ${progress.inference_pass??'—'}/${progress.attempted??'—'} · Run ${job.run_id} · delivery ${progress.delivery_status||progress.hosted_delivery||'NOT SENT'} · Verified-Live ${progress.verified_live_eligible?'eligible':'no'}${job.error?` · ${job.error}`:''}`;
      row.append(text);
      if(['QUEUED','RUNNING'].includes(job.status)){const cancel=document.createElement('button');cancel.type='button';cancel.className='button-secondary';cancel.textContent='Cancel after current step';cancel.addEventListener('click',()=>cancelWorkbench('one-click',job.job_id));row.append(cancel);}
      if(['FAILED','LOCAL_PARTIAL','LIVE_PARTIAL','BLOCKED','AWAITING_APPROVAL'].includes(job.status)){const actions=document.createElement('div');actions.className='workbench-actions';const retry=document.createElement('button');retry.type='button';retry.className='button-secondary';retry.textContent=['FAILED','BLOCKED','AWAITING_APPROVAL'].includes(job.status)?'Retry same request':'Rerun as new run';retry.addEventListener('click',()=>submitOneClick({date:job.trade_date,round:job.round,mode:job.mode,tasks:job.tasks,symbols:job.symbols,sources:job.sources},['FAILED','BLOCKED','AWAITING_APPROVAL'].includes(job.status)?job.job_id:null));actions.append(retry);if(job.status==='AWAITING_APPROVAL'){const payload=(progress.slots||[]).find(slot=>slot.canonical_request)?.canonical_request;if(payload){const details=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');details.className='workbench-details';summary.textContent='Review exact canonical request';pre.textContent=JSON.stringify(payload,null,2);details.append(summary,pre);row.append(details);}}row.append(actions);}
      return row;
    }));
    const table=document.createElement('table');table.className='workbench-table';table.setAttribute('aria-label','Local delivery outbox');const head=document.createElement('thead'),header=document.createElement('tr');
    for(const label of ['Slot','Mode','Outbox status','Request key','Attempts','Mock/Hosted readback','Last error']){const th=document.createElement('th');th.scope='col';th.textContent=label;header.append(th);}head.append(header);table.append(head);
    const body=document.createElement('tbody');for(const item of data.deliveries||[]){const tr=document.createElement('tr');const p=item.payload||{};const readback=item.status==='DELIVERED'?`${item.remote_created_at?workbenchTime(item.remote_created_at):'DELIVERED'}`:item.mock_readback_hash===item.payload_sha256?'Local mock · MATCH':'Not read back';for(const value of [`${p.trade_date} · ${p.round} · ${p.task} · ${p.symbol}`,item.source_mode||p.mode||'EXPERIMENTAL',item.status,item.request_key||'—',item.attempt_count||0,readback,item.last_error||'—']){const td=document.createElement('td');td.textContent=String(value);tr.append(td);}body.append(tr);}table.append(body);wbDeliveryRows.replaceChildren();if(body.childElementCount)wbDeliveryRows.append(table);else{const empty=document.createElement('p');empty.className='empty-state';empty.textContent='No local delivery payloads for this date.';wbDeliveryRows.append(empty);}
  }
  async function submitOneClick(payload,jobId=null){
    const pendingKey='cn340-workbench-one-click-pending';let pending=null;try{pending=JSON.parse(sessionStorage.getItem(pendingKey)||'null');}catch(_){}
    const same=pending&&JSON.stringify(pending.payload)===JSON.stringify(payload);
    const requestId=jobId||(same?pending.job_id:crypto.randomUUID());if(wbOneClickButton)wbOneClickButton.disabled=true;
    try{sessionStorage.setItem(pendingKey,JSON.stringify({job_id:requestId,payload}));}catch(_){}
    try{
      const response=await fetch('/api/workbench/one-click',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...payload,job_id:requestId})});const job=await response.json();if(!response.ok)throw Error(job.error||'One-click submission failed');
      wbMessage.textContent=`One-click ${job.status} · ${job.job_id} · local prediction will be attempted${payload.mode==='LIVE'?' · Canonical LIVE eligibility checked separately':''}`;
      for(let i=0;i<360;i++){
        await new Promise(resolve=>setTimeout(resolve,2000));await Promise.all([refreshOneClick(),refreshDataJobs(),refreshWorkbench()]);
        const state=(await fetchJson(`/api/workbench/one-click?date=${encodeURIComponent(payload.date)}`)).jobs.find(item=>item.job_id===job.job_id);
        if(state&&['LOCAL_COMPLETE','LOCAL_PARTIAL','LIVE_COMPLETE','LIVE_PARTIAL','AWAITING_APPROVAL','FAILED','BLOCKED','CANCELLED'].includes(state.status)){wbMessage.textContent=`One-click ${state.status} · execution ${state.progress?.execution_mode||state.mode} · canonical ${state.progress?.canonical_submission_eligibility||'not determined'}${state.progress?.canonical_submission_reason?` · ${state.progress.canonical_submission_reason}`:''} · ${state.job_id} · Fetch ${state.progress?.fetch_status||'—'} · delivery ${state.progress?.delivery_status||state.progress?.hosted_delivery||'NOT SENT'}`;try{sessionStorage.removeItem(pendingKey);}catch(_){}await refreshOneClick();break;}
      }
    }catch(error){wbMessage.textContent=error.message;}
    finally{if(wbOneClickButton)wbOneClickButton.disabled=false;}
  }
  async function refreshWorkbenchHealth(){
    const data=await fetchJson('/api/workbench/health');updateLocalWorkbenchStatus(data);wbHealth.dataset.status=data.backend==='AVAILABLE'&&data.database==='AVAILABLE'?'good':'error';wbHealth.textContent=`Backend ${data.backend} · Local database ${data.database}${data.reason?` · ${data.reason}`:''}${data.worker_active?.length?` · Active: ${data.worker_active.map(item=>`${item.kind} ${item.id}`).join(', ')}`:''}${data.runs_queued||data.fetch_queued?` · Queued: ${data.runs_queued||0} predictions / ${data.fetch_queued||0} fetches`:''}${data.recovery&&(data.recovery.runs||data.recovery.fetch_jobs||data.recovery.cancelled)?` · Recovery: ${data.recovery.runs||0} runs / ${data.recovery.fetch_jobs||0} fetches resumed; ${data.recovery.cancelled||0} cancellations finalized`:''}`;
  }
  function renderWorkbenchEvaluation(data){
    const metricTable=document.createElement('table');metricTable.className='workbench-table';metricTable.setAttribute('aria-label','Experimental performance metrics');
    const metricHead=document.createElement('thead'),metricHeader=document.createElement('tr');
    for(const label of ['Task','Symbol','Round','Cohort','Actual model / release','Input path','Actual source / finality','Unique targets','Selected attempt','Metrics / pending reason']){const th=document.createElement('th');th.scope='col';th.textContent=label;metricHeader.append(th);}metricHead.append(metricHeader);metricTable.append(metricHead);
    const metricBody=document.createElement('tbody');
    for(const item of data.metrics||[]){
      const row=document.createElement('tr');const percent=value=>value==null?'—':`${(Number(value)*100).toFixed(1)}%`;const metricPercent=name=>item[name]==null?`— (${item[`${name}_reason`]||'undefined'})`:percent(item[name]);
      let summary;
      if(item.metric_status==='PENDING')summary=`Pending · ${item.pending_reason||'actual or selected candidate unavailable'}`;
      else if(item.task==='task2'){const matrix=item.confusion_matrix?.values||[[0,0],[0,0]],labels=item.confusion_matrix?.labels||['Not Up','Up'];const confusion=`Confusion actual rows/predicted columns: ${labels[0]} [${matrix[0].join(', ')}], ${labels[1]} [${matrix[1].join(', ')}]`;const targets=(item.sample_results||[]).map(sample=>`${sample.trade_date}: ${sample.correct?'correct':'incorrect'} (${sample.actual} → ${sample.prediction})`).join('; ');summary=`${item.metric_status==='SMALL_SAMPLE'?'Descriptive · ':''}Accuracy ${metricPercent('accuracy')} · F1-Up ${metricPercent('f1_up')} · Precision ${metricPercent('precision_up')} · Recall ${metricPercent('recall_up')} · Specificity ${metricPercent('specificity')} · Balanced ${metricPercent('balanced_accuracy')} · ${confusion} · ${targets||'No scored target rows'} · P(Up) score RMSE ${item.probability_rmse==null?`— (${item.probability_rmse_reason||'undefined'})`:Number(item.probability_rmse).toFixed(4)} (not price RMSE)`;}
      else{const errors=(item.sample_errors||[]).map(error=>`${error.trade_date}: signed ${Number(error.signed_error)>=0?'+':''}${Number(error.signed_error).toFixed(2)} THB / absolute ${Number(error.absolute_error).toFixed(2)} THB`).join('; ');summary=`${item.metric_status==='SMALL_SAMPLE'?'Descriptive · ':''}${errors?errors+' · ':''}MAE ${Number(item.mae).toFixed(2)} THB · RMSE ${Number(item.rmse).toFixed(2)} THB`;}
      const pendingReasons=Object.entries(item.pending_reasons||{}).map(([reason,count])=>`${reason} (${count})`).join(', ');if(pendingReasons)summary+=` · Pending: ${pendingReasons}`;
      const model=`${item.actual_model||'unknown'} · ${item.release_id||'unknown'}`,path=`${item.input_profile||'unknown'} · ${item.input_path||'unspecified'}`;
      const attempts=(item.selected_attempt_ids||[]).map(id=>String(id).slice(0,8)).join(', ')||'—';
      const values=[item.task==='task2'?'Task 2':'Task 3',item.symbol,item.round,item.cohort,model,path,`${item.actual_source||'unknown'} · ${item.actual_finality||'unavailable'}`,item.unique_target_count??item.sample_size,attempts,summary];
      for(const value of values){const cell=document.createElement('td');cell.textContent=String(value??'—');row.append(cell);}metricBody.append(row);
    }
    metricTable.append(metricBody);wbEvaluationMetrics.replaceChildren();
    const coverage=data.metric_coverage||{},coverageNote=document.createElement('p');coverageNote.className='note';coverageNote.textContent=['at_deadline','current_flexible','retrospective'].map(cohort=>{const value=coverage[cohort];return value?`${cohort.replaceAll('_',' ')}: ${value.selected} selected · ${value.with_actual} with actual · ${value.pending} pending · ${value.unselected} unselected · ${value.excluded_retrospective} excluded as retrospective`:'';}).filter(Boolean).join(' · ');
    if(metricBody.childElementCount){wbEvaluationMetrics.append(coverageNote,metricTable);}else{const empty=document.createElement('p');empty.className='note';empty.textContent='No target slots are available for this date.';wbEvaluationMetrics.append(empty);}
    const table=document.createElement('table');table.className='workbench-table workbench-evaluation-table';table.setAttribute('aria-label','Prediction outcome evaluations');
    const head=document.createElement('thead'),header=document.createElement('tr');for(const label of ['Status','Target','Predicted','Actual','Model release','Input','Run · attempt','Ground truth']){const th=document.createElement('th');th.scope='col';th.textContent=label;header.append(th);}head.append(header);table.append(head);
    const body=document.createElement('tbody');
    for(const item of data.evaluations||[]){const row=document.createElement('tr');const outcome=item.outcome||{},provenance=outcome.provenance||{};const actual=item.task==='task2'?outcome.value_label:outcome.actual_value;const cells=[item.status,`${item.trade_date} · ${item.round} · ${item.task} · ${item.symbol}`,item.prediction??'—',actual??item.reason??'—',item.release_id||'—',`${item.readiness||'—'} · ${item.run_mode} · ${item.verified_live_eligible?'LIVE eligible':'Experimental'}`,`${String(item.run_id||'').slice(0,8)} · ${String(item.attempt_id||'').slice(0,8)}`,provenance.source?`${provenance.source} · ${String(provenance.content_hash||'').slice(0,12)} · ${provenance.received_at||''}`:item.outcome_reason||'Actual not available'];for(const value of cells){const cell=document.createElement('td');cell.textContent=String(value);row.append(cell);}body.append(row);}
    table.append(body);wbEvaluationRows.replaceChildren();if(body.childElementCount)wbEvaluationRows.append(table);else{const empty=document.createElement('p');empty.className='empty-state';empty.textContent='No saved prediction attempts for this trade date.';wbEvaluationRows.append(empty);}
  }
  async function refreshEvaluations(){const data=await fetchJson(`/api/workbench/evaluations?date=${encodeURIComponent(wbDate.value)}`);renderWorkbenchEvaluation(data);const flexible=data.metric_coverage?.current_flexible||{};wbEvaluationMessage.textContent=`Showing ${data.evaluations.length} latest slot/release results from ${data.evaluation_history_count} stored evaluations · Current/flexible: ${flexible.selected||0} selected, ${flexible.with_actual||0} with actual · Experimental only · verified_live_eligible=false`;}
  async function cancelWorkbench(kind,id){
    try{const response=await fetch('/api/workbench/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,id})});const result=await response.json();if(!response.ok)throw Error(result.error||'Cancel failed');wbMessage.textContent=`${kind==='run'?'Prediction':kind==='one-click'?'One-click':'Fetch'} ${result.status.toLowerCase()} · ${id}`;await Promise.all([refreshWorkbench(),refreshDataJobs(),refreshOneClick(),refreshWorkbenchHealth()]);}catch(error){wbMessage.textContent=error.message;}
  }
  async function retryFetch(job,sources=job.sources){
    clearInputCheck();
    try{const sameSelection=JSON.stringify(sources)===JSON.stringify(job.sources),payload={job_id:sameSelection?job.job_id:crypto.randomUUID(),date:job.trade_date,round:job.round,mode:job.mode,tasks:job.tasks,symbols:job.symbols,sources};const response=await fetch('/api/workbench/data-jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const result=await response.json();if(!response.ok)throw Error(result.error||'Fetch retry failed');wbMessage.textContent=`${sources.length===1?'Source':'Fetch'} retry ${result.status} · ${result.job_id}`;await refreshDataJobs();await refreshWorkbenchHealth();}catch(error){wbMessage.textContent=error.message;}
  }
  async function exportWorkbench(format){
    try{const response=await fetch(`/api/workbench/export?${new URLSearchParams({format,date:wbDate.value})}`);if(!response.ok){const error=await response.json();throw Error(error.error||'Export failed');}const blob=await response.blob(),url=URL.createObjectURL(blob),anchor=document.createElement('a');anchor.href=url;anchor.download=`workbench-${wbDate.value}.${format}`;anchor.click();URL.revokeObjectURL(url);wbMessage.textContent=`Exported ${format.toUpperCase()} history for ${wbDate.value}`;}catch(error){wbMessage.textContent=error.message;}
  }
  function renderReadiness(data){
    wbReadiness.replaceChildren();const title=document.createElement('h4');title.textContent=`Input readiness · ${data.mode} · ${data.trade_date} · Live eligible: NO`;wbReadiness.append(title);
    for(const state of ['GOOD','DEGRADED','BLOCKED']){const badge=document.createElement('span');badge.className=`status-pill ${state==='GOOD'?'status-good':'status-warn'}`;badge.textContent=`${state}: ${data.counts[state]||0}`;wbReadiness.append(badge);}
    const table=document.createElement('table');table.className='prediction-task-sheet-table round-slot-table workbench-table';const head=document.createElement('thead'),header=document.createElement('tr');for(const label of ['Round','Symbol','Task','Snapshot','Adapter','Freshness','Readiness','Required / missing / provenance']){const th=document.createElement('th');th.scope='col';th.textContent=label;header.append(th);}head.append(header);table.append(head);const body=document.createElement('tbody');
    for(const slot of data.slots){const tr=document.createElement('tr');for(const value of [slot.round,slot.symbol,(slot.task||'').toUpperCase().replace('TASK','Task '),slot.snapshot,slot.adapter,slot.freshness,slot.readiness]){const td=document.createElement('td');td.textContent=value||'—';tr.append(td);}const detail=document.createElement('td'),requirements=(slot.required_inputs||[]).map(item=>`${item.source} ${item.interval} ${item.symbols.join('/')} · ${item.fields.join(', ')} · min ${item.min_records}${item.optional?' · optional':''}`).join('; '),sources=Object.entries(slot.source_provenance||{}).map(([name,value])=>`${name}: ${(value.qualities||[]).join(', ')} (${value.count} rows; event ${value.latest_event}; received ${value.latest_receipt})`).join('; ');detail.textContent=[requirements&&`Required: ${requirements}`,slot.missing_inputs&&`Missing/blocker: ${slot.missing_inputs}`,slot.warning&&`Fallback/warning: ${slot.warning}`,sources&&`Persisted source provenance: ${sources}`].filter(Boolean).join(' · ')||'Adapter contract satisfied';tr.append(detail);body.append(tr);}table.append(body);wbReadiness.append(table);
  }
  async function refreshWorkbench(){
    const query=new URLSearchParams({date:wbDate.value});
    const data=await fetchJson(`/api/workbench?${query}`);
    activityRuns=data.runs;refreshActivityPanel();
    overviewRuns=data.runs;renderPredictionOverview();
    if(!data.runs.length){const empty=document.createElement('p');empty.className='empty-state';empty.textContent='No runs for this date yet.';wbRuns.replaceChildren(empty);return;}
    const openRuns=new Set([...wbRuns.querySelectorAll('details.workbench-history[open]')].map(item=>item.dataset.runId));
    wbRuns.replaceChildren(...data.runs.map((run,index)=>{
      const section=document.createElement('section');section.className='workbench-run';
      const head=document.createElement('div');head.className='workbench-run-head';
      const heading=document.createElement('h4');heading.textContent=`${index===0?'Latest run · ':''}${run.mode==='HISTORICAL_REPLAY'?'Historical replay':'Current receipt window'} · ${run.round}`;
      const status=document.createElement('span');status.className='status-pill status-neutral';status.textContent=run.status;head.append(heading,status);section.append(head);
      const meta=document.createElement('p');meta.className='workbench-run-meta';meta.textContent=`Submitted ${workbenchTime(run.created_at)} · ${run.finished_at?`Finished ${workbenchTime(run.finished_at)}`:'Not finished'} · Trade date ${run.trade_date} · Run ${run.run_id}${run.recovery_note?` · ${run.recovery_note}`:''}`;section.append(meta);
      const content=index===0?section:document.createElement('details');
      if(index!==0){content.className='workbench-history';content.dataset.runId=run.run_id;content.open=openRuns.has(run.run_id);const summary=document.createElement('summary');summary.textContent='Show results and actions';content.append(summary);section.append(content);}
      if(run.error){const error=document.createElement('p');error.className='workbench-warning';error.textContent=run.error;content.append(error);}
      for(const round of ['morning','afternoon']){
        const attempts=(run.attempts||[]).filter(item=>(item.result?.round||item.slot?.round)===round);
        if(!attempts.length)continue;
        const title=document.createElement('h5');title.className='workbench-round-title';title.textContent=round==='morning'?'Morning':'Afternoon';content.append(title);
        const wrap=document.createElement('div');wrap.className='prediction-task-sheet-wrap';
        const table=document.createElement('table');table.className='prediction-task-sheet-table round-slot-table workbench-table';table.setAttribute('aria-label',`${round} experimental results`);
        const thead=document.createElement('thead'),header=document.createElement('tr');
        for(const label of ['Symbol','Task','Prediction','Inference','Readiness','Input quality / details']){const th=document.createElement('th');th.scope='col';th.textContent=label;header.append(th);}thead.append(header);table.append(thead);
        const body=document.createElement('tbody');
        for(const attempt of attempts){
          const result=attempt.result||{},row=document.createElement('tr');
          const symbol=document.createElement('th');symbol.scope='row';symbol.className='round-symbol';symbol.textContent=result.symbol||attempt.slot?.symbol||'—';row.append(symbol);
          const task=document.createElement('td');task.textContent=(result.task||attempt.slot?.task||'').toUpperCase().replace('TASK','Task ');row.append(task);
          const prediction=document.createElement('td'),value=document.createElement('strong');value.className='task-sheet-result';value.textContent=result.output?.label ?? (result.output?.predicted_close==null?'—':`${Number(result.output.predicted_close).toFixed(2)} THB`);prediction.append(value);row.append(prediction);
          const inference=document.createElement('td');inference.textContent=attempt.status;row.append(inference);
          const quality=document.createElement('td'),badge=document.createElement('span');const readiness=result.readiness||result.input_quality||'Unknown';badge.className=`status-pill ${readiness==='DEGRADED'||readiness==='BLOCKED'?'status-warn':readiness==='GOOD'?'status-good':'status-neutral'}`;badge.textContent=readiness==='DEGRADED'?'Check inputs':readiness;badge.title=readiness;quality.append(badge);row.append(quality);
          const detailCell=document.createElement('td');const sources=Object.entries(result.source_provenance||{}).map(([name,value])=>`${name}: ${(value.qualities||[]).join(', ')}`).join('; ');
          const warning=[result.output?.input_warning,result.warning,result.reason,sources].filter(Boolean).join(' · ');
          if(warning){const details=document.createElement('details');details.className='workbench-details';const summary=document.createElement('summary');summary.textContent='View details';const text=document.createElement('p');text.textContent=warning;details.append(summary,text);detailCell.append(details);}else{detailCell.textContent='—';}row.append(detailCell);body.append(row);
        }
        table.append(body);wrap.append(table);content.append(wrap);
      }
      {
        const tasks=run.tasks||[...new Set(run.attempts.map(item=>item.slot.task))];
        const symbols=run.symbols||[...new Set(run.attempts.map(item=>item.slot.symbol))];
        const retry=document.createElement('button');retry.type='button';retry.className='button-secondary';retry.textContent='Retry same request';
        retry.addEventListener('click',async()=>{
          try{const response=await fetch('/api/workbench',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({run_id:run.run_id,date:run.trade_date,round:run.round,mode:run.mode,tasks,symbols})});const result=await response.json();if(!response.ok)throw Error(result.error||'Retry failed');wbMessage.textContent=`Retry returned existing run ${result.run_id} (${result.status})`;await refreshWorkbench();}
          catch(error){wbMessage.textContent=error.message;}
        });
        const rerun=document.createElement('button');rerun.type='button';rerun.className='button-secondary';rerun.textContent='Rerun as new run';
        rerun.addEventListener('click',async()=>{
          try{const response=await fetch('/api/workbench',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:run.trade_date,round:run.round,mode:run.mode,tasks,symbols})});const result=await response.json();if(!response.ok)throw Error(result.error||'Rerun failed');wbMessage.textContent=`New run ${result.run_id} queued`;for(let i=0;i<240;i++){await new Promise(resolve=>setTimeout(resolve,2000));await refreshWorkbench();const latest=(await (await fetch(`/api/workbench?date=${run.trade_date}`)).json()).runs.find(item=>item.run_id===result.run_id);if(latest&&['COMPLETE','FAILED'].includes(latest.status)){wbMessage.textContent=`Rerun ${latest.status} · ${result.run_id}`;break;}}}
          catch(error){wbMessage.textContent=error.message;}
        });
        const actions=document.createElement('div');actions.className='workbench-actions';if(['QUEUED','RUNNING','CANCELLING'].includes(run.status)){const cancel=document.createElement('button');cancel.type='button';cancel.className='button-secondary';cancel.textContent=run.status==='CANCELLING'?'Cancelling…':'Cancel';cancel.disabled=run.status==='CANCELLING';cancel.addEventListener('click',()=>cancelWorkbench('run',run.run_id));actions.append(cancel);}else if(['FAILED','INTERRUPTED','CANCELLED'].includes(run.status)){actions.append(retry,rerun);}else if(run.status==='COMPLETE'){actions.append(retry,rerun);}content.append(actions);
      }
      return section;
    }));
  }
  async function refreshLocalSync(){
    const status=document.querySelector('#wb-sync-status');
    try{const data=await fetchJson(`/api/workbench/sync?date=${encodeURIComponent(wbDate.value)}`),latest=data.outbox?.[0];
      status.textContent=latest?`Latest sync ${latest.status} · ${latest.source_mode} · ${latest.attempt_count} attempts${latest.server_received_at?' · received '+workbenchTime(latest.server_received_at):''}${latest.last_error?' · '+latest.last_error:''}`:data.hosted_write_enabled?'No sync envelope yet.':'No sync envelope yet · Hosted writes are disabled.';
    }catch(error){status.textContent=`Sync status unavailable · ${error.message}`;}
  }
  document.querySelector('#wb-refresh').addEventListener('click',()=>{loadWorkbenchPrices();refreshWorkbench().catch(e=>wbMessage.textContent=e.message);refreshDataJobs().catch(e=>wbMessage.textContent=e.message);refreshOneClick().catch(e=>wbMessage.textContent=e.message);refreshWorkbenchHealth().catch(e=>wbMessage.textContent=e.message);refreshEvaluations().catch(e=>wbEvaluationMessage.textContent=e.message);refreshLocalSync();});
  document.querySelector('#wb-refresh-evaluations').addEventListener('click',()=>refreshEvaluations().catch(e=>wbEvaluationMessage.textContent=e.message));
  document.querySelector('#wb-resolve-outcomes').addEventListener('click',async event=>{const button=event.currentTarget;button.disabled=true;wbEvaluationMessage.textContent='Checking trusted local actuals and evaluating saved attempts…';try{const response=await fetch('/api/workbench/evaluations/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:wbDate.value,round:document.querySelector('#wb-round').value})});const result=await response.json();if(!response.ok)throw Error(result.error||'Outcome resolution failed');await refreshEvaluations();const ready=result.outcomes.filter(item=>item.status==='READY').length,blocked=result.outcomes.length-ready;wbEvaluationMessage.textContent=`Resolved ${ready} final outcomes · ${blocked} waiting/blocked · evaluated ${result.evaluation_count} saved attempts · Experimental only; verified_live_eligible=false`;}catch(error){wbEvaluationMessage.textContent=error.message;}finally{button.disabled=false;}});
  document.querySelector('#wb-health-refresh').addEventListener('click',()=>refreshWorkbenchHealth().catch(e=>wbHealth.textContent=e.message));
  wbOneClickButton?.addEventListener('click',()=>submitOneClick({...workbenchSelection(),sources:[...document.querySelectorAll('.wb-source:checked')].map(x=>x.value)}));
  document.querySelector('#wb-sync-local-history').addEventListener('click',async event=>{
    const button=event.currentTarget,status=document.querySelector('#wb-sync-status');button.disabled=true;status.textContent='Preparing immutable Local-First history…';
    try{const response=await fetch('/api/workbench/sync',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:wbDate.value})});const result=await response.json();if(!response.ok)throw Error(result.error||'Local history sync failed');
      status.textContent=result.status==='PENDING_APPROVAL'?`Saved locally · ${result.sync_id} · ${result.payload_sha256.slice(0,12)} · Supabase was not contacted.`:`${result.status} · ${result.sync_id} · ${result.server_received_at?workbenchTime(result.server_received_at):''}`;
      await refreshLocalSync();
    }catch(error){status.textContent=`Sync failed · ${error.message}`;}
    finally{button.disabled=false;}
  });
  document.querySelector('#wb-mock-delivery').addEventListener('click',async()=>{
    try{const data=await fetchJson(`/api/workbench/one-click?date=${encodeURIComponent(wbDate.value)}`),job=data.jobs.find(item=>item.progress?.delivery_rows>0&&['LOCAL_COMPLETE','LOCAL_PARTIAL'].includes(item.status));if(!job)throw Error('Complete one-click job with staged local results first');
      const response=await fetch('/api/workbench/one-click/mock-readback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({job_id:job.job_id})});const result=await response.json();if(!response.ok)throw Error(result.error||'Mock readback failed');wbMessage.textContent=`Local mock readback matched ${result.mock_readback_count} payloads · Supabase written: NO`;await refreshOneClick();
    }catch(error){wbMessage.textContent=error.message;}
  });
  document.querySelector('#wb-check-hosted-contract').addEventListener('click',async event=>{
    const button=event.currentTarget,status=document.querySelector('#wb-hosted-contract-status');button.disabled=true;status.textContent='Checking project identity, exposed contract and read permissions (GET only)…';
    try{const result=await fetchJson('/api/workbench/delivery/contract');const missing=result.missing_owned_rpcs||[];status.textContent=`Target ${result.project_host} · policy ${result.expected_project_ref||'unknown'} · prediction schema ${result.attempt_table_columns_readable?'readable':'unavailable'} · lease ${result.lease_table_access==='FENCED_RPC_ONLY'?'private; fenced RPC only':result.lease_table_readable?'readable':'unavailable'} · owned RPCs ${result.published_owned_rpcs?.length||0}/${5} · ${missing.length?`missing: ${missing.map(item=>item.split('/').at(-1)).join(', ')}`:'contract surface available'} · write permission not exercised · Hosted writes remain disabled.`;}
    catch(error){status.textContent=`Read-only Hosted check failed · ${error.message} · No write attempted.`;}
    finally{button.disabled=false;}
  });
  document.querySelector('#wb-export-json').addEventListener('click',()=>exportWorkbench('json'));
  document.querySelector('#wb-export-csv').addEventListener('click',()=>exportWorkbench('csv'));
  function downloadPreview(data,format){
    const rows=data.slots||[],quote=value=>'"'+String(value??'').replaceAll('"','""')+'"';let content,type,extension;
    if(format==='json'){content=JSON.stringify(data,null,2);type='application/json';extension='json';}
    else if(format==='text'){
      content=['CN340 '+(data.execution_mode==='HISTORICAL_REPLAY'?'Historical replay':data.input_policy==='LATEST_AVAILABLE'?'Latest-input exploratory':'Round-as-of')+' local preview',
        'Trade date: '+data.trade_date+' · Generated: '+data.generated_at+' Asia/Bangkok',
        'Preview: '+data.preview_id+' · Verified-Live eligible: NO · Hosted write: NOT SENT','',
        ...rows.map(slot=>{
          const output=slot.output||{},prediction=output.label!=null?output.label+' · P(Up) '+Number(output.probability_up).toFixed(4):
            output.predicted_close!=null?Number(output.predicted_close).toFixed(2)+' THB':'No prediction';
          const provenance=Object.entries(slot.source_provenance||{}).map(([source,item])=>source+' event '+item.latest_event+', received '+item.latest_receipt).join('; ');
          return [slot.task+' '+slot.symbol+' '+slot.round+': '+prediction+' · '+slot.inference+'/'+slot.readiness,
            'Model '+candidateModel(slot)+' · input quality '+(slot.input_quality||'unavailable')+' · fallback '+(slot.fallback_used==null?'unknown':slot.fallback_used?'used':'not used'),
            'Snapshot '+(slot.snapshot_id||'—')+' · '+(slot.temporal_classification||slot.input_policy||data.input_policy),
            'Inputs: '+provenance,'Warnings: '+(slot.reason||slot.warning||(output.input_warning||'—'))].join('\n');
        })].join('\n');type='text/plain';extension='txt';
    }else{
      const header=['trade_date','round','task','symbol','prediction','probability_up','inference','readiness','input_quality','fallback_used','model_metadata','release_id','temporal_classification','run_timing_status','snapshot_id','source_provenance','input_event_cutoff_at','input_receipt_cutoff_at','warnings'];
      content=[header.map(quote).join(','),...rows.map(slot=>{const output=slot.output||{};return [data.trade_date,slot.round,slot.task,slot.symbol,output.label??output.predicted_close,output.probability_up,slot.inference,slot.readiness,
         slot.input_quality,slot.fallback_used,JSON.stringify(slot.model_metadata||output.model_metadata||{}),slot.release_id,
         slot.temporal_classification,slot.run_timing_status,slot.snapshot_id,JSON.stringify(slot.source_provenance||{}),
         slot.input_event_cutoff_at,slot.input_receipt_cutoff_at,
         slot.reason||slot.warning||output.input_warning].map(quote).join(',');})].join('\r\n');type='text/csv';extension='csv';
    }
    const link=document.createElement('a'),url=URL.createObjectURL(new Blob([content],{type}));link.href=url;
    link.download='cn340-preview-'+data.trade_date+'.'+extension;link.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
  }
  function candidatePrediction(option){
    const output=option.output||{};
    return output.label!=null?`${output.label}${output.probability_up==null?'':` · P(Up) ${Number(output.probability_up).toFixed(3)}`}`:
      output.predicted_close!=null?`${Number(output.predicted_close).toFixed(2)} THB`:'No output';
  }
  function candidateModel(option){
    const model=option.model||option.output?.model_metadata;
    if(typeof model==='string')return model;
    if(model&&typeof model==='object')return model.actual_model||model.model||model.name||model.model_id||option.release_id||'model id unavailable';
    return option.release_id||'model id unavailable';
  }
  const candidateTimeSource=source=>source==='source_file_mtime_proxy'?'file mtime proxy':source?source.replaceAll('_',' '):'time unavailable';
  async function refreshCandidates(){
    if(!wbCandidates)return;
    try{
      const round=document.querySelector('#wb-round').value;
      const query=new URLSearchParams({date:wbDate.value,round});
      const data=await fetchJson(`/api/workbench/candidates?${query}`),slots=data.slots||[];
      const rows=slots.map(slot=>{
        const row=document.createElement('tr');
        const slotCell=document.createElement('th');slotCell.scope='row';slotCell.className='wb-session-slot';slotCell.dataset.label='Slot';
        const task=document.createElement('strong');task.textContent=slot.task==='task2'?'Task 2 · Direction':'Task 3 · Price';
        const symbol=document.createElement('span');symbol.className=`wb-symbol-tag ${slot.symbol==='ADVANC'?'wb-symbol-tag--advanc':slot.symbol==='KBANK'?'wb-symbol-tag--kbank':''}`;symbol.textContent=slot.symbol;slotCell.append(task,symbol);
        const latest=slot.attempts[0],current=slot.current,selected=slot.attempts.find(item=>item.attempt_id===current?.attempt_id);
        const latestCell=document.createElement('td');latestCell.className='wb-session-result';latestCell.dataset.label='Latest prediction';
        const latestValue=document.createElement('strong');latestValue.textContent=latest?candidatePrediction(latest):'No successful prediction yet';latestCell.append(latestValue);
        const latestMeta=document.createElement('small');latestMeta.className='wb-session-meta';
        if(latest){const model=document.createElement('span');model.textContent=`Model · ${candidateModel(latest)}`;const outputAt=document.createElement('time');outputAt.dateTime=latest.prediction_output_at||latest.created_at;outputAt.textContent=`Output · ${workbenchTime(latest.prediction_output_at||latest.created_at)} · ${candidateTimeSource(latest.prediction_time_source)}`;const saved=document.createElement('time');saved.dateTime=latest.created_at;saved.textContent=`Saved · ${workbenchTime(latest.created_at)}`;latestMeta.append(model,outputAt,saved);}
        else latestMeta.textContent='No saved prediction · Run Predict to create one';latestCell.append(latestMeta);
        const selectedCell=document.createElement('td');selectedCell.className='wb-session-result';selectedCell.dataset.label='Selected candidate';
        const selectedValue=document.createElement('strong');selectedValue.textContent=selected?candidatePrediction(selected):'Not selected';selectedCell.append(selectedValue);
        const deadlinePending=Date.now()<Date.parse(slot.deadline_at);
        const selectedMeta=document.createElement('small');selectedMeta.className='wb-session-meta';
        if(current){const model=document.createElement('span');model.textContent=`Model · ${candidateModel(selected||{})}`;const candidateAt=document.createElement('time');candidateAt.dateTime=current.candidate_at||'';candidateAt.textContent=`Output · ${workbenchTime(current.candidate_at)} · ${candidateTimeSource(current.candidate_time_source)}`;const recordedAt=document.createElement('time');recordedAt.dateTime=current.recorded_at||current.selected_at;recordedAt.textContent=`Recorded · ${workbenchTime(current.recorded_at||current.selected_at)}`;const revision=document.createElement('span');revision.textContent=`Revision ${current.revision_no}`;selectedMeta.append(model,candidateAt,recordedAt,revision);}
        else selectedMeta.textContent=deadlinePending?'Deadline pending':'Unselected at deadline';selectedCell.append(selectedMeta);
        const actionCell=document.createElement('td');actionCell.className='wb-session-action';actionCell.dataset.label='Choose result';
        const button=document.createElement('button');button.type='button';button.className='button-secondary wb-slot-action';button.textContent=slot.attempts.length?`Change selection (${slot.attempts.length})`:'No predictions yet';button.disabled=!slot.attempts.length;button.addEventListener('click',()=>openCandidateDialog(slot));actionCell.append(button);
        row.append(slotCell,latestCell,selectedCell,actionCell);return row;
      });
      const sessionGroups=['morning','afternoon'].map(round=>{
        const sessionSlots=slots.filter(slot=>slot.round===round);
        if(!sessionSlots.length)return null;
        const section=document.createElement('section');section.className=`wb-session-group wb-session-group--${round}`;section.setAttribute('aria-labelledby',`wb-session-${round}-title`);
        const heading=document.createElement('h4');heading.className='wb-session-heading';heading.id=`wb-session-${round}-title`;heading.textContent=round==='morning'?'Morning session':'Afternoon session';
        const tableWrap=document.createElement('div');tableWrap.className='wb-session-table-wrap';
        const table=document.createElement('table');table.className='wb-session-table';table.setAttribute('aria-label',`${round==='morning'?'Morning':'Afternoon'} session predictions and candidate selections`);
        const caption=document.createElement('caption');caption.className='sr-only';caption.textContent=`${round==='morning'?'Morning':'Afternoon'} session: latest predictions and selected candidates`;
        const thead=document.createElement('thead'),headerRow=document.createElement('tr');
        for(const label of ['Slot','Latest prediction','Selected candidate','Choose result']){const th=document.createElement('th');th.scope='col';th.textContent=label;headerRow.append(th);}
        thead.append(headerRow);const tbody=document.createElement('tbody');tbody.append(...rows.filter((_,index)=>slots[index].round===round));table.append(caption,thead,tbody);tableWrap.append(table);section.append(heading,tableWrap);return section;
      }).filter(Boolean);
      wbCandidates.replaceChildren(...sessionGroups);
      const unselected=slots.filter(slot=>!slot.current&&slot.attempts.length).length,noResult=slots.filter(slot=>!slot.attempts.length).length;
      document.querySelector('#wb-next-action').textContent=noResult?`${noResult} of ${slots.length} slots have no prediction yet · press Predict`:unselected?`${unselected} slots have predictions but no selected candidate · press Predict again or choose in the table`:`All ${slots.length} slots have a selected candidate · see Metrics after the market closes`;
    }catch(error){wbCandidates.textContent=`Could not load prediction slots · ${error.message}`;}
  }
  let candidateDialogSlot=null,candidateDialogAttempt=null;
  function openCandidateDialog(slot){
    candidateDialogSlot=slot;candidateDialogAttempt=null;
    document.querySelector('#wb-candidate-slot').textContent=`${slot.trade_date} · ${slot.round} · ${slot.symbol} · ${slot.task==='task2'?'Task 2':'Task 3'}`;
    const current=slot.current,selected=slot.attempts.find(item=>item.attempt_id===current?.attempt_id);
    document.querySelector('#wb-candidate-current').textContent=current?`Current: ${candidatePrediction(selected||{})} · prediction output ${workbenchTime(current.candidate_at)} · recorded ${workbenchTime(current.recorded_at||current.selected_at)} · revision ${current.revision_no}`:`No candidate selected · ${Date.now()>=Date.parse(slot.deadline_at)?'Unselected at deadline':'Deadline pending'}`;
    const mount=document.querySelector('#wb-candidate-options');
    const initialAttempt=selected||slot.attempts[0]||null;
    const table=document.createElement('table');table.className='wb-candidate-table';
    const caption=document.createElement('caption');caption.className='sr-only';caption.textContent='Saved predictions for this slot';
    const thead=document.createElement('thead'),headerRow=document.createElement('tr');
    for(const text of ['Select','Prediction','Model','Prediction output','Saved','Status']){
      const heading=document.createElement('th');heading.scope='col';heading.textContent=text;headerRow.append(heading);
    }
    thead.append(headerRow);
    const tbody=document.createElement('tbody');
    for(const attempt of slot.attempts){
      const row=document.createElement('tr'),selectCell=document.createElement('td');selectCell.className='wb-candidate-select-cell';selectCell.dataset.label='Select';
      const radio=document.createElement('input');radio.type='radio';radio.name='wb-candidate-attempt';radio.value=attempt.attempt_id;radio.checked=attempt.attempt_id===initialAttempt?.attempt_id;
      radio.setAttribute('aria-label',`Select ${candidatePrediction(attempt)} · ${candidateModel(attempt)} · ${workbenchTime(attempt.prediction_output_at||attempt.created_at)}`);
      selectCell.append(radio);row.append(selectCell);

      const resultCell=document.createElement('td');resultCell.dataset.label='Prediction';
      const result=document.createElement('strong');result.className='wb-candidate-result';result.textContent=candidatePrediction(attempt);resultCell.append(result);
      if(attempt.attempt_id===current?.attempt_id){const badge=document.createElement('span');badge.className='wb-candidate-current-badge';badge.textContent='Currently selected';resultCell.append(badge);}
      row.append(resultCell);

      const modelCell=document.createElement('td');modelCell.dataset.label='Model';modelCell.textContent=candidateModel(attempt);row.append(modelCell);

      const outputCell=document.createElement('td');outputCell.dataset.label='Prediction output';
      const outputTime=document.createElement('time');outputTime.dateTime=attempt.prediction_output_at||attempt.created_at;outputTime.textContent=workbenchTime(attempt.prediction_output_at||attempt.created_at);
      const outputSource=document.createElement('small');outputSource.textContent=candidateTimeSource(attempt.prediction_time_source);outputCell.append(outputTime,outputSource);row.append(outputCell);

      const savedCell=document.createElement('td');savedCell.dataset.label='Saved';
      const deadline=Date.parse(slot.deadline_at),created=Date.parse(attempt.created_at),savedTime=document.createElement('time');savedTime.dateTime=attempt.created_at;savedTime.textContent=workbenchTime(attempt.created_at);
      const savedTiming=document.createElement('small');savedTiming.textContent=created<deadline?'Saved before deadline':'Saved after deadline';savedCell.append(savedTime,savedTiming);row.append(savedCell);

      const statusCell=document.createElement('td');statusCell.dataset.label='Status';statusCell.className='wb-candidate-status';
      const context=attempt.temporal_classification==='LATE_ROUND_AS_OF'?'After deadline · round-as-of inputs':attempt.temporal_classification==='PRELIMINARY'?'Before input cutoff · preliminary':attempt.input_warning?.replaceAll('_',' ').replaceAll(':',' · ');
      statusCell.textContent=context||'No fallback warning';row.append(statusCell);tbody.append(row);

      radio.addEventListener('change',()=>{candidateDialogAttempt=attempt;document.querySelector('#wb-candidate-confirm').disabled=attempt.attempt_id===current?.attempt_id;});
      row.addEventListener('click',event=>{if(event.target===radio)return;radio.checked=true;radio.dispatchEvent(new Event('change',{bubbles:true}));});
    }
    table.append(caption,thead,tbody);
    const tableWrap=document.createElement('div');tableWrap.className='wb-candidate-table-wrap';tableWrap.append(table);mount.replaceChildren(tableWrap);
    candidateDialogAttempt=initialAttempt;
    const confirm=document.querySelector('#wb-candidate-confirm');confirm.textContent=current?'Confirm candidate change':'Confirm selection';confirm.disabled=!candidateDialogAttempt||candidateDialogAttempt.attempt_id===current?.attempt_id;
    document.querySelector('#wb-candidate-dialog').showModal();
  }
  document.querySelector('#wb-candidate-confirm').addEventListener('click',async event=>{
    const button=event.currentTarget,slot=candidateDialogSlot,attempt=candidateDialogAttempt;if(!slot||!attempt)return;
    button.disabled=true;button.textContent='Saving…';
    try{const response=await fetch('/api/workbench/candidates',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:slot.trade_date,round:slot.round,task:slot.task,symbol:slot.symbol,attempt_id:attempt.attempt_id,expected_revision:slot.current?.revision_no||0,confirm:true})});const selected=await response.json();if(!response.ok)throw Error(selected.error||'Candidate selection failed');
      document.querySelector('#wb-candidate-dialog').close();wbMessage.textContent=`Candidate recorded · prediction output ${workbenchTime(selected.candidate_at)} · recorded ${workbenchTime(selected.recorded_at||selected.selected_at)}.`;await refreshCandidates();await refreshEvaluations();
    }catch(error){wbMessage.textContent=error.message;button.textContent='Reload candidates';button.disabled=false;button.onclick=async()=>{document.querySelector('#wb-candidate-dialog').close();await refreshCandidates();};}
  });
  function renderPreview(data){
    currentPreview=data;const container=document.querySelector('#wb-preview-results');container.replaceChildren();
      const title=document.createElement('h3');title.textContent=data.execution_mode==='HISTORICAL_REPLAY'?'Historical replay · '+workbenchTime(data.generated_at):(data.input_policy==='LATEST_AVAILABLE'?'Latest-input exploratory':'Round-as-of')+' preview · '+workbenchTime(data.generated_at);container.append(title);
    const summary=document.createElement('p');summary.className='workbench-intro';
    const saveText=data.save_status==='SAVED'?'Saved all '+data.saved_count+' slot attempts locally ('+data.predictions_saved_count+' predictions).':data.save_status==='FAILED'?'Local save failed: '+(data.save_error||'database unavailable')+'. Export remains available.':'Results are not saved yet.';
    const clock=data.slots[0];
    summary.textContent='Execution '+(data.execution_mode==='HISTORICAL_REPLAY'?'HISTORICAL_REPLAY':'LOCAL_PREVIEW')+
      ' · Canonical LIVE not eligible · '+data.slots.filter(slot=>slot.inference==='PASS').length+'/'+data.slots.length+
      ' predictions complete · '+saveText+' · Run '+(data.run_id||'not started')+
      (clock?.operational_deadline_at?' · '+clock.run_timing_status+' vs '+data.operational_policy_id+' deadline '+workbenchTime(clock.operational_deadline_at):'')+
      (data.execution_mode==='HISTORICAL_REPLAY'?' Retrospective replay may include data received after the original cutoff.':'');container.append(summary);
    const downloads=document.createElement('div');downloads.className='workbench-actions';
    for(const [label,format] of [['Export JSON','json'],['Export text','text'],['Export CSV','csv']]){
      const button=document.createElement('button');button.type='button';button.className='button-secondary';button.textContent=label;
      button.addEventListener('click',()=>downloadPreview(data,format));downloads.append(button);
    }container.append(downloads);
    if(data.save_status==='FAILED'){
      const retry=document.createElement('button');retry.type='button';retry.className='button-secondary';retry.textContent='Retry local save';
      retry.addEventListener('click',async()=>{
        retry.disabled=true;wbMessage.textContent='Retrying local save with the same run and attempt IDs…';
        try{
          const response=await fetch('/api/workbench/preview/retry-save',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({preview_id:data.preview_id})});const saved=await response.json();if(!response.ok)throw Error(saved.error||'Local save retry failed');
          const updated={...data,save_status:saved.status==='COMPLETE'?'SAVED':'FAILED',database_results_written:saved.status==='COMPLETE',
            saved_count:saved.saved_count,predictions_saved_count:saved.predictions_saved_count,save_error:saved.save_error};
          renderPreview(updated);wbMessage.textContent=saved.status==='COMPLETE'?'Saved the same run locally · '+saved.run_id+'.':saved.save_error||'Local save is still unavailable.';
          if(saved.status==='COMPLETE')await refreshWorkbench().catch(()=>{});
        }catch(error){wbMessage.textContent=error.message;}finally{retry.disabled=false;}
      });container.append(retry);
    }
    const table=document.createElement('table');table.className='prediction-task-sheet-table round-slot-table workbench-table';
    table.setAttribute('aria-label','Local preview results and input readiness');const head=table.createTHead().insertRow();
    for(const label of ['Task','Symbol','Round','Prediction','Inference','Readiness','Snapshot / as-of','Input contract details']){
      const th=document.createElement('th');th.scope='col';th.textContent=label;head.append(th);
    }const body=table.createTBody();
    for(const slot of data.slots){
      const row=body.insertRow(),output=slot.output||{};
      const prediction=output.label!=null?output.label+(output.probability_up==null?'':' · P(Up) '+Number(output.probability_up).toFixed(4)):
        output.predicted_close==null?'No prediction':Number(output.predicted_close).toFixed(2)+' THB';
      for(const value of [slot.task,slot.symbol,slot.round,prediction]){const cell=row.insertCell();cell.textContent=String(value??'—');}
      const inferenceCell=row.insertCell(),inferencePill=document.createElement('span');
      inferencePill.className='status-pill '+(slot.inference==='PASS'?'status-good':slot.inference==='BLOCKED'||slot.inference==='FAIL'?'status-error':'status-warn');
      inferencePill.textContent=slot.inference==='BLOCKED'?'Execution error':slot.inference||'UNKNOWN';inferencePill.title=slot.execution_error||slot.reason||'';inferenceCell.append(inferencePill);
      if(slot.execution_error||slot.reason){const cause=document.createElement('p');cause.className='workbench-run-meta';cause.textContent=slot.execution_error||slot.reason;inferenceCell.append(cause);}
      const readinessCell=row.insertCell(),readinessPill=document.createElement('span');
      readinessPill.className='status-pill '+(slot.readiness==='GOOD'||slot.readiness==='READY'?'status-good':slot.readiness==='BLOCKED'?'status-error':'status-warn');
      readinessPill.textContent=slot.readiness==='DEGRADED'?'Check inputs':slot.readiness||'UNKNOWN';readinessPill.title=slot.readiness||'UNKNOWN';readinessCell.append(readinessPill);
      const snapshotCell=row.insertCell();snapshotCell.textContent=String(slot.snapshot_id||'—').slice(0,12)+' · '+(slot.temporal_classification||'PRELIMINARY')+
        ' · event '+(slot.input_event_cutoff_at||'—')+' · receipt '+(slot.input_receipt_cutoff_at||'—');
      const detailsCell=row.insertCell(),details=document.createElement('details'),detailTitle=document.createElement('summary');
      detailTitle.textContent=(slot.input_diagnostics||[]).length+' model input requirements';details.append(detailTitle);
      const audit=document.createElement('p');audit.className='workbench-run-meta';audit.textContent=`Input quality ${slot.input_quality||'unavailable'} · fallback ${slot.fallback_used==null?'unknown':slot.fallback_used?'used':'not used'} · model ${candidateModel(slot)}`;details.append(audit);
      const list=document.createElement('ul');
      for(const input of slot.input_diagnostics||[]){
        const item=document.createElement('li'),last=input.latest_event?'event '+input.latest_event+' · received '+input.latest_receipt:'no matching rows';
        const inputStatus=document.createElement('span');inputStatus.className='status-pill '+(input.status==='READY'?'status-good':input.status==='MISSING'||input.status==='STALE'?'status-error':'status-warn');inputStatus.textContent=input.status;
        item.append(inputStatus,document.createTextNode(' · '+input.source+'/'+input.symbol+' '+input.interval+' · '+input.observed_records+'/'+input.min_records+
          ' minimum'+(input.optional?' · optional':'')+' · '+input.fields.join(', ')+' · '+last+
          (input.imputed_records?' · '+input.imputed_records+' imputed':'')+
          (input.session_coverage?' · Session bars '+input.session_coverage.observed_bars+'/'+input.session_coverage.expected_bars_by_minute_grid+
            ' · missing '+input.session_coverage.missing_bars+' · '+(input.session_coverage.coverage_percent==null?'—':input.session_coverage.coverage_percent+'%'):'')));list.append(item);
      }details.append(list);
      const warning=slot.reason||slot.warning||output.input_warning;if(warning){const note=document.createElement('p');note.className='workbench-warning';note.textContent=warning;details.append(note);}
      detailsCell.append(details);
      const payloadDetails=document.createElement('details'),payloadSummary=document.createElement('summary'),payloadPreview=document.createElement('pre');
      payloadDetails.className='workbench-details';payloadSummary.textContent='Experimental payload preview · not submitted';
      payloadPreview.className='workbench-payload-preview';payloadPreview.textContent=JSON.stringify({trade_date:data.trade_date,round:slot.round,
        task:slot.task,symbol:slot.symbol,source_mode:'EXPERIMENTAL',inference_status:slot.inference,readiness:slot.readiness,
        release_id:slot.release_id,snapshot_id:slot.snapshot_id,output:slot.output,source_provenance:slot.source_provenance,
        input_diagnostics:slot.input_diagnostics,warnings:[slot.warning||null,slot.reason||null,output.input_warning||null],
        verified_live_eligible:false,hosted_write_status:'NOT_SENT_REQUIRES_SEPARATE_APPROVAL'},null,2);
      payloadDetails.append(payloadSummary,payloadPreview);detailsCell.append(payloadDetails);
    }
    table.append(body);const tableScroll=document.createElement('div');tableScroll.className='table-scroll';tableScroll.append(table);container.append(tableScroll);
  }
  const roundThai=round=>round==='morning'?'Morning':'Afternoon';
  const taskThaiShort=task=>task==='task2'?'Task 2 · Direction':'Task 3 · Close price';
  function readinessState(slot){
    if(slot.readiness==='BLOCKED')return {cls:'status-error',label:'Insufficient data',key:'blocked'};
    if(slot.readiness==='DEGRADED'||slot.warning_text||slot.warning)return {cls:'status-warn',label:'Ready · with warning',key:'warn'};
    return {cls:'status-good',label:'Ready',key:'ready'};
  }
  function renderReadinessCards(data){
    const slots=[...(data.slots||[])].sort((a,b)=>(a.round===b.round?0:a.round==='morning'?-1:1)||a.task.localeCompare(b.task)||a.symbol.localeCompare(b.symbol));
    const cards=slots.map(slot=>{
      const card=document.createElement('article'),state=readinessState(slot);card.className=`wb-ready-card wb-ready-card--${state.key}`;
      const head=document.createElement('div');head.className='wb-ready-head';
      const title=document.createElement('strong');title.textContent=`${roundThai(slot.round)} · ${taskThaiShort(slot.task)}`;
      const symbol=document.createElement('span');symbol.className=`wb-symbol-tag wb-symbol-tag--${slot.symbol.toLowerCase()}`;symbol.textContent=slot.symbol;
      const pill=document.createElement('span');pill.className=`status-pill ${state.cls}`;pill.textContent=state.label;head.append(symbol,pill);
      const reason=document.createElement('p');reason.className='wb-ready-reason';
      reason.textContent=state.key==='blocked'?(slot.reason_text||slot.reason||'Required inputs are not available yet'):(slot.warning_text||slot.reason_text||(()=>{const weak=(slot.input_diagnostics||[]).filter(item=>item.status!=='READY');return weak.length?`Usable, but ${weak.length} input${weak.length===1?' is':'s are'} partial: ${weak.slice(0,4).map(item=>`${item.symbol} ${item.interval}`).join(', ')}${weak.length>4?'…':''}`:'All required inputs are available';})());
      const open=slot.session_in_progress||(slot.trade_date||wbDate.value)===todayThai()&&new Date().toLocaleTimeString('en-GB',{timeZone:'Asia/Bangkok',hour12:false})<(slot.round==='morning'?'09:20':'12:30');
      if(open)reason.textContent=(state.key==='blocked'?'Session still open, no bars for it yet. ':'Session still open: preliminary, uses data up to now. ')+(state.key==='blocked'?reason.textContent:'');
      else if(slot.late_receipt&&state.key!=='blocked')reason.textContent+=' (Some bars arrived after the round cutoff because of the Yahoo delay; they are used.)';
      const latest=(slot.input_diagnostics||[]).filter(item=>item.symbol===slot.symbol&&item.latest_event).map(item=>item.latest_event).sort().at(-1);
      const meta=document.createElement('small');meta.className='wb-session-meta';meta.textContent=latest?`Latest data ${workbenchTime(latest)}`:'No data found for this symbol';
      card.append(title,head,reason,meta);return card;
    });
    const counts={ready:0,warn:0,blocked:0};for(const slot of slots)counts[readinessState(slot).key]++;
    const summary=document.createElement('p');summary.className='wb-ready-summary';
    summary.textContent=`Checked ${workbenchTime(data.generated_at||data.as_of)} · ready ${counts.ready} · warning ${counts.warn} · insufficient ${counts.blocked}${localPredictionSelection().mode==='HISTORICAL_REPLAY'?' · past date: historical replay at each round cutoff':''}`;
    const grid=document.createElement('div');grid.className='wb-ready-grid';grid.append(...cards);
    wbReadiness.replaceChildren(summary,grid);
  }
  let readinessRequest=0;
  async function checkInputs(){
    const request=++readinessRequest,button=document.querySelector('#wb-check-inputs');
    clearInputCheck();if(button)button.disabled=true;
    wbReadiness.textContent='Checking data readiness for all slots…';
    try{
      const response=await fetch('/api/workbench/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...localPredictionSelection(),check_only:true})});
      const data=await response.json();if(!response.ok)throw Error(data.error||'Readiness check failed');
      if(request!==readinessRequest)return;
      checkedInputs=data;renderReadinessCards(data);
    }catch(error){if(request===readinessRequest){checkedInputs=null;wbReadiness.textContent=`Readiness check failed · ${error.message}`;}}
    finally{if(button)button.disabled=false;}
  }
  document.querySelector('#wb-check-inputs')?.addEventListener('click',checkInputs);
  async function refreshBackfillStatus(){
    const node=document.querySelector('#wb-backfill-status');if(!node)return;
    try{
      const data=await fetchJson('/api/workbench/backfill-status');
      const bars=data.parts?.bars_1m,when=data.finished_at||data.started_at,st=data.parts?.settrade_1m;
      const stLast=Object.values(st?.symbols||{}).map(item=>item.last_bar).filter(Boolean).sort().at(-1);
      const stText=!st||st.skipped?'':st.status!=='PASS'||(st.settrade_status&&st.settrade_status!=='PASS'&&!stLast)?' · Settrade tail unavailable':stLast?` · Settrade tail up to ${workbenchTime(stLast)}`:'';
      node.dataset.status=data.state==='PASS'?'good':data.state==='RUNNING'||data.state==='IDLE'?'neutral':'warning';
      node.textContent=!data.enabled?'Automatic data refresh is off; data may be out of date'
        :data.state==='RUNNING'?'Fetching the latest Yahoo data…'
        :data.state==='IDLE'?'Automatic data refresh: waiting for first run'
        :`Yahoo data refreshes automatically every 5 minutes · last ${workbenchTime(when)}${bars?.appended!=null?` · ${bars.appended} new rows`:''}${stText}${data.state==='PARTIAL'?' · part failed, retrying next run':''}`;
    }catch(_){node.dataset.status='warning';node.textContent='Automatic data refresh status unavailable';}
  }
  async function runPreview(button){
    const container=document.querySelector('#wb-preview-results'),label=button.textContent;button.disabled=true;button.textContent='Predicting… (about 1–2 minutes)';
    container.setAttribute('aria-busy','true');
    wbMessage.textContent='Running every slot and saving the results…';
    try{
      const response=await fetch('/api/workbench/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...localPredictionSelection(),auto_select:true})});
      const data=await response.json();if(!response.ok)throw Error(data.error||'Prediction failed');renderPreview(data);
      const passed=data.slots.filter(slot=>slot.inference==='PASS').length,picked=(data.auto_selected||[]).filter(item=>!item.error).length;
      wbMessage.textContent=data.save_status==='FAILED'?`Predicted ${passed}/${data.slots.length} slots but saving failed · ${data.save_error||''}`
        :`Predicted ${passed}/${data.slots.length} slots · saved${picked?` · auto-selected ${picked} candidates`:''}${data.auto_select_error?` · auto-select failed: ${data.auto_select_error}`:''}`;
      await refreshWorkbench().catch(()=>{});
      await refreshCandidates();
    }catch(error){currentPreview=null;wbMessage.textContent=error.message;}
    finally{button.disabled=false;button.textContent=label;container.setAttribute('aria-busy','false');}
  }
  document.querySelector('#wb-preview').addEventListener('click',event=>runPreview(event.currentTarget));
  wbDate.addEventListener('change',()=>{dateInput.value=wbDate.value;checkInputs();refresh();refreshWorkbench().catch(e=>wbMessage.textContent=e.message);refreshOneClick().catch(e=>wbMessage.textContent=e.message);refreshEvaluations().catch(e=>wbEvaluationMessage.textContent=e.message);refreshCandidates();refreshLocalSync();});
  dateInput.addEventListener('change',()=>{updatePredictionDatePagination();if(location.hash.startsWith('#/predictions')&&dateInput.value!==wbDate.value){wbDate.value=dateInput.value;checkInputs();refreshCandidates();refreshWorkbench();refreshOneClick();refreshEvaluations();refreshLocalSync();}});
  document.querySelector('#prediction-date-previous').addEventListener('click',()=>shiftPredictionDate(-1));
  document.querySelector('#prediction-date-next').addEventListener('click',()=>shiftPredictionDate(1));
  document.querySelector('#wb-round').addEventListener('change',()=>{document.querySelector('#round-slot-round').value=document.querySelector('#wb-round').value==='both'?'':document.querySelector('#wb-round').value;checkInputs();refreshCandidates();});
  renderPredictionOverview();loadWorkbenchPrices();refreshWorkbench().catch(e=>wbMessage.textContent=e.message);refreshEvaluations().catch(e=>wbEvaluationMessage.textContent=e.message);refreshDataJobs().catch(()=>{});refreshOneClick().catch(()=>{});refreshCandidates();refreshWorkbenchHealth().catch(e=>wbHealth.textContent=e.message);refreshLocalSync();checkInputs();refreshBackfillStatus();setInterval(()=>refreshWorkbenchHealth().catch(()=>{}),15000);setInterval(refreshBackfillStatus,30000);
}

function shiftPredictionDate(offset){
  const input=document.querySelector('#trade-date');
  if(!input.value)return;
  const [year,month,day]=input.value.split('-').map(Number),date=new Date(Date.UTC(year,month-1,day));
  date.setUTCDate(date.getUTCDate()+offset);
  const nextDate=date.toISOString().slice(0,10);
  if(nextDate>todayThai())return;
  input.value=nextDate;input.dispatchEvent(new Event('change',{bubbles:true}));
}
