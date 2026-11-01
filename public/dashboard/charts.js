function followLatest(view,total){
  if(view.followLatest!==false){view.count=view.zoomed?Math.min(total,Math.max(1,view.count||total)):total;view.start=view.zoomed?Math.max(0,total-view.count):0;}
  else{view.count=Math.min(total,Math.max(1,view.count||total));view.start=Math.min(Math.max(0,view.start||0),total-view.count);}
  return view;
}

function resetLatest(view,total){view.followLatest=true;view.zoomed=false;view.count=total;view.start=0;view.zoom=1;view.yCenter=null;return followLatest(view,total);}
function chartWidth(containerWidth,viewportWidth=1000){return Math.max(320,Math.round(containerWidth||viewportWidth-56));}
function hoverIndex(pointerX,rectLeft,rectWidth,viewBoxWidth,plotLeft,plotRight,start,count,total){const ratio=Math.max(0,Math.min(.999,((pointerX-rectLeft)/rectWidth*viewBoxWidth-plotLeft)/(plotRight-plotLeft)));return Math.min(total-1,start+Math.floor(ratio*Math.min(count,total)));}
function xLabelIndexes(count,plotWidth,labelWidth=54){const step=Math.max(1,Math.ceil(count/Math.max(1,Math.floor(plotWidth/labelWidth))));return Array.from({length:count},(_,index)=>index).filter(index=>index%step===0);}
function shouldRedrawChart(apiStatus){return apiStatus==='ok';}
function candleSource(source){return source==='settrade_web'?'Settrade snapshot':source==='set_web_daily'?'SET published daily close':source||'Unknown source';}
function candleHealth(health){return health==='healthy'?'Complete':health==='degraded'?'Partial':health==='invalid'?'Invalid':'Unknown';}
function dailyBasis(basis){return basis==='as_published'?'As published':basis||'Unknown price basis';}
function createFrameScheduler(draw,requestFrame=callback=>requestAnimationFrame(callback)){
  let pending=false;
  return (...args)=>{
    if(pending)return;
    pending=true;
    requestFrame(()=>{pending=false;draw(...args);});
  };
}

