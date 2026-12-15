const test=require('node:test'),assert=require('node:assert/strict');
const report=require('../static/experiment-results.js');
test('model prices separate cached tokens and reject unknown usage',()=>{
 const r={inputTokens:1000,cachedInputTokens:200,outputTokens:100,usageAvailable:true};
 const c={model:'gpt-5.4',decisions:[{usage:{records:[r]}}]};
 assert.deepEqual(report.usage(c),{tokens:1100,usd:.00355});
 c.model='gpt-5.4-mini';
 assert.equal(report.usage(c).usd,.001065);
 r.usageAvailable=false;
 assert.equal(report.usage(c),null);
});
test('regimes classify threshold months and leave missing months blank',()=>{
 const m=[.02,-.02,0,.04].map((v,month)=>({month,return:v}));
 assert.deepEqual(report.regimes(m,m.slice(0,3)),[{count:2,value:null},{count:1,value:-.02},{count:1,value:0}]);
});
test('break even requires positive excess and matched inputs',()=>{
 const a={model:'a',cost:{usd:2},ret:.125,decisions:[{date:'d',evidenceHash:'x'}]};
 const b={...a,model:'b',cost:{usd:1},ret:0};
 assert.equal(report.sameInput(a,b),true);
 assert.equal(report.breakEven(a,b,1500),'12,000원');
 b.ret=.2;
 assert.match(report.breakEven(a,b,1500),/불가/);
 b.decisions=[{date:'d',evidenceHash:'y'}];
 assert.equal(report.sameInput(a,b),false);
});
test('unchanged allocations count transitions, not trades',()=>{
 const decisions=[20,20,50].map(w=>({answer:{allocation:{a:w,__CASH__:100-w}}}));
 assert.equal(report.consistency({decisions}),.5);
 assert.equal(report.consistency({decisions:decisions.slice(1,2)}),null);
});
test('six local tabs support incomplete runs, paired results, validation exclusions and exchange rate changes',()=>{
 const buttons=Array.from({length:6},()=>({setAttribute(){},focus(){}}));
 const panels=buttons.map(()=>({})),fx={checkValidity:()=>true,valueAsNumber:1500},cost={};
 const root={querySelectorAll:()=>buttons,querySelector:k=>k.includes('input')?fx:k.includes('cost')?cost:panels[Number(k.slice(-1))]};
 const opts={esc:String,pct:String,pctHtml:String,money:String,modes:{price:'주가',news:'뉴스'},lengths:{medium:'중간'}};
 const cell={id:'a',status:'completed',model:'gpt-5.4',data:'price',length:'medium',repeat:1,
  result:{metrics:{return:.05,mdd:-.1},trades:[]},decisions:[{date:'d',evidenceHash:'e',usage:{records:[
   {inputTokens:1000,cachedInputTokens:0,outputTokens:100,usageAvailable:true}]}}]};
 const data={config:{capital:1000000},cells:[cell,{...cell,id:'b',data:'news',result:{...cell.result,metrics:{return:.1}}},
  {...cell,id:'c',model:'gpt-5.4-mini'},{...cell,id:'d',model:'excluded'},{status:'pending'}],baselines:[],
  validation:{strategyVerdicts:Object.fromEntries(['a','b','c','d'].map(id=>[id,{blockedFromRanking:id==='d'}]))}};
 report.mount(root,data,opts);
 assert.match(root.innerHTML,/\+5\.00%p/);
 assert.doesNotMatch(root.innerHTML,/excluded|NaN/);
 assert.match(cost.innerHTML,/추가 비용 회수 불가/);
 for(const [i,b] of buttons.entries()){
  b.onclick();assert.deepEqual(panels.map(x=>x.hidden),buttons.map((_,j)=>j!==i));
 }
 const prev=cost.innerHTML;fx.valueAsNumber=1200;fx.oninput();assert.notEqual(prev,cost.innerHTML);
});
test('signed return bars share zero and ignore missing metrics',()=>{
 const html=report.bars([{label:'loss',value:-.1,text:'-10%'},{label:'gain',value:.2,text:'+20%'},{label:'missing',value:null}]);
 assert.match(html,/left:25%;width:25%/);
 assert.match(html,/left:50%;width:50%/);
 assert.doesNotMatch(html,/missing|NaN/);
 assert.match(report.bars([{label:'flat',value:0,text:'0%'}]),/width:0%/);
});
test('saved comparison paths respect exclusions and allow labelled legacy references only',()=>{
 const data={validation:{overallStatus:'unverifiable',blockedStrategyIds:['bad','old'],
 strategyVerdicts:{bad:{status:'fail',blockedFromRanking:true},old:{status:'unverifiable',blockedFromRanking:true},good:{blockedFromRanking:false}}}};
 assert.equal(report.eligible(data,'good'),true);
 assert.equal(report.eligible(data,'old'),false);
 data.engineVersion='unified-1.1';
 assert.equal(report.eligible(data,'old'),true);
 assert.equal(report.eligible(data,'bad'),false);
 assert.equal(report.eligible(data,'unknown'),false);
});
function narrative(returns,blocked=[],legacy=false){
 const root={querySelectorAll:()=>[],querySelector:()=>({checkValidity:()=>true,valueAsNumber:1500})};
 const cells=returns.map((ret,i)=>({id:String(i),model:'model',data:i%2?'news':'price',length:'short',repeat:1+Math.floor(i/2),
  status:'completed',decisions:[],result:{metrics:{return:ret,mdd:-.12},trades:[],monthly:[{month:'01',return:-.01}]},
  behavior:{avgCashWeight:i%2?.1:.2}}));
 const data={compareMode:'data',config:{capital:1000000,repeats:2},cells,
  baselines:[{id:'hold',label:'매수 후 보유',metrics:{return:-.06,mdd:-.15},monthly:[{month:'01',return:-.04}]}],
  validation:{strategyVerdicts:Object.fromEntries(['base:hold',...cells.map(c=>c.id)].map(id=>[id,{blockedFromRanking:blocked.includes(id)}]))}};
 if(legacy){data.engineVersion='unified-1.1';data.validation.overallStatus='unverifiable';}
 report.mount(root,data,{esc:String,pct:x=>(x*100).toFixed(2)+'%',pctHtml:String,money:x=>x==null?'—':x+'원',modes:{price:'주가',news:'뉴스'},lengths:{short:'짧음'}});
 return root.innerHTML;
}
test('explains losses, cash, drawdowns, matched repeats and down months',()=>{
 const html=narrative([-.1,-.05,-.08,-.03]);
 for(const text of ['모든 조건에서 손실','2.00%p (약 20000원) 높았습니다','3.00%p 덜 떨어졌습니다','2쌍 중 2쌍','하락 구간 1개월','평균 현금 비중은 10.00%'])assert.ok(html.includes(text),text);
});
test('ties, excluded runs and legacy results do not produce false winners',()=>{
 assert.match(narrative([.01,.01]),/같습니다/);
 assert.match(narrative([-.08,.2],['1']),/20000원\) 낮았습니다/);
 for(const h of [narrative([.01,.01]),narrative([-.08,.2],['1']),narrative([.1,.2],[],true),narrative([])])assert.doesNotMatch(h,/가장 높았습니다|NaN|undefined/);
});
test('strategy tab prepares ranked bar, scatter and multi-model heatmap datasets',()=>{
 const ai=[
  {name:'gpt-5.4-mini · 주가 · 짧음',model:'gpt-5.4-mini',data:'price',length:'short',ret:-.041,result:{metrics:{mdd:-.0984,sharpe:-.81,final:9589800}}},
  {name:'gpt-5.4-mini · 주가 + 재무 · 짧음',model:'gpt-5.4-mini',data:'fundamentals',length:'short',ret:-.0159,result:{metrics:{mdd:-.0841,sharpe:-.25,final:9841011}}},
  {name:'gpt-5.4-nano · 주가 · 짧음',model:'gpt-5.4-nano',data:'price',length:'short',ret:-.0434,result:{metrics:{mdd:-.1076,sharpe:-.73,final:9565726}}},
  {name:'gpt-5.4-nano · 주가 + 재무 · 짧음',model:'gpt-5.4-nano',data:'fundamentals',length:'short',ret:-.011,result:{metrics:{mdd:-.0792,sharpe:-.17,final:9889695}}},
 ];
 const base=[{id:'hold',name:'매수 후 보유',ret:-.0021,result:{metrics:{mdd:-.08,sharpe:-.05,final:9979000}}}];
 const viz=report.buildStrategyChartData(ai,base,{modes:{price:'주가',fundamentals:'주가 + 재무'},lengths:{short:'짧음'}});
 assert.deepEqual(viz.models,['gpt-5.4-mini','gpt-5.4-nano']);
 assert.deepEqual(viz.xLabels,['주가','주가 + 재무']);
 assert.deepEqual(viz.yLabels,['gpt-5.4-mini · 짧음','gpt-5.4-nano · 짧음']);
 assert.equal(viz.hasHeatmap,true);
 assert.equal(viz.heatmapCells.length,4);
 assert.equal(viz.points[0].mddAbs,.0984);
 assert.equal(viz.basePoints[0].id,'hold');
 const html=narrative([-.041,-.0159,-.0434,-.011]);
 assert.match(html,/data-chart="bar"/);
 assert.match(html,/data-chart="scatter"/);
 assert.match(html,/data-chart="heatmap"/);
 assert.match(html,/data-strat-metric="mdd"/);
 assert.match(html,/er-hm-table/);
 assert.match(html,/er-hm-best/);
});

