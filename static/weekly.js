'use strict';
window.weeklyHub = ({$, $$, A, esc, money, pct, buildPayload, guard, currentSymbols, poll, storageKey, busy, setBusy}) => {
  function weeklyMessage(message=''){
    if(String(message).startsWith('AI 응답이 완료되지 않았습니다.'))return 'AI 응답이 중간에 끝났습니다. 이어서 비교하면 멈춘 지점부터 다시 요청합니다.';
    if(/일일.*예산/.test(message))return '오늘의 분석 한도에 도달했습니다. 내일 오전 9시 이후 이어서 진행하세요.';
    if(/예산|청구|과금|결제|잔액·호출|\$[0-9]/.test(message))return '분석 한도에 도달했습니다. 더 짧은 기간으로 새 비교를 시작하세요.';
    return message;
  }
  const form = $('#hub-form'), status = $('#hub-status'), text = $('#w-text');
  const STRATEGY_GUIDES = [
    {
      id: 'hold', name: '매수 후 보유', tag: '기준 전략',
      summary: '첫 주에 선택한 모든 종목을 같은 비율로 매수한 뒤, 기간이 끝날 때까지 추가 매매 없이 보유합니다.',
      rules: [
        '평가 첫 주에 초기 투자금을 선택한 종목 수(N)로 균등 분할(각 100% ÷ N)해 전액 매수합니다.',
        '2주차부터 종료일까지는 리밸런싱이나 매도 없이 그대로 보유합니다.',
      ],
      allocation: '종목별 최초 균등 비중(1/N) · 이후 가격 변동에 따라 비중 자연 변화',
      fit: '지속적인 우상향 장세에서 거래비용을 최소화하며 유리 · 큰 하락장 방어 기능 없음',
    },
    {
      id: 'sma', name: '이동평균 추세', tag: '추세 추종',
      summary: '각 종목의 종가가 60일 이동평균선보다 높을 때만 투자하고, 아래로 내려가면 현금으로 대피합니다.',
      rules: [
        '매주 판단 시점에 종목별 종가와 최근 60거래일 이동평균(SMA 60)을 비교합니다.',
        '종가 > 60일선이면 해당 종목 몫(1/N)을 전액 투자합니다.',
        '종가 ≤ 60일선이면 해당 종목을 전량 매도해 현금으로 보유합니다.',
      ],
      allocation: '종목별 균등 몫(1/N) 독립 판단 · 미투자 몫은 현금 유지',
      fit: '뚜렷한 상승·하락 추세가 길게 이어지는 장세에 강함 · 횡보장에서는 잦은 매매(휩쏘) 주의',
    },
    {
      id: 'rsi', name: 'RSI 역추세', tag: '과매도 · 과매수',
      summary: '14일 RSI가 30 이하(과매도)로 떨어지면 매수하고, 70 이상(과매수)으로 과열되면 매도합니다.',
      rules: [
        '매주 종목별 14일 RSI를 계산합니다.',
        'RSI ≤ 30이면 과매도 진입 신호로 보고 해당 종목 몫(1/N)을 매수합니다.',
        'RSI ≥ 70이면 과매수 청산 신호로 보고 해당 종목을 전량 매도합니다.',
        '30 초과 ~ 70 미만 구간에서는 직전 보유/현금 상태를 그대로 유지합니다.',
      ],
      allocation: '종목별 균등 몫(1/N) 독립 판단 · 진입 전이나 청산 후에는 현금 유지',
      fit: '일정 범위 안에서 등락을 반복하는 장세에 유리 · 강한 상승장에서는 진입 기회가 적거나 조기 매도 가능',
    },
    {
      id: 'agent', name: 'AI 자율 투자', tag: 'AI 자율 판단',
      summary: '선택한 AI 모델이 매주 시장 지표와 현재 계좌의 현금·보유 상태를 확인해 투자 비중을 직접 결정합니다.',
      rules: [
        '매주 판단 시점에 각 종목의 종가·20일/60일선·14일 RSI·20일 변동성·20일 수익률과 환율, 현재 계좌의 현금 비중·종목별 비중·평단 대비 손익을 전달합니다.',
        'AI 모델이 거래·환전 비용 차감 후 최종 자산 극대화를 목표로 ‘기존 보유 유지(HOLD)’ 또는 종목별·현금 목표 비중(합계 100%, 공매도·레버리지 금지)을 선택합니다.',
        '추가 자료(공시·거시·뉴스)를 선택하면 판단일 이전 공개 자료만 함께 제공합니다.',
      ],
      allocation: '전체 포트폴리오 단위 자유 배분 (종목별 + 현금 합계 100%)',
      fit: '여러 지표를 종합한 유연한 대응 가능 · 과거 시점 실험은 모델 학습 데이터 영향 가능성 유의',
    },
    {
      id: 'regime', name: '시장 국면 전환', tag: '국면 적응형',
      summary: '종목의 변동성과 추세(20일·60일선)에 따라 시장을 5개 국면으로 나누어 매매 규칙을 자동으로 바꿉니다.',
      rules: [
        '① 고변동성 국면(20일 연환산 변동성 ≥ 35%): 변동성 목표 15% 규칙(15% ÷ 연환산 변동성)으로 비중을 축소합니다.',
        '② 횡보 국면(|20일선 − 60일선| ≤ 60일선의 2%): 볼린저밴드 평균회귀 규칙을 적용합니다.',
        '③ 상승 국면(종가 > 60일선 & 20일선 > 60일선): 20일 수익률이 양수(+)일 때만 100% 투자, 아니면 0%로 대기합니다.',
        '④ 하락 국면(종가 < 60일선 & 20일선 < 60일선): 종목 몫의 20%만 남기고 80%는 현금으로 방어합니다.',
        '⑤ 혼조 국면(위 조건 외): 종목 몫의 50%만 투자합니다.',
      ],
      allocation: '종목별 균등 몫(1/N) 안에서 국면별 0~100% 조절 · 잔여 현금 유지',
      fit: '상승·횡보·급락이 번갈아 나타나는 복합 장세 대응 · 국면 경계에서 비중 변동이 잦을 수 있음',
    },
    {
      id: 'vol_target', name: '변동성 타기팅', tag: '변동성 위험 관리',
      summary: '포트폴리오의 최근 20일 연환산 변동성을 계산해 연 15% 수준이 되도록 주식과 현금 비중을 조절합니다.',
      rules: [
        '선택한 종목들로 구성한 원화 동일비중 바스켓(환율 반영)의 최근 20거래일 일간 수익률 표준편차 × √252로 연환산 변동성을 계산합니다.',
        '총 주식 투자 비중 = min(100%, 15% ÷ 연환산 변동성)으로 산출합니다. (변동성이 0이면 100% 투자)',
        '예를 들어 최근 변동성이 30%로 커지면 주식 비중을 50%로 줄이고 50%를 현금으로 돌립니다.',
      ],
      allocation: '산출된 총 주식 비중을 모든 종목에 균등 배분 · 나머지 현금 보유',
      fit: '급락·고변동성 구간에서 최대 낙폭(MDD) 완화에 유리 · 실제 실현 변동성은 목표 15%와 다를 수 있음',
    },
    {
      id: 'dual', name: '듀얼 모멘텀', tag: '모멘텀 집중 투자',
      summary: '최근 60거래일 수익률이 가장 높은 상위 2개 종목에 집중하되, 수익률이 0% 이하인 종목은 현금으로 대체합니다.',
      rules: [
        '매주 모든 종목의 현지 통화 기준 최근 60거래일 수익률을 계산해 높은 순으로 정렬합니다. (동률 시 종목 코드순)',
        '상위 2개 종목 중 수익률이 0% 초과(양수)인 종목에만 각각 50%씩 배정합니다.',
        '상위 종목이라도 수익률이 0% 이하라면 매수하지 않고 해당 50% 몫을 현금으로 유지합니다.',
        '종목을 1개만 선택한 경우에는 60일 수익률이 양수면 100%, 아니면 현금 100%입니다.',
      ],
      allocation: '전체 포트폴리오 단위 집중 배분 (상위 양수 2종목 각 50%, 미충족 시 현금)',
      fit: '주도 종목이 뚜렷한 상승장·하락장 전환 구간에 강함 · 종목 간 순위가 자주 바뀌면 회전율 증가',
    },
    {
      id: 'ensemble', name: '기술적 지표 앙상블', tag: '다중 지표 점수',
      summary: '5개 기술적 지표가 각각 −1·0·+1점을 투표하고, 합산 점수(−5~+5점)에 따라 투자 비중을 6단계로 조절합니다.',
      rules: [
        '매주 종목별로 5개 지표를 채점합니다: ① RSI(≤30이면 +1, ≥70이면 −1) ② MACD(12·26·9 시그널 상회 +1, 하회 −1) ③ 이평선(20일선 > 60일선 +1, 미만 −1) ④ 볼린저밴드(하단 이하 +1, 상단 이상 −1) ⑤ 20일 수익률(양수 +1, 음수 −1).',
        '총점에 따라 종목 몫 투자 비율을 결정합니다: −5점 → 0% · −4~−3점 → 10% · −2~−1점 → 30% · 0~1점 → 50% · 2~3점 → 80% · 4~5점 → 100%.',
      ],
      allocation: '종목별 균등 몫(1/N) 안에서 점수별 6단계 비중 조절 · 잔여 현금 유지',
      fit: '단일 지표의 오신호를 분산해 점진적으로 비중 조절 · 지표들이 엇갈리면 중립(30~50%) 비중 유지',
    },
    {
      id: 'bollinger', name: '볼린저밴드 평균회귀', tag: '평균회귀',
      summary: '주가가 20일 볼린저밴드 하단에 닿으면 매수하고, 중심선 회복 시 절반 축소, 상단 도달 시 전량 청산합니다.',
      rules: [
        '최근 20거래일 이동평균(중심선)과 표준편차 2배(상·하단 밴드)를 계산합니다.',
        '종가 ≤ 하단 밴드: 과도한 하락으로 보고 해당 종목 몫(1/N)을 100% 매수합니다.',
        '100% 보유 상태에서 종가 ≥ 중심선 회복: 목표 비중을 50%로 한 번 절반 축소(부분 익절)합니다.',
        '종가 ≥ 상단 밴드: 전량(0%) 청산합니다. 신호가 없는 구간에서는 직전 단계(0%·50%·100%)를 유지합니다.',
      ],
      allocation: '종목별 균등 몫(1/N) 안에서 0% / 50% / 100% 3단계 운용 · 잔여 현금 유지',
      fit: '박스권·반복 등락 장세에 강함 · 강한 하락 추세에서 하단 매수 후 추가 하락 위험 유의',
    },
  ];
  window.STRATEGY_GUIDES = STRATEGY_GUIDES;
  let activeGuideId = 'regime', showAllGuides = false;
  const labels = {initialPct:'최초 매수 %',buy:'매수 조건',threshold:'매수 기준',unit:'매수 단위',amount:'금액 / 비율',
    maxBuys:'추가 매수 한도(회)',sell:'매도 조건',sellThreshold:'매도 기준',sellPct:'보유량 매도 %',
    stopLoss:'손절 %',everyWeeks:'관찰 간격(주)',reentry:'재진입'};
  const conditions = {none:'없음',always:'매번',lastDrop:'직전 매수가 대비 하락 %',lastGain:'직전 매수가 대비 상승 %',
    avgDrop:'평단 대비 하락 %',avgGain:'평단 대비 상승 %',above60:'SMA60 초과',below60:'SMA60 미만',
    crossUp:'SMA20이 60 상향 돌파',crossDown:'SMA20이 60 하향 돌파',rsiLow:'RSI 이하',rsiHigh:'RSI 이상'};
  const options = {buy:conditions,sell:conditions,unit:{initial:'초기금 %',cash:'잔여 현금 %',krw:'원',target:'목표 비중 %'},reentry:{false:'금지',true:'매수 조건 충족 시'}};
  let valid=false, mode='ai', aiGenerated=false, symbols='', parseCost=0, runId, shown;
  const defaultLimit=0.50;
  const choices=()=>$$('[name=classic]:checked').map(n=>n.value);
  const paired=()=>choices().includes('agent') && Boolean($('#w-pair')?.checked);
  const selectedSources=()=>paired()?['fundamentals','macro','news']:singleSources();
  const singleSources=()=>choices().includes('agent')?$$('[name=weeklySource]:checked').map(n=>n.value):[];
  const tradeModels=()=>$$('[name=tradeModel]:checked').map(n=>n.value);
  function syncMethodView(){
    const isAi=mode==='ai';
    const hasSymbols=currentSymbols().length>0;
    $('#w-tab-ai').classList?.toggle('active',isAi);
    $('#w-tab-manual').classList?.toggle('active',!isAi);
    $('#w-tab-ai').setAttribute('aria-selected',String(isAi));
    $('#w-tab-manual').setAttribute('aria-selected',String(!isAi));
    $('#w-ai-box').hidden=!isAi;
    $('#w-manual-box').hidden=isAi;
    $('#w-manual-empty').hidden=isAi||hasSymbols;
    const showRules=hasSymbols && (!isAi || aiGenerated);
    $('#w-rules-wrap').hidden=!showRules;
    $('#w-rules').hidden=!showRules;
    $('#w-rules-title').textContent=isAi?'생성된 종목별 규칙 (수정 가능)':'종목별 매매 규칙 직접 설정';
  }
  function setMode(next){
    mode=next==='manual'?'manual':'ai';
    if(mode==='manual'){
      valid=true;
      if(symbols!==currentSymbols().join(','))edit();
      for(const el of $$('#w-rules details'))el.open=true;
    }else{
      valid=aiGenerated;
      if(!aiGenerated && text.value.trim()){
        $('#w-summary').textContent='문장을 입력한 뒤 ‘매매 규칙 만들기’를 눌러 규칙을 생성하세요.';
      }else if(!aiGenerated){
        $('#w-summary').textContent='';
      }
    }
    syncMethodView();
  }
  const extra=()=>$$('#w-extra input[name=classic]');
  $('#w-toggle-extra').onclick=()=>{
    const inputs=extra(), checked=!inputs.every(n=>n.checked);
    inputs.forEach(n=>n.checked=checked);
    inputs[0]?.dispatchEvent(new Event('change',{bubbles:true}));
    estimate(true);
  };
  let priorSources=null;
  function syncSources(){
    const boxes=$$('[name=weeklySource]');
    if(paired()){
      if(!priorSources)priorSources=boxes.filter(n=>n.checked).map(n=>n.value);
      boxes.forEach(n=>{n.checked=true;n.disabled=true;});
    }else if(priorSources){
      boxes.forEach(n=>{n.checked=priorSources.includes(n.value);n.disabled=false;});
      priorSources=null;
    }
  }
  function renderStrategyGuide(){
    const tabsEl=$('#w-guide-tabs'), bodyEl=$('#w-guide-body'), allBtn=$('#w-guide-all');
    if(!tabsEl||!bodyEl)return;
    const picked=new Set(choices());
    if(allBtn)allBtn.textContent=showAllGuides?'선택 전략만 보기':'전체 9개 펼쳐 보기';
    tabsEl.hidden=showAllGuides;
    tabsEl.innerHTML=STRATEGY_GUIDES.map(g=>{
      const on=g.id===activeGuideId, sel=picked.has(g.id);
      return `<button type="button" role="tab" class="strat-guide-tab ${on?'active':''} ${sel?'is-checked':''}" aria-selected="${on}" data-guide-tab="${esc(g.id)}">${sel?'<i class="strat-dot" aria-hidden="true"></i>':''}${esc(g.name)}</button>`;
    }).join('');
    tabsEl.querySelectorAll?.('[data-guide-tab]').forEach(btn=>{
      btn.onclick=()=>{activeGuideId=btn.dataset.guideTab;renderStrategyGuide();};
    });
    const list=showAllGuides?STRATEGY_GUIDES:[STRATEGY_GUIDES.find(g=>g.id===activeGuideId)||STRATEGY_GUIDES[0]];
    bodyEl.className='strat-guide-body'+(showAllGuides?' all-grid':'');
    bodyEl.innerHTML=list.map(g=>{
      const sel=picked.has(g.id);
      return `<article class="strat-guide-card ${sel?'is-checked':''}">
        <div class="strat-guide-card-head">
          <div class="strat-guide-title">
            <strong>${esc(g.name)}</strong>
            <span class="hub-badge ${g.id==='agent'?'agent':'rules'}">${esc(g.tag)}</span>
            ${sel?'<span class="hub-badge ok">비교 선택됨</span>':''}
          </div>
        </div>
        <p class="strat-guide-summary">${esc(g.summary)}</p>
        <div class="strat-guide-sec">
          <h4>매주 판단 규칙</h4>
          <ul class="strat-guide-rules">${g.rules.map(r=>`<li>${esc(r)}</li>`).join('')}</ul>
        </div>
        <dl class="strat-guide-meta">
          <div><dt>자금 배분 방식</dt><dd>${esc(g.allocation)}</dd></div>
          <div><dt>유리한 장세 · 주의할 점</dt><dd>${esc(g.fit)}</dd></div>
        </dl>
      </article>`;
    }).join('');
  }
  if($('#w-guide-all'))$('#w-guide-all').onclick=()=>{showAllGuides=!showAllGuides;renderStrategyGuide();};
  $$('[data-guide-open]').forEach(btn=>{
    btn.addEventListener('click',e=>{
      e.preventDefault();e.stopPropagation();
      activeGuideId=btn.dataset.guideOpen;
      showAllGuides=false;
      renderStrategyGuide();
      $('#w-strategy-guide')?.scrollIntoView?.({behavior:'smooth',block:'nearest'});
    });
  });
  $$('[name=classic]').forEach(cb=>{
    cb.addEventListener('change',()=>{
      if(cb.checked)activeGuideId=cb.value;
      renderStrategyGuide();
    });
  });
  function estimate(event){
    syncSources();
    $('#w-toggle-extra').textContent=extra().every(n=>n.checked)?'5개 모두 해제':'5개 모두 선택';
    renderStrategyGuide();
    const agent=choices().includes('agent'), count=paired()?2:agent?tradeModels().length:0;
    $('#w-models').hidden=!agent;
    const note=$('#w-source-note');
    if(note)note.textContent=paired()?'확장 AI만 추가 자료 3종을 사용합니다. 매주 최대 2회 판단하므로 사용량과 실행 시간이 늘어납니다.':selectedSources().length?'추가 자료 '+selectedSources().length+'종 선택 · 매주 한 번에 분석합니다.':'기본 정보만 사용합니다.';

    const days=(Date.parse(form.elements.end.value)-Date.parse(form.elements.start.value))/86400000;
    if(event)$('#w-checked').textContent='';
    const weeks=choices().includes('agent') ? Math.max(0,Math.floor(days/7)+1)||0 : 0;
    $('#w-check').disabled=!currentSymbols().length;
    $('#w-overview').textContent=`내 전략 포함 ${1+choices().length-Number(agent)+count}개 전략 · ${currentSymbols().length}개 종목${weeks?' · '+(tradeModels()[0]||'모델 미선택')+' 매주 판단':''}`;
    $('#w-run').textContent=paired()?'두 AI와 비교하기':choices().includes('agent')?'AI와 비교하기':'비교 및 AI 해설';
    $('#w-fresh').parentElement.hidden=!choices().includes('agent');
  }
  function updateWeightSummary(){
    const inputs=$$('#w-rules [data-key="initialPct"]');
    const el=$('#w-weight-sum');
    if(!inputs.length){el.textContent='';el.classList?.remove('over');return;}
    const sum=inputs.reduce((a,n)=>a+(Number(n.value)||0),0);
    const over=sum>100.001;
    const cash=Math.max(0,100-sum);
    el.textContent=over
      ? `최초 매수 합계 ${sum.toFixed(1)}% · 100%를 초과했습니다`
      : `최초 매수 합계 ${sum.toFixed(1)}% · 잔여 현금 ${cash.toFixed(1)}%`;
    el.classList?.toggle('over',over);
  }
  function edit(rows){
    symbols=currentSymbols().join(',');
    $('#w-rules').innerHTML=currentSymbols().map((s,i)=>{
      const row=rows?.[i] || {initialPct:Math.floor(10000/currentSymbols().length)/100,buy:'none',threshold:0,unit:'initial',amount:0,maxBuys:0,sell:'none',sellThreshold:0,sellPct:100,stopLoss:0,everyWeeks:1,reentry:false};
      return `<details class="hub-card" data-symbol="${esc(s)}" ${rows || mode==='manual' || i===0?"open":""}><summary>${esc(s)} · 매매 규칙</summary><div class="four-fields">${Object.entries(labels).map(([k,label])=>{
        const control=options[k]?`<select data-key="${k}">${Object.entries(options[k]).map(([v,l])=>`<option value="${v}" ${String(row[k])===v?'selected':''}>${l}</option>`).join('')}</select>`:
          `<input type="number" min="0" step="any" required data-key="${k}" value="${esc(row[k])}">`;
        return `<label>${label}${control}</label>`;
      }).join('')}</div></details>`;
    }).join('');
    syncMethodView();
    updateWeightSummary();
  }
  function rules(){
    return $$('#w-rules details').map(el=>{
      const row={symbol:el.dataset.symbol};
      for(const n of el.querySelectorAll('[data-key]')){
        const k=n.dataset.key;
        row[k]=k==='reentry'?n.value==='true':options[k]?n.value:Number(n.value);
      }
      return row;
    });
  }
  function invalidate(){
    aiGenerated=false;
    if(mode==='ai'){
      valid=false;
      $('#w-summary').textContent=text.value.trim()?'‘매매 규칙 만들기’를 눌러 규칙을 생성하거나 ‘직접 전략 설정’ 탭으로 전환하세요.':'';
    }else{
      valid=true;
    }
    syncMethodView();
  }
  text.oninput=invalidate;
  $('#w-tab-ai').onclick=()=>setMode('ai');
  $('#w-tab-manual').onclick=()=>setMode('manual');
  $('#w-equal-weights').onclick=()=>{
    const inputs=$$('#w-rules [data-key="initialPct"]');
    if(!inputs.length)return;
    const each=Math.floor(10000/inputs.length)/100;
    inputs.forEach(n=>{n.value=String(each);});
    updateWeightSummary();
  };
  $('#w-rules').addEventListener('input',e=>{
    if(e?.target?.dataset?.key==='initialPct')updateWeightSummary();
  });
  const snippets={
    dip:n=>`${n}에 처음에 초기 자금의 30%씩 투자한다. 매주 직전 매수가보다 5% 이상 하락하면 초기 자금의 10%씩 종목당 최대 2회 추가 매수한다. 평균 매수가보다 20% 이상 오르면 전량 매도하고 재진입하지 않는다.`,
    sma60:n=>`첫 주에는 현금을 유지한다. 이후 매주 ${n}의 종가가 60일 이동평균선보다 높으면 목표 비중을 동일하게 맞춰 투자하고, 60일선 아래로 내려가면 전량 매도한다. 재진입을 허용한다.`,
    tp_sl:n=>`${n}에 초기 자금의 40%씩 투자하고 기간 중 평균 매수가 대비 15% 상승하면 보유량의 50%를 매도한다. 평균 매수가 대비 10% 하락하면 전량 손절한다.`,
  };
  for(const btn of $$('[data-w-snippet]')){
    btn.onclick=()=>{
      const list=currentSymbols();
      const target=list.length?list.join(', '):'선택한 종목';
      const fn=snippets[btn.dataset.wSnippet];
      if(!fn)return;
      setMode('ai');
      text.value=fn(target);
      invalidate();
      text.focus?.();
    };
  }
  form.addEventListener('input',estimate);
  $('[name=symbols]').addEventListener('change',()=>{
    if(symbols!==currentSymbols().join(',')){edit();invalidate();estimate(true);}
  });
  function payload(){
    const params=buildPayload();
    return {...params,compareSources:paired(),sources:selectedSources(),tradeModels:choices().includes('agent')&&tradeModels().length?tradeModels():['gpt-5.4-mini'],kind:'weekly',monthly:0,budget:Math.max(0,defaultLimit-parseCost),text:mode==='ai'?text.value:''};
  }
  async function work(fn){
    if(busy())return;
    setBusy(true);
    form.inert=true;
    try {await guard();await fn();}
    catch(e){status.textContent=weeklyMessage(e.message);status.scrollIntoView({block:'nearest'});}
    finally {window.FinUX?.job(null);setBusy(false);form.inert=false;$('#w-stop').hidden=true;estimate();}
  }
  $('#w-check').onclick=()=>work(async()=>{
    status.textContent='시세와 저장된 판단을 대조합니다…';
    window.FinUX?.job({status:'running',stage:'data'});
    const quote=await A.request('/api/hub/check',{...payload(),fresh:$('#w-fresh').checked});
    status.textContent='시세와 준비 기간을 확인했습니다.';
    $('#w-checked').textContent=`시세 확인 완료 · 최대 ${quote.weeks}주 비교 가능`;
  });
  $('#w-parse').onclick=()=>work(async()=>{
    if(!currentSymbols().length){
      $('#w-summary').textContent='투자 종목을 먼저 선택하세요.';
      return;
    }
    invalidate();
    status.textContent='매매 규칙을 정리하고 있습니다…';
    window.FinUX?.job({status:'running',stage:'interpret'});
    const draft=await A.request('/api/hub/interpret',payload());
    parseCost+=draft.usage.reduce((a,x)=>a+x.usd,0);
    if(draft.error){
      $('#w-summary').textContent=weeklyMessage(draft.error);
      throw Error(draft.error);
    }
    valid=!draft.unsupported.length;
    aiGenerated=valid;
    $('#w-summary').textContent=[draft.summary,...draft.questions.map(q=>'확인 필요 · '+q),...draft.unsupported.map(q=>'지원하지 않는 조건 · '+q)].join(' / ');
    if(valid)edit(draft.rules);
    else syncMethodView();
    status.textContent=valid?(draft.cached?'이전 해석을 불러왔습니다. 아래 종목별 규칙을 확인하거나 수정할 수 있습니다.':'매매 규칙을 만들었습니다. 아래 종목별 규칙을 확인·수정하거나 바로 비교할 수 있습니다.'):'문장을 수정하거나 ‘직접 전략 설정’ 탭으로 전환하세요.';
  });
  function stopButton(id){
    runId=id;
    $('#w-stop').hidden=false;
    $('#w-stop').onclick=async()=>{
      try {await A.request('/api/hub/stop',{id:runId});status.textContent='현재 요청 완료 후 중단합니다.';}
      catch(e){status.textContent=weeklyMessage(e.message);}
    };
  }
  function execute(preview,resumeId,resumeLimit){
    if(!resumeId && !preview && choices().includes('agent') && tradeModels().length!==1){
      status.textContent='자율 투자 모델을 하나만 선택하세요.';
      $('[name=tradeModel]').focus();
      return;
    }
    if(!resumeId && !currentSymbols().length){
      status.textContent='투자 종목을 먼저 선택하세요.';
      $('#candidate-open').focus();
      return;
    }
    if(!resumeId && !valid){
      status.textContent='자연어 전략을 입력하고 ‘매매 규칙 만들기’를 누르거나 ‘직접 전략 설정’ 탭을 선택하세요.';
      $('#w-summary').textContent=status.textContent;
      return;
    }
    if(!resumeId)for(const n of $$('#w-rules input:invalid'))n.closest('details').open=true;
    if(!resumeId && $$('#weekly input, #hub-form > section input').some(n=>!n.reportValidity()))return;
    work(async()=>{
      const health=preview?null:await A.request('/api/health');
      if(!preview && ((!resumeId && paired() && !health.weeklyPair) || (!resumeId && selectedSources().length && !health.weeklySources) || !health.weeklyModels || health.weeklyTradeSchema!==2 || !(health.weeklyTradeOutputLimit>=4096))){
        const message='서비스 업데이트가 필요합니다. 서버를 다시 시작하고 화면을 새로고침하세요.';
        if(resumeId)$('#w-resume').textContent=message;
        throw Error(message);
      }
      const request=resumeId?{kind:'weekly',budget:resumeLimit,resumeId,retry:true}:
        {...payload(),preview,choices:choices(),rules:rules(),fresh:$('#w-fresh').checked};
      status.textContent='시세와 환율을 확인합니다…';
      window.FinUX?.job({status:'running',stage:'data',progress:8});
      const job=await A.request('/api/hub/weekly',request);
      stopButton(job.runId);
      try {sessionStorage.setItem(storageKey,job.job);} catch {}
      await poll(job.job);
      $('#hub-results').scrollIntoView({behavior:'smooth'});
    });
  }
  $('#w-preview').onclick=()=>execute(true);
  $('#w-run').onclick=()=>execute(false);
  form.after(status,$('#w-stop'));
  edit();
  estimate();
  return {
    weeklyMessage,
    resume(id, limit) { execute(false, id, limit); },
    restore(cfg){
      if(cfg.symbols?.length)$('#candidate-picker').restoreSymbols(cfg.symbols,cfg.assetNames);

      text.value=cfg.text||'';
      $('#w-fresh').checked=cfg.fresh;
      $('#w-pair').checked=Boolean(cfg.compareSources);
      priorSources=null;
      $$('[name=weeklySource]').forEach(n=>{n.disabled=false;n.checked=!cfg.compareSources && (cfg.sources||[]).includes(n.value);});
      $$('[name=classic]').forEach(n=>n.checked=cfg.choices.includes(n.value));
      $$('[name=tradeModel]').forEach(n=>n.checked=n.value===(cfg.tradeModels?.[0]||'gpt-5.4-mini'));
      const hasText=Boolean((cfg.text||'').trim());
      mode=hasText?'ai':'manual';
      aiGenerated=hasText && Boolean(cfg.rules?.length);
      valid=true;
      edit(cfg.rules);
      $('#w-summary').textContent=hasText?'규칙이 적용됐습니다. 아래 종목별 규칙을 수정하거나 문장을 바꾼 뒤 다시 생성할 수 있습니다.':'';
      estimate(true);
    },
    async progress(job,render){
      stopButton(job.runId);
      if(job.stage==='weekly' && shown!==job.runId){
        try{
          const saved=await A.request('/api/research/saved/'+encodeURIComponent(job.runId));
          if(saved.results.length){shown=job.runId;render(saved);}
        }catch{}
      }
    },
    details(data,palette){
      const rows=data.results, report=data.report, summary=data.comparison;
      estimate();
      const models=data.config.aiVariants||data.config.tradeModels||['gpt-5.4-mini'];
      const waiting=data.config.choices.includes('agent') && !data.config.preview && rows.filter(r=>r.category==='agent').length<models.length;
      const active=data.activeVariant||data.activeModel||models[0];
      const historyFor=m=>m===models[0]?data.decisions||{}:data.otherDecisions?.[m]||{};
      const completed=Object.entries(historyFor(active)).sort(([a],[b])=>a.localeCompare(b));
      const paused=data.status==='paused'||(data.status==='running'&&!busy());
      const limitReached=data.notice==='실행 예산을 초과합니다.';
      const low=Math.min(-.001,...rows.map(r=>r.metrics.mdd));
      const lines=rows.map((r,i)=>`<polyline fill="none" stroke="${palette[i]}" stroke-width="2" points="${r.points.map((p,j)=>[45+810*j/Math.max(1,r.points.length-1),15+130*p.drawdown/low].join(',')).join(' ')}"/>`).join('');
      const section=$('#hub-results');
      const panels=[...section.querySelectorAll(':scope > section.panel')];
      panels[0].before(panels[1]);
      panels[0].insertAdjacentHTML('beforeend',`<h3>고점 대비 낙폭</h3><svg class="hub-chart" viewBox="0 0 900 165" role="img" aria-label="낙폭"><text x="0" y="20">0%</text><text x="0" y="155">${pct(low)}</text>${lines}</svg>`);
      window.FinUX?.chart(panels[0].querySelector('svg:last-of-type'),rows,'drawdown',null,data.config.end);
      panels[1].insertAdjacentHTML('beforebegin',`<section class="panel"><h3>${paused?'일시정지':data.config.preview?'규칙별 성과':report?'종합 해설':'비교 진행 중'}</h3>
        ${paused?`<p>${esc(data.next==="report"?"종합 해설":data.next==="agent"?"AI 자율 투자":data.next)} · ${esc(weeklyMessage(data.notice))} 완료된 판단은 저장했습니다.</p><button class="button primary" id="w-resume">${limitReached?'투자 조건 수정':data.next==='report'?'해설만 다시 요청':'이어서 비교하기'}</button>`:''}
        ${waiting?`<h4>AI 자율 투자 · ${esc(active)} · ${paused?'일시정지':'진행 중'} · 판단 ${completed.length}회 저장</h4>
          ${completed.length?`<details open><summary>완료한 판단</summary>${completed.map(([date,{answer}])=>
            `<p>${esc(date)} · ${answer.action==='HOLD'?'무거래':answer.targets.map(t=>esc(t.symbol==='cash'?'현금':t.symbol)+' '+esc(t.pct)+'%').join(' · ')} — ${esc(answer.reason)}</p>`).join('')}</details>`:''}`:''}
        ${report?[report.summary,report.differences,report.costs,report.improvements].map(x=>`<p>${esc(x)}</p>`).join('')+`<small>근거 · ${esc(report.dates.join(', '))} / ${esc(report.metrics.join(', '))}</small>`:''}
        ${summary?`<p>누적수익률 최대 격차 · ${esc(summary.peakDate)} · ${summary.peakGapPctPoints.toFixed(2)}%p</p>`:''}
        </section>`);
      if(paused){
        estimate();
        $('#w-resume').onclick=limitReached?()=>$('#hub-edit').click():()=>execute(false,data.id,data.budget);
      }
      panels[0].insertAdjacentHTML('afterend',`<section class="panel"><h3>날짜별 판단과 체결</h3>
        <select aria-label="판단일" id="w-day">${data.calendar.map(d=>`<option>${esc(d)}</option>`).join('')}</select><div id="w-log"></div></section>`);
      const day=$('#w-day');
      day.onchange=()=>{
        const d=day.value,m=data.market[Date.parse(d)/1000];
        const modelTable=models.length>1 && data.config.choices.includes('agent') && !data.config.preview
          ? `<h4>${models.length>1?'AI 계좌별 투자 판단':'AI 투자 판단'}</h4><div class="table-scroll"><table class="four-table">
             <thead><tr><th>모델</th><th>목표 비중</th><th>실제 체결</th><th>판단 근거</th></tr></thead>
             <tbody>${models.map(model=>{
               const answer=historyFor(model)[d]?.answer;
               const row=rows.find(r=>(r.variant||r.model)===model);
               const fills=row?.trades.filter(t=>t.signalAt.startsWith(d))||[];
               const target=!answer?(row?'판단 없음':'대기 중'):answer.action==='HOLD'?'기존 보유 유지':
                 answer.targets.map(t=>esc(t.symbol==='cash'?'현금':t.symbol)+' '+esc(t.pct)+'%').join('<br>');
               return `<tr><th>${esc(row?.label||model)}</th><td>${target}</td><td>${fills.map(t=>esc(t.date.slice(0,10))+' · '+esc(t.symbol)+' '+esc(t.side)+' '+money(t.amountKRW)).join('<br>')||(row?'체결 없음':'—')}</td><td style="white-space:normal;min-width:180px">${esc(answer?.reason||'—')}</td></tr>`;
             }).join('')}</tbody></table></div>`:'';
        $('#w-log').innerHTML=modelTable+`<p class="field-note">${Object.entries(m).map(([s,x])=>`${esc(s)} · 종가 ${x.price.toFixed(2)} / SMA60 ${x.sma60.toFixed(2)} / RSI ${x.rsi.toFixed(1)}`).join('<br>')}</p>`+rows.map(r=>{
          const p=r.points.find(x=>x.date===d),sig=r.signals.find(x=>x.date===d);
          const fills=r.trades.filter(t=>t.signalAt.startsWith(d));
          const weights=w=>Object.entries(w||{}).map(([s,v])=>esc(s)+' '+pct(v)).join(' · ');
          return `<article class="hub-card"><strong>${esc(r.label)} · ${money(p.value)} / 현금 ${money(p.cash)}</strong>
            <p>${esc(sig?.action||'판단 없음')} ${esc(sig?.reason)} ${weights(sig?.weights)}</p>
            ${fills.map(t=>`<p>${esc(t.date)} · ${esc(t.symbol)} ${esc(t.side)} ${money(t.amountKRW)}</p>`).join('')}</article>`;
        }).join('');
      };
      day.onchange();
    }
  };
};
