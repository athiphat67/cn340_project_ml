import { text, num, thaiDate, todayThai, statusThai } from './format.js';
import { drawChart, resetLatest, hoverIndex, shouldRedrawChart } from './charts.js';
import { fetchJson, getCandles, loadPredictions, settleApis, validTradeDate, validHistoryRange, isCurrentRefresh, filterPredictionSlots, predictionStateOptions, healthStatusRows } from './api.js';
import { loadDemo } from './demo.js';
const symbols=['ADVANC','KBANK'];
const predictionSymbols=['ADVANC','KBANK'],tasks=['task1','task2','task3'],horizons=['intraday','next_day'];
const fields=[['ข้อมูลต้นทางล่าสุด','last_source_data_time',true],['นาที observation','last_observation_time',true],['รับข้อมูลล่าสุด','last_successful_received_time',true],['Latency','latency_ms',false,' ms'],['Data delay','data_delay_seconds',false,' s'],['พร้อมสร้างแท่ง','candle_ready']];
const chartViews=new Map();
let predictionData=null,predictionDate=null;
function metric(label,value){const box=document.createElement('div');box.className='metric';box.innerHTML=`<span>${label}</span><strong>${value}</strong>`;return box;}
function showPredictions(data,tradeDate){
  const selectedSource=document.querySelector('#prediction-source').value,rows=(data.predictions||[]).filter(row=>!selectedSource||row.source===selectedSource);
  const node=document.querySelector('#predictions');node.replaceChildren();
  document.querySelector('#prediction-state').textContent=`${rows.length} persisted prediction records · 12 logical slots · baseline/fallback แยกจาก peer model`;
  const manifests=(data.slot_manifest||[]).map(manifest=>({...manifest,slots:(manifest.slots||[]).filter(slot=>slot.origin_trade_date===tradeDate)})).filter(manifest=>manifest.slots.length&&(!selectedSource||manifest.source===selectedSource));
  const slots=manifests.flatMap(manifest=>manifest.slots.map(slot=>({...slot,manifest_source:manifest.source,schedule_applicable:manifest.schedule_applicable})));
  const sourceLabel=[...new Set(manifests.map(manifest=>manifest.schedule_applicable?`${manifest.source} scheduled slots`:`${manifest.source||'source'} observation only · no scheduled obligation`))].join(' · ');
  const observed=data.slot_manifest_observed_at,age=observed?Date.now()-Date.parse(observed):Infinity,slotNode=document.querySelector('#slot-state');
  const manifestNotes=data.slot_manifest_notes?.length?` · manifest notes: ${data.slot_manifest_notes.join(', ')}`:'';
  if(!slots.length)slotNode.textContent=`สถานะช่องผลลัพธ์: UNKNOWN · ${sourceLabel||'ไม่มี manifest สำหรับวันที่เลือก'}${manifestNotes}`;
  else if(!Number.isFinite(age)||age>180000)slotNode.textContent=`สถานะช่องผลลัพธ์: STALE · ${sourceLabel} · manifest ณ ${text(observed,true)}${manifestNotes}`;
  else{const counts={};for(const slot of slots)counts[slot.state]=(counts[slot.state]||0)+1;slotNode.textContent=`${sourceLabel} · สถานะช่องผลลัพธ์ (${slots.length} ช่อง): ${Object.entries(counts).map(([state,count])=>`${state} ${count}`).join(' · ')} · ตรวจเมื่อ ${text(observed,true)}${counts.MISSED?' · MISSED คือไม่พบแถว ไม่ยืนยันว่า scheduler ทำงาน':''}${manifestNotes}`;}
  const stale=!Number.isFinite(age)||age>180000;
  predictionData=data;predictionDate=tradeDate;
  const allSlots=[];
  for(const symbol of predictionSymbols)for(const task of tasks)for(const horizon of horizons){
    const matches=item=>item.symbol===symbol&&item.task===task&&item.prediction_horizon===horizon&&item.origin_trade_date===tradeDate;
    const saved=rows.filter(matches),manifestSlot=slots.find(item=>matches(item)&&item.schedule_applicable)||slots.find(matches),slotState=stale&&manifestSlot?'STALE':manifestSlot?.state||'UNKNOWN';
    allSlots.push({symbol,task,horizon,saved,manifestSlot,states:[slotState,...saved.map(row=>row.status||'UNKNOWN'),saved.length?'PRESENT':'NO_RECORD'],sources:[...new Set([...saved.map(row=>row.source),manifestSlot?.manifest_source].filter(Boolean))]});
  }
  const stateSelect=document.querySelector('#prediction-state-filter'),selectedState=stateSelect.value,stateOptions=predictionStateOptions(allSlots.flatMap(slot=>slot.states),selectedState);
  stateSelect.replaceChildren(new Option('ทุกสถานะ',''),...stateOptions.map(state=>new Option(state,state)));
  stateSelect.value=selectedState;
  const visibleSlots=filterPredictionSlots(allSlots,{symbol:document.querySelector('#prediction-symbol-filter').value,task:document.querySelector('#prediction-task-filter').value,horizon:document.querySelector('#prediction-horizon-filter').value,state:stateSelect.value,source:selectedSource});
  const outcomeState=document.querySelector('#outcome-state');
  outcomeState.textContent='Outcome / actual close: UNKNOWN · Accuracy: UNKNOWN · ไม่มี verified daily-outcome read API/source; ไม่คำนวณ metric';
  for(const logicalSlot of visibleSlots){
    const {symbol,task,horizon,saved,manifestSlot}=logicalSlot,card=document.createElement('article');card.className='prediction-item';
    const title=document.createElement('strong');title.textContent=`${symbol} · ${task} · ${horizon==='next_day'?'วันถัดไป':'วันนี้'}`;card.append(title);
    const slotState=document.createElement('small');slotState.textContent=`Slot: ${stale&&manifestSlot?'STALE':manifestSlot?.state||'UNKNOWN'}${manifestSlot?.schedule_applicable===false?' · unscheduled source':''}`;card.append(slotState);
    if(!saved.length){const missing=document.createElement('small');missing.textContent='Prediction record: not present';card.append(missing);}
    for(const row of saved){
      const audit=row.prediction_audit||{},details=row.input_quality_details||{};
      const result=document.createElement('div');result.className='prediction-result';
      const output=document.createElement('span');output.textContent=`${row.display_kind||'UNKNOWN'} · ${row.prediction_label??num(row.prediction_value)} · ${row.status||'UNKNOWN'}`;
      const provenance=document.createElement('small');provenance.textContent=`source ${row.source||'unknown'} · ${details.execution_mode||'mode unknown'} · run ${details.run_id||'unknown'} · ${row.model_version||'version unknown'}`;
      const quality=document.createElement('small');quality.textContent=`input ${row.input_quality||'unknown'} · ${details.reason||details.feature_snapshot_error||'quality detail unavailable'} · audit ${audit.quality_status||'unknown'} · fallback ${audit.fallback_used??'unknown'} · ${row.real_model_accuracy_eligible?'input gate eligible':'input gate not eligible'}`;
      const timing=document.createElement('small');timing.textContent=`origin ${row.origin_trade_date||'unknown'} → target ${row.target_trade_date||'unknown'} · cutoff ${text(row.feature_cutoff,true)} · issued ${text(row.generated_at,true)} · deadline ${text(row.deadline_at,true)} · database created ${text(row.created_at,true)} · ${row.persisted_before_deadline===true?'persisted before deadline':row.persisted_before_deadline===false?'persisted late':'persistence time unknown'}`;
      result.append(output,provenance,quality,timing);if(audit.fallback_reason){const reason=document.createElement('small');reason.textContent=`fallback reason: ${audit.fallback_reason}`;result.append(reason);}card.append(result);
    }
    const outcome=document.createElement('small');outcome.textContent='Outcome / accuracy: UNKNOWN · no verified daily close source';card.append(outcome);node.append(card);
  }
  document.querySelector('#prediction-state').textContent=visibleSlots.length?`${rows.length} persisted prediction records · showing ${visibleSlots.length} of 12 logical slots`:'ไม่มี logical slots ที่ตรงกับตัวกรอง';
}
function showPredictionLoading(tradeDate){predictionData=null;predictionDate=tradeDate;document.querySelector('#predictions').replaceChildren();document.querySelector('#prediction-state').textContent=`กำลังโหลด prediction และ slot manifest สำหรับ ${tradeDate}…`;document.querySelector('#slot-state').textContent='กำลังโหลด manifest…';document.querySelector('#outcome-state').textContent='Outcome / actual close: UNKNOWN · Accuracy: UNKNOWN · ไม่มี verified outcome source';}
function clearPredictionView(reason){
  predictionData=null;
  document.querySelector('#predictions').replaceChildren();
  document.querySelector('#prediction-state').textContent=`Prediction records unavailable · ${reason} · previous results cleared`;
  document.querySelector('#slot-state').textContent=`Slot status: UNKNOWN · ${reason}`;
  document.querySelector('#outcome-state').textContent='Outcome / actual close: UNKNOWN · Accuracy: UNKNOWN · no verified outcome source';
}
async function buildCard(symbol,health,interval,tradeDate,loadedRows,historyStart,historyEnd){
  const card=document.createElement('section');card.className='card';
  const daily=interval==='1d',rangeKey=daily?`${historyStart}:${historyEnd}`:tradeDate,rangeLabel=daily?`${historyStart} → ${historyEnd}`:thaiDate(tradeDate);
  const head=document.createElement('div');head.className='card-head';head.innerHTML=`<div><div class="symbol-label">SET equity</div><h2>${symbol}</h2><a class="card-link" href="#/stock/${symbol}">ดูหุ้นรายตัว ↗</a></div><span class="badge ${daily?'MARKET_CLOSED':health.status||'ERROR'}">${daily?'ประวัติรายวัน':statusThai(health.status)}</span>`;card.append(head);
  const wrap=document.createElement('div');wrap.className='chart-wrap';const title=document.createElement('div');title.className='chart-title';title.innerHTML=`<strong>${daily?'SET official EOD · 1d':interval==='1m'?'Settrade snapshot · 1m':`Settrade polling · ${interval}`}</strong><span class="muted">${rangeLabel}</span>`;wrap.append(title);const tools=document.createElement('div');tools.className='chart-tools';const chart=document.createElement('div');chart.className='chart';const viewKey=`${symbol}:${interval}:${rangeKey}`,view=chartViews.get(viewKey)||{start:0,count:0,zoom:1,zoomed:false,followLatest:true};chartViews.set(viewKey,view);const redraw=rows=>drawChart(chart,rows,interval,tradeDate,view);const candles=[];if(typeof ResizeObserver!=='undefined'){chart.resizeObserver=new ResizeObserver(()=>{if(chart.clientWidth&&shouldRedrawChart(chart.dataset.apiStatus))redraw(candles);});chart.resizeObserver.observe(chart);}for(const [label,factor] of [['−',1.25],['+',.8]]){const button=document.createElement('button');button.type='button';button.textContent=label;button.setAttribute('aria-label',factor>1?'ซูมออก':'ซูมเข้า');button.addEventListener('click',()=>{const total=candles.length;if(!total)return;if(total===1){view.zoom=Math.min(20,Math.max(1,(view.zoom||1)/factor));}else{const following=view.followLatest!==false,next=Math.min(total,Math.max(Math.min(8,total),Math.round(view.count*factor))),middle=view.start+view.count/2;view.zoomed=next<total;view.count=next;if(following)view.start=total-next;else view.start=Math.max(0,Math.min(total-next,Math.round(middle-next/2)));}redraw(candles);});tools.append(button);}const reset=document.createElement('button');reset.type='button';reset.textContent='รีเซ็ต';reset.addEventListener('click',()=>{resetLatest(view,candles.length);redraw(candles);});tools.append(reset);const hint=document.createElement('span');hint.className='chart-hint';hint.textContent='ล้อเมาส์: ซูม · ลาก: เลื่อน';tools.append(hint);wrap.append(tools,chart);card.append(wrap);
  chart.addEventListener('wheel',event=>{event.preventDefault();const total=candles.length;if(!total)return;if(total===1){view.zoom=Math.min(20,Math.max(1,(view.zoom||1)*(event.deltaY<0?1.25:.8)));}else{const ratio=Math.max(0,Math.min(1,(event.clientX-chart.getBoundingClientRect().left)/chart.clientWidth)),following=view.followLatest!==false&&ratio>=.95,anchor=view.start+view.count*ratio,next=Math.min(total,Math.max(Math.min(8,total),Math.round(view.count*(event.deltaY<0?.8:1.25))));view.followLatest=following;view.zoomed=next<total;view.count=next;view.start=following?total-next:Math.max(0,Math.min(total-next,Math.round(anchor-ratio*next)));}redraw(candles);},{passive:false});let dragX=0,dragY=0,dragStart=0,dragCenter=0;chart.addEventListener('pointerdown',event=>{if(!event.target.closest('svg'))return;chart.setPointerCapture(event.pointerId);view.followLatest=false;dragX=event.clientX;dragY=event.clientY;dragStart=view.start;const prices=candles.flatMap(c=>[+c.high,+c.low]);dragCenter=view.yCenter??(Math.max(...prices)+Math.min(...prices))/2;chart.querySelector('svg')?.classList.add('dragging');});const hover=document.createElement('div');hover.className='chart-hover';hover.hidden=true;wrap.append(hover);chart.addEventListener('pointermove',event=>{if(chart.hasPointerCapture(event.pointerId)){if(candles.length===1){const prices=candles.flatMap(c=>[+c.high,+c.low]),base=Math.max(...prices)-Math.min(...prices)||Math.max(Math.max(...prices)*.01,1);view.yCenter=dragCenter+(event.clientY-dragY)/chart.clientHeight*(base*1.16/(view.zoom||1));}else{const delta=event.clientX-dragX,step=chart.clientWidth/view.count;view.start=Math.max(0,Math.min(candles.length-view.count,dragStart-Math.round(delta/step)));}redraw(candles);chart.querySelector('svg')?.classList.add('dragging');return;}if(!candles.length||!event.target.closest('svg'))return;const svg=chart.querySelector('svg'),svgRect=svg?.getBoundingClientRect();if(!svgRect)return;const index=hoverIndex(event.clientX,svgRect.left,svgRect.width,svg.viewBox.baseVal.width,Number(svg.dataset.plotLeft),Number(svg.dataset.plotRight),view.start,view.count,candles.length),candle=candles[index];if(!candle)return;hover.textContent=`${candle.trade_date||text(candle.timestamp||candle.observation_time,true)}   O ${num(candle.open)}   H ${num(candle.high)}   L ${num(candle.low)}   C ${num(candle.close)}`;hover.hidden=false;});chart.addEventListener('pointerleave',()=>{hover.hidden=true;});const endDrag=event=>{if(chart.hasPointerCapture(event.pointerId))chart.releasePointerCapture(event.pointerId);chart.querySelector('svg')?.classList.remove('dragging');};chart.addEventListener('pointerup',endDrag);chart.addEventListener('pointercancel',endDrag);
  try{const loaded=loadedRows===undefined?await getCandles(symbol,interval,tradeDate,historyStart,historyEnd):loadedRows;if(loaded===null)throw Error();chart.dataset.apiStatus='ok';candles.push(...loaded);redraw(candles);}catch(_){chart.dataset.apiStatus='unavailable';chart.className='chart empty';chart.textContent='ไม่สามารถโหลดกราฟได้';}
  if(daily&&!['ADVANC','KBANK'].includes(symbol)){chart.className='chart empty';chart.textContent='Daily EOD history is configured for ADVANC and KBANK only.';}
  const latest=candles[candles.length-1];const quote=document.createElement('div');quote.className='quote';quote.innerHTML=`<div class="price">${num(latest?.close)}</div><div class="quote-time">${daily?'ราคาปิดล่าสุดในช่วงที่เลือก':'ราคาล่าสุดของวันที่เลือก'}<br>${daily?(latest?.trade_date||'—'):text(latest?.timestamp,true)}</div>`;card.insertBefore(quote,wrap);
  const ohlc=document.createElement('div');ohlc.className='ohlc';[['Open',latest?.open],['High',latest?.high],['Low',latest?.low],['Close',latest?.close]].forEach(([label,value])=>ohlc.append(metric(label,num(value))));card.append(ohlc);
  if(daily){const provenance=document.createElement('p');provenance.className='note';provenance.textContent=`set_web_daily · ${candles.length} วัน · นำเข้าล่าสุด ${text(latest?.retrieved_at,true)} · สถานะ snapshot สดดูที่หน้า Health`;card.append(provenance);return card;}
  const healthBox=document.createElement('div');healthBox.className='health';const list=document.createElement('dl');for(const [label,key,date,suffix] of fields){const dt=document.createElement('dt');dt.textContent=label;const dd=document.createElement('dd');dd.textContent=text(health[key],date,suffix);list.append(dt,dd);}healthBox.append(list);const candlesBox=document.createElement('div');candlesBox.className='candles';const candlesTitle=document.createElement('div');candlesTitle.className='candles-title';candlesTitle.textContent='แท่งเทียนล่าสุดที่สมบูรณ์';candlesBox.append(candlesTitle);for(const item of ['5m','10m','30m']){const row=document.createElement('div');row.className='row';const info=health.candles?.[item]||{};const label=document.createElement('span');label.textContent=item;const quality=document.createElement('span');quality.className=info.available&&info.health==='healthy'?'ready':'missing';quality.textContent=info.available?`${info.health||'unknown'} · ${info.actual_observations??'?'}/${info.expected_observations??'?'} · ${(info.quality_flags||[]).join(', ')||'quality flags unavailable'} · ${text(info.last_candle_bar_end,true)}`:'missing';row.append(label,quality);candlesBox.append(row);}healthBox.append(candlesBox);if(health.error){const err=document.createElement('div');err.className='note';err.textContent=`ข้อผิดพลาดล่าสุด: ${health.error}`;healthBox.append(err);}card.append(healthBox);return card;
}
function buildSparkline(rows){
  const points=rows.slice(-36).map(row=>Number(row.close)).filter(Number.isFinite);
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 240 56');svg.setAttribute('role','img');svg.setAttribute('aria-label','แนวโน้มราคาล่าสุด');
  if(points.length<2)return svg;
  const min=Math.min(...points),span=Math.max(...points)-min||1;
  const path=document.createElementNS(svg.namespaceURI,'polyline');
  path.setAttribute('points',points.map((value,index)=>`${index/(points.length-1)*236+2},${50-(value-min)/span*44}`).join(' '));
  path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','2.5');path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');svg.append(path);return svg;
}

