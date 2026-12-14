'use strict';
(async()=>{
const A=window.FolioAccount,$=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>Math.round(n).toLocaleString('ko-KR')+'원',pct=n=>n==null?'계산 불가':(n*100).toFixed(2)+'%';
await A.ready;A.header();const gate=html=>{$('#four-gate').hidden=false;$('#four-gate').innerHTML=html;};
if(!A.user()){gate('<h2>로그인 후 분석을 시작하세요.</h2><a class="button primary" href="/login">구글 로그인</a>');return;}
const who=A.user().id;
async function guard(){await A.refresh();if(A.user()?.id!==who){location.reload();throw Error('계정이 변경되었습니다.');}}
function render(result){
 if(result.kind!=='rules')throw Error('룰베이스 분석 결과가 아닙니다.');
 const rows=result.results;$('#four-results').hidden=false;
 const palette=['#3d63ed','#9373d5','#37a391','#d49a42'];const values=rows.flatMap(r=>r.points.map(p=>p.value)),lo=Math.min(...values),hi=Math.max(...values),span=hi-lo||1;
 const lines=rows.map((r,i)=>`<polyline fill="none" stroke="${palette[i]}" stroke-width="2.5" points="${r.points.map((p,k)=>(45+810*k/Math.max(1,r.points.length-1)).toFixed(1)+','+(235-205*(p.value-lo)/span).toFixed(1)).join(' ')}"/>`).join('');
 const names=['최종자산','손익','누적수익률','CAGR','MDD','변동성','샤프 (무위험 0%)','매매·환전 비용','체결 건수'];
 const metrics=m=>[money(m.final),money(m.profit),pct(m.return),pct(m.cagr),pct(m.mdd),pct(m.volatility),m.sharpe==null?'계산 불가':m.sharpe.toFixed(2),money(m.tradeCost+m.fxCost),m.trades];
 $('#four-results').innerHTML=`<div class="page-heading"><div><h2>네 가지 규칙의 과거 성과</h2><p>${esc(result.ai.message)}</p><p>${esc(result.config.start)} ~ ${esc(result.config.end)} · 초기자금 ${money(result.config.capital)} · 계정에 저장됨</p></div></div>
 <div class="panel"><h3>원화 총자산 추이</h3><p>상단 ${money(hi)} / 하단 ${money(lo)}</p><svg class="four-chart" viewBox="0 0 900 270" role="img" aria-label="네 가지 룰베이스 전략 자산 추이"><path d="M45 20V240H860" fill="none" stroke="#cbd5eb"/>${lines}<text x="45" y="260" font-size="12">${esc(result.config.start)}</text><text x="780" y="260" font-size="12">${esc(result.config.end)}</text></svg><p>${rows.map((r,i)=>`<span style="color:${palette[i]}">● ${esc(r.label)}</span>`).join(' · ')}</p></div>
 <div class="four-cards">${rows.map(r=>`<article class="panel"><h2>${esc(r.label)}</h2><p>${esc(r.description)}</p><dl class="four-metrics"><div><dt>최종자산</dt><dd>${money(r.metrics.final)}</dd></div><div><dt>최대낙폭</dt><dd>${pct(r.metrics.mdd)}</dd></div></dl><h3>최종 구성</h3><ul>${r.holdings.map(h=>`<li>${esc(h.symbol)} · ${money(h.value)} · ${(h.value/r.metrics.final*100).toFixed(1)}%</li>`).join('')}<li>현금 · ${money(r.points.at(-1).cash)} (${(r.points.at(-1).cash/r.metrics.final*100).toFixed(1)}%)</li></ul>
 <details><summary>판단 근거·신호 (${r.signals.length}건, 처음 200건 표시)</summary><ul>${r.signals.slice(0,200).map(x=>`<li>${esc(new Date(x.timestamp*1000).toISOString())} · ${esc(x.action)}${x.symbol?' · '+esc(x.symbol):''}${x.sma!=null?' · 관측 가격 '+x.observedPrice.toFixed(2)+' / SMA '+x.sma.toFixed(2):''}${x.weights?'<br>목표 비중: '+Object.entries(x.weights).map(([s,w])=>esc(s)+' '+(w*100).toFixed(1)+'%').join(' · '):''}${x.momentum?'<br>63구간 수익률: '+Object.entries(x.momentum).map(([s,v])=>esc(s)+' '+pct(v)).join(' · '):''}${x.dailyVolatility?'<br>일 변동성: '+Object.entries(x.dailyVolatility).map(([s,v])=>esc(s)+' '+pct(v)).join(' · '):''}</li>`).join('')}</ul></details>
 <details><summary>매매 내역 (${r.trades.length}건, 처음 200건 표시)</summary><div class="table-scroll"><table class="four-table"><thead><tr><th>신호 UTC</th><th>체결 UTC</th><th>자산</th><th>매매</th><th>금액</th><th>비용</th></tr></thead><tbody>${r.trades.slice(0,200).map(t=>`<tr><td>${esc(t.signalAt)}</td><td>${esc(t.date)}</td><td>${esc(t.symbol)}</td><td>${esc(t.side)}</td><td>${money(t.amountKRW)}</td><td>${money(t.feeKRW+t.fxFeeKRW)}</td></tr>`).join('')}</tbody></table></div></details><button class="button secondary" data-export="${r.id}">전체 신호·거래 JSON 다운로드</button></article>`).join('')}</div>
 <div class="panel table-scroll"><table class="four-table"><thead><tr><th>지표</th>${rows.map(r=>`<th>${esc(r.label)}</th>`).join('')}</tr></thead><tbody>${names.map((h,i)=>`<tr><th>${h}</th>${rows.map(r=>`<td>${metrics(r.metrics)[i]}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
 <details class="panel"><summary>수식·체결 규칙·한계</summary><p>모멘텀 = P(t) / P(t−63) − 1. 역변동성 비중 = (1/max(σᵢ, 0.0001)) / Σ(1/max(σⱼ, 0.0001)). σ는 최근 60개 현지 통화 종가 수익률의 표본표준편차입니다. 동일 비중은 1/N입니다.</p><p>월별 판단은 UTC 00:00(한국 09:00)에 이미 관측된 각 시장 종가로 계산합니다. 각 자산의 관측 거래일은 다를 수 있습니다. 거래 신호와 같은 종가로 체결하지 않습니다. 매도 후 재매수 과정에 시간이 걸리므로 목표 비중과 실제 비중은 다를 수 있습니다. 남은 거래 기회가 부족하면 비중 조정을 생략합니다.</p><p>SMA는 자산별 초기 배정금을 독립 관리합니다. 미국 자산 매도대금은 달러 현금으로 남아 환율에 노출됩니다. 현금 이자·세금·슬리피지·실제 결제 지연은 제외합니다. 수정종가·가상 소수단위이며, 현재 상장 자산 사용에 따른 생존편향이 있습니다.</p><p>변동성 = 달력일 수익률 표본표준편차 × √365. 샤프 = 평균 / 표준편차 × √365 (무위험수익률 0%). 분산 0이면 계산 불가. MDD = 자산가치 / 과거 고점 − 1의 최솟값입니다. CAGR은 미래 기대수익률이 아닙니다.</p><pre>${esc(JSON.stringify(result.data,null,2))}</pre></details>`;
 window.FinUX?.chart($('#four-results .four-chart'),rows,'value','KRW',result.config.end);
 window.FinvestigeReports.mountAfter($('#four-results'),result);
 document.querySelectorAll('[data-export]').forEach(button=>button.onclick=()=>{const row=rows.find(r=>r.id===button.dataset.export),url=URL.createObjectURL(new Blob([JSON.stringify(row,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='finvestige-'+row.id+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
}
const params=new URLSearchParams(location.search);
try{if(params.has('saved')){await guard();render(await A.request('/api/research/saved/'+encodeURIComponent(params.get('saved'))));}}
catch(e){$('#four-status').textContent=e.message;}
$('#four-form').hidden=false;
$('#four-form').onsubmit=async e=>{e.preventDefault();const form=e.currentTarget;if(!form.reportValidity())return;$('#four-submit').disabled=true;$('#four-status').textContent='실제 데이터를 확인하고 있습니다…';
try{await guard();const raw=Object.fromEntries(new FormData(form));raw.symbols=raw.symbols.split(',').map(s=>s.trim()).filter(Boolean);raw.kind='rules';raw.reviewAI=form.elements.reviewAI.checked;
 const job=await A.request('/api/recommend',raw);sessionStorage.setItem('finvestige-rules-job-'+who,job.job);await poll(job.job);
}catch(e){$('#four-status').textContent=e.message;}finally{$('#four-submit').disabled=false;}};
async function poll(id){for(;;){await guard();const job=await A.getJob(id,'finvestige-rules-job-'+who);$('#four-status').textContent=job.message||'계산 중…';if(job.status==='error'){sessionStorage.removeItem('finvestige-rules-job-'+who);throw Error(job.error);}if(job.status==='done'){sessionStorage.removeItem('finvestige-rules-job-'+who);render(job.result);history.replaceState({},'', '/rule-strategies?saved='+encodeURIComponent(job.result.id));$('#four-status').textContent='분석 완료 · 마이페이지에서 다시 확인할 수 있습니다.';return;}await new Promise(r=>setTimeout(r,1500));}}
const pending=sessionStorage.getItem('finvestige-rules-job-'+who);if(pending){$('#four-submit').disabled=true;try{await poll(pending);}catch(e){$('#four-status').textContent=e.message;}finally{$('#four-submit').disabled=false;}}
})();
