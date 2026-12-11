'use strict';
(()=>{
 const root=document.querySelector('#candidate-picker');if(!root)return;
 const dialog=document.querySelector('#candidate-dialog');
 const query=dialog.querySelector('#candidate-query'),results=dialog.querySelector('#candidate-results'),notice=dialog.querySelector('#candidate-notice'),selected=root.querySelector('#candidate-selected');
 const max=Number(root.dataset.max||5);
 let chosen=JSON.parse(root.dataset.defaultAssets||'[]').slice(0,max),items=[],sequence=0,timer,market='';
 function render(){
  root.querySelector('[name="symbols"]').value=chosen.map(a=>a.symbol).join(',');
  root.querySelector('#candidate-count').textContent=`${chosen.length} / ${max}`;
  document.querySelector('#candidate-dialog-count').textContent=`${chosen.length} / ${max} 선택`;
  selected.replaceChildren();results.replaceChildren();
  chosen.forEach(a=>{const b=document.createElement('button');b.type='button';b.className='button secondary small';b.textContent=`${a.name} (${a.symbol}) ×`;b.setAttribute('aria-label',`${a.name} 제거`);b.onclick=()=>{chosen=chosen.filter(x=>x.symbol!==a.symbol);render();};selected.append(b);});
  items.forEach(a=>{const b=document.createElement('button');b.type='button';b.className='candidate-row';const exists=chosen.some(x=>x.symbol===a.symbol);const badge=document.createElement('span'),info=document.createElement('span'),name=document.createElement('strong'),detail=document.createElement('small'),add=document.createElement('span');badge.className='candidate-badge';badge.textContent=(a.type||'').includes('ETF')?'ETF':a.market;info.className='candidate-info';name.textContent=a.name;detail.textContent=`${a.symbol} · ${a.market==='KR'?'한국':'미국'} · ${a.type||'유형 확인 전'}`;add.className='candidate-plus';add.textContent=exists?'✓':'＋';info.append(name,detail);b.append(badge,info,add);b.setAttribute('aria-label',`${a.name} ${exists?'선택됨':'추가'}`);b.disabled=exists||chosen.length>=max;b.onclick=()=>{if(chosen.length<max&&!chosen.some(x=>x.symbol===a.symbol)){chosen.push(a);render();}};results.append(b);});
 }
 async function search(seq){
  notice.textContent='종목을 검색하고 있습니다.';items=[];render();
  try{const response=await fetch('/api/search?'+new URLSearchParams({q:query.value.trim(),market,mode:'live'}));if(!response.ok)throw Error('종목 검색에 실패했습니다. 잠시 후 다시 검색해 주세요.');const data=await response.json();if(seq!==sequence)return;items=data.items||[];document.querySelector('#candidate-coverage').textContent=data.notice||'수집된 종목 목록을 검색합니다.';notice.textContent=items.length?`검색 결과 ${items.length}개 · 최대 ${max}개 선택`:'검색 결과가 없습니다. 다른 종목명이나 티커로 검색해 주세요.';render();}
  catch(e){if(seq===sequence)notice.textContent=e.message;}
 }
 query.addEventListener('input',()=>{clearTimeout(timer);const seq=++sequence;items=[];render();timer=setTimeout(()=>search(seq),250);});
 query.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);search(++sequence);}});
 document.querySelector('#candidate-open').onclick=()=>{dialog.showModal();query.focus();search(++sequence);};
 document.querySelector('#candidate-close').onclick=document.querySelector('#candidate-done').onclick=()=>dialog.close();
 dialog.querySelectorAll('[data-candidate-market]').forEach(b=>b.onclick=()=>{market=b.dataset.candidateMarket;dialog.querySelectorAll('[data-candidate-market]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));clearTimeout(timer);search(++sequence);});
 render();
})();
