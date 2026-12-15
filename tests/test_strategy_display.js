const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=name=>fs.readFileSync(path.join(__dirname,'../static',name),'utf8');

test('strategy, experiment and portfolio views omit API pricing controls',()=>{
  for(const name of ['home.html','portfolio.html','strategy_hub.html','experiment.html','strategy_hub.js','strategy_charts.js','experiment.js','weekly.js']){
    assert.doesNotMatch(source(name),/w-budget|w-cost|API 비용|예상 추가 비용|rateInput|rateCached|rateOutput|usd\(|\$0\.01|일일 예산/);
  }
  assert.match(source('strategy_hub.js'),/거래·환전 비용/);
  assert.doesNotMatch(source('home.html'),/preview-chart/);
});
test('saved weekly results hide old accounting messages and retain investment metrics',()=>{
 const window={}, elements={}, panels=[];
 const html=source('strategy_hub.html');
 const $=k=>elements[k]??=( {
   elements:{start:{value:'2025-01-01'},end:{value:'2025-12-31'},monthly:{parentElement:{}}},
   parentElement:{},setAttribute(){},after(){},addEventListener(){},before(){},
   insertAdjacentHTML(_,v){panels.push(v)},querySelectorAll(){return [$('#p0'),$('#p1')]}
 });
 vm.runInNewContext(source('weekly.js'),{window,location:{search:''},URLSearchParams});
 const ui=window.weeklyHub({$,$$:()=>[],busy:()=>false,esc:String,pct:String,currentSymbols:()=>[]});
 $('#w-day').value='2025-01-08';
 ui.details({results:[],config:{choices:['agent']},decisions:{},status:'paused',notice:'예산 부족 · 다음 요청에 약 $0.0030의 여유가 필요합니다.',next:'2025-01-08',calendar:['2025-01-08'],market:{[Date.parse('2025-01-08')/1000]:{}}},[]);
 assert.doesNotMatch(panels.join(''),/\$|예산|요금|과금/);
 assert.match(panels.join(''),/분석 한도/);
 for(const id of Object.keys(elements).filter(k=>k.startsWith('#w-')&&k!=='#w-resume'&&k!=='#w-day'&&k!=='#w-log')){
  assert.ok(html.includes('id="'+id.slice(1)+'"'),id);
 }
});

async function exampleForm(page, search='', pending=null){
  const nodes={}, calls=[];
  const $=key=>nodes[key]??={
    value:'',parentElement:{},querySelectorAll:()=>[],after(){},setAttribute(){},
    addEventListener(){},dispatchEvent(){},
  };
  const fields=['start','end','capital','monthly','feeKR','feeUS','feeFX','riskFree','cashKRW','cashUSD'];
  const elements=Object.fromEntries(fields.map(name=>[name,$(name)]));
  $('#hub-form').elements=$('#pf-form').elements=elements;
  $('#candidate-picker').restoreSymbols=(symbols)=>{$('[name="symbols"]').value=symbols.join(',');};
  const window={confirm:()=>false,FolioAccount:{
    header(){},refresh(){},getJob:async()=>{throw Error('expired')},user:()=>({id:1}),request:async(url,payload)=>{calls.push({url,payload});return {ready:true};},
  }};
  const context={window,document:{querySelector:$,querySelectorAll:()=>[]},URLSearchParams,location:{search},
    sessionStorage:{getItem:()=>pending},Event,FormData:class extends Map{
      constructor(){super(fields.map(name=>[name,$(name).value]));}
    }};
  if(page==='strategy_hub')vm.runInNewContext(source('weekly.js'),context);
  await vm.runInNewContext(source(page+'.js'),context);
  calls.length=0;
  return {$,calls,window};
}

test('weekly example fills both rules without confirming or starting a comparison',async()=>{
  const {$,calls}=await exampleForm('strategy_hub');
  $('#hub-load-preset').onclick();
  assert.equal($('capital').value,10000000);
  assert.equal($('[name="symbols"]').value,'005930.KS,AAPL');
  assert.match($('#w-text').value,/삼성전자와 애플/);
  assert.equal(($('#w-rules').innerHTML.match(/data-symbol=/g)||[]).length,2);
  assert.doesNotMatch(source('strategy_hub.html'),/w-confirm|legacy-tab|weekly-tab|포트폴리오 전략 비교/);
  $('capital').value=123;
  $('#hub-load-preset').onclick();
  assert.equal($('capital').value,123);
  assert.deepEqual(calls,[]);
});

test('old portfolio links open the weekly form and both new examples load without requests',async()=>{
  const {$,calls,window}=await exampleForm('strategy_hub','?mode=portfolio');
  assert.doesNotMatch(source('home.html'),/mode=portfolio/);
  $('#hub-preset-kr').onclick();
  assert.equal($('[name="symbols"]').value,'005930.KS,000660.KS');
  assert.match($('#w-rules').innerHTML,/data-key="everyWeeks" value="4"/);
  window.confirm=()=>true;
  $('#hub-preset-us').onclick();
  assert.equal($('[name="symbols"]').value,'SPY,QQQ');
  assert.match($('#w-rules').innerHTML,/value="above60" selected/);
  assert.match($('#w-rules').innerHTML,/value="below60" selected/);
  assert.equal(($('#w-rules').innerHTML.match(/data-symbol=/g)||[]).length,2);
  assert.deepEqual(calls,[]);
});

test('diagnosis presets fill holdings and cash, respect cancellation and never submit',async()=>{
  const {$,calls,window}=await exampleForm('portfolio');
  const load=key=>{$('#pf-preset-select').value=key;$('#pf-load-preset').onclick();};
  load('balanced_kr_us');
  assert.match($('#pf-holdings').innerHTML,/SPY/);
  assert.equal(($('#pf-holdings').innerHTML.match(/class="pf-row"/g)||[]).length,3);
  assert.equal($('cashUSD').value,'300');
  load('us_tech_focus');
  assert.equal($('cashUSD').value,'300');
  window.confirm=()=>true;
  load('us_tech_focus');
  assert.match($('#pf-holdings').innerHTML,/MSFT/);
  assert.equal(($('#pf-holdings').innerHTML.match(/class="pf-row"/g)||[]).length,5);
  load('kr_core_etf');
  assert.match($('#pf-holdings').innerHTML,/KODEX 200/);
  assert.equal(($('#pf-holdings').innerHTML.match(/class="pf-row"/g)||[]).length,7);
  assert.deepEqual(calls,[]);
});

test('weekly model table pairs each account with its own decision and fills',()=>{
 const nodes={},window={},date='2025-01-08',models=['gpt-5.4-mini','gpt-5.4-nano'];
 const $=k=>nodes[k]??={elements:{start:{value:date},end:{value:date},monthly:{parentElement:{}}},
   parentElement:{},setAttribute(){},after(){},addEventListener(){},before(){},
   insertAdjacentHTML(){},querySelectorAll(){return [$('#p0'),$('#p1')]}};
 vm.runInNewContext(source('weekly.js'),{window,location:{search:''},URLSearchParams});
 const ui=window.weeklyHub({$,$$:()=>[],busy:()=>false,esc:String,money:String,pct:String,currentSymbols:()=>[]});
 $('#w-day').value=date;
 const results=models.map((model,i)=>({model,label:model,category:'agent',metrics:{mdd:0},
   points:[{date,value:100,cash:0,drawdown:0}],signals:[],
   trades:i?[]:[{date:'2025-01-09',signalAt:date,symbol:'AAPL',side:'매수',amountKRW:100}]}));
 ui.details({results,config:{choices:['agent'],tradeModels:models},calendar:[date],
   market:{[Date.parse(date)/1000]:{}},status:'completed',
   decisions:{[date]:{answer:{action:'TARGET',targets:[{symbol:'AAPL',pct:100}],reason:'상승 추세'}}},
   otherDecisions:{[models[1]]:{[date]:{answer:{action:'HOLD',reason:'변동성 확대'}}}}},['red','blue']);
 assert.match($('#w-log').innerHTML,/mini.*AAPL 100%.*2025-01-09.*매수.*상승 추세.*nano.*기존 보유 유지.*체결 없음.*변동성 확대/s);
});

test('lost jobs unlock the diagnosis and strategy forms',async()=>{
 const portfolio=await exampleForm('portfolio','','expired');
 assert.equal(portfolio.$('#pf-status').textContent,'expired');
 assert.equal(portfolio.$('#pf-submit').disabled,false);
 const hub=await exampleForm('strategy_hub','','expired');
 assert.equal(hub.$('#hub-status').textContent,'expired');
 assert.equal(hub.$('#hub-form').inert,false);
 assert.equal(typeof hub.$('#w-preview').onclick,'function');
});

test('weekly preview needs no confirmation and unsynced text still blocks execution',async()=>{
 const {$,calls}=await exampleForm('strategy_hub');
 $('#hub-preset-kr').onclick();
 $('#hub-status').scrollIntoView=()=>{};
 $('#w-preview').onclick();
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(calls.length,1);
 assert.equal(calls[0].url,'/api/hub/weekly');
 assert.equal(calls[0].payload.preview,true);
 assert.equal('confirmed' in calls[0].payload,false);
 $('#w-text').value='다른 조건';
 $('#w-text').oninput();
 $('#w-preview').onclick();
 assert.equal(calls.length,1);
 assert.match($('#w-summary').textContent,/매매 규칙 만들기/);
});

test('strategy method tabs hide detail rules before AI generation and show immediately in manual mode',async()=>{
 const {$,calls,window}=await exampleForm('strategy_hub');
 assert.equal($('#w-ai-box').hidden,false);
 assert.equal($('#w-manual-box').hidden,true);
 assert.equal($('#w-rules-wrap').hidden,true);

 $('[name="symbols"]').value='AAPL';
 $('#w-tab-manual').onclick();
 assert.equal($('#w-ai-box').hidden,true);
 assert.equal($('#w-manual-box').hidden,false);
 assert.equal($('#w-rules-wrap').hidden,false);

 $('#w-tab-ai').onclick();
 assert.equal($('#w-ai-box').hidden,false);
 assert.equal($('#w-rules-wrap').hidden,true);

 window.confirm=()=>true;
 $('#hub-load-preset').onclick();
 assert.equal($('#w-ai-box').hidden,false);
 assert.equal($('#w-rules-wrap').hidden,false);
 assert.deepEqual(calls,[]);
});

test('rendering unchanged search results preserves the current strategy',()=>{
 const nodes={};let changes=0;
 const $=k=>nodes[k]??={dataset:{},value:'',querySelector:$,querySelectorAll:()=>[],addEventListener(){},
   replaceChildren(){},setAttribute(){},append(){},dispatchEvent(){changes++}};
 vm.runInNewContext(source('candidate-picker.js'),{document:{querySelector:$,createElement:()=>$('button')},Event});
 const picker=$('#candidate-picker');
 picker.restoreSymbols(['AAPL']);
 picker.restoreSymbols(['AAPL']);
 assert.equal(changes,1);
 picker.restoreSymbols([]);
 assert.equal(changes,2);
});

test('weekly comparison uses one radio group and the lab defaults to mini for data comparisons',()=>{
 const hub=source('strategy_hub.html'),lab=source('experiment.html');
 assert.match(hub,/<h1>내 투자 전략 vs AI<\/h1>/);
 assert.match(lab,/<h1>AI 투자 실험실<\/h1>/);
 assert.equal((hub.match(/type="radio" name="tradeModel"/g)||[]).length,3);
 assert.equal((hub.match(/name="tradeModel"[^>]+checked/g)||[]).length,1);
 assert.doesNotMatch(hub,/checkbox" name="tradeModel"/);
 assert.deepEqual([...hub.matchAll(/name="weeklySource" value="(\w+)"/g)].map(m=>m[1]),['fundamentals','macro','news']);
 assert.doesNotMatch(hub,/name="weeklySource"[^>]+checked/);
 assert.match(lab,/name="compareMode" value="data" checked/);
 assert.match(lab,/<option value="gpt-5.4-mini" selected>/);
 assert.equal((lab.match(/type="checkbox" name="model"[^>]+checked/g)||[]).length,2);
});

test('strategy dashboard cleans internal metric tags, converts tickers to Korean names, and formats report bullets',()=>{
 const window={};
 const doc={querySelector:()=>null,querySelectorAll:()=>[]};
 vm.runInNewContext(source('strategy_charts.js'),{window,document:doc,URL,Blob,setTimeout});
 const dash=window.StrategyDashboard;
 const nameMap=dash.buildNameMap({
  priceSeries:{
   '005930.KS':{name:'삼성전자'},
   'AAPL':{name:'Apple Inc. - Common Stock'},
  },
  data:[{symbol:'000660.KS',name:'SK하이닉스'}],
 });
 assert.equal(dash.labelFor('005930.KS',nameMap),'삼성전자');
 assert.equal(dash.labelFor('AAPL',nameMap),'Apple Inc.');
 assert.equal(dash.labelFor('000660.KS',nameMap),'SK하이닉스');
 const raw='005930.KS은 강세를 보였고 (final, twr, sharpe) [2025-01-15, 2025-02-12] 현금 비중이 높았습니다 (avgCash) [cashPct, fx, 005930.KS]. AAPL과 000660.KS는 변동성이 컸습니다.';
 const cleaned=dash.cleanProse(raw,nameMap);
 assert.doesNotMatch(cleaned,/\(final|\(avgCash|\[cashPct|\[2025-01-15|005930\.KS|000660\.KS/);
 assert.match(cleaned,/삼성전자는 강세를 보였고/);
 assert.match(cleaned,/Apple Inc\.와 SK하이닉스는|Apple Inc\.과 SK하이닉스는/);
 const bullets=dash.renderBulletsHtml(raw,nameMap);
 assert.match(bullets,/<ul class="dash-bullet-list"><li>.*<\/li><li>.*<\/li><\/ul>/);
 const src=source('strategy_charts.js');
 assert.match(src,/METRIC_KEY_LABELS/);
 assert.match(src,/최종 평가액/);
 assert.match(src,/data-day-filter="trades"/);
 assert.match(src,/data-day-filter="buy"/);
 assert.match(src,/data-day-filter="sell"/);
 assert.match(src,/data-jump-day=/);
 assert.match(src,/AI 매매 체결일/);
});

test('strategy hub exposes detailed interactive guides for all nine comparison strategies',async()=>{
 const html=source('strategy_hub.html');
 for(const id of ['hold','sma','rsi','agent','regime','vol_target','dual','ensemble','bollinger']){
  assert.match(html,new RegExp(`data-guide-open="${id}"`),id);
 }
 const {$,window}=await exampleForm('strategy_hub');
 assert.equal(window.STRATEGY_GUIDES.length,9);
 assert.match($('#w-guide-tabs').innerHTML,/시장 국면 전환/);
 assert.match($('#w-guide-tabs').innerHTML,/볼린저밴드 평균회귀/);
 assert.match($('#w-guide-body').innerHTML,/매주 판단 규칙/);
 assert.match($('#w-guide-body').innerHTML,/고변동성 국면/);
 $('#w-guide-all').onclick();
 assert.equal($('#w-guide-tabs').hidden,true);
 assert.match($('#w-guide-body').innerHTML,/변동성 타기팅.*듀얼 모멘텀.*기술적 지표 앙상블.*볼린저밴드 평균회귀/s);
});

test('weekly information pair selects three sources and restores manual selection',async()=>{
  const nodes={},window={},events={},calls=[];
  const $=k=>nodes[k]??={elements:{start:{value:'2025-01-01'},end:{value:'2025-04-01'}},
    parentElement:{},setAttribute(){},addEventListener(t,fn){if(k==='#hub-form')events[t]=fn;},after(){},scrollIntoView(){}};
  const boxes=['fundamentals','macro','news'].map(value=>({value,checked:value==='news'}));
  const $$=key=>({
    '[name=classic]:checked':[{value:'agent'}], '[name=tradeModel]:checked':[{value:'gpt-5.4-mini'}],
    '[name=weeklySource]':boxes,'[name=weeklySource]:checked':boxes.filter(x=>x.checked)
  })[key]||[];
  vm.runInNewContext(source('weekly.js'),{window,location:{search:''},URLSearchParams});
  window.weeklyHub({$,$$,busy:()=>false,esc:String,currentSymbols:()=>[],buildPayload:()=>({}),
    guard:async()=>{},setBusy(){},A:{request:async(u,p)=>{calls.push(p);return {weeks:13};}}});
  $('#w-pair').checked=true;
  events.input({});
  assert.ok(boxes.every(n=>n.checked && n.disabled));
  assert.equal($('#w-run').textContent,'두 AI와 비교하기');
  await $('#w-check').onclick();
  assert.equal(calls[0].compareSources,true);
  assert.deepEqual([...calls[0].sources],['fundamentals','macro','news']);
  $('#w-pair').checked=false;
  events.input({});
  assert.ok(boxes.every(n=>!n.disabled));
  assert.deepEqual(boxes.map(n=>n.checked),[false,false,true]);
});
