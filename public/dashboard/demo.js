// The provider's published demo credential is for a bounded development preview.
const DEMO_URL='https://api.twelvedata.com/time_series?symbol=AAPL&interval=1min&timezone=UTC&outputsize=60&apikey=demo';

function demoBars(payload,now=Date.now()){
  if(payload.status!=='ok'||payload.meta?.symbol!=='AAPL'||payload.meta?.interval!=='1min'||!Array.isArray(payload.values))throw Error('Demo feed unavailable');
  const seen=new Set();
  const rows=payload.values.map(value=>{
    if(!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:00$/.test(value.datetime))throw Error('Invalid demo timestamp');
    const timestamp=value.datetime.replace(' ','T')+'Z',stamp=Date.parse(timestamp);
    const numbers=['open','high','low','close','volume'].map(key=>{
      const raw=value[key];
      if(!['string','number'].includes(typeof raw)||String(raw).trim()==='')throw Error('Invalid demo value');
      return Number(raw);
    });
    const [open,high,low,close,volume]=numbers;
    if(!Number.isFinite(stamp)||seen.has(stamp)||numbers.some(number=>!Number.isFinite(number))||Math.min(open,high,low,close)<=0||volume<0||high<Math.max(open,low,close)||low>Math.min(open,high,close)||stamp>now)throw Error('Invalid demo candle');
    if(new Date(stamp).toISOString().slice(0,19)!==timestamp.slice(0,19))throw Error('Invalid demo date');
    seen.add(stamp);
    return {timestamp,open,high,low,close,volume,source:'twelvedata_demo',health:'degraded',quality_flags:['provider_demo','not_model_input']};
  }).filter(row=>Date.parse(row.timestamp)+60000<=now).sort((a,b)=>Date.parse(a.timestamp)-Date.parse(b.timestamp));
  if(!rows.length)throw Error('No closed demo candles');
  const ageSeconds=Math.floor((now-Date.parse(rows.at(-1).timestamp)-60000)/1000);
  return {rows,ageSeconds,state:ageSeconds<=180?'recent':'stale',checkedAt:new Date(now).toISOString()};
}

function createDemoFeed(fetcher=fetch,clock=Date.now){
  let slot=null,pending=null;
  return async()=>{
    const currentSlot=Math.floor(clock()/60000);
    if(currentSlot!==slot){
      slot=currentSlot;
      pending=(async()=>{
        const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);
        try{
          const response=await fetcher(DEMO_URL,{signal:controller.signal,cache:'no-store'});
          if(!response.ok)throw Error('Demo feed unavailable');
          return await response.json();
        }finally{clearTimeout(timer);}
      })();
    }
    return demoBars(await pending,clock());
  };
}

const loadDemo=createDemoFeed();
export { demoBars, createDemoFeed, loadDemo };
