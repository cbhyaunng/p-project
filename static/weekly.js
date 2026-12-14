'use strict';
window.weeklyHub = ({$, $$, A, esc, money, pct, buildPayload, guard, currentSymbols, poll, storageKey, busy, setBusy}) => {
  function weeklyMessage(message=''){
    if(String(message).startsWith('AI 응답이 완료되지 않았습니다.'))return 'AI 응답이 중간에 끝났습니다. 이어서 비교하면 멈춘 지점부터 다시 요청합니다.';
    if(/일일.*예산/.test(message))return '오늘의 분석 한도에 도달했습니다. 내일 오전 9시 이후 이어서 진행하세요.';
    if(/예산|청구|과금|결제|잔액·호출|\$[0-9]/.test(message))return '분석 한도에 도달했습니다. 더 짧은 기간으로 새 비교를 시작하세요.';
    return message;
  }
  const form = $('#hub-form'), status = $('#hub-status'), text = $('#w-text');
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
  function estimate(event){
    const agent=choices().includes('agent'), count=agent?tradeModels().length:0;
    $('#w-models').hidden=!agent;

    const days=(Date.parse(form.elements.end.value)-Date.parse(form.elements.start.value))/86400000;
    if(event)$('#w-checked').textContent='';
    const weeks=choices().includes('agent') ? Math.max(0,Math.floor(days/7)+1)||0 : 0;
    $('#w-check').disabled=!currentSymbols().length;
    $('#w-overview').textContent=`내 전략 포함 ${1+choices().length-Number(agent)+count}개 전략 · ${currentSymbols().length}개 종목${weeks?' · '+(tradeModels()[0]||'모델 미선택')+' 매주 판단':''}`;
    $('#w-run').textContent=choices().includes('agent')?'AI와 비교하기':'비교 및 AI 해설';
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
    return {...params,tradeModels:choices().includes('agent')&&tradeModels().length?tradeModels():['gpt-5.4-mini'],kind:'weekly',monthly:0,budget:Math.max(0,defaultLimit-parseCost),text:mode==='ai'?text.value:''};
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
      if(!preview && (!health.weeklyModels || health.weeklyTradeSchema!==2 || !(health.weeklyTradeOutputLimit>=4096))){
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
      const models=data.config.tradeModels||['gpt-5.4-mini'];
      const waiting=data.config.choices.includes('agent') && !data.config.preview && rows.filter(r=>r.category==='agent').length<models.length;
      const active=data.activeModel||models[0];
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
          ? `<h4>${models.length>1?'AI 모델별 투자 판단':'AI 투자 판단'}</h4><div class="table-scroll"><table class="four-table">
             <thead><tr><th>모델</th><th>목표 비중</th><th>실제 체결</th><th>판단 근거</th></tr></thead>
             <tbody>${models.map(model=>{
               const answer=historyFor(model)[d]?.answer;
               const row=rows.find(r=>r.model===model);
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
