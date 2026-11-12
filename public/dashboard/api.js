import { getDevelopmentFixture } from './dev_fixtures.js';
import { reviewDeployment } from './deploy_config.js';

function developmentFixturesEnabled(){
  return typeof window!=='undefined'
    && ['localhost','127.0.0.1','::1'].includes(window.location.hostname)
    && new URLSearchParams(window.location.search).get('dev-fixtures')==='1';
}
async function fetchJson(url,fetcher=fetch,timeoutMs=12000){
  if(developmentFixturesEnabled()){
    const fixture=getDevelopmentFixture(url);
    if(fixture)return fixture;
  }
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs);
  try{
    const response=await fetcher(url,{cache:'no-store',signal:controller.signal});let payload;
    try{payload=await response.json();}catch(_){payload=null;}
    if(!response.ok){const error=Error('API unavailable');error.payload=payload;error.status=response.status;throw error;}
    if(payload==null)throw Error('API returned invalid JSON');return payload;
  }catch(error){if(error?.name==='AbortError')throw Error('Request timed out');throw error;}
  finally{clearTimeout(timer);}
}
async function settleApis(healthRequest,pageRequest){return Promise.allSettled([healthRequest,pageRequest]);}
function isCurrentRefresh(request,current){return request===current;}
function validTradeDate(value){if(!/^\d{4}-\d{2}-\d{2}$/.test(value)||Number.isNaN(Date.parse(`${value}T00:00:00`)))return false;return new Date(`${value}T00:00:00Z`).toISOString().slice(0,10)===value;}
function validHistoryRange(start,end){if(!validTradeDate(start)||!validTradeDate(end))return false;const days=(Date.parse(`${end}T00:00:00Z`)-Date.parse(`${start}T00:00:00Z`))/86400000;return days>=0&&days<=30;}
function filterPredictionSlots(slots,filters){return slots.filter(slot=>(!filters.symbol||slot.symbol===filters.symbol)&&(!filters.task||slot.task===filters.task)&&(!filters.horizon||slot.horizon===filters.horizon)&&(!filters.state||slot.states.includes(filters.state))&&(!filters.source||slot.sources.includes(filters.source)));}
function predictionStateOptions(states,selected){const options=[...new Set(states)].sort();if(selected&&!options.includes(selected))options.push(selected);return options;}
function healthStatusRows(data,symbols){return symbols.map(symbol=>{const info=data.symbols?.[symbol]||{};return {symbol,source:info.source||data.source||null,status:info.status??null,last_source_data_time:info.last_source_data_time??null,last_observation_time:info.last_observation_time??null,last_successful_received_time:info.last_successful_received_time??null,last_complete_bar_end:info.last_complete_bar_end??null,latency_ms:info.latency_ms??null,data_delay_seconds:info.data_delay_seconds??null,candle_ready:info.candle_ready??null,latestRecordedError:info.error??null,candles:Object.fromEntries(['5m','10m','15m','30m'].map(interval=>{const candle=info.candles?.[interval];return [interval,candle?{known:true,available:candle.available??null,health:candle.health??null,expected_observations:candle.expected_observations??null,actual_observations:candle.actual_observations??null,missing_observations:candle.missing_observations??null,coverage_ratio:candle.coverage_ratio??null,quality_flags:candle.quality_flags??null,last_candle_bar_end:candle.last_candle_bar_end??null,last_complete_bar_end:candle.last_complete_bar_end??null}:{known:false}]}))}});}
async function getCandles(symbol,interval,tradeDate,rangeStart=tradeDate,rangeEnd=tradeDate,fetcher=fetch,source='auto'){
  if(reviewDeployment){
    const query=new URLSearchParams({symbol,interval:interval==='1d'?'1d':'1m',limit:'500'});
    if(interval==='1d'){query.set('market_from',rangeStart);query.set('market_through',rangeEnd);}
    else query.set('market_date',tradeDate);
    const data=await fetchJson(`/api/review?${query}`,fetcher);
    return (data.candles||[]).map(row=>({...row,timestamp:row.timestamp||`${row.trade_date}T00:00:00+07:00`}));
  }
  if(interval==='1d'){
    if(!['ADVANC','KBANK'].includes(symbol))return [];
    if(!validHistoryRange(rangeStart,rangeEnd))throw Error('Invalid daily history range');
    const query=new URLSearchParams({symbol,interval,source:'set_web_daily',from:rangeStart,to:rangeEnd,limit:'31'});
    const data=await fetchJson(`/api/candles?${query}`,fetcher);
    return (data.candles||[]).map(row=>({...row,timestamp:`${row.trade_date}T00:00:00+07:00`}));
  }
  const selectedSource=['auto','yahoo_chart_1m','settrade_web'].includes(source)?source:'auto';
  const query=new URLSearchParams({symbol,interval,source:selectedSource,date:tradeDate,limit:'500'});
  const data=await fetchJson(`/api/candles?${query}`,fetcher),rows=data.candles||[];
  return rows.map(c=>({...c,source:c.source||data.source,data_kind:c.data_kind||data.data_kind,timestamp:c.timestamp||c.observation_time}));
}
async function loadReview(from,through,fetcher=fetch){
  const query=new URLSearchParams({from,through});
  return fetchJson(`/api/review?${query}`,fetcher);
}
async function loadCapabilities(){return fetchJson('/api/capabilities');}
const usMarketRequests=new Map();
async function loadUSMarket(symbol,fetcher=fetch,clock=Date.now){const cached=usMarketRequests.get(symbol);if(cached&&cached.expires>clock())return cached.promise;const query=new URLSearchParams({symbol});const entry={expires:Infinity,promise:null};entry.promise=fetchJson(`/api/us_market?${query}`,fetcher).then(data=>{entry.expires=clock()+55000;return data;}).catch(error=>{usMarketRequests.delete(symbol);throw error;});usMarketRequests.set(symbol,entry);return entry.promise;}
function metricsQuery(filters={}){
  const query=new URLSearchParams(),period=filters.period||'all_time';
  if(['7','30','90'].includes(period))query.set('days',period);
  else if(period==='custom'){
    if(!validTradeDate(filters.from)||!validTradeDate(filters.to)||filters.from>filters.to)throw Error('Invalid metrics date range');
    query.set('from',filters.from);query.set('to',filters.to);
  }else if(period!=='all_time')throw Error('Invalid metrics period');
  if(filters.contract_version){
    query.set('contract_version',filters.contract_version);
    for(const key of ['task','symbol','round'])if(filters[key])query.set(key,filters[key]);
  }else{
    for(const key of ['task','symbol','horizon','scope','model','source'])if(filters[key])query.set(key,filters[key]);
    query.set('include_fallback',String(filters.include_fallback===true));
    query.set('include_degraded',String(filters.include_degraded===true));
    query.set('page',String(filters.page||1));query.set('page_size',String(filters.page_size||100));
  }
  return query;
}
async function loadMetrics(filters={},fetcher=fetch){
  const options=typeof filters==='string'?{period:filters}:filters;
  return fetchJson(`/api/metrics?${metricsQuery(options)}`,fetcher);
}
async function loadRoundSlots(tradeDate,filters={},fetcher=fetch){
  if(!validTradeDate(tradeDate))throw Error('Invalid trading date');
  const query=new URLSearchParams({contract_version:'cn340-two-round-v1',view:'slots',date:tradeDate});
  for(const key of ['symbol','task','round'])if(filters[key])query.set(key,filters[key]);
  return fetchJson(`/api/rounds?${query}`,fetcher);
}
async function loadBatchEReplay(fetcher=fetch){return fetchJson('/api/batch_e_replay',fetcher);}
async function loadPredictions(tradeDate){
  const query=new URLSearchParams({origin_date:tradeDate});const source=document.querySelector('#prediction-source').value;if(source)query.set('source',source);
  const data=await fetchJson(`/api/predictions?${query}`);data.predictions=(data.predictions||[]).sort((a,b)=>a.symbol.localeCompare(b.symbol)||a.prediction_type.localeCompare(b.prediction_type)||a.task.localeCompare(b.task)||String(a.source).localeCompare(String(b.source)));return data;
}
async function loadPredictionHistory(filters={},fetcher=fetch){
  const query=new URLSearchParams({view:'history',page:String(filters.page||1),page_size:'50',sort:filters.sort||'desc'});
  for(const key of ['source','symbol','task','prediction_type','model_version','prediction_source','status','issued_from','issued_to'])if(filters[key])query.set(key,filters[key]);
  return fetchJson(`/api/predictions?${query}`,fetcher);
}

export { fetchJson, getCandles, loadPredictions, loadPredictionHistory, loadCapabilities, loadUSMarket, loadMetrics, loadRoundSlots, loadBatchEReplay, loadReview, metricsQuery, settleApis, validTradeDate, validHistoryRange, isCurrentRefresh, filterPredictionSlots, predictionStateOptions, healthStatusRows };
