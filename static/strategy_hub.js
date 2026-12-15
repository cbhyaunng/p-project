'use strict';
(async () => {
  const A = window.FolioAccount;
  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const money = n => n == null ? '—' : Math.round(n).toLocaleString('ko-KR') + '원';
  const pct = n => n == null ? '계산 불가' : (n * 100).toFixed(2) + '%';
  const pctHtml = n => n == null ? '계산 불가' : `<span class="${n > 0 ? 'num-up' : n < 0 ? 'num-down' : 'num'}">${n > 0 ? '+' : ''}${(n * 100).toFixed(2)}%</span>`;
  const catLabel = { agent: 'AI 자율', custom: '직접 설정', rules: '룰베이스', ai: 'AI 제안' };
  const statusLabel = { completed: '완료', failed: '실패', insufficient: '자료 부족' };
  const cashflowLabel = { initial_only: '초기 목돈', dca_initial: '초기자금 분할', with_monthly: '월 추가 납입 포함' };

  await A.ready;
  A.header();

  if (!A.user()) {
    $('#hub-gate').hidden = false;
    $('#hub-gate').innerHTML = '<h2>로그인 후 내 투자 전략 vs AI를 이용하세요.</h2><p>로그인하면 통합 비교 결과가 계정에 자동 저장되고 새로고침 후에도 복원됩니다.</p><a class="button primary" href="/login">구글 로그인</a>';
    return;
  }

  const who = A.user().id;
  const storageKey = 'finvestige-hub-job-' + who;
  let lastResult = null;
  let busy = false;


  async function guard() {
    await A.refresh();
    if (A.user()?.id !== who) { location.reload(); throw Error('계정이 변경되었습니다.'); }
  }

  function currentSymbols() {
    return ($('[name="symbols"]').value || '').split(',').map(s => s.trim()).filter(Boolean);
  }

  function buildPayload() {
    const form = $('#hub-form');
    const fd = Object.fromEntries(new FormData(form));
    const symbols = currentSymbols();
    return {
      kind: 'hub',
      start: fd.start, end: fd.end,
      capital: Number(fd.capital), monthly: 0,
      feeKR: Number(fd.feeKR ?? 0.015), feeUS: Number(fd.feeUS ?? 0.05),
      feeFX: Number(fd.feeFX ?? 0.1), riskFree: Number(fd.riskFree ?? 0),
      symbols,
    };
  }

  function renderResult(data) {
    if (data.kind !== 'hub') throw Error('내 투자 전략 vs AI 결과가 아닙니다.');
    lastResult = data;
    const section = $('#hub-results');
    const c = data.config || {};
    const nameMap = window.StrategyDashboard?.buildNameMap ? window.StrategyDashboard.buildNameMap(data) : {};
    const symLabels = (c.symbols || []).map(s => window.StrategyDashboard?.labelFor ? window.StrategyDashboard.labelFor(s, nameMap) : s);
    const collapseSummary = `${c.start || ''} ~ ${c.end || ''} · 초기 ${money(c.capital)} · ${symLabels.join(', ')}`;
    window.FinUX?.collapseForm?.($('#hub-form'), collapseSummary);
    if (window.StrategyDashboard) {
      window.StrategyDashboard.render(section, data, {
        weeklyApi: weekly,
        isBusy: () => busy,
        onEdit: () => {
          window.FinUX?.expandForm?.($('#hub-form'));
          $('#hub-form').scrollIntoView({ behavior: 'smooth' });
          $('#hub-status').textContent = '조건을 수정한 뒤 다시 실행할 수 있습니다.';
        },
        onResume: (id, limit) => weekly.resume(id, limit),
      });
      return;
    }
    const rows = data.results || [];
    const totalRows = data.config.weekly
      ? 1 + data.config.choices.filter(c => c !== 'agent').length + (data.config.choices.includes('agent') && !data.config.preview ? data.config.aiVariants?.length || data.config.tradeModels?.length || 1 : 0)
      : rows.length;
    const okRows = rows.filter(r => r.status === 'completed');
    const failCount = rows.filter(r => r.status === 'failed').length;
    const insuffCount = rows.filter(r => r.status === 'insufficient').length;
    const palette = ['#3d63ed', '#9373d5', '#1d9a83', '#d4842a', '#c94c72', '#4c73b8', '#68932e', '#7c5c48', '#2f4562'];

    let chartHtml = '<p class="field-note">완료된 백테스트 결과가 없어 차트를 표시할 수 없습니다.</p>';
    if (okRows.length) {
      let lo = 0, hi = 0;
      for (const r of okRows) for (const p of r.points) { lo = Math.min(lo, p.nav - 1); hi = Math.max(hi, p.nav - 1); }
      const span = hi - lo || 0.01;
      const lines = okRows.map((r, i) => `<polyline fill="none" stroke="${palette[i % palette.length]}" stroke-width="2.4" points="${r.points.map((p, k) => (45 + 810 * k / Math.max(1, r.points.length - 1)).toFixed(1) + ',' + (235 - 205 * (p.nav - 1 - lo) / span).toFixed(1)).join(' ')}"/>`).join('');
      chartHtml = `
        <p class="field-note">상단 ${pct(hi)} · 하단 ${pct(lo)} · 납입 시점 효과를 보정한 시간가중 누적수익률(TWR) 곡선</p>
        <svg class="hub-chart" viewBox="0 0 900 270" role="img" aria-label="선택 전략 통합 누적수익률 비교 그래프">
          <path d="M45 20V240H860" fill="none" stroke="#cbd5eb"/>
          ${lines}
          <text x="45" y="260" font-size="12">${esc(data.config.start)}</text>
          <text x="780" y="260" font-size="12">${esc(data.config.end)}</text>
        </svg>
        <div class="hub-legend">${okRows.map((r, i) => `<span class="hub-legend-item"><i class="swatch" style="background:${palette[i % palette.length]}"></i>[${catLabel[r.category]}] ${esc(r.label)} (${pct(r.metrics.twr)})</span>`).join('')}</div>`;
    }

    section.hidden = false;
    section.innerHTML = `
      <div class="page-heading">
        <div>
          <h2>전략 비교 결과</h2>
          <p>${esc(data.config.start)} ~ ${esc(data.config.end)} · 종목 ${data.config.symbols.map(esc).join(', ')} · 완료 ${okRows.length}/${totalRows}개${failCount ? ` · 실패 ${failCount}개` : ''}${insuffCount ? ` · 자료 부족 ${insuffCount}개` : ''}</p>
        </div>
        <div class="hub-actions">
          <button type="button" class="button secondary" id="hub-edit">조건 수정</button>
          <button type="button" class="button secondary" id="hub-export">결과 다운로드</button>
        </div>
      </div>

      ${data.fairness.mixedCashflow || data.ai.pointInTimeNote ? `<div class="hub-banner ${data.fairness.mixedCashflow ? 'warn' : ''}">
        <strong>비교 기준 안내</strong><br>
        ${esc(data.fairness.note)}
        ${data.ai.pointInTimeNote ? `<br>${esc(data.ai.pointInTimeNote)}` : ''}
      </div>` : ''}

      ${data.ai.status !== 'disabled' ? `<section class="panel"><h3>AI 제안 상태 및 근거</h3><p>${esc(data.ai.status==='failed'?'AI 제안을 준비하지 못했습니다.':data.ai.message?.split('추가 AI 호출')[0])}</p>${data.ai.training ? `<p class="field-note">선택 구간: ${esc(data.ai.training.start)} ~ ${esc(data.ai.training.end)} (평가 구간 가격 미전달)</p>` : ''}${data.ai.assetDiscovery ? `<details open><summary>AI 자동 종목 선정 사유 및 한계</summary><p>${esc(data.ai.assetDiscovery.summary)}</p><ul>${data.ai.assetDiscovery.assets.map(a => `<li><strong>${esc(a.name)} (${esc(a.symbol)})</strong>: ${esc(a.reason)}</li>`).join('')}</ul><p class="field-note">${esc(data.ai.assetDiscovery.limitation)}</p></details>` : ''}</section>` : ''}

      <section class="panel">
        <h3>누적수익률</h3>
        ${chartHtml}
      </section>

      <section class="panel">
        <h3>성과 요약</h3>
        <div class="table-scroll">
          <table class="four-table">
            <thead>
              <tr>
                <th>전략</th><th>유형</th><th>상태</th><th>납입 방식</th>
                <th>시간가중수익률(TWR)</th><th>단순 손익률</th><th>CAGR</th><th>MDD</th>
                <th>샤프</th><th>최종 평가금액</th><th>총 납입금</th><th>거래·환전 비용</th><th>체결</th>${data.config.weekly ? '<th>평균 현금</th>' : ''}
              </tr>
            </thead>
            <tbody>
              ${rows.map(r => {
                const m = r.metrics;
                const statusHtml = r.status === 'completed'
                  ? '완료'
                  : `<span class="hub-badge ${r.status === 'failed' ? 'fail' : 'insuff'}">${statusLabel[r.status] || esc(r.status)}</span>`;
                return `<tr>
                  <th>${esc(r.label)}</th>
                  <td><span class="hub-badge ${r.category}">${catLabel[r.category]}</span></td>
                  <td>${statusHtml}</td>
                  <td>${esc(cashflowLabel[r.cashflowMode] || '—')}</td>
                  <td>${m ? pctHtml(m.twr) : '—'}</td>
                  <td>${m ? pctHtml(m.simpleReturn) : '—'}</td>
                  <td>${m ? pctHtml(m.cagr) : '—'}</td>
                  <td>${m ? pctHtml(m.mdd) : '—'}</td>
                  <td>${m ? (m.sharpe == null ? '계산 불가' : m.sharpe.toFixed(2)) : '—'}</td>
                  <td>${m ? money(m.final) : '—'}</td>
                  <td>${m ? money(m.contributed) : '—'}</td>
                  <td>${m ? money(m.cost) : '—'}</td>
                  <td>${m ? m.trades + '건' : '—'}</td>
                  ${data.config.weekly ? '<td>'+pct(m.avgCash)+'</td>' : ''}
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      </section>

      <section class="hub-cards">
        ${rows.map(r => {
          const m = r.metrics;
          const statusHtml = r.status === 'completed'
            ? ''
            : ` <span class="hub-badge ${r.status === 'failed' ? 'fail' : 'insuff'}">${statusLabel[r.status] || esc(r.status)}</span>`;
          return `<article class="hub-card">
            <div class="hub-card-head">
              <h3>${esc(r.label)}</h3>
              <span><span class="hub-badge ${r.category}">${catLabel[r.category]}</span>${statusHtml}</span>
            </div>
            ${r.description ? `<p class="field-note">${esc(r.description)}</p>` : ''}
            ${r.message ? `<p class="hub-banner ${r.status === 'failed' ? 'err' : 'warn'}">${esc(r.message)}</p>` : ''}
            ${r.weights ? `<p class="field-note">구성 비중: ${Object.entries(r.weights).map(([s, w]) => `${esc(s)} ${(w * 100).toFixed(1)}%`).join(' · ')}</p>` : ''}
            ${r.selection ? `<p class="field-note">AI 선택 구간 점수 ${r.selection.score.toFixed(1)}점 · 선택 구간 MDD ${pct(r.selection.metrics.mdd)} · 샤프 ${r.selection.metrics.sharpe == null ? '계산 불가' : r.selection.metrics.sharpe.toFixed(2)}</p>` : ''}
            ${m ? `<dl class="hub-kv"><div><dt>최종 평가금액</dt><dd>${money(m.final)}</dd></div><div><dt>시간가중수익률</dt><dd>${pctHtml(m.twr)}</dd></div><div><dt>최대낙폭 (MDD)</dt><dd>${pctHtml(m.mdd)}</dd></div><div><dt>거래·환전 비용</dt><dd>${money(m.cost)}</dd></div></dl>` : ''}
            ${r.trades ? `<details><summary>거래 내역 (${r.trades.length}건, 최대 200건 표시)</summary><div class="table-scroll"><table class="four-table"><thead><tr><th>신호 시각</th><th>체결 시각</th><th>종목</th><th>매매</th><th>금액</th><th>비용</th></tr></thead><tbody>${r.trades.slice(0, 200).map(t => `<tr><td>${esc(t.signalAt)}</td><td>${esc(t.date)}</td><td>${esc(t.symbol)}</td><td>${esc(t.side)}</td><td>${money(t.amountKRW)}</td><td>${money(t.feeKRW + t.fxFeeKRW)}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
            ${r.signals && r.signals.length ? `<details><summary>매매 신호·조정 기록 (${r.signals.length}건)</summary><ul>${r.signals.slice(0, 60).map(s => `<li>${esc(s.date || s.signalAt || '')} ${esc(s.action || s.reason || s.type || JSON.stringify(s))}</li>`).join('')}</ul></details>` : ''}
          </article>`;
        }).join('')}
      </section>

      <details class="panel">
        <summary>데이터 출처 · 계산 기준 및 한계</summary>
        <p class="field-note">${esc(data.fairness.note)}</p>
        <ul>${(data.limitations || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        <details><summary>시세 출처</summary><ul>${(Array.isArray(data.data)?data.data:data.data?.checks||[]).map(x=>`<li>${esc(x.name||x.symbol)} · ${esc(x.source)} · ${esc(x.available?.start)} ~ ${esc(x.available?.end)}</li>`).join("")}</ul></details>
      </details>
    `;

    window.FinUX?.chart(section.querySelector('svg.hub-chart'),okRows,'nav',null,data.config.end);
    if (data.config.weekly) weekly.details(data, palette);
    $('#hub-edit').onclick = () => {
      $('#hub-form').scrollIntoView({ behavior: 'smooth' });
      $('#hub-status').textContent = '조건을 수정한 뒤 다시 실행할 수 있습니다.';
    };
    $('#hub-export').onclick = () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(lastResult, (key,value) => ['usage','spent','budget','remaining','pricingVersion','_owner'].includes(key) ? undefined : key==='notice' ? weekly.weeklyMessage(value) : value, 2)], { type: 'application/json' }));
      const a = document.createElement('a'); a.href = url; a.download = 'finvestige-hub-' + lastResult.id + '.json'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
  }

  function restoreFormFromSaved(cfg) {
    const form = $('#hub-form');
    if (!cfg?.weekly) return;

    ['start', 'end', 'capital', 'feeKR', 'feeUS', 'feeFX', 'riskFree'].forEach(k => {
      if (cfg[k] != null && form.elements[k]) form.elements[k].value = cfg[k];
    });
    weekly.restore(cfg);
  }

  async function poll(jobId) {
    for (;;) {
      await guard();
      const job = await A.getJob(jobId,storageKey);
      $('#hub-status').textContent = job.message?.split(' · 누적 $')[0] || '전략을 비교하고 있습니다…';
      if (job.status==='running' && job.runId) await weekly.progress(job,renderResult);
      if (job.status === 'error') {
        $('#w-stop').hidden=true;
        try { sessionStorage.removeItem(storageKey); } catch {}
        throw Error(job.error);
      }
      if (job.status === 'done') {
        $('#w-stop').hidden=true;
        try { sessionStorage.removeItem(storageKey); } catch {}
        renderResult(job.result);
        history.replaceState(null, '', '/strategy-hub?saved=' + encodeURIComponent(job.result.id));
        window.FinUX?.refreshRecentRuns?.();
        $('#hub-status').textContent = job.result.status === 'completed'
          ? '비교 결과를 저장했습니다.'
          : job.result.status==='paused' ? weekly.weeklyMessage(job.result.notice) : '비교를 완료했습니다. 일부 전략의 실패·자료 부족 상태를 확인하세요.';
        return;
      }
      await new Promise(r => setTimeout(r, 1400));
    }
  }

  const weekly = window.weeklyHub({$, $$, A, esc, money, pct, buildPayload, guard, currentSymbols, poll, storageKey,
    busy: () => busy, setBusy: value => {busy=value;}});
  $('#hub-form').hidden = false;
  $('#hub-form').onsubmit = event => event.preventDefault();
  function clearExampleNote() { $('#hub-example-note').textContent = ''; }
  $('[name="symbols"]').addEventListener('change', clearExampleNote);
  let edited = false;
  $('#hub-form').addEventListener('input', e => {
    if (e.isTrusted) {
      edited = true;
      clearExampleNote();
    }
  });
  const examples = [
    {
      button:'#hub-load-preset', assets:{'005930.KS':'삼성전자', AAPL:'Apple · 애플'},
      text:'삼성전자와 애플에 처음에 초기 자금의 30%씩 투자한다. 매주 각 종목이 직전 매수가보다 5% 이상 하락하면 초기 자금의 10%씩 종목당 최대 두 번 추가 매수한다. 평균 매수가보다 20% 이상 오르면 전량 매도하고 재진입하지 않는다.',
      rule:{initialPct:30,buy:'lastDrop',threshold:5,amount:10,maxBuys:2,sell:'avgGain',sellThreshold:20},
    },
    {
      button:'#hub-preset-kr', assets:{'005930.KS':'삼성전자','000660.KS':'SK하이닉스'},
      text:'삼성전자와 SK하이닉스에 초기 자금의 10%씩 투자한다. 4주마다 각 종목에 초기 자금의 10%씩 최대 네 번 추가 투자하고 기간 끝까지 보유한다.',
      rule:{initialPct:10,buy:'always',amount:10,maxBuys:4,everyWeeks:4},
    },
    {
      button:'#hub-preset-us', assets:{SPY:'SPDR S&P 500 ETF Trust',QQQ:'Invesco QQQ Trust'},
      text:'첫 주에는 현금을 유지한다. 이후 매주 SPY와 QQQ를 각각 확인해 종가가 60일 이동평균선보다 높으면 목표 비중 50%로 조정하고 낮으면 전량 매도한다. 재진입을 허용한다.',
      rule:{initialPct:0,buy:'above60',unit:'target',amount:50,sell:'below60',reentry:true},
    },
  ];
  for (const {button,assets,text,rule} of examples) {
    $(button).onclick = () => {
      if ($('#hub-preset-menu')) $('#hub-preset-menu').open = false;
      if (busy) return;
      if ((edited || currentSymbols().length || lastResult) &&
          !window.confirm('현재 투자 조건과 매매 규칙을 선택한 예시로 바꿀까요?')) return;
      const symbols=Object.keys(assets);
      lastResult=null;
      window.FinUX?.expandForm?.($('#hub-form'));
      $('#hub-results').hidden=true;
      $('#hub-status').textContent='';
      restoreFormFromSaved({
        weekly:true,symbols,assetNames:assets,start:'2025-01-01',end:'2025-12-31',
        capital:10000000,feeKR:0.015,feeUS:0.05,feeFX:0.1,riskFree:0,
        text,choices:['hold','sma','rsi','agent'],fresh:false,
        rules:symbols.map(symbol=>({
          symbol,threshold:0,unit:'initial',maxBuys:0,sell:'none',sellThreshold:0,
          sellPct:100,stopLoss:0,everyWeeks:1,reentry:false,...rule,
        })),
      });
      window.FinUX?.refreshHints?.();
      $('#hub-example-note').textContent='예시를 적용했습니다. AI 호출 없이 테스트하려면 ‘규칙만 비교’를 누르세요.';
    };
  }
  document.addEventListener?.('click', e => {
    const menu = $('#hub-preset-menu');
    if (menu?.open && !menu.contains?.(e.target)) menu.open = false;
  });
  document.addEventListener?.('keydown', e => {
    const menu = $('#hub-preset-menu');
    if (e.key === 'Escape' && menu?.open) menu.open = false;
  });

  try {
    const saved = new URLSearchParams(location.search).get('saved');
    if (saved) {
      await guard();
      const data = await A.request('/api/research/saved/' + encodeURIComponent(saved));
      restoreFormFromSaved(data.config);
      renderResult(data);
      $('#hub-status').textContent = '저장된 비교 결과입니다.';
    }
    const pending = sessionStorage.getItem(storageKey);
    if (pending) {
      busy = true; $('#hub-form').inert = true;
      await poll(pending);
    }
  } catch (e) {
    $('#hub-status').textContent = e.message;
  } finally {
    busy = false;
    $('#hub-form').inert = false;
  }
})();
