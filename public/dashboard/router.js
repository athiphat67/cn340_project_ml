const pageInfo={
  overview:{title:'Overview'},
  stock:{title:'Symbol details'},
  predictions:{title:'Prediction records'},
  analysis:{title:'Evaluation metrics'},
  health:{title:'System health'},
  data:{title:'Data quality'},
  readiness:{title:'Model readiness'},
  'us-market':{title:'US market'},
};

function readRoute(hash,symbols){
  let [name,symbol]=String(hash||'').replace(/^#\/?/,'').split('/');
  if(name==='demo')name='us-market';
  if(name==='stock')return {name,symbol:symbols.includes(symbol)?symbol:(symbols[0]||'')};
  return Object.hasOwn(pageInfo,name)?{name,symbol:symbols[0]||''}:{name:'overview',symbol:symbols[0]||''};
}

export { pageInfo, readRoute };
