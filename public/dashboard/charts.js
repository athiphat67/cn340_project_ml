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

function drawChart(node,rows,interval,tradeDate,view){
  node.replaceChildren(); if(!rows.length){const empty=document.createElement('div');empty.className='empty';empty.textContent='No complete candles yet';node.append(empty);return;}
  followLatest(view,rows.length);
  const visible=rows.slice(view.start,view.start+view.count),w=chartWidth(node.clientWidth,window.innerWidth),h=w<500?260:320,p={l:w<500?54:62,r:16,t:22,b:44}, prices=visible.flatMap(c=>[+c.high,+c.low]), rawMax=Math.max(...prices),rawMin=Math.min(...prices),rawSpan=rawMax-rawMin||Math.max(rawMax*.01,1),span=rawSpan*1.16/(view.zoom||1),center=view.yCenter??((rawMax+rawMin)/2),min=center-span/2,max=center+span/2;
  const y=v=>h-p.b-((v-min)/span)*(h-p.t-p.b), step=(w-p.l-p.r)/visible.length, ns='http://www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${w} ${h}`);svg.dataset.plotLeft=p.l;svg.dataset.plotRight=w-p.r;svg.setAttribute('role','img');svg.setAttribute('aria-label','OHLC candle chart');
  const add=(tag,attrs,textValue)=>{const el=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,v));if(textValue!=null)el.textContent=textValue;svg.append(el);return el;};
  const ticks=4;
  for(let i=0;i<=ticks;i++){const r=i/ticks,yy=p.t+r*(h-p.t-p.b),value=max-r*span;add('line',{x1:p.l,x2:w-p.r,y1:yy,y2:yy,stroke:'#233452','stroke-dasharray':'3 5'});add('text',{x:p.l-9,y:yy+4,fill:'#93a3c1','font-size':'12','text-anchor':'end'},value.toFixed(2));}
  add('line',{x1:p.l,x2:p.l,y1:p.t,y2:h-p.b,stroke:'#61708b'});add('line',{x1:p.l,x2:w-p.r,y1:h-p.b,y2:h-p.b,stroke:'#61708b'});
  const labelIndexes=new Set(xLabelIndexes(visible.length,w-p.l-p.r));
  visible.forEach((c,i)=>{const x=p.l+step*i+step/2,up=+c.close>=+c.open,color=up?'#63dfa5':'#ff7189',wick=document.createElementNS(ns,'line');wick.setAttribute('x1',x);wick.setAttribute('x2',x);wick.setAttribute('y1',y(+c.high));wick.setAttribute('y2',y(+c.low));wick.setAttribute('stroke',color);wick.setAttribute('stroke-width','1.4');svg.append(wick);const body=document.createElementNS(ns,'rect'),top=y(Math.max(+c.open,+c.close)),bottom=y(Math.min(+c.open,+c.close));body.setAttribute('x',x-Math.max(2,step*.27));body.setAttribute('y',top);body.setAttribute('width',Math.max(4,step*.54));body.setAttribute('height',Math.max(2,bottom-top));body.setAttribute('fill',color);body.setAttribute('opacity',c.health==='healthy'?'1':c.health==='degraded'?'.62':c.health==='invalid'?'.32':interval==='1d'?'1':'.48');body.setAttribute('rx','2');const quality=interval==='1d'?`${c.source} · SET public daily OHLC · ${c.price_basis||'price basis unknown'}`:`${c.health||'unknown'} · ${c.actual_observations??'?'}/${c.expected_observations??'?'} observations · ${c.source||'settrade_web'} · ${(c.quality_flags||[]).join(', ')||'quality flags unavailable'}`;body.setAttribute('aria-label',quality);body.appendChild(document.createElementNS(ns,'title')).textContent=quality;svg.append(body);if(labelIndexes.has(i)){const raw=c.timestamp||c.observation_time;const label=interval==='1d'?new Intl.DateTimeFormat('th-TH',{day:'numeric',month:'short',year:'2-digit',timeZone:'Asia/Bangkok'}).format(new Date(`${c.trade_date||tradeDate}T00:00:00+07:00`)):raw?new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Bangkok'}).format(new Date(raw)):'';add('text',{x,y:h-p.b+22,fill:'#93a3c1','font-size':'11','text-anchor':'middle'},label);}});add('text',{x:12,y:p.t-6,fill:'#aebbd1','font-size':'11'},'ราคา');add('text',{x:w-p.r,y:h-8,fill:'#aebbd1','font-size':'11','text-anchor':'end'},interval==='1d'?'วันที่':'เวลา');node.append(svg);
}

export { drawChart, followLatest, resetLatest, chartWidth, hoverIndex, xLabelIndexes, shouldRedrawChart };
