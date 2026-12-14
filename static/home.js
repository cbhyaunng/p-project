 'use strict';
(()=>{
const A=window.FolioAccount,$=s=>document.querySelector(s);
function render(){
 const path=location.protocol==='file:'?(location.hash.slice(1)||'/'):location.pathname;
 document.querySelectorAll('.page').forEach(e=>e.hidden=true);A.header();
 if(['/login','/mypage'].includes(path)){$('#account-page').hidden=false;A.renderPage(path);}
 else if(path==='/ai-strategy'){$('#ai-page').hidden=false;$('#bridge-body').innerHTML='<div class="bridge-card"><h1>내 투자 전략 vs AI</h1><p>내 매매 규칙을 기존 전략 및 AI 한 모델과 비교할 수 있습니다.</p><a class="button primary" href="/strategy-hub">내 투자 전략 vs AI 열기</a><div class="bridge-links"><a href="/strategy-compare">기존 4방식 화면</a> · <a href="/rule-strategies">기존 룰베이스</a> · <a href="/backtest">기존 자유 A/B</a></div></div>';}
 else $('#home-page').hidden=false;
}
A.ready.then(render);A.onChange(render);window.addEventListener('popstate',render);window.addEventListener('hashchange',render);
})();
