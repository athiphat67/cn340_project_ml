async function fetchJson(url,fetcher=fetch){const response=await fetcher(url,{cache:'no-store'});if(!response.ok)throw Error('API unavailable');return response.json();}
async function settleApis(healthRequest,pageRequest){return Promise.allSettled([healthRequest,pageRequest]);}
function isCurrentRefresh(request,current){return request===current;}
function validTradeDate(value){if(!/^\d{4}-\d{2}-\d{2}$/.test(value)||Number.isNaN(Date.parse(`${value}T00:00:00`)))return false;return new Date(`${value}T00:00:00Z`).toISOString().slice(0,10)===value;}
function validHistoryRange(start,end){if(!validTradeDate(start)||!validTradeDate(end))return false;const days=(Date.parse(`${end}T00:00:00Z`)-Date.parse(`${start}T00:00:00Z`))/86400000;return days>=0&&days<=30;}
function filterPredictionSlots(slots,filters){return slots.filter(slot=>(!filters.symbol||slot.symbol===filters.symbol)&&(!filters.task||slot.task===filters.task)&&(!filters.horizon||slot.horizon===filters.horizon)&&(!filters.state||slot.states.includes(filters.state))&&(!filters.source||slot.sources.includes(filters.source)));}
function predictionStateOptions(states,selected){const options=[...new Set(states)].sort();if(selected&&!options.includes(selected))options.push(selected);return options;}
function healthStatusRows(data,symbols){return symbols.map(symbol=>{const info=data.symbols?.[symbol]||{};return {symbol,source:data.source||null,status:info.status??null,last_source_data_time:info.last_source_data_time??null,last_observation_time:info.last_observation_time??null,last_successful_received_time:info.last_successful_received_time??null,last_complete_bar_end:info.last_complete_bar_end??null,latency_ms:info.latency_ms??null,data_delay_seconds:info.data_delay_seconds??null,candle_ready:info.candle_ready??null,latestRecordedError:info.error??null,candles:Object.fromEntries(['5m','10m','30m'].map(interval=>{const candle=info.candles?.[interval];return [interval,candle?{known:true,available:candle.available??null,health:candle.health??null,expected_observations:candle.expected_observations??null,actual_observations:candle.actual_observations??null,missing_observations:candle.missing_observations??null,coverage_ratio:candle.coverage_ratio??null,quality_flags:candle.quality_flags??null,last_candle_bar_end:candle.last_candle_bar_end??null,last_complete_bar_end:candle.last_complete_bar_end??null}:{known:false}]}))}});}
async function getCandles(symbol,interval,tradeDate,rangeStart=tradeDate,rangeEnd=tradeDate,fetcher=fetch){
  if(interval==='1d'){
    if(!['ADVANC','KBANK'].includes(symbol))return [];
    if(!validHistoryRange(rangeStart,rangeEnd))throw Error('Invalid daily history range');
    const query=new URLSearchParams({symbol,interval,source:'set_web_daily',from:rangeStart,to:rangeEnd,limit:'31'});
    const data=await fetchJson(`/api/candles?${query}`,fetcher);
    return (data.candles||[]).map(row=>({...row,timestamp:`${row.trade_date}T00:00:00+07:00`}));
  }
  const query=new URLSearchParams({symbol,interval,source:'settrade_web',date:tradeDate,limit:'500'});
  const data=await fetchJson(`/api/candles?${query}`,fetcher),rows=data.candles||[];
  return interval==='1m'?rows.map(c=>({...c,open:c.price,high:c.price,low:c.price,close:c.price,timestamp:c.observation_time})):rows;
}
async function loadPredictions(tradeDate){
  const query=new URLSearchParams({origin_date:tradeDate});const source=document.querySelector('#prediction-source').value;if(source)query.set('source',source);
  const data=await fetchJson(`/api/predictions?${query}`);data.predictions=(data.predictions||[]).sort((a,b)=>a.symbol.localeCompare(b.symbol)||a.prediction_type.localeCompare(b.prediction_type)||a.task.localeCompare(b.task)||String(a.source).localeCompare(String(b.source)));return data;
}

export { fetchJson, getCandles, loadPredictions, settleApis, validTradeDate, validHistoryRange, isCurrentRefresh, filterPredictionSlots, predictionStateOptions, healthStatusRows };
