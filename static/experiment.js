'use strict';
(async()=>{
 const A=window.FolioAccount,$=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const modes={price:'가격·기술적 지표',news:'+ 뉴스',fundamentals:'+ 재무·공시',all:'+ 뉴스·재무'},lengths={short:'짧음',medium:'중간',long:'김'};
 const status={pending:'대기',running:'진행 중',completed:'완료',insufficient:'자료 부족',failed:'실패',interrupted:'응답 확인 불가'};
 const pct=x=>x==null?'—':(x*100).toFixed(2)+'%',usd=x=>x==null?'미산정':'$'+x.toFixed(4),money=x=>Math.round(x).toLocaleString('ko-KR')+'원';
 let result=null,estimateKey=null,selected=new Set(),activeId=null,busy=false,collecting=false,collected=null;
 $('#condition-grid').innerHTML=Object.entries(modes).map(([data,label])=>`<tr><th>${label}</th>${Object.keys(lengths).map(length=>`<td><input type="checkbox" name="cell" value="${data}:${length}" aria-label="${label} · ${lengths[length]}" ${data==='price'?'checked':''}></td>`).join('')}</tr>`).join('');
 await A.ready;A.header();
 if(!A.user()){$('#experiment-gate').hidden=false;$('#experiment-gate').innerHTML='<h2>로그인 후 실험을 시작하세요.</h2><a class="button primary" href="/login">구글 로그인</a>';return;}
 const who=A.user().id,storageKey='finvestige-experiment-job-'+who,collectionKey='finvestige-evidence-job-'+who;
 async function guard(){await A.refresh();if(A.user()?.id!==who){location.reload();throw Error('계정이 변경되었습니다.');}}
 function note(text){$('#run-panel').hidden=false;$('#experiment-status').textContent=text;}
 function invalidate(){estimateKey=null;$('#experiment-submit').disabled=true;$('#estimate-result').textContent='조건을 정하고 호출량을 먼저 확인하세요.';}
 function config(){
  const form=$('#experiment-form');if(!form.reportValidity())throw Error('입력 조건을 확인하세요.');
  const r=Object.fromEntries(new FormData(form));let documents;
  try{documents=JSON.parse($('#evidence-json').value||'[]');}catch{throw Error('근거 자료 JSON 형식이 올바르지 않습니다.');}
  return {kind:'experiment',symbols:r.symbols.split(',').filter(Boolean),capital:Number(r.capital),start:r.start,end:r.end,
   cadence:r.cadence,repeats:Number(r.repeats),cells:$$('[name="cell"]:checked').map(x=>{const [data,length]=x.value.split(':');return {data,length};}),
   rates:{input:r.rateInput,cached:r.rateCached,output:r.rateOutput},documents};
 }
 $('#experiment-form').hidden=false;
 $('#experiment-form').addEventListener('input',invalidate);
 $('#select-all').onclick=()=>{$$('[name="cell"]').forEach(x=>x.checked=true);invalidate();};
 $('#select-price').onclick=()=>{$$('[name="cell"]').forEach(x=>x.checked=x.value.startsWith('price:'));invalidate();};
 $('#evidence-file').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;if(file.size>3000000)throw Error('JSON 파일은 3MB 이하로 선택하세요.');const text=await file.text();JSON.parse(text);$('#evidence-json').value=text;invalidate();}catch(error){note(error.message);}};
 $('#estimate').onclick=async()=>{try{await guard();const raw=config();$('#estimate').disabled=true;const estimate=await A.request('/api/experiment/estimate',raw);if(JSON.stringify(config())!==JSON.stringify(raw))throw Error('입력 조건이 바뀌었습니다. 다시 확인하세요.');estimateKey=JSON.stringify(raw);$('#estimate-result').textContent=`${estimate.combinations}개 조합 × ${estimate.decisions}개 판단일 × ${estimate.repeats}회 반복 = 최대 ${estimate.maxCalls}회 AI 호출. 자료 토큰 예산 합계 ${estimate.evidenceTokenBudget.toLocaleString()} · 출력 상한 합계 ${estimate.maxOutputTokens.toLocaleString()}. 모델 ${estimate.model}. ${estimate.note}`;$('#experiment-submit').disabled=busy||collecting;}catch(e){note(e.message);}finally{$('#estimate').disabled=false;}};
 function setBusy(value){busy=value;$('#experiment-submit').disabled=value||collecting||!estimateKey;$('#collect-evidence').disabled=value||collecting;$('#resume-run').disabled=value;$('#stop-run').hidden=!value;$('#stop-run').disabled=!activeId;}
 function exportJSON(){if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='finvestige-'+result.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}

 function evidenceDownload(){
  if(!collected)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(collected.documents,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download='finvestige-evidence.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 $('#export-evidence').onclick=evidenceDownload;
 function collectionContext(raw){return JSON.stringify({symbols:[...raw.symbols].sort(),start:raw.start,end:raw.end});}
 function collectionReport(data){
  collected=data;$('#export-evidence').hidden=false;
  $('#collection-result').innerHTML=`<p>${esc(data.note)}</p><p>조회 범위 ${esc(data.requestedFrom)} ~ ${esc(data.requestedTo)}</p><div class="table-scroll"><table class="four-table"><thead><tr><th>종목</th><th>자료</th><th>수집 건수</th><th>자료 없는 판단일</th></tr></thead><tbody>${data.coverage.map(c=>`<tr><th>${esc(c.symbol)}</th><td>${c.type==='news'?'뉴스':'재무·공시'}</td><td>${c.count}</td><td>${c.missingDates.length?`<details><summary>${c.missingDates.length}개</summary>${c.missingDates.map(esc).join(', ')}</details>`:'없음'}</td></tr>`).join('')}</tbody></table></div><p class="field-note">판단일별 이전 180일 안에 수집 자료가 있는지만 확인합니다. 수동 입력 자료는 이 표에 포함하지 않으며 전체 기사·공시의 완전성을 뜻하지 않습니다.</p><ul>${data.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>`;
 }
 async function collectPoll(jobId,context){
  for(;;){
   await guard();const job=await A.request('/api/jobs/'+encodeURIComponent(jobId));
   $('#collection-status').textContent=job.message||'자료를 수집하고 있습니다.';
   if(job.status==='error'){try{sessionStorage.removeItem(collectionKey);}catch{}throw Error(job.error);}
   if(job.status==='done'){
    try{sessionStorage.removeItem(collectionKey);}catch{}const data=job.result;collectionReport(data);
    const current=config();
    if(collectionContext(current)!==context){$('#collection-status').textContent='수집 완료. 선택 종목·기간이 달라 자동으로 합치지 않았습니다. 자료를 다운로드할 수 있습니다.';return;}
    if(!Array.isArray(current.documents))throw Error('기존 자료가 JSON 배열이 아닙니다. 수집 결과를 다운로드하여 확인하세요.');
    const merged=[],seen=new Set();
    for(const doc of [...current.documents,...data.documents]){
     const stamp=Date.parse(doc.publishedAt);
     const id=JSON.stringify([doc.symbol,doc.type,Number.isFinite(stamp)?stamp:doc.publishedAt,doc.url,doc.text]);
     if(!seen.has(id)){seen.add(id);merged.push(doc);}
    }
    const size=new TextEncoder().encode(merged.map(d=>d.text||'').join('')).length;
    if(merged.length>1000||size>2000000)throw Error('합친 자료가 1,000건·본문 2MB를 초과해 기존 입력을 유지했습니다. 수집 자료를 다운로드하여 나누어 사용하세요.');
    $('#evidence-json').value=JSON.stringify(merged,null,2);invalidate();
    $('#collection-status').textContent=data.documents.length?`수집 ${data.documents.length}건을 기존 자료와 합쳤습니다. 총 ${merged.length}건. 부족한 판단일과 안내를 확인하세요.`:'해당 기간의 자료를 확보하지 못했습니다. 제공처 설정과 아래 안내를 확인하세요.';
    return;
   }
   await new Promise(resolve=>setTimeout(resolve,1800));
  }
 }
 async function collectionTask(pending){
  collecting=true;$('#collect-evidence').disabled=true;$('#experiment-submit').disabled=true;$('#resume-run').disabled=true;
  try{
   await guard();
   if(!pending){
    const raw=config(),types=[];
    if($('#collect-news').checked)types.push('news');if($('#collect-fundamentals').checked)types.push('fundamentals');
    if(!types.length)throw Error('뉴스 또는 재무·공시를 선택하세요.');
    const response=await A.request('/api/recommend',{...raw,documents:[],kind:'evidence',types});
    pending={job:response.job,context:collectionContext(raw)};
    try{sessionStorage.setItem(collectionKey,JSON.stringify(pending));}catch{}
   }
   await collectPoll(pending.job,pending.context);
  }catch(e){$('#collection-status').textContent=e.message;}
  finally{collecting=false;setBusy(busy);}
 }
 $('#collect-evidence').onclick=()=>collectionTask();
 $('#export-run').onclick=exportJSON;
 $('#stop-run').onclick=async()=>{if(!activeId)return;try{await guard();const r=await A.request('/api/experiment/stop',{id:activeId});note(r.message);$('#stop-run').disabled=true;}catch(e){note(e.message);}};
 function groupId(c){return c.data+':'+c.length;}
 function metricValue(group,key){return key==='costUSD'||key==='seconds'?group[key]:group.stats[key]?.mean;}
 function format(value,key){return value==null?'—':key==='costUSD'?usd(value):key==='seconds'?value.toFixed(1)+'초':key==='sharpe'?value.toFixed(3):pct(value);}
 function render(data){
  if(data.kind!=='experiment')throw Error('AI 실험 결과가 아닙니다.');
  result=data;activeId=data.id;$('#run-panel').hidden=false;$('#experiment-results').hidden=false;$('#export-run').hidden=false;
  $('#resume-run').hidden=!data.cells.some(c=>c.status==='pending'||c.status==='running');
  const key=$('#heat-metric')?.value||'return';
  if(!selected.size){data.summary.slice(0,2).forEach(c=>selected.add(groupId(c)));}
  $('#experiment-results').innerHTML=`<div class="page-heading"><div><h2>데이터 × 입력 길이 비교</h2><p>${esc(data.config.start)} ~ ${esc(data.config.end)} · ${esc(data.model)} · ${data.config.cadence==='weekly'?'주':'월'} 1회 · ${data.config.repeats}회 반복</p><p>완료 ${data.cells.filter(c=>c.status==='completed').length}/${data.cells.length}개 · AI 요청 시도 ${data.callAttempts}회 · 입력 ${data.usage.inputTokens.toLocaleString()} / 출력 ${data.usage.outputTokens.toLocaleString()}토큰 · API 비용 ${usd(data.costUSD)}</p><p class="field-note">비용은 입력한 단가로 계산합니다. 실패·응답 미수신 요청의 사용량은 누락될 수 있습니다. 거래 비용과 별도입니다.</p></div></div>
  <section class="panel"><div class="experiment-metric"><label for="heat-metric">히트맵 지표</label><select id="heat-metric"><option value="return">누적수익률 평균</option><option value="mdd">MDD 평균</option><option value="sharpe">샤프 평균</option><option value="costUSD">완료 반복 API 비용 합계</option><option value="seconds">AI 처리 시간 평균</option></select></div><p>셀을 눌러 차트·상세 비교 대상을 선택하세요. 최대 3개 조합. 평균에는 완료된 반복만 포함합니다.</p><div id="heatmap" class="table-scroll"></div></section>
  <section class="panel"><h3>누적수익률 비교</h3><div id="comparison-chart" class="table-scroll"></div></section>
  <section class="panel"><h3>반복별 성과·실행 상태</h3><div class="table-scroll"><table class="four-table"><thead><tr><th>조건 / 반복</th><th>상태</th><th>수익률</th><th>MDD</th><th>샤프</th><th>매매·환전 비용</th><th>자료 토큰 범위</th><th>API 비용</th></tr></thead><tbody>${data.cells.map(c=>{const m=c.result?.metrics,t=c.decisions.map(d=>d.evidenceTokens);return `<tr><th>${esc(modes[c.data])} · ${lengths[c.length]} / ${c.repeat}</th><td>${status[c.status]||esc(c.status)}</td><td>${pct(m?.return)}</td><td>${pct(m?.mdd)}</td><td>${m?.sharpe==null?'—':m.sharpe.toFixed(3)}</td><td>${m?money(m.cost):'—'}</td><td>${t.length?Math.min(...t)+'–'+Math.max(...t):'—'}</td><td>${usd(c.costUSD)}</td></tr>`;}).join('')}</tbody></table></div></section><div id="comparison-detail"></div>`;
  $('#heat-metric').value=key;$('#heat-metric').onchange=renderHeat;
  renderHeat();renderComparison();
 }
 function renderHeat(){
  const key=$('#heat-metric').value;
  const values=result.summary.map(g=>metricValue(g,key)).filter(v=>Number.isFinite(v)),min=Math.min(...values),max=Math.max(...values);
  $('#heatmap').innerHTML=`<table class="four-table experiment-grid"><thead><tr><th>데이터</th>${Object.values(lengths).map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${Object.entries(modes).map(([mode,label])=>`<tr><th>${label}</th>${Object.keys(lengths).map(length=>{
   const g=result.summary.find(x=>x.data===mode&&x.length===length);if(!g)return '<td>미선택</td>';
   const value=metricValue(g,key),sd=g.stats[key]?.sd,id=groupId(g),kind=value==null?'heat-empty':(key==='return'||key==='sharpe')?(value>=0?'heat-good':'heat-bad'):'';
   const relative=value==null?0:max===min?.5:(value-min)/(max-min),quality=(key==='costUSD'||key==='seconds')?1-relative:relative;
   const background=value==null?'#f2f3f5':`hsl(215 70% ${97-17*quality}%)`;
   return `<td><button type="button" style="background:${background}" class="heat-cell ${kind} ${selected.has(id)?'selected':''}" data-cell="${id}" aria-pressed="${selected.has(id)}"><strong>${format(value,key)}</strong><small>완료 ${g.completed}/${g.total}${sd!=null?' · 표준편차 '+format(sd,key):''}</small><small>${g.failed?'실패 '+g.failed+' · ':''}${g.insufficient?'자료 부족 '+g.insufficient:''}</small></button></td>`;
  }).join('')}</tr>`).join('')}</tbody></table>`;
  $$('[data-cell]').forEach(b=>b.onclick=()=>{if(selected.has(b.dataset.cell))selected.delete(b.dataset.cell);else if(selected.size<3)selected.add(b.dataset.cell);else {note('최대 3개 조합을 선택하세요. 선택한 셀을 다시 누르면 해제됩니다.');return;}renderHeat();renderComparison();});
 }
 function renderComparison(){
  const cells=result.cells.filter(c=>selected.has(groupId(c))),rows=cells.filter(c=>c.result).map(c=>({label:modes[c.data]+' · '+lengths[c.length]+' / '+c.repeat,...c.result}));
  rows.push(...result.baselines);
  const colors=['#3158d5','#9757be','#209c8e','#cc813c','#c25473','#6674aa','#65922e','#3976a0','#8c6454','#36465f','#8c8c8c','#181818'];
  let lo=0,hi=0;for(const r of rows)for(const p of r.points){lo=Math.min(lo,p.nav-1);hi=Math.max(hi,p.nav-1);}const span=hi-lo||.01;
  $('#comparison-chart').innerHTML=`<p>상단 ${pct(hi)} / 하단 ${pct(lo)} · 각 반복 경로를 개별 표시합니다.</p><svg class="experiment-chart" viewBox="0 0 900 280" role="img" aria-label="선택한 AI 조합과 기준 전략의 누적수익률"><path d="M45 20V245H865" fill="none" stroke="#cbd5eb"/>${rows.map((r,i)=>`<polyline fill="none" stroke="${colors[i%colors.length]}" stroke-width="2" ${r.id?'stroke-dasharray="5 4"':''} points="${r.points.map((p,j)=>(45+810*j/(r.points.length-1)).toFixed(1)+','+(240-210*(p.nav-1-lo)/span).toFixed(1)).join(' ')}"/>`).join('')}<text x="45" y="270" font-size="12">${esc(result.config.start)}</text><text x="770" y="270" font-size="12">${esc(result.config.end)}</text></svg><div class="experiment-legend">${rows.map((r,i)=>`<span style="color:${colors[i%colors.length]}">● ${esc(r.label)} (${pct(r.metrics.return)})</span>`).join('')}</div><p class="field-note">점선은 기준 전략입니다. 매수 후 보유·동일 비중 조정과 비교하며, SMA 기준선은 별도로 매 종가 판단합니다.</p>`;
  $('#comparison-detail').innerHTML=cells.map(c=>`<article class="panel experiment-detail"><h3>${esc(modes[c.data])} · ${lengths[c.length]} · 반복 ${c.repeat}</h3><p>${status[c.status]}${c.message?' · '+esc(c.message):''}</p>${c.missing?`<details open><summary>자료 부족 시점 ${c.missing.length}개</summary><ul>${c.missing.map(x=>`<li>${esc(x.date)} · ${esc(x.message)}</li>`).join('')}</ul></details>`:''}
  ${c.decisions.map((d,index)=>`<details><summary>${esc(d.date)} · ${d.evidenceTokens}/${d.tokenBudget} 자료 토큰 · ${d.answer?'판단 완료':esc(d.status)}</summary>${d.answer?`<p>${Object.entries(d.answer.allocation).map(([s,w])=>esc(s==='__CASH__'?'현금':s)+' '+w+'%').join(' · ')}</p><p>${esc(d.answer.rationale)}</p><p>근거 ID: ${d.answer.evidenceIds.map(esc).join(', ')}</p>`:`<p>${esc(d.error||'응답 수신 여부를 확인할 수 없습니다.')}</p>`}<p>입력 해시: <code>${esc(d.evidenceHash)}</code></p><details data-evidence="${c.id}:${index}"><summary>실제 전달 자료·출처</summary><div class="evidence-content"></div></details><p>제공처 입력 ${d.usage?.inputTokens??'—'} / 출력 ${d.usage?.outputTokens??'—'} · ${(d.seconds||0).toFixed(1)}초</p></details>`).join('')}
  ${c.result?`<details><summary>거래 내역 ${c.result.trades.length}건</summary><div class="table-scroll"><table class="four-table"><thead><tr><th>판단 시각</th><th>체결 시각</th><th>종목</th><th>매매</th><th>금액</th></tr></thead><tbody>${c.result.trades.map(t=>`<tr><td>${esc(t.signalAt)}</td><td>${esc(t.date)}</td><td>${esc(t.symbol)}</td><td>${esc(t.side)}</td><td>${money(t.amountKRW)}</td></tr>`).join('')}</tbody></table></div></details><details><summary>비중 조정·생략 기록</summary><pre>${esc(JSON.stringify(c.result.signals,null,2))}</pre></details>`:''}</article>`).join('');
  $$('[data-evidence]').forEach(detail=>detail.addEventListener('toggle',()=>{
   if(!detail.open||detail.dataset.loaded)return;
   const [id,index]=detail.dataset.evidence.split(':'),d=result.cells.find(c=>c.id===id).decisions[Number(index)];
   detail.querySelector('.evidence-content').innerHTML=`<ul>${d.evidence.evidence.filter(e=>e.url).map(e=>`<li><a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.id)} · ${esc(e.publishedAt)}</a></li>`).join('')}</ul><pre>${esc(JSON.stringify(d.evidence,null,2))}</pre>`;
   detail.dataset.loaded='true';
  }));
 }
 async function poll(jobId){
  for(;;){
   await guard();const job=await A.request('/api/jobs/'+encodeURIComponent(jobId));activeId=job.experimentId||activeId;$('#stop-run').disabled=!activeId;
   note(job.message||'실험을 실행하고 있습니다.');
   if(job.status==='done'){
    try{sessionStorage.removeItem(storageKey);}catch{}
    render(job.result);history.replaceState(null,'','/experiment-lab?saved='+encodeURIComponent(job.result.id));
    note(job.result.status==='completed'?'선택한 실험을 완료하고 저장했습니다.':'실험을 저장했습니다. 자료 부족·실패·미실행 상태를 확인하세요.');return;
   }
   if(job.status==='error'){
    try{sessionStorage.removeItem(storageKey);}catch{}
    if(activeId){try{render(await A.request('/api/research/saved/'+encodeURIComponent(activeId)));}catch{}}
    throw Error(job.error);
   }
   await new Promise(resolve=>setTimeout(resolve,1800));
  }
 }
 async function start(raw){
  setBusy(true);note('실험 데이터를 준비합니다.');
  try{await guard();const job=await A.request('/api/recommend',raw);try{sessionStorage.setItem(storageKey,job.job);}catch{}await poll(job.job);}
  catch(e){note(e.message);}finally{setBusy(false);}
 }
 $('#experiment-form').onsubmit=async e=>{e.preventDefault();try{const raw=config();if(JSON.stringify(raw)!==estimateKey){invalidate();throw Error('조건이 변경되었습니다. 호출량을 다시 확인하세요.');}activeId=null;selected.clear();await start(raw);}catch(error){note(error.message);}};
 $('#resume-run').onclick=async()=>{if(result)await start({kind:'experiment',resumeId:result.id});};
 try{
  let collectingJob;try{collectingJob=JSON.parse(sessionStorage.getItem(collectionKey)||'null');}catch{}
  if(collectingJob)await collectionTask(collectingJob);
  const saved=new URLSearchParams(location.search).get('saved');
  if(saved){render(await A.request('/api/research/saved/'+encodeURIComponent(saved)));note('저장된 실험입니다. 재열람에는 AI를 호출하지 않습니다.');}
  let pending;try{pending=sessionStorage.getItem(storageKey);}catch{}
  if(pending){setBusy(true);await poll(pending);}
 }catch(e){note(e.message);}finally{setBusy(false);}
})();