async function buildOverviewCard(symbol,health,interval,tradeDate,loadedRows,historyStart,historyEnd){
  const card=document.createElement('article');card.className='summary-card';
  const head=document.createElement('div');head.className='summary-head';
  const identity=document.createElement('div');const label=document.createElement('span');label.className='symbol-label';label.textContent='SET equity';
  const title=document.createElement('h3');title.textContent=symbol;identity.append(label,title);
  const badge=document.createElement('span');badge.className=`badge ${interval==='1d'?'MARKET_CLOSED':health.status||'ERROR'}`;badge.textContent=interval==='1d'?'ประวัติรายวัน':statusThai(health.status);head.append(identity,badge);
  const content=document.createElement('div');content.className='summary-content';
  try{
    const rows=loadedRows===undefined?await getCandles(symbol,interval,tradeDate,historyStart,historyEnd):loadedRows;if(rows===null)throw Error();const latest=rows.at(-1);content.dataset.apiStatus='ok';
    const price=document.createElement('strong');price.className='summary-price';price.textContent=num(latest?.close);
    const time=document.createElement('span');time.className='summary-time';time.textContent=latest?`${interval==='1d'?'SET EOD':'อัปเดต'} ${latest.trade_date||text(latest.timestamp||latest.observation_time,true)}`:interval==='1d'&&!['ADVANC','KBANK'].includes(symbol)?'ไม่มี daily EOD สำหรับหุ้นนี้':'ยังไม่มีข้อมูลราคาสำหรับวันที่เลือก';
    const spark=buildSparkline(rows);spark.classList.add('summary-sparkline');
    const intervalLabel=document.createElement('small');intervalLabel.className='muted';intervalLabel.textContent=`${interval} · ${rows.length} จุดข้อมูล`;
    content.append(price,time,spark,intervalLabel);
  }catch(_){
    content.dataset.apiStatus='unavailable';
    const unavailable=document.createElement('p');unavailable.className='summary-unavailable';unavailable.textContent='โหลดข้อมูลราคาไม่ได้';content.append(unavailable);
  }
  const link=document.createElement('a');link.className='summary-link';link.href=`#/stock/${symbol}`;link.textContent='เปิดกราฟรายตัว ↗';card.append(head,content,link);return card;
}

