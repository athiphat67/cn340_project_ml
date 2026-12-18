import { hoverIndex, resetLatest } from './charts.js';

function attachChartInteractions({ chart, tools, hover, rows, view, redraw, formatPoint }) {
  let redrawPending=false;
  const schedule = () => { if(redrawPending)return;redrawPending=true;const request=callback=>typeof requestAnimationFrame==='function'?requestAnimationFrame(callback):setTimeout(callback,0);request(()=>{redrawPending=false;redraw(rows);}); };
  const zoom = factor => {
    const total=rows.length;if(!total)return;
    if(total===1){view.zoom=Math.min(20,Math.max(1,(view.zoom||1)/factor));schedule();return;}
    const current=view.count||total,next=Math.min(total,Math.max(Math.min(8,total),Math.round(current*factor)));
    const center=view.start+current/2;view.zoomed=next<total;view.followLatest=false;view.count=next;
    view.start=Math.max(0,Math.min(total-next,Math.round(center-next/2)));schedule();
  };
  for(const [label,factor,aria] of [['−',1.25,'Zoom out'],['+',.8,'Zoom in']]){
    const button=document.createElement('button');button.type='button';button.textContent=label;button.setAttribute('aria-label',aria);button.addEventListener('click',()=>zoom(factor));tools.append(button);
  }
  const reset=document.createElement('button');reset.type='button';reset.textContent='Reset';reset.addEventListener('click',()=>{resetLatest(view,rows.length);schedule();});tools.append(reset);
  const hint=document.createElement('span');hint.className='chart-hint';hint.textContent='Drag to pan · use the mouse wheel to zoom';tools.append(hint);
  chart.addEventListener('wheel',event=>{
    if(!rows.length)return;event.preventDefault();if(rows.length===1){view.zoom=Math.min(20,Math.max(1,(view.zoom||1)*(event.deltaY<0?1.25:.8)));schedule();return;}const ratio=Math.max(0,Math.min(1,(event.clientX-chart.getBoundingClientRect().left)/chart.clientWidth));
    const total=rows.length,current=view.count||total,following=view.followLatest!==false&&ratio>=.95,anchor=view.start+current*ratio,next=Math.min(total,Math.max(Math.min(8,total),Math.round(current*(event.deltaY<0?.8:1.25))));
    view.followLatest=following;view.zoomed=next<total;view.count=next;view.start=following?total-next:Math.max(0,Math.min(total-next,Math.round(anchor-ratio*next)));schedule();
  },{passive:false});
  let dragX=0,dragY=0,dragStart=0,dragCenter=0;
  const getPrices=()=>rows.flatMap(row=>row.price!=null?[+row.price]:[+row.high,+row.low]).filter(Number.isFinite);
  chart.addEventListener('pointerdown',event=>{if(!event.target.closest('svg')||!rows.length)return;chart.setPointerCapture(event.pointerId);view.followLatest=false;dragX=event.clientX;dragY=event.clientY;dragStart=view.start;const prices=getPrices();dragCenter=view.yCenter??(Math.max(...prices)+Math.min(...prices))/2;chart.querySelector('svg')?.classList.add('dragging');});
  chart.addEventListener('pointermove',event=>{
    if(chart.hasPointerCapture(event.pointerId)){if(rows.length===1){const prices=getPrices(),base=Math.max(...prices)-Math.min(...prices)||Math.max(Math.max(...prices)*.01,1);view.yCenter=dragCenter+(event.clientY-dragY)/chart.clientHeight*(base*1.16/(view.zoom||1));}else{const step=chart.clientWidth/Math.max(1,view.count);view.start=Math.max(0,Math.min(rows.length-view.count,dragStart-Math.round((event.clientX-dragX)/step)));}schedule();return;}
    if(!rows.length||!event.target.closest('svg'))return;const svg=chart.querySelector('svg'),rect=svg?.getBoundingClientRect();if(!rect)return;
    const index=hoverIndex(event.clientX,rect.left,rect.width,svg.viewBox.baseVal.width,Number(svg.dataset.plotLeft),Number(svg.dataset.plotRight),view.start,view.count,rows.length);
    hover.textContent=formatPoint(rows[index]);hover.hidden=false;
  });
  chart.addEventListener('pointerleave',()=>{hover.hidden=true;});
  const end=event=>{if(chart.hasPointerCapture(event.pointerId))chart.releasePointerCapture(event.pointerId);chart.querySelector('svg')?.classList.remove('dragging');};
  chart.addEventListener('pointerup',end);chart.addEventListener('pointercancel',end);
  let observer=null;
  if(typeof ResizeObserver!=='undefined'){observer=new ResizeObserver(()=>{if(chart.clientWidth&&rows.length) schedule();});observer.observe(chart);}
  const controller={ setRows(nextRows){rows.splice(0,rows.length,...nextRows);chart.classList.remove('empty');chart.dataset.apiStatus=rows.length?'ok':'empty';schedule();}, clear(message,status='empty'){rows.splice(0);chart.replaceChildren();chart.classList.add('empty');chart.textContent=message;chart.dataset.apiStatus=status;hover.hidden=true;}, destroy(){observer?.disconnect();observer=null;hover.hidden=true;} };
  chart.dashboardDestroy=()=>controller.destroy();
  return controller;
}

export { attachChartInteractions };
