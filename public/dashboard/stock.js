function stockBadge(status,historyLabel){return historyLabel?{text:historyLabel,className:'badge HISTORICAL'}:{text:status||'Unknown',className:`badge ${status||'UNKNOWN'}`};}

function refreshStockView({chart,rows,health,redraw,updatePrice,updateHealth}){
  const status=rows===null?'unavailable':rows.length?'ok':'empty';
  chart.classList.remove('empty');
  chart.dataset.apiStatus=status;
  if(rows===null){chart.classList.add('empty');chart.textContent='Chart data could not be loaded.';}
  else{chart.textContent='';redraw(rows);}
  updatePrice(rows?.at(-1));
  updateHealth(health||{});
  return status;
}

export { stockBadge, refreshStockView };
