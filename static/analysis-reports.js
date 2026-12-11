'use strict';
(() => {
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const status={success:'완료',failed:'실패',skipped:'미실행',unavailable:'자료 부족',disabled:'미사용',pass:'확인',warning:'주의',fail:'불일치'};
 const opinion={positive:'긍정 요인',neutral:'중립',caution:'주의',insufficient:'자료 부족'};
 const money=n=>Number(n).toLocaleString('ko-KR',{maximumFractionDigits:0})+'원';
 const pct=n=>n==null?'계산 불가':(n*100).toFixed(2)+'%';
 function safeURL(url){try{const u=new URL(url);return u.protocol==='https:'&&!u.username&&!u.password?esc(u.href):'';}catch{return '';}}
 function agentsHTML(agents){return `<div class="agent-grid">${(agents||[]).map(a=>`<article class="agent-card"><div class="agent-heading"><h3>${esc(a.label)}</h3><span class="agent-badge ${a.status==='success'?'ok':'warn'}">${esc(status[a.status]||a.status)}</span></div><p>${esc(a.summary)}</p>${(a.findings||[]).map(f=>`<div class="agent-finding"><strong>${esc(opinion[f.assessment]||'검토 의견')}</strong><p>${esc(f.text)}</p><details><summary>근거 보기</summary><small>${f.evidenceIds.map(esc).join(' · ')}</small></details></div>`).join('')}</article>`).join('')}</div>`;}
 function reviewSummary(review){
  const agents=review.ai.agents||[];
  const final=agents.find(a=>a.role==='설명 수정'&&a.status==='success');
  let summary;
  if(final){
   const text=String(final.summary||'').replace(/\s+/g,' ').trim();
   const sentences=text.match(/[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$/g)||[text];
   summary=sentences.slice(0,2).map(s=>s.trim()).join(' ').trim();
   if(summary.length>240){const cut=summary.lastIndexOf(' ',237);summary=summary.slice(0,cut>140?cut:237)+'…';}
  }else summary=review.ai.status==='failed'?'AI 검토를 완료하지 못했습니다. 계산 결과는 유지됩니다.':review.ai.status==='success'?'AI 검토가 완료되었습니다. 상세 내용에서 분석 결과를 확인할 수 있습니다.':review.ai.message;
  return `<div class="review-summary"><h3>AI 교차 검토</h3><p>${esc(summary)}</p>${final?'<p class="field-note">선택한 과거 기간의 비교이며, 미래 성과를 뜻하지 않습니다.</p>':''}${agents.length?`<details class="review-details"><summary>자세히 보기</summary><p>${esc(review.ai.message)}</p>${agentsHTML(agents)}</details>`:''}</div>`;
 }
 function mount(host,result){
  if(!host)return;
  const meeting=result.meeting, review=result.review;
  host.hidden=false;
  if(!review&&!meeting){host.innerHTML='<div class="panel"><h2>백테스트 해설·검증</h2><p>이전 버전에서 저장한 결과입니다. 새로 분석하면 검증 보고서를 함께 저장합니다.</p></div>';return;}
  let html='';
  if(meeting){
   const candidates=meeting.evidence.filter(e=>e.candidate);
   const describe=selection=>Object.entries(selection||{}).map(([kind,id])=>{
    const c=candidates.find(e=>e.candidate.id===id)?.candidate;
    return `${kind==='single'?'단일':'분산'}: ${c?Object.entries(c.weights).map(([s,w])=>esc(s)+' '+(w*100).toFixed(1)+'%').join(' / '):esc(id)}`;
   }).join(' · ');
   const final=meeting.agents.find(a=>a.role==='final'&&a.status==='success');
   html+=`<section class="panel analysis-panel"><span class="eyebrow">AI INVESTMENT MEETING</span><h2>AI 투자전략 분석회의</h2><p class="notice ${meeting.status==='success'?'':'warning'}">${esc(meeting.message)}</p><p>선택 기준일 ${esc(meeting.asOf)} · 평가 결과를 보기 전에 구성을 고정했습니다.</p>${meeting.proposal?`<p><strong>초기 제안</strong> ${describe(meeting.proposal)}</p>`:''}<p><strong>${meeting.status==='success'?'위험 검토 후 확정':'규칙 기반 대체 구성'}</strong> ${describe(meeting.selected)}</p>${agentsHTML(meeting.agents)}${final?.strategies?`<h3>네 가지 투자방식의 장단점</h3><div class="agent-grid">${final.strategies.map(s=>`<article class="agent-card"><h3>${esc({single_lump:'단일 · 일시금',single_dca:'단일 · 적립식',diverse_lump:'분산 · 일시금',diverse_dca:'분산 · 적립식'}[s.variant])}</h3><p><strong>장점</strong> ${esc(s.benefit)}</p><p><strong>주의점</strong> ${esc(s.risk)}</p><p><strong>적합한 조건</strong> ${esc(s.suitableWhen)}</p><details><summary>근거 보기</summary><small>${s.evidenceIds.map(esc).join(' · ')}</small></details></article>`).join('')}</div>`:''}<details class="agent-evidence"><summary>사용한 자료와 계산 근거</summary><p>${esc(meeting.limitation)}</p>${meeting.evidence.map(e=>{
    if(e.url)return `<article><h4>${esc(e.id)} · ${esc(e.title)}</h4><p>${esc(e.symbol)} · 발행일 ${esc(e.publishedAt)}</p>${safeURL(e.url)?`<a href="${safeURL(e.url)}" target="_blank" rel="noopener noreferrer">제공한 원문 열기 ↗</a>`:''}<p>${esc(e.excerpt)}</p><small>${esc(e.verification)}</small></article>`;
    if(e.candidate)return `<p><strong>${esc(e.id)} · ${e.candidate.kind==='single'?'단일':'분산'}</strong> ${Object.entries(e.candidate.weights).map(([s,w])=>esc(s)+' '+(w*100).toFixed(1)+'%').join(' / ')} · 선택 구간 CAGR ${pct(e.candidate.metrics.cagr)} · MDD ${pct(e.candidate.metrics.mdd)} · 변동성 ${pct(e.candidate.metrics.volatility)}</p>`;
    if(e.id==='MARKET')return `<h4>MARKET · 선택 구간 정량 근거</h4><p>${esc(e.note)}</p>${e.correlations.map(c=>`<p>${c.symbols.map(esc).join(' / ')} · 상관계수 ${c.correlation==null?'계산 불가':c.correlation.toFixed(3)} · 공통 수익률 ${c.observations}개</p>`).join('')}`;
    return '';
   }).join('')}<p>선택 기록: ${esc(meeting.selectionHash)}</p></details></section>`;
  }
  if(review){
   html+=`<section class="panel analysis-panel"><span class="eyebrow">BACKTEST REVIEW</span><h2>백테스트 해설·검증</h2>${review.checks.some(c=>c.status==='fail')?'<p class="notice warning">계산 결과에 불일치가 있어 성과 비교와 AI 해설을 보류했습니다.</p>':''}<div class="review-highlights">${review.highlights.map(h=>`<article><small>${esc(h.title)}</small><h3>${h.labels.map(esc).join(' · ')}</h3><strong>${h.metric==='final'?money(h.value):pct(h.value)}</strong><p>평가 기간의 계산 결과</p></article>`).join('')}</div>${review.comparisons.map(c=>`<div class="review-comparison"><h3>${esc(c.title)}</h3><p>일시금 최종자산 − 적립식 최종자산: <strong>${money(c.delta)}</strong></p><p>${esc(c.text)}</p></div>`).join('')}${reviewSummary(review)}<details class="agent-evidence"><summary>전략별 계산 근거</summary>${review.facts.map(f=>`<p><strong>${esc(f.id)} · ${esc(f.label)}</strong> 납입원금 ${money(f.capital)} · 최종자산 ${money(f.metrics.final)} · 손익 ${money(f.metrics.profit)} · MDD ${pct(f.metrics.mdd)} · 비용 ${money(f.totalCost)}</p>`).join('')}</details></section>`;
  }
  const usage=result.usage||result.ai?.usage;
  if(usage)html+=`<details class="compact-help"><summary>AI 처리 기록</summary><p class="field-note">수신한 API 응답 ${esc(usage.calls)}회 · 입력 ${esc(usage.inputTokens)} / 출력 ${esc(usage.outputTokens)} 토큰. 응답을 받지 못한 요청의 비용은 포함되지 않을 수 있습니다.</p></details>`;
  host.innerHTML=html;
 }
 function mountAfter(anchor,result){
  if(!anchor)return;
  let host=anchor.querySelector(':scope > .analysis-reports');
  if(!host){host=document.createElement('div');host.className='analysis-reports';anchor.append(host);}
  mount(host,result);
 }
 function evidenceForm(form){
  const box=form.querySelector('#meeting-options');if(!box)return;
  const list=box.querySelector('[data-evidence-list]');
  const button=box.querySelector('[data-add-evidence]');
  let count=0;
  button.onclick=()=>{
   if(list.children.length>=5)return;
   const id=++count, row=document.createElement('fieldset');row.className='evidence-row';
   row.innerHTML=`<legend>기업·뉴스 자료 ${id}</legend><div class="four-fields"><label>종목 코드<input data-field="symbol" maxlength="30" required placeholder="AAPL"></label><label>발행일<input data-field="publishedAt" type="date" required></label><label>제목<input data-field="title" maxlength="200" required></label><label>원문 주소<input data-field="url" type="url" placeholder="https://…" maxlength="1500" required></label></div><label>원문 발췌<textarea data-field="excerpt" rows="3" maxlength="3000" required></textarea></label><button type="button" class="button secondary small" data-remove-evidence>자료 삭제</button>`;
   row.querySelector('[data-remove-evidence]').onclick=()=>{row.remove();button.disabled=list.children.length>=5;};
   list.append(row);button.disabled=list.children.length>=5;
  };
  const update=()=>{const active=form.elements.execution.value==='meeting';box.hidden=!active;list.querySelectorAll('input,textarea').forEach(x=>x.disabled=!active);};
  form.elements.execution.addEventListener('change',update);update();
 }
 function evidence(form){return form.elements.execution.value!=='meeting'?[]:[...form.querySelectorAll('.evidence-row')].map(row=>Object.fromEntries([...row.querySelectorAll('[data-field]')].map(x=>[x.dataset.field,x.value.trim()])));}
 window.FinvestigeReports={mount,mountAfter,evidenceForm,evidence};
})();
