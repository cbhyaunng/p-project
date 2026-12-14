const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const script = fs.readFileSync(require.resolve('../static/portfolio.js'),'utf8');

async function render(partial,review) {
  const controls = ['holdings','currency','sector','assetClass','listingMarket'].map(group=>({dataset:{group},setAttribute(){}}));
  const nodes = {};
  const $ = key=>nodes[key]??={querySelectorAll:()=>[],addEventListener(){},scrollIntoView(){}};
  $('#pf-results').querySelectorAll=()=>controls;
  const valuation = {valuationComplete:!partial,missingPrices:partial?[{symbol:'B',reason:'자료 부족'}]:[],
    holdings:[{name:'A&B',symbol:'A',weight:.6,valueKRW:60,currentPrice:60,quantity:1}],
    totals:{cashWeight:.4,totalKRW:100,holdingsKRW:60,cashTotalKRW:40,valuedCount:1,holdingCount:partial?2:1},
    concentration:{effectiveHoldings:1.92},exposures:{currency:{KRW:1},sector:{Technology:.6},assetClass:{주식:.6,현금:.4},listingMarket:{한국:.6}}};
  const advice={summary:'종합',strengths:[],risksPriorities:[],holdingReviews:[],scenarios:[{targetWeights:{A:50,__CASH__:50}}]};
  const data={kind:'portfolio',valuation,quant:{},tradingAgents:review||{status:'completed',advice,agents:[{status:'omitted'}]}};
  const calls=[];
  const window={FolioAccount:{header(){},user:()=>({id:1}),refresh(){},request:async url=>{calls.push(url);return url.includes('saved')?data:{ready:true}}}};
  await vm.runInNewContext(script,{window,document:{querySelector:$,querySelectorAll:()=>[]},location:{search:'?saved=test'},sessionStorage:{getItem:()=>null},URLSearchParams});
  for(const control of controls){
    control.onclick();
    const chart=$('#pf-allocation').innerHTML;
    assert.equal((chart.match(/<circle /g)||[]).length,control.dataset.group==='currency'?1:2);
    assert.doesNotMatch(chart,/NaN|undefined|Infinity/);
  }
  assert.equal(calls.length,2);
  return $('#pf-results').innerHTML;
}
test('saved portfolio compares current and target percentages without new requests',async()=>{
 const html=await render(false);
 assert.match(html,/A&amp;B/);
 assert.match(html,/-10.00%p/);
 assert.match(html,/전문 분석 0\/1/);
 assert.match(html,/자료 부족/);
});
test('incomplete valuation labels subtotal and hides target changes',async()=>{
 const html=await render(true);
 assert.match(html,/평가 가능 금액/);
 assert.doesNotMatch(html,/pf-target/);
});

test('partial diagnosis displays failed-only retry and escaped agreement',async()=>{
  const result={engine:{name:'Finvestige'},status:'partial',retryRoles:['macro'],
    agents:[{label:'거시경제 분석',status:'failed',error:'연결 실패'}],
    advice:{summary:'요약',strengths:[],risksPriorities:[],holdingReviews:[],scenarios:[],agreements:['<공통>'],disagreements:['위험']}};
  const html=await render(false,result);
  assert.match(html,/실패한 전문 분석 재시도/);
  assert.match(html,/&lt;공통&gt;/);
  assert.match(html,/의견이 엇갈리는 지점/);
  assert.match(await render(false,{...result,retryRoles:[],advice:null}),/종합 분석만 재시도/);
});

