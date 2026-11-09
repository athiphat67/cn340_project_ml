import { text, num, thaiDate, todayThai, statusThai, sourceThai, sourceClass, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai, predictionDetailKey, priceHistoryLabel, usBarFreshness, createRefreshCoordinator } from './format.js';
import { drawChart } from './charts.js';
import { fetchJson, getCandles, loadPredictions, loadPredictionHistory, loadCapabilities, loadUSMarket, loadMetrics, loadRoundSlots, loadBatchEReplay, settleApis, validTradeDate, validHistoryRange, isCurrentRefresh, filterPredictionSlots, predictionStateOptions } from './api.js';
import { pageInfo, readRoute } from './router.js';
import { stockBadge } from './stock.js';
import { attachChartInteractions } from './chart_interactions.js';
import { showPredictionHistory } from './predictions_view.js';
import { renderMetrics, renderMetricsPending, renderMetricsRangeNeeded, redrawMetrics } from './metrics_view.js';
import { renderHealthRows, renderReadiness, renderRoundReadiness, clearHealthStatus } from './system_view.js';
import { renderRoundMetrics, renderRoundSlots } from './round_view.js';
import { renderBatchEReplay } from './replay_view.js';
import { symbolIdentity } from './symbol_identity.js';
let symbols=[],predictionSymbols=[],researchPeerSymbols=[],usSymbols=[],tasks=[],horizons=[],predictionReleases=[];
const fields=[['Source price time','last_source_data_time',true],['Received at','last_observation_time',true],['Last updated','last_successful_received_time',true],['Response time','latency_ms',false,' ms'],['Stale data','data_delay_seconds',false,' seconds']];
const chartViews=new Map();
function disposeChartInteractions(root){root?.querySelectorAll('.chart').forEach(chart=>chart.dashboardDestroy?.());}
let predictionData=null,predictionDate=null,predictionHistoryData=null,catalogLoading=false,historyPage=1,predictionHistoryView='table';
const usChartRows=[],usChartView={start:0,count:0,zoom:1,zoomed:false,followLatest:true};
const usChartController=attachChartInteractions({chart:document.querySelector('#us-chart'),tools:document.querySelector('#us-chart-tools'),hover:document.querySelector('#us-chart-hover'),rows:usChartRows,view:usChartView,redraw:rows=>{const chart=document.querySelector('#us-chart');if(chart.dataset.apiStatus==='unavailable')return;drawChart(chart,rows,'1m',rows.at(-1)?.timestamp?.slice(0,10)||todayThai(),usChartView,'America/New_York');},formatPoint:row=>`${formatUSDate(row.timestamp)} · Close ${num(row.close)} USD`});
function metric(label,value){const box=document.createElement('div');box.className='metric';box.innerHTML=`<span>${label}</span><strong>${value}</strong>`;return box;}
function sourcePill(source){const badge=document.createElement('span');badge.className=`source-pill ${sourceClass(source)}`;badge.textContent=sourceThai(source);return badge;}
const predictionStateThai=predictionStatusThai;
function candleReadyThai(ready){return ready==null?'Unknown status':ready?'Ready to aggregate':'No bars are available.';}
function healthStatusThai(status){return status==='healthy'?'Healthy':status==='degraded'?'Degraded':status==='error'?'Error':'Unable to check';}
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
  currentPage=readRoute(location.hash,symbols);
  document.querySelectorAll('[data-view]').forEach(view=>{view.hidden=view.dataset.view!==currentPage.name;});
  const primaryNav=document.querySelector('.primary-nav');
  document.querySelectorAll('[data-nav]').forEach(link=>{
    const active=link.dataset.nav===currentPage.name||(['health','data','readiness'].includes(currentPage.name)&&link.dataset.nav==='health')||(currentPage.name==='stock'&&link.dataset.nav==='stock');
    link.classList.toggle('is-active',active);
    if(active){link.setAttribute('aria-current','page');revealPrimaryNavLink(primaryNav,link);}else link.removeAttribute('aria-current');
  });
  const systemPage=['health','data','readiness'].includes(currentPage.name),systemNav=document.querySelector('#system-subnav');systemNav.hidden=!systemPage;
  systemNav.querySelectorAll('[data-system-nav]').forEach(link=>{const active=link.dataset.systemNav===currentPage.name;link.classList.toggle('is-active',active);if(active){link.setAttribute('aria-current','page');revealPrimaryNavLink(systemNav,link);}else link.removeAttribute('aria-current');});
  document.querySelector('#page-title').textContent=pageInfo[currentPage.name].title;
  document.querySelector('#market-eyebrow').textContent=currentPage.name==='us-market'?'US market · IEX feed':'SET market';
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
  document.querySelector('#trade-date-control').hidden=!(['predictions','readiness'].includes(currentPage.name)||(chartPage&&!dailyRange));
  document.querySelector('#history-range-control').hidden=!dailyRange;
  document.querySelector('#stock-control').hidden=currentPage.name!=='stock';
  const stockSelect=document.querySelector('#stock-symbol');
  if(stockSelect.value!==currentPage.symbol)stockSelect.value=currentPage.symbol;
}

