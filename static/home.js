 'use strict';
(()=>{
const A=window.FolioAccount,$=s=>document.querySelector(s);
function render(){
 const path=location.protocol==='file:'?(location.hash.slice(1)||'/'):location.pathname;
 document.querySelectorAll('.page').forEach(e=>e.hidden=true);A.header();
 if(['/login','/mypage'].includes(path)){$('#account-page').hidden=false;A.renderPage(path);}
 else if(path==='/ai-strategy'){$('#ai-page').hidden=false;$('#bridge-body').innerHTML='<div class="bridge-card"><h1>AI 투자전략</h1><p>투자 목적과 조건을 바탕으로 단일·분산, 일시금·적립식의 결과를 비교합니다.</p><a class="button primary" href="/strategy-compare">AI 투자전략 찾기</a><div class="bridge-links"><a href="/backtest">백테스트</a></div></div>';}
 else $('#home-page').hidden=false;
}
A.ready.then(render);A.onChange(render);window.addEventListener('popstate',render);window.addEventListener('hashchange',render);
})();
