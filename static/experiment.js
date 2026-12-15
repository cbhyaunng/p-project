'use strict';
(async()=>{
 const A=window.FolioAccount,$=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const modes={price:'주가',news:'주가 + 뉴스',fundamentals:'주가 + 재무',all:'주가 + 뉴스 + 재무'},lengths={short:'짧음',medium:'중간',long:'김'};
 const compareLabels={model:'모델 비교',data:'정보 기여도 비교',length:'입력 길이 비교',advanced:'고급 실험'};
 const status={pending:'대기',running:'진행 중',completed:'완료',insufficient:'자료 부족',failed:'실패',interrupted:'응답 확인 불가'};
 const pct=x=>x==null?'—':(x*100).toFixed(2)+'%',pctHtml=x=>x==null?'—':`<span class="${x>0?'num-up':x<0?'num-down':'num'}">${x>0?'+':''}${(x*100).toFixed(2)}%</span>`,money=x=>x==null?'—':Math.round(x).toLocaleString('ko-KR')+'원';
 let result=null,selected=new Set(),activeId=null,busy=false,selectedDateIdx=0,diffOnlyDates=false,nameMap={},evidenceMap={};

 function shortName(name){
  return String(name||'').replace(/\s*-\s*(?:Class\s+[A-Z]\s+)?Common\s+Stock\b/gi,'').replace(/,\s*Series\s+\d+\b/gi,'').replace(/\s*\(Common Stock\)/gi,'').trim();
 }
 function hasBatchim(word){
  const s=String(word||'').trim();if(!s)return false;
  const ch=s.charCodeAt(s.length-1);
  if(ch>=0xAC00&&ch<=0xD7A3)return (ch-0xAC00)%28!==0;
  return 'lmnr013678'.includes(s[s.length-1].toLowerCase());
 }
 function fixParticle(word,p){
  const b=hasBatchim(word);
  if(p==='은'||p==='는')return b?'은':'는';
  if(p==='이'||p==='가')return b?'이':'가';
  if(p==='을'||p==='를')return b?'을':'를';
  if(p==='과'||p==='와')return b?'과':'와';
  return p;
 }
 function buildMaps(data){
  const nm={},em={};
  const put=(sym,raw)=>{const cl=shortName(raw);if(sym&&cl&&cl!==sym)nm[sym]=cl;};
  const checks=Array.isArray(data?.data)?data.data:(data?.data?.checks||[]);
  for(const c of checks)put(c?.symbol,c?.name);
  for(const c of (data?.cells||[])){
   for(const d of (c.decisions||[])){
    for(const ev of (d.evidence?.evidence||[])){
     if(ev?.id&&!em[ev.id])em[ev.id]=ev;
    }
   }
  }
  return {nm,em};
 }
 function labelFor(sym){
  if(!sym)return '';
  if(sym==='__CASH__'||sym==='cash')return '현금';
  return shortName(nameMap[sym]||sym);
 }
 function cleanRationale(text){
  let s=String(text||'').trim();if(!s)return '';
  // Remove internal citation bracket tags like [price:AAPL], [0f33d1665c5a4734:0]
  s=s.replace(/\s*\[[A-Za-z0-9_.:,\-\/\s+]+\]/g,'');
  const entries=Object.entries(nameMap).filter(([sym,nm])=>sym&&nm&&sym!==nm&&sym.length>=2).sort((a,b)=>b[0].length-a[0].length);
  for(const [sym,nm] of entries){
   const eSym=sym.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
   const eNm=nm.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
   s=s.replace(new RegExp(`${eNm}\\s*\\(${eSym}\\)`,'g'),nm);
   s=s.replace(new RegExp(`(?<![A-Za-z0-9])${eSym}(?![A-Za-z0-9.])([은는이가을를과와])?`,'g'),(_,p)=>nm+(p?fixParticle(nm,p):''));
  }
  return s.replace(/\s+([.,;:])/g,'$1').replace(/\s{2,}/g,' ').trim();
 }
 function renderBullets(text){
  const cleaned=cleanRationale(text);
  if(!cleaned)return '<p class="field-note">기록 없음</p>';
  const parts=cleaned.split(/(?<=[.!?])\s+(?=[가-힣A-Za-z0-9"'(\[])/).map(x=>x.trim()).filter(Boolean);
  if(parts.length<=1)return `<p class="exp-prose-p">${esc(cleaned)}</p>`;
  return `<ul class="exp-bullet-list">${parts.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`;
 }
 function classifyEvidence(id,ev){
  if(String(id).startsWith('price:')||ev?.type==='price'){
   const sym=ev?.symbol||String(id).slice(6);
   return {kind:'price',label:`${labelFor(sym)} 주가`};
  }
  const sym=ev?.symbol||'';
  const prefix=sym?`${labelFor(sym)} `:'';
  const rawText=String(ev?.text||'');
  const isFund=ev?.type==='fundamentals'||ev?.type==='filing'||/"source"\s*:\s*"(?:DART|SEC)"|10-K|10-Q|분기보고서|사업보고서|반기보고서/.test(rawText);
  if(isFund)return {kind:'fund',label:`${prefix}재무·공시`};
  if(ev?.type==='news'||ev?.url)return {kind:'news',label:`${prefix}뉴스`};
  return {kind:'other',label:prefix?`${prefix}참고 자료`:'참고 자료'};
 }
 function renderCiteBadges(ids){
  if(!ids||!ids.length)return '<span class="muted-inline">참고 자료 기록 없음</span>';
  const counts=new Map();
  for(const id of ids){
   const info=classifyEvidence(id,evidenceMap[id]);
   const key=info.kind+'|'+info.label;
   const prev=counts.get(key)||{...info,count:0};
   prev.count+=1;
   counts.set(key,prev);
  }
  return [...counts.values()].map(x=>`<span class="exp-cite-badge ${x.kind}">${esc(x.label)}${x.count>1&&x.kind!=='price'?' '+x.count+'건':''}</span>`).join('');
 }
 function fmtTime(iso){
  if(!iso)return '—';
  const s=String(iso);
  if(s.length<=10)return s;
  const d=new Date(s);
  if(Number.isNaN(d.getTime()))return s;
  return d.toLocaleString('ko-KR',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
 }
 function renderAllocPills(alloc){
  return Object.entries(alloc||{}).map(([s,w])=>`<span class="exp-weight-pill ${s==='__CASH__'?'cash':''}">${esc(labelFor(s))} <strong>${w}%</strong></span>`).join('');
 }

 $('#condition-grid').innerHTML=Object.entries(modes).map(([data,label])=>`<tr><th>${label}</th>${Object.keys(lengths).map(length=>`<td><input type="checkbox" name="cell" value="${data}:${length}" aria-label="${label} · ${lengths[length]}" ${data==='price'?'checked':''}></td>`).join('')}</tr>`).join('');

 await A.ready;A.header();
 if(!A.user()){$('#experiment-gate').hidden=false;$('#experiment-gate').innerHTML='<h2>로그인 후 실험을 시작하세요.</h2><a class="button primary" href="/login">구글 로그인</a>';return;}
 const who=A.user().id,storageKey='finvestige-experiment-job-'+who;
 async function guard(){await A.refresh();if(A.user()?.id!==who){location.reload();throw Error('계정이 변경되었습니다.');}}
 function note(text){$('#run-panel').hidden=false;$('#experiment-status').textContent=text;}
 function retryCell(data){
  return data?.cells?.find(c=>c.status==='failed' && c.decisions?.at(-1)?.status==='failed');
 }
 function pauseText(data){
  if(data.status!=='paused')return '';
  if(data.pauseReason==='mini_ready')return 'GPT-5.4 mini로 새 실험을 준비했습니다. 기존 실험의 시세와 자료를 그대로 사용하며 모든 조건을 처음부터 판단합니다.';
  if(data.pauseReason==='user_stop')return '요청에 따라 실험을 중단했습니다. 미실행 항목부터 이어갈 수 있습니다.';
  const failed=retryCell(data);
  if(!data.pauseReason && failed){
   const last=failed.decisions.at(-1);
   return modes[failed.data]+' · '+last.date+' 판단 실패 — '+(last.error||failed.message||'응답 확인 실패')+' 완료한 판단은 유지됩니다. 재실행하면 실패한 날짜와 남은 판단에 추가 사용량이 발생합니다.';
  }
  return data.pauseReason==='daily_budget'?'오늘의 분석 한도에 도달했습니다. 내일 오전 9시 이후 이어서 진행하세요.':data.pauseMessage;
 }
 function invalidate(){
  $('#experiment-example-note').textContent='';
  const label=$('#experiment-plan');
  try{
   const cells=buildCells(),kinds=new Set(cells.map(c=>c.data)),sources=['주가'];
   if(kinds.has('news')||kinds.has('all'))sources.push('뉴스');
   if(kinds.has('fundamentals')||kinds.has('all'))sources.push('재무·공시');
   label.textContent=cells.length?`${cells.length}개 조합 · 수집 자료  ${sources.join(' / ')}`:'비교할 조건을 선택하세요.';
  }catch(error){label.textContent=error.message;}
 }

 function currentCompareMode(){return $('input[name="compareMode"]:checked')?.value||'data';}
 function syncModeUI(){
  const m=currentCompareMode();
  const multiModel=(m==='model'||m==='advanced');
  $('#model-multi-list').hidden=!multiModel;
  $('#model-single-wrap').hidden=multiModel;
  $('#mode-model-controls').hidden=(m!=='model');
  $('#mode-data-controls').hidden=(m!=='data');
  $('#mode-length-controls').hidden=(m!=='length');
  $('#mode-advanced-controls').hidden=(m!=='advanced');
 }

 function selectedModels(){
  const m=currentCompareMode();
  if(m==='model'||m==='advanced')return $$('[name="model"]:checked').map(x=>x.value);
  return [$('#single-model').value];
 }

 function buildCells(){
  const m=currentCompareMode(),models=selectedModels();
  if(!models.length)throw Error('비교할 AI 모델을 1개 이상 선택하세요.');
  if(m==='model'){
   if(models.length<2)throw Error('모델 비교는 두 모델 이상 선택하세요. 모델 하나로 실험하려면 정보 기여도 또는 입력 길이 비교를 선택하세요.');
   const d=$('#fixed-data').value,l=$('#fixed-length').value;
   return models.map(model=>({model,data:d,length:l}));
  }
  if(m==='data'){
   const ds=$$('[name="dataChoice"]:checked').map(x=>x.value),l=$('#data-mode-length').value;
   return ds.map(d=>({model:models[0],data:d,length:l}));
  }
  if(m==='length'){
   const ls=$$('[name="lengthChoice"]:checked').map(x=>x.value),d=$('#length-mode-data').value;
   return ls.map(l=>({model:models[0],data:d,length:l}));
  }
  const pairs=$$('[name="cell"]:checked').map(x=>{const [d,l]=x.value.split(':');return {data:d,length:l};});
  const cells=[];
  for(const model of models)for(const p of pairs)cells.push({model,data:p.data,length:p.length});
  return cells;
 }

 function config(){
  const form=$('#experiment-form');if(!form.reportValidity())throw Error('입력 조건을 확인하세요.');
  const r=Object.fromEntries(new FormData(form));
  return {
   kind:'experiment',compareMode:currentCompareMode(),
   symbols:r.symbols.split(',').filter(Boolean),capital:Number(r.capital),start:r.start,end:r.end,
   cadence:r.cadence,repeats:Number(r.repeats),cells:buildCells()
  };
 }

 $('#experiment-form').hidden=false;
 syncModeUI();invalidate();

 $$('input[name="compareMode"]').forEach(el=>el.addEventListener('change',()=>{syncModeUI();invalidate();}));
 let edited=false;
 $('#experiment-form').addEventListener('input',event=>{
  if(event.target.name!=='compareMode')edited=true;
  invalidate();
 });
 function checkValues(name,values){
  $$('[name="'+name+'"]').forEach(el=>el.checked=values.includes(el.value));
 }
 $('#experiment-load-preset').onclick=()=>{
  if(busy||$('#check-models').disabled)return;
  const fields=$('#experiment-form').elements,mode=currentCompareMode();
  if((edited||fields.symbols.value||result)&&!window.confirm('현재 투자 조건과 선택한 비교 설정을 예시로 바꿀까요? 저장된 결과는 유지됩니다.'))return;
  const defaults={capital:'10000000',start:'2025-01-01',end:'2025-03-31',cadence:'monthly',repeats:'1'};
  for(const [name,value] of Object.entries(defaults))fields[name].value=value;
  $('#candidate-picker').restoreSymbols(['005930.KS','AAPL'],{'005930.KS':'삼성전자',AAPL:'Apple · 애플'});
  if(mode==='model'||mode==='advanced')checkValues('model',['gpt-5.4-mini','gpt-5.4-nano']);
  else $('#single-model').value='gpt-5.4-mini';
  if(mode==='data'){
   checkValues('dataChoice',Object.keys(modes));
   $('#data-mode-length').value='medium';
  }else if(mode==='length'){
   $('#length-mode-data').value='price';
   checkValues('lengthChoice',Object.keys(lengths));
  }else if(mode==='model'){
   $('#fixed-data').value='price';
   $('#fixed-length').value='medium';
  }else{
   checkValues('cell',['price:short','price:medium','news:short','news:medium']);
  }
  $('#model-check-result').textContent='';
  $('#experiment-results').hidden=true;
  $('#run-panel').hidden=true;
  $('#retry-failed').hidden=true;
  $('#resume-run').hidden=true;
  $('#experiment-exports').hidden=true;
  showCollection();
  result=null;
  activeId=null;
  selected.clear();
  if(new URLSearchParams(location.search).has('saved'))history.replaceState(null,'','/experiment-lab');
  syncModeUI();
  invalidate();
  $('#experiment-example-note').textContent=compareLabels[mode]+' 예시를 넣었습니다. 조건을 확인한 뒤 실험 시작을 눌러 주세요.';
 };
 $('#experiment-form').addEventListener('change',invalidate);
 $('#select-all').onclick=()=>{edited=true;$$('[name="cell"]').forEach(x=>x.checked=true);invalidate();};
 $('#select-price').onclick=()=>{edited=true;$$('[name="cell"]').forEach(x=>x.checked=x.value.startsWith('price:'));invalidate();};
 $('#check-models').onclick=async()=>{
  $('#experiment-load-preset').disabled=true;
  $('#check-models').disabled=true;$('#model-check-result').textContent='계정의 모델 접근 권한을 확인하고 있습니다…';
  try{
   await guard();
   const models=selectedModels();if(!models.length)throw Error('확인할 모델을 선택하세요.');
   const res=await A.request('/api/experiment/check-models',{models});
   $('#model-check-result').innerHTML=res.models.map(m=>`<span class="exp-badge ${m.accessible?'':'warn'}">${esc(m.model)}: ${m.accessible?'접근 가능':'확인 실패'}</span> ${esc(m.message)}`).join('<br>');
  }catch(e){$('#model-check-result').textContent=e.message;}
  finally{$('#check-models').disabled=false;$('#experiment-load-preset').disabled=false;}
 };

 function setBusy(value){
  busy=value;
  $('#experiment-form').inert=value;
  $('#experiment-submit').disabled=value;
  $('#retry-failed').disabled=value;
  $('#resume-run').disabled=value;
  $('#stop-run').hidden=!value;
  $('#stop-run').disabled=true;
 }
 function exportResult(kind){
  if(!result)return;
  const json=kind==='json';
  const content=json?JSON.stringify(result,(key,value)=>key==='_owner'?undefined:value,2)
                    :ExperimentResults.experimentCsv(result,kind,{modes,lengths});
  const type=json?'application/json;charset=utf-8':'text/csv;charset=utf-8';
  const url=URL.createObjectURL(new Blob([content],{type}));
  const a=document.createElement('a');
  a.href=url;
  a.download=json?'finvestige-'+result.id+'.json':'finvestige-'+kind+'-'+result.id+'.csv';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
 }

 function showCollection(rows=[]){
  const panel=$('#collection-result');
  panel.hidden=!rows.length;
  panel.innerHTML=rows.length?`<details><summary>자료 수집 내역 · ${rows.length}개 항목</summary>
    <div class="table-scroll"><table class="four-table">
      <thead><tr><th>종목</th><th>자료</th><th>수집 건수</th><th>출처</th></tr></thead>
      <tbody>${rows.map(row=>`<tr><th title="${esc(row.symbol)}">${esc(labelFor(row.symbol))}</th><td>${row.type==='news'?'뉴스':'재무·공시'}</td>
      <td>${row.items??row.count}건${row.missingDates.length?` · 자료 부족 ${row.missingDates.length}회`:''}</td>
      <td>${esc(row.source)}${row.issue?' · '+esc(row.issue):''}</td></tr>`).join('')}</tbody>
    </table></div></details>`:'';
 }
 $('#export-trades').onclick=()=>exportResult('trades');
 $('#export-ledger').onclick=()=>exportResult('ledger');
 $('#export-run').onclick=()=>exportResult('json');
 $('#stop-run').onclick=async()=>{if(!activeId)return;try{await guard();const r=await A.request('/api/experiment/stop',{id:activeId});note(r.message);$('#stop-run').disabled=true;}catch(e){note(e.message);}};

 function groupId(c){return (c.model||'gpt-5.4')+':'+c.data+':'+c.length;}
 function metricValue(group,key){return key==='seconds'?group[key]:group.stats[key]?.mean;}
 function format(value,key){return value==null?'—':key==='seconds'?value.toFixed(1)+'초':key==='sharpe'?value.toFixed(3):pct(value);}

 function renderDateComparison(){
  const target=$('#date-compare');if(!target)return;
  const comps=result.modelComparison||[];
  if(!comps.length){target.innerHTML='';return;}
  const comp=comps[0];
  const diffIndices=comp.dates.map((d,i)=>d.directionDisagreement.length?i:-1).filter(i=>i>=0);
  if(diffOnlyDates&&!diffIndices.length)diffOnlyDates=false;
  const visibleIndices=diffOnlyDates?diffIndices:comp.dates.map((_,i)=>i);
  if(!visibleIndices.includes(selectedDateIdx))selectedDateIdx=visibleIndices[0]??0;
  const pos=visibleIndices.indexOf(selectedDateIdx);
  const row=comp.dates[selectedDateIdx];
  target.innerHTML=`<section class="panel">
   <div class="er-heading">
    <div>
     <h3>같은 판단일의 모델 간 판단 차이 (${esc(modes[comp.data])} · ${lengths[comp.length]})</h3>
     <p class="field-note">동일 시점·동일 입력 자료에서 각 모델이 내린 목표 비중과 판단 근거를 나란히 비교합니다.</p>
    </div>
    <div class="exp-diff-controls">
     <div class="exp-seg-group" role="group" aria-label="판단일 필터">
      <button type="button" class="exp-seg-btn ${diffOnlyDates?'':'active'}" data-diff-filter="all">전체 (${comp.dates.length})</button>
      <button type="button" class="exp-seg-btn ${diffOnlyDates?'active':''}" data-diff-filter="diff" ${diffIndices.length?'':'disabled'}>방향 차이만 (${diffIndices.length})</button>
     </div>
     <button type="button" class="exp-nav-btn" data-date-step="-1" ${pos<=0?'disabled':''}>◀ 이전</button>
     <button type="button" class="exp-nav-btn" data-date-step="1" ${pos<0||pos>=visibleIndices.length-1?'disabled':''}>다음 ▶</button>
    </div>
   </div>
   <dl class="exp-diff-stats">
    <div><dt>비교 판단일</dt><dd>${comp.summary.comparedDates}회</dd></div>
    <div><dt>방향 불일치</dt><dd>${comp.summary.disagreementDates}회</dd></div>
    <div><dt>평균 최대 비중 차이</dt><dd>${comp.summary.avgMaxWeightGap.toFixed(1)}%p</dd></div>
    <div><dt>동일 입력 해시 검증</dt><dd><span class="exp-badge ${comp.summary.allIdenticalInput?'':'warn'}">${comp.summary.allIdenticalInput?'일치':'확인 필요'}</span></dd></div>
   </dl>
   <div class="exp-date-pills">${visibleIndices.map(i=>{
    const d=comp.dates[i];
    return `<button type="button" class="exp-date-pill ${i===selectedDateIdx?'active':''} ${d.directionDisagreement.length?'diff':''}" data-date-idx="${i}">${esc(d.date)}${d.directionDisagreement.length?' · 방향 차이':''}</button>`;
   }).join('')}</div>
   <div class="exp-diff-day-bar">
    <strong>${esc(row.date)}</strong>
    <span>최대 비중 차이 <b>${row.maxWeightGap}%p</b></span>
    <span>현금 비중 차이 <b>${row.cashGap}%p</b></span>
    <span class="exp-badge ${row.identicalEvidenceHash?'':'warn'}">입력 자료 ${row.identicalEvidenceHash?'동일 확인':'불일치'}</span>
    ${row.directionDisagreement.length?`<span class="exp-badge warn">방향 불일치: ${row.directionDisagreement.map(k=>esc(labelFor(k))).join(', ')}</span>`:''}
   </div>
   <div class="exp-compare-cards">${Object.entries(row.models).map(([m,e])=>`<article class="exp-compare-card">
    <div class="exp-compare-head">
     <strong>${esc(m)}</strong>
     <span class="exp-badge">현금 ${e.allocation?.__CASH__??0}%</span>
    </div>
    <div class="exp-pill-row">${renderAllocPills(e.allocation)}</div>
    <div class="exp-rationale-box">${renderBullets(e.rationale)}</div>
    <div class="exp-cite-row"><span class="exp-cite-title">참고 자료</span>${renderCiteBadges(e.evidenceIds)}</div>
   </article>`).join('')}</div>
   <p class="field-note">설명은 모델이 생성한 판단 근거이며, 모델의 실제 내부 추론 과정을 증명한다고 해석하지 마세요.</p>
  </section>`;
  target.querySelectorAll('[data-date-idx]').forEach(b=>b.onclick=()=>{selectedDateIdx=Number(b.dataset.dateIdx);renderDateComparison();});
  target.querySelectorAll('[data-diff-filter]').forEach(b=>b.onclick=()=>{if(b.disabled)return;diffOnlyDates=b.dataset.diffFilter==='diff';renderDateComparison();});
  target.querySelectorAll('[data-date-step]').forEach(b=>b.onclick=()=>{if(b.disabled)return;const next=visibleIndices[pos+Number(b.dataset.dateStep)];if(next!=null){selectedDateIdx=next;renderDateComparison();}});
 }

 let plot, resizePlot;
 function render(data){
  resizePlot?.disconnect();plot?.dispose();plot=null;
  if(data.kind!=='experiment')throw Error('AI 실험 결과가 아닙니다.');
  const maps=buildMaps(data);nameMap=maps.nm;evidenceMap=maps.em;
  showCollection(data.collection?.coverage);
  if(result?.id!==data.id){selected.clear();selectedDateIdx=0;diffOnlyDates=false;}
  result=data;activeId=data.id;$('#run-panel').hidden=false;$('#experiment-results').hidden=false;$('#experiment-exports').hidden=false;
  const failedCell=retryCell(data);
  $('#retry-failed').hidden=!failedCell;
  if(failedCell)$('#retry-failed').textContent=failedCell.decisions.at(-1).date+' 실패 지점부터 다시 실행';
  $('#resume-run').textContent=data.pauseReason==='mini_ready'?'GPT-5.4 mini로 실험 시작':'미실행 항목 이어가기';
  $('#resume-run').hidden=!data.cells.some(c=>c.status==='pending'||c.status==='running');
  const key=$('#heat-metric')?.value||'return';
  if(!selected.size){data.summary.filter(g=>data.cells.some(c=>groupId(c)===groupId(g)&&c.result&&ExperimentResults.eligible(data,c.id))).slice(0,3).forEach(c=>selected.add(groupId(c)));}
  const uniqueModels=[...new Set(data.summary.map(g=>g.model||'gpt-5.4'))];
  const retryCount=data.cells.reduce((n,c)=>n+(c.failedAttempts?.length||0),0);
  const retryNote=retryCount?`<p class="field-note">재실행 전 실패 기록 ${retryCount}건을 보존했습니다. 사용량에는 실패한 요청도 포함됩니다.</p>`:'';
  const pauseHtml=pauseText(data)?`<div class="exp-budget-box warn"><strong>일시정지 안내</strong><br>${esc(pauseText(data))}</div>`:'';
  const valMap={pass:'통과',warning:'주의',fail:'실패',unverifiable:'검증 불가',not_applicable:'해당 없음',limitation:'검증 한계'};
  const val=data.validation;
  const valHtml=val?`<section class="panel"><h3>백테스트 계산 검증 요약</h3><p><strong>전체 상태: ${esc(valMap[val.overallStatus]||val.overallStatus)}</strong> · 필수 ${val.passedRequired}/${val.totalRequired} 통과 · 검증기 ${esc(val.validatorVersion)}${val.blockedStrategyIds?.length?' · 검증 실패 '+val.blockedStrategyIds.length+'건':''}</p><details><summary>항목별 검증 상세 (${(val.checks||[]).length}건)</summary><div class="table-scroll"><table class="four-table"><thead><tr><th>검증 항목</th><th>상태</th><th>요약</th></tr></thead><tbody>${(val.checks||[]).map(c=>`<tr><th>${esc(c.title)}</th><td>${esc(valMap[c.status]||c.status)}</td><td>${esc(c.summary)}</td></tr>`).join('')}</tbody></table></div></details></section>`:'';
  const done=data.cells.filter(c=>c.status==='completed').length;
  const caption=esc(data.config.start)+' ~ '+esc(data.config.end)+' · '+(data.config.cadence==='weekly'?'주':'월')+' 1회 · '+money(data.config.capital);
  const symSummary=(data.config.symbols||[]).map(labelFor).join(' · ');
  window.FinUX?.collapseForm?.($('#experiment-form'),symSummary+'  /  '+money(data.config.capital));
  $('#experiment-results').innerHTML=`<div class="er-heading"><div><h2>${esc(compareLabels[data.compareMode]||'AI 투자 실험')} 결과</h2><p>${caption}</p></div>
  <div class="er-meta">완료 ${done} / ${data.cells.length}건 · 검증 ${esc(valMap[val?.overallStatus]||'미확인')}</div></div>
  ${pauseHtml}${retryNote}
  <div id="exp-report-root"></div><div id="exp-original">
  <section class="panel er-trend">
   <div class="er-heading"><h3>투자 성과 추이</h3><select id="er-metric" aria-label="추이 지표"><option value="nav">누적수익률</option><option value="drawdown">고점 대비 낙폭</option><option value="value">평가금액</option></select></div>
   <div id="comparison-chart" role="img" aria-label="선택한 AI와 기준 전략의 투자 성과 추이"></div>
   <div id="er-legend"></div>
   <p class="field-note">실선은 AI 조건별 결과입니다. 참고용 기준선은 아래 범례에서 켜고 끌 수 있습니다.</p>
   <details><summary>차트와 판단 기록에 표시할 AI 조건 선택 · 최대 3개</summary><div id="er-filters">${data.summary.map(g=>`<button type="button" data-cell="${esc(groupId(g))}">${esc(g.model||'gpt-5.4')} · ${esc(modes[g.data])} · ${lengths[g.length]}</button>`).join('')}</div><p id="er-hint" role="status"></p></details>
  </section>
  <details class="panel er-fold" ${done<data.cells.length?'open':''}><summary>실행 상태와 원본 수치 · ${done} / ${data.cells.length}건 완료</summary>
  <p class="field-note">검증에서 제외된 기록을 포함합니다. 적은 횟수의 결과를 일반화하기 어렵습니다.</p>
  <section class="panel"><h3>반복별 성과·실행 상태</h3><div class="table-scroll"><table class="four-table"><thead><tr><th>모델 / 조건 / 반복</th><th>상태</th><th>수익률</th><th>MDD</th><th>샤프</th><th>평균 현금</th><th>매매·환전 비용</th><th>자료 토큰 범위</th></tr></thead><tbody>${data.cells.map(c=>{const m=c.result?.metrics,t=c.decisions.map(d=>d.evidenceTokens);return `<tr><th>${esc(c.model||'gpt-5.4')} · ${esc(modes[c.data])} · ${lengths[c.length]} / ${c.repeat}</th><td>${status[c.status]||esc(c.status)}${c.message?'<br><small>'+esc(c.message)+'</small>':''}</td><td>${pct(m?.return)}</td><td>${pct(m?.mdd)}</td><td>${m?.sharpe==null?'—':m.sharpe.toFixed(3)}</td><td>${pct(c.behavior?.avgCashWeight)}</td><td>${m?money(m.cost):'—'}</td><td>${t.length?Math.min(...t)+'–'+Math.max(...t):'—'}</td></tr>`;}).join('')}</tbody></table></div></section>
  <section class="panel"><h3>모델 · 조건별 투자 성과 · 투자 행동 · 운영 효율</h3><div class="table-scroll"><table class="four-table"><thead><tr><th>모델 / 조건</th><th>완료/전체</th><th>수익률 평균</th><th>MDD 평균</th><th>샤프 평균</th><th>최종 자산</th><th>평균 현금 비중</th><th>거래 횟수</th><th>회전율</th><th>평균 응답</th><th>실패율</th></tr></thead><tbody>${data.summary.map(g=>`<tr><th><button type="button" class="text-link" data-cell="${esc(groupId(g))}">${esc(g.model||'gpt-5.4')} · ${esc(modes[g.data])} · ${lengths[g.length]}</button></th><td>${g.completed}/${g.total}${g.failed?' (실패 '+g.failed+')':''}${g.insufficient?' (부족 '+g.insufficient+')':''}</td><td>${pctHtml(g.stats.return?.mean)}${g.stats.return?.sd!=null?' ±'+pct(g.stats.return.sd):''}</td><td>${pctHtml(g.stats.mdd?.mean)}</td><td>${g.stats.sharpe?.mean==null?'—':g.stats.sharpe.mean.toFixed(3)}</td><td>${money(g.stats.final?.mean)}</td><td>${pct(g.stats.avgCashWeight?.mean)}</td><td>${g.stats.trades?.mean==null?'—':g.stats.trades.mean.toFixed(1)+'건'}</td><td>${g.stats.turnover?.mean==null?'—':g.stats.turnover.mean.toFixed(2)+'x'}</td><td>${g.seconds==null?'—':g.seconds.toFixed(1)+'초'}</td><td>${g.failureRate==null?'—':pct(g.failureRate)}</td></tr>`).join('')}</tbody></table></div></section>
  </details>
  ${valHtml?'<details class="panel er-fold"><summary>계산 검증 · '+esc(valMap[val.overallStatus])+'</summary>'+valHtml+'</details>':''}
  <details class="panel er-fold"><summary>선택한 조건의 AI 판단 근거와 거래 내역</summary><div id="comparison-detail"></div></details>
  <div id="date-compare"></div><div id="er-heat-original">
  ${uniqueModels.length===1?`<section class="panel"><div class="experiment-metric"><label for="heat-metric">히트맵 지표</label><select id="heat-metric"><option value="return">누적수익률 평균</option><option value="mdd">MDD 평균</option><option value="sharpe">샤프 평균</option><option value="seconds">AI 처리 시간 평균</option></select></div><p>셀을 눌러 차트·상세 비교 대상을 선택하세요. 최대 3개 조합. 평균에는 완료된 반복만 포함합니다.</p><div id="heatmap" class="table-scroll"></div></section>`:''}
  </div></div>`;
  ExperimentResults.mount($("#exp-report-root"),data,{esc,pct,pctHtml,money,modes,lengths});
  $("#erp-0").append($("#exp-original"));
  $("#erp-1").append($("#er-heat-original"));
  $("#er-metric").onchange=renderComparison;
  $("#erp-4").prepend($("#date-compare"));
  if($('#heat-metric')){$('#heat-metric').value=key;$('#heat-metric').onchange=renderHeat;renderHeat();}
  $$('#exp-original [data-cell]').forEach(b=>b.onclick=()=>toggleCondition(b.dataset.cell));
  renderDateComparison();
  renderComparison();
 }

 function renderHeat(){
  if(!$('#heatmap'))return;
  const key=$('#heat-metric').value;
  const values=result.summary.map(g=>metricValue(g,key)).filter(v=>Number.isFinite(v)),min=Math.min(...values),max=Math.max(...values);
  $('#heatmap').innerHTML=`<table class="four-table experiment-grid"><thead><tr><th>데이터</th>${Object.values(lengths).map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${Object.entries(modes).map(([mode,label])=>`<tr><th>${label}</th>${Object.keys(lengths).map(length=>{
   const g=result.summary.find(x=>x.data===mode&&x.length===length);if(!g)return '<td>미선택</td>';
   const value=metricValue(g,key),sd=g.stats[key]?.sd,id=groupId(g),kind=value==null?'heat-empty':(key==='return'||key==='sharpe')?(value>=0?'heat-good':'heat-bad'):'';
   const relative=value==null?0:max===min?.5:(value-min)/(max-min),quality=(key==='seconds')?1-relative:relative;
   const background=value==null?'#f2f3f5':`hsl(215 70% ${97-17*quality}%)`;
   return `<td><button type="button" style="background:${background}" class="heat-cell ${kind} ${selected.has(id)?'selected':''}" data-cell="${esc(id)}" aria-pressed="${selected.has(id)}"><strong>${format(value,key)}</strong><small>완료 ${g.completed}/${g.total}${sd!=null?' · 표준편차 '+format(sd,key):''}</small><small>${g.failed?'실패 '+g.failed+' · ':''}${g.insufficient?'자료 부족 '+g.insufficient:''}</small></button></td>`;
  }).join('')}</tr>`).join('')}</tbody></table>`;
  $$('#heatmap [data-cell]').forEach(b=>b.onclick=()=>toggleCondition(b.dataset.cell));
 }
 function toggleCondition(id){
  if(selected.has(id))selected.delete(id);
  else if(selected.size<3)selected.add(id);
  else {$('#er-hint').textContent='먼저 선택한 항목 하나를 해제하세요.';note('최대 3개 조합을 선택하세요.');return;}
  renderHeat();renderComparison();
 }

 function renderComparison(){
  const cells=result.cells.filter(c=>selected.has(groupId(c)));
  $$('#exp-original [data-cell]').forEach(b=>b.setAttribute('aria-pressed',String(selected.has(b.dataset.cell))));
  $('#er-hint').textContent=selected.size+' / 3개 선택 · 완료되지 않았거나 검증에 실패한 조건은 차트에서 제외합니다.';
  const rows=cells.filter(c=>c.result&&c.status==='completed'&&ExperimentResults.eligible(result,c.id)).map(c=>({
   label:[c.model||'gpt-5.4',modes[c.data],lengths[c.length],result.config.repeats>1?'#'+c.repeat:''].filter(Boolean).join(' · '),points:c.result.points
  }));
  for(const b of result.baselines)if(ExperimentResults.eligible(result,'base:'+b.id))rows.push({label:b.label,points:b.points,base:b.id});
  const host=$('#comparison-chart'),legend=$('#er-legend'),field=$('#er-metric').value;
  const colors=['#2657d6','#008578','#9250b2','#b47109','#ab3952','#19678d','#687b34','#cc507f','#353c97'];
  legend.innerHTML='';
  if(!rows.length||!window.echarts){
   resizePlot?.disconnect();plot?.dispose();plot=null;
   host.textContent=rows.length?'차트를 불러오지 못했습니다. 전략 성과 비교 표를 확인하세요.':'표시할 성과 경로가 없습니다. 실행 상태를 확인하세요.';
  }else{
   if(!plot){
    host.textContent='';
    plot=window.echarts.init(host,null,{renderer:'svg'});
    resizePlot=new ResizeObserver(()=>{if(host.clientWidth)plot?.resize();});
    resizePlot.observe(host);
   }
   const metric=p=>field==='nav'?p.nav-1:p[field];
   const format=x=>field==='value'?money(x):pct(x);
   const series=rows.map((r,i)=>({
    name:r.label,type:'line',showSymbol:false,
    color:({hold:'#42516c',rebalance:'#a26515',sma:'#835f70'})[r.base]||colors[i%colors.length],
    lineStyle:{width:r.base?1.8:2.6,type:r.base?'dashed':'solid'},
    data:r.points.map(metric)
   }));
   const dates=rows[0].points.map(p=>p.date);
   plot.setOption({
    animation:false,grid:{left:6,right:14,top:16,bottom:14,containLabel:true},
    legend:{show:false,selected:Object.fromEntries(rows.map(r=>[r.label,!r.base||rows.every(x=>x.base)]))},
    tooltip:{trigger:'axis',confine:true,renderMode:'richText',formatter:items=>{
     const day=items[0]?.axisValue;
     return [day>result.config.end?result.config.end+' 종료 평가':day,...items.map(t=>t.seriesName+'  '+format(t.value))].join('\n');
    }},
    xAxis:{type:'category',data:dates,boundaryGap:false,axisTick:{show:false},axisLabel:{hideOverlap:true,formatter:d=>d>result.config.end?result.config.end:d}},
    yAxis:{type:'value',scale:true,splitNumber:5,axisLabel:{formatter:x=>field==='value'?+(x/10000).toFixed(2)+'만':+(x*100).toFixed(2)+'%'},splitLine:{lineStyle:{color:'#e7edf6'}}},
    series
   },true);
   host.setAttribute('aria-label',$('#er-metric').selectedOptions[0].textContent+' 추이. 아래 범례에서 종료 값을 확인하세요.');
   legend.innerHTML=rows.map((r,i)=>`<button type="button" aria-pressed="${!r.base||rows.every(x=>x.base)}"><i style="border-color:${series[i].color};border-style:${r.base?'dashed':'solid'}"></i>${esc(r.label)} <b>${format(metric(r.points.at(-1)))}</b></button>`).join('');
   legend.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{
    const active=b.getAttribute('aria-pressed')==='true';
    if(active&&legend.querySelectorAll('[aria-pressed=true]').length===1)return;
    plot.dispatchAction({type:'legendToggleSelect',name:rows[i].label});
    b.setAttribute('aria-pressed',String(!active));
   });
  }
  $('#comparison-detail').innerHTML=cells.map(c=>`<article class="panel experiment-detail">
   <div class="exp-detail-head">
    <h3>${esc(c.model||'gpt-5.4')} · ${esc(modes[c.data])} · ${lengths[c.length]}${result.config.repeats>1?' · 반복 '+c.repeat:''}</h3>
    <span class="exp-badge ${c.status==='completed'?'':'warn'}">${esc(status[c.status]||c.status)}</span>
   </div>
   ${c.message?`<p class="field-note">${esc(c.message)}</p>`:''}
   ${c.missing?`<details open><summary>자료 부족 시점 ${c.missing.length}개</summary><ul class="exp-bullet-list">${c.missing.map(x=>`<li><strong>${esc(x.date)}</strong> · ${esc(cleanRationale(x.message))}</li>`).join('')}</ul></details>`:''}
   <div class="exp-dec-list">
   ${c.decisions.map((d,index)=>{
    const allocBrief=d.answer?Object.entries(d.answer.allocation).filter(([,w])=>w>0).map(([s,w])=>`${labelFor(s)} ${w}%`).join(' · '):(status[d.status]||d.status);
    return `<details class="exp-dec-item"><summary><span class="exp-dec-date">${esc(d.date)}</span><span class="exp-dec-brief">${esc(allocBrief)}</span><span class="exp-dec-tok">${d.evidenceTokens.toLocaleString('ko-KR')}/${d.tokenBudget.toLocaleString('ko-KR')} 토큰</span></summary>
     <div class="exp-dec-body">
      ${d.answer?`<div class="exp-pill-row">${renderAllocPills(d.answer.allocation)}</div>
      <div class="exp-rationale-box">${renderBullets(d.answer.rationale)}</div>
      <div class="exp-cite-row"><span class="exp-cite-title">참고 자료</span>${renderCiteBadges(d.answer.evidenceIds)}</div>`:`<p class="field-note">${esc(d.error||'응답 수신 여부를 확인할 수 없습니다.')}</p>`}
      <p class="exp-tech-meta">${d.connection==='plus'?'ChatGPT 구독':d.connection==='api'?'OpenAI API':'연결 기록 없음'} · 입력 ${d.usage?.inputTokens!=null?d.usage.inputTokens.toLocaleString('ko-KR'):'—'} · 출력 ${d.usage?.outputTokens!=null?d.usage.outputTokens.toLocaleString('ko-KR'):'—'} 토큰 · ${(d.seconds||0).toFixed(1)}초 · 입력 해시 <code>${esc((d.evidenceHash||'').slice(0,12))}</code></p>
      <details data-evidence="${esc(c.id)}|${index}"><summary>실제 전달 자료·출처 보기</summary><div class="evidence-content"></div></details>
     </div></details>`;
   }).join('')}
   </div>
   ${c.result?`<details class="exp-sub-fold"><summary>거래 내역 (${c.result.trades.length}건)</summary>${c.result.trades.length?`<div class="table-scroll"><table class="four-table"><thead><tr><th>판단 시각</th><th>체결 시각</th><th>종목</th><th>매매</th><th>금액</th></tr></thead><tbody>${c.result.trades.map(t=>`<tr><td>${esc(fmtTime(t.signalAt))}</td><td>${esc(fmtTime(t.date))}</td><td title="${esc(t.symbol)}">${esc(labelFor(t.symbol))}</td><td><span class="exp-side-badge ${t.side==='매수'?'buy':'sell'}">${esc(t.side)}</span></td><td>${money(t.amountKRW)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="field-note">실제 체결된 거래가 없습니다.</p>'}</details>
   <details class="exp-sub-fold"><summary>비중 조정·생략 기록 (${(c.result.signals||[]).length}건)</summary>${(c.result.signals||[]).length?`<div class="table-scroll"><table class="four-table"><thead><tr><th>판단일</th><th>행동</th><th>내용</th></tr></thead><tbody>${c.result.signals.map(sig=>`<tr><td>${esc(sig.date||fmtTime(sig.at)||'—')}</td><td>${esc(sig.action||sig.status||'—')}</td><td class="exp-sig-cell">${esc(cleanRationale(sig.reason||sig.note||''))||'—'}</td></tr>`).join('')}</tbody></table></div>`:'<p class="field-note">기록이 없습니다.</p>'}</details>`:''}
  </article>`).join('');
  $$('[data-evidence]').forEach(detail=>detail.addEventListener('toggle',()=>{
   if(!detail.open||detail.dataset.loaded)return;
   const [id,index]=detail.dataset.evidence.split('|'),d=result.cells.find(c=>c.id===id).decisions[Number(index)];
   const items=d.evidence?.evidence||[];
   const listHtml=items.length?`<ul class="exp-ev-list">${items.map(e=>{
    const info=classifyEvidence(e.id,e);
    const dt=e.publishedAt?fmtTime(e.publishedAt).slice(0,10):'';
    const title=e.url?`<a href="${esc(e.url)}" target="_blank" rel="noopener noreferrer">${esc(e.title||info.label)}</a>`:esc(info.label);
    return `<li><span class="exp-cite-badge ${info.kind}">${esc(info.label)}</span> ${title}${dt?` <small class="muted-inline">(${esc(dt)})</small>`:''}</li>`;
   }).join('')}</ul>`:'<p class="field-note">전달된 근거 자료가 없습니다.</p>';
   detail.querySelector('.evidence-content').innerHTML=`${listHtml}<details class="exp-raw-json"><summary>원본 전달 데이터 보기 (JSON)</summary><pre>${esc(JSON.stringify(d.evidence,null,2))}</pre></details>`;
   detail.dataset.loaded='true';
  }));
 }

 async function poll(jobId){
  let coverageShown=false;
  for(;;){
   await guard();const job=await A.getJob(jobId,storageKey);activeId=job.experimentId||activeId;$('#stop-run').disabled=!activeId||job.stage!=='experiment';
   if(job.coverage&&!coverageShown){showCollection(job.coverage);coverageShown=true;}
   note(job.message||'실험을 실행하고 있습니다.');
   if(job.status==='done'){
    try{sessionStorage.removeItem(storageKey);}catch{}
    render(job.result);history.replaceState(null,'','/experiment-lab?saved='+encodeURIComponent(job.result.id));window.FinUX?.refreshRecentRuns?.();
    const missing=job.result.cells.filter(c=>c.status==='insufficient').length;
    const done=job.result.cells.filter(c=>c.status==='completed').length;
    note(pauseText(job.result)||(missing?`실험 ${done}개 완료 · 자료가 부족한 ${missing}개 조합은 제외했습니다.`:
      job.result.status==='completed'?'실험을 완료하고 결과를 저장했습니다.':'실험을 저장했습니다. 실행 상태를 확인하세요.'));
    return;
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
  if(busy)return;
  setBusy(true);
  note('실험 데이터를 준비합니다.');
  window.FinUX?.job({status:'running',stage:'data',progress:8});
  $('#run-panel').scrollIntoView({block:'nearest'});
  if(!raw.resumeId){$('#retry-failed').hidden=true;showCollection();$('#experiment-results').hidden=true;$('#experiment-exports').hidden=true;$('#resume-run').hidden=true;}
  try{await guard();
   if(raw.retryFailed && !(await A.request('/api/health')).experimentRetry)throw Error('재실행 기능을 적용하려면 서버를 재시작하고 새로고침하세요.');
   const job=await A.request('/api/experiment/start',raw);try{sessionStorage.setItem(storageKey,job.job);}catch{}await poll(job.job);}
  catch(e){note(e.status===404?'서버를 다시 시작하고 페이지를 새로고침하세요.':e.message);}finally{window.FinUX?.job(null);setBusy(false);}
 }
 $('#experiment-form').onsubmit=async e=>{
  e.preventDefault();
  if(busy)return;
  try{
   const raw=config();
   if(!raw.cells.length)throw Error('비교할 조건을 하나 이상 선택하세요.');
   activeId=null;selected.clear();await start(raw);
  }catch(error){note(error.message);}
 };
 $('#retry-failed').onclick=async()=>{
  const c=retryCell(result);
  if(!c||busy)return;
  const last=c.decisions.at(-1);
  const count=result.cells.reduce((sum,v)=>sum+((v===c||v.status==='pending')?Math.max(0,result.config.dates.length-v.decisions.length):0),1);
  if(!window.confirm(last.date+'부터 최대 '+count+'회 추가로 AI 판단을 요청합니다. 완료된 판단은 유지하며 선택한 연결에 따라 요금이 발생할 수 있습니다. 진행할까요?'))return;
  await start({kind:'experiment',resumeId:result.id,retryFailed:{cellId:c.id,date:last.date,attempt:c.failedAttempts?.length||0}});
 };
 $('#resume-run').onclick=async()=>{if(result)await start({kind:'experiment',resumeId:result.id});};
 try{
  const saved=new URLSearchParams(location.search).get('saved');
  if(saved){render(await A.request('/api/research/saved/'+encodeURIComponent(saved)));note('저장된 실험 결과입니다.');}
  let pending;try{pending=sessionStorage.getItem(storageKey);}catch{}
  if(pending){setBusy(true);await poll(pending);}
 }catch(e){note(e.message);}finally{setBusy(false);}
})();
