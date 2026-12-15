'use strict';
(() => {
  const STRATEGY_PALETTE = [
    '#2952cc', '#0f8a6d', '#7c4dff', '#d97706', '#c9355c',
    '#0284c7', '#5b7f1b', '#935116', '#475569', '#a21caf', '#007780',
  ];
  const ASSET_PALETTE = [
    '#2952cc', '#0f8a6d', '#d97706', '#7c4dff', '#0284c7',
    '#c9355c', '#5b7f1b', '#935116', '#0e7490', '#6d28d9',
  ];
  const CAT_LABEL = { agent: 'AI 자율', custom: '내 전략', rules: '전통 전략', ai: 'AI 제안' };
  const STATUS_LABEL = { completed: '완료', failed: '실패', insufficient: '자료 부족' };
  const CASHFLOW_LABEL = { initial_only: '초기 목돈', dca_initial: '초기자금 분할', with_monthly: '월 추가 납입 포함' };
  const VAL_STATUS = {
    pass: { label: '통과', cls: 'val-pass' },
    warning: { label: '주의', cls: 'val-warn' },
    fail: { label: '실패', cls: 'val-fail' },
    unverifiable: { label: '검증 불가', cls: 'val-unver' },
    not_applicable: { label: '해당 없음', cls: 'val-na' },
    limitation: { label: '검증 한계', cls: 'val-limit' },
  };
  const valBadge = st => {
    const info = VAL_STATUS[st] || { label: st || '미확인', cls: 'val-unver' };
    return `<span class="val-badge ${info.cls}">${esc(info.label)}</span>`;
  };

  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));

  const METRIC_KEY_LABELS = {
    final: '최종 평가액',
    twr: '누적 수익률',
    cagr: '연환산 수익률(CAGR)',
    mdd: '최대낙폭(MDD)',
    volatility: '연환산 변동성',
    downsideVolatility: '하방 변동성',
    sharpe: '샤프지수',
    sortino: '소르티노지수',
    winRate: '승률',
    trades: '거래 횟수',
    cost: '총 거래비용',
    tradeCost: '매매 수수료',
    fxCost: '환전비용',
    avgCash: '평균 현금 비중',
    turnover: '회전율',
  };

  function shortName(name) {
    return String(name || '')
      .replace(/\s*-\s*(?:Class\s+[A-Z]\s+)?Common\s+Stock\b/gi, '')
      .replace(/,\s*Series\s+\d+\b/gi, '')
      .replace(/\s*\(Common Stock\)/gi, '')
      .trim();
  }

  function hasBatchim(word) {
    const s = String(word || '').trim();
    if (!s) return false;
    const ch = s.charCodeAt(s.length - 1);
    if (ch >= 0xAC00 && ch <= 0xD7A3) return (ch - 0xAC00) % 28 !== 0;
    const last = s[s.length - 1].toLowerCase();
    return 'lmnr013678'.includes(last);
  }

  function fixParticle(word, particle) {
    const b = hasBatchim(word);
    if (particle === '은' || particle === '는') return b ? '은' : '는';
    if (particle === '이' || particle === '가') return b ? '이' : '가';
    if (particle === '을' || particle === '를') return b ? '을' : '를';
    if (particle === '과' || particle === '와') return b ? '과' : '와';
    return particle;
  }

  function buildNameMap(data) {
    const map = {};
    const put = (sym, raw) => {
      if (!sym) return;
      const cleaned = shortName(raw);
      if (cleaned && cleaned !== sym) map[sym] = cleaned;
    };
    const ps = data?.priceSeries || {};
    for (const [s, info] of Object.entries(ps)) put(s, info?.name);
    const checks = Array.isArray(data?.data) ? data.data : (data?.data?.checks || []);
    for (const c of checks) put(c?.symbol, c?.name);
    for (const [s, n] of Object.entries(data?.config?.assetNames || {})) put(s, n);
    for (const r of (data?.results || [])) {
      for (const t of (r.enrichedTrades || r.trades || [])) put(t?.symbol, t?.name);
    }
    return map;
  }

  function labelFor(sym, nameMap) {
    if (!sym) return '';
    if (sym === 'cash') return '현금';
    return shortName(nameMap?.[sym] || sym);
  }

  function cleanProse(text, nameMap) {
    let s = String(text || '').trim();
    if (!s) return '';
    // Remove internal metric-key parenthetical tags like (final, twr, sharpe) or (avgCash)
    const keys = '(?:final|twr|mdd|sharpe|sortino|cost|tradeCost|fxCost|trades|avgCash|cagr|volatility|downsideVolatility|turnover|winRate|cashPct|fx)';
    s = s.replace(new RegExp(`\\s*\\(\\s*${keys}(?:\\s*[,·/+]\\s*${keys})*\\s*\\)`, 'gi'), '');
    // Remove bracketed citation tags without Korean letters like [cashPct, fx, 005930.KS] or [2025-01-15]
    s = s.replace(/\s*\[[A-Za-z0-9_.:,\-\/\s+]+\]/g, '');
    // Replace ticker codes with company names + fix Korean postpositions
    const entries = Object.entries(nameMap || {})
      .filter(([sym, nm]) => sym && nm && sym !== nm && sym.length >= 2)
      .sort((a, b) => b[0].length - a[0].length);
    for (const [sym, nm] of entries) {
      const escaped = sym.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      // Collapse "삼성전자 (005930.KS)" -> "삼성전자"
      const nmEsc = nm.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      s = s.replace(new RegExp(`${nmEsc}\\s*\\(${escaped}\\)`, 'g'), nm);
      // Replace bare ticker with company name + adjust immediate Korean particle
      const re = new RegExp(`(?<![A-Za-z0-9])${escaped}(?![A-Za-z0-9.])([은는이가을를과와])?`, 'g');
      s = s.replace(re, (_, p) => nm + (p ? fixParticle(nm, p) : ''));
    }
    s = s.replace(/\s+([.,;:])/g, '$1').replace(/\s{2,}/g, ' ').trim();
    return s;
  }

  function splitSentences(text) {
    const cleaned = String(text || '').trim();
    if (!cleaned) return [];
    const parts = cleaned
      .split(/(?<=[.!?])\s+(?=[가-힣A-Za-z0-9"'(\[])/)
      .map(x => x.trim())
      .filter(Boolean);
    return parts.length ? parts : [cleaned];
  }

  function renderBulletsHtml(text, nameMap) {
    const cleaned = cleanProse(text, nameMap);
    if (!cleaned) return '<p class="field-note">기록 없음</p>';
    const items = splitSentences(cleaned);
    if (items.length <= 1) return `<p class="dash-prose-p">${esc(cleaned)}</p>`;
    return `<ul class="dash-bullet-list">${items.map(line => `<li>${esc(line)}</li>`).join('')}</ul>`;
  }

  const isNum = v => typeof v === 'number' && Number.isFinite(v);
  const fmtMoney = n => isNum(n) ? Math.round(n).toLocaleString('ko-KR') + '원' : '—';
  const fmtPct = (n, signed = false) => {
    if (!isNum(n)) return '—';
    const v = n * 100;
    return (signed && v > 0 ? '+' : '') + v.toFixed(2) + '%';
  };
  const fmtPctHtml = (n, signed = true) => {
    if (!isNum(n)) return '<span class="num-na">—</span>';
    const cls = n > 1e-9 ? 'num-up' : n < -1e-9 ? 'num-down' : 'num';
    return `<span class="${cls}">${fmtPct(n, signed)}</span>`;
  };
  const fmtRatio = (n, digits = 2) => isNum(n) ? n.toFixed(digits) : '—';
  const fmtPrice = (p, cur) => {
    if (!isNum(p)) return '—';
    return cur === 'USD' ? '$' + p.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      : Math.round(p).toLocaleString('ko-KR') + '원';
  };
  const fmtDateTime = iso => {
    if (!iso) return '—';
    const s = String(iso);
    if (s.length <= 10) return s;
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return s;
    return d.toLocaleString('ko-KR', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
  };

  let activeCharts = new Map();
  let resizeObserver = null;
  let activeTab = 'overview';

  function disposeCharts() {
    if (resizeObserver) {
      resizeObserver.disconnect();
      resizeObserver = null;
    }
    for (const chart of activeCharts.values()) {
      try { chart.dispose(); } catch {}
    }
    activeCharts.clear();
  }

  function mountChart(el, key, option) {
    if (!el || typeof window.echarts === 'undefined') return null;
    const prev = activeCharts.get(key);
    if (prev) {
      try { prev.dispose(); } catch {}
      activeCharts.delete(key);
    }
    const chart = window.echarts.init(el, null, { renderer: 'canvas' });
    chart.setOption(option, true);
    activeCharts.set(key, chart);
    if (resizeObserver) resizeObserver.observe(el);
    return chart;
  }

  function resizeVisibleCharts() {
    for (const chart of activeCharts.values()) {
      try {
        const dom = chart.getDom();
        if (dom && dom.offsetParent !== null) chart.resize();
      } catch {}
    }
  }

  function downloadFile(filename, content, mime) {
    const url = URL.createObjectURL(new Blob([content], { type: mime }));
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function csvCell(v) {
    const s = v == null ? '' : String(v);
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  function buildSummaryCsv(rows) {
    const head = ['전략명', '유형', '상태', '최종평가액(원)', '누적수익률(%)', 'CAGR(%)', 'MDD(%)', '변동성(%)', '하방변동성(%)', '샤프지수', '소르티노지수', '승률(%)', '거래횟수', '총거래비용(원)', '평균현금비중(%)', '회전율'];
    const lines = [head.map(csvCell).join(',')];
    for (const r of rows) {
      const m = r.metrics || {};
      lines.push([
        r.label, CAT_LABEL[r.category] || r.category, STATUS_LABEL[r.status] || r.status,
        isNum(m.final) ? Math.round(m.final) : '',
        isNum(m.twr) ? (m.twr * 100).toFixed(2) : '',
        isNum(m.cagr) ? (m.cagr * 100).toFixed(2) : '',
        isNum(m.mdd) ? (m.mdd * 100).toFixed(2) : '',
        isNum(m.volatility) ? (m.volatility * 100).toFixed(2) : '',
        isNum(m.downsideVolatility) ? (m.downsideVolatility * 100).toFixed(2) : '',
        isNum(m.sharpe) ? m.sharpe.toFixed(3) : '',
        isNum(m.sortino) ? m.sortino.toFixed(3) : '',
        isNum(m.winRate) ? (m.winRate * 100).toFixed(2) : '',
        isNum(m.trades) ? m.trades : '',
        isNum(m.cost) ? Math.round(m.cost) : '',
        isNum(m.avgCash) ? (m.avgCash * 100).toFixed(2) : '',
        isNum(m.turnover) ? m.turnover.toFixed(3) : '',
      ].map(csvCell).join(','));
    }
    return '\ufeff' + lines.join('\r\n');
  }

  function buildTradesCsv(rows) {
    const head = ['전략명', '종목', '구분', '유형', '판단시각', '체결시각', '체결가격', '통화', '수량', '거래금액(원)', '환율', '수수료(원)', '환전비용(원)', '거래전비중(%)', '거래후비중(%)', '실현손익(원)', '판단근거'];
    const lines = [head.map(csvCell).join(',')];
    for (const r of rows) {
      for (const t of (r.enrichedTrades || r.trades || [])) {
        lines.push([
          r.label, t.symbol, t.side, t.tradeType || t.side,
          t.signalAt || '', t.date || '', t.price ?? '', t.currency || '',
          t.units ?? '', t.amountKRW ?? '', t.fx ?? '', t.feeKRW ?? '', t.fxFeeKRW ?? '',
          t.weightBefore ?? '', t.weightAfter ?? '', t.realizedPnlKRW ?? '', t.reason || '',
        ].map(csvCell).join(','));
      }
    }
    return '\ufeff' + lines.join('\r\n');
  }

  function buildDailyLedgerCsv(rows, symbols) {
    const syms = symbols || [];
    const head = ['전략명', '날짜', '총평가액(원)', '원화현금(원)', '달러현금(USD)', '환율', '총현금(원)', '외부납입(원)', '누적납입(원)', 'TWR지수', '낙폭(%)'];
    for (const s of syms) {
      head.push(`${s}_수량`, `${s}_비중(%)`);
    }
    const lines = [head.map(csvCell).join(',')];
    for (const r of rows) {
      for (const p of (r.points || [])) {
        const row = [
          r.label, p.date || '',
          isNum(p.value) ? Math.round(p.value) : '',
          isNum(p.cashKRW) ? Math.round(p.cashKRW) : '',
          isNum(p.cashUSD) ? p.cashUSD.toFixed(4) : '',
          isNum(p.fx) ? p.fx.toFixed(4) : '',
          isNum(p.cash) ? Math.round(p.cash) : '',
          isNum(p.flow) ? Math.round(p.flow) : 0,
          isNum(p.contributed) ? Math.round(p.contributed) : '',
          isNum(p.nav) ? p.nav.toFixed(6) : '',
          isNum(p.drawdown) ? (p.drawdown * 100).toFixed(4) : '',
        ];
        for (const s of syms) {
          const u = p.units ? p.units[s] : null;
          const w = p.weights ? p.weights[s] : null;
          row.push(isNum(u) ? u.toFixed(6) : '', isNum(w) ? w.toFixed(4) : '');
        }
        lines.push(row.map(csvCell).join(','));
      }
    }
    return '\ufeff' + lines.join('\r\n');
  }

  function highlightCardHtml(title, item, formatFn) {
    if (!item || !item.winners || !item.winners.length) {
      return `<div class="dash-kpi"><dt>${esc(title)}</dt><dd class="dash-kpi-val num-na">—</dd><span class="dash-kpi-sub">계산 가능한 전략 없음</span></div>`;
    }
    const names = item.winners.map(w => w.label).join(', ');
    const badge = item.tied ? `<span class="hub-badge custom">공동 1위</span>` : '';
    return `<div class="dash-kpi"><dt>${esc(title)} ${badge}</dt><dd class="dash-kpi-val">${formatFn(item.value)}</dd><span class="dash-kpi-sub" title="${esc(names)}">${esc(names)}</span></div>`;
  }

  function render(section, data, opts = {}) {
    disposeCharts();
    const { weeklyApi, onEdit } = opts;
    const rows = data.results || [];
    const okRows = rows.filter(r => r.status === 'completed' && r.metrics);
    const analytics = data.analytics || {};
    const defs = analytics.metricDefinitions || {};
    const highlights = analytics.highlights || {};
    const rankings = analytics.rankings || {};
    const aiComp = analytics.aiComparison || null;
    const priceSeries = data.priceSeries || {};
    const nameMap = buildNameMap(data);
    const cfg = data.config || {};
    const symbols = cfg.symbols || [];
    const totalRows = cfg.weekly
      ? 1 + (cfg.choices || []).filter(c => c !== 'agent').length + ((cfg.choices || []).includes('agent') && !cfg.preview ? (cfg.aiVariants?.length || cfg.tradeModels?.length || 1) : 0)
      : rows.length;
    const failCount = rows.filter(r => r.status === 'failed').length;
    const insuffCount = rows.filter(r => r.status === 'insufficient').length;

    const colorMap = {};
    rows.forEach((r, i) => { colorMap[r.id] = STRATEGY_PALETTE[i % STRATEGY_PALETTE.length]; });
    const assetColorMap = {};
    symbols.forEach((s, i) => { assetColorMap[s] = ASSET_PALETTE[i % ASSET_PALETTE.length]; });
    assetColorMap.__KRW__ = '#94a3b8';
    assetColorMap.__USD__ = '#cbd5e1';

    const cadenceLabel = cfg.weekly ? '주 1회 (매주 시작 요일 판단)' : (cfg.strategies?.ai?.enabled ? '평가 전 1년 후보 선정' : '규칙·직접 설정');
    const isPaused = cfg.weekly && (data.status === 'paused' || (data.status === 'running' && !(opts.isBusy && opts.isBusy())));
    const limitReached = data.notice === '실행 예산을 초과합니다.';
    const weeklyModels = cfg.aiVariants || cfg.tradeModels || ['gpt-5.4-mini'];
    const waitingModels = cfg.weekly && (cfg.choices || []).includes('agent') && !cfg.preview && rows.filter(r => r.category === 'agent').length < weeklyModels.length;
    const activeModel = data.activeVariant || data.activeModel || weeklyModels[0];
    const historyFor = m => m === weeklyModels[0] ? (data.decisions || {}) : ((data.otherDecisions || {})[m] || {});
    const completedPendingDecisions = Object.entries(historyFor(activeModel)).sort(([a], [b]) => a.localeCompare(b));
    const safeWeeklyMsg = msg => weeklyApi ? weeklyApi.weeklyMessage(msg) : String(msg || '');

    const pauseBannerHtml = isPaused ? `
      <div class="hub-banner warn dash-pause">
        <div>
          <strong>비교 일시정지</strong> · ${esc(data.next === 'report' ? '종합 해설' : data.next === 'agent' ? 'AI 자율 투자' : data.next || '')}<br>
          ${esc(safeWeeklyMsg(data.notice))} 완료된 판단은 저장했습니다.
        </div>
        <button type="button" class="button primary" id="w-resume">${limitReached ? '투자 조건 수정' : data.next === 'report' ? '해설만 다시 요청' : '이어서 비교하기'}</button>
      </div>` : '';

    const waitingHtml = waitingModels ? `
      <section class="panel dash-waiting">
        <h3>AI 자율 투자 진행 현황 · ${esc(activeModel)} (${isPaused ? '일시정지' : '진행 중'} · 판단 ${completedPendingDecisions.length}회 저장)</h3>
        ${completedPendingDecisions.length ? `<details><summary>저장된 판단 미리보기 (${completedPendingDecisions.length}건)</summary><ul>${completedPendingDecisions.map(([d, { answer }]) => `<li><strong>${esc(d)}</strong> · ${answer.action === 'HOLD' ? '기존 보유 유지(HOLD)' : (answer.targets || []).map(t => esc(labelFor(t.symbol, nameMap)) + ' ' + esc(t.pct) + '%').join(' · ')} — ${esc(cleanProse(answer.reason, nameMap))}</li>`).join('')}</ul></details>` : ''}
      </section>` : '';

    const tabs = [
      { id: 'overview', label: '종합 비교' },
      { id: 'returns', label: '수익률 분석' },
      { id: 'trades', label: '매매 기록' },
      { id: 'risk', label: '위험 분석' },
      { id: 'allocation', label: '자산 배분' },
      { id: 'ai', label: weeklyModels.length>1?'AI 판단 비교':'AI 매매 판단' },
      { id: 'report', label: 'AI 종합 해설' },
      { id: 'validation', label: '계산 검증' },
    ];
    if (!tabs.some(t => t.id === activeTab)) activeTab = 'overview';

    const val = data.validation || null;
    const blockedIds = new Set(val?.blockedStrategyIds || analytics.blockedStrategyIds || []);
    const verified = id => okRows.find(r=>r.id===id && !blockedIds.has(id) &&
      val?.strategyVerdicts?.[id]?.blockedFromRanking===false && isNum(r.metrics.twr));
    const mine=verified('user'), opponent=verified('agent');
    const extended=verified('agent:extended');
    const headToHead=cfg.compareSources && opponent && extended
      ? `<section class="hub-duel" aria-label="같은 모델의 정보별 누적수익률 비교">
          <div>기본 AI<strong>${fmtPctHtml(opponent.metrics.twr,true)}</strong></div>
          <div>확장 AI<strong>${fmtPctHtml(extended.metrics.twr,true)}</strong></div>
          <div>확장 AI − 기본 AI<strong>${extended.metrics.twr>opponent.metrics.twr?'+':''}${((extended.metrics.twr-opponent.metrics.twr)*100).toFixed(2)}%p</strong></div>
         </section>`
      : cfg.weekly && weeklyModels.length===1 && mine && opponent
      ? `<section class="hub-duel" aria-label="내 전략과 AI의 누적수익률">
          <div>내 전략<strong>${fmtPctHtml(mine.metrics.twr,true)}</strong></div>
          <div>${esc(opponent.label)}<strong>${fmtPctHtml(opponent.metrics.twr,true)}</strong></div>
          <div>내 전략 − AI<strong>${mine.metrics.twr>opponent.metrics.twr?'+':''}${((mine.metrics.twr-opponent.metrics.twr)*100).toFixed(2)}%p</strong></div>
         </section>` : '';
    const valOverall = val?.overallStatus || 'unverifiable';

    section.hidden = false;
    section.innerHTML = `
      <!-- 상단 공통 영역 -->
      <div class="dash-header">
        <div class="dash-header-top">
          <div>
            <h2>내 투자 전략 vs AI 결과</h2>
            <p class="dash-subtitle">${cfg.compareSources?esc(cfg.tradeModels[0])+' · 같은 모델과 초기 자금으로 시작한 두 AI의 성과입니다. 수익률 차이만으로 추가 자료의 효과를 단정할 수 없습니다.':weeklyModels.length>1?'이전 다중 모델 기록입니다. 이어서 비교하면 기존 모델을 모두 유지하고, 새 비교는 한 모델로 시작합니다.':'내 전략과 다른 전략의 수익률, 최대 낙폭, 실제 체결 시점을 비교하세요.'}</p>
          </div>
          <div class="dash-header-actions">
            <button type="button" class="button secondary" id="hub-edit">조건 수정</button>
            <button type="button" class="button secondary" id="hub-export-csv-summary">성과표 CSV</button>
            <button type="button" class="button secondary" id="hub-export-csv-trades">매매내역 CSV</button>
            <button type="button" class="button secondary" id="hub-export-csv-ledger">원장 CSV</button>
            <button type="button" class="button secondary" id="hub-export">전체 JSON</button>
          </div>
        </div>
        <dl class="dash-meta-bar">
          <div><dt>비교 기간</dt><dd>${esc(cfg.start)} ~ ${esc(cfg.end)}</dd></div>
          <div><dt>초기 투자금</dt><dd class="num">${fmtMoney(cfg.capital)}${cfg.monthly > 0 ? ' + 월 ' + fmtMoney(cfg.monthly) : ''}</dd></div>
          <div><dt>비교 종목</dt><dd>${symbols.map(s => `<span title="${esc(s)}">${esc(labelFor(s, nameMap))}</span>`).join(', ') || '—'}</dd></div>
          <div><dt>비교 전략 수</dt><dd class="num">완료 ${okRows.length} / ${totalRows}개${failCount ? ` · 실패 ${failCount}` : ''}${insuffCount ? ` · 부족 ${insuffCount}` : ''}</dd></div>
          <div><dt>판단 주기</dt><dd>${esc(cadenceLabel)}</dd></div>
        </dl>
      </div>

      ${pauseBannerHtml}
      ${waitingHtml}
      ${cfg.sources?.length && data.research ? '<div class="hub-banner '+(data.research.warnings?.length?'warn':'')+'">선택 자료 · '+cfg.sources.map(k=>esc(sourceLabels[k])).join(' · ')+(data.research.warnings?.length?' · 일부 자료에 수집 제한이 있습니다.':'')+' 주별 제공 내역은 AI 판단 탭에서 확인하세요.</div>':''}
      ${valOverall === 'fail' ? `<div class="hub-banner err"><strong>계산 검증 실패 항목 발견</strong><br>필수 계산·회계 검증을 통과하지 못한 전략(${blockedIds.size}개)은 핵심 성과 요약과 항목별 순위에서 자동 제외되었습니다. <button type="button" class="text-link" data-jump-val="1">계산 검증 상세 보기</button></div>` : ''}
      ${valOverall === 'unverifiable' && blockedIds.size ? `<div class="hub-banner warn">원본 자료나 원장이 부족해 ${blockedIds.size}개 전략을 순위와 AI 종합 해설에서 제외했습니다. 저장된 내역은 아래에서 확인할 수 있습니다. <button type="button" class="text-link" data-jump-val="1">검증 상세 보기</button></div>` : ''}
      ${data.fairness?.mixedCashflow ? `<div class="hub-banner warn"><strong>비교 기준 안내</strong><br>${esc(data.fairness.note)}</div>` : ''}

      ${headToHead}
      <!-- 핵심 성과 요약 4카드 -->
      <dl class="dash-kpis" aria-label="핵심 성과 요약">
        ${highlightCardHtml('최고 수익률 전략', highlights.bestReturn, v => fmtPctHtml(v, true))}
        ${highlightCardHtml('최대낙폭 최소 전략', highlights.lowestMdd, v => `<span class="num-down">${fmtPct(-Math.abs(v), false)}</span>`)}
        ${highlightCardHtml('샤프지수 최고 전략', highlights.bestSharpe, v => `<span class="num">${fmtRatio(v, 2)}</span>`)}
        ${highlightCardHtml('거래비용 최소 전략', highlights.lowestCost, v => `<span class="num">${fmtMoney(v)}</span>`)}
      </dl>

      <!-- 결과 탐색 메뉴 -->
      <nav class="dash-tabs" role="tablist" aria-label="결과 분석 메뉴">
        ${tabs.map(t => `<button type="button" role="tab" class="dash-tab ${activeTab === t.id ? 'active' : ''}" id="tab-btn-${t.id}" aria-selected="${activeTab === t.id}" aria-controls="tab-panel-${t.id}" data-tab="${t.id}">${esc(t.label)}${t.id === 'validation' && valOverall === 'fail' ? ' !' : ''}</button>`).join('')}
      </nav>

      <!-- 1. 종합 비교 -->
      <section class="dash-panel" id="tab-panel-overview" role="tabpanel" aria-labelledby="tab-btn-overview" ${activeTab === 'overview' ? '' : 'hidden'}></section>

      <!-- 2. 수익률 분석 -->
      <section class="dash-panel" id="tab-panel-returns" role="tabpanel" aria-labelledby="tab-btn-returns" ${activeTab === 'returns' ? '' : 'hidden'}></section>

      <!-- 3. 매매 기록 (핵심: 주가 차트 + 매매 마커) -->
      <section class="dash-panel" id="tab-panel-trades" role="tabpanel" aria-labelledby="tab-btn-trades" ${activeTab === 'trades' ? '' : 'hidden'}></section>

      <!-- 4. 위험 분석 -->
      <section class="dash-panel" id="tab-panel-risk" role="tabpanel" aria-labelledby="tab-btn-risk" ${activeTab === 'risk' ? '' : 'hidden'}></section>

      <!-- 5. 자산 배분 -->
      <section class="dash-panel" id="tab-panel-allocation" role="tabpanel" aria-labelledby="tab-btn-allocation" ${activeTab === 'allocation' ? '' : 'hidden'}></section>

      <!-- 6. AI 판단 비교 -->
      <section class="dash-panel" id="tab-panel-ai" role="tabpanel" aria-labelledby="tab-btn-ai" ${activeTab === 'ai' ? '' : 'hidden'}></section>

      <!-- 7. AI 종합 해설 -->
      <section class="dash-panel" id="tab-panel-report" role="tabpanel" aria-labelledby="tab-btn-report" ${activeTab === 'report' ? '' : 'hidden'}></section>

      <!-- 8. 계산 검증 -->
      <section class="dash-panel" id="tab-panel-validation" role="tabpanel" aria-labelledby="tab-btn-validation" ${activeTab === 'validation' ? '' : 'hidden'}></section>
    `;

    // Bind ResizeObserver
    if (typeof window.ResizeObserver !== 'undefined') {
      resizeObserver = new window.ResizeObserver(() => resizeVisibleCharts());
    }

    // Bind top actions
    $('#hub-edit', section).onclick = () => { if (onEdit) onEdit(); };
    $('#hub-export', section).onclick = () => {
      const cleaned = JSON.stringify(data, (k, v) => ['usage', 'spent', 'budget', 'remaining', 'pricingVersion', '_owner'].includes(k) ? undefined : (k === 'notice' ? safeWeeklyMsg(v) : v), 2);
      downloadFile('finvestige-hub-' + (data.id || 'result') + '.json', cleaned, 'application/json');
    };
    $('#hub-export-csv-summary', section).onclick = () => {
      downloadFile('finvestige-summary-' + (data.id || 'result') + '.csv', buildSummaryCsv(rows), 'text/csv;charset=utf-8');
    };
    $('#hub-export-csv-trades', section).onclick = () => {
      downloadFile('finvestige-trades-' + (data.id || 'result') + '.csv', buildTradesCsv(rows), 'text/csv;charset=utf-8');
    };
    $('#hub-export-csv-ledger', section).onclick = () => {
      downloadFile('finvestige-ledger-' + (data.id || 'result') + '.csv', buildDailyLedgerCsv(rows, symbols), 'text/csv;charset=utf-8');
    };
    if (isPaused && $('#w-resume', section)) {
      $('#w-resume', section).onclick = limitReached
        ? () => { if (onEdit) onEdit(); }
        : () => { if (opts.onResume) opts.onResume(data.id, data.budget); };
    }

    // Lazy tab renderer map
    const renderedTabs = new Set();
    const tabRenderers = {
      overview: () => renderOverviewTab($('#tab-panel-overview', section), { rows, okRows, colorMap, defs, rankings, cfg, blockedIds }),
      returns: () => renderReturnsTab($('#tab-panel-returns', section), { okRows, colorMap, analytics, cfg }),
      trades: () => renderTradesTab($('#tab-panel-trades', section), { rows, okRows, colorMap, priceSeries, nameMap, symbols, cfg, aiComp, priceMismatch: !!data.priceSeriesMismatch }),
      risk: () => renderRiskTab($('#tab-panel-risk', section), { okRows, colorMap }),
      allocation: () => renderAllocationTab($('#tab-panel-allocation', section), { okRows, colorMap, assetColorMap, symbols, priceSeries, nameMap, cfg }),
      ai: () => renderAiTab($('#tab-panel-ai', section), { data, rows, okRows, colorMap, aiComp, symbols, nameMap }),
      report: () => renderReportTab($('#tab-panel-report', section), { data, okRows, cfg, nameMap }),
      validation: () => renderValidationTab($('#tab-panel-validation', section), { data, rows, colorMap }),
    };

    function activateTab(tabId) {
      activeTab = tabId;
      section.querySelectorAll('.dash-tab').forEach(btn => {
        const on = btn.dataset.tab === tabId;
        btn.classList.toggle('active', on);
        btn.setAttribute('aria-selected', String(on));
      });
      section.querySelectorAll('.dash-panel').forEach(p => {
        p.hidden = p.id !== 'tab-panel-' + tabId;
      });
      if (!renderedTabs.has(tabId)) {
        renderedTabs.add(tabId);
        tabRenderers[tabId]();
      } else {
        setTimeout(resizeVisibleCharts, 20);
      }
    }

    section.querySelectorAll('.dash-tab').forEach(btn => {
      btn.onclick = () => activateTab(btn.dataset.tab);
    });
    section.querySelectorAll('[data-jump-val]').forEach(btn => {
      btn.onclick = () => {
        activateTab('validation');
        $('#tab-panel-validation', section)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      };
    });

    activateTab(activeTab);
  }

  function $(sel, root = document) { return root.querySelector(sel); }

  /* =========================================================================
     TAB 1: 종합 비교 (종합 성과 비교표 + 항목별 전략 순위 + 사용자 가중치 순위)
     ========================================================================= */
  function renderOverviewTab(root, { rows, okRows, colorMap, defs, rankings, cfg, blockedIds = new Set() }) {
    let sortKey = 'twr';
    let sortDir = 'desc';
    let showDetailCols = true;
    const rankableRows = okRows.filter(r => !blockedIds.has(r.id));

    const cols = [
      { key: 'final', label: '최종 평가액', group: 'core', higher: true, tip: '투자 종료 시점의 총평가금액(원화 기준)입니다.', fmt: r => fmtMoney(r.metrics?.final) },
      { key: 'twr', label: '누적 수익률', group: 'core', higher: true, tip: defs.twr || '외부 입출금을 보정한 시간가중 누적수익률입니다.', fmt: r => fmtPctHtml(r.metrics?.twr, true) },
      { key: 'cagr', label: 'CAGR', group: 'core', higher: true, tip: defs.cagr || '365일 기준 연환산 복리수익률입니다.', fmt: r => fmtPctHtml(r.metrics?.cagr, true) },
      { key: 'mdd', label: 'MDD', group: 'core', higher: true, tip: defs.mdd || '직전 고점 대비 최대 하락 폭(0%에 가까울수록 우수)입니다.', fmt: r => fmtPctHtml(r.metrics?.mdd, false) },
      { key: 'volatility', label: '변동성', group: 'detail', higher: false, tip: defs.volatility || '일별 수익률 표본 표준편차 × √365입니다.', fmt: r => fmtPct(r.metrics?.volatility, false) },
      { key: 'sharpe', label: '샤프지수', group: 'core', higher: true, tip: defs.sharpe || '초과수익률 ÷ 변동성. 변동성이 0이면 — 표시합니다.', fmt: r => fmtRatio(r.metrics?.sharpe, 2) },
      { key: 'sortino', label: '소르티노지수', group: 'detail', higher: true, tip: defs.sortino || '초과수익률 ÷ 하방 변동성. 하방 편차가 0이면 — 표시합니다.', fmt: r => fmtRatio(r.metrics?.sortino, 2) },
      { key: 'winRate', label: '승률', group: 'detail', higher: true, tip: defs.winRate || '매도 체결 중 수수료 반영 평균매입단가 대비 실현손익이 양수인 비율입니다.', fmt: r => isNum(r.metrics?.winRate) ? `${(r.metrics.winRate * 100).toFixed(1)}% <small class="muted-inline">(${r.metrics.winCount}/${r.metrics.sellCount})</small>` : '—' },
      { key: 'trades', label: '거래 횟수', group: 'core', higher: false, tip: '실제 매수·매도 체결 건수 합계입니다.', fmt: r => isNum(r.metrics?.trades) ? r.metrics.trades + '건' : '—' },
      { key: 'cost', label: '총 거래비용', group: 'core', higher: false, tip: '매매 수수료와 환전비용 합계(원화)입니다.', fmt: r => fmtMoney(r.metrics?.cost) },
      { key: 'avgCash', label: '평균 현금 비중', group: 'detail', higher: null, tip: defs.avgCash || '투자 기간 평균 현금 보유 비율입니다.', fmt: r => fmtPct(r.metrics?.avgCash, false) },
    ];

    function bestIdsForCol(col) {
      if (col.higher === null) return new Set();
      const vals = rankableRows.map(r => ({ id: r.id, v: r.metrics?.[col.key] })).filter(x => isNum(x.v));
      if (!vals.length) return new Set();
      const bestVal = col.higher ? Math.max(...vals.map(x => x.v)) : Math.min(...vals.map(x => x.v));
      return new Set(vals.filter(x => Math.abs(x.v - bestVal) <= 1e-9).map(x => x.id));
    }

    function drawTable() {
      const visibleCols = showDetailCols ? cols : cols.filter(c => c.group === 'core');
      const bestMap = Object.fromEntries(visibleCols.map(c => [c.key, bestIdsForCol(c)]));
      const sorted = [...rows].sort((a, b) => {
        if (sortKey === 'label') {
          return sortDir === 'asc' ? a.label.localeCompare(b.label) : b.label.localeCompare(a.label);
        }
        const va = a.metrics?.[sortKey];
        const vb = b.metrics?.[sortKey];
        const na = isNum(va), nb = isNum(vb);
        if (!na && !nb) return 0;
        if (!na) return 1;
        if (!nb) return -1;
        return sortDir === 'asc' ? va - vb : vb - va;
      });

      const guideById = Object.fromEntries((window.STRATEGY_GUIDES || []).map(g => [g.id, g]));
      const guideForRow = r => guideById[r.id] || (r.category === 'agent' ? guideById.agent : null);
      const tableWrap = $('#ov-table-wrap', root);
      tableWrap.innerHTML = `
        <div class="table-scroll dash-sticky-table">
          <table class="four-table dash-table">
            <thead>
              <tr>
                <th class="sticky-col">
                  <button type="button" class="sort-btn ${sortKey === 'label' ? 'active' : ''}" data-sort="label">전략명 ${sortKey === 'label' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}</button>
                </th>
                ${visibleCols.map(c => `<th>
                  <button type="button" class="sort-btn ${sortKey === c.key ? 'active' : ''}" data-sort="${c.key}" title="${esc(c.tip)}">${esc(c.label)} ${sortKey === c.key ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}</button>
                </th>`).join('')}
              </tr>
            </thead>
            <tbody>
              ${sorted.map(r => {
                const blockedBadge = blockedIds.has(r.id) ? ' <span class="hub-badge fail">검증 미통과 · 순위 제외</span>' : '';
                const statusBadge = r.status !== 'completed' ? ` <span class="hub-badge ${r.status === 'failed' ? 'fail' : 'insuff'}">${esc(STATUS_LABEL[r.status] || r.status)}</span>` : blockedBadge;
                const g = guideForRow(r);
                return `<tr>
                  <th class="sticky-col" title="${esc(g ? g.summary : r.label)}">
                    <span class="strat-cell">
                      <i class="swatch" style="background:${colorMap[r.id]}"></i>
                      <span><strong>${esc(r.label)}</strong><small>${esc(CAT_LABEL[r.category] || r.category)}${r.cashflowMode && r.cashflowMode !== 'initial_only' ? ' · ' + esc(CASHFLOW_LABEL[r.cashflowMode]) : ''}</small></span>
                      ${statusBadge}
                    </span>
                  </th>
                  ${visibleCols.map(c => `<td class="${bestMap[c.key]?.has(r.id) ? 'best-cell' : ''}">${r.status === 'completed' ? c.fmt(r) : '—'}</td>`).join('')}
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
        ${(() => {
          const matched = [];
          const seen = new Set();
          for (const r of rows) {
            const g = guideForRow(r);
            if (g && !seen.has(g.id)) { seen.add(g.id); matched.push(g); }
          }
          if (!matched.length) return '';
          return `<details class="dash-strat-fold"><summary>비교에 포함된 전략 작동 방식 보기 (${matched.length}개)</summary><div class="strat-guide-body all-grid">${matched.map(g => `<article class="strat-guide-card"><div class="strat-guide-card-head"><div class="strat-guide-title"><strong>${esc(g.name)}</strong><span class="hub-badge ${g.id === 'agent' ? 'agent' : 'rules'}">${esc(g.tag)}</span></div></div><p class="strat-guide-summary">${esc(g.summary)}</p><ul class="strat-guide-rules">${g.rules.map(x => `<li>${esc(x)}</li>`).join('')}</ul><dl class="strat-guide-meta"><div><dt>자금 배분 방식</dt><dd>${esc(g.allocation)}</dd></div><div><dt>유리한 장세 · 주의할 점</dt><dd>${esc(g.fit)}</dd></div></dl></article>`).join('')}</div></details>`;
        })()}
      `;
      tableWrap.querySelectorAll('.sort-btn').forEach(btn => {
        btn.onclick = () => {
          const k = btn.dataset.sort;
          if (sortKey === k) sortDir = sortDir === 'desc' ? 'asc' : 'desc';
          else { sortKey = k; sortDir = k === 'label' ? 'asc' : 'desc'; }
          drawTable();
        };
      });
    }

    function renderRankList(title, items, fmtFn) {
      if (!items || !items.length) return `<div class="rank-col"><h4>${esc(title)}</h4><p class="field-note">계산 가능한 전략 없음</p></div>`;
      return `<div class="rank-col">
        <h4>${esc(title)}</h4>
        <ol class="rank-list">
          ${items.map(it => `<li>
            <span class="rank-num ${it.rank === 1 ? 'top' : ''}">${it.rank}위</span>
            <span class="rank-name"><i class="swatch" style="background:${colorMap[it.id] || '#64748b'}"></i>${esc(it.label)}</span>
            <span class="rank-val num">${fmtFn(it.value)}</span>
          </li>`).join('')}
        </ol>
      </div>`;
    }

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>종합 성과 비교표</h3>
            <p class="field-note">열 제목을 눌러 정렬할 수 있습니다. 지표 이름에 마우스를 올리면 계산 기준이 표시됩니다. 강조된 셀은 해당 항목 최고 성과입니다.</p>
          </div>
          <div class="hub-actions" style="margin-top:0">
            <button type="button" class="button secondary" id="ov-col-toggle">주요 지표만 보기</button>
          </div>
        </div>
        <div id="ov-table-wrap"></div>
        <p class="field-note dash-footnote">
          <strong>승률 계산 기준:</strong> 매도 체결 건수를 분모로 하며, 부분 매도를 포함한 종목별 수량 가중 평균매입단가(매수 수수료·환전비용 포함) 대비 매도 순수입(매도 수수료 차감)이 양수(+)인 비율입니다. 매도 체결이 없는 전략은 —로 표시합니다.
          <strong>연환산 기준:</strong> 달력일 365일 · 무위험수익률 연 ${isNum(cfg.riskFree) ? cfg.riskFree : 0}%.
        </p>
      </section>

      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>항목별 전략 순위</h3>
            <p class="field-note">수익성·위험관리·안정성 세 관점에서 순위를 구분해 비교합니다. 동률은 공동 순위로 표기하며, 변동성이 0이거나 계산 불가한 지표는 순위에서 제외합니다. 항목별 순위는 과거 백테스트 결과 비교이며 투자 추천이 아닙니다.</p>
          </div>
        </div>
        <div class="rank-pillars">
          <div class="rank-pillar">
            <div class="rank-pillar-title">수익성 순위</div>
            ${renderRankList('누적 수익률 (높을수록 우수)', rankings.profitability?.twr, v => fmtPctHtml(v, true))}
            ${renderRankList('연환산 CAGR (높을수록 우수)', rankings.profitability?.cagr, v => fmtPctHtml(v, true))}
          </div>
          <div class="rank-pillar">
            <div class="rank-pillar-title">위험관리 순위</div>
            ${renderRankList('최대낙폭 MDD (손실 폭 작을수록 우수)', rankings.riskControl?.mdd, v => `<span class="num-down">${fmtPct(-Math.abs(v), false)}</span>`)}
            ${renderRankList('하방 변동성 (낮을수록 우수)', rankings.riskControl?.downsideVolatility, v => fmtPct(v, false))}
          </div>
          <div class="rank-pillar">
            <div class="rank-pillar-title">안정성 · 위험 대비 성과 순위</div>
            ${renderRankList('샤프지수 (높을수록 우수)', rankings.efficiency?.sharpe, v => fmtRatio(v, 2))}
            ${renderRankList('소르티노지수 (높을수록 우수)', rankings.efficiency?.sortino, v => fmtRatio(v, 2))}
            ${renderRankList('월간 수익률 변동성 (낮을수록 우수)', rankings.efficiency?.monthlyVolatility, v => fmtPct(v, false))}
          </div>
        </div>

        <details class="dash-weighted-rank">
          <summary>사용자 가중치 기반 종합 순위 (기준 공개 · 직접 조절 가능)</summary>
          <p class="field-note">세 지표(누적 수익률, 최대낙폭 방어, 샤프지수)의 비교군 내 0~100점 정규화 순위 점수를 아래 가중치로 가중 평균합니다. 계산 불가 항목은 해당 전략의 분모 가중치에서 제외합니다.</p>
          <div class="weight-sliders">
            <label>수익성 (TWR) <strong id="w-val-ret">40%</strong><input type="range" id="w-sl-ret" min="0" max="100" value="40"></label>
            <label>위험관리 (MDD) <strong id="w-val-mdd">30%</strong><input type="range" id="w-sl-mdd" min="0" max="100" value="30"></label>
            <label>효율성 (샤프) <strong id="w-val-sh">30%</strong><input type="range" id="w-sl-sh" min="0" max="100" value="30"></label>
          </div>
          <div id="ov-weighted-chart" class="dash-chart-sm"></div>
        </details>
      </section>
    `;

    $('#ov-col-toggle', root).onclick = e => {
      showDetailCols = !showDetailCols;
      e.target.textContent = showDetailCols ? '주요 지표만 보기' : '상세 지표 모두 보기';
      drawTable();
    };
    drawTable();

    function drawWeightedRank() {
      const wRet = Number($('#w-sl-ret', root).value);
      const wMdd = Number($('#w-sl-mdd', root).value);
      const wSh = Number($('#w-sl-sh', root).value);
      const sumW = wRet + wMdd + wSh || 1;
      $('#w-val-ret', root).textContent = Math.round(wRet / sumW * 100) + '%';
      $('#w-val-mdd', root).textContent = Math.round(wMdd / sumW * 100) + '%';
      $('#w-val-sh', root).textContent = Math.round(wSh / sumW * 100) + '%';

      const norm = (getter, higher) => {
        const vals = rankableRows.map(r => ({ id: r.id, v: getter(r) })).filter(x => isNum(x.v));
        if (!vals.length) return {};
        const lo = Math.min(...vals.map(x => x.v));
        const hi = Math.max(...vals.map(x => x.v));
        const span = hi - lo;
        const map = {};
        for (const x of vals) {
          map[x.id] = span <= 1e-12 ? 100 : (higher ? (x.v - lo) / span * 100 : (hi - x.v) / span * 100);
        }
        return map;
      };
      const sRet = norm(r => r.metrics.twr, true);
      const sMdd = norm(r => Math.abs(r.metrics.mdd), false);
      const sSh = norm(r => r.metrics.sharpe, true);

      const scored = rankableRows.map(r => {
        let num = 0, den = 0;
        if (isNum(sRet[r.id]) && wRet > 0) { num += sRet[r.id] * wRet; den += wRet; }
        if (isNum(sMdd[r.id]) && wMdd > 0) { num += sMdd[r.id] * wMdd; den += wMdd; }
        if (isNum(sSh[r.id]) && wSh > 0) { num += sSh[r.id] * wSh; den += wSh; }
        return { id: r.id, label: r.label, score: den > 0 ? Number((num / den).toFixed(1)) : null };
      }).filter(x => isNum(x.score)).sort((a, b) => a.score - b.score);

      mountChart($('#ov-weighted-chart', root), 'ov-weighted', {
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: v => v + '점' },
        grid: { left: 130, right: 40, top: 14, bottom: 26 },
        xAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}점' } },
        yAxis: { type: 'category', data: scored.map(x => x.label) },
        series: [{
          type: 'bar',
          barMaxWidth: 24,
          data: scored.map(x => ({ value: x.score, itemStyle: { color: colorMap[x.id], borderRadius: [0, 4, 4, 0] } })),
          label: { show: true, position: 'right', formatter: '{c}점', fontSize: 12 },
        }],
      });
    }

    const detailsEl = $('.dash-weighted-rank', root);
    detailsEl.addEventListener('toggle', () => { if (detailsEl.open) drawWeightedRank(); });
    ['#w-sl-ret', '#w-sl-mdd', '#w-sl-sh'].forEach(id => {
      $(id, root).addEventListener('input', drawWeightedRank);
    });
  }

  /* =========================================================================
     TAB 2: 수익률 분석 (누적 수익률 그래프 + 월별 수익률 히트맵)
     ========================================================================= */
  function renderReturnsTab(root, { okRows, colorMap, analytics, cfg }) {
    if (!okRows.length) {
      root.innerHTML = '<section class="panel"><p class="field-note">완료된 백테스트 결과가 없습니다.</p></section>';
      return;
    }

    let yMode = 'pct'; // 'pct' | 'value'
    let focusId = okRows[0].id;
    let soloId = '';
    let showMarkers = true;
    let showMddArea = true;

    const allMonths = analytics.months || [];
    const years = [...new Set(allMonths.map(m => m.slice(0, 4)))].sort();
    let yearFilter = 'all';
    let detailStratId = okRows[0].id;

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>누적 수익률 비교 그래프</h3>
            <p class="field-note">범례 클릭으로 전략을 숨기거나 표시할 수 있습니다. 입출금이 있는 경우 시간가중수익률(TWR)로 표시합니다.</p>
          </div>
          <div class="dash-controls">
            <div class="seg-group" role="group" aria-label="표시 단위">
              <button type="button" class="seg-btn active" data-ymode="pct">수익률 (%)</button>
              <button type="button" class="seg-btn" data-ymode="value">평가금액 (원)</button>
            </div>
            <label class="ctrl-inline">단독 보기
              <select id="ret-solo">
                <option value="">전체 전략</option>
                ${okRows.map(r => `<option value="${esc(r.id)}">${esc(r.label)}</option>`).join('')}
              </select>
            </label>
            <label class="ctrl-inline">마커·MDD 강조
              <select id="ret-focus">
                ${okRows.map(r => `<option value="${esc(r.id)}">${esc(r.label)}</option>`).join('')}
              </select>
            </label>
            <label class="ctrl-check"><input type="checkbox" id="ret-markers" checked> 매매 지점</label>
            <label class="ctrl-check"><input type="checkbox" id="ret-mdd" checked> 최대낙폭 구간</label>
            <button type="button" class="button secondary small" id="ret-reset-zoom">전체 기간</button>
          </div>
        </div>
        <div id="ret-line-chart" class="dash-chart-lg"></div>
      </section>

      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>월별 수익률 히트맵</h3>
            <p class="field-note">일별 시간가중수익률(TWR)을 월 단위로 복리 연결했습니다. * 표시는 시작·종료일이 월 경계와 다른 부분 기간입니다. 셀을 클릭하면 상세 정보를 확인합니다.</p>
          </div>
          <div class="dash-controls">
            <label class="ctrl-inline">연도 필터
              <select id="hm-year">
                <option value="all">전체 연도</option>
                ${years.map(y => `<option value="${esc(y)}">${esc(y)}년</option>`).join('')}
              </select>
            </label>
          </div>
        </div>
        <div id="ret-heatmap" class="dash-chart-md"></div>
        <div id="hm-cell-detail" class="dash-detail-box">히트맵의 셀을 클릭하면 해당 월의 수익률과 기간 상세 정보가 표시됩니다.</div>

        <div class="dash-sub-block">
          <div class="panel-head-row">
            <h4>전략별 월간 수익률 요약 및 연도별 상세</h4>
            <label class="ctrl-inline">상세 전략
              <select id="hm-detail-strat">
                ${okRows.map(r => `<option value="${esc(r.id)}">${esc(r.label)}</option>`).join('')}
              </select>
            </label>
          </div>
          <div class="table-scroll">
            <table class="four-table dash-table">
              <thead><tr><th>전략</th><th>최고 수익 월</th><th>최악의 수익 월</th><th>상승 월 비율</th><th>월간 변동성</th></tr></thead>
              <tbody>
                ${okRows.map(r => {
                  const ms = r.monthlySummary || {};
                  return `<tr>
                    <th><i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}</th>
                    <td>${ms.best ? `${esc(ms.best.month)} (${fmtPctHtml(ms.best.return, true)})` : '—'}</td>
                    <td>${ms.worst ? `${esc(ms.worst.month)} (${fmtPctHtml(ms.worst.return, true)})` : '—'}</td>
                    <td>${isNum(ms.positiveRate) ? (ms.positiveRate * 100).toFixed(1) + '%' : '—'}</td>
                    <td>${fmtPct(ms.monthlyVolatility, false)}</td>
                  </tr>`;
                }).join('')}
              </tbody>
            </table>
          </div>
          <div id="hm-yearly-grid" class="table-scroll" style="margin-top:12px"></div>
        </div>
      </section>
    `;

    function drawLineChart() {
      const targetRows = soloId ? okRows.filter(r => r.id === soloId) : okRows;
      const dates = (okRows[0].points || []).map(p => p.date);
      const effectiveFocus = soloId || focusId;

      const series = targetRows.map(r => {
        const pts = r.points || [];
        const vals = pts.map(p => yMode === 'pct'
          ? (isNum(p.nav) ? Number(((p.nav - 1) * 100).toFixed(3)) : null)
          : (isNum(p.value) ? Math.round(p.value) : null));
        const s = {
          name: r.label,
          type: 'line',
          showSymbol: false,
          smooth: false,
          lineStyle: { width: r.id === effectiveFocus ? 2.6 : 1.8, color: colorMap[r.id] },
          itemStyle: { color: colorMap[r.id] },
          data: vals,
        };
        if (r.id === effectiveFocus) {
          if (showMarkers && (r.enrichedTrades || r.trades || []).length) {
            const pointMap = new Map(pts.map((p, idx) => [p.date, vals[idx]]));
            const tList = (r.enrichedTrades || r.trades || []).slice(0, 120);
            const marks = [];
            for (const t of tList) {
              const d = t.execDate || (t.date || '').slice(0, 10);
              // Map execution date to nearest valuation point
              let yv = pointMap.get(d);
              let xd = d;
              if (yv == null) {
                const nextIdx = dates.findIndex(x => x >= d);
                if (nextIdx >= 0) { xd = dates[nextIdx]; yv = vals[nextIdx]; }
              }
              if (yv == null) continue;
              const isBuy = t.side === '매수';
              marks.push({
                name: `${t.symbol} ${t.tradeType || t.side}`,
                coord: [xd, yv],
                symbol: isBuy ? 'triangle' : 'pin',
                symbolSize: isBuy ? 10 : 12,
                itemStyle: { color: isBuy ? '#d13838' : '#2253c7' },
                value: `${t.symbol} ${t.side}`,
              });
            }
            if (marks.length) s.markPoint = { data: marks, label: { show: false } };
          }
          const dd = r.drawdownAnalysis;
          if (showMddArea && dd && dd.peakDate && dd.troughDate && dd.mdd < -1e-6) {
            s.markArea = {
              silent: true,
              itemStyle: { color: 'rgba(201, 53, 53, 0.08)' },
              label: { show: true, position: 'insideTop', color: '#9f2424', fontSize: 11, formatter: `MDD ${fmtPct(dd.mdd, false)}` },
              data: [[{ xAxis: dd.peakDate }, { xAxis: dd.troughDate }]],
            };
          }
        }
        return s;
      });

      if (yMode === 'pct' && series.length) {
        series[0].markLine = {
          silent: true, symbol: 'none',
          lineStyle: { type: 'dashed', color: '#94a3b8', width: 1 },
          label: { formatter: '0%', color: '#64748b' },
          data: [{ yAxis: 0 }],
        };
      }

      const chart = mountChart($('#ret-line-chart', root), 'ret-line', {
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'cross' },
          formatter: params => {
            if (!params || !params.length) return '';
            const day = params[0].axisValue;
            const rowsHtml = params.map(p => {
              const v = p.data;
              const txt = v == null ? '—' : (yMode === 'pct' ? `${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%` : fmtMoney(v));
              return `<div style="display:flex;justify-content:space-between;gap:14px"><span>${p.marker}${esc(p.seriesName)}</span><strong>${txt}</strong></div>`;
            }).join('');
            return `<div style="font-weight:700;margin-bottom:4px">${esc(day)}</div>${rowsHtml}`;
          },
        },
        legend: { type: 'scroll', bottom: 38, icon: 'rect', itemWidth: 12, itemHeight: 4 },
        grid: { left: 66, right: 24, top: 24, bottom: 86 },
        xAxis: { type: 'category', data: dates, boundaryGap: false },
        yAxis: {
          type: 'value',
          scale: yMode === 'value',
          axisLabel: { formatter: v => yMode === 'pct' ? v.toFixed(1) + '%' : (v >= 1e6 ? (v / 1e4).toLocaleString('ko-KR') + '만' : v.toLocaleString('ko-KR')) },
        },
        dataZoom: [
          { type: 'inside', xAxisIndex: 0 },
          { type: 'slider', xAxisIndex: 0, bottom: 6, height: 22 },
        ],
        series,
      });

      $('#ret-reset-zoom', root).onclick = () => {
        if (chart) chart.dispatchAction({ type: 'dataZoom', start: 0, end: 100 });
      };
    }

    function drawHeatmap() {
      const months = yearFilter === 'all' ? allMonths : allMonths.filter(m => m.startsWith(yearFilter));
      const yLabels = okRows.map(r => r.label);
      const cellMeta = new Map();
      const heatData = [];
      let maxAbs = 2;

      okRows.forEach((r, yIdx) => {
        const byMonth = Object.fromEntries((r.monthlyDetails || []).map(x => [x.month, x]));
        months.forEach((ym, xIdx) => {
          const rec = byMonth[ym];
          if (rec && isNum(rec.return)) {
            const pctVal = Number((rec.return * 100).toFixed(2));
            maxAbs = Math.max(maxAbs, Math.abs(pctVal));
            heatData.push([xIdx, yIdx, pctVal]);
            cellMeta.set(`${xIdx}:${yIdx}`, { strategy: r.label, ...rec, pctVal });
          } else {
            heatData.push([xIdx, yIdx, '-']);
          }
        });
      });

      const hmEl = $('#ret-heatmap', root);
      hmEl.style.height = Math.max(220, okRows.length * 42 + 95) + 'px';

      const chart = mountChart(hmEl, 'ret-heatmap', {
        tooltip: {
          position: 'top',
          formatter: p => {
            const meta = cellMeta.get(`${p.data[0]}:${p.data[1]}`);
            if (!meta) return '데이터 없음';
            return `<strong>${esc(meta.strategy)} · ${esc(meta.month)}</strong>${meta.isPartial ? ' (부분 기간)' : ''}<br>월별 수익률: <strong>${meta.pctVal > 0 ? '+' : ''}${meta.pctVal.toFixed(2)}%</strong><br>관측 기간: ${esc(meta.startDate)} ~ ${esc(meta.endDate)} (${meta.days}일)`;
          },
        },
        grid: { left: 135, right: 24, top: 20, bottom: 54 },
        xAxis: { type: 'category', data: months, splitArea: { show: true } },
        yAxis: { type: 'category', data: yLabels, splitArea: { show: true } },
        visualMap: {
          min: -Math.ceil(maxAbs),
          max: Math.ceil(maxAbs),
          calculable: false,
          orient: 'horizontal',
          left: 'center',
          bottom: 4,
          inRange: { color: ['#1d4ed8', '#93c5fd', '#f8fafc', '#fca5a5', '#c93535'] },
          formatter: v => (v > 0 ? '+' : '') + Number(v).toFixed(0) + '%',
        },
        series: [{
          type: 'heatmap',
          data: heatData,
          label: {
            show: months.length <= 24,
            fontSize: 11,
            formatter: p => {
              const meta = cellMeta.get(`${p.data[0]}:${p.data[1]}`);
              if (!meta) return '';
              return (meta.pctVal > 0 ? '+' : '') + meta.pctVal.toFixed(1) + '%' + (meta.isPartial ? '*' : '');
            },
          },
          emphasis: { itemStyle: { shadowBlur: 6, shadowColor: 'rgba(0,0,0,0.2)' } },
        }],
      });

      if (chart) {
        chart.on('click', params => {
          const meta = cellMeta.get(`${params.data[0]}:${params.data[1]}`);
          if (!meta) return;
          $('#hm-cell-detail', root).innerHTML = `
            <strong>${esc(meta.strategy)} · ${esc(meta.month)}</strong>${meta.isPartial ? ' <span class="hub-badge insuff">부분 기간</span>' : ''}
            · 월 수익률 ${fmtPctHtml(meta.return, true)} · 기간 ${esc(meta.startDate)} ~ ${esc(meta.endDate)} (${meta.days}일)
          `;
        });
      }
    }

    function drawYearlyDetail() {
      const r = okRows.find(x => x.id === detailStratId) || okRows[0];
      const byYear = {};
      for (const m of (r.monthlyDetails || [])) {
        byYear[m.year] = byYear[m.year] || {};
        byYear[m.year][Number(m.month.slice(5, 7))] = m;
      }
      const ys = Object.keys(byYear).sort();
      $('#hm-yearly-grid', root).innerHTML = ys.length ? `
        <table class="four-table dash-table">
          <thead><tr><th>연도</th>${Array.from({ length: 12 }, (_, i) => `<th>${i + 1}월</th>`).join('')}</tr></thead>
          <tbody>
            ${ys.map(y => `<tr><th>${y}년</th>${Array.from({ length: 12 }, (_, i) => {
              const m = byYear[y][i + 1];
              if (!m || !isNum(m.return)) return '<td class="num-na">—</td>';
              const bg = m.return > 0 ? `rgba(201,53,53,${Math.min(0.28, Math.abs(m.return) * 2.2)})` : m.return < 0 ? `rgba(34,83,199,${Math.min(0.28, Math.abs(m.return) * 2.2)})` : 'transparent';
              return `<td style="background:${bg}" title="${esc(m.startDate)}~${esc(m.endDate)}${m.isPartial ? ' (부분 기간)' : ''}">${fmtPct(m.return, true)}${m.isPartial ? '*' : ''}</td>`;
            }).join('')}</tr>`).join('')}
          </tbody>
        </table>` : '<p class="field-note">월별 데이터가 없습니다.</p>';
    }

    root.querySelectorAll('[data-ymode]').forEach(btn => {
      btn.onclick = () => {
        yMode = btn.dataset.ymode;
        root.querySelectorAll('[data-ymode]').forEach(b => b.classList.toggle('active', b === btn));
        drawLineChart();
      };
    });
    $('#ret-solo', root).onchange = e => { soloId = e.target.value; drawLineChart(); };
    $('#ret-focus', root).onchange = e => { focusId = e.target.value; drawLineChart(); };
    $('#ret-markers', root).onchange = e => { showMarkers = e.target.checked; drawLineChart(); };
    $('#ret-mdd', root).onchange = e => { showMddArea = e.target.checked; drawLineChart(); };
    $('#hm-year', root).onchange = e => { yearFilter = e.target.value; drawHeatmap(); };
    $('#hm-detail-strat', root).onchange = e => { detailStratId = e.target.value; drawYearlyDetail(); };

    drawLineChart();
    drawHeatmap();
    drawYearlyDetail();
  }

  /* =========================================================================
     TAB 3: 매매 기록 — 핵심 기능 (주가 차트 위 AI 매매 시점 표시 + 상세 패널)
     ========================================================================= */
  function renderTradesTab(root, { rows, okRows, colorMap, priceSeries, nameMap, symbols, cfg, aiComp, priceMismatch = false }) {
    const availSymbols = symbols.length ? symbols : Object.keys(priceSeries);
    if (!availSymbols.length) {
      root.innerHTML = '<section class="panel"><p class="field-note">표시할 종목 데이터가 없습니다.</p></section>';
      return;
    }

    let selectedSymbol = availSymbols[0];
    let selectedStratIds = new Set(okRows.map(r => r.id));
    let rangeDays = 0; // 0 = 전체
    let showMarkers = true;
    let showSma20 = true;
    let showSma60 = true;
    let chartType = 'line'; // 'candle' only if real OHLC exists
    let tableSideFilter = 'all';

    // Build no-trade state cards (3 states: HOLD / TARGET no fill / failed or missing)
    function noTradeNoticeHtml() {
      const notes = [];
      for (const r of rows) {
        if (r.status !== 'completed') {
          notes.push(`<li><strong>${esc(r.label)}</strong> · <span class="hub-badge fail">판단·계산 미완료</span> ${esc(r.message || '호출 실패 또는 자료 부족으로 체결 기록이 없습니다.')}</li>`);
          continue;
        }
        const fills = (r.enrichedTrades || r.trades || []).filter(t => t.symbol === selectedSymbol);
        if (fills.length > 0) continue;
        if (r.category === 'agent' && aiComp) {
          const beh = (aiComp.behaviors || []).find(b => b.id === r.id || b.model === r.model);
          if (beh) {
            if (beh.totalDecisions === 0) {
              notes.push(`<li><strong>${esc(r.label)}</strong> · <span class="hub-badge fail">호출 실패 / 미판단</span> 저장된 AI 판단 기록이 없어 체결이 발생하지 않았습니다.</li>`);
            } else if (beh.targetDecisions === 0 && beh.holdDecisions > 0) {
              notes.push(`<li><strong>${esc(r.label)}</strong> · <span class="hub-badge custom">HOLD 선택</span> 총 ${beh.holdDecisions}회 판단 모두 기존 보유 유지(HOLD)를 선택해 거래가 없었습니다.</li>`);
            } else if (beh.targetNoFillCount > 0) {
              notes.push(`<li><strong>${esc(r.label)}</strong> · <span class="hub-badge insuff">목표 비중 제안 · 미체결</span> 목표 비중을 제안했으나 ${esc(labelFor(selectedSymbol, nameMap))}에 대한 실제 체결은 발생하지 않았습니다.</li>`);
            } else {
              notes.push(`<li><strong>${esc(r.label)}</strong> · <span class="hub-badge custom">해당 종목 무거래</span> ${esc(labelFor(selectedSymbol, nameMap))}에 대한 매수·매도 체결이 없었습니다.</li>`);
            }
            continue;
          }
        }
        notes.push(`<li><strong>${esc(r.label)}</strong> · <span class="hub-badge custom">해당 종목 무거래</span> 기간 내 ${esc(labelFor(selectedSymbol, nameMap))} 매매 체결이 0건입니다.</li>`);
      }
      if (!notes.length) return '';
      return `<div class="dash-notice-box"><strong>체결 없는 전략 상태 구분 (${esc(labelFor(selectedSymbol, nameMap))})</strong><ul>${notes.join('')}</ul></div>`;
    }

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>주가 차트 위 전략별 매매 시점</h3>
            <p class="field-note" id="tr-basis-note">배당·분할 반영 수정종가 기준 모의 체결입니다. 매매 마커를 클릭하면 판단 시각·체결 시각·수량·비용·AI 판단 근거를 확인할 수 있습니다.</p>
          </div>
          <div class="dash-controls">
            <label class="ctrl-inline">종목
              <select id="tr-symbol">
                ${availSymbols.map(s => `<option value="${esc(s)}">${esc(labelFor(s, nameMap) + (labelFor(s, nameMap) !== s ? ` (${s})` : ''))}</option>`).join('')}
              </select>
            </label>
            <label class="ctrl-inline">기간
              <select id="tr-range">
                <option value="0">전체 기간</option>
                <option value="30">최근 1개월</option>
                <option value="90">최근 3개월</option>
                <option value="180">최근 6개월</option>
                <option value="365">최근 1년</option>
              </select>
            </label>
            <label class="ctrl-check"><input type="checkbox" id="tr-markers" checked> 매매 마커</label>
            <label class="ctrl-check"><input type="checkbox" id="tr-sma20" checked> SMA 20</label>
            <label class="ctrl-check"><input type="checkbox" id="tr-sma60" checked> SMA 60</label>
            <button type="button" class="button secondary small" id="tr-candle-toggle" hidden>캔들 차트</button>
          </div>
        </div>

        <div class="tr-strat-bar" role="group" aria-label="비교 전략 선택">
          <span class="tr-strat-bar-label">표시 전략:</span>
          <button type="button" class="chip-btn" id="tr-all-strats">전체 선택</button>
          ${okRows.map(r => `<label class="strat-pill"><input type="checkbox" name="trStrat" value="${esc(r.id)}" checked><i class="swatch" style="background:${colorMap[r.id]}"></i><span>${esc(r.label)}</span></label>`).join('')}
        </div>

        <div id="tr-price-chart" class="dash-chart-xl"></div>

        <div id="tr-marker-detail" class="dash-trade-inspector">
          <div class="inspector-empty">주가 차트의 매수(▲)·매도(▼) 마커나 아래 체결 내역 행을 클릭하면 상세 정보와 AI 판단 근거가 여기에 표시됩니다.</div>
        </div>

        <div id="tr-notrade-area"></div>
      </section>

      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>체결 내역 상세</h3>
            <p class="field-note">판단 시점(신호 확정)과 실제 체결 시점(이후 거래일 종가)을 구분해 표시합니다. 행을 클릭하면 상단 상세 패널에 표시됩니다.</p>
          </div>
          <div class="dash-controls">
            <label class="ctrl-inline">매매 구분
              <select id="tr-side-filter">
                <option value="all">전체</option>
                <option value="매수">매수만</option>
                <option value="매도">매도만</option>
              </select>
            </label>
          </div>
        </div>
        <div id="tr-table-wrap"></div>
      </section>
    `;

    function showTradeDetail(t, stratRow) {
      const box = $('#tr-marker-detail', root);
      const isBuy = t.side === '매수';
      box.innerHTML = `
        <div class="inspector-head">
          <div class="inspector-title">
            <i class="swatch" style="background:${colorMap[stratRow.id]}"></i>
            <strong>${esc(stratRow.label)}</strong>
            <span class="hub-badge ${isBuy ? 'fail' : 'custom'}">${esc(t.tradeType || t.side)}</span>
            <span>${esc(shortName(t.name || labelFor(t.symbol, nameMap)))} <small class="muted-inline">(${esc(t.symbol)})</small></span>
          </div>
          <span class="field-note">판단일 ${esc(t.signalDate || '—')} → 체결일 ${esc(t.execDate || '—')}</span>
        </div>
        <dl class="inspector-grid">
          <div><dt>AI·전략 판단 시각</dt><dd>${esc(fmtDateTime(t.signalAt))}</dd></div>
          <div><dt>실제 모의 체결 시각</dt><dd>${esc(fmtDateTime(t.date))}</dd></div>
          <div><dt>체결 가격 (수정주가)</dt><dd class="num">${fmtPrice(t.price, t.currency)}</dd></div>
          <div><dt>거래 수량</dt><dd class="num">${isNum(t.units) ? t.units.toFixed(4) : '—'}</dd></div>
          <div><dt>거래 금액 (원화)</dt><dd class="num">${fmtMoney(t.amountKRW)}</dd></div>
          <div><dt>적용 환율</dt><dd class="num">${t.currency === 'USD' && isNum(t.fx) ? t.fx.toFixed(2) + '원/USD' : '원화 자산'}</dd></div>
          <div><dt>거래·환전 비용</dt><dd class="num">${fmtMoney(t.totalCostKRW)} <small class="muted-inline">(매매 ${fmtMoney(t.feeKRW)} + 환전 ${fmtMoney(t.fxFeeKRW)})</small></dd></div>
          <div><dt>거래 전 → 후 비중</dt><dd class="num">${isNum(t.weightBefore) ? t.weightBefore.toFixed(1) + '%' : '—'} → ${isNum(t.weightAfter) ? t.weightAfter.toFixed(1) + '%' : '—'}</dd></div>
          <div><dt>실현손익 (매도 시)</dt><dd>${isNum(t.realizedPnlKRW) ? `${fmtMoney(t.realizedPnlKRW)} (${fmtPctHtml(t.realizedPnlPct, true)})` : '—'}</dd></div>
        </dl>
        <div class="inspector-reason">
          <strong>판단 근거 (저장된 기록):</strong>
          <p>${t.reason ? esc(cleanProse(t.reason, nameMap)) : '저장된 별도 판단 근거가 없습니다.'}</p>
        </div>
      `;
    }

    function drawPriceChartAndTable() {
      const ps = priceSeries[selectedSymbol];
      const chartEl = $('#tr-price-chart', root);
      $('#tr-notrade-area', root).innerHTML = noTradeNoticeHtml();

      const candleBtn = $('#tr-candle-toggle', root);
      if (ps && ps.hasOHLC) {
        candleBtn.hidden = false;
      } else {
        candleBtn.hidden = true;
        chartType = 'line';
      }

      if (!ps || !ps.bars || !ps.bars.length) {
        const prev = activeCharts.get('tr-price');
        if (prev) { try { prev.dispose(); } catch {} activeCharts.delete('tr-price'); }
        chartEl.innerHTML = priceMismatch
          ? `<div class="dash-empty">실행 당시 시세를 검증할 수 없어 주가와 매매 지점을 함께 표시하지 않습니다. 아래 체결 내역 표에서 당시 저장된 매매 기록을 확인할 수 있습니다.</div>`
          : `<div class="dash-empty">이 저장 결과에는 ${esc(selectedSymbol)}의 일별 가격 시계열이 포함되지 않아 주가 차트를 표시할 수 없습니다. 아래 체결 내역 표에서 매매 기록을 확인할 수 있습니다.</div>`;
      } else {
        chartEl.innerHTML = '';
        $('#tr-basis-note', root).textContent = `${ps.name} (${ps.symbol}) · ${ps.basisLabel}${ps.hasOHLC ? ' · 실제 OHLC 데이터 확보' : ' · 종가 기준 선 차트(임의 OHLC 미생성)'} · 마커를 클릭하면 상세 정보를 확인합니다.`;

        let bars = ps.bars;
        if (rangeDays > 0 && bars.length > 1) {
          const endMs = Date.parse(bars[bars.length - 1].date);
          const cutoffMs = endMs - rangeDays * 86400000;
          const sliced = bars.filter(b => Date.parse(b.date) >= cutoffMs);
          if (sliced.length >= 2) bars = sliced;
        }

        const dates = bars.map(b => b.date);
        const dateSet = new Set(dates);
        const priceByDate = new Map(bars.map(b => [b.date, b.price]));
        const cur = ps.currency;

        const series = [];
        if (chartType === 'candle' && ps.hasOHLC) {
          series.push({
            name: ps.name,
            type: 'candlestick',
            data: bars.map(b => [b.open, b.close, b.low, b.high]),
            itemStyle: { color: '#c93535', color0: '#2253c7', borderColor: '#c93535', borderColor0: '#2253c7' },
          });
        } else {
          series.push({
            name: ps.name + ' (수정종가)',
            type: 'line',
            showSymbol: false,
            lineStyle: { width: 2, color: '#1b2434' },
            itemStyle: { color: '#1b2434' },
            areaStyle: { color: 'rgba(41, 82, 204, 0.05)' },
            data: bars.map(b => b.price),
          });
        }

        if (showSma20) {
          series.push({
            name: 'SMA 20', type: 'line', showSymbol: false,
            lineStyle: { width: 1.3, color: '#d97706', type: 'dashed' },
            itemStyle: { color: '#d97706' },
            data: bars.map(b => b.sma20),
          });
        }
        if (showSma60) {
          series.push({
            name: 'SMA 60', type: 'line', showSymbol: false,
            lineStyle: { width: 1.3, color: '#7c4dff', type: 'dotted' },
            itemStyle: { color: '#7c4dff' },
            data: bars.map(b => b.sma60),
          });
        }

        // Trade scatter markers per selected strategy with same-day vertical offset separation
        const dayCounts = new Map();
        const activeStrats = okRows.filter(r => selectedStratIds.has(r.id));
        if (showMarkers) {
          for (const r of activeStrats) {
            const stratTrades = (r.enrichedTrades || r.trades || []).filter(t => t.symbol === selectedSymbol);
            const buyPoints = [];
            const sellPoints = [];
            for (const t of stratTrades) {
              let xd = t.execDate || (t.date || '').slice(0, 10);
              if (!dateSet.has(xd)) {
                const nearest = dates.find(d => d >= xd);
                if (!nearest) continue;
                xd = nearest;
              }
              const yPrice = isNum(t.price) ? t.price : priceByDate.get(xd);
              if (!isNum(yPrice)) continue;
              const isBuy = t.side === '매수';
              const slotKey = `${xd}:${isBuy ? 'B' : 'S'}`;
              const slot = dayCounts.get(slotKey) || 0;
              dayCounts.set(slotKey, slot + 1);
              const offsetY = isBuy ? (14 + slot * 14) : (-14 - slot * 14);
              const isPartial = t.tradeType === '분할·추가 매수' || t.tradeType === '부분 매도';
              const pt = {
                value: [xd, yPrice],
                symbolOffset: [0, offsetY],
                symbolSize: isPartial ? 11 : 14,
                tradeObj: t,
                stratRow: r,
              };
              if (isBuy) buyPoints.push(pt);
              else sellPoints.push(pt);
            }
            if (buyPoints.length) {
              series.push({
                name: `${r.label} 매수`,
                type: 'scatter',
                symbol: 'triangle',
                itemStyle: { color: colorMap[r.id], borderColor: '#ffffff', borderWidth: 1.5 },
                z: 10,
                data: buyPoints,
              });
            }
            if (sellPoints.length) {
              series.push({
                name: `${r.label} 매도`,
                type: 'scatter',
                symbol: 'triangle',
                symbolRotate: 180,
                itemStyle: { color: '#ffffff', borderColor: colorMap[r.id], borderWidth: 2.2 },
                z: 10,
                data: sellPoints,
              });
            }
          }
        }

        const chart = mountChart(chartEl, 'tr-price', {
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'cross' },
            formatter: params => {
              if (!params || !params.length) return '';
              const d = params[0].axisValue;
              const items = params.map(p => {
                if (p.seriesType === 'scatter' && p.data?.tradeObj) {
                  const t = p.data.tradeObj;
                  return `<div style="margin-top:4px;padding-top:4px;border-top:1px solid #e2e8f0"><strong>${esc(p.data.stratRow.label)} · ${esc(t.tradeType || t.side)}</strong><br>체결가 ${fmtPrice(t.price, t.currency)} · ${fmtMoney(t.amountKRW)}<br><small>판단 ${esc(t.signalDate)} → 체결 ${esc(t.execDate)}</small>${t.reason ? `<br><small style="color:#475569">${esc(cleanProse(t.reason, nameMap).slice(0, 72))}</small>` : ''}</div>`;
                }
                if (Array.isArray(p.data)) {
                  return `<div>${p.marker}${esc(p.seriesName)}: 종가 ${fmtPrice(p.data[1], cur)}</div>`;
                }
                return `<div>${p.marker}${esc(p.seriesName)}: <strong>${fmtPrice(p.data, cur)}</strong></div>`;
              }).join('');
              return `<div style="font-weight:700;margin-bottom:4px">${esc(d)}</div>${items}`;
            },
          },
          legend: { type: 'scroll', bottom: 38 },
          grid: { left: 72, right: 24, top: 20, bottom: 86 },
          xAxis: { type: 'category', data: dates, boundaryGap: false },
          yAxis: {
            type: 'value',
            scale: true,
            axisLabel: { formatter: v => fmtPrice(v, cur) },
          },
          dataZoom: [
            { type: 'inside', xAxisIndex: 0 },
            { type: 'slider', xAxisIndex: 0, bottom: 6, height: 22 },
          ],
          series,
        });

        if (chart) {
          chart.on('click', params => {
            if (params.seriesType === 'scatter' && params.data?.tradeObj) {
              showTradeDetail(params.data.tradeObj, params.data.stratRow);
            }
          });
        }
      }

      // Render trades table for selected symbol & strategies
      const allTrades = [];
      for (const r of okRows) {
        if (!selectedStratIds.has(r.id)) continue;
        for (const t of (r.enrichedTrades || r.trades || [])) {
          if (t.symbol !== selectedSymbol) continue;
          if (tableSideFilter !== 'all' && t.side !== tableSideFilter) continue;
          allTrades.push({ t, r });
        }
      }
      allTrades.sort((a, b) => (b.t.date || '').localeCompare(a.t.date || ''));

      const wrap = $('#tr-table-wrap', root);
      if (!allTrades.length) {
        wrap.innerHTML = '<p class="field-note">선택한 조건에 해당하는 체결 기록이 없습니다.</p>';
      } else {
        wrap.innerHTML = `
          <div class="table-scroll">
            <table class="four-table dash-table clickable-rows">
              <thead><tr><th>전략</th><th>구분</th><th>판단일</th><th>체결일</th><th>체결가</th><th>수량</th><th>거래금액</th><th>비용</th><th>전→후 비중</th><th>실현손익</th><th>판단 근거</th></tr></thead>
              <tbody>
                ${allTrades.slice(0, 300).map(({ t, r }, idx) => `<tr data-tr-idx="${idx}">
                  <th><i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}</th>
                  <td><span class="hub-badge ${t.side === '매수' ? 'fail' : 'custom'}">${esc(t.tradeType || t.side)}</span></td>
                  <td>${esc(t.signalDate || '—')}</td>
                  <td>${esc(t.execDate || '—')}</td>
                  <td>${fmtPrice(t.price, t.currency)}</td>
                  <td>${isNum(t.units) ? t.units.toFixed(4) : '—'}</td>
                  <td>${fmtMoney(t.amountKRW)}</td>
                  <td>${fmtMoney(t.totalCostKRW)}</td>
                  <td>${isNum(t.weightBefore) ? t.weightBefore.toFixed(1) + '%' : '—'}→${isNum(t.weightAfter) ? t.weightAfter.toFixed(1) + '%' : '—'}</td>
                  <td>${isNum(t.realizedPnlKRW) ? fmtMoney(t.realizedPnlKRW) : '—'}</td>
                  <td class="reason-cell">${esc(cleanProse(t.reason, nameMap) || '—')}</td>
                </tr>`).join('')}
              </tbody>
            </table>
          </div>`;
        wrap.querySelectorAll('tr[data-tr-idx]').forEach(tr => {
          tr.onclick = () => {
            const pair = allTrades[Number(tr.dataset.trIdx)];
            if (pair) {
              showTradeDetail(pair.t, pair.r);
              $('#tr-marker-detail', root).scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            }
          };
        });
      }
    }

    $('#tr-symbol', root).onchange = e => { selectedSymbol = e.target.value; drawPriceChartAndTable(); };
    $('#tr-range', root).onchange = e => { rangeDays = Number(e.target.value); drawPriceChartAndTable(); };
    $('#tr-markers', root).onchange = e => { showMarkers = e.target.checked; drawPriceChartAndTable(); };
    $('#tr-sma20', root).onchange = e => { showSma20 = e.target.checked; drawPriceChartAndTable(); };
    $('#tr-sma60', root).onchange = e => { showSma60 = e.target.checked; drawPriceChartAndTable(); };
    $('#tr-side-filter', root).onchange = e => { tableSideFilter = e.target.value; drawPriceChartAndTable(); };
    $('#tr-candle-toggle', root).onclick = e => {
      chartType = chartType === 'line' ? 'candle' : 'line';
      e.target.textContent = chartType === 'candle' ? '선 차트' : '캔들 차트';
      drawPriceChartAndTable();
    };
    $('#tr-all-strats', root).onclick = () => {
      const allSelected = selectedStratIds.size === okRows.length;
      selectedStratIds = allSelected ? new Set([okRows[0]?.id].filter(Boolean)) : new Set(okRows.map(r => r.id));
      root.querySelectorAll('[name="trStrat"]').forEach(cb => { cb.checked = selectedStratIds.has(cb.value); });
      drawPriceChartAndTable();
    };
    root.querySelectorAll('[name="trStrat"]').forEach(cb => {
      cb.onchange = () => {
        if (cb.checked) selectedStratIds.add(cb.value);
        else selectedStratIds.delete(cb.value);
        drawPriceChartAndTable();
      };
    });

    drawPriceChartAndTable();
  }

  /* =========================================================================
     TAB 4: 위험 분석 (위험 대비 수익률 산점도 + 최대낙폭 Drawdown 차트·표)
     ========================================================================= */
  function renderRiskTab(root, { okRows, colorMap }) {
    if (!okRows.length) {
      root.innerHTML = '<section class="panel"><p class="field-note">완료된 백테스트 결과가 없습니다.</p></section>';
      return;
    }
    let xAxisKey = 'volatility'; // 'volatility' | 'mddAbs'
    let yAxisKey = 'cagr';       // 'cagr' | 'twr'

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>위험 대비 수익률 산점도</h3>
            <p class="field-note">왼쪽 위(낮은 위험 · 높은 수익률)에 가까울수록 위험 대비 성과가 우수합니다. 점선은 비교 대상 전략들의 단순 평균 기준선입니다.</p>
          </div>
          <div class="dash-controls">
            <label class="ctrl-inline">X축 (위험)
              <select id="rk-x">
                <option value="volatility">연환산 변동성 (%)</option>
                <option value="mddAbs">최대낙폭 절댓값 (%)</option>
              </select>
            </label>
            <label class="ctrl-inline">Y축 (수익)
              <select id="rk-y">
                <option value="cagr">연환산 수익률 CAGR (%)</option>
                <option value="twr">누적 수익률 TWR (%)</option>
              </select>
            </label>
          </div>
        </div>
        <div id="rk-scatter" class="dash-chart-md"></div>
        <div id="rk-scatter-detail" class="dash-detail-box">산점도의 전략 점을 클릭하면 상세 위험·수익 지표를 확인할 수 있습니다.</div>
      </section>

      <section class="panel">
        <h3>최대낙폭 (Drawdown) 추이</h3>
        <p class="field-note">직전 최고점 대비 하락 폭의 일별 추이입니다.</p>
        <div id="rk-dd-chart" class="dash-chart-md"></div>
        <div class="table-scroll" style="margin-top:16px">
          <table class="four-table dash-table">
            <thead>
              <tr>
                <th>전략</th><th>최대낙폭 (MDD)</th><th>고점 발생일</th><th>저점 발생일</th>
                <th>고점 회복일</th><th>하락 기간</th><th>회복 기간</th><th>최대 고점 미만 기간</th><th>최대 연속 손실일</th><th>하방 변동성</th>
              </tr>
            </thead>
            <tbody>
              ${okRows.map(r => {
                const dd = r.drawdownAnalysis || {};
                const recText = dd.mdd != null && dd.mdd < -1e-6
                  ? (dd.recoveryDate ? esc(dd.recoveryDate) : '<span class="hub-badge fail">미회복</span>')
                  : '낙폭 없음';
                return `<tr>
                  <th><i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}</th>
                  <td>${fmtPctHtml(r.metrics.mdd, false)}</td>
                  <td>${esc(dd.peakDate || '—')}</td>
                  <td>${esc(dd.troughDate || '—')}</td>
                  <td>${recText}</td>
                  <td>${dd.declineDays != null ? dd.declineDays + '일' : '—'}</td>
                  <td>${dd.recoveryDays != null ? dd.recoveryDays + '일' : (dd.mdd < -1e-6 ? '미회복' : '—')}</td>
                  <td>${dd.maxUnderwaterDays != null ? dd.maxUnderwaterDays + '일' : '—'}</td>
                  <td>${dd.maxConsecutiveLossDays != null ? dd.maxConsecutiveLossDays + '일' : '—'}</td>
                  <td>${fmtPct(r.metrics.downsideVolatility, false)}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      </section>
    `;

    function drawScatter() {
      const xGetter = r => xAxisKey === 'volatility' ? (isNum(r.metrics.volatility) ? r.metrics.volatility * 100 : null) : (isNum(r.metrics.mdd) ? Math.abs(r.metrics.mdd) * 100 : null);
      const yGetter = r => yAxisKey === 'cagr' ? (isNum(r.metrics.cagr) ? r.metrics.cagr * 100 : null) : (isNum(r.metrics.twr) ? r.metrics.twr * 100 : null);
      const xName = xAxisKey === 'volatility' ? '연환산 변동성 (%)' : '최대낙폭 절댓값 (%)';
      const yName = yAxisKey === 'cagr' ? 'CAGR (%)' : '누적 수익률 (%)';

      const validPts = okRows.map(r => ({ r, x: xGetter(r), y: yGetter(r) })).filter(p => isNum(p.x) && isNum(p.y));
      const avgX = validPts.length ? validPts.reduce((a, b) => a + b.x, 0) / validPts.length : null;
      const avgY = validPts.length ? validPts.reduce((a, b) => a + b.y, 0) / validPts.length : null;

      const series = validPts.map(({ r, x, y }, idx) => ({
        name: r.label,
        type: 'scatter',
        symbolSize: 16,
        itemStyle: { color: colorMap[r.id], borderColor: '#fff', borderWidth: 1.5 },
        label: { show: true, position: 'top', formatter: () => r.label, fontSize: 11, color: '#334155' },
        data: [{ value: [Number(x.toFixed(2)), Number(y.toFixed(2))], row: r }],
        ...(idx === 0 && isNum(avgX) && isNum(avgY) ? {
          markLine: {
            silent: true, symbol: 'none',
            lineStyle: { type: 'dashed', color: '#94a3b8' },
            data: [
              { xAxis: Number(avgX.toFixed(2)), label: { formatter: `평균 위험 ${avgX.toFixed(1)}%` } },
              { yAxis: Number(avgY.toFixed(2)), label: { formatter: `평균 수익 ${avgY.toFixed(1)}%` } },
            ],
          },
        } : {}),
      }));

      const chart = mountChart($('#rk-scatter', root), 'rk-scatter', {
        tooltip: {
          trigger: 'item',
          formatter: p => {
            const r = p.data?.row;
            if (!r) return '';
            return `<strong>${esc(r.label)}</strong><br>${xName}: ${p.data.value[0]}%<br>${yName}: ${p.data.value[1]}%<br>샤프: ${fmtRatio(r.metrics.sharpe, 2)} · 소르티노: ${fmtRatio(r.metrics.sortino, 2)}`;
          },
        },
        legend: { type: 'scroll', bottom: 4 },
        grid: { left: 66, right: 36, top: 28, bottom: 56 },
        xAxis: { type: 'value', name: xName, nameLocation: 'middle', nameGap: 28, scale: true, axisLabel: { formatter: '{value}%' } },
        yAxis: { type: 'value', name: yName, scale: true, axisLabel: { formatter: '{value}%' } },
        series,
      });
      if (chart) {
        chart.on('click', params => {
          const r = params.data?.row;
          if (!r) return;
          $('#rk-scatter-detail', root).innerHTML = `<strong>${esc(r.label)}</strong> · 누적 수익률 ${fmtPctHtml(r.metrics.twr, true)} · CAGR ${fmtPctHtml(r.metrics.cagr, true)} · 변동성 ${fmtPct(r.metrics.volatility, false)} · MDD ${fmtPctHtml(r.metrics.mdd, false)} · 샤프 ${fmtRatio(r.metrics.sharpe, 2)} · 소르티노 ${fmtRatio(r.metrics.sortino, 2)}`;
        });
      }
    }

    function drawDrawdown() {
      const dates = (okRows[0].points || []).map(p => p.date);
      mountChart($('#rk-dd-chart', root), 'rk-dd', {
        tooltip: {
          trigger: 'axis',
          formatter: params => {
            if (!params || !params.length) return '';
            return `<div style="font-weight:700;margin-bottom:4px">${esc(params[0].axisValue)}</div>` +
              params.map(p => `<div style="display:flex;justify-content:space-between;gap:14px"><span>${p.marker}${esc(p.seriesName)}</span><strong>${isNum(p.data) ? p.data.toFixed(2) + '%' : '—'}</strong></div>`).join('');
          },
        },
        legend: { type: 'scroll', bottom: 38, icon: 'rect', itemWidth: 12, itemHeight: 4 },
        grid: { left: 60, right: 24, top: 18, bottom: 86 },
        xAxis: { type: 'category', data: dates, boundaryGap: false },
        yAxis: { type: 'value', max: 0, axisLabel: { formatter: '{value}%' } },
        dataZoom: [
          { type: 'inside', xAxisIndex: 0 },
          { type: 'slider', xAxisIndex: 0, bottom: 6, height: 22 },
        ],
        series: okRows.map(r => ({
          name: r.label,
          type: 'line',
          showSymbol: false,
          lineStyle: { width: 1.8, color: colorMap[r.id] },
          itemStyle: { color: colorMap[r.id] },
          areaStyle: { opacity: 0.06, color: colorMap[r.id] },
          data: (r.points || []).map(p => isNum(p.drawdown) ? Number((p.drawdown * 100).toFixed(3)) : null),
        })),
      });
    }

    $('#rk-x', root).onchange = e => { xAxisKey = e.target.value; drawScatter(); };
    $('#rk-y', root).onchange = e => { yAxisKey = e.target.value; drawScatter(); };
    drawScatter();
    drawDrawdown();
  }

  /* =========================================================================
     TAB 5: 자산 배분 (100% 누적 영역 + 현금 비중 비교 + 거래 횟수/거래비용)
     ========================================================================= */
  function renderAllocationTab(root, { okRows, colorMap, assetColorMap, symbols, priceSeries, nameMap, cfg }) {
    if (!okRows.length) {
      root.innerHTML = '<section class="panel"><p class="field-note">완료된 백테스트 결과가 없습니다.</p></section>';
      return;
    }

    let primaryId = okRows[0].id;
    let compareId = okRows.length > 1 ? okRows[1].id : '';

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>전략별 자산 비중 변화 (100% 누적 영역)</h3>
            <p class="field-note">매일의 실제 보유 수량·가격·환율로 평가한 실제 자산 비중입니다. AI 목표 비중과 실제 체결 후 비중은 가격 변동과 비용에 따라 다를 수 있습니다. 날짜를 클릭하면 상세 구성을 확인합니다.</p>
          </div>
          <div class="dash-controls">
            <label class="ctrl-inline">전략 1
              <select id="al-strat-1">${okRows.map(r => `<option value="${esc(r.id)}" ${r.id === primaryId ? 'selected' : ''}>${esc(r.label)}</option>`).join('')}</select>
            </label>
            ${okRows.length > 1 ? `<label class="ctrl-inline">비교 전략 2
              <select id="al-strat-2">
                <option value="">단독 보기</option>
                ${okRows.map(r => `<option value="${esc(r.id)}" ${r.id === compareId ? 'selected' : ''}>${esc(r.label)}</option>`).join('')}
              </select>
            </label>` : ''}
          </div>
        </div>
        <div id="al-charts-grid" class="al-grid ${compareId ? 'two-col' : ''}">
          <div><h4 id="al-title-1"></h4><div id="al-chart-1" class="dash-chart-md"></div></div>
          <div id="al-wrap-2" ${compareId ? '' : 'hidden'}><h4 id="al-title-2"></h4><div id="al-chart-2" class="dash-chart-md"></div></div>
        </div>
        <div id="al-date-detail" class="dash-detail-box">그래프에서 특정 날짜를 클릭하면 해당 날짜의 종목별·통화별 실제 평가 비중이 표시됩니다.</div>
      </section>

      <section class="panel">
        <h3>현금 보유 비중 비교</h3>
        <p class="field-note">원화 현금과 외화(USD) 잔액을 기준 통화(원화)로 합산한 전체 현금 보유 비율 추이입니다.</p>
        <div id="al-cash-chart" class="dash-chart-md"></div>
        <div class="table-scroll" style="margin-top:14px">
          <table class="four-table dash-table">
            <thead><tr><th>전략</th><th>평균 현금 비중</th><th>최대 현금 비중</th><th>최소 현금 비중</th><th>전액 현금 보유 일수</th><th>평균 투자 자산 비중</th></tr></thead>
            <tbody>
              ${okRows.map(r => {
                const cs = r.cashStats || {};
                return `<tr>
                  <th><i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}</th>
                  <td>${fmtPct(cs.avgCash, false)}</td>
                  <td>${fmtPct(cs.maxCash, false)}</td>
                  <td>${fmtPct(cs.minCash, false)}</td>
                  <td>${cs.fullCashDays != null ? `${cs.fullCashDays}일 (${fmtPct(cs.fullCashRatio, false)})` : '—'}</td>
                  <td>${fmtPct(cs.avgInvested, false)}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      </section>

      <section class="panel">
        <h3>거래 횟수 및 거래비용 분석</h3>
        <p class="field-note">실제 백테스트 엔진에서 계산된 투자 매매 수수료와 환전비용을 구분해 비교합니다.</p>
        <div class="al-grid two-col">
          <div><h4>거래비용 구성 (매매 수수료 + 환전비용)</h4><div id="al-cost-chart" class="dash-chart-sm"></div></div>
          <div><h4>매수 · 매도 체결 횟수</h4><div id="al-trades-chart" class="dash-chart-sm"></div></div>
        </div>
        <div class="table-scroll" style="margin-top:16px">
          <table class="four-table dash-table">
            <thead><tr><th>전략</th><th>총 거래</th><th>매수</th><th>매도</th><th>매매 수수료</th><th>환전비용</th><th>총 거래비용</th><th>초기자금 대비 비용</th><th>총 거래대금</th><th>회전율</th></tr></thead>
            <tbody>
              ${okRows.map(r => {
                const m = r.metrics || {};
                return `<tr>
                  <th><i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}</th>
                  <td>${m.trades ?? 0}건</td>
                  <td>${m.buyCount ?? '—'}건</td>
                  <td>${m.sellCount ?? '—'}건</td>
                  <td>${fmtMoney(m.tradeCost)}</td>
                  <td>${fmtMoney(m.fxCost)}</td>
                  <td><strong>${fmtMoney(m.cost)}</strong></td>
                  <td>${fmtPct(m.costToCapitalRatio, false)}</td>
                  <td>${fmtMoney(m.totalVolumeKRW)}</td>
                  <td>${isNum(m.turnover) ? m.turnover.toFixed(2) + 'x' : '—'}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
      </section>
    `;

    function renderStackedArea(domEl, titleEl, chartKey, stratId) {
      const r = okRows.find(x => x.id === stratId);
      if (!r) return;
      titleEl.innerHTML = `<i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}`;
      const pts = r.points || [];
      const dates = pts.map(p => p.date);
      const syms = symbols.length ? symbols : Object.keys(pts[0]?.weights || {});
      const series = [
        ...syms.map(s => ({
          name: labelFor(s, nameMap),
          type: 'line', stack: 'alloc', showSymbol: false,
          lineStyle: { width: 1 }, areaStyle: { opacity: 0.85 },
          itemStyle: { color: assetColorMap[s] || '#3b82f6' },
          data: pts.map(p => Number(((p.weights || {})[s] || 0).toFixed(2))),
        })),
        {
          name: '원화 현금', type: 'line', stack: 'alloc', showSymbol: false,
          lineStyle: { width: 1 }, areaStyle: { opacity: 0.8 },
          itemStyle: { color: assetColorMap.__KRW__ },
          data: pts.map(p => isNum(p.cashKRWPct) ? p.cashKRWPct : (isNum(p.cash) && isNum(p.value) && p.value > 0 ? Number((p.cash / p.value * 100).toFixed(2)) : 0)),
        },
        {
          name: '달러 현금', type: 'line', stack: 'alloc', showSymbol: false,
          lineStyle: { width: 1 }, areaStyle: { opacity: 0.8 },
          itemStyle: { color: assetColorMap.__USD__ },
          data: pts.map(p => isNum(p.cashUSDPct) ? p.cashUSDPct : 0),
        },
      ];

      const chart = mountChart(domEl, chartKey, {
        tooltip: {
          trigger: 'axis',
          formatter: params => {
            if (!params || !params.length) return '';
            const day = params[0].axisValue;
            return `<div style="font-weight:700;margin-bottom:4px">${esc(r.label)} · ${esc(day)}</div>` +
              params.map(p => `<div style="display:flex;justify-content:space-between;gap:14px"><span>${p.marker}${esc(p.seriesName)}</span><strong>${Number(p.data || 0).toFixed(1)}%</strong></div>`).join('');
          },
        },
        legend: { type: 'scroll', bottom: 34 },
        grid: { left: 52, right: 16, top: 16, bottom: 78 },
        xAxis: { type: 'category', data: dates, boundaryGap: false },
        yAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%' } },
        dataZoom: [
          { type: 'inside', xAxisIndex: 0 },
          { type: 'slider', xAxisIndex: 0, bottom: 4, height: 20 },
        ],
        series,
      });

      if (chart) {
        chart.on('click', params => {
          const idx = params.dataIndex;
          const p = pts[idx];
          if (!p) return;
          const wHtml = syms.map(s => `${esc(labelFor(s, nameMap))} <strong>${Number((p.weights || {})[s] || 0).toFixed(1)}%</strong>`).join(' · ');
          const fills = (r.enrichedTrades || r.trades || []).filter(t => (t.execDate || (t.date || '').slice(0, 10)) === p.date);
          $('#al-date-detail', root).innerHTML = `
            <strong>${esc(r.label)} · ${esc(p.date)}</strong> (총평가액 ${fmtMoney(p.value)})<br>
            ${wHtml} · 원화 현금 <strong>${Number(p.cashKRWPct || 0).toFixed(1)}%</strong> · 달러 현금 <strong>${Number(p.cashUSDPct || 0).toFixed(1)}%</strong>
            ${fills.length ? `<br><small>당일 체결: ${fills.map(t => `${esc(labelFor(t.symbol, nameMap))} ${esc(t.tradeType || t.side)} ${fmtMoney(t.amountKRW)}`).join(', ')}</small>` : ''}
          `;
        });
      }
    }

    function drawAllocCharts() {
      const grid = $('#al-charts-grid', root);
      const wrap2 = $('#al-wrap-2', root);
      grid.classList.toggle('two-col', Boolean(compareId));
      wrap2.hidden = !compareId;
      renderStackedArea($('#al-chart-1', root), $('#al-title-1', root), 'al-1', primaryId);
      if (compareId) {
        renderStackedArea($('#al-chart-2', root), $('#al-title-2', root), 'al-2', compareId);
      } else {
        const c2 = activeCharts.get('al-2');
        if (c2) { try { c2.dispose(); } catch {} activeCharts.delete('al-2'); }
      }
    }

    function drawCashAndCostCharts() {
      const dates = (okRows[0].points || []).map(p => p.date);
      mountChart($('#al-cash-chart', root), 'al-cash', {
        tooltip: {
          trigger: 'axis',
          formatter: params => params.length ? `<div style="font-weight:700;margin-bottom:4px">${esc(params[0].axisValue)}</div>` + params.map(p => `<div style="display:flex;justify-content:space-between;gap:14px"><span>${p.marker}${esc(p.seriesName)}</span><strong>${Number(p.data || 0).toFixed(1)}%</strong></div>`).join('') : '',
        },
        legend: { type: 'scroll', bottom: 34, icon: 'rect', itemWidth: 12, itemHeight: 4 },
        grid: { left: 54, right: 20, top: 18, bottom: 78 },
        xAxis: { type: 'category', data: dates, boundaryGap: false },
        yAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%' } },
        dataZoom: [{ type: 'inside', xAxisIndex: 0 }, { type: 'slider', xAxisIndex: 0, bottom: 4, height: 20 }],
        series: okRows.map(r => ({
          name: r.label, type: 'line', showSymbol: false,
          lineStyle: { width: 1.8, color: colorMap[r.id] },
          itemStyle: { color: colorMap[r.id] },
          data: (r.points || []).map(p => isNum(p.cashPct) ? p.cashPct : (isNum(p.cash) && isNum(p.value) && p.value > 0 ? Number((p.cash / p.value * 100).toFixed(2)) : 0)),
        })),
      });

      const names = okRows.map(r => r.label);
      mountChart($('#al-cost-chart', root), 'al-cost', {
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: v => fmtMoney(v) },
        legend: { bottom: 0 },
        grid: { left: 74, right: 16, top: 16, bottom: 48 },
        xAxis: { type: 'category', data: names, axisLabel: { rotate: names.length > 4 ? 18 : 0, fontSize: 11 } },
        yAxis: { type: 'value', axisLabel: { formatter: v => Math.round(v).toLocaleString('ko-KR') + '원' } },
        series: [
          { name: '매매 수수료', type: 'bar', stack: 'cost', barMaxWidth: 32, itemStyle: { color: '#2952cc' }, data: okRows.map(r => Math.round(r.metrics.tradeCost || 0)) },
          { name: '환전비용', type: 'bar', stack: 'cost', barMaxWidth: 32, itemStyle: { color: '#d97706' }, data: okRows.map(r => Math.round(r.metrics.fxCost || 0)) },
        ],
      });

      mountChart($('#al-trades-chart', root), 'al-trades', {
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: v => v + '건' },
        legend: { bottom: 0 },
        grid: { left: 48, right: 16, top: 16, bottom: 48 },
        xAxis: { type: 'category', data: names, axisLabel: { rotate: names.length > 4 ? 18 : 0, fontSize: 11 } },
        yAxis: { type: 'value', minInterval: 1 },
        series: [
          { name: '매수', type: 'bar', stack: 'cnt', barMaxWidth: 32, itemStyle: { color: '#c93535' }, data: okRows.map(r => r.metrics.buyCount || 0) },
          { name: '매도', type: 'bar', stack: 'cnt', barMaxWidth: 32, itemStyle: { color: '#2253c7' }, data: okRows.map(r => r.metrics.sellCount || 0) },
        ],
      });
    }

    $('#al-strat-1', root).onchange = e => { primaryId = e.target.value; drawAllocCharts(); };
    if ($('#al-strat-2', root)) {
      $('#al-strat-2', root).onchange = e => { compareId = e.target.value; drawAllocCharts(); };
    }
    drawAllocCharts();
    drawCashAndCostCharts();
  }

  /* =========================================================================
     TAB 6: AI 판단 비교 (모델별 행동 표 + 날짜별 의사결정 비교 + 판단 일치도)
     ========================================================================= */
  const sourceLabels = {fundamentals:'재무제표',macro:'거시경제 지표',news:'경제뉴스'};
  function sourceDecisions(data) {
    return data.config?.compareSources ? data.otherDecisions?.[data.config.aiVariants[1]] || {} : data.decisions || {};
  }
  function sourceSummary(data) {
    const keys = data.config?.sources || [];
    if (!keys.length) return '';
    const days = Object.keys(sourceDecisions(data));
    const all = days.filter(d=>keys.every(k=>data.research?.weekly?.[d]?.[k])).length;
    const counts = keys.map(k => {
      const n = days.filter(d => data.research?.weekly?.[d]?.[k]).length;
      return esc(sourceLabels[k])+' '+n+'/'+days.length+'회';
    });
    const warnings = data.research?.warnings || [];
    return `<section class="panel"><h3>${data.config.compareSources?'확장 AI':'주간 AI'}에 전달한 자료</h3>
      <p>선택 자료 모두 제공 ${all}/${days.length}회 · ${counts.join(' · ')}</p>
      <p class="field-note">해당 유형의 자료를 한 건 이상 전달한 판단 횟수입니다. 일부 종목이나 지표가 빠질 수 있습니다.</p>
      ${warnings.length ? '<details><summary>수집 제한 및 누락 '+warnings.length+'건</summary>'+warnings.map(w=>'<p>'+esc(w)+'</p>').join('')+'</details>' : ''}
      </section>`;
  }
  function sourceDay(data, day) {
    const keys = data.config?.sources || [];
    if (!keys.length) return '';
    const answer = sourceDecisions(data)[day]?.answer;
    if (!answer) return '<p class="field-note">이 날짜에는 완료된 AI 판단이 없습니다.</p>';
    const info = data.research?.weekly?.[day] || {};
    const rows = keys.map(key => {
      const entries = Object.entries(info[key] || {});
      const heading = esc(sourceLabels[key])+(answer.refs?.includes(key)?' · AI 인용':'');
      if (!entries.length) return '<p>'+heading+' · 자료 없음</p>';
      const missing = key==='macro'?[]:(data.config.symbols||[]).filter(s=>!info[key][s]);
      if(key==='news' && !info.news.MARKET)missing.push('시장 전체');
      const body = entries.map(([name,x])=>{
        if(key==='macro')return `<p><strong>${esc(name)}</strong> ${esc(x.value)} · ${esc(x.observation)} · ${esc(x.source)}</p>`;
        const label = name==='MARKET'?'시장 전체':name;
        if(key==='news')return x.map(a=>`<p><strong>${esc(label)}</strong> ${esc(a.title)} <small>${esc(a.publishedAt.slice(0,10))} · ${esc(a.source)}</small></p>`).join('');
        const f=x.facts;
        const items = f.periods ? Object.entries(f.periods).map(([period,vals])=>period+' · '+Object.entries(vals).map(([k,v])=>k+' '+v).join(' / ')) : (f.accounts||[]).map(row=>row.join(' '));
        return `<p><strong>${esc(label)}</strong> · ${esc(x.publishedAt.slice(0,10))} · ${esc(x.source)} ${esc(f.form||f.report)} ${esc(f.unit)}</p><p>${items.map(esc).join('<br>')}</p>`;
      }).join('');
      return `<details><summary>${heading} · ${entries.length}개 항목</summary>${body}</details>`+(missing.length?'<p class="field-note">'+esc(sourceLabels[key])+' 미수집 · '+esc(missing.join(', '))+'</p>':'');
    });
    return `<section class="hub-card weekly-sources"><h4>${data.config.compareSources?'확장 AI에만':'이 판단에'} 제공한 추가 자료</h4>`+rows.join('')+'</section>';
  }

  function renderAiTab(root, { data, rows, okRows, colorMap, aiComp, symbols, nameMap }) {
    const calendarDays = data.calendar || [];
    if (!aiComp && !calendarDays.length) {
      root.innerHTML = `<section class="panel"><h3>AI 매매 판단</h3><p class="field-note">이 결과는 주간 AI 자율 투자 판단 기록을 포함하지 않습니다. AI 자율 투자를 선택해 실행하면 매주 내린 판단과 실제 체결을 확인할 수 있습니다.</p></section>`;
      return;
    }

    const behaviors = aiComp?.behaviors || [];
    const agreements = aiComp?.agreement || [];
    const models = aiComp?.models || [];

    const dayMeta = {};
    for (const d of calendarDays) {
      const wk = aiComp?.weekly?.[d];
      const fills = [];
      let hasTarget = false;
      let hasHold = false;
      for (const m of models) {
        const e = wk?.models?.[m];
        if (!e) continue;
        if (e.action === 'TARGET') hasTarget = true;
        else if (e.action === 'HOLD') hasHold = true;
        if (Array.isArray(e.fills)) fills.push(...e.fills);
      }
      const buyFills = fills.filter(f => f.side === '매수');
      const sellFills = fills.filter(f => f.side === '매도');
      const buyCount = buyFills.length;
      const sellCount = sellFills.length;
      const hasTrade = buyCount > 0 || sellCount > 0;
      const kind = buyCount && sellCount ? 'both'
        : buyCount ? 'buy'
        : sellCount ? 'sell'
        : hasTarget ? 'target'
        : hasHold ? 'hold' : 'none';
      const badgeText = kind === 'both' ? '매수·매도'
        : kind === 'buy' ? '매수'
        : kind === 'sell' ? '매도'
        : kind === 'target' ? '비중 조정'
        : kind === 'hold' ? '보유 유지' : '기록 없음';
      const optionLabel = kind === 'both' ? `${d} · 매수 ${buyCount} / 매도 ${sellCount}`
        : kind === 'buy' ? `${d} · 매수 ${buyCount}건`
        : kind === 'sell' ? `${d} · 매도 ${sellCount}건`
        : kind === 'target' ? `${d} · 비중 조정(미체결)`
        : kind === 'hold' ? `${d} · 보유 유지`
        : `${d} · 기록 없음`;
      const fillSummary = fills.map(f => `${labelFor(f.symbol, nameMap)} ${f.tradeType || f.side}`).join(', ');
      dayMeta[d] = { date: d, buyCount, sellCount, hasTrade, kind, badgeText, optionLabel, fillSummary };
    }
    const tradeDays = calendarDays.filter(d => dayMeta[d].hasTrade);
    const buyDays = calendarDays.filter(d => dayMeta[d].buyCount > 0);
    const sellDays = calendarDays.filter(d => dayMeta[d].sellCount > 0);

    root.innerHTML = `
      ${sourceSummary(data)}
      ${behaviors.length ? `
      <section class="panel">
        <h3>${models.length>1?'AI 계좌별 투자 행동 비교':'AI가 매매한 횟수와 현금 비중'}</h3>
        <p class="field-note">목표 비중을 바꾼 주와 실제 매매가 체결된 건수를 구분해 보세요.</p>
        <div class="table-scroll">
          <table class="four-table dash-table">
            <thead>
              <tr>
                <th>AI 모델</th><th>총 판단</th><th>목표 변경(TARGET)</th><th>보유 유지(HOLD)</th>
                <th>실제 매수</th><th>실제 매도</th><th>평균 현금 비중</th><th>평균 보유 종목 수</th>
                <th>가장 많이 보유한 종목</th><th>평균 보유 기간</th><th>총 거래비용</th>
              </tr>
            </thead>
            <tbody>
              ${behaviors.map(b => `<tr>
                <th><i class="swatch" style="background:${colorMap[b.id] || '#64748b'}"></i> ${esc(b.label)}</th>
                <td>${b.totalDecisions}회${b.missingDecisions ? ` <small class="muted-inline">(미판단 ${b.missingDecisions})</small>` : ''}</td>
                <td>${b.targetDecisions}회${b.targetNoFillCount ? ` <small class="muted-inline">(미체결 ${b.targetNoFillCount})</small>` : ''}</td>
                <td>${b.holdDecisions}회</td>
                <td>${b.buyCount}건</td>
                <td>${b.sellCount}건</td>
                <td>${fmtPct(b.avgCash, false)}</td>
                <td>${isNum(b.avgHoldingsCount) ? b.avgHoldingsCount.toFixed(2) + '개' : '—'}</td>
                <td>${b.topAsset ? `${esc(labelFor(b.topAsset.symbol, nameMap))} (${b.topAsset.avgWeightPct.toFixed(1)}%)` : '보유 없음 (현금)'}</td>
                <td>${isNum(b.avgHoldingDays) ? b.avgHoldingDays.toFixed(1) + '일' : '—'}</td>
                <td>${fmtMoney(b.totalCostKRW)}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>
      </section>` : ''}

      ${agreements.length ? `
      <section class="panel">
        <h3>AI 계좌 간 판단 일치도</h3>
        <p class="field-note">두 계좌 모두 판단을 생성한 유효 주차만 비교하며, HOLD(기존 보유 유지)와 실제 매도 의도를 기존 보유 비중과 목표 비중의 차이(±0.5%p 기준)로 구분해 계산합니다.</p>
        <div class="table-scroll">
          <table class="four-table dash-table">
            <thead>
              <tr><th>비교 계좌</th><th>유효 비교 주차</th><th>행동 일치율 (HOLD/TARGET)</th><th>동일 종목 매수 일치율</th><th>동일 종목 매도 일치율</th><th>평균 목표 비중 차이</th></tr>
            </thead>
            <tbody>
              ${agreements.map(a => `<tr>
                <th>${esc(a.labelA)} ↔ ${esc(a.labelB)}</th>
                <td>${a.validWeeks} / ${a.totalWeeks}주</td>
                <td>${fmtPct(a.actionAgreementRate, false)}</td>
                <td>${isNum(a.buyAgreementRate) ? `${(a.buyAgreementRate * 100).toFixed(1)}% <small class="muted-inline">(${a.buyOpportunities}건)</small>` : '—'}</td>
                <td>${isNum(a.sellAgreementRate) ? `${(a.sellAgreementRate * 100).toFixed(1)}% <small class="muted-inline">(${a.sellOpportunities}건)</small>` : '—'}</td>
                <td>${isNum(a.avgWeightGapPctPoints) ? a.avgWeightGapPctPoints.toFixed(1) + '%p' : '—'}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>
        <div id="ai-agree-heatmap" class="dash-chart-sm" style="margin-top:16px"></div>
      </section>` : ''}

      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>날짜별 AI 판단 및 전체 전략 체결 비교</h3>
            <p class="field-note">특정 주차를 선택하면 당시 시장 지표, 기존 보유·현금 비중, AI 판단, 목표 비중, 판단 근거 및 이후 체결 내역을 나란히 비교합니다.</p>
          </div>
          <div class="ai-day-controls">
            <div class="seg-group" role="group" aria-label="판단일 필터">
              <button type="button" class="seg-btn active" data-day-filter="all">전체 (${calendarDays.length})</button>
              <button type="button" class="seg-btn" data-day-filter="trades" ${tradeDays.length ? '' : 'disabled'}>매수·매도만 (${tradeDays.length})</button>
              <button type="button" class="seg-btn" data-day-filter="buy" ${buyDays.length ? '' : 'disabled'}>매수 (${buyDays.length})</button>
              <button type="button" class="seg-btn" data-day-filter="sell" ${sellDays.length ? '' : 'disabled'}>매도 (${sellDays.length})</button>
            </div>
            <div class="ai-day-nav">
              <button type="button" class="chip-btn" id="w-day-prev" aria-label="이전 판단일">◀ 이전</button>
              <label class="ctrl-inline">판단일
                <select aria-label="판단일" id="w-day">
                  ${calendarDays.map(d => `<option value="${esc(d)}">${esc(dayMeta[d].optionLabel)}</option>`).join('')}
                </select>
              </label>
              <button type="button" class="chip-btn" id="w-day-next" aria-label="다음 판단일">다음 ▶</button>
            </div>
          </div>
        </div>
        <div class="ai-trade-days-bar" aria-label="AI 매매 체결일 바로가기">
          <span class="ai-trade-days-label">AI 매매 체결일 (${tradeDays.length}일)</span>
          ${tradeDays.length ? `<div class="ai-trade-days-list">${tradeDays.map(d => {
            const m = dayMeta[d];
            return `<button type="button" class="ai-trade-chip ${m.kind}" data-jump-day="${esc(d)}" title="${esc(m.fillSummary || m.badgeText)}"><span>${esc(d)}</span><em class="ai-trade-chip-tag">${esc(m.badgeText)}</em></button>`;
          }).join('')}</div>` : '<span class="muted-inline">이 기간에 AI의 실제 매수·매도 체결 기록이 없습니다.</span>'}
        </div>
        <div id="w-log"></div>
      </section>
    `;

    // Render agreement heatmap if >= 2 models
    if (agreements.length && models.length >= 2) {
      const mLabels = models.map(m => aiComp.modelLabels?.[m] || m);
      const pairMap = new Map();
      for (const a of agreements) {
        pairMap.set(`${a.modelA}|${a.modelB}`, a.actionAgreementRate);
        pairMap.set(`${a.modelB}|${a.modelA}`, a.actionAgreementRate);
      }
      const hData = [];
      models.forEach((ma, i) => {
        models.forEach((mb, j) => {
          const val = i === j ? 100 : (isNum(pairMap.get(`${ma}|${mb}`)) ? Number((pairMap.get(`${ma}|${mb}`) * 100).toFixed(1)) : '-');
          hData.push([j, i, val]);
        });
      });
      mountChart($('#ai-agree-heatmap', root), 'ai-agree', {
        tooltip: { formatter: p => p.data[2] === '-' ? '비교 불가' : `${esc(mLabels[p.data[1]])} ↔ ${esc(mLabels[p.data[0]])}: 행동 일치율 <strong>${p.data[2]}%</strong>` },
        grid: { left: 120, right: 30, top: 14, bottom: 44 },
        xAxis: { type: 'category', data: mLabels },
        yAxis: { type: 'category', data: mLabels },
        visualMap: { min: 0, max: 100, orient: 'horizontal', left: 'center', bottom: 0, inRange: { color: ['#eff6ff', '#93c5fd', '#2952cc'] }, formatter: '{value}%' },
        series: [{
          type: 'heatmap',
          data: hData,
          label: { show: true, formatter: p => p.data[2] === '-' ? '—' : p.data[2] + '%' },
        }],
      });
    }

    const daySel = $('#w-day', root);
    const logEl = $('#w-log', root);
    const prevBtn = $('#w-day-prev', root);
    const nextBtn = $('#w-day-next', root);
    if (daySel && calendarDays.length) {
      let dayFilter = 'all';
      const filteredDays = () => {
        if (dayFilter === 'trades') return tradeDays;
        if (dayFilter === 'buy') return buyDays;
        if (dayFilter === 'sell') return sellDays;
        return calendarDays;
      };
      const syncSelect = preferredDate => {
        const list = filteredDays();
        const activeList = list.length ? list : calendarDays;
        const target = preferredDate && activeList.includes(preferredDate) ? preferredDate : activeList[0];
        daySel.innerHTML = activeList.map(d => `<option value="${esc(d)}" ${d === target ? 'selected' : ''}>${esc(dayMeta[d].optionLabel)}</option>`).join('');
        daySel.value = target;
      };
      const syncControls = () => {
        const cur = daySel.value;
        const list = filteredDays();
        const idx = list.indexOf(cur);
        if (prevBtn) prevBtn.disabled = idx <= 0;
        if (nextBtn) nextBtn.disabled = idx < 0 || idx >= list.length - 1;
        root.querySelectorAll('[data-jump-day]').forEach(btn => {
          const on = btn.dataset.jumpDay === cur;
          btn.classList.toggle('active', on);
          btn.setAttribute('aria-pressed', String(on));
        });
        root.querySelectorAll('[data-day-filter]').forEach(btn => {
          btn.classList.toggle('active', btn.dataset.dayFilter === dayFilter);
        });
      };
      const renderDay = () => {
        const d = daySel.value;
        syncControls();
        const wk = aiComp?.weekly?.[d];
        const tsKey = Date.parse(d) / 1000;
        const mkt = wk?.market || (data.market && (data.market[tsKey] || data.market[String(tsKey)])) || null;

        const mktHtml = mkt ? `
          <div class="dash-market-strip">
            <strong class="dash-market-date">${esc(d)} 당시 시장 데이터</strong>
            <div class="dash-market-chips">
              ${Object.entries(mkt).map(([s, x]) => `<span class="dash-market-chip"><strong>${esc(labelFor(s, nameMap))}</strong> <span>종가 ${Number(x.price).toLocaleString('ko-KR', { maximumFractionDigits: 2 })}</span> · <span>60일 평균 ${Number(x.sma60).toLocaleString('ko-KR', { maximumFractionDigits: 2 })}</span> · <span>RSI ${Number(x.rsi).toFixed(1)}</span></span>`).join('')}
            </div>
          </div>` : '<p class="field-note">당시 시장 지표 기록 없음</p>';

        const aiCardsHtml = wk && models.length ? `
          <h4>${models.length>1?'AI 계좌별 판단 비교':'AI 매매 판단'} (${esc(d)})</h4>
          <div class="ai-compare-grid">
            ${models.map(m => {
              const e = wk.models[m];
              if (!e) return '';
              const priorTxt = e.priorWeights
                ? Object.entries(e.priorWeights).map(([s, w]) => `<span class="ai-weight-pill">${esc(labelFor(s, nameMap))} <strong>${w.toFixed(1)}%</strong></span>`).join('') + (isNum(e.priorCashPct) ? `<span class="ai-weight-pill cash">현금 <strong>${e.priorCashPct.toFixed(1)}%</strong></span>` : '')
                : '<span class="muted-inline">기록 없음</span>';
              const targetTxt = !e.action ? '<span class="muted-inline">기록 없음</span>'
                : e.action === 'HOLD' ? '<span class="ai-weight-pill hold">기존 보유 유지 (HOLD)</span>'
                : Object.entries(e.targets || {}).map(([s, w]) => `<span class="ai-weight-pill ${s === 'cash' ? 'cash' : 'target'}">${esc(labelFor(s, nameMap))} <strong>${w}%</strong></span>`).join('');
              const fillsHtml = e.fills && e.fills.length
                ? e.fills.map(f => `<div class="ai-fill-line">${esc(f.execDate)} · <strong>${esc(labelFor(f.symbol, nameMap))}</strong> <span class="hub-badge ${f.side === '매수' ? 'fail' : 'custom'}">${esc(f.tradeType || f.side)}</span> ${fmtMoney(f.amountKRW)}</div>`).join('')
                : '<span class="muted-inline">체결 없음</span>';
              const stateCls = e.tradeState === 'filled' ? 'ok' : e.tradeState === 'failed_or_missing' ? 'fail' : e.tradeState === 'target_no_fill' ? 'insuff' : 'custom';
              const cleanedReason = cleanProse(e.reason, nameMap);
              return `<article class="ai-dec-card">
                <div class="hub-card-head ai-dec-head">
                  <strong>${esc(e.label)}</strong>
                  <span class="hub-badge ${stateCls}">${esc(e.tradeStateLabel)}</span>
                </div>
                <dl class="ai-dec-kv">
                  <div><dt>당시 보유 · 현금 비중</dt><dd class="ai-pill-row">${priorTxt}</dd></div>
                  <div><dt>선택 행동 · 목표 비중</dt><dd class="ai-pill-row">${targetTxt}</dd></div>
                  <div><dt>판단 근거</dt><dd class="ai-dec-reason">${esc(cleanedReason || '기록 없음')}</dd></div>
                  <div><dt>이후 실제 체결</dt><dd>${fillsHtml}</dd></div>
                </dl>
              </article>`;
            }).join('')}
          </div>` : '';

        const otherRows = rows.filter(r => r.category !== 'agent');
        const otherHtml = otherRows.length ? `
          <h4 style="margin-top:20px">사용자·전통 전략 기록 (${esc(d)})</h4>
          <div class="hub-cards">
            ${otherRows.map(r => {
              const p = (r.points || []).find(x => x.date === d);
              const sig = (r.signals || []).find(x => x.date === d);
              const fills = (r.enrichedTrades || r.trades || []).filter(t => (t.signalDate || (t.signalAt || '').slice(0, 10)) === d);
              const sigReason = sig?.reason ? cleanProse(sig.reason, nameMap) : '';
              return `<article class="hub-card">
                <div class="hub-card-head"><strong><i class="swatch" style="background:${colorMap[r.id]}"></i> ${esc(r.label)}</strong><span class="num">${p ? fmtMoney(p.value) : '—'}</span></div>
                <p class="field-note">${esc(cleanProse(sig?.action || '판단 기록 없음', nameMap))}${sigReason ? ' · ' + esc(sigReason) : ''}</p>
                ${fills.length ? fills.map(f => `<p class="field-note">${esc(f.execDate || (f.date || '').slice(0, 10))} · <strong>${esc(labelFor(f.symbol, nameMap))}</strong> ${esc(f.tradeType || f.side)} ${fmtMoney(f.amountKRW)}</p>`).join('') : '<p class="field-note">체결 없음</p>'}
              </article>`;
            }).join('')}
          </div>` : '';

        logEl.innerHTML = mktHtml + sourceDay(data,d) + aiCardsHtml + otherHtml;
      };
      daySel.onchange = renderDay;
      if (prevBtn) prevBtn.onclick = () => {
        const list = filteredDays();
        const idx = list.indexOf(daySel.value);
        if (idx > 0) { daySel.value = list[idx - 1]; renderDay(); }
      };
      if (nextBtn) nextBtn.onclick = () => {
        const list = filteredDays();
        const idx = list.indexOf(daySel.value);
        if (idx >= 0 && idx < list.length - 1) { daySel.value = list[idx + 1]; renderDay(); }
      };
      root.querySelectorAll('[data-day-filter]').forEach(btn => {
        btn.onclick = () => {
          if (btn.disabled) return;
          dayFilter = btn.dataset.dayFilter;
          syncSelect(daySel.value);
          renderDay();
        };
      });
      root.querySelectorAll('[data-jump-day]').forEach(btn => {
        btn.onclick = () => {
          const d = btn.dataset.jumpDay;
          if (!filteredDays().includes(d)) {
            dayFilter = 'all';
            syncSelect(d);
          } else {
            daySel.value = d;
          }
          renderDay();
        };
      });
      renderDay();
    }
  }

  /* =========================================================================
     TAB 7: AI 종합 해설 (기존 종합 해설 + AI 제안 근거 + 계산 기준·출처·라이선스)
     ========================================================================= */
  function renderReportTab(root, { data, okRows, cfg, nameMap }) {
    const report = data.report;
    const summary = data.comparison;
    const ai = data.ai || {};
    const checks = Array.isArray(data.data) ? data.data : (data.data?.checks || []);
    const metricLabels = (report?.metrics || []).map(k => METRIC_KEY_LABELS[k] || k);
    const citeDates = report?.dates || [];

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>AI 종합 해설</h3>
            <p class="field-note">동일 조건 백테스트 수치와 주간 판단 기록을 바탕으로 핵심 차이를 항목별로 정리했습니다.</p>
          </div>
          ${summary ? `<span class="report-gap-pill">최대 수익률 격차 <strong>${esc(summary.peakDate)}</strong> · ${Number(summary.peakGapPctPoints).toFixed(2)}%p</span>` : ''}
        </div>
        ${report ? `
          <div class="report-blocks">
            <div class="report-block"><h4>성과 요약</h4>${renderBulletsHtml(report.summary, nameMap)}</div>
            <div class="report-block"><h4>판단 및 전략 차이</h4>${renderBulletsHtml(report.differences, nameMap)}</div>
            <div class="report-block"><h4>거래비용 영향</h4>${renderBulletsHtml(report.costs, nameMap)}</div>
            <div class="report-block"><h4>강약점 및 개선 방향</h4>${renderBulletsHtml(report.improvements, nameMap)}</div>
          </div>
          <div class="report-cite-bar">
            <div class="report-cite-group">
              <span class="report-cite-label">참고 기준일</span>
              ${citeDates.length ? citeDates.map(d => `<span class="report-cite-badge">${esc(d)}</span>`).join('') : '<span class="muted-inline">—</span>'}
            </div>
            <div class="report-cite-group">
              <span class="report-cite-label">참고 지표</span>
              ${metricLabels.length ? metricLabels.map(m => `<span class="report-cite-badge metric">${esc(m)}</span>`).join('') : '<span class="muted-inline">—</span>'}
            </div>
          </div>
        ` : `<p class="field-note">${esc(data.reportBlockedReason || (cfg.preview ? '규칙만 비교 모드에서는 AI 종합 해설을 생성하지 않습니다.' : '저장된 AI 종합 해설이 없습니다.'))}</p>`}
      </section>

      ${ai.status && ai.status !== 'disabled' ? `
      <section class="panel">
        <h3>포트폴리오 AI 제안 근거</h3>
        <p>${esc(ai.status === 'failed' ? 'AI 제안을 준비하지 못했습니다.' : (ai.message || '').split('추가 AI 호출')[0])}</p>
        ${ai.training ? `<p class="field-note">선택 구간: ${esc(ai.training.start)} ~ ${esc(ai.training.end)} (평가 구간 가격 미전달)</p>` : ''}
        ${ai.assetDiscovery ? `<details open><summary>AI 자동 종목 선정 사유 및 한계</summary><p>${esc(cleanProse(ai.assetDiscovery.summary, nameMap))}</p><ul class="dash-bullet-list">${(ai.assetDiscovery.assets || []).map(a => `<li><strong>${esc(shortName(a.name))}</strong> <small class="muted-inline">(${esc(a.symbol)})</small>: ${esc(cleanProse(a.reason, nameMap))}</li>`).join('')}</ul><p class="field-note">${esc(cleanProse(ai.assetDiscovery.limitation, nameMap))}</p></details>` : ''}
      </section>` : ''}

      <section class="panel">
        <h3>비교 기준 · 데이터 출처 및 한계</h3>
        <p class="field-note">${esc(data.fairness?.note || '')}</p>
        <ul class="dash-limits">${(data.limitations || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>
        ${checks.length ? `<details><summary>수집 시세 출처 (${checks.length}건)</summary><ul>${checks.map(x => `<li>${esc(x.name || x.symbol)} · ${esc(x.source)} · ${esc(x.available?.start)} ~ ${esc(x.available?.end)}</li>`).join('')}</ul></details>` : ''}
        <p class="field-note" style="margin-top:12px">차트 시각화: Apache ECharts (Apache-2.0 License) · 모의 백테스트 결과이며 실제 투자 주문이나 미래 수익을 보장하지 않습니다.</p>
      </section>
    `;
  }

  /* =========================================================================
     TAB 8: 계산 검증 (독립 원장·지표 검산 결과 · 항목별 상세 · 전략별 판정)
     ========================================================================= */
  function renderValidationTab(root, { data, rows, colorMap }) {
    const val = data.validation;
    if (!val) {
      root.innerHTML = '<section class="panel"><h3>백테스트 계산 검증</h3><p class="field-note">이 결과에는 계산 검증 데이터가 포함되어 있지 않습니다.</p></section>';
      return;
    }
    const checks = val.checks || [];
    const verdicts = val.strategyVerdicts || {};
    const expiredAll = [];
    for (const r of rows) {
      for (const ex of (r.expiredOrders || [])) {
        expiredAll.push({ strategy: r.label, ...ex });
      }
    }

    const inputSourceLabel = {
      snapshot: '실행 당시 동결 스냅샷과 일치',
      cache_verified: '저장 시세 버전과 로컬 캐시 일치',
      cache_mismatch: '로컬 캐시 불일치 (소급 인증 보류)',
      provided: '실행 메모리 원천 시세 대조',
      none: '원본 시세 스냅샷 미보관 (구버전 기록)',
    }[val.inputSource] || val.inputSource || '—';

    root.innerHTML = `
      <section class="panel">
        <div class="panel-head-row">
          <div>
            <h3>백테스트 계산 검증 결과</h3>
            <p class="field-note">백테스트 엔진과 계산 코드를 공유하지 않는 독립 검산기(${esc(val.validatorVersion)})로 원장·비용·시점·금융 지표를 재계산해 대조했습니다. 근거 없는 신뢰도 점수는 부여하지 않으며 항목별 판정만 표시합니다.</p>
          </div>
          <div>${valBadge(val.overallStatus)}</div>
        </div>

        <dl class="dash-meta-bar" style="margin-top:12px">
          <div><dt>필수 검증 항목</dt><dd class="num">${val.passedRequired} / ${val.totalRequired} 통과</dd></div>
          <div><dt>원천 자료 대조</dt><dd>${esc(inputSourceLabel)}</dd></div>
          <div><dt>원천 시세 해시</dt><dd><code>${esc(val.inputHash ? val.inputHash.slice(0, 16) + '…' : '미기록')}</code></dd></div>
          <div><dt>허용 오차 기준</dt><dd>${esc(val.tolerances?.amountKRW || '0.01원')} · 비율 ${esc(val.tolerances?.ratio || '10⁻⁶')}</dd></div>
        </dl>

        <div class="table-scroll" style="margin-top:14px">
          <table class="four-table dash-table clickable-rows" id="val-checks-table">
            <thead>
              <tr>
                <th style="text-align:left">검증 항목</th>
                <th>구분</th>
                <th>상태</th>
                <th style="text-align:left">요약</th>
              </tr>
            </thead>
            <tbody>
              ${checks.map((c, idx) => `<tr data-val-idx="${idx}">
                <th style="text-align:left">${esc(c.title)}</th>
                <td>${c.required ? '필수' : '안내'}</td>
                <td>${valBadge(c.status)}</td>
                <td class="reason-cell" style="max-width:none">${esc(c.summary)}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>

        <div id="val-detail-box" class="val-detail-box"></div>
      </section>

      <section class="panel">
        <h3>전략별 독립 검산 현황</h3>
        <p class="field-note">필수 검증에 실패한 전략은 성과 순위·핵심 카드·AI 해설 대상에서 자동 제외되며, 진단용 원본 기록만 보존합니다.</p>
        <div class="table-scroll">
          <table class="four-table dash-table">
            <thead>
              <tr>
                <th style="text-align:left">전략명</th>
                <th>종합 판정</th>
                <th>원장 재생</th>
                <th>거래비용</th>
                <th>체결 시점</th>
                <th>지표 재계산</th>
                <th>최대 비중 편차</th>
                <th>순위 반영</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(r => {
                const sv = verdicts[r.id] || {};
                return `<tr>
                  <th style="text-align:left"><i class="swatch" style="background:${colorMap[r.id] || '#64748b'}"></i> ${esc(r.label)}</th>
                  <td>${valBadge(sv.status || 'unverifiable')}</td>
                  <td>${valBadge(sv.ledgerStatus || 'unverifiable')}</td>
                  <td>${valBadge(sv.costStatus || 'unverifiable')}</td>
                  <td>${valBadge(sv.timingStatus || 'unverifiable')}</td>
                  <td>${valBadge(sv.metricStatus || 'unverifiable')}</td>
                  <td class="num">${isNum(sv.maxWeightErrorPct) ? sv.maxWeightErrorPct.toFixed(4) + '%p' : '—'}</td>
                  <td>${sv.blockedFromRanking ? '<span class="hub-badge fail">제외됨</span>' : '반영'}</td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>
        ${expiredAll.length ? `<details style="margin-top:12px"><summary>기간 종료로 미체결 만료된 주문 (${expiredAll.length}건)</summary><ul>${expiredAll.map(e => `<li><strong>${esc(e.strategy)}</strong> · ${esc(e.symbol || '매수 단계')} · ${esc(e.reason)}</li>`).join('')}</ul></details>` : ''}
      </section>
    `;

    function showCheckDetail(idx) {
      const c = checks[idx];
      if (!c) return;
      root.querySelectorAll('#val-checks-table tbody tr').forEach(tr => {
        tr.classList.toggle('selected-row', Number(tr.dataset.valIdx) === idx);
      });
      const findings = c.findings || [];
      const details = c.details || [];
      $('#val-detail-box', root).innerHTML = `
        <div class="val-detail-head">
          <strong>${esc(c.title)}</strong>
          ${valBadge(c.status)}
          <span class="field-note">${c.required ? '필수 검증 항목' : '해석 안내 항목'}</span>
        </div>
        <dl class="inspector-grid" style="margin:10px 0">
          <div><dt>검증 방법</dt><dd style="font-weight:500">${esc(c.method || c.summary)}</dd></div>
          <div><dt>허용 오차 · 기준</dt><dd style="font-weight:500">${esc(c.tolerance || '—')}</dd></div>
        </dl>
        ${details.length ? `<ul class="dash-limits">${details.map(d => `<li>${esc(d)}</li>`).join('')}</ul>` : ''}
        ${findings.length ? `
          <h4 style="margin:10px 0 6px;font-size:13px;color:#b91c1c">탐지된 불일치 · 오류 내역 (${findings.length}건)</h4>
          <div class="table-scroll">
            <table class="four-table dash-table">
              <thead><tr><th>전략/대상</th><th>시점</th><th>이벤트</th><th>기대값</th><th>실제값</th><th style="text-align:left">상세 내용</th></tr></thead>
              <tbody>
                ${findings.map(f => `<tr>
                  <td>${esc(f.strategyLabel || f.symbol || '전체')}</td>
                  <td>${esc(f.timeUTC || f.date || '—')}</td>
                  <td><code>${esc(f.eventId || f.check || f.kind || '—')}</code></td>
                  <td class="num">${esc(f.expected ?? '—')}</td>
                  <td class="num">${esc(f.actual ?? '—')}</td>
                  <td class="reason-cell" style="max-width:none">${esc(f.message)}</td>
                </tr>`).join('')}
              </tbody>
            </table>
          </div>` : `<p class="field-note" style="margin-top:6px">이 항목에서 탐지된 계산 불일치 또는 오류가 없습니다.</p>`}
      `;
    }

    root.querySelectorAll('#val-checks-table tbody tr').forEach(tr => {
      tr.onclick = () => showCheckDetail(Number(tr.dataset.valIdx));
    });
    const firstNonPass = checks.findIndex(c => c.status === 'fail' || c.status === 'warning' || c.status === 'unverifiable');
    showCheckDetail(firstNonPass >= 0 ? firstNonPass : 0);
  }

  window.StrategyDashboard = {
    render,
    dispose: disposeCharts,
    buildSummaryCsv,
    buildTradesCsv,
    buildDailyLedgerCsv,
    cleanProse,
    labelFor,
    renderBulletsHtml,
    buildNameMap,
  };
})();
