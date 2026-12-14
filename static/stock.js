'use strict';
(async()=>{
const A=window.FolioAccount,$=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),num=n=>n==null?'자료 부족':Number(n).toLocaleString('ko-KR',{maximumFractionDigits:2}),pct=n=>n==null?'자료 부족':num(n*100)+'%';
const labels={positive:'긍정적',neutral:'중립',caution:'주의',insufficient:'자료 부족'};
const fields={last:'최근 수정종가',sma20:'20일 이동평균',sma60:'60일 이동평균',rsi:'RSI (14)',macd:'MACD',signal:'MACD 신호선',volatility:'연환산 변동성',mdd:'최대낙폭',beta:'시장 베타',var95:'일별 VaR 95%',cvar95:'일별 CVaR 95%',returnRate:'관측 기간 수익률'};
const shortName=name=>String(name||'').replace(/\s*-\s*(?:Class\s+[A-Z]\s+)?Common\s+Stock\b.*$/i,'').replace(/,\s*Series\s+\d+\b.*$/i,'').replace(/\s{2,}/g,' ').trim();
const fmtPrice=(v,cur)=>v==null?'자료 부족':cur==='USD'?'$'+Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}):cur==='KRW'?Math.round(Number(v)).toLocaleString('ko-KR')+'원':num(v)+(cur?' '+cur:'');
const fmtBigMoney=(v,cur)=>{
 if(v==null||!Number.isFinite(Number(v)))return '자료 부족';
 const n=Number(v),abs=Math.abs(n),sign=n<0?'-':'';
 if(cur==='KRW'){
  if(abs>=1e12)return `${sign}${(abs/1e12).toFixed(2)}조 원`;
  if(abs>=1e8)return `${sign}${Math.round(abs/1e8).toLocaleString('ko-KR')}억 원`;
  return `${sign}${Math.round(abs).toLocaleString('ko-KR')}원`;
 }
 if(cur==='USD'){
  if(abs>=1e12)return `${sign}$${(abs/1e12).toFixed(2)}T`;
  if(abs>=1e9)return `${sign}$${(abs/1e9).toFixed(1)}B`;
  if(abs>=1e6)return `${sign}$${(abs/1e6).toFixed(1)}M`;
  return `${sign}$${abs.toLocaleString('en-US',{maximumFractionDigits:0})}`;
 }
 return num(n)+(cur?' '+cur:'');
};
const evLabel=id=>id==='FIN'?'재무 자료':id==='PRICE'?'주가·기술 지표':id==='RISK'?'위험 지표':/^NEWS(\d+)$/.test(id)?`뉴스 ${id.slice(4)}`:id;
const cleanProse=value=>{
 let out=String(value??'')
  .replace(/\s*\[[A-Za-z_][A-Za-z0-9_.:,\-\s]*\]/g,'')
  .replace(/\s+([.,;:!?])/g,'$1')
  .replace(/[ \t]{2,}/g,' ')
  .trim();
 const toPct=(v,signed)=>{const n=Number(v);if(!Number.isFinite(n))return v;const p=n*100;return (signed&&p>0?'+':'')+p.toFixed(1)+'%';};
 // Simplify redundant "0.03403(약 3.4%)" -> "약 3.4%"
 out=out.replace(/\b0\.\d{3,}\s*\((약\s*-?\d+(?:\.\d+)?%)\)/g,'$1');
 // Convert raw decimals right after financial/risk labels when not already followed by %
 out=out.replace(/(변동성|연환산\s*변동성|영업이익률|ROE|자기자본이익률(?:\(ROE\))?|95%\s*VaR|95%\s*CVaR|일별\s*VaR\s*95%|일별\s*CVaR\s*95%)\s+(\d+\.\d{2,4})(?!\s*%)/g,(_,l,n)=>`${l} ${toPct(n,false)}`);
 out=out.replace(/(최대\s*낙폭(?:\(MDD\))?|MDD)\s*(-\d+\.\d{2,4})(?!\s*%)/g,(_,l,n)=>`${l} ${toPct(n,false)}`);
 out=out.replace(/(수익률|매출\s*성장(?:률)?)\s+(-?\d+\.\d{2,4})(?!\s*%)/g,(_,l,n)=>`${l} ${toPct(n,true)}`);
 return out;
};
const splitSentences=text=>{
 const clean=String(text||'').trim();
 if(!clean)return [];
 const parts=clean.split(/(?<!\bInc|\bCorp|\bCo|\bLtd|\bvs|\bNo|\d)\.(?:\s+)(?=[가-힣A-Za-z0-9("'])/);
 return parts.map((p,i)=>{const t=p.trim();return !t?'':(i<parts.length-1&&!/[.!?]$/.test(t))?t+'.':t;}).filter(Boolean);
};
function link(url){try{const u=new URL(url);return u.protocol==='https:'&&!u.username?u.href:'';}catch{return '';}}
const term=(key,label)=>StockInsights.definitions[key]?
 `<button type="button" class="st-term" data-term="${key}">${esc(label)}</button>`:esc(label);
const aliases={'MACD 신호선':'signal','MACD':'macd','시장 베타':'beta','베타':'beta','RSI':'rsi','ROE':'returnOnEquity','자기자본이익률':'returnOnEquity','PER':'trailingPE','PBR':'priceToBook','CVaR':'cvar95','VaR':'var95','최대낙폭':'mdd','최대 낙폭':'mdd','MDD':'mdd','수정종가':'last','20일 이동평균':'sma20','60일 이동평균':'sma60','이동평균':'sma','SMA20':'sma20','SMA60':'sma60','연환산 변동성':'volatility','영업이익률':'operatingMargins','매출 성장률':'revenueGrowth','부채비율':'debtToEquity'};
const keys=Object.keys(aliases).sort((a,b)=>b.length-a.length);
const matchTerms=new RegExp('('+keys.map(k=>/^[A-Za-z]/.test(k)?'(?<![A-Za-z])'+k+'(?![A-Za-z])':k).join('|')+')','g');
const explainText=value=>cleanProse(value).split(matchTerms).map((part,i)=>i%2?term(aliases[part],part):esc(part)).join('');
const renderBullets=value=>{
 const items=splitSentences(cleanProse(value));
 if(items.length<=1)return `<p class="st-prose">${explainText(value)}</p>`;
 return `<ul class="st-bullet-list">${items.map(s=>`<li>${explainText(s)}</li>`).join('')}</ul>`;
};
const hideTip=StockInsights.bindHelp();
const metric=(k,l,v,sub='',cls='')=>`<div>${term(k,l)}<strong${cls?' class="'+cls+'"':''}>${esc(v)}</strong>${sub?'<small>'+esc(sub)+'</small>':''}</div>`;
let chartInstance,observer;
function drawChart(r){
 const host=$('#st-chart'),points=r.prices,history=StockInsights.series(points);
 const names={...fields,last:'수정종가',histogram:'MACD 차이',drawdown:'고점 대비 낙폭'};
 const groups={last:['last','sma20','sma60'],rsi:['rsi'],macd:['macd','signal','histogram'],drawdown:['drawdown']};
 const colors={last:'#254fd4',sma20:'#dc8319',sma60:'#008576',rsi:'#6a47c5',macd:'#3058d0',signal:'#d87a11',drawdown:'#2258bf'};
 const format=(key,v)=>v==null?'—':key==='drawdown'?pct(v):num(v);
 let mode='last',range=0;
 const slider=$('#st-day');
 function read(i){
  slider.value=i;
  slider.setAttribute('aria-valuetext',points[i].date);
  $('#st-date-label').textContent=points[i].date;
  for(const key of groups[mode])$('#st-v-'+key).textContent=format(key,history[key][i]);
 }
 function update(){
  const offset=Math.max(0,range?points.length-range:0),dates=points.slice(offset).map(p=>p.date);
  const lines=groups[mode];
  slider.min=offset;slider.max=points.length-1;
  host.setAttribute('aria-label',names[mode]+' 추이, '+dates[0]+' ~ '+dates.at(-1));
  $('#st-read').innerHTML=lines.map(k=>`<span><i style="background:${colors[k]||'#93a4c9'}"></i>${term(k,names[k])} <b id="st-v-${k}"></b></span>`).join('');
  read(points.length-1);
  const hints={last:'가격과 이동평균선은 같은 통화 단위입니다. 처음 19일과 59일은 각 평균을 계산할 관측치가 부족해 선을 비워 둡니다.',rsi:'점선은 30과 70입니다. 최근 하락폭이 크면 30 아래, 상승폭이 크면 70 위에 머무를 수 있습니다.',macd:'막대는 MACD에서 신호선을 뺀 값입니다. 0 위에서는 MACD가 신호선보다 높습니다.',drawdown:'전체 관측 기간의 직전 고점에서 떨어진 폭입니다. 0%는 고점을 회복했거나 새 고점에 도달한 날입니다.'};
  $('#st-chart-note').textContent=hints[mode];
  if(!chartInstance){host.textContent='차트가 지원되지 않습니다. 아래 날짜 슬라이더로 값을 확인하세요.';return;}
  chartInstance.setOption({
   animation:false,grid:{left:8,right:14,top:16,bottom:12,containLabel:true},
   tooltip:{trigger:'axis',showContent:false,axisPointer:{type:'line'}},
   xAxis:{type:'category',data:dates,boundaryGap:false,axisTick:{show:false},axisLabel:{hideOverlap:true,formatter:d=>d.slice(5)}},
   yAxis:{type:'value',scale:true,splitNumber:4,min:mode==='rsi'?0:undefined,max:mode==='rsi'?100:mode==='drawdown'?0:undefined,
    axisLabel:{formatter:v=>format(mode,v)},splitLine:{lineStyle:{color:'#e6edf8'}}},
   series:lines.map(key=>({
    type:key==='histogram'?'bar':'line',name:names[key],data:history[key].slice(offset),showSymbol:false,
    itemStyle:{color:key==='histogram'?(p=>p.value>=0?'#f49c94':'#91b1ee'):colors[key]},
    lineStyle:{width:key===mode?2.6:1.8},areaStyle:key==='last'||key==='drawdown'?{opacity:.07}:undefined,
    markLine:key==='rsi'?{symbol:'none',silent:true,label:{position:'insideEndTop'},data:[{yAxis:30},{yAxis:70}]}:undefined
   }))
  },true);
  chartInstance.off('updateAxisPointer');
  chartInstance.on('updateAxisPointer',e=>{const i=e.axesInfo?.[0]?.value;if(Number.isInteger(i)&&dates[i])read(i+offset);});
  slider.oninput=()=>{
   read(+slider.value);
   chartInstance.dispatchAction({type:'showTip',seriesIndex:0,dataIndex:+slider.value-offset});
  };
 }
 if(window.echarts){
  chartInstance=window.echarts.init(host,null,{renderer:'svg'});
  observer=new ResizeObserver(()=>{if(host.clientWidth)chartInstance?.resize();});observer.observe(host);
 }
 slider.oninput=()=>read(+slider.value);
 const buttons=[...document.querySelectorAll('#stock-result [data-chart]')];
 for(const b of buttons)b.onclick=()=>{
  mode=b.dataset.chart;
  for(const x of buttons)x.setAttribute('aria-pressed',String(x===b));
  update();
 };
 $('#st-range').onchange=e=>{range=Number(e.target.value);update();};
 update();
}
function financialHTML(r){
 const fin=r.evidence.find(e=>e.id==='FIN');
 if(!fin)return '<section class="panel"><h3>재무 지표</h3><p>분석 기준일에 사용할 재무 자료가 없습니다.</p></section>';
 const v=fin.values;
 if(v.source==='DART'||v.source==='SEC EDGAR'){
  const names={RevenueFromContractWithCustomerExcludingAssessedTax:'매출',Revenues:'매출',SalesRevenueNet:'순매출',OperatingIncomeLoss:'영업이익',NetIncomeLoss:'순이익',Assets:'자산',Liabilities:'부채',StockholdersEquity:'자본',CashAndCashEquivalentsAtCarryingValue:'현금 및 현금성 자산',NetCashProvidedByUsedInOperatingActivities:'영업 현금흐름'};
  const groups=v.accounts?[[v.report,v.accounts]]:Object.entries(v.periods||{}).map(([period,values])=>[period,Object.entries(values)]);
  return `<section class="panel"><h3>공시 재무 정보</h3>
    <p class="field-note">${esc(v.source)} · ${esc(v.form||'정기 보고서')} · 단위 ${esc(v.unit)} · 사용 가능 시각 ${esc(fin.asOf)}</p>
    ${groups.map(([period,rows])=>`<h4>${esc(period)}</h4><div class="stock-metrics">${rows.map(([label,value])=>`<div>${term(StockInsights.accountKey(names[label]||label),names[label]||label)}<strong>${esc(typeof value==='number'?num(value):value)}</strong></div>`).join('')}</div>`).join('')}</section>`;
 }
 const financialFields={totalRevenue:'매출 (최근 12개월)',operatingMargins:'영업이익률',revenueGrowth:'매출 성장률',trailingPE:'PER',priceToBook:'PBR',returnOnEquity:'ROE',debtToEquity:'부채 / 자기자본'};
 const fcur=v.financialCurrency||'';
 return `<section class="panel"><h3>재무 지표</h3><p class="field-note">조회 시점 제공처 집계 · ${esc(fcur||'통화 정보 없음')}</p><div class="stock-metrics">${Object.entries(financialFields).map(([k,label])=>{
  const raw=v[k];
  const disp=raw==null?'자료 부족':k==='totalRevenue'?fmtBigMoney(raw,fcur):['operatingMargins','revenueGrowth','returnOnEquity'].includes(k)?pct(raw):num(raw)+(k==='debtToEquity'?'%':['trailingPE','priceToBook'].includes(k)?'배':'');
  const sub=k==='totalRevenue'&&raw!=null?num(raw)+' '+fcur:'';
  return `<div>${term(k,label)}<strong>${esc(disp)}</strong>${sub?'<small>'+esc(sub)+'</small>':''}</div>`;
 }).join('')}</div></section>`;
}
function render(r){
 if(r.kind!=='stock')throw Error('종목 분석 결과가 아닙니다.');
 hideTip();observer?.disconnect();chartInstance?.dispose();chartInstance=null;
 const result=$('#stock-result'),m=r.metrics,prices=r.prices,currency=r.asset.currency||'';
 const displayName=shortName(r.asset.name)||r.asset.symbol;
 const marketLabel=r.asset.market==='KR'?'한국 상장':r.asset.market==='US'?'미국 상장':(r.asset.market||'');
 const first=prices[0].date,last=prices.at(-1).date;
 const benchmark=r.evidence.find(e=>e.id==='RISK')?.benchmark;
 const benchmarkLabel=({'069500.KS':'KODEX 200',SPY:'SPY'})[benchmark]||benchmark||'기준 미기록';
 const score=r.totalScore;
 const chip=a=>a.status==='failed'?'분석 실패':labels[a.assessment]||'자료 부족';
 const swing=m.rsi==null?'자료 부족':m.rsi>=70?'70 이상 (과매수 구간)':m.rsi<=30?'30 이하 (과매도 구간)':'30~70 중립 구간';
 const retCls=m.returnRate>1e-9?'num-up':m.returnRate<-1e-9?'num-down':'';
 const retTxt=m.returnRate==null?'자료 부족':(m.returnRate>0?'+':'')+pct(m.returnRate);
 const section=(title,body)=>`<section class="panel"><h3>${title}</h3>${body}</section>`;
 const newsItems=(r.evidence||[]).filter(e=>/^NEWS/.test(e.id));
 const otherEv=(r.evidence||[]).filter(e=>!/^NEWS/.test(e.id));
 window.FinUX?.collapseForm?.($('#stock-form'),`${displayName} (${r.asset.symbol}) · 기준일 ${r.config.asOf}`);
 result.hidden=false;
 result.innerHTML=`
  <div class="page-heading st-result-head">
   <div>
    <h2>${esc(displayName)} <small class="st-head-ticker">${esc(r.asset.symbol)}</small></h2>
    <p>${esc(marketLabel)} · 분석 기준일 ${esc(r.config.asOf)} · 관측 기간 ${esc(first)} ~ ${esc(last)}</p>
   </div>
   <div class="st-head-actions">
    <button type="button" class="button secondary" id="st-edit">다른 종목 분석</button>
    <button type="button" class="button secondary" id="st-export">결과 다운로드</button>
   </div>
  </div>
  ${r.stale?'<p class="notice warning">제공처 연결 실패로 이전에 수집한 가격을 사용했습니다.</p>':''}
  <p class="st-guide">점선이 있는 지표 이름을 누르거나 마우스를 올리면 쉬운 용어 설명을 볼 수 있습니다.</p>
  <div class="stock-metrics st-kpi">
   ${metric('last',fields.last,fmtPrice(m.last,currency),last+' 기준')}
   ${metric('returnRate','기간 수익률',retTxt,first+' ~ '+last,retCls)}
   ${metric('mdd','최대 낙폭 (MDD)',pct(m.mdd),'기간 중 고점 대비 최대 하락','num-down')}
   ${metric('volatility',fields.volatility,pct(m.volatility),'연 252거래일 기준')}
  </div>
  <section class="panel st-overview">
   <div class="st-score">${term('score','종합 의견 지수')}
    <div class="st-ring" style="--score:${Number.isFinite(score)?score:0}%"><strong>${score==null?'—':num(score)}<small> / 100</small></strong></div>
    <small>${score==null?'일부 의견이 없어 계산하지 못했습니다.':'AI 의견 요약 · 상승 확률 아님'}</small>
   </div>
   <div class="st-overview-body">
    <h3>AI 종합 의견</h3>
    ${renderBullets(r.final.summary)}
    ${(r.final.conflicts?.length||r.final.watch?.length)?`
    <div class="st-insight-grid">
     <div class="st-insight-box conflict">
      <h4>상충하는 의견</h4>
      ${r.final.conflicts?.length?`<ul class="st-bullet-list">${r.final.conflicts.map(t=>`<li>${explainText(t)}</li>`).join('')}</ul>`:'<p class="field-note">기록된 상충 의견이 없습니다.</p>'}
     </div>
     <div class="st-insight-box watch">
      <h4>추가 확인 사항</h4>
      ${r.final.watch?.length?`<ul class="st-bullet-list">${r.final.watch.map(t=>`<li>${explainText(t)}</li>`).join('')}</ul>`:'<p class="field-note">추가 확인 사항이 없습니다.</p>'}
     </div>
    </div>`:''}
   </div>
  </section>
  <div class="stock-agent-grid">${r.agents.map(a=>{
   const value=r.scores[a.role],tone=value==null?'missing':a.assessment;
   return `<article class="panel st-agent" data-tone="${esc(tone)}">
    <div class="stock-role"><h3>${esc(a.label)}</h3><b>${esc(chip(a))}</b></div>
    <div class="st-score-line">${term('opinion','의견 지수')}<div><i style="width:${Number.isFinite(value)?value:0}%"></i></div><strong>${value==null?'—':num(value)+' / 100'}</strong></div>
    <div class="st-agent-summary">${renderBullets(a.summary)}</div>
    <details class="st-evidence-details"><summary>판단 근거 ${a.points.length}건 펼쳐보기</summary>
    ${a.points.length?`<ul class="st-point-list">${a.points.map(p=>`<li><p>${explainText(p.text)}</p><div class="st-ev-tags">${(p.evidenceIds||[]).map(id=>`<span class="st-ev-badge">${esc(evLabel(id))}</span>`).join('')}</div></li>`).join('')}</ul>`:'<p class="field-note">상세 분석이 없습니다.</p>'}</details></article>`;
  }).join('')}</div>
  <section class="panel st-plot">
   <div class="stock-role"><h3>주가와 기술 지표 <small>${esc(currency)}</small></h3>
    <select id="st-range" aria-label="차트 표시 기간"><option value="0">전체 기간</option>${[120,60,20].filter(n=>n<prices.length).map(n=>`<option value="${n}">최근 ${n}거래일</option>`).join('')}</select></div>
   <div class="st-modes" role="group" aria-label="차트 선택">${[['last','주가·이동평균','sma'],['rsi','RSI','rsi'],['macd','MACD','macd'],['drawdown','낙폭','drawdown']].map(([k,l,t])=>`<button type="button" data-chart="${k}" data-term="${t}" aria-pressed="${k==='last'}">${l}</button>`).join('')}</div>
   <div class="st-readout"><b id="st-date-label"></b><div id="st-read"></div></div>
   <div id="st-chart" role="img"></div>
   <input type="range" id="st-day" aria-label="거래일별 차트 값 확인" step="1">
   <p id="st-chart-note" class="field-note"></p>
   <h4>마지막 거래일 기준 · ${esc(last)}</h4>
   <div class="stock-metrics">${['sma20','sma60','macd','signal'].map(k=>metric(k,fields[k],k.startsWith('sma')?fmtPrice(m[k],currency):num(m[k]))).join('')}</div>
   <div class="st-rsi">${term('rsi',fields.rsi)} <strong>${num(m.rsi)}</strong> · ${swing}
   <div class="st-scale">${Number.isFinite(m.rsi)?`<i style="left:${m.rsi}%"></i>`:''}</div>
   <div class="st-ticks"><span>0</span><span>30</span><span>70</span><span>100</span></div></div>
  </section>
  ${section('시장 민감도와 손실 위험',`<div class="stock-metrics st-risk">
   ${metric('beta','시장 베타',num(m.beta),benchmarkLabel+' · 공통 수익률 '+(m.betaObservations??0)+'개')}
   ${metric('var95',fields.var95,pct(m.var95),'하위 5%의 손실 경계')}
   ${metric('cvar95',fields.cvar95,pct(m.cvar95),'경계 이하 수익률의 평균 손실')}</div>
   ${m.beta==null?'<p class="field-note">베타는 같은 기간의 수익률이 30개 이상이고 기준 자산의 수익률에 변화가 있어야 계산할 수 있습니다.</p>':''}`)}
  ${financialHTML(r)}
  ${newsItems.length?`<section class="panel"><h3>참고 뉴스 (${newsItems.length}건)</h3><p class="field-note">분석 기준일 이전 30일 이내 수집된 기사 제목·요약입니다.</p><ul class="st-news-list">${newsItems.map(e=>`<li><div class="st-news-meta"><span>${esc(e.source)}</span><span>${esc(String(e.publishedAt||'').slice(0,10))}</span></div><div class="st-news-title">${e.url&&link(e.url)?`<a href="${esc(link(e.url))}" target="_blank" rel="noopener noreferrer">${esc(e.title||e.id)}</a>`:`<strong>${esc(e.title||e.id)}</strong>`}</div>${e.excerpt?`<p class="st-news-excerpt">${esc(e.excerpt.slice(0,220))}${e.excerpt.length>220?'…':''}</p>`:''}</li>`).join('')}</ul></section>`:''}
  <details class="panel"><summary>자료 출처 · 계산 기준 및 한계</summary>
   ${r.warnings.length?`<ul class="st-bullet-list" style="margin:10px 0">${r.warnings.map(w=>`<li>${explainText(w)}</li>`).join('')}</ul>`:''}
   <ul class="st-bullet-list" style="margin:10px 0">${r.limitations.map(t=>`<li>${explainText(t)}</li>`).join('')}</ul>
   ${otherEv.length?`<details class="compact-help"><summary>수집 원본 지표 상세 (${otherEv.length}건)</summary>${otherEv.map(e=>`<article class="st-raw-ev"><h4>${esc(e.title||e.id)}</h4><p class="field-note">${esc(e.source)} · ${esc(e.asOf||e.publishedAt||'')}</p>${e.url&&link(e.url)?`<a href="${esc(link(e.url))}" target="_blank" rel="noopener noreferrer">제공처 원문 보기</a>`:''}${e.values?`<pre>${esc(JSON.stringify(e.values,null,2))}</pre>`:''}</article>`).join('')}</details>`:''}
  </details>`;
 if($('#st-edit'))$('#st-edit').onclick=()=>{window.FinUX?.expandForm?.($('#stock-form'));$('#stock-form').scrollIntoView?.({behavior:'smooth',block:'start'});};
 if($('#st-export'))$('#st-export').onclick=()=>{
  const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download=`finvestige-stock-${r.asset.symbol}-${r.config.asOf}.json`;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 };
 drawChart(r);
}
await A.ready;A.header();
if(!A.user()){$('#stock-gate').hidden=false;$('#stock-gate').innerHTML='<h2>로그인 후 분석할 수 있습니다.</h2><a href="/login" class="button primary">로그인</a>';return;}
const who=A.user().id,key='finvestige-stock-job-'+who;
async function guard(){await A.refresh();if(A.user()?.id!==who){location.reload();throw Error('계정이 변경되었습니다.');}}
$('#stock-form').hidden=false;$('#stock-date').value=new Date().toISOString().slice(0,10);$('#stock-date').max=$('#stock-date').value;
async function poll(id){for(;;){await guard();const job=await A.getJob(id,key);$('#stock-status').textContent=job.message||'분석 중';if(job.status==='error'){sessionStorage.removeItem(key);throw Error(job.error);}if(job.status==='done'){sessionStorage.removeItem(key);render(job.result);history.replaceState({},'', '/stock-analysis?saved='+encodeURIComponent(job.result.id));window.FinUX?.refreshRecentRuns?.();$('#stock-status').textContent='분석 완료 · 계정에 저장됨';return;}await new Promise(resolve=>setTimeout(resolve,1500));}}
$('#stock-form').onsubmit=async e=>{e.preventDefault();$('#stock-submit').disabled=true;try{await guard();const symbols=$('[name="symbols"]').value.split(',').filter(Boolean);if(symbols.length!==1)throw Error('종목을 1개 선택하세요.');$('#stock-result').hidden=true;$('#stock-status').textContent='분석 준비 중';window.FinUX?.job({status:'running',stage:'data',progress:8});const r=await A.request('/api/recommend',{kind:'stock',symbol:symbols[0],asOf:$('#stock-date').value});sessionStorage.setItem(key,r.job);await poll(r.job);}catch(e){$('#stock-status').textContent=e.message;}finally{window.FinUX?.job(null);$('#stock-submit').disabled=false;}};
try{const saved=new URLSearchParams(location.search).get('saved');if(saved){await guard();render(await A.request('/api/research/saved/'+encodeURIComponent(saved)));}const pending=sessionStorage.getItem(key);if(pending){$('#stock-submit').disabled=true;await poll(pending);}}catch(e){$('#stock-status').textContent=e.message;}finally{$('#stock-submit').disabled=false;}
})();