test('cost includes each failed attempt once after recovery',()=>{
 const d={usage:{records:[{inputTokens:1000,cachedInputTokens:0,outputTokens:100,usageAvailable:true}]}};
 const c={model:'gpt-5.4-mini',decisions:[d,d],failedAttempts:[d]};
 assert.equal(report.usage(c).tokens,3300);
 assert.ok(Math.abs(report.usage(c).usd-.0036)<1e-10);
});

test('CSV exports all completed conditions and baselines with matching dated reasons',()=>{
 const trade={signalAt:'2025-01-01T00:00:00Z',date:'2025-01-02T21:01:00Z',symbol:'AAPL',name:'A, "B"',side:'매도',feeKRW:0};
 const point={date:'2025-01-02',value:9500,units:{AAPL:0},weights:{AAPL:0},drawdown:-.05};
 const cell={id:'one',model:'gpt-5.4-mini',data:'price',length:'short',repeat:2,status:'completed',
  result:{trades:[trade],points:[point]},decisions:[{date:'2025-01-01',answer:{allocation:{AAPL:0},rationale:'=수식, "주의"\n매도',evidenceIds:['price:AAPL']}}]};
 const data={id:'exp-csv',config:{symbols:['AAPL']},cells:[cell,{...cell,id:'failed',status:'failed'}],
  baselines:[{id:'hold',label:'매수 후 보유',trades:[],points:[point]}]};
 const labels={modes:{price:'주가'},lengths:{short:'짧음'}};
 const trades=report.experimentCsv(data,'trades',labels);
 assert.ok(trades.startsWith('\ufeff실험 ID'));
 assert.ok(trades.includes('주가,짧음,2'));
 assert.ok(trades.includes('"A, ""B"""'));
 assert.ok(trades.includes(',0,"\'=수식, ""주의""\n매도",price:AAPL'));
 assert.ok(!trades.includes('failed'));
 const ledger=report.experimentCsv(data,'ledger',labels).split('\r\n');
 assert.equal(ledger.length,3);
 assert.ok(ledger[0].endsWith('AAPL_수량,AAPL_비중(%)'));
 assert.ok(ledger[1].endsWith(',-5,0,0'));
 assert.ok(ledger[2].includes('base:hold,매수 후 보유'));
});
