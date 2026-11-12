import { reviewDeployment, reviewModules } from './deploy_config.js';

const pageInfo={
  overview:{title:'Overview'},
  stock:{title:'Symbol details'},
  predictions:{title:'Prediction records'},
  candidates:{title:'Candidate history'},
  analysis:{title:'Evaluation metrics'},
};

function readRoute(hash,symbols,restricted=reviewDeployment,modules=reviewModules){
  let [name,symbol]=String(hash||'').replace(/^#\/?/,'').split('/');
  const moduleByPage={overview:'overview',stock:'stocks',analysis:'metrics',candidates:'candidate_history'};
  const allowed=page=>page==='predictions'?!restricted:modules.has(moduleByPage[page]||'');
  if(name==='stock'&&allowed(name))return {name,symbol:symbols.includes(symbol)?symbol:(symbols[0]||'')};
  if(Object.hasOwn(pageInfo,name)&&allowed(name))return {name,symbol:symbols[0]||''};
  const fallback=['overview','stock','candidates','analysis','predictions'].find(allowed)||'overview';
  return {name:fallback,symbol:symbols[0]||''};
}

export { pageInfo, readRoute };