function revealPrimaryNavLink(nav,link){
  if(!nav||!link)return;
  const left=link.getBoundingClientRect().left-nav.getBoundingClientRect().left+nav.scrollLeft;
  const target=Math.max(0,left-(nav.clientWidth-link.offsetWidth)/2);
  nav.scrollTo({left:target,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
}

document.querySelectorAll('.primary-nav,#system-subnav').forEach(nav=>nav.addEventListener('focusin',event=>{
  const link=event.target.closest('[data-nav],[data-system-nav]');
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

function updateSystemStatus(data){
  const overall=data.status==='healthy'?'Healthy':data.status==='degraded'?'Degraded':'Error';
  document.querySelector('#overall').textContent=`Feed data status: ${overall}`;
  document.querySelector('#overall').dataset.status=data.status==='healthy'?'good':data.status==='degraded'?'warning':'error';
  document.querySelector('#database').textContent=['ok','connected'].includes(data.database)?'Available':data.database||'—';
  document.querySelector('#updated').textContent=text(data.checked_at,true);
  document.querySelector('#sidebar-status').textContent=overall;
  document.querySelector('#sidebar-updated').textContent=`Checked ${text(data.checked_at,true)}`;
  document.querySelector('#sidebar-dot').classList.toggle('is-error',data.status==='error');
  const knownMarket=typeof data.market_open==='boolean',isOpen=data.market_open===true;
  document.querySelector('#market-dot').classList.toggle('unknown',!knownMarket||!isOpen);document.querySelector('#market-dot').classList.remove('closed');
  document.querySelector('#market-label').textContent=knownMarket&&isOpen?'SET collection window active':'Outside SET collection window · exchange state unknown';
  document.querySelector('#market-session').textContent=data.session_label??(data.market_session==='morning'?'Morning · 09:30–12:30':data.market_session==='afternoon'?'Afternoon · 13:30–16:40':'');
  document.querySelector('#health-service').textContent=overall;
  document.querySelector('#health-database').textContent=['ok','connected'].includes(data.database)?'Available':data.database||'Unknown status';
  document.querySelector('#health-session').textContent=knownMarket&&isOpen?'Collection window active':'Outside collection window · exchange state unknown';
  const sourceName=sourceThai(data.source),sourceStyle=`source-pill ${sourceClass(data.source)}`;
  document.querySelector('#health-source').textContent=sourceName;document.querySelector('#health-source').className=sourceStyle;
  document.querySelector('#data-source').textContent=sourceName;document.querySelector('#data-source').className=sourceStyle;
  document.querySelector('#health-checked-at').textContent=text(data.checked_at,true);
  renderHealthRows(data,symbols);
}

const usReasonText={credentials_required:'Alpaca API credentials are not configured.',provider_rejected_credentials:'Alpaca rejected the configured credentials.',provider_access_denied:'Alpaca IEX access is unavailable for this account.',provider_rate_limited:'Alpaca rate limit reached. Retry later.',provider_error:'Alpaca returned an error.',provider_unavailable:'Alpaca could not be reached.',invalid_provider_response:'Alpaca returned an invalid response.',unsupported_symbol:'This US symbol is not configured.',no_bars_returned:'No provider bars are available for this symbol.'};
function formatUSDate(value){return value?new Intl.DateTimeFormat('en-US',{dateStyle:'medium',timeStyle:'medium',timeZone:'America/New_York'}).format(new Date(value)):'Unknown time';}
async function refreshUSMarket(request){
  const symbol=document.querySelector('#us-symbol').value||usSymbols[0];
  document.querySelector('#market-label').textContent='US provider status';document.querySelector('#market-session').textContent='Exchange session: unknown';document.querySelector('#market-dot').classList.add('unknown');document.querySelector('#market-dot').classList.remove('closed');document.querySelector('#database').textContent='—';
  try{
    const data=await loadUSMarket(symbol);if(!isCurrentRefresh(request,refreshRequest))return;
    const latest=data.bars?.at(-1),freshness=latest?usBarFreshness(latest.timestamp,data.checked_at):{known:false,ageSeconds:null,fresh:false},age=freshness.ageSeconds,fresh=freshness.fresh;
    if(data.development_fixture)document.querySelector('#market-label').textContent='US development fixture';
    document.querySelector('#us-price').textContent=latest?`${num(latest.close)} USD`:'—';
    document.querySelector('#us-time').textContent=latest?`Latest bar · ${formatUSDate(latest.timestamp)}`:'No current bar';
    document.querySelector('#us-status').textContent=latest?(data.development_fixture?`Development fixture · synthetic one-minute bars · ${data.bars.length} bars · ${age} seconds since latest bar · exchange session unknown`:`Provider bars ${fresh?'current':'stale'} · Alpaca IEX · ${data.bars.length} one-minute bars · ${age} seconds since latest bar · exchange session unknown`):`${usReasonText[data.reason]||'US market data is unavailable.'} Exchange session unknown.`;
    document.querySelector('#overall').textContent=`US market data: ${data.development_fixture?'Development fixture':latest?(fresh?'Available':'Stale'):'Unavailable'}`;
    document.querySelector('#overall').dataset.status=latest?(fresh?'good':'warning'):'error';
    document.querySelector('#updated').textContent=formatUSDate(data.checked_at);
    document.querySelector('#sidebar-status').textContent=`${symbol} · ${data.development_fixture?'Development fixture':latest?(fresh?'Available':'Stale'):'Unavailable'}`;
    document.querySelector('#sidebar-updated').textContent=data.development_fixture?'Synthetic local data only':latest?formatUSDate(latest.timestamp):usReasonText[data.reason]||'No provider data';
    document.querySelector('#sidebar-dot').classList.toggle('is-error',!latest||!fresh);
    document.querySelector('#page-api-status').textContent=data.development_fixture?'Data: Development fixture':latest?(fresh?'Data: Available':'Data: Stale'):`Data: ${usReasonText[data.reason]||'Unavailable'}`;
    const chart=document.querySelector('#us-chart');chart.classList.remove('empty');
    if(latest)usChartController.setRows(data.bars);else usChartController.clear(usReasonText[data.reason]||'No provider data is available.',data.status==='no_data'?'empty':'unavailable');
    document.querySelector('#us-ohlc').replaceChildren(...(latest?['open','high','low','close'].map(key=>metric(key.toUpperCase(),num(latest[key]))):[]));
  }catch(error){if(!isCurrentRefresh(request,refreshRequest))return;const message=usReasonText[error?.payload?.reason]||'Alpaca IEX data could not be loaded.';document.querySelector('#us-price').textContent='—';document.querySelector('#us-time').textContent='No current bar';document.querySelector('#us-status').textContent=`${message} Exchange session unknown.`;usChartController.clear(message,'unavailable');document.querySelector('#us-ohlc').replaceChildren();document.querySelector('#overall').textContent='US market data: unavailable';document.querySelector('#overall').dataset.status='error';document.querySelector('#page-api-status').textContent='Data: unavailable';document.querySelector('#sidebar-status').textContent=`${symbol} · Unavailable`;document.querySelector('#sidebar-dot').classList.add('is-error');}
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
  if(!symbols.length)return;
  const request=++refreshRequest;
  if(currentPage.name==='us-market'){await refreshUSMarket(request);return;}
  if(currentPage.name==='analysis'&&roundMetricsRangeError())return;
  const tradeDate=document.querySelector('#trade-date').value,dateError=document.querySelector('#date-error');
  const interval=document.querySelector('#interval').value,chartPage=['overview','stock'].includes(currentPage.name),dailyRange=chartPage&&interval==='1d';
  const historyStart=document.querySelector('#history-from').value,historyEnd=document.querySelector('#history-to').value;
  const validSelection=dailyRange?validHistoryRange(historyStart,historyEnd):!chartPage&&!['predictions','readiness'].includes(currentPage.name)?true:validTradeDate(tradeDate);
  if(!validSelection){
    if(dailyRange)document.querySelector('#history-error').textContent='Choose an ordered date range of up to 31 days.';
    else dateError.textContent='Select a valid date';
    if(currentPage.name==='overview')document.querySelector('#cards').replaceChildren();
    if(currentPage.name==='stock'){const mount=document.querySelector('#stock-card');disposeChartInteractions(mount);mount.replaceChildren();}
    if(currentPage.name==='predictions')clearPredictionView('Select a valid date');
    if(currentPage.name==='predictions')renderRoundSlots(null,tradeDate,roundSlotsFiltersFromControls());
    if(currentPage.name==='readiness')renderRoundReadiness(null,tradeDate);
    if(currentPage.name==='health'||currentPage.name==='data'){
      const [healthResult]=await settleApis(fetchJson('/api/health'),Promise.resolve(null));
      if(!isCurrentRefresh(request,refreshRequest))return;
      if(healthResult.status==='fulfilled')updateSystemStatus(healthResult.value);else clearHealthStatus();
      document.querySelector('#page-api-status').textContent=`Data status: ${healthResult.status==='fulfilled'?'Available':'Unavailable'} · Invalid date`;
    }else document.querySelector('#page-api-status').textContent='Check the selected date';
    return;
  }
  dateError.textContent='';document.querySelector('#history-error').textContent='';
  const healthRequest=fetchJson('/api/health');
  const sourceMode=document.querySelector('#market-data-source').value;
  if(currentPage.name==='predictions')renderRoundSlots({status:'loading'},tradeDate,roundSlotsFiltersFromControls());
  if(currentPage.name==='readiness')renderRoundReadiness({status:'loading'},tradeDate);
  if(currentPage.name==='analysis'){const mount=document.querySelector('#round-metrics-results');mount.replaceChildren();const note=document.createElement('p');note.className='note';note.textContent='Loading contract metrics…';mount.append(note);}
  const pageRequest=currentPage.name==='overview'?Promise.all(symbols.map(async symbol=>[symbol,await getCandles(symbol,interval,tradeDate,historyStart,historyEnd,undefined,sourceMode).catch(()=>null)])):currentPage.name==='stock'?getCandles(currentPage.symbol,interval,tradeDate,historyStart,historyEnd,undefined,sourceMode).catch(()=>null):currentPage.name==='predictions'?Promise.allSettled([loadRoundSlots(tradeDate,roundSlotsFiltersFromControls()),loadBatchEReplay(),...(document.querySelector('#view-predictions .legacy-archive').open?[loadPredictions(tradeDate),loadPredictionHistory(historyFiltersFromControls())]:[])]):currentPage.name==='readiness'?fetchJson(`/api/rounds?${new URLSearchParams({contract_version:'cn340-two-round-v1',view:'readiness',date:tradeDate})}`):currentPage.name==='analysis'?Promise.allSettled([loadMetrics(roundMetricsFiltersFromControls()),...(document.querySelector('#view-analysis .legacy-archive').open&&!metricsCustomRangePending()?[loadMetrics(metricsFiltersFromControls())]:[])]):Promise.resolve(null);
  const [healthResult,pageResult]=await settleApis(healthRequest,pageRequest);
  if(!isCurrentRefresh(request,refreshRequest))return;
  if(healthResult.status==='fulfilled')updateSystemStatus(healthResult.value);else clearHealthStatus();
  const healthData=healthResult.status==='fulfilled'?healthResult.value:{};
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
    const [roundResult,legacyResult]=pageResult.status==='fulfilled'?pageResult.value:[];
    renderRoundMetrics(roundResult?.status==='fulfilled'?roundResult.value:null);
    if(legacyResult)renderCurrentMetricsResult(request,legacyResult);
  }
  if(currentPage.name==='readiness')renderRoundReadiness(pageResult.status==='fulfilled'?pageResult.value:null,tradeDate);
  let pageStatus=pageResult.status==='fulfilled'?'OK':'unavailable';
  if(['analysis','predictions'].includes(currentPage.name)&&pageResult.status==='fulfilled')pageStatus=pageResult.value[0]?.status==='fulfilled'?(pageResult.value[0].value.status||'unavailable'):'unavailable';
  if(currentPage.name==='readiness'&&pageResult.status==='fulfilled')pageStatus=pageResult.value.status||'unavailable';
  if(['overview','stock'].includes(currentPage.name)&&pageResult.status==='fulfilled'){
    const selector=currentPage.name==='overview'?'.summary-content':'#stock-card .chart',states=[...document.querySelectorAll(selector)].map(node=>node.dataset.apiStatus);
    pageStatus=states.length&&states.every(state=>state==='ok')?'OK':states.some(state=>state==='ok')?'partial':states.length&&states.every(state=>state==='empty')?'no price data':'unavailable';
  }
  if(currentPage.name==='health'||currentPage.name==='data'){
    pageStatus=healthResult.status==='fulfilled'?healthResult.value.status:'unavailable';
    document.querySelector('#page-api-status').textContent=`Data: ${healthStatusThai(pageStatus)}`;
  }else{
    const available=pageStatus==='OK'||pageStatus==='ok'||pageStatus==='available';
    document.querySelector('#page-api-status').textContent=`Data: ${available?'Available':pageStatus==='partial'?'Partial':pageStatus==='no price data'?'No price data':'Unavailable'}`;
  }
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
document.querySelector('#us-symbol').addEventListener('change',()=>refresh());
for(const id of ['round-slot-symbol','round-slot-task','round-slot-round'])document.querySelector(`#${id}`).addEventListener('change',()=>refresh());
const roundMetricsWindow=document.querySelector('#round-metrics-window');
document.querySelector('#round-metrics-from').max=todayThai();document.querySelector('#round-metrics-to').max=todayThai();
document.querySelector('#round-metrics-from').disabled=true;document.querySelector('#round-metrics-to').disabled=true;
roundMetricsWindow.addEventListener('change',()=>{document.querySelector('#round-metrics-from').disabled=roundMetricsWindow.value!=='custom';document.querySelector('#round-metrics-to').disabled=roundMetricsWindow.value!=='custom';document.querySelector('#round-metrics-range-error').textContent='';refresh();});
for(const id of ['round-metrics-from','round-metrics-to','round-metrics-symbol','round-metrics-task','round-metrics-round'])document.querySelector(`#${id}`).addEventListener('change',()=>refresh());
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
    const catalog=await loadCapabilities();
    symbols=(catalog.symbols||[]).filter(item=>item.quote_configured).map(item=>item.symbol);
    predictionSymbols=catalog.prediction_targets||[];researchPeerSymbols=catalog.research_peer_symbols||[];
    tasks=catalog.prediction_tasks||[];horizons=catalog.prediction_horizons||[];
    predictionReleases=catalog.prediction_releases||[];renderReadiness(predictionReleases);
    usSymbols=catalog.us_market?.symbols||[];
    document.querySelector('#us-symbol').replaceChildren(...usSymbols.map(symbol=>new Option(symbol,symbol)));
    document.querySelector('#us-status').textContent=catalog.us_market?.configured?'Checking Alpaca IEX…':'Alpaca API credentials are not configured.';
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
    document.querySelector('#us-symbol').replaceChildren(new Option('Unavailable',''));document.querySelector('#us-status').textContent='US market data is unavailable because dashboard configuration could not be loaded.';document.querySelector('#us-time').textContent='No current bar';usChartController.clear('US market data is unavailable.','unavailable');
    for(const id of ['#health-service','#health-database','#health-session'])document.querySelector(id).textContent='Unknown';
    document.querySelector('#market-label').textContent='Market status unavailable';document.querySelector('#market-session').textContent='Exchange session unknown';document.querySelector('#market-dot').classList.add('unknown');
    for(const [id,message] of [['#health-cards','Feed status is unavailable until the symbol catalog loads.'],['#data-cards','Data coverage is unavailable until the symbol catalog loads.']]){const empty=document.createElement('p');empty.className='empty-state';empty.textContent=message;document.querySelector(id).replaceChildren(empty);}
  }finally{catalogLoading=false;}
}
applyRoute();
initializeCatalog();