test('strips internal bracket citation tags from saved diagnosis narratives',async()=>{
  const result={engine:{name:'Finvestige'},status:'completed',retryRoles:[],
    agents:[{label:'기업 분석',status:'completed',summary:'AAPL 쏠림 [financial.AAPL][holdings.AAPL].'}],
    advice:{
      summary:'집중 위험이 큽니다 [concentration][macro]. [conditions][metrics:NVDA][metrics:AAPL].',
      strengths:['대형주 구성 [totals][macro].'],
      risksPriorities:[{title:'집중 [concentration]',priority:'high',detail:'편중돼 있습니다 [concentration][macro].'}],
      holdingReviews:[{symbol:'AAPL',positives:'안정적 [metrics:AAPL].',risks:'고평가 [financial.AAPL][holdings.AAPL].',portfolioRole:'비중 조절 필요 [cashWeight].'}],
      scenarios:[{id:'keep',title:'유지',rationale:'단순함 [totals].',tradeoffs:'편중 유지 [risk].',targetWeights:null}],
      agreements:['집중 위험 [equity][risk].'],
      disagreements:['질과 성과 괴리 [financial.NVDA][metrics:NVDA].'],
    }};
  const html=await render(true,result);
  assert.doesNotMatch(html,/\[financial\.|\[holdings\.|\[metrics:|\[concentration\]|\[conditions\]|\[totals\]|\[macro\]|\[risk\]|\[cashWeight\]|\[equity\]/);
  assert.match(html,/집중 위험이 큽니다\./);
  assert.match(html,/AAPL 쏠림\./);
});

test('displays company names instead of raw ticker codes across portfolio diagnosis',async()=>{
  const controls=['holdings','currency','sector','assetClass','listingMarket'].map(group=>({dataset:{group},setAttribute(){}}));
  const nodes={};
  const $=key=>nodes[key]??={querySelectorAll:()=>[],addEventListener(){},scrollIntoView(){}};
  $('#pf-results').querySelectorAll=()=>controls;
  const valuation={valuationComplete:true,missingPrices:[],asOf:'2026-12-13T12:00:00Z',
    holdings:[
      {name:'삼성전자',symbol:'005930.KS',weight:.4,valueKRW:400,currentPrice:70000,quantity:1},
      {name:'SK하이닉스',symbol:'000660.KS',weight:.5,valueKRW:500,currentPrice:200000,quantity:1},
    ],
    totals:{cashWeight:.1,totalKRW:1000,holdingsKRW:900,cashTotalKRW:100,valuedCount:2,holdingCount:2},
    concentration:{effectiveHoldings:2.2},exposures:{currency:{KRW:1},sector:{Technology:.9},assetClass:{주식:.9,현금:.1},listingMarket:{한국:.9}}};
  const quant={correlations:{'005930.KS':{'005930.KS':1,'000660.KS':0.89},'000660.KS':{'005930.KS':0.89,'000660.KS':1}},
    highCorrelationPairs:[{pair:['005930.KS','000660.KS'],correlation:0.89}]};
  const advice={
    summary:'000660.KS 50%, 005930.KS 40%로 반도체 비중이 큽니다.',
    strengths:['005930.KS와 000660.KS 수익성이 양호합니다.'],
    risksPriorities:[{title:'반도체 편중',priority:'high',detail:'000660.KS-005930.KS 상관이 높습니다.'}],
    holdingReviews:[{symbol:'000660.KS',positives:'000660.KS 성장성 우수',risks:'변동성 큼',portfolioRole:'핵심 비중'}],
    agreements:['000660.KS 비중 관리 필요'],disagreements:[],
    scenarios:[{id:'rebalance',title:'비중 조정',rationale:'000660.KS 축소',tradeoffs:'세금 고려',targetWeights:{'005930.KS':40,'000660.KS':40,'__CASH__':20}}],
  };
  const data={kind:'portfolio',valuation,quant,tradingAgents:{engine:{name:'Finvestige'},status:'completed',advice,
    agents:[{label:'기업 분석',status:'completed',summary:'000660.KS와 005930.KS 집중'}]}};
  const window={FolioAccount:{header(){},user:()=>({id:1}),refresh(){},request:async url=>url.includes('saved')?data:{ready:true}}};
  await vm.runInNewContext(script,{window,document:{querySelector:$,querySelectorAll:()=>[]},location:{search:'?saved=kr'},sessionStorage:{getItem:()=>null},URLSearchParams});
  const html=$('#pf-results').innerHTML;
  assert.match(html,/SK하이닉스 50%, 삼성전자 40%로 반도체 비중이 큽니다/);
  assert.match(html,/SK하이닉스-삼성전자 상관이 높습니다/);
  assert.match(html,/삼성전자 · SK하이닉스 \(0\.89\)/);
  assert.match(html,/<b title="000660\.KS">SK하이닉스<\/b>/);
});

test('formats decimal ratios to percentages, fixes Korean particles, and splits multi-sentence blocks into bullets',async()=>{
  const controls=['holdings','currency','sector','assetClass','listingMarket'].map(group=>({dataset:{group},setAttribute(){}}));
  const nodes={};
  const $=key=>nodes[key]??={querySelectorAll:()=>[],addEventListener(){},scrollIntoView(){}};
  $('#pf-results').querySelectorAll=()=>controls;
  const valuation={valuationComplete:true,missingPrices:[],asOf:'2026-12-13T12:00:00Z',
    holdings:[
      {name:'KB금융',symbol:'105560.KS',weight:.5,valueKRW:500,currentPrice:80000,quantity:1},
      {name:'SK하이닉스',symbol:'000660.KS',weight:.5,valueKRW:500,currentPrice:200000,quantity:1},
    ],
    totals:{cashWeight:0,totalKRW:1000,holdingsKRW:1000,cashTotalKRW:0,valuedCount:2,holdingCount:2},
    concentration:{effectiveHoldings:2},exposures:{currency:{KRW:1},sector:{Technology:.5},assetClass:{주식:1},listingMarket:{한국:1}}};
  const data={kind:'portfolio',valuation,quant:{},tradingAgents:{engine:{name:'Finvestige'},status:'completed',
    advice:{summary:'첫째 문장입니다. 둘째 문장입니다.',strengths:[],risksPriorities:[],holdingReviews:[],agreements:[],disagreements:[],scenarios:[]},
    agents:[{label:'정량 분석',status:'completed',summary:'000660.KS는 1년수익률 1.148, 변동성 0.958, MDD -0.647입니다. 105560.KS는 0.185/0.419/-0.219로 완만합니다.'}]}};
  const window={FolioAccount:{header(){},user:()=>({id:1}),refresh(){},request:async url=>url.includes('saved')?data:{ready:true}}};
  await vm.runInNewContext(script,{window,document:{querySelector:$,querySelectorAll:()=>[]},location:{search:'?saved=fmt'},sessionStorage:{getItem:()=>null},URLSearchParams});
  const html=$('#pf-results').innerHTML;
  assert.match(html,/1년수익률 \+114\.8%, 변동성 95\.8%, 최대낙폭 -64\.7%/);
  assert.match(html,/KB금융은 수익률 \+18\.5% · 변동성 41\.9% · 최대낙폭 -21\.9%/);
  assert.match(html,/class="pf-bullet-list"/);
});
