'use strict';
const $=(s,root=document)=>root.querySelector(s), $$=(s,root=document)=>[...root.querySelectorAll(s)];
const icons={
 menu:'M4 6h16M4 12h16M4 18h16',book:'M12 5v15M12 5C8 2 3 4 3 4v15s5-2 9 1c4-3 9-1 9-1V4s-5-2-9 1Z',
 activity:'m3 12 4-5 4 10 4-14 3 9h3',pie:'M11 3a9 9 0 1 0 10 10h-10V3ZM14 3v7h7a9 9 0 0 0-7-7Z',
 compare:'M8 4v16M16 4v16M3 8h10M11 16h10',shield:'M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6l-8-3Zm-4 9 3 3 5-6',
 list:'M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01',folder:'M3 7V5h7l2 3h9v12H3V7Z',
 database:'M20 6c0 2-4 3-8 3S4 8 4 6s4-3 8-3 8 1 8 3ZM4 6v12c0 2 4 3 8 3s8-1 8-3V6M4 12c0 2 4 3 8 3s8-1 8-3',
 layers:'m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',globe:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z',
 save:'M4 3h13l4 4v14H3V3h1Zm3 0v6h10V3M7 21v-8h10v8',sliders:'M4 7h7M15 7h5M4 17h3M11 17h9M11 4v6M7 14v6',
 chevron:'m7 10 5 5 5-5',info:'M12 11v6M12 7h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',play:'m8 4 12 8-12 8V4Z',
 download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',upload:'M12 16V4m-5 5 5-5 5 5M4 16v5h16v-5',
 chart:'M3 3v18h18M7 14l4-5 4 2 5-7',sparkles:'m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3ZM20 2v4m-2-2h4',
 x:'m6 6 12 12M6 18 18 6',plus:'M12 5v14M5 12h14',search:'M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
 check:'m5 12 4 4L19 6',wallet:'M3 6h17v14H3V6Zm0 0V4h14v2M15 11h6v5h-6v-5Z',trend:'m3 17 6-6 4 4 8-10M15 5h6v6',
 clock:'M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',copy:'M8 8h13v13H8V8ZM16 8V3H3v13h5'};
function icon(name){return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[name]||icons.info}"></path></svg>`}
function hydrate(){ $$('[data-icon]').forEach(el=>{el.innerHTML=icon(el.dataset.icon);el.removeAttribute('data-icon')}) }
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
const num=(n,d=0)=>Number(n).toLocaleString('ko-KR',{maximumFractionDigits:d,minimumFractionDigits:d});
const pct=(n,d=2)=>(n==null?'—':`${n>0?'+':''}${num(n*100,d)}%`);
const money=n=>`${num(n)}원`;
const colors=['#268878','#c89b61','#7f87b9','#6aa1b2','#54795b','#b87671','#a691b2','#7697a7'];
const LIVE=[{symbol:'005930.KS',name:'삼성전자',market:'KR',currency:'KRW',type:'주식'},
 {symbol:'AAPL',name:'Apple · 애플',market:'US',currency:'USD',type:'주식'},
 {symbol:'BND',name:'Vanguard Total Bond Market ETF',market:'US',currency:'USD',type:'채권 ETF'},
 {symbol:'VOO',name:'Vanguard S&P 500 ETF',market:'US',currency:'USD',type:'ETF'}];
function defaults(){const a=LIVE;return [
 {name:'포트폴리오 A',assets:[{...a[0],weight:40},{...a[1],weight:30},{...a[2],weight:30}]},
 {name:'포트폴리오 B',assets:[{...a[3],weight:60},{...a[2],weight:40}]}];}
const state={mode:'live',portfolios:defaults(),compare:true,response:null,dirty:false,loading:false,
 token:'',chartType:'value',chartPortfolio:'0',range:'ALL',hidden:new Set(),detail:'0-0',tradePage:0,searchPortfolio:0,market:'',searchSequence:0};
