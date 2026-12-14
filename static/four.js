'use strict';
(async()=>{
const A=window.FolioAccount,$=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>Math.round(n).toLocaleString('ko-KR')+'원',pct=n=>n==null?'계산 불가':(n*100).toFixed(2)+'%';
await A.ready;A.header();const gate=html=>{$('#four-gate').hidden=false;$('#four-gate').innerHTML=html;};
if(!A.user()){gate('<h2>로그인 후 분석을 시작하세요.</h2><a class="button primary" href="/login">구글 로그인</a>');return;}
const who=A.user().id;
async function guard(){await A.refresh();if(A.user()?.id!==who){location.reload();throw Error('계정이 변경되었습니다.');}}
function render(result){
 if(result.kind!=='four')throw Error('네 가지 방식의 분석 결과가 아닙니다.');
 const rows=result.results;$('#four-results').hidden=false;
 const headers=['최종자산','총 납입원금','투자 손익','납입원금 대비 손익률','시간가중수익률','연환산 시간가중수익률','최대낙폭 (TWR)','연 변동성','샤프 (무위험 0%)','매매·환전 비용'];
 const values=m=>[money(m.final),money(m.contributed),money(m.profit),pct(m.simpleReturn),pct(m.twr),pct(m.cagr),pct(m.mdd),pct(m.volatility),m.sharpe==null?'계산 불가':m.sharpe.toFixed(2),money(m.cost)];
 const palette=['#3d63ed','#9373d5','#37a391','#d49a42'];const all=rows.flatMap(r=>r.points.map(p=>p.value)),low=Math.min(...all),high=Math.max(...all);const span=high-low||1;
 const chart=rows.map((r,i)=>'<polyline fill="none" stroke="'+palette[i]+'" stroke-width="2.5" points="'+r.points.map((p,k)=>(45+k/Math.max(1,r.points.length-1)*810).toFixed(1)+','+(235-(p.value-low)/span*205).toFixed(1)).join(' ')+'"/>').join('');
 $('#four-results').innerHTML=`<div class="page-heading"><div><span class="eyebrow">YOUR COMPARISON</span><h2>네 가지 방식의 실제 과거 결과</h2><p>${esc(result.ai.message)}</p><p>선택 구간 ${esc(result.training.start)} ~ ${esc(result.training.end)} · 평가 구간 ${esc(result.config.start)} ~ ${esc(result.config.end)} · 계정에 저장됨</p></div></div>
 ${result.assetDiscovery?`<section class="panel"><h3>AI가 선정한 후보 자산</h3><p>${esc(result.assetDiscovery.summary)}</p><ul>${result.assetDiscovery.assets.map(a=>`<li><strong>${esc(a.name)} · ${esc(a.symbol)}</strong><p>${esc(a.reason)}</p></li>`).join('')}</ul><details><summary>선정 범위·한계</summary><p>${esc(result.assetDiscovery.limitation)}</p></details></section>`:''}
 <div class="panel"><h3>원화 총자산 추이</h3><p>상단 ${money(high)} · 하단 ${money(low)} · 월 납입에 따른 증가가 포함됩니다.</p><svg class="four-chart" viewBox="0 0 900 270" role="img" aria-label="네 가지 전략 원화 자산 추이"><path d="M45 20V240H860" fill="none" stroke="#cbd5eb"/>${chart}<text x="45" y="260" font-size="12">${esc(result.config.start)}</text><text x="780" y="260" font-size="12">${esc(result.config.end)}</text></svg><p>${rows.map((r,i)=>`<span style="color:${palette[i]}">● ${esc(r.label)}</span>`).join(' · ')}</p></div>
 <div class="four-cards">${rows.map(r=>`<article class="panel"><h2>${esc(r.label)}</h2><p>${r.installment?'초기자금 월별 균등 분할':'초기자금 첫 거래 가능 종가에 매수'} · 추가 납입은 동일 일정</p><dl class="four-metrics"><div><dt>최종 자산</dt><dd>${money(r.metrics.final)}</dd></div><div><dt>투자 손익</dt><dd>${money(r.metrics.profit)}</dd></div></dl><h3>자산 구성</h3><ul>${Object.entries(r.weights).map(([s,w])=>`<li>${esc(s)} · ${(w*100).toFixed(1)}%</li>`).join('')}</ul><p>투자 목적을 반영한 선택 구간 순위점수 ${r.selection.score.toFixed(1)}점. 선택 구간 최대낙폭 ${pct(r.selection.metrics.mdd)}, 샤프 ${r.selection.metrics.sharpe==null?'계산 불가':r.selection.metrics.sharpe.toFixed(2)}.</p><details><summary>납입·매수 계획</summary><ul>${r.schedule.map(x=>`<li>${x.date}: 외부 납입 ${money(x.deposit)} / 초기자금 투자 배정 ${money(x.initialPurchase)}</li>`).join('')}</ul></details></article>`).join('')}</div>
 <div class="panel table-scroll"><table class="four-table"><thead><tr><th>지표</th>${rows.map(r=>`<th>${r.label}</th>`).join('')}</tr></thead><tbody>${headers.map((h,i)=>`<tr><th>${h}</th>${rows.map(r=>`<td>${values(r.metrics)[i]}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
 <details class="panel"><summary>계산식·비용·선택 근거·한계</summary><p>손익 = 최종자산 − 총 납입원금. 일별 수익률 r = (오늘 자산 − 오늘 외부 납입) / 전일 자산 − 1. TWR = ∏(1+r) − 1. 낙폭은 이 누적 수익률 지수의 고점 대비 하락률입니다. 변동성 = 일별 수익률 표본표준편차 × √365, 샤프 = 일평균 수익률 / 표준편차 × √365. 연환산 값은 미래 기대수익률이 아닙니다.</p><p>수익·낙폭·변동성·비용 순위를 가중합해 후보를 고릅니다. AI 사용 시 이 후보 중 하나씩을 선택하며 수치·비중은 서버 계산값입니다. 단일·분산 구성은 각 두 투자방식에서 동일하게 유지합니다. 평가 기간 성과로 후보를 다시 고르지 않습니다.</p><p>국내 매수 수수료 0.015%, 미국 0.05%, 원화→달러 환전 0.1%. 수정종가·가상 소수단위·원화 평가, 매도 및 리밸런싱 없음. 현금 이자·세금·슬리피지 제외. 현재 상장 종목 사용에 따른 생존편향이 있습니다. 데이터가 없으면 가상 가격으로 대체하지 않습니다.</p><pre>${esc(JSON.stringify(result.data,null,2))}</pre></details>`;
 window.FinUX?.chart($('#four-results .four-chart'),rows,'value','KRW',result.config.end);
 window.FinvestigeReports.mountAfter($('#four-results'),result);
}
const params=new URLSearchParams(location.search);
const resultURL=id=>'/strategy-result?saved='+encodeURIComponent(id);
if(document.body.dataset.fourResult==='true'){
 try{if(!params.get('saved'))throw Error('표시할 결과가 없습니다. 새 전략 찾기에서 분석을 실행하세요.');await guard();render(await A.request('/api/research/saved/'+encodeURIComponent(params.get('saved'))));$('#four-status').textContent='';}
 catch(e){$('#four-status').textContent=e.message;}
 return;
}
if(params.get('saved')){location.replace(resultURL(params.get('saved')));return;}
const loading=$('#four-loading');
loading.addEventListener('cancel',e=>e.preventDefault());
function progress(message,stage='data'){
 $('#four-loading-message').textContent=message;
 const active={data:'data',agents:'ai',ai:'ai',evaluation:'evaluation',summary:'summary',done:'summary'}[stage]||'data';
 document.querySelectorAll('[data-loading-stage]').forEach(li=>li.classList.toggle('active',li.dataset.loadingStage===active));
 if(!loading.open)loading.showModal();
}
$('#four-form').hidden=false;
$('#four-form').onsubmit=async e=>{e.preventDefault();const form=e.currentTarget;if(!form.reportValidity())return;$('#four-submit').disabled=true;$('#four-status').textContent='실제 데이터를 확인하고 있습니다…';
try{await guard();const raw=Object.fromEntries(new FormData(form));raw.symbols=raw.symbols.split(',').map(s=>s.trim()).filter(Boolean);if(raw.symbols.length===1)throw Error('직접 선택은 2개 이상입니다. 모두 제거하면 AI가 자동 선정합니다.');raw.kind='four';raw.reviewAI=form.elements.reviewAI.checked;raw.researchEvidence=[];progress('분석 준비 중');
 const job=await A.request('/api/recommend',raw);sessionStorage.setItem('finvestige-four-job-'+who,job.job);await poll(job.job);
}catch(e){$('#four-status').textContent=e.message;}finally{loading.close();$('#four-submit').disabled=false;}};
async function poll(id){for(;;){await guard();const job=await A.getJob(id,'finvestige-four-job-'+who);progress(job.message||'계산 중',job.stage);if(job.status==='error'){sessionStorage.removeItem('finvestige-four-job-'+who);throw Error(job.error);}if(job.status==='done'){sessionStorage.removeItem('finvestige-four-job-'+who);location.assign(resultURL(job.result.id));return;}await new Promise(r=>setTimeout(r,1500));}}
const pending=sessionStorage.getItem('finvestige-four-job-'+who);if(pending){$('#four-submit').disabled=true;progress('진행 중인 분석을 불러오는 중');try{await poll(pending);}catch(e){$('#four-status').textContent=e.message;}finally{loading.close();$('#four-submit').disabled=false;}}
})();