function drawSampledPrices(node,rows,tradeDate,view,timeZone='Asia/Bangkok'){
  followLatest(view,rows.length);
  const visible=rows.slice(view.start,view.start+view.count),w=chartWidth(node.clientWidth,window.innerWidth),h=w<500?260:320,p={l:w<500?54:62,r:16,t:22,b:44};
  const values=visible.map(row=>Number(row.price)).filter(Number.isFinite);
  if(!values.length){const empty=document.createElement('div');empty.className='empty';empty.textContent='No sampled prices are available.';node.append(empty);return;}
  const rawMax=Math.max(...values),rawMin=Math.min(...values),rawSpan=rawMax-rawMin||Math.max(rawMax*.01,1),span=rawSpan*1.16/(view.zoom||1),center=view.yCenter??((rawMax+rawMin)/2),min=center-span/2,max=center+span/2,y=value=>h-p.b-((value-min)/span)*(h-p.t-p.b),ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${w} ${h}`);svg.dataset.plotLeft=p.l;svg.dataset.plotRight=w-p.r;svg.setAttribute('role','img');svg.setAttribute('aria-label','Sampled price line chart');
  const add=(tag,attrs,label)=>{const el=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([key,value])=>el.setAttribute(key,value));if(label!=null)el.textContent=label;svg.append(el);return el;};
  for(let i=0;i<=4;i++){const ratio=i/4,yy=p.t+ratio*(h-p.t-p.b),value=max-ratio*span;add('line',{x1:p.l,x2:w-p.r,y1:yy,y2:yy,stroke:'var(--chart-grid)','stroke-dasharray':'3 5'});add('text',{x:p.l-9,y:yy+4,fill:'var(--chart-axis)','font-size':'12','text-anchor':'end'},value.toFixed(2));}
  add('line',{x1:p.l,x2:p.l,y1:p.t,y2:h-p.b,stroke:'var(--chart-axis)'});add('line',{x1:p.l,x2:w-p.r,y1:h-p.b,y2:h-p.b,stroke:'var(--chart-axis)'});
  const step=visible.length<2?0:(w-p.l-p.r)/(visible.length-1),points=visible.map((row,index)=>`${p.l+step*index},${y(Number(row.price))}`).join(' '),line=add('polyline',{points,fill:'none',stroke:'var(--chart-up)','stroke-width':'2.4','stroke-linecap':'round','stroke-linejoin':'round'});
  line.appendChild(document.createElementNS(ns,'title')).textContent='Observed sampled prices';
  const indexes=new Set(xLabelIndexes(visible.length,w-p.l-p.r));visible.forEach((row,index)=>{const x=p.l+step*index,point=add('circle',{cx:x,cy:y(Number(row.price)),r:Math.max(2,Math.min(4,step*.16)),fill:'var(--chart-up)'});point.appendChild(document.createElementNS(ns,'title')).textContent=`${Number(row.price).toFixed(2)} · ${row.timestamp||row.observation_time||'Unknown time'} · sampled quote`;if(indexes.has(index)){const raw=row.timestamp||row.observation_time,label=raw?new Intl.DateTimeFormat('en-US',{hour:'2-digit',minute:'2-digit',timeZone}).format(new Date(raw)):'';add('text',{x,y:h-p.b+22,fill:'var(--chart-axis)','font-size':'11','text-anchor':'middle'},label);}});
  add('text',{x:12,y:p.t-6,fill:'var(--chart-axis)','font-size':'11'},'Sampled price');add('text',{x:w-p.r,y:h-8,fill:'var(--chart-axis)','font-size':'11','text-anchor':'end'},'Time');node.append(svg);
}

function drawChart(node,rows,interval,tradeDate,view,timeZone='Asia/Bangkok'){
  node.replaceChildren(); if(!rows.length){const empty=document.createElement('div');empty.className='empty';empty.textContent=interval==='1m'?'No price data is available.':'No complete price bars are available.';node.append(empty);return;}const sampled=interval==='1m'&&rows.every(row=>row.price!=null&&row.close==null);if(sampled){drawSampledPrices(node,rows,tradeDate,view,timeZone);return;}
  followLatest(view,rows.length);
  const visible=rows.slice(view.start,view.start+view.count),w=chartWidth(node.clientWidth,window.innerWidth),h=w<500?260:320,p={l:w<500?54:62,r:16,t:22,b:44}, prices=visible.flatMap(c=>[+c.high,+c.low]), rawMax=Math.max(...prices),rawMin=Math.min(...prices),rawSpan=rawMax-rawMin||Math.max(rawMax*.01,1),span=rawSpan*1.16/(view.zoom||1),center=view.yCenter??((rawMax+rawMin)/2),min=center-span/2,max=center+span/2;
  const y=v=>h-p.b-((v-min)/span)*(h-p.t-p.b), step=(w-p.l-p.r)/visible.length, ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${w} ${h}`);svg.dataset.plotLeft=p.l;svg.dataset.plotRight=w-p.r;svg.setAttribute('role','img');svg.setAttribute('aria-label','OHLC candlestick chart');
  const add=(tag,attrs,textValue)=>{const el=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,v));if(textValue!=null)el.textContent=textValue;svg.append(el);return el;};
  const ticks=4;
  for(let i=0;i<=ticks;i++){const r=i/ticks,yy=p.t+r*(h-p.t-p.b),value=max-r*span;add('line',{x1:p.l,x2:w-p.r,y1:yy,y2:yy,stroke:'var(--chart-grid)','stroke-dasharray':'3 5'});add('text',{x:p.l-9,y:yy+4,fill:'var(--chart-axis)','font-size':'12','text-anchor':'end'},value.toFixed(2));}
  add('line',{x1:p.l,x2:p.l,y1:p.t,y2:h-p.b,stroke:'var(--chart-axis)'});add('line',{x1:p.l,x2:w-p.r,y1:h-p.b,y2:h-p.b,stroke:'var(--chart-axis)'});
  const labelIndexes=new Set(xLabelIndexes(visible.length,w-p.l-p.r));
  visible.forEach((c,i)=>{const x=p.l+step*i+step/2,up=+c.close>=+c.open,color=up?'var(--chart-up)':'var(--chart-down)',wick=document.createElementNS(ns,'line');wick.setAttribute('x1',x);wick.setAttribute('x2',x);wick.setAttribute('y1',y(+c.high));wick.setAttribute('y2',y(+c.low));wick.setAttribute('stroke',color);wick.setAttribute('stroke-width','1.4');svg.append(wick);const body=document.createElementNS(ns,'rect'),top=y(Math.max(+c.open,+c.close)),bottom=y(Math.min(+c.open,+c.close));body.setAttribute('x',x-Math.max(2,step*.27));body.setAttribute('y',top);body.setAttribute('width',Math.max(4,step*.54));body.setAttribute('height',Math.max(2,bottom-top));body.setAttribute('fill',color);body.setAttribute('opacity',c.health==='healthy'?'1':c.health==='degraded'?'.62':c.health==='invalid'?'.32':interval==='1d'?'1':'.48');body.setAttribute('rx','2');const quality=interval==='1d'?`${candleSource(c.source)} · ${dailyBasis(c.price_basis)}`:c.data_kind==='provider_1m_bar'?`Provider OHLCV · Unverified · ${candleSource(c.source)}`:`${candleHealth(c.health)} · ${c.actual_observations??'—'}/${c.expected_observations??'—'} points · ${candleSource(c.source)}`;body.setAttribute('aria-label',quality);body.appendChild(document.createElementNS(ns,'title')).textContent=quality;svg.append(body);if(labelIndexes.has(i)){const raw=c.timestamp||c.observation_time;const label=interval==='1d'?new Intl.DateTimeFormat('en-US',{day:'numeric',month:'short',year:'2-digit',timeZone}).format(new Date(`${c.trade_date||tradeDate}T00:00:00+07:00`)):raw?new Intl.DateTimeFormat('en-US',{hour:'2-digit',minute:'2-digit',timeZone}).format(new Date(raw)):'';add('text',{x,y:h-p.b+22,fill:'var(--chart-axis)','font-size':'11','text-anchor':'middle'},label);}});add('text',{x:12,y:p.t-6,fill:'var(--chart-axis)','font-size':'11'},'Price');add('text',{x:w-p.r,y:h-8,fill:'var(--chart-axis)','font-size':'11','text-anchor':'end'},interval==='1d'?'Date':'Time');node.append(svg);
}

export { drawChart, drawSampledPrices, followLatest, resetLatest, chartWidth, hoverIndex, xLabelIndexes, shouldRedrawChart, candleSource, candleHealth, dailyBasis, createFrameScheduler };
