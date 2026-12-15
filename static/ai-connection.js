'use strict';
(() => {
  if (location.protocol === 'file:') return;
  const settings = location.pathname === '/mypage';
  const jobs = ['/api/recommend','/api/experiment/start','/api/hub/weekly','/api/hub/interpret','/api/hub/prepare-ai'];
  const endpoints = [...jobs,'/api/ai/status','/api/ai/check','/api/portfolio/status','/api/experiment/check-models',
    '/api/experiment/estimate','/api/hub/estimate','/api/hub/check'];
  const usage = '<a class="text-link" href="https://chatgpt.com/settings/usage" target="_blank" rel="noopener">ChatGPT 사용량 관리 ↗</a>';
  let config, mode, loading;
  async function read(){
    const response=await fetch('/api/ai/connections',{cache:'no-store'});
    if(response.status===401)return null;
    if(!response.ok)throw Error('AI 연결 설정을 읽지 못했습니다. 새로고침하세요.');
    return response.json();
  }
  function init(){
    return loading ||= read().then(data=>{
      config=data;
      mode=data?.mode;
      return data;
    });
  }
  const post=(action,body={})=>window.FolioAccount.request('/api/account/ai/'+action,body);
  async function headers(path,body){
    if(!endpoints.includes(path))return {};
    await init();
    if(!config)return {};
    const choice=mode;
    const h={'X-AI-Mode':choice};
    const offline=path==='/api/recommend' && body?.kind==='portfolio' && body.runAI===false && !body.retryId;
    const rulesOnly=path==='/api/hub/weekly' && body?.preview===true && !body.resumeId;
    if(jobs.includes(path)&&!offline&&!rulesOnly){
      if(choice==='plus'){
        if(!config.linked)throw Error('마이페이지에서 ChatGPT를 연결하거나 OpenAI API를 선택하세요.');
        if(!confirm('이번 분석에 ChatGPT 구독 사용량 또는 크레딧을 사용합니다. 화면을 닫아도 분석이 끝날 때까지 요청을 계속할까요?'))throw Error('실행을 취소했습니다.');
        h['X-Plan-Consent']='yes';
      }else if(config.mode==='plus'){
        if(!confirm('이번 실행에는 별도 요금이 부과되는 OpenAI API를 사용합니다. 계속할까요?'))throw Error('실행을 취소했습니다.');
        h['X-API-Consent']='yes';
      }
    }
    return h;
  }
  function picker(root){
    root.classList.add('ai-connect');
    root.innerHTML='<label>AI 연결 <select aria-label="이번 페이지 AI 연결"><option value="api">OpenAI API · 별도 과금</option><option value="plus">ChatGPT Plus · 구독 사용량</option></select></label><a class="text-link" href="/mypage#ai-settings">연결 설정</a><span></span>';
    const select=root.querySelector('select');
    select.value=mode;
    function update(){
      root.querySelector('span').innerHTML=mode==='plus'?(config.linked?usage+' · 비용 표시는 API 기준 추정치입니다.':'마이페이지에서 ChatGPT를 연결하세요.'):(config.api?'이 페이지의 새 요청에 적용됩니다.':'서버에 API 키를 설정하세요.');
      const banner=document.querySelector('#ta-status-banner');
      if(banner && !banner.querySelector('button'))banner.hidden=true;
    }
    select.onchange=()=>{mode=select.value;update();};
    update();
  }
  async function mount(root){
    root.textContent='AI 연결 설정을 확인하고 있습니다…';
    try{
      let message='';
      const hash=location.hash;
      if(hash.startsWith('#ai-finish=') || hash==='#ai-denied'){
        history.replaceState(null,'','/mypage#ai-settings');
        if(hash==='#ai-denied')message='연결이 취소되었거나 승인되지 않았습니다.';
        else try{
          const r=await post('finish',{ticket:hash.slice(11)});
          if(r.first)alert('ChatGPT 구독을 연결했습니다. 지원되는 AI 요청은 구독 사용량 또는 크레딧을 사용하며 ChatGPT 설정에서 관리할 수 있습니다.');
          message='ChatGPT를 기본 연결로 설정했습니다.';
        }catch(e){message=e.message;}
      }
      config=await read();
      if(!config)return;
      mode=config.mode;
      root.innerHTML=`<h2>AI 연결 설정</h2><p>계정별 기본 연결을 저장합니다. 분석 화면에서는 이번 페이지에만 적용할 방식을 선택할 수 있습니다.</p>
        <div class="ai-methods">
          <div><h3>OpenAI API</h3><p>${config.api?'서버 키 설정됨':'서버 .env에 OPENAI_API_KEY를 설정하세요.'} · 사용량에 따라 별도 과금</p>
          <button class="button secondary" data-test="api">API 연결 확인</button></div>
          <div><h3>ChatGPT Plus</h3><p id="ai-identity"></p><p>지원되는 모델에 구독 사용량 또는 크레딧을 사용합니다. ${usage}</p>
          <button class="button secondary" data-action="begin">${config.linked?'다시 인증':'ChatGPT로 계속하기'}</button>
          ${config.linked?'<button class="button secondary" data-test="plus">구독 연결 확인</button><button class="text-link" data-action="disconnect">연결 해제</button>':''}</div>
        </div>
        <div class="ai-connect"><label>기본 연결 <select aria-label="기본 AI 연결"><option value="api">OpenAI API</option><option value="plus">ChatGPT Plus</option></select></label>
        <button class="button primary" data-action="save">기본값 저장</button></div>
        <p>사용 한도에 도달해도 유료 API로 자동 전환하지 않습니다. 연결 확인은 모델 목록만 조회합니다.</p>
        <p role="status"></p>`;
      root.querySelector('#ai-identity').textContent=config.linked?'연결됨 · '+config.email:'연결되지 않음';
      const select=root.querySelector('select'), status=root.querySelector('[role=status]');
      select.value=mode;
      status.textContent=message;
      if(location.hash==='#ai-settings')root.scrollIntoView({block:'nearest'});
      root.onclick=async e=>{
        const button=e.target.closest('button');
        if(!button)return;
        const {action,test}=button.dataset;
        const choice=select.value;
        if(action==='disconnect'&&!confirm('ChatGPT 연결을 해제할까요? 진행 중인 분석의 후속 요청도 중단될 수 있습니다.'))return;
        if(action==='save'&&mode==='plus'&&choice==='api'&&!confirm('별도로 과금되는 OpenAI API를 기본값으로 저장할까요?'))return;
        const controls=root.querySelectorAll('button,select');
        controls.forEach(el=>el.disabled=true);
        status.textContent='처리 중…';
        try{
          if(test){
            const r=await post('test',{mode:test});
            status.textContent=r.models.map(m=>m.model+' · '+(m.accessible?'접근 가능':m.message)).join(' / ');
          }else if(action==='begin'){
            location.assign((await post('begin')).url);
          }else if(action==='disconnect'){
            await post(action);
            await mount(root);
          }else if(action==='save'){
            config=await post(action,{mode:choice});
            mode=config.mode;
            status.textContent='기본 연결을 저장했습니다. 새로 여는 분석 화면부터 적용됩니다.';
          }
        }catch(e){status.textContent=e.message;}
        finally{controls.forEach(el=>el.disabled=false);}
      };
    }catch(e){root.textContent=e.message;}
  }
  window.FinAI={headers,mount};
  if(!settings && ['/strategy-hub','/stock-analysis','/experiment-lab','/portfolio-diagnosis','/strategy-compare','/research'].includes(location.pathname)){
    const main=document.querySelector('main');
    const root=document.createElement('div');
    main.prepend(root);
    init().then(data=>{if(data)picker(root);else root.remove();}).catch(e=>root.textContent=e.message);
  }
})();
