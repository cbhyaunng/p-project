'use strict';
(async () => {
  const A = window.FolioAccount;
  const $ = s => document.querySelector(s);
  const $$ = s => [...document.querySelectorAll(s)];
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const shortName = name => String(name || '')
    .replace(/\s*-\s*(?:Class\s+[A-Z]\s+)?Common\s+Stock\b.*$/i, '')
    .replace(/,\s*Series\s+\d+\b.*$/i, '')
    .trim();
  const buildNameMap = holdingsList => {
    const map = new Map();
    for (const h of (holdingsList || [])) {
      if (h?.symbol) map.set(h.symbol, shortName(h.name) || h.symbol);
    }
    return map;
  };
  const labelFor = (sym, nameMap) => sym === '__CASH__' ? '현금' : (nameMap?.get(sym) || sym);
  const hasBatchim = word => {
    const s = String(word || '').trim();
    if (!s) return false;
    const ch = s[s.length - 1];
    const code = ch.charCodeAt(0);
    if (code >= 0xAC00 && code <= 0xD7A3) return (code - 0xAC00) % 28 !== 0;
    if (/[013678]/.test(ch)) return true;
    if (/[2459]/.test(ch)) return false;
    if (/[lmnrLMNR]/.test(ch)) return true;
    return false;
  };
  const fixParticle = (word, particle) => {
    const b = hasBatchim(word);
    if (particle === '은' || particle === '는') return b ? '은' : '는';
    if (particle === '이' || particle === '가') return b ? '이' : '가';
    if (particle === '을' || particle === '를') return b ? '을' : '를';
    if (particle === '과' || particle === '와') return b ? '과' : '와';
    return particle;
  };
  const humanizeMetrics = text => {
    let out = text;
    // Replace triple slash decimals like "0.185/0.419/-0.219" -> "수익률 +18.5% · 변동성 41.9% · 최대낙폭 -21.9%"
    out = out.replace(/(?<![0-9.])(-?\d+\.\d{2,4})\/(\d+\.\d{2,4})\/(-\d+\.\d{2,4})(?![0-9.%])/g, (_, r, v, m) => {
      const rp = Number(r) * 100, vp = Number(v) * 100, mp = Number(m) * 100;
      return `수익률 ${rp > 0 ? '+' : ''}${rp.toFixed(1)}% · 변동성 ${vp.toFixed(1)}% · 최대낙폭 ${mp.toFixed(1)}%`;
    });
    // Replace decimal ratios right after Korean/financial labels (when NOT already followed by %)
    const fmtDecimalPct = (valStr, signed) => {
      const n = Number(valStr);
      if (!Number.isFinite(n)) return valStr;
      const p = n * 100;
      return (signed && p > 0 ? '+' : '') + p.toFixed(1) + '%';
    };
    out = out.replace(/\bMDD1Y\b/g, '1년 최대낙폭');
    out = out.replace(/(매출\s*성장(?:률)?|성장(?:률)?|1년\s*수익률|수익률)\s+(-?\d+\.\d{2,4})(?!\s*%)/g,
      (_, lbl, num) => `${lbl} ${fmtDecimalPct(num, true)}`);
    out = out.replace(/(영업이익률|ROE|변동성|연환산\s*변동성)\s+(\d+\.\d{2,4})(?!\s*%)/g,
      (_, lbl, num) => `${lbl} ${fmtDecimalPct(num, false)}`);
    out = out.replace(/(?:MDD|최대\s*낙폭)\s*(-\d+\.\d{2,4})(?!\s*%)/g,
      (_, num) => `최대낙폭 ${fmtDecimalPct(num, false)}`);
    // Comma-separated decimal MDD list like "현대차 -0.668, 삼성전자 -0.520" when preceded by 최대낙폭
    out = out.replace(/(최대낙폭[^.\n]*?)(-\d+\.\d{3})(?!\s*%)/g, (full) =>
      full.replace(/(-\d+\.\d{3})(?!\s*%)/g, (_, n) => fmtDecimalPct(n, false))
    );
    out = out.replace(/\bKRW\s*100%/g, '원화 100%');
    return out;
  };
  const cleanText = (s, nameMap) => {
    let out = String(s ?? '')
      .replace(/\s*\[[A-Za-z_][A-Za-z0-9_.:,\-\s]*\]/g, '')
      .replace(/\s+([.,;:!?])/g, '$1')
      .replace(/[ \t]{2,}/g, ' ')
      .trim();
    if (nameMap && nameMap.size) {
      const entries = [...nameMap.entries()]
        .filter(([sym, nm]) => sym && sym.length >= 2 && nm && nm !== sym)
        .sort((a, b) => b[0].length - a[0].length);
      for (const [sym, nm] of entries) {
        const escapedSym = sym.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const escapedNm = nm.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        out = out.replace(new RegExp(`${escapedNm}\\s*\\(${escapedSym}\\)`, 'g'), nm);
        // Replace ticker + optional Korean particle, correcting particle by final syllable batchim
        out = out.replace(
          new RegExp(`(?<![A-Za-z0-9.])${escapedSym}(?![A-Za-z0-9.])([은는이가을를과와])?(?![가-힣])`, 'g'),
          (_, particle) => particle ? nm + fixParticle(nm, particle) : nm
        );
      }
    }
    return humanizeMetrics(out);
  };
  const escClean = (s, nameMap) => esc(cleanText(s, nameMap));
  const splitSentences = text => {
    const clean = String(text || '').trim();
    if (!clean) return [];
    // Split on sentence-ending punctuation followed by whitespace (avoiding decimals & Inc./Corp.)
    const parts = clean.split(/(?<!\bInc|\bCorp|\bCo|\bLtd|\bvs|\bNo|\d)\.(?:\s+)(?=[가-힣A-Za-z0-9("'])/);
    return parts.map((p, idx) => {
      const t = p.trim();
      if (!t) return '';
      return (idx < parts.length - 1 && !/[.!?]$/.test(t)) ? t + '.' : t;
    }).filter(Boolean);
  };
  const renderBulletsHtml = (s, nameMap) => {
    const txt = cleanText(s, nameMap);
    const items = splitSentences(txt);
    if (items.length <= 1) return `<p class="pf-prose">${esc(txt)}</p>`;
    return `<ul class="pf-bullet-list">${items.map(line => `<li>${esc(line)}</li>`).join('')}</ul>`;
  };
  const money = n => n == null ? '—' : Math.round(n).toLocaleString('ko-KR') + '원';
  const pct = n => n == null ? '—' : (n * 100).toFixed(2) + '%';
  const pctHtml = n => n == null ? '—' : `<span class="${n > 0 ? 'num-up' : n < 0 ? 'num-down' : 'num'}">${n > 0 ? '+' : ''}${(n * 100).toFixed(2)}%</span>`;
  const priorityLabel = { high: '높음', medium: '보통', low: '낮음' };
  const statusBadge = s => s === 'completed' ? ''
    : s === 'omitted' ? '<span class="pf-badge warn">생략됨</span>'
    : s === 'capped' ? '<span class="pf-badge warn">한도 도달</span>'
    : '<span class="pf-badge fail">실패</span>';

  await A.ready;
  A.header();
  if (!A.user()) {
    $('#pf-gate').hidden = false;
    $('#pf-gate').innerHTML = '<h2>로그인 후 AI 포트폴리오 진단을 시작하세요.</h2><p>진단 결과는 계정별로 안전하게 저장되며 다른 사용자와 세션이 격리됩니다.</p><a class="button primary" href="/login">구글 로그인</a>';
    return;
  }

  const who = A.user().id;
  const storageKey = 'finvestige-portfolio-job-' + who;
  let holdings = []; // [{symbol, name, market, currency, type, quantity, avgPrice}]
  let searchItems = [], searchSeq = 0, searchTimer = null, marketFilter = '';
  let lastResult = null;

  const VIRTUAL_PRESETS = {
    balanced_kr_us: {
      label: '한국·미국 혼합형',
      holdings: [
        { symbol: '005930.KS', name: '삼성전자', market: 'KR', currency: 'KRW', type: '주식', quantity: '15', avgPrice: '68000' },
        { symbol: 'AAPL', name: 'Apple · 애플', market: 'US', currency: 'USD', type: '주식', quantity: '5', avgPrice: '195' },
        { symbol: 'SPY', name: 'SPDR S&P 500 ETF', market: 'US', currency: 'USD', type: 'ETF', quantity: '3', avgPrice: '' },
      ],
      cashKRW: '1000000', cashUSD: '300',
    },
    us_tech_focus: {
      label: '미국 기술주 집중형 (5종목)',
      holdings: [
        { symbol: 'NVDA', name: 'NVIDIA · 엔비디아', market: 'US', currency: 'USD', type: '주식', quantity: '12', avgPrice: '110' },
        { symbol: 'AAPL', name: 'Apple · 애플', market: 'US', currency: 'USD', type: '주식', quantity: '8', avgPrice: '190' },
        { symbol: 'MSFT', name: 'Microsoft · 마이크로소프트', market: 'US', currency: 'USD', type: '주식', quantity: '4', avgPrice: '' },
        { symbol: 'GOOGL', name: 'Alphabet · 알파벳', market: 'US', currency: 'USD', type: '주식', quantity: '6', avgPrice: '165' },
        { symbol: 'AMZN', name: 'Amazon · 아마존', market: 'US', currency: 'USD', type: '주식', quantity: '5', avgPrice: '185' },
      ],
      cashKRW: '500000', cashUSD: '0',
    },
    kr_core_etf: {
      label: '국내 대형주·ETF 분산형 (7종목)',
      holdings: [
        { symbol: '005930.KS', name: '삼성전자', market: 'KR', currency: 'KRW', type: '주식', quantity: '20', avgPrice: '71000' },
        { symbol: '000660.KS', name: 'SK하이닉스', market: 'KR', currency: 'KRW', type: '주식', quantity: '6', avgPrice: '180000' },
        { symbol: '069500.KS', name: 'KODEX 200', market: 'KR', currency: 'KRW', type: 'ETF', quantity: '30', avgPrice: '' },
        { symbol: '035420.KS', name: 'NAVER', market: 'KR', currency: 'KRW', type: '주식', quantity: '5', avgPrice: '190000' },
        { symbol: '005380.KS', name: '현대차', market: 'KR', currency: 'KRW', type: '주식', quantity: '4', avgPrice: '230000' },
        { symbol: '105560.KS', name: 'KB금융', market: 'KR', currency: 'KRW', type: '주식', quantity: '10', avgPrice: '82000' },
        { symbol: '360750.KS', name: 'TIGER 미국S&P500', market: 'KR', currency: 'KRW', type: 'ETF', quantity: '40', avgPrice: '' },
      ],
      cashKRW: '2000000', cashUSD: '0',
    },
  };

  function applyPreset(key) {
    const p = VIRTUAL_PRESETS[key];
    if (!p || $('#pf-submit').disabled) return;
    const form = $('#pf-form');
    const filled = holdings.length || Number(form.elements.cashKRW.value) || Number(form.elements.cashUSD.value);
    if (filled && !window.confirm('입력한 보유 종목과 현금을 예시 데이터로 바꿀까요?')) return;
    $('#pf-results').hidden = true;
    holdings = p.holdings.map(h => ({ ...h }));
    form.elements.cashKRW.value = p.cashKRW;
    form.elements.cashUSD.value = p.cashUSD;
    window.FinUX?.expandForm?.(form);
    window.FinUX?.refreshHints?.();
    renderHoldings();
    $('#pf-dup-note').textContent = `${p.label} 예시를 넣었습니다. 수량과 현금을 확인한 뒤 진단을 시작하세요.`;
    $('#pf-status').textContent = '';
  }

  function clearForm() {
    const form = $('#pf-form');
    holdings = [];
    form.reset();
    renderHoldings();
    $('#pf-dup-note').textContent = '입력한 보유 종목과 현금을 초기화했습니다.';
    $('#pf-status').textContent = '';
  }

  async function guard() {
    await A.refresh();
    if (A.user()?.id !== who) { location.reload(); throw Error('계정이 변경되었습니다.'); }
  }

  // Check OpenAI readiness; only show banner if attention is required
  try {
    const st = await A.request('/api/portfolio/status');
    const banner = $('#ta-status-banner');
    if (st.pinnedVersion && !st.engine) {
      banner.hidden = false;
      banner.className = 'pf-banner warn';
      banner.textContent = '서버가 이전 진단 방식을 사용하고 있습니다. 서버를 재시작하고 새로고침하면 전문 분석 4개를 실행할 수 있습니다.';
      $('#pf-run-ai').defaultChecked = $('#pf-run-ai').checked = false;
      $('#pf-run-ai').disabled = true;
    } else if (!st.ready) {
      banner.hidden = false;
      banner.className = 'pf-banner warn';
      banner.innerHTML = `<strong>AI 진단 연동 확인 필요</strong><br>${(st.issues || []).map(esc).join('<br>')}<br><small>‘AI 멀티에이전트 진단 포함’ 체크를 해제하면 보유 현황과 위험 지표만 확인할 수 있습니다.</small>`;
    } else {
      banner.hidden = true;
    }
  } catch {}

  function renderHoldings() {
    const root = $('#pf-holdings');
    $('#candidate-dialog-count').textContent = `${holdings.length} / 10 보유`;
    if (!holdings.length) {
      root.innerHTML = '<p class="field-note">아직 추가된 보유 종목이 없습니다. 아래 ‘종목 검색해서 추가’ 버튼을 눌러 종목을 선택하세요.</p>';
      return;
    }
    root.innerHTML = holdings.map((h, i) => `
      <div class="pf-row" data-idx="${i}">
        <div class="pf-asset-meta">
          <strong>${esc(h.name || h.symbol)}</strong>
          <small>${esc(h.symbol)} · ${h.market === 'KR' ? '한국 상장' : '미국 상장'} · ${esc(h.type || '유형 확인 전')}</small>
        </div>
        <label>보유 수량 (소수 가능)
          <input type="number" data-field="quantity" min="0.000001" step="any" value="${esc(h.quantity)}" required>
        </label>
        <label>평균 매수가 (${h.currency === 'USD' ? 'USD' : '원'} · 선택)
          <input type="number" data-field="avgPrice" min="0.000001" step="any" value="${esc(h.avgPrice ?? '')}" placeholder="미입력 가능">
        </label>
        <button type="button" class="button secondary small" data-remove="${i}">삭제</button>
      </div>
    `).join('');
    root.querySelectorAll('.pf-row').forEach(row => {
      const i = Number(row.dataset.idx);
      row.querySelector('[data-field="quantity"]').oninput = e => { holdings[i].quantity = e.target.value; };
      row.querySelector('[data-field="avgPrice"]').oninput = e => { holdings[i].avgPrice = e.target.value; };
      row.querySelector('[data-remove]').onclick = () => { holdings.splice(i, 1); renderHoldings(); };
    });
  }

  // Reuse existing /api/search modal for Korean & US stocks/ETFs
  const dialog = $('#candidate-dialog');
  const query = $('#candidate-query'), resultsEl = $('#candidate-results'), notice = $('#candidate-notice');
  function renderSearch() {
    resultsEl.replaceChildren();
    searchItems.forEach(a => {
      const existing = holdings.find(x => x.symbol === a.symbol);
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'candidate-row';
      b.innerHTML = `<span class="candidate-badge">${esc((a.type || '').includes('ETF') ? 'ETF' : a.market)}</span><span class="candidate-info"><strong>${esc(a.name)}</strong><small>${esc(a.symbol)} · ${a.market === 'KR' ? '한국' : '미국'} · ${esc(a.type || '유형 확인 전')}</small></span><span class="candidate-plus">${existing ? '+1' : '＋'}</span>`;
      b.disabled = !existing && holdings.length >= 10;
      b.onclick = () => {
        if (existing) {
          existing.quantity = String(Number(existing.quantity || 0) + 1);
          $('#pf-dup-note').textContent = `${a.name} (${a.symbol})은(는) 이미 보유 목록에 있어 기존 행의 수량을 1 증가시켜 합쳤습니다.`;
        } else if (holdings.length < 10) {
          holdings.push({ symbol: a.symbol, name: a.name, market: a.market, currency: a.currency || (a.market === 'KR' ? 'KRW' : 'USD'), type: a.type, quantity: '1', avgPrice: '' });
          $('#pf-dup-note').textContent = '';
        }
        renderHoldings();
        renderSearch();
      };
      resultsEl.append(b);
    });
  }
  async function runSearch(seq) {
    notice.textContent = '종목을 검색하고 있습니다.'; searchItems = []; renderSearch();
    try {
      const resp = await fetch('/api/search?' + new URLSearchParams({ q: query.value.trim(), market: marketFilter, mode: 'live' }));
      if (!resp.ok) throw Error('종목 검색에 실패했습니다.');
      const data = await resp.json();
      if (seq !== searchSeq) return;
      searchItems = data.items || [];
      $('#candidate-coverage').textContent = data.notice || '수집된 한국·미국 종목 목록을 검색합니다.';
      notice.textContent = searchItems.length ? `검색 결과 ${searchItems.length}개 · 클릭해 추가 (중복 시 수량 합산)` : '검색 결과가 없습니다.';
      renderSearch();
    } catch (e) { if (seq === searchSeq) notice.textContent = e.message; }
  }
  query.addEventListener('input', () => { clearTimeout(searchTimer); const seq = ++searchSeq; searchTimer = setTimeout(() => runSearch(seq), 250); });
  $('#pf-add-asset').onclick = () => { dialog.showModal(); query.focus(); runSearch(++searchSeq); };
  $('#candidate-close').onclick = $('#candidate-done').onclick = () => dialog.close();
  dialog.addEventListener?.('click', e => { if (e.target === dialog) dialog.close(); });
  dialog.querySelectorAll('[data-candidate-market]').forEach(b => b.onclick = () => {
    marketFilter = b.dataset.candidateMarket;
    dialog.querySelectorAll('[data-candidate-market]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    clearTimeout(searchTimer); runSearch(++searchSeq);
  });

  const palette = ['#315de0','#099185','#8360c9','#c57916','#c54b73','#537cb2','#648433','#955d41','#304362','#7970a7'];
  const cashColor = '#8595ae';
  const sorted = items => items.sort((a,b) => b.w - a.w);
  function allocation(v, group) {
    const cash = v.totals.cashWeight;
    const byName = group === 'holdings';
    const items = byName
      ? v.holdings.map(h => ({label:shortName(h.name)||h.symbol, w:h.weight, value:h.valueKRW}))
      : Object.entries(v.exposures[group] || {}).map(([key,w]) => ({
          label:({KRW:'원화', USD:'미국 달러', Technology:'기술', Healthcare:'헬스케어', Financials:'금융'})[key] || key,
          w, value:v.totals.totalKRW*w
        }));
    if (cash > 0 && ['holdings','sector','listingMarket'].includes(group))
      items.push({label:'현금', w:cash, value:v.totals.cashTotalKRW});
    const rows = sorted(items.filter(r => Number.isFinite(r.w) && r.w>0));
    if (!rows.length) return '<p class="field-note">평가할 수 있는 자산이 없습니다.</p>';
    let offset = 0, index = 0;
    const segments = rows.map(r => {
      r.color = r.label==='현금' ? cashColor : palette[index++ % palette.length];
      const start = offset;
      offset += r.w*100;
      return `<circle cx="100" cy="100" r="84" pathLength="100" stroke="${r.color}" stroke-width="23" fill="none" stroke-dasharray="${r.w*100} 100" stroke-dashoffset="-${start}" transform="rotate(-90 100 100)"><title>${esc(r.label)} ${pct(r.w)}</title></circle>`;
    }).join('');
    return `<div class="pf-split">
      <div class="pf-ring"><svg viewBox="0 0 200 200" aria-hidden="true">${segments}</svg>
        <div><small>${v.valuationComplete===false?'평가 가능 금액':'총 평가금액'}</small><strong>${money(v.totals.totalKRW)}</strong></div>
      </div>
      <div class="pf-breakdown">${rows.map(r=>`<div><i class="swatch" style="background:${r.color}"></i><span>${esc(r.label)}</span><small>${money(r.value)}</small><b>${pct(r.w)}</b></div>`).join('')}</div>
    </div>${group==='listingMarket'?`<p class="field-note">${esc(v.exposures.regionNote)}</p>`:''}`;
  }

  function riskChart(v,q) {
    const rows = v.holdings.map(h=>({name:shortName(h.name)||h.symbol, ...q.perAsset?.[h.symbol]}));
    if (!rows.length) return '';
    const scale = Math.max(1,...rows.map(r=>r.volatility252 || 0));
    const meter = (x,max,type) => Number.isFinite(x)
      ? `<div class="pf-meter ${type}"><span><i style="width:${Math.min(100,Math.abs(x)*100/max)}%"></i></span>${pct(x)}</div>`
      : '<span>자료 부족</span>';
    return `<section class="panel"><h3>어떤 종목이 많이 흔들렸나요?</h3>
      <p class="field-note">최근 1년 수정종가 기준입니다. 변동성은 가격이 흔들린 정도, 최대 낙폭은 고점에서 가장 많이 떨어진 비율입니다.</p>
      <div class="pf-risk"><strong>종목</strong><strong>연환산 변동성</strong><strong>최대 낙폭</strong>
        ${rows.map(r=>`<b>${esc(r.name)}</b>${meter(r.volatility252,scale,'vol')}${meter(r.mdd1Y,1,'drop')}`).join('')}
      </div>
      ${(q.warnings||[]).map(w=>`<p class="field-note">${esc(w)}</p>`).join('')}
    </section>`;
  }

  function scenarioChart(v,weights,nameMap) {
    const current = new Map(v.holdings.map(h=>[h.symbol,h.weight*100]));
    current.set('__CASH__',v.totals.cashWeight*100);
    return `<div class="pf-target"><small>현재 비중 → AI 제안 비중</small>${Object.entries(weights).map(([symbol,target])=>{
      const now = current.get(symbol);
      if (!Number.isFinite(now) || !Number.isFinite(target)) return '';
      const delta = +(target-now).toFixed(2);
      const disp = labelFor(symbol, nameMap);
      return `<div><b title="${esc(symbol==='__CASH__'?'현금':symbol)}">${esc(disp)}</b> ${now.toFixed(2)}% → ${target.toFixed(2)}% <strong>${delta>0?'+':''}${delta.toFixed(2)}%p</strong>
        <span><i style="width:${now}%"></i></span><span><i style="width:${target}%"></i></span></div>`;
    }).join('')}</div>`;
  }

  function renderResult(data) {
    if (data.kind !== 'portfolio') throw Error('포트폴리오 진단 결과가 아닙니다.');
    lastResult = data;
    const v = data.valuation, q = data.quant, ta = data.tradingAgents, adv = ta?.advice;
    const nameMap = buildNameMap(v.holdings);
    const fmt = s => escClean(s, nameMap);
    const largest = [...v.holdings].sort((a,b)=>b.weight-a.weight)[0];
    const groups = {holdings:'종목', currency:'통화', listingMarket:'상장 시장', assetClass:'자산군', sector:'업종'};
    const agents = ta?.agents || [];
    const limited = {news:'뉴스', financial:'재무 자료', highestPairs:'상관관계 상위 쌍', metrics:'정량 지표', exposures:'노출 비중', correlations:'전체 상관행렬'};
    const done = agents.filter(a=>a.status==='completed').length;
    const partial = v.valuationComplete===false || v.missingPrices.length>0;
    const topRisk = [...(adv?.risksPriorities||[])].sort((a,b)=>['high','medium','low'].indexOf(a.priority)-['high','medium','low'].indexOf(b.priority))[0];

    const missingHtml = v.missingPrices.length
      ? `<div class="pf-banner err"><strong>가격·환율 누락 종목 (${v.missingPrices.length}건)</strong><br>누락 종목은 0원 처리하지 않았으며 전체 목표 비중 제안을 제한했습니다.<ul>${v.missingPrices.map(m => `<li>${esc(m.symbol)}: ${esc(m.reason)}</li>`).join('')}</ul></div>`
      : '';

    const taErrorHtml = (ta && ta.status !== 'completed' && ta.status !== 'disabled')
      ? `<div class="pf-banner warn"><strong>${ta.status==='partial'?'AI 진단 일부 완료':'AI 진단 미완료'}</strong><br>${esc(ta.error || '일부 또는 전체 에이전트 실행을 완료하지 못했습니다. 정량 현황 결과는 아래에 보존했습니다.')}</div>`
      : '';

    const weightWarnHtml = (adv && adv.weightWarnings && adv.weightWarnings.length)
      ? `<div class="pf-banner warn">${adv.weightWarnings.map(esc).join('<br>')}</div>`
      : '';

    const corrSyms = Object.keys(q.correlations || {});
    const corrTable = corrSyms.length >= 2
      ? `<div class="table-scroll"><table class="four-table"><thead><tr><th>종목</th>${corrSyms.map(s => `<th title="${esc(s)}">${esc(labelFor(s, nameMap))}</th>`).join('')}</tr></thead><tbody>${corrSyms.map(a => `<tr><th title="${esc(a)}">${esc(labelFor(a, nameMap))}</th>${corrSyms.map(b => `<td style="background:${a===b?'#f3f5fa':q.correlations[a][b]==null?'transparent':`rgba(${q.correlations[a][b]<0?'238,145,44':'55,111,230'},${Math.abs(q.correlations[a][b])*0.38})`}">${q.correlations[a][b] == null ? '표본 부족' : q.correlations[a][b].toFixed(2)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
      : '<p class="field-note">상관관계 계산에는 최근 1년 과거 가격이 확보된 2개 이상 종목이 필요합니다.</p>';

    const section = $('#pf-results');
    const pfSummary = `보유 ${(v.holdings || []).map(h => labelFor(h.symbol, nameMap)).slice(0, 4).join(', ') || ((data.config?.holdings?.length || 0) + '종목')} · 총평가 ${money(v.totals?.totalKRW)}`;
    window.FinUX?.collapseForm?.($('#pf-form'), pfSummary);
    section.hidden = false;
    section.innerHTML = `
      <div class="page-heading">
        <div>
          <h2>포트폴리오 진단 결과</h2>
          <p>기준 시각 ${esc(new Date(v.asOf).toLocaleString('ko-KR'))}${v.fx ? ` · 환율 ${v.fx.rate.toFixed(2)}원/USD (${esc(v.fx.asOf)}, ${esc(v.fx.source)})` : ''}</p>
        </div>
        <div class="pf-actions">
          <button type="button" class="button secondary" id="pf-edit">조건 수정</button>
          <button type="button" class="button secondary" id="pf-export">결과 다운로드</button>
        </div>
      </div>

      ${missingHtml}
      ${taErrorHtml}
      ${weightWarnHtml}

      <section class="panel pf-overview">
        <h3>한눈에 보는 자산 구성</h3>
        <p class="pf-lead">${partial?'평가할 수 있는 자산만 기준으로 계산했습니다. ':''}${largest?`보유 종목 중 <b>${esc(labelFor(largest.symbol, nameMap))}</b> 비중이 <b>${pct(largest.weight)}</b>로 가장 큽니다.`:''} ${v.totals.totalKRW>0?`현금은 <b>${pct(v.totals.cashWeight)}</b>입니다.`:''}</p>
        <div class="pf-switch" role="group" aria-label="자산 구성 기준">${Object.entries(groups).map(([key,label])=>`<button type="button" data-group="${key}" aria-pressed="${key==='holdings'}">${label}</button>`).join('')}</div>
        <div id="pf-allocation" aria-live="polite">${allocation(v,'holdings')}</div>
        <div class="pf-stats"><div>투자 자산<b>${money(v.totals.holdingsKRW)}</b></div><div>현금 환산액<b>${money(v.totals.cashTotalKRW)}</b></div><div>평가한 종목<b>${v.totals.valuedCount} / ${v.totals.holdingCount}개</b></div></div>
        ${topRisk?`<div class="pf-focus"><strong>AI가 짚은 핵심 위험 · ${fmt(topRisk.title)}</strong><p>${fmt(topRisk.detail)}</p></div>`:''}
        ${adv?`<div class="pf-summary-box"><h4>AI 종합 의견</h4>${renderBulletsHtml(adv.summary, nameMap)}</div>`:''}
        ${agents.length && ta.status!=='disabled'?`<p class="field-note">전문 분석 ${done}/${agents.length}개 완료${done<agents.length?' · 생략되거나 실패한 영역은 아래에서 확인할 수 있습니다.':''}</p>`:''}
        <details><summary>종목별 평가금액과 손익 보기</summary>
          <p class="field-note">현금을 한 자산으로 포함한 유효 자산 수는 ${v.concentration.effectiveHoldings.toFixed(2)}개입니다. 비중이 고르게 분산될수록 커집니다.</p>
        <div class="table-scroll">
          <table class="four-table">
            <thead><tr><th>종목</th><th>상장/유형</th><th>수량</th><th>현재가 (비수정)</th><th>기준일</th><th>평가금액 (원)</th><th>비중</th><th>평균 매수가</th><th>단순 손익률</th></tr></thead>
            <tbody>
              ${v.holdings.map(h => `<tr><th>${esc(labelFor(h.symbol, nameMap))} <small class="muted-inline">(${esc(h.symbol)})</small></th><td>${esc(h.listingLabel)} · ${esc(h.assetClass)}</td><td>${h.quantity}</td><td>${h.currency === 'USD' ? '$' + h.currentPrice.toFixed(2) : money(h.currentPrice)}</td><td>${esc(h.priceAsOf)}</td><td>${money(h.valueKRW)}</td><td>${pct(h.weight)}</td><td>${h.avgPrice == null ? '미입력' : (h.currency === 'USD' ? '$' + h.avgPrice.toFixed(2) : money(h.avgPrice))}</td><td>${h.pnlRate == null ? '미표시' : pctHtml(h.pnlRate)}</td></tr>`).join('')}
            </tbody>
          </table>
        </div>
        </details>
      </section>
      ${riskChart(v,q)}
      ${corrSyms.length>=2?`<section class="panel pf-corr"><h3>함께 움직인 종목</h3>
        <p class="field-note">최근 1년 일별 수익률 기준입니다. 파란색은 같은 방향(+1), 주황색은 반대 방향(−1)에 가까울수록 진해집니다. 0에 가까우면 뚜렷한 선형 관계가 없습니다.</p>
        ${corrTable}
        ${q.highCorrelationPairs?.length?`<p>상관계수 0.75 이상 · ${q.highCorrelationPairs.map(p=>p.pair.map(s=>esc(labelFor(s, nameMap))).join(' · ')+' ('+p.correlation+')').join(', ')}</p>`:''}
      </section>`:`<p class="field-note">두 종목 이상의 과거 가격이 있어야 상관관계를 비교할 수 있습니다.</p>`}
      ${adv ? `
      <div class="pf-grid-2">
        <section class="panel pf-list-panel">
          <h3>강점</h3>
          <ul class="pf-clean-list">${adv.strengths.length ? adv.strengths.map(s => `<li>${fmt(s)}</li>`).join('') : '<li>제시된 강점 항목이 없습니다.</li>'}</ul>
        </section>
        <section class="panel pf-list-panel">
          <h3>주요 위험 및 개선 우선순위</h3>
          <ul class="pf-priority-list">${adv.risksPriorities.length ? adv.risksPriorities.map(r => `<li><div class="pf-priority-head"><span class="pf-badge ${r.priority === 'high' ? 'fail' : r.priority === 'medium' ? 'warn' : 'ok'}">${esc(priorityLabel[r.priority] || r.priority)}</span><strong>${fmt(r.title)}</strong></div><p>${fmt(r.detail)}</p></li>`).join('') : '<li>제시된 위험 항목이 없습니다.</li>'}</ul>
        </section>
      </div>
      <!-- 종목별 분석과 포트폴리오 내 역할 -->
      <section class="panel">
        <h3>종목별 평가와 포트폴리오 내 역할</h3>
        <div class="pf-grid-2">${adv.holdingReviews.length ? adv.holdingReviews.map(hr => `<article class="pf-card pf-holding-card"><div class="pf-card-head"><strong>${esc(labelFor(hr.symbol, nameMap))}</strong><small>${esc(hr.symbol)}</small></div><dl class="pf-role-list"><div><dt class="tag-pos">긍정 요인</dt><dd>${fmt(hr.positives)}</dd></div><div><dt class="tag-risk">위험 요인</dt><dd>${fmt(hr.risks)}</dd></div><div><dt class="tag-role">포트폴리오 역할</dt><dd>${fmt(hr.portfolioRole)}</dd></div></dl></article>`).join('') : '<p class="field-note">종목별 상세 평가가 없습니다.</p>'}</div>
      </section>` : ''}

      <!-- 에이전트별 최종 분석 요약 · 근거 · 의견 차이 -->
      <section class="panel" ${ta.status==='disabled'?'hidden':''}>
        <div class="pf-section-head">
          <h3>영역별 분석 요약</h3>
          <span class="pf-engine-note">${ta.engine?.name==='Finvestige'?'기업 · 정량 · 거시경제 · 위험 4개 관점 독립 분석':'저장된 이전 실행 결과'}</span>
        </div>
        <div class="pf-grid-2">
          ${(ta.agents || []).map(ag => `<article class="pf-card pf-agent-card"><div class="pf-card-head"><strong>${esc(ag.label)}</strong>${statusBadge(ag.status)}</div>${renderBulletsHtml(ag.summary || ag.error || '요약 없음', nameMap)}${ag.omittedForLength?.length?`<small class="pf-omitted-note">입력 한도로 제외한 자료 · ${ag.omittedForLength.map(k=>esc(limited[k]||k)).join(', ')}</small>`:''}</article>`).join('')}
        </div>
        ${ta.engine?.name==='Finvestige' && ['partial','failed'].includes(ta.status)?`
          <p class="field-note">처음 진단한 시점의 자료와 완료된 분석을 재사용합니다. 새 의견이 있으면 종합 분석도 다시 작성합니다.</p>
          <button type="button" class="button secondary" id="pf-retry">${ta.retryRoles?.length?'실패한 전문 분석 재시도':'종합 분석만 재시도'}</button>
          <p id="pf-retry-note" role="status"></p>`:''}
        ${(adv?.agreements?.length || adv?.disagreements?.length) ? `
        <div class="pf-consensus-grid">
          ${adv?.agreements?.length ? `<div class="pf-consensus-box agree"><h4>의견이 일치하는 지점</h4><ul class="pf-bullet-list">${adv.agreements.map(d => `<li>${fmt(d)}</li>`).join('')}</ul></div>` : ''}
          ${adv?.disagreements?.length ? `<div class="pf-consensus-box disagree"><h4>의견이 엇갈리는 지점</h4><ul class="pf-bullet-list">${adv.disagreements.map(d => `<li>${fmt(d)}</li>`).join('')}</ul></div>` : ''}
        </div>` : ''}
        ${ta.sources && ta.sources.length ? `<details><summary>참고 출처 (${ta.sources.length}건)</summary><ul>${ta.sources.map(s => `<li>${esc(typeof s === 'string' ? s : (s.title || s.name || s.url || JSON.stringify(s)))}</li>`).join('')}</ul></details>` : ''}
      </section>

      <!-- 개선 시나리오 -->
      ${adv && adv.scenarios && adv.scenarios.length ? `
      <section class="panel">
        <h3>개선 시나리오 비교</h3>
        <div class="pf-grid-2">
          ${adv.scenarios.map(sc => `<article class="pf-card pf-scenario-card">
            <div class="pf-card-head"><strong>${fmt(sc.title)}</strong></div>
            <dl class="pf-role-list">
              <div><dt class="tag-role">변경 이유</dt><dd>${fmt(sc.rationale)}</dd></div>
              <div><dt class="tag-risk">고려할 단점</dt><dd>${fmt(sc.tradeoffs)}</dd></div>
            </dl>
            ${sc.targetWeights && !partial ? scenarioChart(v,sc.targetWeights,nameMap) : `<p class="field-note">${sc.weightsRejected ? '목표 비중 검증 실패 또는 가격 누락으로 제안 비중을 제한했습니다.' : '별도 목표 비중 변경 없음'}</p>`}
          </article>`).join('')}
        </div>
      </section>` : ''}

      <details class="panel">
        <summary>뉴스·재무 출처와 자료 한계</summary>
        ${(data.supplementarySummary?.coverage||[]).map(row=>`<p class="field-note">${esc(labelFor(row.symbol, nameMap))} (${esc(row.symbol)}) · 재무 ${esc(row.financial||'자료 없음')} · 뉴스 ${esc(row.news)}건 ${esc(row.sources.join(' / '))}</p>`).join('')}
        <ul>${(data.limitations || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        ${data.supplementarySummary?.missing?.length ? `<p class="field-note">보충 자료 누락: ${data.supplementarySummary.missing.map(m => fmt(m)).join(' / ')}</p>` : ''}
      </details>
    `;

    const controls = section.querySelectorAll('[data-group]');
    controls.forEach(button => button.onclick = () => {
      controls.forEach(item => item.setAttribute('aria-pressed',String(item===button)));
      $('#pf-allocation').innerHTML = allocation(v,button.dataset.group);
    });
    const retry = $('#pf-retry');
    if (retry) retry.onclick = async () => {
      const note = $('#pf-retry-note');
      if ($('#pf-submit').disabled) return;
      retry.disabled = $('#pf-submit').disabled = true;
      note.textContent = '저장한 자료로 분석을 다시 요청하고 있습니다.';
      try {
        await guard();
        const job = await A.request('/api/recommend', {kind:'portfolio',retryId:data.id});
        try { sessionStorage.setItem(storageKey, job.job); } catch {}
        await poll(job.job);
      } catch (err) {
        note.textContent = err.message;
      } finally {
        retry.disabled = $('#pf-submit').disabled = false;
        window.FinUX?.job(null);
      }
    };
    section.scrollIntoView({block:'start'});
    if ($('#pf-edit')) $('#pf-edit').onclick = () => {
      window.FinUX?.expandForm?.($('#pf-form'));
      $('#pf-form').scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    };
    $('#pf-export').onclick = () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(lastResult, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a'); a.href = url; a.download = 'finvestige-portfolio-' + lastResult.id + '.json'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
  }

  async function poll(jobId) {
    for (;;) {
      await guard();
      const job = await A.getJob(jobId,storageKey);
      $('#pf-status').textContent = job.message || '포트폴리오를 진단하고 있습니다…';
      if ($('#pf-retry-note')) $('#pf-retry-note').textContent = $('#pf-status').textContent;
      if (job.status === 'error') { try { sessionStorage.removeItem(storageKey); } catch {} throw Error(job.error); }
      if (job.status === 'done') {
        try { sessionStorage.removeItem(storageKey); } catch {}
        renderResult(job.result);
        history.replaceState(null, '', '/portfolio-diagnosis?saved=' + encodeURIComponent(job.result.id));
        window.FinUX?.refreshRecentRuns?.();
        $('#pf-status').textContent = job.result.tradingAgents?.status==='unavailable' ? '보유 현황을 저장했습니다. AI 진단을 실행할 수 없었습니다.' : ['partial','failed'].includes(job.result.tradingAgents?.status)
          ? '결과를 저장했습니다. 미완료 분석은 영역별 요약에서 다시 요청할 수 있습니다.'
          : '포트폴리오 진단을 완료하고 계정에 저장했습니다.';
        return;
      }
      await new Promise(r => setTimeout(r, 1500));
    }
  }

  $('#pf-form').hidden = false;
  renderHoldings();
  $('#pf-load-preset').onclick = () => applyPreset($('#pf-preset-select').value);
  $('#pf-clear-form').onclick = clearForm;

  $('#pf-form').onsubmit = async e => {
    e.preventDefault();
    if (!holdings.length) { $('#pf-status').textContent = '보유 종목을 1개 이상 추가해 주세요.'; return; }
    if (!$('#pf-form').reportValidity()) return;
    $('#pf-submit').disabled = true;
    $('#pf-status').textContent = '포트폴리오 현황 계산과 진단을 시작합니다…';
    window.FinUX?.job({status:'running',stage:'data',progress:8});
    try {
      await guard();
      const fd = Object.fromEntries(new FormData($('#pf-form')));
      const payload = {
        kind: 'portfolio',
        holdings: holdings.map(h => ({
          symbol: h.symbol,
          quantity: Number(h.quantity),
          avgPrice: h.avgPrice === '' ? null : Number(h.avgPrice),
        })),
        cashKRW: Number(fd.cashKRW || 0),
        cashUSD: Number(fd.cashUSD || 0),
        runAI: $('#pf-run-ai').checked,
      };
      const job = await A.request('/api/recommend', payload);
      try { sessionStorage.setItem(storageKey, job.job); } catch {}
      await poll(job.job);
    } catch (err) {
      $('#pf-status').textContent = err.message;
    } finally {
      window.FinUX?.job(null);
      $('#pf-submit').disabled = false;
    }
  };

  try {
    const saved = new URLSearchParams(location.search).get('saved');
    if (saved) {
      await guard();
      renderResult(await A.request('/api/research/saved/' + encodeURIComponent(saved)));
      $('#pf-status').textContent = '저장된 포트폴리오 진단 결과입니다. 재열람에는 AI를 호출하지 않습니다.';
    }
    const pending = sessionStorage.getItem(storageKey);
    if (pending) {
      $('#pf-submit').disabled = true;
      try { await poll(pending); } finally { $('#pf-submit').disabled = false; }
    }
  } catch (e) {
    $('#pf-status').textContent = e.message;
  }
})();
