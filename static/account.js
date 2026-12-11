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
    const response=await fetch(path,{method:body?'POST':'GET',credentials:'same-origin',headers:body?{'Content-Type':'application/json','X-Folio-Token':auth.token||'','X-CSRF-Token':csrf||''}:{},body:body?JSON.stringify(body):undefined});
    const result=await response.json();if(!response.ok){const e=Error(result.error||'요청을 처리하지 못했어요.');e.status=response.status;throw e;}return result;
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
  const ready=preview?Promise.resolve():refresh().catch(e=>{loadError=e.message;note('계정 상태를 확인하지 못했어요. '+e.message);});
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
    if(location.hostname==='127.0.0.1'){target.innerHTML='<a class="button secondary" href="http://localhost:'+ (location.port||'8765') +'/login">localhost에서 구글 로그인하기 →</a>';return;}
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
    target.innerHTML=`<div class="bridge-card"><span class="eyebrow">YOUR PERSONAL INVESTMENT LAB</span><h1>나의 투자 기록을<br>한곳에 모아보세요.</h1><p>구글 계정으로 로그인하면 분석 이력이<br>계정별로 저장돼요. 다음 접속에도 이어갈 수 있어요.</p><div id="google-signin" class="google-signin">${preview?'파일 미리보기에서는 로그인할 수 없어요. start.command를 실행하고 http://localhost:8765로 접속해 주세요.':'로그인 설정을 확인하고 있어요…'}</div><p class="account-small">구글 계정 식별자·이름·이메일과 분석 결과를 이 서버에 저장합니다. 비밀번호와 구글 토큰은 저장하지 않습니다. 브라우저의 기존 기록은 자동으로 가져오지 않습니다.</p><div class="bridge-links"><a href="/">홈으로</a></div></div>`;
    if(!preview)mountGoogle();
  }
  function mypage(){
    const target=$('#account-body');if(!auth.user){loginPage();return;}

    target.innerHTML=`<div class="account-heading"><div><span class="eyebrow">MY FINVESTIGE</span><h1>${esc(auth.user.name)}님의 투자 기록</h1><p>${esc(auth.user.email)}</p></div><button class="button secondary" id="logout-account">로그아웃</button></div>
    ${loadError?`<p class="result-warning">계정 기록을 불러오지 못했어요. ${esc(loadError)} <button class="text-link" id="retry-account">다시 불러오기</button></p>`:''}
    <section class="account-card"><h2>저장한 전략 분석</h2><p>로그인 후 실행한 전략 분석만 표시합니다. 로그인 도입 전의 소유자 없는 기록은 자동으로 연결하지 않습니다.</p><div id="account-research">불러오는 중…</div><a class="text-link" href="/research">전략 연구실 열기 →</a></section>`;
    $('#logout-account').onclick=async()=>{try{await logout();}catch(e){note('로그아웃하지 못했어요. '+e.message);}};
    if($('#retry-account'))$('#retry-account').onclick=async()=>{try{await refresh();signal();}catch(e){note(e.message);}};
    const identity=auth.user.id;
    request('/api/research/saved').then(r=>{if(auth.user?.id!==identity||!$('#account-research'))return;$('#account-research').innerHTML=`<ul class="account-history">${r.items.map(x=>`<li><a href="/${x.config.kind==='experiment'?'experiment-lab':x.config.kind==='stock'?'stock-analysis':x.config.kind==='four'?'strategy-result':x.config.kind==='rules'?'rule-strategies':'research'}?saved=${encodeURIComponent(x.id)}">${x.config.kind==='experiment'?'AI 성능 실험 · '+esc(x.config.start)+' ~ '+esc(x.config.end):x.config.kind==='stock'?esc(x.config.symbol)+' 종목 분석':esc(x.config.start)+' ~ '+esc(x.config.end)+' 분석'}</a><span>${esc(new Date(x.createdAt).toLocaleString('ko-KR'))}</span></li>`).join('')||'<li>로그인 후 저장한 분석이 없습니다.</li>'}</ul>`;}).catch(e=>{if($('#account-research'))$('#account-research').textContent=e.message;});
  }
  window.addEventListener('storage',e=>{if(e.key==='folio-account-change'){changedIdentity();auth={user:null};location.reload();}});
  // Session expiry or a change in another tab must not leave the previous account visible.
  window.addEventListener('pageshow',e=>{if(e.persisted&&!preview)location.reload();});
  window.FolioAccount={ready,user:()=>auth.user,onChange:fn=>listeners.push(fn),header,renderPage:path=>path==='/login'?loginPage():mypage(),request,refresh};
})();
