const pageInfo={
  overview:{title:'Overview',subtitle:'Latest prices for monitored symbols'},
  stock:{title:'Symbol details',subtitle:'Price chart and symbol details'},
  predictions:{title:'Prediction records',subtitle:'Predictions by symbol, task and horizon'},
  analysis:{title:'Evaluation metrics',subtitle:'Scores from verified outcomes'},
  health:{title:'System health',subtitle:'Connections and market data status'},
  data:{title:'Data quality',subtitle:'Price timestamps and data readiness'},
  readiness:{title:'Model readiness',subtitle:'Release metadata and input gates'},
  'us-market':{title:'US market',subtitle:'Live provider data · IEX feed'},
};

function readRoute(hash,symbols){
  let [name,symbol]=String(hash||'').replace(/^#\/?/,'').split('/');
  if(name==='demo')name='us-market';
  if(name==='stock')return {name,symbol:symbols.includes(symbol)?symbol:(symbols[0]||'')};
  return Object.hasOwn(pageInfo,name)?{name,symbol:symbols[0]||''}:{name:'overview',symbol:symbols[0]||''};
}

export { pageInfo, readRoute };
