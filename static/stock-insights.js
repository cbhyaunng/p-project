'use strict';
const StockInsights=(()=>{
 const definitions={
  last:'주식 분할이나 배당 등을 반영해 과거 가격을 조정한 종가입니다. 실시간 현재가나 당시 체결가와 다를 수 있습니다.',
  returnRate:'관측 첫날의 수정종가에서 마지막 날까지의 변화율입니다. 현지 통화 기준으로 환율과 개인 거래 비용은 포함하지 않습니다.',
  sma20:'최근 20거래일의 수정종가를 단순 평균한 값입니다. 단기 가격 흐름을 보며, 오늘 가격이 이 선보다 높으면 최근 평균을 웃돈 것입니다.',
  sma60:'최근 60거래일의 수정종가를 단순 평균한 값입니다. 20일선보다 천천히 움직여 중기 추세를 살펴볼 때 씁니다.',
  sma:'정해진 기간의 수정종가를 더해 거래일 수로 나눈 값입니다. 기간이 길수록 최근 가격 변화에 느리게 반응합니다.',
  rsi:'상대강도지수입니다. 14거래일 기준으로 상승폭과 하락폭을 비교해 0~100으로 나타냅니다. 70 이상은 과열, 30 이하는 과매도 참고 구간이며 추세가 강하면 오래 머물 수 있습니다.',
  macd:'12일 지수이동평균에서 26일 지수이동평균을 뺀 값입니다. 양수면 단기 평균이 장기 평균보다 높습니다. 신호선과의 간격으로 추세의 변화를 봅니다.',
  signal:'MACD를 9거래일 기준으로 지수평균한 선입니다. 최근 값에 더 큰 비중을 둡니다. MACD가 이 선보다 높으면 최근 평균보다 상승 방향으로 움직인 상태입니다.',
  histogram:'MACD에서 신호선을 뺀 값입니다. 막대가 0 위면 MACD가 신호선보다 높고, 막대가 짧아지면 두 선 사이의 간격이 줄어듭니다.',
  volatility:'일별 수익률의 표준편차에 252의 제곱근을 곱한 연간 환산치입니다. 값이 클수록 위아래로 크게 움직였다는 뜻입니다.',
  drawdown:'해당 날짜까지의 최고 수정종가와 비교해 얼마나 하락했는지 나타냅니다. 이전 고점을 회복하거나 새 고점을 찍으면 0%입니다.',
  mdd:'최대 낙폭입니다. 관측 기간에 고점에서 이후 저점까지 가장 크게 떨어진 비율입니다. 예를 들어 100에서 80으로 하락했다면 −20%입니다.',
  beta:'시장 수익률 변화에 대한 종목의 과거 민감도입니다. 베타가 1.2라면 시장 수익률이 1%p 높을 때 종목 수익률은 평균적으로 약 1.2%p 높았다는 뜻입니다. 음수면 반대 방향의 관계입니다.',
  var95:'관측한 일별 수익률 중 하위 5%의 경계에서 계산한 손실률입니다. 3%라면 이보다 큰 손실이 난 날도 있을 수 있습니다. 최대 손실 한도는 아닙니다.',
  cvar95:'일별 수익률이 하위 5% 경계 이하였던 날의 평균 손실률입니다. 손실이 특히 컸던 날에는 평균적으로 얼마나 잃었는지 보여줍니다.',
  totalRevenue:'제품과 서비스 판매 등으로 벌어들인 금액입니다. 비용을 빼기 전 금액이므로 순이익과 다릅니다.',
  operatingMargins:'영업이익을 매출로 나눈 비율입니다. 15%라면 매출 100원당 본업에서 15원의 이익이 남았다는 뜻입니다.',
  revenueGrowth:'이전 비교 기간에 비해 매출이 얼마나 늘거나 줄었는지 보여줍니다. 음수면 매출이 감소했습니다.',
  trailingPE:'주가수익비율입니다. 주가를 최근 12개월 주당순이익으로 나눈 값입니다. 15배면 주가가 주당순이익의 15배입니다. 적자 기업은 해석에 주의하세요.',
  priceToBook:'주가순자산비율입니다. 주가를 주당순자산으로 나눕니다. 1배면 주가와 장부상 주당순자산이 같습니다. 업종에 따라 차이가 큽니다.',
  returnOnEquity:'자기자본이익률입니다. 주주 자본으로 얼마나 많은 순이익을 냈는지 보여줍니다. ROE 10%는 자기자본 100원당 순이익 10원에 해당합니다. 자본이 작아도 높아질 수 있습니다.',
  debtToEquity:'자기자본 대비 제공처가 집계한 부채의 비율입니다. 100%면 두 금액이 같습니다. 부채의 범위는 제공처에 따라 다를 수 있습니다.',
  score:'긍정 80점, 중립 50점, 주의 20점으로 환산해 재무 35%, 기술 25%, 뉴스 15%, 위험 25%를 반영합니다. 주가 상승 확률이 아니며 한 영역이라도 점수가 없으면 계산하지 않습니다.',
  opinion:'분석 의견을 긍정 80점, 중립 50점, 주의 20점으로 표시합니다. 분석의 신뢰도나 주가 상승 확률을 의미하지 않습니다.',
  profit:'매출에서 매출원가와 판매비·관리비 등 본업에 필요한 비용을 뺀 금액입니다.',
  net:'해당 기간의 수익에서 비용, 이자, 세금 등을 반영한 최종 손익입니다.',
  assets:'회사가 보유한 현금, 재고, 설비 등 경제적 가치가 있는 자원의 합계입니다.',
  debts:'회사가 앞으로 갚거나 이행해야 하는 의무의 합계입니다.',
  equity:'자산에서 부채를 뺀 장부상 자본입니다.',
  currentAssets:'보통 1년 또는 정상 영업 주기 안에 현금화하거나 사용할 자산입니다.',
  currentDebts:'보통 1년 또는 정상 영업 주기 안에 갚아야 하는 부채입니다.',
  cash:'현금과 단기간에 현금으로 바꿀 수 있고 가치 변동 위험이 작은 자산입니다.',
  flow:'본업을 통해 실제 들어오고 나간 현금의 차이입니다. 회계상 순이익과 다를 수 있습니다.',
  period:'이 공시에서 금액을 집계한 기간 또는 잔액을 측정한 기준 시점입니다.'
 };
 function accountKey(label){
  return [['유동자산','currentAssets'],['유동부채','currentDebts'],['영업이익','profit'],['순이익','net'],['매출|영업수익','totalRevenue'],['자산','assets'],['부채','debts'],['자본','equity'],['현금흐름','flow'],['현금','cash'],['기간','period']].find(([pattern])=>new RegExp(pattern).test(label))?.[1];
 }
 function series(prices){
  const p=prices.map(x=>x.price);
  const sma=n=>p.map((_,i)=>i+1<n?null:p.slice(i+1-n,i+1).reduce((a,b)=>a+b,0)/n);
  function ema(values,n){
   let avg=values[0];const alpha=2/(n+1);
   return values.map(x=>avg=alpha*x+(1-alpha)*avg);
  }
  const slow=ema(p,26),macd=ema(p,12).map((x,i)=>x-slow[i]),signal=ema(macd,9);
  let peak=0,gain=0,loss=0;
  const drawdown=p.map(x=>{peak=Math.max(peak,x);return x/peak-1;});
  const rsi=p.map((x,i)=>{
   if(!i)return null;
   const change=x-p[i-1];
   gain=(i<=14?gain:gain*13/14)+Math.max(0,change)/14;
   loss=(i<=14?loss:loss*13/14)+Math.max(0,-change)/14;
   return i<14?null:loss?100-100/(1+gain/loss):gain?100:50;
  });
  return {last:p,sma20:sma(20),sma60:sma(60),rsi,macd,signal,histogram:macd.map((x,i)=>x-signal[i]),drawdown};
 }
 function bindHelp(){
  const tip=document.createElement('div');
  tip.id='st-help';tip.hidden=true;tip.setAttribute('role','tooltip');document.body.append(tip);
  let active;
  function hide(){
   active?.removeAttribute('aria-describedby');active=null;tip.hidden=true;
  }
  function show(el){
   const key=el.dataset.term;
   if(!definitions[key])return;
   hide();active=el;
   const title=document.createElement('strong');
   title.textContent=el.textContent;
   tip.replaceChildren(title,document.createTextNode(definitions[key]));
   tip.hidden=false;el.setAttribute('aria-describedby',tip.id);
   const box=el.getBoundingClientRect();
   tip.style.left=Math.max(10,Math.min(innerWidth-tip.offsetWidth-10,box.left+box.width/2-tip.offsetWidth/2))+'px';
   tip.style.top=Math.max(8,box.bottom+tip.offsetHeight+12<innerHeight?box.bottom+8:box.top-tip.offsetHeight-8)+'px';
  }
  const target=e=>e.target.closest?.('#stock-result [data-term]');
  document.addEventListener('pointerover',e=>{const el=target(e);if(el&&e.pointerType!=='touch')show(el);});
  document.addEventListener('pointerout',e=>{if(active&&e.pointerType!=='touch'&&target(e)===active&&!active.contains(e.relatedTarget))hide();});
  document.addEventListener('focusin',e=>{const el=target(e);if(el)show(el);else hide();});
  document.addEventListener('focusout',e=>{if(target(e)===active)hide();});
  document.addEventListener('click',e=>{const el=target(e);if(el)show(el);else hide();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')hide();});
  window.addEventListener('resize',hide);window.addEventListener('scroll',hide,true);
  return hide;
 }
 return {definitions,accountKey,series,bindHelp};
})();
if(typeof module!=='undefined')module.exports=StockInsights;
