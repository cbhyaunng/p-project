/* Authentication data stays in memory. The session credential is an HttpOnly cookie. */
'use strict';
(() => {
  const $=s=>document.querySelector(s);
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const preview=location.protocol==='file:';
  let auth={user:null,configured:false},listeners=[],loadError='',googlePromise=null;
  const signal=()=>listeners.forEach(fn=>fn());
  function note(message){const e=$('#storage-notice');if(e){e.hidden=false;e.textContent=message;}}
  async function request(path,body,csrf=auth.csrf){
    const aiHeaders=await window.FinAI?.headers(path,body)||{};
    let response,result;
    try {response=await fetch(path,{method:body?'POST':'GET',credentials:'same-origin',headers:body?{...aiHeaders,'Content-Type':'application/json','X-Folio-Token':auth.token||'','X-CSRF-Token':csrf||''}:aiHeaders,body:body?JSON.stringify(body):undefined});
    result=await response.json();}
    catch(error){
      if(path.startsWith('/api/jobs/')||path==='/api/auth/status')window.FinUX?.job(null);
      const message=response?'서버 응답을 읽을 수 없습니다. 새로고침 후 저장 결과를 확인하세요.':error.message;
      throw Error(window.FinUX?.explain(message) || message);
    }
    if(!response.ok){
      if(path==='/api/auth/status')window.FinUX?.job(null);
      const e=Error(window.FinUX?.explain(result.error,response.status)||result.error||'요청을 처리하지 못했습니다.');e.status=response.status;throw e;}return result;
  }
  async function getJob(id,key){
    try {
      const job=await request('/api/jobs/'+encodeURIComponent(id));
      window.FinUX?.job(job);
      if(job.status==='error' && window.FinUX)job.error=window.FinUX.explain(job.error);
      return job;
    }
    catch(error){
      window.FinUX?.job(null);
      if(error.status===404){
        try { if(sessionStorage.getItem(key)===id)sessionStorage.removeItem(key); } catch {}
      }
      throw error;
    }
  }
  function clearResearchState(){
    try{sessionStorage.removeItem('folio-risk-handoff');sessionStorage.removeItem('folio-live-job');localStorage.removeItem('folio-live-job');localStorage.removeItem('folio-v2-draft');}catch{}
  }
  function changedIdentity(){loadError='';clearResearchState();}
  async function refresh(){
    if(preview)return;
    const before=auth.user?.id;const next=await request('/api/auth/status');auth=next;
    if(before!==auth.user?.id)changedIdentity();
  }
  const ready=preview?Promise.resolve():refresh().catch(e=>{loadError=e.message;note('계정 상태를 확인하지 못했습니다. '+e.message);});
  async function logout(){
    await request('/api/auth/logout',{});try{sessionStorage.removeItem('folio-risk-draft-'+auth.user.id);}catch{}changedIdentity();auth={user:null,configured:auth.configured};
    try{localStorage.setItem('folio-account-change',String(Date.now()));}catch{}
    // Reload also removes any personal content from the previous in-memory view.
    location.href='/';
  }
  function googleScript(){
    if(window.google?.accounts?.id)return Promise.resolve();if(googlePromise)return googlePromise;
    googlePromise=new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='https://accounts.google.com/gsi/client';script.async=true;
      const timer=setTimeout(()=>reject(Error('구글 로그인 버튼을 불러오지 못했어요. 네트워크 또는 콘텐츠 차단 설정을 확인하세요.')),15000);
      script.onload=()=>{clearTimeout(timer);window.google?.accounts?.id?resolve():reject(Error('구글 로그인 초기화에 실패했어요.'));};script.onerror=()=>{clearTimeout(timer);reject(Error('구글 로그인 서비스를 불러올 수 없어요.'));};document.head.append(script);
    }).catch(e=>{googlePromise=null;throw e;});return googlePromise;
  }
  async function mountGoogle(){
    const target=$('#google-signin');if(!target)return;
    if(location.hostname==='127.0.0.1'){target.innerHTML='<a class="button secondary" href="http://localhost:'+ (location.port||'8765') +'/login">localhost에서 구글 로그인하기</a>';return;}
    try{
      await refresh();if(auth.user){location.href='/';return;}
      if(!auth.configured){target.textContent=auth.message||'로그인 설정이 필요합니다.';return;}
      await googleScript();if(!document.contains(target))return;
      window.google.accounts.id.initialize({client_id:auth.clientId,nonce:auth.nonce,auto_select:false,callback:async response=>{
        target.textContent='구글 계정을 확인하고 있어요…';
        try{const result=await request('/api/auth/login',{credential:response.credential},auth.nonce);changedIdentity();auth={...auth,...result};
          try{localStorage.setItem('folio-account-change',String(Date.now()));}catch{}
          location.href='/';
        }catch(e){target.textContent=e.message+' 로그인 페이지를 새로고침한 뒤 다시 시도해 주세요.';}
      }});
      target.textContent='';window.google.accounts.id.renderButton(target,{type:'standard',theme:'outline',size:'large',text:'continue_with',shape:'rectangular',width:280,locale:'ko'});
    }catch(e){target.textContent=e.message;}
  }
  function header(){
    const link=$('#account-link');if(link){link.href=auth.user?'/mypage':'/login';link.textContent=auth.user?'마이페이지':'구글 로그인';}
  }
  function loginPage(){
    const target=$('#account-body');
    if(auth.user){mypage();return;}
    target.innerHTML=`<div class="bridge-card"><h1>로그인</h1><p>구글 계정으로 로그인하면 분석 이력이 계정별로 저장되며, 다음 접속에서도 이어서 확인할 수 있습니다.</p><div id="google-signin" class="google-signin">${preview?'파일 미리보기에서는 로그인할 수 없습니다. start.command를 실행하고 http://localhost:8765로 접속해 주세요.':'로그인 설정을 확인하고 있습니다…'}</div><p class="account-small">구글 계정 식별자·이름·이메일과 분석 결과를 서버에 저장합니다. 비밀번호와 구글 토큰은 저장하지 않습니다.</p><div class="bridge-links"><a href="/">홈으로</a></div></div>`;
    if(!preview)mountGoogle();
  }
  function mypage(){
    const target=$('#account-body');if(!auth.user){loginPage();return;}

    target.innerHTML=`<div class="account-heading"><div><h1>${esc(auth.user.name)}님의 분석 기록</h1><p>${esc(auth.user.email)}</p></div><button class="button secondary" id="logout-account">로그아웃</button></div>
    ${loadError?`<p class="result-warning">계정 기록을 불러오지 못했습니다. ${esc(loadError)} <button class="text-link" id="retry-account">다시 불러오기</button></p>`:''}
    <section class="account-card" id="ai-settings"></section><section class="account-card"><h2>저장한 분석</h2><p>로그인 후 실행한 분석 기록만 표시합니다.</p><div id="account-research">불러오는 중…</div><a class="text-link" href="/strategy-hub">내 투자 전략 vs AI 열기</a></section>`;
    $('#logout-account').onclick=async()=>{try{await logout();}catch(e){note('로그아웃하지 못했습니다. '+e.message);}};
    if($('#retry-account'))$('#retry-account').onclick=async()=>{try{await refresh();signal();}catch(e){note(e.message);}};
    window.FinAI?.mount($('#ai-settings'));
    const identity=auth.user.id;
    const KIND_FILTERS=[['all','전체'],['hub','내 투자 전략 vs AI'],['portfolio','포트폴리오 진단'],['stock','종목 분석'],['experiment','AI 투자 실험실']];
    const STATUS_MAP={completed:'완료',paused:'일시정지',partial:'부분 완료',failed:'실패',running:'진행 중'};
    const routeOf=k=>k==='portfolio'?'portfolio-diagnosis':k==='hub'?'strategy-hub':k==='experiment'?'experiment-lab':k==='stock'?'stock-analysis':k==='four'?'strategy-result':k==='rules'?'rule-strategies':'research';
    const titleOf=x=>{
      const c=x.config||{};
      if(c.kind==='portfolio')return 'AI 포트폴리오 진단 · '+(c.holdings?.length||0)+'종목';
      if(c.kind==='hub')return '내 투자 전략 vs AI · '+esc(c.start)+' ~ '+esc(c.end);
      if(c.kind==='experiment')return 'AI 투자 실험실 · '+esc(c.start)+' ~ '+esc(c.end);
      if(c.kind==='stock')return esc(c.symbol)+' 종목 분석';
      return esc(c.start)+' ~ '+esc(c.end)+' 분석';
    };
    request('/api/research/saved').then(r=>{
      if(auth.user?.id!==identity||!$('#account-research'))return;
      let allItems=r.items||[];
      let activeKind='all';
      const box=$('#account-research');
      function draw(){
        const filtered=activeKind==='all'?allItems:allItems.filter(x=>(x.config?.kind||'')===activeKind);
        const tabsHtml=`<div class="account-filter-bar" role="tablist" aria-label="분석 유형 필터">${KIND_FILTERS.map(([k,lbl])=>{
          const cnt=k==='all'?allItems.length:allItems.filter(x=>(x.config?.kind||'')===k).length;
          return `<button type="button" role="tab" class="account-filter-btn ${activeKind===k?'active':''}" aria-selected="${activeKind===k}" data-kind-filter="${k}">${lbl} <small>${cnt}</small></button>`;
        }).join('')}</div>`;
        const listHtml=`<ul class="account-history">${filtered.map(x=>{
          const syms=(x.symbols||[]).slice(0,4);
          const st=x.status&&x.status!=='completed'?`<span class="account-status-badge ${x.status==='failed'?'fail':'warn'}">${esc(STATUS_MAP[x.status]||x.status)}</span>`:'';
          const meta=syms.length?`<small class="account-item-meta">${syms.map(esc).join(', ')}${x.strategyCount?' · '+x.strategyCount+'개 항목':''}</small>`:'';
          return `<li><div class="account-item-main"><a href="/${routeOf(x.config?.kind)}?saved=${encodeURIComponent(x.id)}">${titleOf(x)}</a>${st}${meta}</div><div class="account-item-side"><span>${esc(new Date(x.createdAt).toLocaleString('ko-KR'))}</span><button type="button" class="account-del-btn" data-del-id="${esc(x.id)}" aria-label="기록 삭제">삭제</button></div></li>`;
        }).join('')||'<li>해당 유형의 저장한 분석이 없습니다.</li>'}</ul>`;
        box.innerHTML=tabsHtml+listHtml;
        box.querySelectorAll?.('[data-kind-filter]').forEach(btn=>{
          btn.onclick=()=>{activeKind=btn.dataset.kindFilter;draw();};
        });
        box.querySelectorAll?.('[data-del-id]').forEach(btn=>{
          btn.onclick=async()=>{
            const id=btn.dataset.delId;
            if(typeof window.confirm==='function'&&!window.confirm('이 분석 기록을 삭제할까요? 삭제 후에는 되돌릴 수 없습니다.'))return;
            btn.disabled=true;
            try{
              await request('/api/research/delete',{id});
              allItems=allItems.filter(item=>item.id!==id);
              draw();
              note('저장된 분석 기록을 삭제했습니다.');
            }catch(err){
              btn.disabled=false;
              note('삭제하지 못했습니다. '+err.message);
            }
          };
        });
      }
      draw();
    }).catch(e=>{if($('#account-research'))$('#account-research').textContent=e.message;});
  }
  window.addEventListener('storage',e=>{if(e.key==='folio-account-change'){changedIdentity();auth={user:null};location.reload();}});
  // Session expiry or a change in another tab must not leave the previous account visible.
  window.addEventListener('pageshow',e=>{if(e.persisted&&!preview)location.reload();});
  window.FolioAccount={ready,user:()=>auth.user,onChange:fn=>listeners.push(fn),header,renderPage:path=>path==='/login'?loginPage():mypage(),request,getJob,refresh};
})();
