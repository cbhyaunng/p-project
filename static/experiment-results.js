'use strict';
// Pure calculations over the saved response. No requests or writes.
const ExperimentResults = (() => {
 const titles=['실험 요약','AI 조건별 성과','정보 기여도 분석','비용 효율성 분석','의사결정 분석','시장 국면 분석'];
 const rates={'gpt-5.4':[2.5,.25,15],'gpt-5.4-mini':[.75,.075,4.5],'gpt-5.4-nano':[.2,.02,1.25]};
 const MODEL_COLORS={'gpt-5.4':'#2952cc','gpt-5.4-mini':'#0f8a6d','gpt-5.4-nano':'#7c4dff'};
 const FALLBACK_COLORS=['#d97706','#c9355c','#0284c7','#5b7f1b'];
 let activeCharts=[],chartResizeObs=null;
 function disposeCharts(){
  if(chartResizeObs){try{chartResizeObs.disconnect();}catch{}chartResizeObs=null;}
  for(const c of activeCharts){try{c.dispose();}catch{}}
  activeCharts=[];
 }
 function modelColor(model,index=0){return MODEL_COLORS[model]||FALLBACK_COLORS[index%FALLBACK_COLORS.length];}
 function buildStrategyChartData(ai,base,{modes,lengths}){
  const dataOrder=['price','news','fundamentals','all'];
  const lenOrder=['short','medium','long'];
  const models=[...new Set(ai.map(c=>c.model||'gpt-5.4'))];
  const usedData=dataOrder.filter(d=>ai.some(c=>c.data===d));
  const usedRows=[];
  for(const m of models){
   for(const l of lenOrder){
    if(ai.some(c=>(c.model||'gpt-5.4')===m&&c.length===l))usedRows.push({model:m,length:l,label:m+' · '+(lengths[l]||l)});
   }
  }
  const hasHeatmap=usedData.length>=2||usedRows.length>=2;
  const cells=[];
  if(hasHeatmap){
   usedRows.forEach((rk,yi)=>{
    usedData.forEach((dk,xi)=>{
     const matched=ai.filter(c=>(c.model||'gpt-5.4')===rk.model&&c.length===rk.length&&c.data===dk);
     if(!matched.length)return;
     cells.push({
      x:xi,y:yi,rowLabel:rk.label,colLabel:modes[dk]||dk,count:matched.length,
      return:mean(matched.map(c=>c.ret)),
      mdd:mean(matched.map(c=>c.result.metrics.mdd)),
      sharpe:mean(matched.map(c=>c.result.metrics.sharpe)),
     });
    });
   });
  }
  return {
   models,
   xLabels:usedData.map(d=>modes[d]||d),
   yLabels:usedRows.map(r=>r.label),
   hasHeatmap:hasHeatmap&&cells.length>=2,
   heatmapCells:cells,
   points:ai.map(c=>({
    name:c.name,model:c.model||'gpt-5.4',dataLabel:modes[c.data]||c.data,lengthLabel:lengths[c.length]||c.length,
    ret:c.ret,mdd:c.result.metrics.mdd,mddAbs:num(c.result.metrics.mdd)?Math.abs(c.result.metrics.mdd):null,
    sharpe:c.result.metrics.sharpe,final:c.result.metrics.final,isBase:false,
   })),
   basePoints:base.map(b=>({
    name:b.name,model:'기준 전략',
    ret:b.ret,mdd:b.result.metrics.mdd,mddAbs:num(b.result.metrics.mdd)?Math.abs(b.result.metrics.mdd):null,
    sharpe:b.result.metrics.sharpe,final:b.result.metrics.final,isBase:true,id:b.id,
   })),
  };
 }
 const num=Number.isFinite;
 const mean=a=>a.length && a.every(num)?a.reduce((s,x)=>s+x,0)/a.length:null;
 function usage(c){
  const rate=rates[c.model];
  if(!rate || !c.decisions?.length)return null;
  let tokens=0,usd=0;
  for(const d of [...(c.failedAttempts||[]),...c.decisions]){
   const records=d.usage?.records;
   if(!records?.length)return null;
   for(const r of records){
    const {inputTokens:i,cachedInputTokens:k,outputTokens:o}=r;
    if(!r.usageAvailable||![i,k,o].every(x=>Number.isInteger(x)&&x>=0)||k>i)return null;
    tokens+=i+o;
    usd+=((i-k)*rate[0]+k*rate[1]+o*rate[2])/1e6;
   }
  }
  return {tokens,usd};
 }
 function pairs(rows,match){
  return rows.flatMap((a,i)=>rows.slice(i+1).filter(b=>match(a,b)).map(b=>[a,b]));
 }
 function sameInput(a,b){
  return a.length===b.length&&a.data===b.data&&a.repeat===b.repeat&&a.model!==b.model&&
   a.decisions.length>0&&a.decisions.length===b.decisions.length&&a.decisions.every((d,i)=>
    d.evidenceHash&&d.date===b.decisions[i].date&&d.evidenceHash===b.decisions[i].evidenceHash);
 }
 function consistency(c){
  const weights=c.decisions.map(d=>d.answer?.allocation);
  if(weights.length<2||weights.some(w=>!w))return null;
  return mean(weights.slice(1).map((w,i)=>Number(Object.keys({...w,...weights[i]}).every(k=>w[k]===weights[i][k]))));
 }
 function regimes(months,monthly){
  return [x=>x>=.02,x=>x<=-.02,x=>Math.abs(x)<.02].map(test=>{
   const selected=months.filter(m=>num(m.return)&&test(m.return));
   return {count:selected.length,value:mean(selected.map(m=>monthly.find(x=>x.month===m.month)?.return))};
  });
 }
 function breakEven(high,low,fx){
  const gap=high.ret-low.ret,extra=(high.cost.usd-low.cost.usd)*fx;
  if(extra===0)return gap===0?'모든 금액에서 동일':'비용 동일';
  return gap>0?Math.ceil(extra/gap).toLocaleString('ko-KR')+'원':'추가 비용 회수 불가';
 }
 function eligible(data,id){
  const v=data.validation,verdict=v?.strategyVerdicts?.[id];
  if(v?.overallStatus==='unverifiable' && data.engineVersion==='unified-1.1' && verdict?.status==='unverifiable')return true;
  return verdict?.blockedFromRanking===false && !v.blockedStrategyIds?.includes(id);
 }
 // All rows in one comparison share a scale. Signed bars share a fixed zero.
 function bars(items,signed=true,limit=0){
  const shown=items.filter(x=>num(x.value));
  const max=limit||Math.max(...shown.map(x=>Math.abs(x.value)))||1;
  if(!shown.length)return '';
  return '<div class="er-bars">'+shown.map(({label,value,text})=>{
   const width=Math.min(1,Math.abs(value)/max)*(signed?50:100);
   const left=signed?(value<0?50-width:50):0;
   const tone=signed?(value<0?'negative':'positive'):'neutral';
   return '<div class="er-bar '+tone+'"><span>'+label+'</span><div aria-hidden="true" class="er-track"><i style="left:'+left+'%;width:'+width+'%"></i></div><b>'+text+'</b></div>';
  }).join('')+'</div>';
 }
 function mount(root,data,{esc,pct,pctHtml,money,modes,lengths}){
  disposeCharts();
  const v=data.validation;
  const legacy=v?.overallStatus==="unverifiable" && data.engineVersion==="unified-1.1";
  const valid=id=>eligible(data,id);
  const label=c=>esc([c.model,modes[c.data],lengths[c.length],data.config.repeats>1?'#'+c.repeat:''].filter(Boolean).join(' · '));
  const completed=data.cells.filter(c=>c.status==='completed'&&c.result);
  const ai=completed.filter(c=>valid(c.id)).map(c=>({...c,name:label(c),ret:c.result.metrics.return,cost:usage(c)}));
  const base=data.baselines.filter(b=>valid('base:'+b.id)).map(b=>({name:esc(b.label),ret:b.metrics.return,result:b,id:b.id}));
  const hold=base.find(b=>b.id==='hold'),rows=[...base,...ai],months=hold?.result.monthly||[];
  const note=t=>'<p class="field-note">'+t+'</p>';
  const panel=(title,desc,body)=>'<section class="panel exp-report"><h3>'+title+'</h3>'+note(desc)+body+'</section>';
  const table=(heads,body,empty='검증을 통과한 비교 자료가 없습니다.')=>body.length?
   '<div class="table-scroll"><table class="four-table"><thead><tr>'+heads.map(h=>'<th scope="col">'+h+'</th>').join('')+'</tr></thead><tbody>'+
   body.map(row=>'<tr><th scope="row">'+row[0]+'</th>'+row.slice(1).map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>':
   '<p class="exp-empty">'+empty+'</p>';
  const delta=(a,b)=>num(a)&&num(b)?(a>b?'+':'')+((a-b)*100).toFixed(2)+'%p':'—';
  const card=(t,x,h)=>'<div><span>'+t+'</span><strong>'+x+'</strong><small>'+h+'</small></div>';
  const groups=new Map();
  for(const c of ai){
   const id=[c.model,c.data,c.length].join(':');
   if(!groups.has(id))groups.set(id,[]);
   groups.get(id).push(c);
  }
  const conditions=Array.from(groups.values(),group=>{
   const c=group[0];
   return {runs:group,model:c.model||'gpt-5.4',data:c.data,length:c.length,
    label:esc([c.model,modes[c.data],lengths[c.length]].join(' · ')),
    ret:mean(group.map(r=>r.ret)),cost:mean(group.map(r=>r.cost?.usd)),
    risk:mean(group.map(r=>r.result.metrics.mdd))};
  });
  const focus={model:'모델별',data:'입력 정보별',length:'입력 길이별',advanced:'실험 조건별'}[data.compareMode]||'실험 조건별';
  const returns=conditions.map(c=>c.ret).filter(num);
  const dollars=x=>num(x)?'$'+x.toFixed(5):'—';
  const range=returns.length>=2?Math.max(...returns)-Math.min(...returns):null;
  // Compare displayed precision, so a rounding tie never produces a winner.
  const score=x=>Number((x*100).toFixed(2));
  const gap=(a,b)=>Math.abs((a-b)*100).toFixed(2)+'%p';
  const explain=(title,body)=>{
   if(!body)return '';
   const parts=String(body).trim().split(/(?<=[.!?])\s+(?=[가-힣A-Za-z0-9"'(\[])/).map(x=>x.trim()).filter(Boolean);
   const inner=parts.length>1?'<ul class="er-explain-list">'+parts.map(x=>'<li>'+x+'</li>').join('')+'</ul>':'<p>'+body+'</p>';
   return '<div class="er-explain"><strong>'+title+'</strong>'+inner+'</div>';
  };
  const sorted=legacy?[]:conditions.filter(c=>num(c.ret)).sort((a,b)=>b.ret-a.ret);
  const first=sorted[0],last=sorted.at(-1);
  const leaders=sorted.filter(c=>score(c.ret)===score(first.ret));
  const top=leaders.length===1?first:null;
  const question={model:'같은 자료로 어떤 모델이 더 높은 수익을 냈을까요?',data:'입력 정보에 따라 수익률이 어떻게 달라졌을까요?',
   length:'입력 한도를 늘리면 수익률도 높아졌을까요?',advanced:'어떤 조합에서 수익률이 가장 높았을까요?'}[data.compareMode]||'이번 실험에서 무엇을 알 수 있을까요?';
  const missing=data.cells.length-ai.length;
  const partial=missing>0||data.config.cells?.length>conditions.length;
  function comparison(c,b){
   if(!num(b?.ret))return '';
   const diff=score(c.ret)-score(b.ret);
   const amount=num(data.config.capital)?Math.round(Math.abs(c.ret-b.ret)*data.config.capital):0;
   const text=diff?'이보다 '+gap(c.ret,b.ret)+(amount?' (약 '+money(amount)+')':'')+(diff>0?' 높았습니다.':' 낮았습니다.'):'표시한 자릿수에서 이와 같았습니다.';
   return b.name+' 수익률은 '+pct(b.ret)+'입니다. AI 조건의 수익률은 '+text;
  }
  function drawdown(c,b){
   const m=b?.result.metrics.mdd;
   if(!num(c.risk))return '';
   const intro='이 조건에서 평가액이 직전 고점에서 가장 크게 떨어진 폭은 평균 '+pct(Math.abs(c.risk))+'입니다.';
   if(!num(m))return intro;
   const diff=score(Math.abs(c.risk))-score(Math.abs(m));
   return intro+' 매수 후 보유의 최대 하락폭('+pct(Math.abs(m))+')과 비교하면 '+
    (diff?gap(Math.abs(c.risk),Math.abs(m))+(diff>0?' 더 크게 떨어졌습니다.':' 덜 떨어졌습니다.'):'표시한 자릿수에서 같습니다.');
  }
  function overview(){
   if(legacy)return '계산을 검증할 수 없는 과거 기록이라 우열을 판단하지 않았습니다.';
   if(!first)return '아직 해설할 수 있는 AI 수익률이 없습니다. 아래 실행 상태에서 자료 부족이나 검증 제외 여부를 확인하세요.';
   if(!top)return (leaders.length===sorted.length?'모든 AI 조건의 평균 수익률이 ':'상위 '+leaders.length+'개 조건의 평균 수익률이 ')+pct(first.ret)+'로 같습니다.'+(first.ret<0?' 모든 조건에서 손실이 났습니다.':'');
   if(sorted.length===1)return top.label+'의 평균 수익률은 '+pct(top.ret)+'입니다. AI 조건 간 차이를 보려면 두 조건 이상이 필요합니다.';
   return top.label+'의 평균 수익률이 <em>'+pct(top.ret)+'</em>로 가장 높았습니다.'+(top.ret<0?' 모든 조건에서 손실이 났습니다.':'');
  }
  const spread=top?.runs.map(r=>r.ret)||[];
  const detail=top?[
   sorted.length>1?'가장 낮은 조건은 '+last.label+'('+pct(last.ret)+')로, 두 조건의 차이는 '+gap(top.ret,last.ret)+'입니다.':'',
   spread.length>1?'이 조건을 '+spread.length+'회 실행했을 때 수익률은 '+pct(Math.min(...spread))+'에서 '+pct(Math.max(...spread))+' 사이였습니다.':'',
  ].filter(Boolean).join(' '):'';
  function contrast(){
   if(!top||sorted.length<2)return '';
   const cash=c=>mean(c.runs.map(r=>r.behavior?.avgCashWeight));
   const high=cash(top),low=cash(last);
   if(!num(high)||!num(low)||score(high)===score(low))return '';
   return explain('투자 방식은 어떻게 달랐나요?', '수익률이 가장 높은 조건의 평균 현금 비중은 '+pct(high)+', 가장 낮은 조건은 '+pct(low)+'였습니다. 현금 비중 차이만으로 수익률 차이의 원인을 단정할 수는 없습니다.');
  }
  function heatTone(val,minV,maxV){
   if(!num(val))return '#f4f6fa';
   const t=maxV===minV?0.5:Math.max(0,Math.min(1,(val-minV)/(maxV-minV)));
   const stops=[[254,202,202],[254,215,170],[254,249,195],[187,247,208],[74,222,128]];
   const scaled=t*(stops.length-1),idx=Math.min(stops.length-2,Math.floor(scaled)),f=scaled-idx;
   const [r1,g1,b1]=stops[idx],[r2,g2,b2]=stops[idx+1];
   return 'rgb('+Math.round(r1+(r2-r1)*f)+','+Math.round(g1+(g2-g1)*f)+','+Math.round(b1+(b2-b1)*f)+')';
  }
  function summaryHeatmap(){
   const dataOrder=['price','news','fundamentals','all'];
   const lenOrder=['short','medium','long'];
   const models=[...new Set(conditions.map(c=>c.model))];
   const usedData=dataOrder.filter(d=>conditions.some(c=>c.data===d));
   const usedLengths=lenOrder.filter(l=>conditions.some(c=>c.length===l));
   const validRets=conditions.map(c=>c.ret).filter(num);
   const minR=validRets.length?Math.min(...validRets):0,maxR=validRets.length?Math.max(...validRets):0;
   const bestKey=!legacy&&first&&num(first.ret)?score(first.ret):null;
   let cols=[],rowDefs=[],cellAt;
   if(usedData.length>=2){
    cols=usedData.map(d=>({key:d,label:modes[d]||d}));
    for(const m of models){
     for(const l of usedLengths){
      if(conditions.some(c=>c.model===m&&c.length===l)){
       rowDefs.push({model:m,length:l,label:models.length>1?m+' · '+(lengths[l]||l):(lengths[l]||l)});
      }
     }
    }
    cellAt=(r,col)=>conditions.find(c=>c.model===r.model&&c.length===r.length&&c.data===col.key);
   }else if(usedLengths.length>=2){
    cols=usedLengths.map(l=>({key:l,label:lengths[l]||l}));
    rowDefs=models.map(m=>({model:m,label:m+(usedData[0]?' · '+(modes[usedData[0]]||usedData[0]):'')}));
    cellAt=(r,col)=>conditions.find(c=>c.model===r.model&&c.length===col.key);
   }else{
    const colLabel=[modes[usedData[0]]||usedData[0],lengths[usedLengths[0]]||usedLengths[0]].filter(Boolean).join(' · ')||'조건';
    cols=[{key:'single',label:colLabel}];
    rowDefs=models.map(m=>({model:m,label:m}));
    cellAt=(r)=>conditions.find(c=>c.model===r.model);
   }
   const rowHead=usedData.length>=2?(models.length>1?'모델 · 입력 길이':'입력 길이'):'AI 모델';
   const bodyHtml=rowDefs.map(r=>'<tr><th scope="row">'+esc(r.label)+'</th>'+cols.map(col=>{
    const item=cellAt(r,col);
    if(!item)return '<td class="er-hm-empty">—</td>';
    const bg=heatTone(item.ret,minR,maxR);
    const isBest=bestKey!==null&&num(item.ret)&&score(item.ret)===bestKey&&conditions.length>1;
    return '<td class="er-hm-td" style="background:'+bg+'">'+
     '<div class="er-hm-cell">'+
      '<div class="er-hm-top"><strong>'+pct(item.ret)+'</strong>'+(isBest?'<span class="er-hm-best">최고</span>':'')+'</div>'+
      '<span class="er-hm-cost">'+dollars(item.cost)+'</span>'+
      (item.runs.length>1?'<small class="er-hm-sub">'+item.runs.length+'회 평균</small>':'')+
     '</div></td>';
   }).join('')+'</tr>').join('');
   return '<div class="table-scroll"><table class="four-table er-hm-table"><thead><tr><th scope="col">'+rowHead+'</th>'+
    cols.map(c=>'<th scope="col">'+esc(c.label)+'</th>').join('')+'</tr></thead><tbody>'+bodyHtml+'</tbody></table></div>'+
    '<div class="er-hm-legend"><span>부진</span><i aria-hidden="true"></i><span>우수</span><small>셀 색상은 평균 수익률 상대 순위, 아래 금액은 1회 실행 추정 비용입니다.</small></div>';
  }
  const summary='<div class="er-lead">'+note(partial?'중간 결과 · 집계 가능한 실행만 반영했습니다.':question)+'<h3>'+overview()+'</h3>'+
   (detail?'<p>'+detail+'</p>':'')+
   (top?explain('그냥 보유했다면?',comparison(top,hold)||'비교 가능한 매수 후 보유 결과가 없습니다.')+
    explain('투자 중에는 얼마나 떨어졌나요?',drawdown(top,hold))+contrast():first?explain('그냥 보유했다면?',comparison(first,hold)):'')+
   (partial?note('미집계 실행 '+missing+'건이 있어 전체 결과와 다를 수 있습니다.'):'')+
   note('같은 조건의 누적수익률을 평균했습니다. 거래·환전 비용을 반영했고 AI 호출 비용은 별도입니다. %p는 두 수익률의 차이입니다. 이 기간의 결과만으로 향후 성과를 예측할 수 없습니다.')+'</div>'+
   '<div class="exp-kpis">'+card('비교한 AI 조건',conditions.length+'개',ai.length+'건 집계')+
   card('수익률 차이',range==null?'—':(range*100).toFixed(2)+'%p','최대와 최소의 차이')+
   card('평균 최대 낙폭',pct(mean(conditions.map(c=>c.risk))),'조건별 최대 낙폭 평균')+
   card('평균 호출 비용',dollars(mean(conditions.map(c=>c.cost))),'조건별 1회 실행 추정액')+'</div>'+
   (conditions.length?panel(focus+' 수익률과 비용','각 셀의 색상과 상단 숫자는 평균 수익률, 하단 금액은 1회 실행 추정 비용입니다. 사용량이 없으면 —로 표시합니다.',summaryHeatmap()):'');
  const metricsTable=list=>table(['조건','누적수익률','매수 후 보유 대비','MDD','샤프','최종 평가액'],list.map(r=>{
    const m=r.result.metrics;
    return [r.name,pctHtml(r.ret),delta(r.ret,hold?.ret),pct(m.mdd),m.sharpe?.toFixed(2)??'—',money(m.final)];
  }));
  const stratViz=buildStrategyChartData(ai,base,{modes,lengths});
  const stratVizHtml=ai.length?
   '<div class="er-viz-shell" data-strat-viz="1">'+
    '<div class="er-viz-toolbar">'+
     '<div class="er-viz-seg" role="group" aria-label="성과 비교 지표">'+
      '<button type="button" class="er-viz-btn active" data-strat-metric="return">누적수익률</button>'+
      '<button type="button" class="er-viz-btn" data-strat-metric="mdd">최대 낙폭 (MDD)</button>'+
      '<button type="button" class="er-viz-btn" data-strat-metric="sharpe">샤프지수</button>'+
     '</div>'+
     (base.length?'<label class="er-viz-check"><input type="checkbox" data-strat-base="1" checked> 기준 전략 함께 표시</label>':'')+
    '</div>'+
    '<div class="er-viz-grid">'+
     '<div class="er-viz-card"><h4>조건별 성과 순위 비교</h4><p class="field-note">우수한 순서대로 정렬합니다. 막대 색상은 AI 모델을 구분합니다.</p><div class="er-viz-chart" data-chart="bar"></div></div>'+
     '<div class="er-viz-card"><h4>위험(MDD) 대비 누적수익률</h4><p class="field-note">왼쪽 위(낮은 최대 낙폭 · 높은 수익률)에 가까울수록 유리합니다.</p><div class="er-viz-chart" data-chart="scatter"></div></div>'+
    '</div>'+
    (stratViz.hasHeatmap?'<div class="er-viz-card er-viz-full"><h4>모델 · 입력 길이 × 데이터 성과 히트맵</h4><p class="field-note">입력 정보와 길이에 따른 성과 변화를 색상 강도로 비교합니다. 반복 실행 조건은 평균값을 표시합니다.</p><div class="er-viz-chart" data-chart="heatmap"></div></div>':'')+
   '</div>':'';
  const strategy=panel('AI 조건별 수익과 위험','각 실행의 성과를 비교합니다. 최대 낙폭(MDD)은 0에 가까울수록 하락폭이 작습니다.',
   (top?explain('AI와 기준 전략 비교',top.label+'('+pct(top.ret)+') 기준입니다. '+base.map(b=>comparison(top,b)).join(' ')):'')+
   stratVizHtml+
   metricsTable(ai)+(base.length?'<details><summary>참고용 기준 전략 보기</summary>'+
   note('동일 비중 조정은 AI와 같은 주기로, SMA 60은 매 거래일 종가로 판단합니다.')+metricsTable(base)+'</details>':''));
  const calendar=months.length?'<div class="er-months">'+months.map(m=>{
   const state=m.return>=.02?'상승':m.return<=-.02?'하락':'횡보';
   return '<div data-state="'+state+'"><small>'+esc(m.month)+'</small><b>'+pct(m.return)+'</b>'+state+'</div>';
  }).join('')+'</div>':'';
  function marketReading(){
   if(!top||!months.length)return '';
   const readings=regimes(months,months).map((g,i)=>{
    const avg=mean(top.runs.map(r=>regimes(months,r.result.monthly||[])[i].value));
    if(!num(avg)||!num(g.value))return '';
    const d=score(avg)-score(g.value);
    return ['상승','하락','횡보'][i]+' 구간 '+g.count+'개월 동안 AI 월평균은 '+pct(avg)+', 매수 후 보유는 '+pct(g.value)+'로 '+(d?'AI가 '+gap(avg,g.value)+(d>0?' 높았습니다.':' 낮았습니다.'):'같았습니다.');
   });
   return explain(top.label,readings.filter(Boolean).join(' '));
  }
  const market=panel('시장 국면별 월평균 수익률','선택 종목의 매수 후 보유 월수익률을 기준으로 +2% 이상은 상승장, −2% 이하는 하락장, 그 사이는 횡보장으로 분류합니다. 시작·종료 월의 일부 기간도 포함하며 해당 월이 없으면 —로 표시합니다.',
   marketReading()+calendar+table(['전략 / 조건',...regimes(months,months).map((g,i)=>['상승장','하락장','횡보장'][i]+' · '+g.count+'개월')],
    months.length?rows.map(r=>[r.name,...regimes(months,r.result.monthly||[]).map(g=>g.value==null?'—':'<span class="er-heat" style="background:rgba('+(g.value<0?'38,99,213':'225,70,79')+','+Math.min(.24,Math.abs(g.value)*2.4)+')">'+pctHtml(g.value)+'</span>')]):[],'검증된 매수 후 보유 월별 수익률이 필요합니다.'));
  const order=['price','news','fundamentals','all'];
  const changes=pairs(ai,(a,b)=>a.model===b.model&&a.length===b.length&&a.repeat===b.repeat&&a.data!==b.data)
   .map(([a,b])=>order.indexOf(a.data)<order.indexOf(b.data)?[a,b]:[b,a])
   .filter(([a,b])=>a.data==='price'||b.data==='all');
  function informationReading(){
   if(legacy||!changes.length)return '';
   const grouped=new Map();
   for(const [a,b] of changes){
    const key=[a.model,a.length,a.data,b.data].join(':');
    if(!grouped.has(key))grouped.set(key,[]);
    grouped.get(key).push([a,b]);
   }
   return [...grouped.values()].map(list=>{
    const [[a,b]]=list, before=mean(list.map(pair=>pair[0].ret)),after=mean(list.map(pair=>pair[1].ret));
    if(!num(before)||!num(after))return '';
    const d=score(after)-score(before),wins=list.filter(([x,y])=>score(y.ret)>score(x.ret)).length;
    return explain(esc([a.model,lengths[a.length]].join(' · '))+'  /  '+esc(modes[a.data])+' → '+esc(modes[b.data]),
     '평균 수익률이 '+pct(before)+'에서 '+pct(after)+'로 '+(d?gap(after,before)+(d>0?' 높아졌습니다.':' 낮아졌습니다.'):'표시한 자릿수에서 같았습니다.')+
     (list.length>1?' 같은 회차끼리 비교한 '+list.length+'쌍 중 '+wins+'쌍에서 추가 후 수익률이 높았습니다.':' 한 쌍만 비교한 결과입니다.'));
   }).join('');
  }
  const info=panel('입력 정보에 따른 성과 차이','같은 모델·입력 길이·회차에서 추가 전후의 차이를 비교합니다. 토큰 한도에 따라 주가 자료량도 달라질 수 있어 정보의 독립적인 인과 효과로 볼 수 없습니다.',
   informationReading()+bars(changes.map(([a,b])=>({label:a.name+' → '+esc(modes[b.data]),value:b.ret-a.ret,text:delta(b.ret,a.ret)})))+
   table(['기준 조건','변경 후','기준 수익률','변경 수익률','수익률 차이','MDD 차이'],changes.map(([a,b])=>[
    a.name,esc(modes[b.data]),pct(a.ret),pct(b.ret),delta(b.ret,a.ret),delta(b.result.metrics.mdd,a.result.metrics.mdd)]),
    '같은 모델과 길이로 주가와 주가 + 뉴스 등 비교 가능한 두 조건을 완료한 기록이 필요합니다.'));
  function behaviorReading(){
   if(!top)return '';
   const cash=mean(top.runs.map(r=>r.behavior?.avgCashWeight)),fixed=mean(top.runs.map(consistency));
   const trades=mean(top.runs.map(r=>r.result.trades.length));
   return explain(top.label,(num(cash)?'평가액 중 평균 '+pct(cash)+'를 현금으로 보유했습니다. ':'')+
    '실험 한 번에 평균 '+trades.toFixed(1)+'건이 체결됐습니다. '+(num(fixed)?'직전과 같은 목표 비중을 제시한 비율은 평균 '+pct(fixed)+'입니다. ':'')+
    '여러 종목을 한 번에 조정하면 한 번의 판단으로도 여러 건이 체결됩니다.');
  }
  const behavior=panel('매매 빈도와 비중 유지율','비중 유지율은 직전 판단과 모든 목표 비중이 같은 횟수의 비율입니다. 판단이 1회뿐이면 계산하지 않습니다. 실제 체결 건수는 종목별로 집계합니다.',
   behaviorReading()+(ai.length?'<h4>평균 현금 비중</h4>'+bars(ai.map(c=>({label:c.name,value:c.behavior?.avgCashWeight,text:pct(c.behavior?.avgCashWeight)})),false,1)+
   '<h4>실제 체결 건수</h4>'+bars(ai.map(c=>({label:c.name,value:c.result.trades.length,text:c.result.trades.length+'건'})),false):'')+
   table(['AI 조건','판단 수','체결 수','판단당 체결','비중 유지율','평균 현금 비중'],ai.map(c=>{
    const n=c.decisions.length,t=c.result.trades.length;
    return [c.name,n,t,n?(t/n).toFixed(2):'—',pct(consistency(c)),pct(c.behavior?.avgCashWeight)];
   })));
  const costPanel=panel('API 비용과 순수익률','저장된 입력·캐시·출력 토큰으로 추정한 완료 조건별 비용입니다. 세금·무료 혜택은 제외하며 사용량이 없으면 —로 표시합니다.',
   '<label class="exp-fx">환산 환율 (원/USD) <input type="number" min="1" max="100000" value="1500" step="any" required></label><div class="exp-cost-body"></div>'+
   '<details><summary>적용 단가 · 100만 토큰당 USD</summary>'+table(['모델','일반 입력','캐시 입력','출력'],Object.entries(rates).map(([m,r])=>[m,...r]))+'</details>');
  const tabs=titles.map((title,i)=>'<button type="button" role="tab" id="ert-'+i+'" aria-controls="erp-'+i+'">'+title+'</button>').join('');
  const methods=new Set((data.cells||[]).flatMap(c=>(c.decisions||[]).map(d=>d.connection||'unknown')));
  const billing=methods.has('plus')?'<p class="exp-budget-box">ChatGPT 구독'+(methods.size>1?' 및 다른 연결':'')+'으로 실행했습니다. 금액과 비용 차감 수익률은 API 단가로 비교한 추정치이며 실제 청구액과 다릅니다.</p>':'';
  root.innerHTML=billing+(legacy?'<p class="exp-budget-box warn">구버전 기록 · 원장 검증 불가. 아래 값은 저장된 수치로 계산한 참고용이며 순위에서 제외합니다.</p>':'')+'<div class="exp-report-tabs" role="tablist" aria-label="실험 결과">'+tabs+'</div>'+
   [summary,strategy,info,costPanel,behavior,market].map((html,i)=>'<div role="tabpanel" tabindex="0" id="erp-'+i+'" aria-labelledby="ert-'+i+'">'+html+'</div>').join('');
  const fx=root.querySelector('.exp-fx input');
  function costs(){
   const f=fx.valueAsNumber,target=root.querySelector('.exp-cost-body');
   if(!fx.checkValidity()){target.textContent='환율은 1~100,000원으로 입력하세요.';return;}
   const matches=pairs(ai.filter(c=>c.cost),sameInput).map(([a,b])=>a.cost.usd>=b.cost.usd?[a,b]:[b,a]);
   const fee=num(top?.cost)?top.cost*f:null;
   const reading=top&&num(top.cost)&&data.config.capital>0?explain(top.label,
    '실험 1회당 평균 호출 비용은 약 '+money(fee)+'입니다. 초기 투자금에서 이 비용을 부담할 경우 평균 수익률은 차감 전 '+pct(top.ret)+', 차감 후 '+pct(top.ret-fee/data.config.capital)+'입니다.'):'';
   target.innerHTML=reading+bars(ai.filter(c=>c.cost).map(c=>({label:c.name,value:c.cost.usd*f,text:money(c.cost.usd*f)})),false)+
    table(['조건','총 토큰','추정 USD','추정 비용','비용 차감 수익률'],ai.map(c=>[c.name,
    c.cost?.tokens.toLocaleString()??'—',c.cost?'$'+c.cost.usd.toFixed(5):'—',c.cost?money(c.cost.usd*f):'—',
    c.cost?pctHtml(c.ret-c.cost.usd*f/data.config.capital):'—']))+
    '<h3>손익분기 투자금</h3>'+note('같은 입력 자료와 판단일을 사용한 모델끼리 비교합니다. 관측된 수익률 차이와 비용이 유지된다고 가정하고 추가 비용을 수익률 차이로 나눕니다.')+
    table(['비용이 높은 조건','비교 모델','수익률 차이','손익분기 투자금'],matches.map(([h,l])=>[h.name,esc(l.model),delta(h.ret,l.ret),breakEven(h,l,f)]),
     '동일한 입력 해시와 사용량이 기록된 모델 2개 이상이 필요합니다.');
  }
  fx.oninput=costs;costs();
  let stratMetric='return',stratWithBase=true,stratChartsMounted=false;
  function renderStrategyVisuals(){
   if(typeof window==='undefined'||!window.echarts||!ai.length)return;
   const shell=root.querySelector?.('[data-strat-viz="1"]');
   if(!shell)return;
   disposeCharts();
   if(typeof window.ResizeObserver!=='undefined'){
    chartResizeObs=new window.ResizeObserver(()=>{for(const c of activeCharts){try{if(c.getDom()?.offsetParent!==null)c.resize();}catch{}}});
   }
   const initChart=el=>{
    if(!el)return null;
    const ch=window.echarts.init(el,null,{renderer:'canvas'});
    activeCharts.push(ch);
    chartResizeObs?.observe(el);
    return ch;
   };
   const metricVal=item=>stratMetric==='return'?item.ret:stratMetric==='mdd'?item.mdd:item.sharpe;
   const fmtMetric=v=>!num(v)?'—':stratMetric==='sharpe'?v.toFixed(2):(v*100).toFixed(2)+'%';
   const axisMetric=v=>stratMetric==='sharpe'?Number(v).toFixed(2):Number(v).toFixed(1)+'%';

   // 1) Ranked horizontal bar chart
   const barEl=shell.querySelector?.('[data-chart="bar"]');
   if(barEl){
    const list=[...stratViz.points,...(stratWithBase?stratViz.basePoints:[])]
     .filter(x=>num(metricVal(x)))
     .sort((a,b)=>metricVal(a)-metricVal(b)); // ECharts draws yAxis bottom-to-top, so highest ends at top
    const h=Math.max(250,list.length*30+68);
    barEl.style.height=h+'px';
    const ch=initChart(barEl);
    if(ch&&list.length){
     const toPlot=v=>stratMetric==='sharpe'?Number(v.toFixed(3)):Number((v*100).toFixed(2));
     const modelIdx=m=>Math.max(0,stratViz.models.indexOf(m));
     ch.setOption({
      animation:false,
      tooltip:{
       trigger:'axis',axisPointer:{type:'shadow'},
       formatter:params=>{
        const p=params[0];if(!p)return '';
        const it=list[p.dataIndex];
        return '<div style="font-weight:700;margin-bottom:4px">'+it.name+'</div>'+
         '<div>누적수익률: <strong>'+pct(it.ret)+'</strong></div>'+
         '<div>최대 낙폭(MDD): <strong>'+pct(it.mdd)+'</strong></div>'+
         '<div>샤프지수: <strong>'+(num(it.sharpe)?it.sharpe.toFixed(2):'—')+'</strong></div>'+
         '<div>최종 평가액: <strong>'+money(it.final)+'</strong></div>';
       }
      },
      grid:{left:10,right:60,top:16,bottom:28,containLabel:true},
      xAxis:{
       type:'value',
       min:v=>v.min<0?Number((v.min*1.26).toFixed(2)):0,
       max:v=>v.max>0?Number((v.max*1.22).toFixed(2)):0,
       axisLabel:{formatter:axisMetric,fontSize:11},
       splitLine:{lineStyle:{color:'#e8eef7'}}
      },
      yAxis:{type:'category',data:list.map(x=>x.name),axisLabel:{fontSize:11,width:185,overflow:'truncate'},axisTick:{show:false}},
      series:[{
       type:'bar',barMaxWidth:20,
       data:list.map(it=>{
        const raw=metricVal(it);
        return {
         value:toPlot(raw),
         label:{position:raw<0?'left':'right'},
         itemStyle:{
          color:it.isBase?'#64748b':modelColor(it.model,modelIdx(it.model)),
          borderRadius:raw>=0?[0,4,4,0]:[4,0,0,4],
          opacity:it.isBase?0.78:0.92,
         }
        };
       }),
       label:{
        show:true,fontSize:11,fontWeight:600,color:'#1e293b',
        formatter:p=>fmtMetric(metricVal(list[p.dataIndex]))
       },
      }]
     },true);
    }
   }

   // 2) Risk-Return Scatter chart
   const scEl=shell.querySelector?.('[data-chart="scatter"]');
   if(scEl){
    const barH=barEl?parseInt(barEl.style.height,10)||360:360;
    scEl.style.height=Math.max(360,Math.min(barH,480))+'px';
    const ch=initChart(scEl);
    const holdPt=stratViz.basePoints.find(b=>b.id==='hold');
    const aiValid=stratViz.points.filter(p=>num(p.mddAbs)&&num(p.ret));
    const baseValid=stratWithBase?stratViz.basePoints.filter(p=>num(p.mddAbs)&&num(p.ret)):[];
    const allSc=[...aiValid,...baseValid];
    const bestAi=aiValid.length?aiValid.reduce((a,b)=>b.ret>a.ret?b:a):null;
    const shortBaseName=nm=>String(nm||'').split(' · ')[0];
    const scSeries=stratViz.models.map((m,i)=>({
     name:m,type:'scatter',symbolSize:13,
     itemStyle:{color:modelColor(m,i),borderColor:'#fff',borderWidth:1.8,opacity:0.92},
     data:aiValid.filter(p=>p.model===m).map(p=>({
      value:[Number((p.mddAbs*100).toFixed(2)),Number((p.ret*100).toFixed(2))],
      item:p,
      label:bestAi&&p===bestAi?{show:true,formatter:'★ 최고',position:'top',distance:6,fontSize:11,fontWeight:700,color:modelColor(m,i)}:{show:false},
     })),
    }));
    if(baseValid.length){
     const markLines=[];
     if(holdPt&&num(holdPt.mddAbs)&&num(holdPt.ret)){
      markLines.push({yAxis:Number((holdPt.ret*100).toFixed(2)),label:{show:false}});
      markLines.push({xAxis:Number((holdPt.mddAbs*100).toFixed(2)),label:{show:false}});
     }
     scSeries.push({
      name:'기준 전략',type:'scatter',symbol:'diamond',symbolSize:14,
      itemStyle:{color:'#334155',borderColor:'#fff',borderWidth:1.8},
      label:{show:true,position:'top',distance:6,fontSize:11,fontWeight:600,color:'#334155',formatter:p=>shortBaseName(p.data?.item?.name)},
      data:baseValid.map(p=>({
       value:[Number((p.mddAbs*100).toFixed(2)),Number((p.ret*100).toFixed(2))],item:p
      })),
      markLine:markLines.length?{silent:true,symbol:'none',lineStyle:{type:'dashed',color:'#94a3b8',width:1.2},data:markLines}:undefined,
     });
    }
    if(ch&&allSc.length){
     const xs=allSc.map(p=>p.mddAbs*100),ys=allSc.map(p=>p.ret*100);
     const xSpan=Math.max(Math.max(...xs)-Math.min(...xs),1),ySpan=Math.max(Math.max(...ys)-Math.min(...ys),1);
     const xMin=Math.max(0,Number((Math.min(...xs)-xSpan*0.2).toFixed(1)));
     const xMax=Number((Math.max(...xs)+xSpan*0.2).toFixed(1));
     const yMin=Number((Math.min(...ys)-ySpan*0.22).toFixed(1));
     const yMax=Number((Math.max(...ys)+ySpan*0.25).toFixed(1));
     ch.setOption({
      animation:false,
      tooltip:{
       trigger:'item',
       formatter:p=>{
        const it=p.data?.item;if(!it)return '';
        return '<div style="font-weight:700;margin-bottom:4px">'+it.name+'</div>'+
         '<div>누적수익률: <strong>'+pct(it.ret)+'</strong></div>'+
         '<div>최대 낙폭(MDD): <strong>'+pct(it.mdd)+'</strong></div>'+
         '<div>샤프지수: <strong>'+(num(it.sharpe)?it.sharpe.toFixed(2):'—')+'</strong></div>'+
         '<div>최종 평가액: <strong>'+money(it.final)+'</strong></div>';
       }
      },
      legend:{bottom:4,type:'scroll',textStyle:{fontSize:11}},
      grid:{left:16,right:26,top:34,bottom:76,containLabel:true},
      xAxis:{
       type:'value',name:'최대 낙폭 |MDD| (%)',nameLocation:'middle',nameGap:28,
       nameTextStyle:{fontSize:11,color:'#64748b',fontWeight:600},
       min:xMin,max:xMax,
       axisLabel:{formatter:v=>Number(v).toFixed(1)+'%',fontSize:11},
       splitLine:{lineStyle:{color:'#e8eef7'}}
      },
      yAxis:{
       type:'value',name:'누적수익률 (%)',nameGap:12,
       nameTextStyle:{fontSize:11,color:'#64748b',fontWeight:600},
       min:yMin,max:yMax,
       axisLabel:{formatter:v=>Number(v).toFixed(1)+'%',fontSize:11},
       splitLine:{lineStyle:{color:'#e8eef7'}}
      },
      series:scSeries,
     },true);
    }
   }

   // 3) Model·Length × Data Heatmap
   const hmEl=shell.querySelector?.('[data-chart="heatmap"]');
   if(hmEl&&stratViz.hasHeatmap){
    const h=Math.max(250,stratViz.yLabels.length*48+112);
    hmEl.style.height=h+'px';
    const ch=initChart(hmEl);
    const vals=stratViz.heatmapCells.map(c=>c[stratMetric]).filter(num);
    if(ch&&vals.length){
     const minV=Math.min(...vals),maxV=Math.max(...vals);
     const scaleVal=v=>stratMetric==='sharpe'?Number(v.toFixed(2)):Number((v*100).toFixed(2));
     const hData=stratViz.heatmapCells.filter(c=>num(c[stratMetric])).map(c=>({
      value:[c.x,c.y,scaleVal(c[stratMetric])],meta:c
     }));
     ch.setOption({
      animation:false,
      tooltip:{
       position:'top',
       formatter:p=>{
        const c=p.data?.meta;if(!c)return '';
        return '<div style="font-weight:700;margin-bottom:4px">'+c.rowLabel+' · '+c.colLabel+'</div>'+
         '<div>누적수익률: <strong>'+pct(c.return)+'</strong></div>'+
         '<div>최대 낙폭(MDD): <strong>'+pct(c.mdd)+'</strong></div>'+
         '<div>샤프지수: <strong>'+(num(c.sharpe)?c.sharpe.toFixed(2):'—')+'</strong></div>'+
         (c.count>1?'<div style="color:#64748b">평균 ('+c.count+'회 반복)</div>':'');
       }
      },
      grid:{left:12,right:24,top:14,bottom:66,containLabel:true},
      xAxis:{type:'category',data:stratViz.xLabels,axisLine:{show:false},axisTick:{show:false},axisLabel:{fontSize:12,fontWeight:700,color:'#1e293b',margin:10}},
      yAxis:{type:'category',data:stratViz.yLabels,axisLine:{show:false},axisTick:{show:false},axisLabel:{fontSize:12,fontWeight:600,color:'#1e293b',margin:10}},
      visualMap:{
       dimension:2,
       min:scaleVal(minV),max:scaleVal(maxV===minV?minV+0.01:maxV),
       orient:'horizontal',left:'center',bottom:6,itemWidth:14,itemHeight:180,
       text:['우수','부진'],textStyle:{fontSize:11,color:'#475569'},
       inRange:{color:['#fca5a5','#fed7aa','#fef9c3','#bbf7d0','#22c55e']},
       formatter:v=>stratMetric==='sharpe'?Number(v).toFixed(2):Number(v).toFixed(1)+'%',
      },
      series:[{
       type:'heatmap',data:hData,
       itemStyle:{borderColor:'#ffffff',borderWidth:3,borderRadius:6},
       label:{show:true,fontSize:12,fontWeight:700,color:'#0f172a',formatter:p=>stratMetric==='sharpe'?Number(p.data.value[2]).toFixed(2):Number(p.data.value[2]).toFixed(2)+'%'},
       emphasis:{itemStyle:{borderColor:'#1e293b',borderWidth:2,shadowBlur:6,shadowColor:'rgba(15,23,42,.2)'}}
      }]
     },true);
    }
   }

   if(!stratChartsMounted){
    stratChartsMounted=true;
    shell.querySelectorAll?.('[data-strat-metric]').forEach(btn=>{
     btn.onclick=()=>{
      stratMetric=btn.dataset.stratMetric;
      shell.querySelectorAll?.('[data-strat-metric]').forEach(b=>b.classList.toggle('active',b===btn));
      renderStrategyVisuals();
     };
    });
    const baseChk=shell.querySelector?.('[data-strat-base="1"]');
    if(baseChk)baseChk.onchange=()=>{stratWithBase=baseChk.checked;renderStrategyVisuals();};
   }
  }

  const buttons=[...root.querySelectorAll('[role=tab]')];
  function select(i,focus){
   buttons.forEach((b,j)=>{
    b.setAttribute('aria-selected',String(i===j));b.tabIndex=i===j?0:-1;
    root.querySelector('#erp-'+j).hidden=i!==j;
   });
   if(i===1){
    if(!activeCharts.length)renderStrategyVisuals();
    else for(const c of activeCharts){try{c.resize();}catch{}}
   }
   if(focus)buttons[i].focus();
  }
  buttons.forEach((b,i)=>{
   b.onclick=()=>select(i);
   b.onkeydown=e=>{
    const n=buttons.length,j={ArrowLeft:(i+n-1)%n,ArrowRight:(i+1)%n,Home:0,End:n-1}[e.key];
    if(Number.isInteger(j)){e.preventDefault();select(j,true);}
   };
  });
  select(0);
 }
 // Quote delimiters and line breaks, and keep untrusted labels and AI text
 // from being interpreted as spreadsheet formulas. Numeric losses stay numeric.
 function csvField(value){
  let text=String(value??'');
  if(typeof value==='string' && /^\s*[=+@-]/.test(text))text="'"+text;
  return /[",\r\n]/.test(text)?'"'+text.replace(/"/g,'""')+'"':text;
 }
 function experimentCsv(data,kind,{modes,lengths}){
  if(!['trades','ledger'].includes(kind))throw Error('지원하지 않는 내보내기 형식입니다.');
  const symbols=data.config.symbols||[];
  const header=['실험 ID','전략 ID','전략명','모델','입력 정보','입력 길이','반복 번호','검증 상태'];
  if(kind==='trades'){
   header.push('종목','종목명','구분','판단시각(UTC)','체결시각(UTC)','체결가격','통화','수량','거래금액(원)','환율',
    '수수료(원)','환전비용(원)','목표비중(%)','판단근거','근거 ID','계좌 ID','주문 ID','신호 ID');
  }else{
   header.push('날짜(UTC)','총평가액(원)','원화현금(원)','달러현금(USD)','환율','총현금(원)','외부납입(원)','누적납입(원)','TWR지수','낙폭(%)');
   for(const s of symbols)header.push(s+'_수량',s+'_비중(%)');
  }
  const lines=[header.map(csvField).join(',')];
  function add(run,cell){
   const id=cell?cell.id:'base:'+run.id;
   const model=cell?(cell.model||data.model||'gpt-5.4'):'';
   const mode=cell?(modes[cell.data]||cell.data):'';
   const length=cell?(lengths[cell.length]||cell.length):'';
   const label=cell?[model,mode,length,'#'+cell.repeat].join(' · '):run.label;
   const common=[data.id,id,label,model,mode,length,cell?.repeat,data.validation?.strategyVerdicts?.[id]?.status||'미검증'];
   const append=values=>lines.push([...common,...values].map(csvField).join(','));
   if(kind==='trades'){
    const decisions=new Map((cell?.decisions||[]).map(d=>[d.date,d.answer]));
    const signals=new Map((run.signals||[]).map(s=>[s.signalId,s]));
    for(const t of run.trades||[]){
     const answer=decisions.get(t.signalAt?.slice(0,10));
     append([t.symbol,t.name,t.side,t.signalAt,t.date,t.price,t.currency,t.units,t.amountKRW,t.fx,t.feeKRW,t.fxFeeKRW,
      answer?.allocation?.[t.symbol],answer?.rationale||signals.get(t.signalId)?.reason||t.reason,
      answer?.evidenceIds?.join(' | '),t.accountId,t.orderId,t.signalId]);
    }
   }else{
    for(const p of run.points||[]){
     const values=[p.date,p.value,p.cashKRW,p.cashUSD,p.fx,p.cash,p.flow,p.contributed,p.nav,num(p.drawdown)?p.drawdown*100:null];
     for(const s of symbols)values.push(p.units?.[s],p.weights?.[s]);
     append(values);
    }
   }
  }
  for(const c of data.cells||[])if(c.status==='completed'&&c.result)add(c.result,c);
  for(const b of data.baselines||[])add(b,null);
  return '\uFEFF'+lines.join('\r\n');
 }
 return {mount,bars,eligible,experimentCsv,usage,consistency,regimes,sameInput,breakEven,buildStrategyChartData};
})();
if(typeof module!=='undefined')module.exports=ExperimentResults;
