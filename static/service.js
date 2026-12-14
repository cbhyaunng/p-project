'use strict';
(() => {
  const terms = [
    ['누적 수익률','투자 시작부터 해당 시점까지 자산이 얼마나 늘거나 줄었는지 보여줍니다.'],
    ['시간가중수익률 · TWR','입출금 전후로 기간을 나눠 수익률을 연결합니다. 납입 시점이나 금액이 다른 전략을 비교할 때 유용합니다.'],
    ['연환산 복리수익률 · CAGR','시작 금액에서 마지막 금액까지 매년 같은 비율로 성장했다고 가정한 수익률입니다. 짧은 기간의 연환산 값은 크게 달라질 수 있습니다.'],
    ['최대 낙폭 · MDD','이전 고점에서 가장 크게 떨어진 비율입니다. 100만 원에서 80만 원으로 하락하면 낙폭은 −20%입니다.'],
    ['변동성','수익률이 평균을 중심으로 얼마나 크게 오르내렸는지 나타냅니다. 상승과 하락을 모두 반영합니다.'],
    ['샤프지수 · Sharpe','무위험 수익률을 초과한 성과를 변동성에 비춰 비교합니다. 변동성이 0이면 계산할 수 없습니다.'],
    ['소르티노지수 · Sortino','목표 수익률을 밑돈 변동을 기준으로 초과 성과를 비교합니다.'],
    ['상관계수','두 자산의 수익률이 함께 움직인 정도입니다. +1에 가까우면 같은 방향, −1에 가까우면 반대 방향입니다.'],
    ['베타','시장 수익률 변화에 자산이 얼마나 민감했는지를 나타냅니다. 비교한 시장과 기간에 따라 달라집니다.'],
    ['이동평균 · SMA','최근 일정 기간의 종가를 평균한 값으로 가격의 추세를 살펴봅니다.'],
    ['상대강도지수 · RSI','최근 상승폭과 하락폭을 비교해 가격 움직임의 강도를 0~100으로 표시합니다.'],
    ['리밸런싱','가격 변동 등으로 달라진 자산 비중을 목표에 맞춰 다시 조정합니다.'],
    ['회전율','보유 자산 규모와 비교해 거래가 얼마나 많았는지 보여줍니다.'],
    ['수정종가','배당이나 주식 분할 등을 반영한 과거 종가입니다. 당시 실제 거래 가격과 다를 수 있습니다.'],
    ['컨텍스트 · 토큰','컨텍스트는 AI가 한 번의 판단에 참고하는 자료입니다. 토큰은 이 자료의 길이를 세는 단위입니다.'],
    ['PER · 주가수익비율','주가가 주당순이익의 몇 배인지 나타냅니다. 적자 기업은 해석이 어렵습니다.'],
    ['PBR · 주가순자산비율','주가를 주당순자산으로 나눈 값입니다.'],
    ['ROE · 자기자본이익률','자기자본에 비해 얼마나 많은 순이익을 냈는지 보여줍니다.']
  ];
  const glossary = document.createElement('dialog');
  glossary.id='fin-terms';
  glossary.setAttribute('aria-labelledby','fin-terms-title');
  glossary.innerHTML='<div><h2 id="fin-terms-title">금융 용어 도움말</h2><button type="button">닫기</button></div><input type="search" aria-label="용어 검색" placeholder="MDD, 샤프지수, 리밸런싱 등"><dl></dl><p hidden>일치하는 용어가 없습니다. 다른 단어로 검색해 보세요.</p>';
  document.body.append(glossary);
  const search=glossary.querySelector('input');
  const normalize=s=>s.toLowerCase().replace(/\s/g,'');
  function filter(){
    const matches=terms.filter(([k,v])=>normalize(k+v).includes(normalize(search.value)));
    glossary.querySelector('dl').innerHTML=matches.map(([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join('');
    glossary.querySelector('p').hidden=matches.length>0;
  }
  search.oninput=filter;
  glossary.querySelector('button').onclick=()=>glossary.close();
  const help=document.createElement('button');
  help.className='fin-help'; help.type='button'; help.textContent='용어 도움말';
  help.setAttribute('aria-haspopup','dialog');
  help.onclick=()=>{search.value='';filter();glossary.showModal();glossary.scrollTop=0;search.focus();};
  (document.querySelector('.site-header .header-actions')||document.querySelector('main'))?.prepend(help);

  const labels={interpret:'전략 해석',queued:'시작 대기',data:'시세와 환율 확인',collect:'자료 수집',coverage:'자료 확인',quant:'위험 지표 계산',
    evidence:'뉴스·재무 수집',agents:'영역별 분석',ai:'AI 전략 선정',candidates:'후보 비교',weekly:'주간 투자 판단',
    experiment:'조건별 투자 판단',evaluation:'성과 계산',summary:'결과 요약',report:'종합 해설',save:'결과 저장'};
  const stageDefaults={queued:8,interpret:30,data:18,collect:28,coverage:32,quant:45,evidence:60,candidates:45,ai:58,agents:68,weekly:25,experiment:35,evaluation:72,summary:86,report:90,save:95};
  const status=document.querySelector('#four-loading-message, #stock-status, #experiment-status, #pf-status, #hub-status, #four-status');
  const track=document.createElement('div');
  track.className='fin-work';
  track.setAttribute('role','status');
  track.innerHTML='<div><b></b><span></span></div><div class="fin-bar" aria-hidden="true"><i class="fin-bar-fill"></i></div><progress class="fin-progress-sr" max="100" value="0" aria-label="현재 단계 진행률"></progress>';
  let currentPct=0, ceilingPct=0, trickleTimer=null, lastStepText='';
  function paintBar(pctVal, stepText){
    const clamped=Math.max(0,Math.min(100,Math.round(pctVal)));
    const bar=track.querySelector('progress');
    const fill=track.querySelector('.fin-bar-fill');
    bar.max=100;
    bar.value=clamped;
    if(fill && fill.style)fill.style.width=clamped+'%';
    const line=stepText?`${clamped}% · ${stepText}`:`${clamped}% · 처리 중`;
    const span=track.querySelector('span');
    if(span.textContent!==line)span.textContent=line;
  }
  function stopTrickle(){
    if(trickleTimer){clearInterval(trickleTimer);trickleTimer=null;}
  }
  function job(j){
    if(!status || j?.status!=='running'){
      stopTrickle();
      currentPct=0;ceilingPct=0;lastStepText='';
      track.remove();
      return;
    }
    const count=String(j.message||'').match(/(?:^|\s)(\d+)\/(\d+)(?=\s|$)/);
    const measured=count && +count[2]>0 && +count[1]<=+count[2];
    const hasServerPct=typeof j.progress==='number' && Number.isFinite(j.progress);
    let computed;
    if(hasServerPct){
      computed=j.progress;
    }else if(measured){
      computed=Math.round((+count[1]-1)/+count[2]*100);
    }else{
      computed=stageDefaults[j.stage]??20;
    }
    const minVisible=measured && !hasServerPct ? Math.max(0,computed) : Math.max(5,computed);
    currentPct=Math.max(currentPct,Math.min(96,minVisible));
    ceilingPct=Math.min(96,Math.max(currentPct, (hasServerPct || !measured) ? currentPct+12 : Math.round(+count[1]/+count[2]*100)));
    const title=labels[j.stage]||'분석 진행 중';
    const heading=track.querySelector('b');
    if(heading.textContent!==title)heading.textContent=title;
    lastStepText=measured?`${count[2]}개 중 ${count[1]}번째 처리 중`:'처리 중';
    paintBar(currentPct,lastStepText);
    if(!track.isConnected)status.before(track);
    if(!trickleTimer && typeof setInterval==='function'){
      trickleTimer=setInterval(()=>{
        if(!track.isConnected){stopTrickle();return;}
        if(currentPct<ceilingPct){
          currentPct=Math.min(ceilingPct,currentPct+1);
          paintBar(currentPct,lastStepText);
        }
      },1200);
    }
  }
  function explain(message,code){
    const text=String(message||'요청을 완료하지 못했습니다.');
    if(/Failed to fetch|Load failed|NetworkError|fetch failed/i.test(text))return '서버에 연결할 수 없습니다. 네트워크와 서버 실행 상태를 확인한 뒤 새로고침하세요. 분석을 다시 시작하기 전에 저장 결과를 확인하세요.';
    if(code===401 && !/API|OpenAI/.test(text))return '로그인이 필요합니다. 다시 로그인한 뒤 저장한 결과를 확인하세요.';
    if(code===404 && /작업/.test(text))return '분석 작업을 찾을 수 없습니다. 마이페이지에서 저장 여부를 확인하고, 미완료 결과가 있으면 이어서 실행하세요.';
    if(/유효하지 않은 가격|가격.*(없습니다|공백|부족)|시세.*누락/.test(text) && !/변경|조정|확인해/.test(text))return text+' 종목의 상장일과 조회 기간을 확인하고, 기간을 줄여 다시 시도하세요.';
    if(/이미 분석/.test(text))return '다른 분석이 진행 중입니다. 작업이 끝난 뒤 다시 실행하세요.';
    if(/응답 형식|근거가 올바르지/.test(text))return text+' 저장 결과를 확인하고, 이어서 실행할 수 있으면 중단된 단계부터 재개하세요.';
    if(code>=500 && !/다시|확인/.test(text))return text+' 잠시 후 저장 결과를 확인하고 문제가 계속되면 서버 상태를 확인하세요.';
    return text;
  }

  const tip=document.createElement('div');
  tip.className='fin-tip';tip.hidden=true;tip.setAttribute('role','tooltip');document.body.append(tip);
  function hide(){tip.hidden=true;}
  window.addEventListener('scroll',hide,true);
  window.addEventListener('resize',hide);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')hide();});
  document.addEventListener('pointerdown',hide);
  // Keep table labels and sortable headings intact.
  const termFor = label => terms.find(([name])=>name.split(' · ').some(key=>
    normalize(label).split('(')[0]===normalize(key) || normalize(label)===normalize(key)));
  document.addEventListener('pointerover',event=>{
    const cell=event.target.closest('th,dt');
    if(!cell || glossary.open || cell.title || event.pointerType==='touch') return;
    const term=termFor(cell.textContent.trim());
    if(!term)return;
    tip.textContent=term[1];
    tip.hidden=false;
    tip.style.top=Math.max(6,Math.min(innerHeight-tip.offsetHeight-6,cell.getBoundingClientRect().bottom+5))+'px';
    tip.style.left=Math.max(6,Math.min(innerWidth-tip.offsetWidth-6,event.clientX-30))+'px';
    cell.addEventListener('pointerleave',hide,{once:true});
  });
  function chart(svg,rows,field,currency,endDate){
    if(!svg||!rows.length)return;
    const series=rows.filter(r=>r.points?.length);
    if(!series.length)return;
    const size=Math.max(...series.map(r=>r.points.length));
    const left=field==='price'?40:45,span=field==='price'?830:810;
    let ix=0;
    svg.setAttribute('tabindex','0');
    svg.setAttribute('aria-description','좌우 방향키로 날짜를 변경하고 Esc로 닫습니다.');
    const marker=document.createElementNS(svg.namespaceURI,'line');
    marker.setAttribute('y2',svg.viewBox.baseVal.height-22);
    marker.setAttribute('stroke','#7285aa');marker.setAttribute('stroke-dasharray','4 4');
    marker.style.display='none';
    svg.append(marker);
    const clear=()=>{marker.style.display='none';hide();};
    const fmt=new Intl.NumberFormat('ko-KR',{maximumFractionDigits:currency==='USD'?4:2});
    function show(fraction){
      const f=Math.max(0,Math.min(1,fraction));
      ix=Math.round(f*(size-1));
      const x=left+span*f;
      marker.style.display='';marker.setAttribute('x1',x);marker.setAttribute('x2',x);
      const points=series.map(r=>r.points[Math.round(f*(r.points.length-1))]);
      const dateLabel=p=>field==='price'?p.date:
        (endDate && p.date>endDate ? endDate+' 종료 평가 · '+p.date : p.date)+' 09:00 KST';
      const same=points.every(p=>p.date===points[0].date);
      const lines=points.map((p,i)=>{
        const n=p[field];
        const val=!Number.isFinite(n)?'—':field==='price'||field==='value'?fmt.format(n)+(currency==='USD'?' USD':'원'):((field==='nav'?n-1:n)*100).toFixed(2)+'%';
        return (same?'':dateLabel(p)+'  ')+(series[i].label||'수정종가')+'   '+val;
      });
      tip.textContent=(same?dateLabel(points[0])+'\n':'')+lines.join('\n');
      tip.hidden=false;
      const pos=new DOMPoint(x,0).matrixTransform(svg.getScreenCTM());
      tip.style.left=Math.max(6,Math.min(innerWidth-tip.offsetWidth-8,pos.x+10))+'px';
      tip.style.top=Math.max(6,Math.min(innerHeight-tip.offsetHeight-8,pos.y+8))+'px';
    }
    svg.onpointerdown=svg.onpointermove=e=>{
      const matrix=svg.getScreenCTM();
      if(matrix)show((new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse()).x-left)/span);
    };
    svg.onpointerleave=e=>{if(e.pointerType!=='touch')clear();};
    svg.onblur=clear;
    svg.onkeydown=e=>{
      if(e.key==='Escape')clear();
      if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
        e.preventDefault();
        show(e.key==='Home'?0:e.key==='End'?1:(ix+(e.key==='ArrowRight'?1:-1))/Math.max(1,size-1));
      }
    };
    svg.onfocus=()=>show(ix/Math.max(1,size-1));
  }
  for(const node of document.querySelectorAll('#hub-status,#pf-status,#experiment-status,#stock-status,#four-status,#form-error,#input-error,#storage-notice,#w-summary')){
    new MutationObserver(()=>{
      const failed=/실패|오류|할 수 없|못했|필요합니다|찾을 수 없|응답 시간|연결되지|유효하지|다시 로그인|도달했습니다/.test(node.textContent);
      node.classList.toggle('fin-problem',failed && !track.isConnected);
    }).observe(node,{childList:true,characterData:true,subtree:true});
  }

  // 2) Korean currency hint formatter for capital / cash inputs
  function formatKRW(val){
    const n=Number(val);
    if(!Number.isFinite(n)||n<=0)return '';
    const rounded=Math.round(n);
    const eok=Math.floor(rounded/100000000);
    const man=Math.floor((rounded%100000000)/10000);
    const rem=rounded%10000;
    const parts=[];
    if(eok)parts.push(eok.toLocaleString('ko-KR')+'억');
    if(man)parts.push(man.toLocaleString('ko-KR')+'만');
    if(rem)parts.push(rem.toLocaleString('ko-KR'));
    return parts.length?parts.join(' ')+'원':'';
  }
  function formatUSD(val){
    const n=Number(val);
    if(!Number.isFinite(n)||n<=0)return '';
    return '$'+n.toLocaleString('en-US',{maximumFractionDigits:2});
  }
  const moneyUpdaters=[];
  function initMoneyHints(){
    for(const inp of document.querySelectorAll('input[name="capital"], input[name="cashKRW"], input[name="cashUSD"]')){
      if(inp.dataset?.finHintBound)continue;
      if(inp.dataset)inp.dataset.finHintBound='1';
      const hint=document.createElement('small');
      hint.className='fin-money-hint';
      const isUsd=inp.name==='cashUSD';
      const update=()=>{hint.textContent=isUsd?formatUSD(inp.value):formatKRW(inp.value);};
      inp.after?.(hint);
      inp.addEventListener('input',update);
      inp.addEventListener('change',update);
      moneyUpdaters.push(update);
      update();
    }
  }
  function refreshHints(){moneyUpdaters.forEach(fn=>{try{fn();}catch{}});}

  // 2) Quick date period buttons for forms with start & end inputs
  function isoDate(d){return d.toISOString().slice(0,10);}
  function initPeriodShortcuts(){
    const startInp=document.querySelector('form input[name="start"]');
    const endInp=document.querySelector('form input[name="end"]');
    const wrap=startInp?.closest?.('.four-fields');
    if(!startInp||!endInp||!wrap||wrap.dataset?.finPeriodBound)return;
    if(wrap.dataset)wrap.dataset.finPeriodBound='1';
    const bar=document.createElement('div');
    bar.className='fin-period-bar';
    bar.setAttribute('role','group');
    bar.setAttribute('aria-label','투자 기간 빠른 선택');
    const now=new Date();
    const yesterday=new Date(Date.UTC(now.getUTCFullYear(),now.getUTCMonth(),now.getUTCDate()-1));
    const shiftMonths=(base,m)=>new Date(Date.UTC(base.getUTCFullYear(),base.getUTCMonth()-m,base.getUTCDate()));
    const presets=[
      ['최근 6개월',()=>[isoDate(shiftMonths(yesterday,6)),isoDate(yesterday)]],
      ['최근 1년',()=>[isoDate(shiftMonths(yesterday,12)),isoDate(yesterday)]],
      ['최근 2년',()=>[isoDate(shiftMonths(yesterday,24)),isoDate(yesterday)]],
      ['2025년 전체',()=>['2025-01-01','2025-12-31']],
    ];
    const lbl=document.createElement('span');
    lbl.className='fin-period-label';
    lbl.textContent='기간 빠른 선택';
    bar.append(lbl);
    for(const [title,rangeFn] of presets){
      const b=document.createElement('button');
      b.type='button';b.className='fin-chip';b.textContent=title;
      b.onclick=()=>{
        const [s,e]=rangeFn();
        startInp.value=s;endInp.value=e;
        startInp.dispatchEvent(new Event('input',{bubbles:true}));
        endInp.dispatchEvent(new Event('input',{bubbles:true}));
      };
      bar.append(b);
    }
    wrap.after?.(bar);
  }

  // 5) Shared collapsible input form bar when results are shown
  function collapseForm(form, summaryText, onExpand){
    if(!form)return;
    let bar=document.querySelector('#fin-collapsed-bar');
    if(!bar){
      bar=document.createElement('div');
      bar.id='fin-collapsed-bar';
      bar.className='fin-collapsed-bar';
      form.before?.(bar);
    }
    const textEl=document.createElement('span');
    textEl.className='fin-collapsed-summary';
    textEl.textContent=summaryText||'입력 조건이 접혀 있습니다.';
    const btn=document.createElement('button');
    btn.type='button';btn.className='button secondary';btn.textContent='조건 펼치기 · 수정';
    btn.onclick=()=>{
      form.hidden=false;
      bar.hidden=true;
      refreshHints();
      if(onExpand)onExpand();
      form.scrollIntoView?.({behavior:'smooth',block:'start'});
    };
    bar.replaceChildren?.(textEl,btn);
    bar.hidden=false;
    form.hidden=true;
  }
  function expandForm(form){
    if(form)form.hidden=false;
    const bar=document.querySelector('#fin-collapsed-bar');
    if(bar)bar.hidden=true;
    refreshHints();
  }

  // 7) Recent saved runs switcher in each main tool's page heading
  const RECENT_KIND_MAP={'/strategy-hub':'hub','/portfolio-diagnosis':'portfolio','/stock-analysis':'stock','/experiment-lab':'experiment'};
  let recentSeq=0,recentBoundAccount=false;
  async function refreshRecentRuns(){
    if(typeof location==='undefined'||location.protocol==='file:')return false;
    const pathname=(location.pathname||'/').replace(/\/+$/,'')||'/';
    const kind=RECENT_KIND_MAP[pathname];
    const heading=document.querySelector('main .page-heading');
    const A=window.FolioAccount;
    if(!kind||!heading||!A?.ready)return false;
    if(!recentBoundAccount&&typeof A.onChange==='function'){
      recentBoundAccount=true;
      A.onChange(()=>{refreshRecentRuns();});
    }
    const token=++recentSeq;
    try{
      await A.ready;
      if(token!==recentSeq)return true;
      const prev=heading.querySelector?.('.fin-recent-wrap');
      if(!A.user?.()){prev?.remove?.();return true;}
      const r=await A.request('/api/research/saved');
      if(token!==recentSeq)return true;
      const list=(r.items||[]).filter(x=>(x.config?.kind||x.kind||'')===kind).slice(0,8);
      if(!list.length){prev?.remove?.();return true;}
      const wrap=document.createElement('div');
      wrap.className='fin-recent-wrap';
      const sel=document.createElement('select');
      sel.className='fin-recent-select';
      sel.setAttribute('aria-label','최근 저장 기록 바로 불러오기');
      const currentId=new URLSearchParams(location.search||'').get('saved')||'';
      const def=document.createElement('option');
      def.value='';def.textContent=`최근 저장 기록 (${list.length}건)`;
      sel.append(def);
      for(const x of list){
        const opt=document.createElement('option');
        opt.value=x.id;
        const syms=(x.symbols||[]).slice(0,3).join(', ');
        const dt=new Date(x.createdAt).toLocaleDateString('ko-KR',{month:'2-digit',day:'2-digit'});
        const cfg=x.config||{};
        const desc=kind==='portfolio'?`${syms||((cfg.holdings?.length||0)+'종목')}`
          :kind==='stock'?`${cfg.symbol||syms} (${cfg.asOf||''})`
          :`${syms||'전략'} · ${cfg.start||''}~${cfg.end||''}`;
        opt.textContent=`[${dt}] ${desc}`;
        if(x.id===currentId)opt.selected=true;
        sel.append(opt);
      }
      sel.onchange=()=>{
        if(sel.value)location.href=pathname+'?saved='+encodeURIComponent(sel.value);
      };
      wrap.append(sel);
      heading.querySelector?.('.fin-recent-wrap')?.remove?.();
      heading.append(wrap);
      return true;
    }catch{return false;}
  }
  function initRecentRuns(){
    if(typeof location==='undefined'||location.protocol==='file:')return;
    const pathname=(location.pathname||'/').replace(/\/+$/,'')||'/';
    if(!RECENT_KIND_MAP[pathname])return;
    let tries=0,settled=false;
    const tryAttach=async()=>{
      if(settled)return;
      if(window.FolioAccount?.ready&&document.querySelector('main .page-heading')){
        settled=true;
        await refreshRecentRuns();
        return;
      }
      if(++tries<100&&typeof setTimeout==='function')setTimeout(tryAttach,50);
    };
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',tryAttach,{once:true});
    else tryAttach();
    window.addEventListener?.('load',()=>{if(!settled||!document.querySelector('main .page-heading .fin-recent-wrap'))refreshRecentRuns();},{once:true});
  }

  initMoneyHints();
  initPeriodShortcuts();
  initRecentRuns();
  window.FinUX={chart,job,explain,formatKRW,refreshHints,collapseForm,expandForm,refreshRecentRuns};
})();
