/* Dependency-free companion for standalone HTML. Uses the same event rules
   as engine.py; parity is checked by tests/test_browser_engine.py. */
(function(root){
 'use strict';
 const DAY=86400, ts=s=>Date.parse(s+'T00:00:00Z')/1000, ds=t=>new Date(t*1000).toISOString().slice(0,10);
 const sum=xs=>xs.reduce((a,b)=>a+b,0);
 function checked(v,name,low,high){const n=Number(v);if(v===null||typeof v==='boolean'||v===''||!Number.isFinite(n)||n<low||n>high)throw Error(name+'의 입력 범위를 확인해 주세요.');return n}
 function validate(raw){
  const start=ts(raw.start),end=ts(raw.end);
  if(!/^\d{4}-\d{2}-\d{2}$/.test(raw.start)||!/^\d{4}-\d{2}-\d{2}$/.test(raw.end)||!Number.isFinite(start)||!Number.isFinite(end)||ds(start)!==raw.start||ds(end)!==raw.end||start>=end||(end-start)>365*31*DAY||end>Date.now()/1000)throw Error('시작일·종료일을 확인해 주세요.');
  const capital=checked(raw.capital,'투자 예산',10000,1e12),months=checked(raw.months,'분할 횟수',1,120);
  if(!Number.isInteger(months))throw Error('분할 횟수는 정수여야 합니다.');
  const date=new Date(start*1000),last=Date.UTC(date.getUTCFullYear(),date.getUTCMonth()+months-1,1)/1000;
  if(last>end)throw Error('투자 기간 안에 모든 분할매수 회차가 들어가야 합니다.');
  if(!Array.isArray(raw.portfolios)||raw.portfolios.length<1||raw.portfolios.length>2)throw Error('포트폴리오는 1~2개 필요합니다.');
  for(const p of raw.portfolios){if(!Array.isArray(p.assets)||p.assets.length<1||p.assets.length>5)throw Error('자산은 1~5개 선택해 주세요.');if(new Set(p.assets.map(a=>a.symbol)).size!==p.assets.length)throw Error('중복된 종목입니다.');if(Math.abs(sum(p.assets.map(a=>checked(a.weight,'투자 비중',.01,100)))-100)>.001)throw Error('비중 합계를 100%로 맞춰 주세요.');}
  return {start,end,capital,months,fee_kr:checked(raw.feeKR??.015,'한국 거래비용',0,5)/100,fee_us:checked(raw.feeUS??.05,'미국 거래비용',0,5)/100,fx_fee:checked(raw.feeFX??.1,'환전비용',0,5)/100};
 }
 function strategy(c,portfolio,series,fxBars,dca=false,rebalance=false){
  const t0=c.start,t1=c.end+DAY,symbols=portfolio.assets.map(a=>a.symbol),weights=Object.fromEntries(portfolio.assets.map(a=>[a.symbol,Number(a.weight)/100]));
  const units=Object.fromEntries(symbols.map(s=>[s,0])),prices={},cash={KRW:c.capital,USD:0},events=new Map(),times={},trades=[],points=[];
  let reserved=dca?c.capital:0,fx=null,tradeCost=0,fxCost=0,targets=null,deferred=false;
  const buys={},sells={};
  function event(t,e){if(!events.has(t))events.set(t,[]);events.get(t).push(e)}
  for(const s of symbols){times[s]=[];for(const b of series[s].bars){if(b.ts<=t0)prices[s]=b.price;else if(b.ts<t1){event(b.ts,['price',s,b.price]);times[s].push(b.ts)}}}
  for(const b of fxBars){if(b.ts<=t0)fx=b.price;else if(b.ts<t1)event(b.ts,['fx',null,b.price])}
  if(symbols.some(s=>series[s].currency==='USD')&&fx===null)throw Error('시작 시점 이전의 환율이 필요합니다.');fx=fx||1;
  for(const s of symbols)if(prices[s]===undefined||!times[s].length)throw Error(s+': 시작 이전 가격과 기간 내 거래 데이터가 필요합니다.');
  for(let t=t0;t<=t1;t+=DAY)event(t,['day',null,null]);
  const purchases=new Set([t0]),startDate=new Date(t0*1000);
  if(dca)for(let i=1;i<c.months;i++)purchases.add(Date.UTC(startDate.getUTCFullYear(),startDate.getUTCMonth()+i,1)/1000);
  for(const t of purchases)for(const s of symbols)if(!times[s].some(x=>x>t))throw Error(s+': 마지막 매수를 실행할 거래일이 없습니다.');
  const money=()=>cash.KRW+cash.USD*fx,value=s=>units[s]*prices[s]*(series[s].currency==='USD'?fx:1),total=()=>money()+sum(symbols.map(value));
  const log=(t,s,side,qty,amount,fee,exchange=0)=>trades.push({timestamp:t,date:new Date(t*1000).toISOString(),symbol:s,name:series[s].name,side,units:qty,price:prices[s],currency:series[s].currency,amountKRW:amount,feeKRW:fee,fxFeeKRW:exchange,fx,cashKRW:cash.KRW,cashUSD:cash.USD});
  function buy(s,budget,t){
   const locked=sum(Object.values(buys));budget=Math.max(0,Math.min(budget,money()-reserved-locked));if(budget<1e-6)return;
   const usd=series[s].currency==='USD',rate=usd?c.fee_us:c.fee_kr;let convfee=0,qty,fee;
   if(usd){const existing=Math.min(cash.USD,budget/fx),remaining=Math.max(0,budget-existing*fx),spent=Math.min(Math.max(0,cash.KRW-reserved),remaining),acquired=spent/(1+c.fx_fee)/fx;convfee=spent-acquired*fx;cash.KRW-=spent;cash.USD+=acquired;const amount=existing+acquired;cash.USD-=amount;qty=amount/(prices[s]*(1+rate));fee=qty*prices[s]*rate*fx}
   else {const available=Math.max(0,cash.KRW-reserved-locked),needed=Math.max(0,budget-available),sold=Math.min(cash.USD,needed/(fx*(1-c.fx_fee)));convfee=sold*fx*c.fx_fee;cash.USD-=sold;cash.KRW+=sold*fx-convfee;const amount=Math.min(budget,Math.max(0,cash.KRW-reserved-locked));cash.KRW-=amount;qty=amount/(prices[s]*(1+rate));fee=qty*prices[s]*rate}
   fxCost+=convfee;tradeCost+=fee;units[s]+=qty;log(t,s,'매수',qty,qty*prices[s]*(usd?fx:1),fee,convfee);
  }
  function sell(s,qty,t){qty=Math.min(units[s],Math.max(0,qty));const usd=series[s].currency==='USD',gross=qty*prices[s],fee=gross*(usd?c.fee_us:c.fee_kr);cash[usd?'USD':'KRW']+=gross-fee;units[s]-=qty;tradeCost+=fee*(usd?fx:1);if(qty>1e-12)log(t,s,'매도',qty,gross*(usd?fx:1),fee*(usd?fx:1))}
  function scheduleBuys(){const available=Math.max(0,money()-reserved),deficits=Object.fromEntries(symbols.map(s=>[s,Math.max(0,targets[s]-value(s))])),gap=sum(Object.values(deficits));if(gap>0)for(const s of symbols)if(deficits[s]>.01)buys[s]=Math.min(1,available/gap)*deficits[s];targets=null}
  function scheduleRebalance(t){const next=symbols.map(s=>times[s].find(x=>x>t));if(next.some(x=>x===undefined))return;const last=Math.max(...next);if(symbols.some(s=>!times[s].some(x=>x>last)))return;targets=Object.fromEntries(symbols.map(s=>[s,(total()-reserved)*weights[s]]));for(const s of symbols){const excess=value(s)-targets[s];if(excess>.01)sells[s]=excess/(prices[s]*(series[s].currency==='USD'?fx:1))}if(!Object.keys(sells).length)scheduleBuys()}
  for(const t of [...events.keys()].sort((a,b)=>a-b)){
   let isDay=false;
   for(const [kind,s,p] of events.get(t).sort((a,b)=>({fx:0,price:1,day:2}[a[0]]-({fx:0,price:1,day:2}[b[0]])))){
    if(kind==='fx')fx=p;
    else if(kind==='price'){prices[s]=p;if(s in sells){const n=sells[s];delete sells[s];sell(s,n,t)}else if(s in buys){const n=buys[s];delete buys[s];buy(s,n,t)}}else isDay=true;
   }
   if(!Object.keys(sells).length&&targets!==null)scheduleBuys();
   if(isDay){points.push({date:ds(t),value:total(),cash:money(),reserved,cashKRW:cash.KRW,cashUSD:cash.USD,fx});if(t===t1)continue;
    const d=new Date(t*1000);
    if(purchases.has(t)){const tranche=c.capital/(dca?c.months:1);if(dca)reserved=Math.max(0,reserved-tranche);for(const s of symbols)buys[s]=(buys[s]||0)+tranche*weights[s]}
    if(rebalance&&t>t0&&d.getUTCDate()===1&&[0,3,6,9].includes(d.getUTCMonth()))deferred=true;
    if(deferred&&!Object.keys(buys).length&&!Object.keys(sells).length){scheduleRebalance(t);deferred=false}
   }
   if(Math.min(cash.KRW,cash.USD)<-.0001||money()+.01<reserved)throw Error('현금 계산 검증에 실패했습니다.');
  }
  let peak=c.capital;for(const p of points){peak=Math.max(peak,p.value);p.drawdown=p.value/peak-1}
  const returns=points.slice(1).map((p,i)=>p.value/points[i].value-1),mean=sum(returns)/returns.length,variance=returns.length>1?sum(returns.map(r=>(r-mean)**2))/(returns.length-1):null;
  const final=points.at(-1).value,monthEnds={};for(const p of points.slice(1))monthEnds[ds(ts(p.date)-DAY).slice(0,7)]=p.value;
  let previous=c.capital;const monthly=Object.entries(monthEnds).map(([month,v])=>{const r={month,return:v/previous-1};previous=v;return r});
  return {metrics:{final,profit:final-c.capital,return:final/c.capital-1,mdd:Math.min(...points.map(p=>p.drawdown)),volatility:variance===null?null:Math.sqrt(variance*365),cagr:(final/c.capital)**(365/((c.end-c.start)/DAY+1))-1,tradeCost,fxCost,trades:trades.length,cashKRW:cash.KRW,cashUSD:cash.USD},points,monthly,trades,holdings:symbols.map(s=>({symbol:s,name:series[s].name,currency:series[s].currency,units:units[s],value:value(s),weight:value(s)/final*100})),dca,rebalance};
 }
 function backtest(raw,series,fxBars){const c=validate(raw),results=[],variants=[[false,false,'일시금'],[true,false,'분할매수'],[false,true,'일시금 · 분기 리밸런싱'],[true,true,'분할매수 · 분기 리밸런싱']];raw.portfolios.forEach((p,i)=>variants.forEach(([dca,rebalance,label],n)=>{if(rebalance&&p.assets.length===1)return;results.push({...strategy(c,p,series,fxBars,dca,rebalance),id:`${i}-${n}`,portfolio:i,name:p.name,label})}));return results}
 function parseCSV(text){
  if(typeof text!=='string'||text.length>8e6)throw Error('CSV는 8MB 이하로 선택해 주세요.');
  const rows=[];let row=[],cell='',quoted=false;
  for(let i=0;i<text.length;i++){const c=text[i];if(c==='"'){if(quoted&&text[i+1]==='"'){cell+='"';i++}else quoted=!quoted}else if(c===','&&!quoted){row.push(cell);cell=''}else if((c==='\n'||c==='\r')&&!quoted){if(c==='\r'&&text[i+1]==='\n')i++;row.push(cell);if(row.some(x=>x.trim()))rows.push(row);row=[];cell=''}else cell+=c}
  if(quoted)throw Error('CSV 따옴표 형식이 올바르지 않습니다.');if(cell||row.length){row.push(cell);rows.push(row)}
  const headers=(rows.shift()||[]).map(s=>s.replace(/^\ufeff/,'').trim());if(!['date','symbol','name','market','currency','adjusted_close'].every(s=>headers.includes(s)))throw Error('CSV 열: date,symbol,name,market,currency,adjusted_close');
  if(rows.length>100000)throw Error('CSV는 최대 100,000행까지 지원합니다.');
  const groups={},seen=new Set();
  for(const vals of rows){const r=Object.fromEntries(headers.map((s,i)=>[s,(vals[i]??'').trim()]));let s=r.symbol.toUpperCase();if(/^\d{6}$/.test(s))s+='.KS';if(!/^[A-Z0-9^][A-Z0-9.^=\-]{0,23}$/.test(s)||s.startsWith('DEMO-'))throw Error('CSV 종목 코드를 확인해 주세요.');
   const market=r.market.toUpperCase(),currency=r.currency.toUpperCase(),day=ts(r.date),price=Number(r.adjusted_close);
   if(!/^\d{4}-\d{2}-\d{2}$/.test(r.date)||!Number.isFinite(day)||ds(day)!==r.date||!Number.isFinite(price)||price<=0||day>Date.now()/1000)throw Error('CSV 날짜·가격을 확인해 주세요.');
   if((s==='KRW=X'&&(market!=='FX'||currency!=='KRW'))||(s!=='KRW=X'&&!((market==='KR'&&currency==='KRW')||(market==='US'&&currency==='USD'))))throw Error('CSV 시장·통화 조합이 올바르지 않습니다.');
   if(seen.has(s+r.date))throw Error('CSV에 중복된 날짜·종목이 있습니다.');seen.add(s+r.date);
   if(!groups[s])groups[s]={symbol:s,name:r.name||s,market,currency,type:r.type||'CSV',bars:[],source:'사용자 CSV · 브라우저 세션',version:'csv-'+Date.now(),fetchedAt:new Date().toISOString()};
   if(groups[s].market!==market||groups[s].currency!==currency)throw Error('동일 종목의 통화·시장을 통일해 주세요.');
   let t=day+DAY;
   if(market==='KR')t=day+6.5*3600+60;
   if(market==='US'){
    // Derive UTC offset with Intl, including DST, for a local 16:00 close.
    const noon=new Date((day+12*3600)*1000);const parts=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',hour:'numeric',hourCycle:'h23'}).formatToParts(noon);const local=Number(parts.find(x=>x.type==='hour').value),offset=local-12;t=day+(16-offset)*3600+60;
   }
   groups[s].bars.push({ts:t,date:r.date,price});
  }
  if(!Object.keys(groups).length)throw Error('CSV에 데이터가 없습니다.');
  for(const g of Object.values(groups)){g.bars.sort((a,b)=>a.ts-b.ts);if(g.bars.length<2)throw Error('종목별로 최소 2일의 가격이 필요합니다.');}
  return {groups,rows:rows.length};
 }
 const uploads={};
 function available(series,raw){const bars=series.bars,t0=ts(raw.start),t1=ts(raw.end)+DAY,before=bars.filter(b=>b.ts<=t0),inside=bars.filter(b=>b.ts>t0&&b.ts<t1);const range={start:bars[0]?.date,end:bars.at(-1)?.date};
  if(!before.length||before.at(-1).ts<t0-7*DAY||!inside.length||inside.at(-1).ts<ts(raw.end)-7*DAY)throw Object.assign(Error('요청한 기간을 충분히 덮는 데이터가 없습니다.'),{detail:{symbol:series.symbol,status:'기간 제한',message:`${series.symbol}: 가용 기간 ${range.start} ~ ${range.end}. 시작 이전 가격도 필요합니다.`,available:range}});
  for(let i=1;i<inside.length;i++)if(inside[i].ts-inside[i-1].ts>8*DAY)throw Object.assign(Error('데이터 공백'),{detail:{symbol:series.symbol,status:'자료 부족',message:'8일을 넘는 데이터 공백이 있습니다.'}});
  return {symbol:series.symbol,name:series.name,status:'계산 가능',available:range,source:series.source,version:series.version,fetchedAt:series.fetchedAt};
 }
 const catalog=()=>({counts:[{market:'CSV',source:'현재 브라우저 세션',count:Object.keys(uploads).filter(s=>s!=='KRW=X').length}],sync:null,notice:'단독 실행 버전입니다. 전체 종목 동기화·외부 조회는 Python 서버를 실행한 후 사용할 수 있습니다. CSV 분석은 여기서 바로 가능합니다.'});
 async function api(path,body){
  const url=new URL(path,'http://local');
  if(url.pathname==='/api/health')return {ok:true,token:'standalone',version:'1.0',catalog:catalog()};
  if(url.pathname==='/api/catalog')return catalog();
  if(url.pathname==='/api/catalog/sync')throw Error('전체 종목 동기화는 Python 서버 실행 후 사용할 수 있습니다. 이 버전에서는 종목 코드를 입력하고 CSV로 분석할 수 있어요.');
  if(url.pathname==='/api/import'){if(body.confirmAdjusted!==true)throw Error('조정 가격 여부를 확인해 주세요.');const result=parseCSV(body.text);Object.assign(uploads,result.groups);return {symbols:Object.keys(result.groups),rows:result.rows};}
  if(url.pathname==='/api/search'){
   const mode=url.searchParams.get('mode')||'live',query=(url.searchParams.get('q')||'').toLowerCase(),market=url.searchParams.get('market');
   if(mode!=='live')throw Error('실제 데이터 분석만 지원합니다.');
   const source=Object.values(uploads).filter(x=>x.symbol!=='KRW=X');
   const items=source.filter(x=>(!market||x.market===market)&&(x.symbol+' '+x.name).toLowerCase().includes(query)).map(({bars,...x})=>x);
   if(!query.toUpperCase().startsWith('DEMO-')&&/^(?:\d{6}(?:\.(?:ks|kq))?|[a-z][a-z0-9.\-]{0,14})$/.test(query)){
    const s=/^\d{6}$/.test(query)?query+'.KS':query.toUpperCase(),m=/\.(KS|KQ)$/.test(s)?'KR':'US';if(!items.some(x=>x.symbol===s)&&(!market||market===m))items.push({symbol:s,name:s,market:m,currency:m==='KR'?'KRW':'USD',type:'코드 직접 조회',source:'direct'});
   }
   return {items,notice:'단독 실행: 업로드된 CSV·코드 직접 선택. 전체 검색·외부 조회는 Python 서버에서 사용할 수 있습니다.'};
  }
  if(url.pathname==='/api/backtest'){
   validate(body);const mode=body.mode||'live',symbols=[...new Set(body.portfolios.flatMap(p=>p.assets.map(a=>a.symbol)))],series={},checks=[],errors=[];
   if(mode!=='live'||symbols.some(s=>s.trim().toUpperCase().startsWith('DEMO-')))throw Error('실제 데이터 분석만 지원합니다.');
   const source=uploads;
   const needsFX=symbols.some(s=>(source[s]?.currency||(/\.(KS|KQ)$/.test(s)?'KRW':'USD'))==='USD'),fxSymbol='KRW=X';
   for(const s of [...symbols,...(needsFX?[fxSymbol]:[])]){
    if(!source[s]){errors.push({symbol:s,status:'자료 부족',message:'이 종목의 CSV를 업로드하거나 Python 서버를 실행해 실제 데이터를 조회해 주세요.'});continue}
    try{checks.push(available(source[s],body));series[s]=source[s]}catch(e){errors.push(e.detail||{symbol:s,status:'자료 부족',message:e.message})}
   }
   if(errors.length)throw Object.assign(Error('일부 종목의 데이터를 확인할 수 없어 계산을 중단했습니다.'),{payload:{details:errors,checked:checks}});
   const fxBars=needsFX?series[fxSymbol].bars:[];delete series[fxSymbol];
   const results=backtest(body,series,fxBars);
   return {results,data:checks,mode,config:body,model:'배당 재투자 수정주가 · 가상 소수단위 · 원화 평가'};
  }
  throw Error('이 기능은 Python 서버 실행 후 사용할 수 있습니다.');
 }
 root.FolioOffline={api,backtest,parseCSV,validate,available};
 if(typeof module!=='undefined')module.exports=root.FolioOffline;
})(typeof window!=='undefined'?window:globalThis);