const fields=['capital','start','end','months','feeKR','feeUS','feeFX'];
function config(){const result={mode:state.mode,portfolios:structuredClone(state.portfolios.slice(0,state.compare?2:1))};for(const key of fields)result[key]=$('#'+key).value;return result}
function toast(message){const el=$('#toast');el.textContent=message;el.hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.hidden=true,4200)}
function markDirty(){state.dirty=true;$('#dirty-badge').hidden=!state.response}
function dialog(id){$('#'+id).showModal()}
async function api(path,body){
 if(window.FOLIO_STANDALONE)return window.FolioOffline.api(path,body);
 const options=body?{method:'POST',headers:{'Content-Type':'application/json','X-Folio-Token':state.token},body:JSON.stringify(body)}:{};
 const response=await fetch(path,options);const payload=await response.json();
 if(!response.ok){const error=new Error(window.FinUX?.explain(payload.error,response.status)||payload.error||'요청에 실패했습니다.');error.payload=payload;throw error}return payload;
}
function labelMark(a){return a.market==='KR'?'KR':a.type.includes('ETF')?'ETF':'US'}
function renderPortfolios(){
 $('#portfolios').classList.toggle('single',!state.compare);
 $('#portfolios').innerHTML=state.portfolios.slice(0,state.compare?2:1).map((p,pi)=>{
  const total=p.assets.reduce((n,a)=>n+Number(a.weight),0);let acc=0;
  const gradient=p.assets.map((a,i)=>{const prev=acc;acc+=Number(a.weight);return `${colors[i]} ${prev}% ${acc}%`}).join(',');
  return `<article class="portfolio-card"><div class="portfolio-card-header"><span class="portfolio-letter ${pi?'b':''}">${pi?'B':'A'}</span><span class="portfolio-name">${esc(p.name)}</span><div class="portfolio-caption"><span class="allocation-total ${Math.abs(total-100)>.001?'invalid':''}" data-total="${pi}">합계 ${num(total,1)}%</span><div class="mini-donut" style="background:conic-gradient(${gradient||'#e8ede8 0% 100%'})" aria-hidden="true"></div></div></div><table class="asset-table"><thead><tr><th>자산</th><th>시장</th><th>투자 비중</th></tr></thead><tbody>${p.assets.map((a,i)=>`<tr><td><div class="asset-name-cell"><span class="asset-mark ${a.market==='US'?'us':''}">${labelMark(a)}</span><div><div class="asset-name" title="${esc(a.name)}">${esc(a.name)}</div><div class="asset-symbol">${esc(a.symbol)} · ${esc(a.currency)}</div></div></div></td><td style="text-align:center"><span class="market-chip">${a.market==='KR'?'한국':'미국'}</span></td><td><div class="asset-weight"><input type="number" min="0.01" max="100" step="0.1" value="${a.weight}" data-weight="${pi}:${i}" aria-label="포트폴리오 ${pi?'B':'A'} ${esc(a.name)} 비중"><span>%</span><button class="icon-button remove-asset" data-remove="${pi}:${i}" aria-label="${esc(a.name)} 제거">${icon('x')}</button></div></td></tr>`).join('')}</tbody></table>${p.assets.length?'':'<p class="search-empty">비교할 자산을 추가해 주세요.</p>'}<div class="portfolio-bottom"><button class="add-asset" data-add="${pi}" ${p.assets.length>=5?'disabled':''}>${icon('plus')}자산 추가</button><div style="display:flex;gap:14px">${pi?`<button class="text-button" data-copy="1">${icon('copy')} A 복사</button>`:''}<button class="text-button" data-equal="${pi}">동일 비중</button></div></div></article>`;
 }).join('');
 $$('[data-weight]').forEach(el=>el.addEventListener('input',()=>{const [p,i]=el.dataset.weight.split(':').map(Number);state.portfolios[p].assets[i].weight=Number(el.value);const total=state.portfolios[p].assets.reduce((n,a)=>n+a.weight,0);const tag=$(`[data-total="${p}"]`);tag.textContent=`합계 ${num(total,1)}%`;tag.classList.toggle('invalid',Math.abs(total-100)>.001);markDirty()}));
 $$('[data-remove]').forEach(el=>el.onclick=()=>{const [p,i]=el.dataset.remove.split(':').map(Number);state.portfolios[p].assets.splice(i,1);markDirty();renderPortfolios()});
 $$('[data-add]').forEach(el=>el.onclick=()=>openSearch(Number(el.dataset.add)));
 $$('[data-equal]').forEach(el=>el.onclick=()=>{const p=state.portfolios[Number(el.dataset.equal)],n=p.assets.length;if(!n)return;const w=Math.floor(1000/n)/10;p.assets.forEach((a,i)=>a.weight=i===n-1?Math.round((100-w*(n-1))*10)/10:w);markDirty();renderPortfolios()});
 $$('[data-copy]').forEach(el=>el.onclick=()=>{state.portfolios[1].assets=structuredClone(state.portfolios[0].assets);markDirty();renderPortfolios();toast('A의 자산과 비중을 B에 복사했어요.')});
}
function renderMode(){$('#mode-tag').textContent='실제 데이터';$('#mode-tag').classList.add('live');$('#mode-description').textContent='선택한 종목의 과거 가격·환율을 수집하고 검증합니다.';}
function clearResults(){
 $('#results-content').hidden=true;$('#empty-result').hidden=false;$('#risk-section').hidden=true;$('#transactions-section').hidden=true;
 $('#result-period').textContent='투자 조건을 설정하고 실행해 주세요.';$('#export').disabled=true;$('#export-trades').disabled=true;
}
function validate(){
 const c=config();
 for(const p of c.portfolios){if(!p.assets.length)return `${p.name}에 자산을 추가해 주세요.`;const sum=p.assets.reduce((n,a)=>n+a.weight,0);if(p.assets.some(a=>!Number.isFinite(a.weight)||a.weight<=0)||Math.abs(sum-100)>.001)return `${p.name}의 비중 합계를 100%로 맞춰 주세요. 현재 ${num(sum,1)}%입니다.`}
 if(!c.start||!c.end||c.start>=c.end)return '시작일과 종료일을 확인해 주세요.';
 if(!Number.isFinite(Number(c.capital))||Number(c.capital)<10000)return '투자 예산은 10,000원 이상 입력해 주세요.';
 if(!Number.isInteger(Number(c.months))||Number(c.months)<1||Number(c.months)>120)return '분할매수 횟수를 확인해 주세요.';
 const [year,month]=c.start.split('-').map(Number);const last=new Date(Date.UTC(year,month-1+Number(c.months)-1,1)).toISOString().slice(0,10);
 if(last>c.end)return '투자 기간 안에 모든 분할매수 회차가 들어가야 합니다.';
 return null;
}
function setBusy(value){state.loading=value;$('#run').disabled=value;$('#run').innerHTML=value?'<span class="spinner"></span><span>데이터 확인 · 계산 중</span>':`${icon('play')}<span>백테스트 실행</span>`}
async function runBacktest(){
 if(state.loading)return;
 const error=validate();$('#input-error').hidden=!error;if(error){$('#input-error').textContent=error;return}
 const request=config(),signature=JSON.stringify(request);setBusy(true);$('#data-error').hidden=true;
 try{
  const result=await api('/api/backtest',request);state.response=result;state.dirty=signature!==JSON.stringify(config());state.hidden.clear();state.tradePage=0;
  if(!result.results.some(x=>x.id===state.detail))state.detail=result.results[0].id;
  $('#dirty-badge').hidden=!state.dirty;renderResults();
 }catch(error){
  $('#data-error').hidden=false;$('#data-error').innerHTML=`<h3>${icon('info')} ${esc(window.FinUX?.explain(error.message)||error.message)}</h3><p>투자 결과를 임의로 생성하지 않았습니다. 데이터 상태를 확인해 주세요.</p>${(error.payload?.details||[]).map(x=>`<div class="error-item"><strong>${esc(x.symbol)} · ${esc(x.status)}</strong><span>${esc(x.message)}</span></div>`).join('')}<div class="error-actions"><button class="button button-white small" id="error-data">데이터 관리 열기</button><button class="button button-white small" id="error-guide">계산 가이드</button></div>`;
  $('#error-data').onclick=openData;$('#error-guide').onclick=()=>dialog('guide-dialog');
  if(!state.response)clearResults();else{state.dirty=true;$('#dirty-badge').hidden=false}
 }finally{setBusy(false)}
}
function renderResults(){
 const result=state.response;if(!result)return;
 window.FinvestigeReports?.mountAfter($('#results-content'),result);
 $('#results-content').hidden=false;$('#empty-result').hidden=true;$('#risk-section').hidden=false;$('#transactions-section').hidden=false;
 $('#export').disabled=false;$('#export-trades').disabled=false;
 $('#result-period').textContent=`${result.config.start.replaceAll('-','.')} – ${result.config.end.replaceAll('-','.')} · 실제 데이터`;
 const best=result.results.reduce((a,b)=>a.metrics.final>b.metrics.final?a:b),base=result.results[0],m=base.metrics;
 $('#metrics').innerHTML=[
  ['최종 평가 자산',`${num(m.final/10000,1)}<small>만 원</small>`,`${base.name} · ${base.label}`, 'wallet',''],
  ['총수익률',pct(m.return),`총손익 ${m.profit>=0?'+':''}${num(m.profit/10000,1)}만 원`,'trend',m.return>=0?'positive':'negative'],
  ['최대낙폭 · MDD',pct(m.mdd), '이전 최고점 대비 가장 큰 하락','shield','negative'],
  ['연환산 변동성',num(m.volatility*100,2)+'%', '달력일 수익률 기준 · √365','activity','']
 ].map(([label,value,foot,ico,cls])=>`<div class="metric"><div class="metric-label">${label}${icon(ico)}</div><div class="metric-value ${cls}">${value}</div><div class="metric-foot">${esc(foot)}</div></div>`).join('');
 $('#performance-table tbody').innerHTML=result.results.map((r,i)=>`<tr class="${r.id===best.id?'highlight-row':''}"><td><div class="strategy-cell"><span class="strategy-dot" style="background:${colors[i]}"></span><span class="strategy-name">${esc(r.label)}<small>${esc(r.name)}${r.id===best.id?'<span class="best-label">최종 자산 최대</span>':''}</small></span></div></td><td>${money(r.metrics.final)}</td><td class="${r.metrics.return>=0?'positive':'negative'}">${pct(r.metrics.return)}</td><td>${num(r.metrics.volatility*100,2)}%</td><td class="negative">${pct(r.metrics.mdd)}</td><td>${money(r.metrics.tradeCost+r.metrics.fxCost)}</td></tr>`).join('');
 $('#chart-portfolio').innerHTML='<option value="0">포트폴리오 A</option>'+(result.config.portfolios.length>1?'<option value="1">포트폴리오 B</option><option value="all">A + B 전체</option>':'');
 if(result.config.portfolios.length<2)state.chartPortfolio='0';$('#chart-portfolio').value=state.chartPortfolio;
 $('#detail-strategy').innerHTML=result.results.map(r=>`<option value="${r.id}">${esc(r.name.replace('포트폴리오 ','')+' · '+r.label)}</option>`).join('');$('#detail-strategy').value=state.detail;
 renderChart();renderDetail();
}
function chartResults(){return state.response.results.filter(r=>state.chartPortfolio==='all'||String(r.portfolio)===state.chartPortfolio)}
function renderChart(){
 if(!state.response)return;
 const results=chartResults(),all=state.response.results;
 $('#chart-title').textContent=state.chartType==='value'?'자산 성장 추이':'고점 대비 하락 추이';
 $('#chart-subtitle').textContent=`과거 조회 데이터 · 배당 재투자 모형 · ${money(Number(state.response.config.capital))}에서 시작`;
 $('#legend').innerHTML=results.map(r=>`<button class="legend-item ${state.hidden.has(r.id)?'off':''}" data-legend="${r.id}" aria-pressed="${!state.hidden.has(r.id)}"><span class="legend-line" style="background:${colors[all.indexOf(r)]}"></span>${esc((state.chartPortfolio==='all'?r.name.replace('포트폴리오 ','')+' · ':'')+r.label)}</button>`).join('');
 $$('[data-legend]').forEach(b=>b.onclick=()=>{state.hidden.has(b.dataset.legend)?state.hidden.delete(b.dataset.legend):state.hidden.add(b.dataset.legend);renderChart()});
 const visible=results.filter(r=>!state.hidden.has(r.id)),holder=$('#chart');
 if(!visible.length){holder.innerHTML='<div class="loading-chart">표시할 전략을 범례에서 선택해 주세요.</div>';return}
 const w=Math.max(holder.clientWidth,300),h=holder.clientHeight||292,pad={left:57,right:16,top:18,bottom:29};
 const total=visible[0].points.length;const offset=state.range==='1Y'?Math.max(0,total-366):state.range==='3Y'?Math.max(0,total-1096):0;
 const arr=visible.map(r=>r.points.slice(offset));
 const key=state.chartType==='value'?'value':'drawdown';
 let min=Infinity,max=-Infinity;for(const points of arr)for(const p of points){min=Math.min(min,p[key]);max=Math.max(max,p[key])}
 if(state.chartType==='drawdown')max=0;
 const spread=Math.max(max-min,state.chartType==='value'?max*.05:.01);min-=spread*.08;if(state.chartType==='value')max+=spread*.08;
 const x=i=>pad.left+i/(arr[0].length-1)*(w-pad.left-pad.right),y=v=>pad.top+(max-v)/(max-min)*(h-pad.top-pad.bottom);
 let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${state.chartType==='value'?'원화 자산 변화':'최대 고점 대비 낙폭'}"><defs><linearGradient id="chart-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${colors[all.indexOf(visible[0])]}" stop-opacity=".11"/><stop offset="100%" stop-color="${colors[all.indexOf(visible[0])]}" stop-opacity="0"/></linearGradient></defs>`;
 for(let i=0;i<=4;i++){const v=min+(max-min)*i/4,yy=y(v);svg+=`<line x1="${pad.left}" y1="${yy}" x2="${w-pad.right}" y2="${yy}" class="chart-grid"/><text x="${pad.left-10}" y="${yy+4}" text-anchor="end" class="chart-axis">${state.chartType==='value'?num(v/10000,0)+'만':num(v*100,0)+'%'}</text>`}
 for(let i=0;i<=5;i++){const ix=Math.round((arr[0].length-1)*i/5),d=arr[0][ix].date;svg+=`<text x="${x(ix)}" y="${h-5}" text-anchor="${i===0?'start':i===5?'end':'middle'}" class="chart-axis">${d.slice(0,7).replace('-','.')}</text>`}
 arr.forEach((points,ri)=>{
  const stride=Math.max(1,Math.floor(points.length/600)),samples=points.map((p,i)=>({p,i})).filter(o=>o.i%stride===0||o.i===points.length-1);
  const d=samples.map(({p,i},j)=>`${j?'L':'M'}${x(i).toFixed(2)},${y(p[key]).toFixed(2)}`).join(' ');
  if(ri===0)svg+=`<path d="${d} L${x(points.length-1)},${h-pad.bottom} L${pad.left},${h-pad.bottom}Z" fill="url(#chart-fill)"/>`;
  svg+=`<path class="chart-line" d="${d}" stroke="${colors[all.indexOf(visible[ri])]}"/>`;
 });
 svg+=`<line id="crosshair" x1="0" y1="${pad.top}" x2="0" y2="${h-pad.bottom}" stroke="#b1c4b8" stroke-dasharray="4 4" visibility="hidden"/><rect x="${pad.left}" y="0" width="${w-pad.left-pad.right}" height="${h-pad.bottom}" fill="transparent" id="chart-hover"/></svg><div class="chart-tooltip" hidden></div>`;
 holder.innerHTML=svg;
 const move=event=>{const rect=holder.getBoundingClientRect(),mx=Math.max(pad.left,Math.min(w-pad.right,event.clientX-rect.left)),i=Math.round((mx-pad.left)/(w-pad.left-pad.right)*(arr[0].length-1));const cross=$('#crosshair');cross.setAttribute('x1',x(i));cross.setAttribute('x2',x(i));cross.setAttribute('visibility','visible');const tip=$('.chart-tooltip',holder);tip.hidden=false;tip.innerHTML=`<strong>${arr[0][i].date.replaceAll('-','.')} · 09:00 KST</strong>`+visible.map((r,n)=>`<div class="tooltip-row"><span style="color:${colors[all.indexOf(r)]}">${esc(r.name.replace('포트폴리오 ','')+' · '+r.label)}</span><b>${key==='value'?money(arr[n][i][key]):pct(arr[n][i][key])}</b></div>`).join('');tip.style.left=`${Math.max(0,Math.min(w-tip.offsetWidth,mx+14))}px`;tip.style.top='20px'};
 $('#chart-hover').addEventListener('pointermove',move);holder.onpointerleave=()=>{$('.chart-tooltip',holder).hidden=true;$('#crosshair').setAttribute('visibility','hidden')};
}
function selectedDetail(){return state.response?.results.find(r=>r.id===state.detail)||state.response?.results[0]}
function renderDetail(){
 const r=selectedDetail();if(!r)return;
 const years=[...new Set(r.monthly.map(m=>m.month.slice(0,4)))];
 $('#heatmap').innerHTML=`<table><thead><tr><th>연도</th>${Array.from({length:12},(_,i)=>`<th>${i+1}월</th>`).join('')}</tr></thead><tbody>${years.map(year=>`<tr><td>${year}</td>${Array.from({length:12},(_,i)=>{const m=r.monthly.find(x=>x.month===`${year}-${String(i+1).padStart(2,'0')}`);if(!m)return '<td style="color:#c7d0c6">—</td>';const v=m.return,alpha=Math.min(.65,.1+Math.abs(v)*3);return `<td style="background:${v>=0?`rgba(70,145,108,${alpha})`:`rgba(198,117,126,${alpha})`};color:${v>=0?'#315f43':'#904a55'}" title="${m.month}: ${pct(v)}">${num(v*100,1)}</td>`}).join('')}</tr>`).join('')}</tbody></table>`;
 const same=state.response.results.filter(x=>x.portfolio===r.portfolio),best=same.reduce((a,b)=>a.metrics.final>b.metrics.final?a:b),safest=same.reduce((a,b)=>a.metrics.mdd>b.metrics.mdd?a:b);
 const m=r.metrics;
 $('#insights').innerHTML=`<div class="insight"><strong>${esc(best.label)}의 최종 자산이 가장 높아요.</strong><p>${esc(r.name)}의 선택 기간에서 ${money(best.metrics.final)}으로 계산됐어요.</p></div><div class="insight"><strong>낙폭이 가장 작았던 방식은 ${esc(safest.label)}.</strong><p>최대낙폭 ${pct(safest.metrics.mdd)}. 수익률과 함께 투자 중 감수할 손실도 비교해 보세요.</p></div><div class="insight"><strong>선택 전략의 총비용 ${money(m.tradeCost+m.fxCost)}</strong><p>거래 ${m.trades}건 · 거래비용 ${money(m.tradeCost)}, 환전비용 ${money(m.fxCost)}을 반영했어요.</p></div>`;
 renderTrades();
}
function renderTrades(){const r=selectedDetail();if(!r)return;const n=10,pages=Math.max(1,Math.ceil(r.trades.length/n));state.tradePage=Math.min(state.tradePage,pages-1);$('#trade-count').textContent=`${r.name} · ${r.label} · ${num(r.trades.length)}건`;$('#trade-table tbody').innerHTML=r.trades.slice(state.tradePage*n,(state.tradePage+1)*n).map(t=>`<tr><td>${t.date.slice(0,16).replace('T',' ')}</td><td title="${esc(t.symbol)}">${esc(t.name)}</td><td><span class="trade-badge ${t.side==='매도'?'sell':''}">${t.side}</span></td><td>${num(t.units,4)}</td><td>${num(t.amountKRW)}</td><td>${num(t.feeKRW+t.fxFeeKRW)}</td></tr>`).join('')||'<tr><td colspan="6">체결 내역이 없습니다.</td></tr>';$('#trade-page').textContent=`${state.tradePage+1} / ${pages}`;$('#prev-trades').disabled=state.tradePage===0;$('#next-trades').disabled=state.tradePage===pages-1}
async function openSearch(p){state.searchPortfolio=p;state.market='';$('#asset-query').value='';$$('[data-market]').forEach(b=>b.classList.toggle('selected',!b.dataset.market));dialog('search-dialog');await searchAssets();$('#asset-query').focus()}
async function searchAssets(){const seq=++state.searchSequence;$('#search-results').innerHTML='<p class="search-empty"><span class="spinner"></span> 종목 확인 중</p>';try{const response=await api('/api/search?'+new URLSearchParams({q:$('#asset-query').value,market:state.market,mode:state.mode}));if(seq!==state.searchSequence)return;$('#search-notice').textContent=response.notice;$('#search-results').innerHTML=response.items.map((a,i)=>{const added=state.portfolios[state.searchPortfolio].assets.some(x=>x.symbol===a.symbol);return `<button class="search-result" data-search-index="${i}" ${added?'disabled':''}><span class="asset-mark ${a.market==='US'?'us':''}">${esc(labelMark(a))}</span><span class="search-result-info"><strong>${esc(a.name)}</strong><small>${esc(a.symbol)} · ${a.market==='KR'?'한국':'미국'} · ${esc(a.type)}${a.source==='direct'?' · 코드 직접 조회':''}</small></span>${icon(added?'check':'plus')}</button>`}).join('')||'<div class="search-empty">검색 결과가 없습니다.<br>실제 데이터 모드에서는 종목 코드로 직접 검색할 수 있어요.</div>';$$('[data-search-index]').forEach(b=>b.onclick=()=>{const p=state.portfolios[state.searchPortfolio];if(p.assets.length>=5){toast('포트폴리오마다 최대 5개 자산을 선택할 수 있어요.');return}const asset=response.items[Number(b.dataset.searchIndex)],sum=p.assets.reduce((n,a)=>n+a.weight,0);p.assets.push({...asset,weight:Math.max(0,100-sum)});$('#search-dialog').close();renderPortfolios();markDirty();toast('자산을 추가했어요. 비중 합계를 100%로 맞춰 주세요.')})}catch(e){if(seq===state.searchSequence)$('#search-results').innerHTML=`<p class="search-empty">${esc(e.message)}</p>`}}
async function openData(){dialog('data-dialog');$('#catalog-status').textContent='목록 상태를 확인하고 있습니다.';try{const r=await api('/api/catalog');renderCatalog(r)}catch(e){$('#catalog-status').textContent=e.message}$('#sources-list').innerHTML=state.response?.data.map(x=>`<div class="source-row"><strong>${esc(x.symbol)} · ${esc(x.status)}</strong><span>${esc(x.source)}<br>${esc(x.available.start)} ~ ${esc(x.available.end)} · 버전 ${esc(x.version)}${x.stale?' · 저장된 이전 데이터':''}</span></div>`).join('')||'<p class="muted">아직 계산에 사용한 데이터가 없습니다.</p>'}
function renderCatalog(r){const sync=r.sync;$('#catalog-status').innerHTML=`<strong>${sync?'최근 동기화: '+esc(sync.updated.slice(0,16).replace('T',' ')):'전체 목록 동기화 전'}</strong><div>${r.counts.map(x=>`${x.market} ${num(x.count)}개 (${esc(x.source)})`).join(' · ')}</div><p>${esc(r.notice)}</p>${sync?.errors?.map(x=>`<p class="warn">${esc(x)}</p>`).join('')||''}${sync?'<p class="warn">수집 범위의 완전성 검증 전입니다. 위 목록만으로 전체 지원을 보장하지 않습니다.</p>':''}`}
async function syncCatalog(){const b=$('#sync-catalog');b.disabled=true;b.textContent='동기화 중';try{const result=await api('/api/catalog/sync',{});renderCatalog(await api('/api/catalog'));toast(result.errors.length?'동기화 상태와 미수집 범위를 확인해 주세요.':`${num(result.loaded)}개 종목 정보를 동기화했어요.`)}catch(e){$('#catalog-status').textContent=e.message}finally{b.disabled=false;b.textContent='목록 동기화'}}
async function importCSV(event){const file=event.target.files[0];if(!file)return;if(!$('#confirm-adjusted').checked){toast('조정 가격과 기존 데이터 교체 여부를 먼저 확인해 주세요.');event.target.value='';return}const msg=$('#import-status');msg.className='status-box';msg.textContent='CSV를 검증하고 저장하는 중입니다.';try{if(file.size>8_000_000)throw new Error('CSV는 8MB 이하로 선택해 주세요.');const r=await api('/api/import',{text:await file.text(),confirmAdjusted:true});msg.textContent=`${num(r.rows)}행 · ${r.symbols.join(', ')} 저장 완료. 실제 데이터 모드에서 해당 코드를 검색해 주세요.`;markDirty()}catch(e){msg.textContent=e.message}finally{event.target.value=''}}
function stored(){try{const a=JSON.parse(localStorage.getItem('folio-lab-configs')||'[]');return Array.isArray(a)?a.filter(x=>x.config?.mode==='live'&&x.config.portfolios?.every(p=>p.assets?.every(a=>typeof a.symbol==='string'&&!a.symbol.trim().toUpperCase().startsWith('DEMO-')))):[]}catch{return []}}
function openSaved(){$('#save-name').value='';renderSaved();dialog('saved-dialog')}
function renderSaved(){const list=stored();$('#saved-list').innerHTML=list.length?list.map((x,i)=>`<div class="saved-item"><div><strong>${esc(x.title)}</strong><small>${esc(x.created)} · 실제 데이터 · ${esc(x.config.start)}~${esc(x.config.end)}</small></div><div class="saved-actions"><button class="button button-white small" data-load="${i}">불러오기</button><button class="icon-button" data-delete="${i}" aria-label="${esc(x.title)} 삭제">${icon('trash')}</button></div></div>`).join(''):'<p class="search-empty">자주 비교하는 구성을 여기에 저장해 보세요.</p>';$$('[data-load]').forEach(b=>b.onclick=()=>{const c=list[Number(b.dataset.load)].config;state.mode=c.mode;state.portfolios=structuredClone(c.portfolios);state.compare=c.portfolios.length>1;if(!state.compare)state.portfolios.push(defaults(c.mode)[1]);$('#compare-toggle').checked=state.compare;for(const k of fields)if(c[k]!=null)$('#'+k).value=c[k];state.response=null;state.hidden.clear();renderPortfolios();renderMode();clearResults();$('#data-error').hidden=true;$('#dirty-badge').hidden=true;$('#saved-dialog').close();toast('저장한 구성을 불러왔어요. 백테스트를 실행해 주세요.')});$$('[data-delete]').forEach(b=>b.onclick=()=>{const next=stored();next.splice(Number(b.dataset.delete),1);localStorage.setItem('folio-lab-configs',JSON.stringify(next));renderSaved();toast('저장한 구성을 삭제했어요.')})}
function saveCurrent(){const err=validate();if(err){toast(err);return}const title=$('#save-name').value.trim()||'나의 포트폴리오';const list=stored();list.unshift({title,created:new Date().toLocaleDateString('ko-KR'),config:config()});try{localStorage.setItem('folio-lab-configs',JSON.stringify(list.slice(0,30)));renderSaved();$('#save-name').value='';toast('현재 구성을 이 브라우저에 저장했어요.')}catch{toast('브라우저 저장 공간에 접근할 수 없어요.')}}
function csvCell(value){let s=String(value??'');if(/^[=+@\-]/.test(s)&&!/^[-+]?\d/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
function downloadCSV(name,rows){const data='\ufeff'+rows.map(row=>row.map(csvCell).join(',')).join('\r\n');const url=URL.createObjectURL(new Blob([data],{type:'text/csv;charset=utf-8;'}));const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function exportResults(){if(!state.response)return;const meta=state.response;downloadCSV(`folio-${meta.mode}-results.csv`,[['데이터 모드','실제 조회 / 사용자 CSV'],['계산 모형',meta.model],['시작일',meta.config.start,'종료일',meta.config.end],['원화 예산',meta.config.capital],['포트폴리오','전략','최종 자산(원)','총수익률(%)','MDD(%)','연환산 변동성(%)','거래비용(원)','환전비용(원)'],...meta.results.map(r=>[r.name,r.label,r.metrics.final,r.metrics.return*100,r.metrics.mdd*100,r.metrics.volatility*100,r.metrics.tradeCost,r.metrics.fxCost])]);toast('성과 비교표를 CSV로 내보냈어요.')}
function exportTrades(){const r=selectedDetail();if(!r)return;downloadCSV(`folio-${state.response.mode}-trades-${r.id}.csv`,[['모드',state.response.mode,'모형',state.response.model],['UTC 체결시각','종목코드','종목명','유형','가상단위','현지 조정가격','통화','원화 거래금액','거래비용(원)','환전비용(원)','원/달러 환율','원화 잔액','달러 잔액'],...r.trades.map(t=>[t.date,t.symbol,t.name,t.side,t.units,t.price,t.currency,t.amountKRW,t.feeKRW,t.fxFeeKRW,t.fx,t.cashKRW,t.cashUSD])])}
function wire(){
 const template=$('a[download="folio-price-template.csv"]');
 if(window.FOLIO_STANDALONE)template.onclick=e=>{e.preventDefault();downloadCSV('folio-price-template.csv',[['date','symbol','name','market','currency','adjusted_close']])};
 $('#run').onclick=runBacktest;
 fields.forEach(k=>$('#'+k).addEventListener('input',markDirty));
 $('#compare-toggle').onchange=e=>{state.compare=e.target.checked;markDirty();renderPortfolios()};
 $('#advanced-toggle').onclick=()=>{const open=$('#advanced').hidden;$('#advanced').hidden=!open;$('#advanced-toggle').setAttribute('aria-expanded',String(open))};
 $('#chart-portfolio').onchange=e=>{state.chartPortfolio=e.target.value;renderChart()};
 $$('[data-chart]').forEach(b=>b.onclick=()=>{state.chartType=b.dataset.chart;$$('[data-chart]').forEach(x=>x.classList.toggle('selected',x===b));renderChart()});
 $$('[data-range]').forEach(b=>b.onclick=()=>{state.range=b.dataset.range;$$('[data-range]').forEach(x=>x.classList.toggle('selected',x===b));renderChart()});
 $('#detail-strategy').onchange=e=>{state.detail=e.target.value;state.tradePage=0;renderDetail()};
 $('#prev-trades').onclick=()=>{state.tradePage--;renderTrades()};$('#next-trades').onclick=()=>{state.tradePage++;renderTrades()};
 $('#export').onclick=exportResults;$('#export-trades').onclick=exportTrades;
 ['help-top','guide-side','metrics-help'].forEach(id=>$('#'+id).onclick=()=>dialog('guide-dialog'));
 ['data-side','source-footer'].forEach(id=>$('#'+id).onclick=openData);
 ['save-top','saved-side'].forEach(id=>$('#'+id).onclick=openSaved);
 $('#save-current').onclick=saveCurrent;$('#sync-catalog').onclick=syncCatalog;
 $('#upload-csv').onclick=()=>{if(!$('#confirm-adjusted').checked){toast('먼저 CSV의 조정 가격·교체 여부를 확인해 주세요.');$('#confirm-adjusted').focus();return}$('#csv-file').click()};$('#csv-file').onchange=importCSV;
 $$('.close-dialog').forEach(b=>b.onclick=()=>b.closest('dialog').close());
 $$('dialog').forEach(d=>d.addEventListener('click',e=>{const r=d.getBoundingClientRect();if(e.target===d&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))d.close()}));
 let timer;$('#asset-query').oninput=()=>{clearTimeout(timer);timer=setTimeout(searchAssets,220)};
 $$('[data-market]').forEach(b=>b.onclick=()=>{state.market=b.dataset.market;$$('[data-market]').forEach(x=>x.classList.toggle('selected',x===b));searchAssets()});
 $('#mobile-menu').onclick=()=>$('#sidebar').classList.toggle('open');
 $$('[data-nav]').forEach(a=>a.onclick=()=>{$$('[data-nav]').forEach(x=>x.classList.toggle('active',x===a));$('#sidebar').classList.remove('open')});
 let resizeTimer;window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(renderChart,100)});
}
async function init(){hydrate();renderPortfolios();wire();renderMode();clearResults();if(window.FOLIO_STANDALONE){$('.local-badge').textContent='OFFLINE MVP';$('.top-description').textContent='브라우저에서 바로 실행하는 투자 실험실'}try{const health=await api('/api/health');state.token=health.token}catch(e){$('#input-error').hidden=false;$('#input-error').textContent='실행 오류: '+e.message}}
init();