const pageInfo={
  overview:{title:'ภาพรวม',subtitle:'ภาพรวมข้อมูลราคาและสถานะหุ้นที่ติดตาม'},
  stock:{title:'หุ้นรายตัว',subtitle:'กราฟราคาและรายละเอียดข้อมูลของหุ้นที่เลือก'},
  predictions:{title:'Predict log',subtitle:'บันทึกผลและสถานะของ prediction slots'},
  analysis:{title:'Analysis',subtitle:'Metrics จะพร้อมเมื่อมี outcome ที่ตรวจสอบแหล่งที่มาได้'},
  health:{title:'Health',subtitle:'สถานะ service, database และการรับข้อมูล'},
  data:{title:'Data status',subtitle:'เวลาข้อมูลและความพร้อมของ candles'},
  demo:{title:'ทดลอง feed สหรัฐ',subtitle:'AAPL · ข้อมูล demo จาก Twelve Data · แยกจากระบบหุ้นไทย'},
};
let refreshRequest=0;
let currentPage={name:'overview',symbol:'ADVANC'};

function readRoute(){
  const [name,symbol]=location.hash.replace(/^#\/?/,'').split('/');
  if(name==='stock')return {name,symbol:symbols.includes(symbol)?symbol:'ADVANC'};
  return Object.hasOwn(pageInfo,name)?{name,symbol:'ADVANC'}:{name:'overview',symbol:'ADVANC'};
}

function applyRoute(){
  currentPage=readRoute();
  document.querySelectorAll('[data-view]').forEach(view=>{view.hidden=view.dataset.view!==currentPage.name;});
  document.querySelectorAll('[data-nav]').forEach(link=>{
    const active=link.dataset.nav===currentPage.name||(currentPage.name==='stock'&&link.dataset.nav==='stock');
    link.classList.toggle('is-active',active);
    if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');
  });
  document.querySelector('#page-title').textContent=pageInfo[currentPage.name].title;
  document.querySelector('#page-subtitle').textContent=pageInfo[currentPage.name].subtitle;
  document.querySelector('#market-eyebrow').textContent=currentPage.name==='demo'?'US equity · provider demo':'ตลาดหุ้นไทย · Settrade snapshots';
  document.querySelector('#interval-control').hidden=!['overview','stock'].includes(currentPage.name);
  const chartPage=['overview','stock'].includes(currentPage.name),dailyRange=chartPage&&document.querySelector('#interval').value==='1d';
  document.querySelector('#trade-date-control').hidden=!(currentPage.name==='predictions'||(chartPage&&!dailyRange));
  document.querySelector('#history-range-control').hidden=!dailyRange;
  document.querySelector('#stock-control').hidden=currentPage.name!=='stock';
  const stockSelect=document.querySelector('#stock-symbol');
  if(stockSelect.value!==currentPage.symbol)stockSelect.value=currentPage.symbol;
}

function applyTheme(theme,persist=true){
  const selected=theme==='light'?'light':'dark';
  document.documentElement.dataset.theme=selected;
  const toggle=document.querySelector('#theme-toggle');
  const isDark=selected==='dark';
  toggle.setAttribute('aria-pressed',String(!isDark));
  toggle.setAttribute('aria-label',isDark?'เปลี่ยนเป็นธีมสว่าง':'เปลี่ยนเป็นธีมมืด');
  document.querySelector('#theme-icon').textContent=isDark?'☼':'☾';
  document.querySelector('#theme-label').textContent=isDark?'ธีมสว่าง':'ธีมมืด';
  if(persist){try{localStorage.setItem('dashboard-theme',selected);}catch(_){}}
}

function updateSystemStatus(data){
  const overall=data.status==='healthy'?'ปกติ':data.status==='degraded'?'มีข้อควรตรวจสอบ':'ผิดพลาด';
  document.querySelector('#overall').textContent=`สถานะระบบ: ${overall}`;
  document.querySelector('#database').textContent=data.database||'—';
  document.querySelector('#updated').textContent=text(data.checked_at,true);
  document.querySelector('#sidebar-status').textContent=overall;
  document.querySelector('#sidebar-updated').textContent=`ตรวจเมื่อ ${text(data.checked_at,true)}`;
  document.querySelector('#sidebar-dot').classList.toggle('is-error',data.status==='error');
  const knownMarket=typeof data.market_open==='boolean',isOpen=data.market_open===true;
  document.querySelector('#market-dot').classList.toggle('closed',!isOpen);
  document.querySelector('#market-label').textContent=knownMarket?(isOpen?'ช่วงเก็บข้อมูล SET':'ตลาด SET ปิด'):'ไม่ทราบสถานะตลาด';
  document.querySelector('#market-session').textContent=data.market_session==='morning'?'ช่วงเช้า (09:30–12:30 รวม pre-open)':data.market_session==='afternoon'?'ช่วงบ่าย (13:30–16:40 รวม auction)':'';
  document.querySelector('#health-service').textContent=overall;
  document.querySelector('#health-database').textContent=data.database||'UNKNOWN';
  document.querySelector('#health-session').textContent=knownMarket?(data.market_session|| (isOpen?'open':'closed')):'UNKNOWN';
  document.querySelector('#health-source').textContent=data.source||'UNKNOWN';
  document.querySelector('#data-source').textContent=data.source||'UNKNOWN';
  document.querySelector('#health-checked-at').textContent=text(data.checked_at,true);
  renderHealthRows(data);
}

function addCell(row,value,className=''){
  const cell=document.createElement('td');
  if(className)cell.className=className;
  cell.textContent=value==null||value===''?'—':String(value);
  row.append(cell);
}

function renderHealthRows(data){
  const healthRows=document.querySelector('#health-rows');
  healthRows.replaceChildren();
  const dataRows=document.querySelector('#data-rows');
  dataRows.replaceChildren();
  for(const info of healthStatusRows(data,symbols)){
    const {symbol}=info;
    const healthRow=document.createElement('tr');
    addCell(healthRow,`${symbol} · ${info.source||'UNKNOWN'}`);
    addCell(healthRow,statusThai(info.status),`status-cell ${info.status||'UNKNOWN'}`);
    addCell(healthRow,text(info.last_source_data_time,true));
    addCell(healthRow,text(info.last_observation_time,true));
    addCell(healthRow,text(info.last_successful_received_time,true));
    addCell(healthRow,text(info.last_complete_bar_end,true));
    addCell(healthRow,info.latency_ms==null?'UNKNOWN':`${info.latency_ms} ms`);
    addCell(healthRow,info.data_delay_seconds==null?'UNKNOWN':`${info.data_delay_seconds} s`);
    addCell(healthRow,info.candle_ready==null?'UNKNOWN':info.candle_ready?'ready':'not ready');
    addCell(healthRow,info.latestRecordedError||'none recorded');
    healthRows.append(healthRow);

    const dataRow=document.createElement('tr');
    addCell(dataRow,symbol);
    addCell(dataRow,text(info.last_source_data_time,true));
    addCell(dataRow,text(info.last_observation_time,true));
    addCell(dataRow,text(info.last_successful_received_time,true));
    addCell(dataRow,info.latency_ms==null?'UNKNOWN':`${info.latency_ms} ms`);
    addCell(dataRow,info.data_delay_seconds==null?'UNKNOWN':`${info.data_delay_seconds} s`);
    addCell(dataRow,info.candle_ready==null?'UNKNOWN':info.candle_ready?'ready':'not ready');
    for(const interval of ['5m','10m','30m']){
      const candle=info.candles[interval];
      const count=(value)=>value==null?'unknown':String(value);
      const coverage=candle.coverage_ratio==null?'unknown':`${(Number(candle.coverage_ratio)*100).toFixed(1)}%`;
      const flags=Array.isArray(candle.quality_flags)&&candle.quality_flags.length?candle.quality_flags.join(', '):candle.quality_flags?.length===0?'none':'unknown';
      const availability=candle.known?(candle.available==null?'unknown':candle.available?'available':'missing'):'unknown';
      addCell(dataRow,`${availability} · ${candle.health||'unknown'} · expected ${count(candle.expected_observations)} / actual ${count(candle.actual_observations)} / missing ${count(candle.missing_observations)} · coverage ${coverage} · flags ${flags} · latest ${text(candle.last_candle_bar_end,true)} · complete ${text(candle.last_complete_bar_end,true)}`);
    }
    dataRows.append(dataRow);
  }
}

function clearHealthStatus(reason='health refresh failed'){
  document.querySelector('#overall').textContent=`สถานะระบบ: ไม่พร้อมใช้งาน · ${reason}`;
  document.querySelector('#database').textContent='ไม่ทราบสถานะ';
  document.querySelector('#updated').textContent=`unknown · ${reason}`;
  document.querySelector('#sidebar-status').textContent='ไม่พร้อมใช้งาน';
  document.querySelector('#sidebar-updated').textContent=reason;
  document.querySelector('#sidebar-dot').classList.add('is-error');
  document.querySelector('#market-label').textContent='ไม่ทราบสถานะตลาด';
  document.querySelector('#market-session').textContent='';
  document.querySelector('#market-dot').classList.add('closed');
  document.querySelector('#health-service').textContent='UNKNOWN';
  document.querySelector('#health-database').textContent='UNKNOWN';
  document.querySelector('#health-session').textContent='UNKNOWN';
  document.querySelector('#health-source').textContent='UNKNOWN';
  document.querySelector('#data-source').textContent='UNKNOWN';
  document.querySelector('#health-checked-at').textContent=`UNKNOWN · ${reason}`;
  document.querySelector('#health-rows').replaceChildren();
  document.querySelector('#data-rows').replaceChildren();
}

async function refreshDemo(request){
  if(document.querySelector('#market-label').textContent!=='AAPL · provider demo'){
    clearHealthStatus('แยกจาก SET · ไม่ตรวจฐานข้อมูลในหน้า demo');
    document.querySelector('#overall').textContent='กำลังตรวจ feed demo สหรัฐ';
    document.querySelector('#updated').textContent='กำลังโหลด…';
    document.querySelector('#page-api-status').textContent='กำลังตรวจ Twelve Data demo API';
  }
  document.querySelector('#database').textContent='ไม่ใช้งานใน demo';
  document.querySelector('#market-label').textContent='AAPL · provider demo';
  try{
    const data=await loadDemo();
    if(!isCurrentRefresh(request,refreshRequest))return;
    const latest=data.rows.at(-1),label=data.state==='recent'?'ข้อมูลล่าสุด':'ข้อมูลล่าช้า';
    document.querySelector('#demo-price').textContent=`${num(latest.close)} USD`;
    document.querySelector('#demo-time').textContent=`แท่งเริ่ม ${text(latest.timestamp,true)}`;
    document.querySelector('#demo-status').textContent=`${label} · ${data.rows.length} แท่งที่ปิดแล้ว · อายุหลังปิดแท่ง ${data.ageSeconds} วินาที · twelvedata_demo`;
    document.querySelector('#overall').textContent=`Feed demo: ${label}`;
    document.querySelector('#updated').textContent=text(data.checkedAt,true);
    document.querySelector('#sidebar-status').textContent=`AAPL demo · ${label}`;
    document.querySelector('#sidebar-updated').textContent=text(data.checkedAt,true);
    document.querySelector('#sidebar-dot').classList.toggle('is-error',data.state!=='recent');
    document.querySelector('#page-api-status').textContent='Twelve Data demo API: OK · ไม่บันทึก DB';
    const chart=document.querySelector('#demo-chart');chart.dataset.apiStatus='ok';
    drawChart(chart,data.rows,'1m',latest.timestamp.slice(0,10),{followLatest:true});
    document.querySelector('#demo-ohlc').replaceChildren(...['open','high','low','close'].map(key=>metric(key.toUpperCase(),num(latest[key]))));
  }catch(_){
    if(!isCurrentRefresh(request,refreshRequest))return;
    document.querySelector('#demo-status').textContent='Demo API ไม่พร้อมใช้งาน · ไม่ยืนยันความสดของกราฟเดิม · จะลองใหม่ในนาทีถัดไป';
    document.querySelector('#overall').textContent='Feed demo: ไม่พร้อมใช้งาน';
    document.querySelector('#page-api-status').textContent='Twelve Data demo API: unavailable';
    document.querySelector('#sidebar-status').textContent='AAPL demo · ไม่พร้อมใช้งาน';
    document.querySelector('#sidebar-dot').classList.add('is-error');
  }
}

async function refresh(){
  const request=++refreshRequest;
  if(currentPage.name==='demo'){await refreshDemo(request);return;}
  const tradeDate=document.querySelector('#trade-date').value,dateError=document.querySelector('#date-error');
  const interval=document.querySelector('#interval').value,chartPage=['overview','stock'].includes(currentPage.name),dailyRange=chartPage&&interval==='1d';
  const historyStart=document.querySelector('#history-from').value,historyEnd=document.querySelector('#history-to').value;
  const validSelection=dailyRange?validHistoryRange(historyStart,historyEnd):!chartPage&&currentPage.name!=='predictions'?true:validTradeDate(tradeDate);
  if(!validSelection){
    if(dailyRange)document.querySelector('#history-error').textContent='เลือกช่วงวันที่ไม่เกิน 31 วันและเรียงจากวันเริ่มถึงวันสิ้นสุด';
    else dateError.textContent='กรุณาเลือกวันที่ที่ถูกต้อง';
    if(currentPage.name==='overview')document.querySelector('#cards').replaceChildren();
    if(currentPage.name==='stock')document.querySelector('#stock-card').replaceChildren();
    if(currentPage.name==='predictions')clearPredictionView('กรุณาเลือกวันที่ที่ถูกต้อง');
    if(currentPage.name==='health'||currentPage.name==='data'){
      const [healthResult]=await settleApis(fetchJson('/api/health'),Promise.resolve(null));
      if(!isCurrentRefresh(request,refreshRequest))return;
      if(healthResult.status==='fulfilled')updateSystemStatus(healthResult.value);else clearHealthStatus();
      document.querySelector('#page-api-status').textContent=`Health API: ${healthResult.status==='fulfilled'?'OK':'unavailable'} · Page API: skipped · วันที่ไม่ถูกต้อง`;
    }else document.querySelector('#page-api-status').textContent='API: ยังไม่ได้เรียก · วันที่ไม่ถูกต้อง';
    return;
  }
  dateError.textContent='';document.querySelector('#history-error').textContent='';
  if(currentPage.name==='predictions')showPredictionLoading(tradeDate);
  const healthRequest=fetchJson('/api/health');
  const pageRequest=currentPage.name==='overview'?Promise.all(symbols.map(async symbol=>[symbol,await getCandles(symbol,interval,tradeDate,historyStart,historyEnd).catch(()=>null)])):currentPage.name==='stock'?getCandles(currentPage.symbol,interval,tradeDate,historyStart,historyEnd).catch(()=>null):currentPage.name==='predictions'?loadPredictions(tradeDate):Promise.resolve(null);
  const [healthResult,pageResult]=await settleApis(healthRequest,pageRequest);
  if(!isCurrentRefresh(request,refreshRequest))return;
  if(healthResult.status==='fulfilled')updateSystemStatus(healthResult.value);else clearHealthStatus();
  const healthStatus=healthResult.status==='fulfilled'?'Health API: OK':'Health API: unavailable';
  const healthData=healthResult.status==='fulfilled'?healthResult.value:{};
  if(currentPage.name==='overview'&&pageResult.status==='fulfilled'){
    const cards=await Promise.all(pageResult.value.map(([symbol,rows])=>buildOverviewCard(symbol,healthData.symbols?.[symbol]||{},interval,tradeDate,rows,historyStart,historyEnd)));
    if(!isCurrentRefresh(request,refreshRequest))return;
    document.querySelector('#cards').replaceChildren(...cards);
  }
  if(currentPage.name==='stock'){
    const card=await buildCard(currentPage.symbol,healthData.symbols?.[currentPage.symbol]||{},interval,tradeDate,pageResult.status==='fulfilled'?pageResult.value:null,historyStart,historyEnd);
    if(!isCurrentRefresh(request,refreshRequest))return;
    const mount=document.querySelector('#stock-card');mount.querySelectorAll('.chart').forEach(oldChart=>oldChart.resizeObserver?.disconnect());mount.replaceChildren(card);
  }
  if(currentPage.name==='predictions'){
    if(pageResult.status==='rejected')clearPredictionView('prediction API unavailable');
    else showPredictions(pageResult.value,tradeDate);
  }
  const pageApi=currentPage.name==='predictions'?'Prediction API':(['overview','stock'].includes(currentPage.name)?'Candles API':'Page API');
  let pageStatus=pageResult.status==='fulfilled'?'OK':'unavailable';
  if(['overview','stock'].includes(currentPage.name)&&pageResult.status==='fulfilled'){
    const selector=currentPage.name==='overview'?'.summary-content':'#stock-card .chart',states=[...document.querySelectorAll(selector)].map(node=>node.dataset.apiStatus);
    pageStatus=states.length&&states.every(state=>state==='ok')?'OK':states.some(state=>state==='ok')?'partial':'unavailable';
  }
  if(currentPage.name==='health'||currentPage.name==='data')pageStatus='not requested';
  document.querySelector('#page-api-status').textContent=`${healthStatus} · ${pageApi}: ${pageStatus}`;
}

const stockSelect=document.querySelector('#stock-symbol');
stockSelect.replaceChildren(...symbols.map(symbol=>{const option=document.createElement('option');option.value=symbol;option.textContent=symbol;return option;}));
const dateInput=document.querySelector('#trade-date');
dateInput.value=todayThai();
dateInput.max=todayThai();
const historyTo=document.querySelector('#history-to'),historyFrom=document.querySelector('#history-from');
historyTo.value=todayThai();historyTo.max=todayThai();
const historyStartDate=new Date(`${todayThai()}T00:00:00Z`);historyStartDate.setUTCDate(historyStartDate.getUTCDate()-30);
historyFrom.value=historyStartDate.toISOString().slice(0,10);historyFrom.max=todayThai();
document.querySelector('#interval').addEventListener('change',()=>{applyRoute();refresh();});
document.querySelector('#prediction-source').addEventListener('change',refresh);
for(const id of ['prediction-symbol-filter','prediction-task-filter','prediction-horizon-filter','prediction-state-filter'])document.querySelector(`#${id}`).addEventListener('change',()=>{if(predictionData)showPredictions(predictionData,predictionDate);});
dateInput.addEventListener('change',refresh);
historyFrom.addEventListener('change',refresh);historyTo.addEventListener('change',refresh);
stockSelect.addEventListener('change',()=>{location.hash=`#/stock/${stockSelect.value}`;});
window.addEventListener('hashchange',()=>{applyRoute();refresh();});
document.querySelector('#theme-toggle').addEventListener('click',()=>{
  applyTheme(document.documentElement.dataset.theme==='dark'?'light':'dark');
});
let savedTheme='dark';
try{savedTheme=localStorage.getItem('dashboard-theme')||'dark';}catch(_){}
applyTheme(savedTheme,false);
if(!location.hash)history.replaceState(null,'','#/overview');
applyRoute();
refresh();
function scheduleRefresh(){setTimeout(()=>{if(!document.hidden)refresh();scheduleRefresh();},60000-Date.now()%60000+1500);}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
scheduleRefresh();
