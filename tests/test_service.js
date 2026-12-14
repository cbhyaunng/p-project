const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.resolve(__dirname,'../static');

function setup() {
  const created=[];
  function element() {
    const children = new Map();
    return {style:{},setAttribute(){},removeAttribute(k){delete this[k]},append(){},prepend(){},
      addEventListener(){},before(node){node.isConnected=true},remove(){this.isConnected=false},
      querySelector(k){if(!children.has(k)) children.set(k,element());return children.get(k);}};
  }
  const document={...element(),body:element(),querySelectorAll:()=>[],
    createElement(){const node=element();created.push(node);return node;},createElementNS:element};
  class DOMPoint {constructor(x,y){this.x=x;this.y=y}matrixTransform(){return this}}
  const window=element();
  vm.runInNewContext(fs.readFileSync(path.join(root,'service.js'),'utf8'),{window,document,DOMPoint,innerWidth:1024,innerHeight:768,setInterval:()=>1,clearInterval(){}});
  return {ux:window.FinUX,track:created[2],tooltip:created[3],element};
}
test('all pages load common assets once',()=>{
  for(const file of fs.readdirSync(root).filter(x=>x.endsWith('.html'))){
    const source=fs.readFileSync(path.join(root,file),'utf8');
    for(const asset of ['/service.css','/service.js'])assert.equal(source.split(asset).length,2,file);
  }
});
test('progress fills determinately across stages without indeterminate bar, clears on failure and completion',()=>{
  const {ux,track}=setup();
  const bar=track.querySelector('progress');
  const fill=track.querySelector('.fin-bar-fill');
  ux.job({status:'running',stage:'weekly',message:'주간 판단 4/13 · 2025-01-22'});
  assert.equal(bar.max,100);assert.equal(bar.value,23);assert.equal(fill.style.width,'23%');
  ux.job({status:'running',stage:'report'});
  assert.equal(bar.max,100);assert.equal(bar.value,90);assert.equal(fill.style.width,'90%');
  ux.job({status:'running',stage:'agents',progress:75});
  assert.equal(bar.value,90); // monotonic non-decreasing within same run
  ux.job({status:'error'});assert.equal(track.isConnected,false);
  ux.job({status:'running',stage:'data',progress:15});assert.equal(bar.value,15);
  ux.job({status:'done'});assert.equal(track.isConnected,false);
});
test('four main tools omit report print actions',()=>{
  for(const name of ['strategy_hub.html','strategy_hub.js','strategy_charts.js','portfolio.html','portfolio.js','stock.html','stock.js','experiment.html','experiment.js']){
    const src=fs.readFileSync(path.join(root,name),'utf8');
    assert.doesNotMatch(src,/window\.print|pf-print|stock-print|보고서 인쇄|인쇄 \/ PDF/,name);
  }
});
test('message actions preserve provider errors and distinguish job expiry',()=>{
  const {ux}=setup();
  assert.match(ux.explain('유효하지 않은 가격이 있습니다.'),/상장일/);
  assert.match(ux.explain('Failed to fetch'),/네트워크/);
  assert.match(ux.explain('작업을 찾을 수 없습니다.',404),/마이페이지/);
  assert.equal(ux.explain('API 키 인증 오류',401),'API 키 인증 오류');
});
test('keyboard chart tooltip distinguishes final valuation and price dates',()=>{
  const {ux,tooltip,element}=setup();
  const svg={...element(),viewBox:{baseVal:{height:250}},getScreenCTM(){}};
  ux.chart(svg,[{label:'A',points:[{nav:1,date:'2025-01-01'},{nav:1.12,date:'2025-02-01'}]}],'nav',null,'2025-01-31');
  svg.onkeydown({key:'End',preventDefault(){}});
  assert.match(tooltip.textContent,/2025-01-31 종료 평가/);assert.match(tooltip.textContent,/12.00%/);
  svg.onkeydown({key:'Escape'});assert.equal(tooltip.hidden,true);
});
test('korean money formatter and collapsible form bar work cleanly',()=>{
  const {ux,element}=setup();
  assert.equal(ux.formatKRW(10000000),'1,000만원');
  assert.equal(ux.formatKRW(125000000),'1억 2,500만원');
  assert.equal(ux.formatKRW(0),'');
  const form={...element(),hidden:false};
  ux.collapseForm(form,'2025-01-01 ~ 2025-12-31');
  assert.equal(form.hidden,true);
  ux.expandForm(form);
  assert.equal(form.hidden,false);
});
test('recent saved runs switcher waits for delayed FolioAccount and refreshes without duplicates',async()=>{
  function makeNode(tag){
    const n={tag,className:'',children:[],attrs:{},style:{},
      setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},
      append(...xs){for(const x of xs){x.parent=this;this.children.push(x);}},
      prepend(...xs){for(const x of xs){x.parent=this;this.children.unshift(x);}},
      remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);},
      addEventListener(){},
      querySelector(sel){
        if(sel==='.fin-recent-wrap'){
          for(const c of this.children){
            if(c.className.split(/\s+/).includes('fin-recent-wrap'))return c;
            const hit=c.querySelector?.(sel);
            if(hit)return hit;
          }
          return null;
        }
        return makeNode('div');
      }};
    return n;
  }
  const heading=makeNode('div');heading.className='page-heading';
  const document={
    readyState:'interactive',
    body:makeNode('body'),
    addEventListener(){},
    querySelector(sel){
      if(sel==='main .page-heading')return heading;
      if(sel==='main .page-heading .fin-recent-wrap')return heading.querySelector('.fin-recent-wrap');
      return null;
    },
    querySelectorAll(){return [];},
    createElement(tag){return makeNode(tag);},
    createElementNS(ns,tag){return makeNode(tag);},
  };
  const timers=[];
  const window={addEventListener(){}};
  const location={protocol:'http:',pathname:'/strategy-hub/',search:'?saved=r2',href:''};
  vm.runInNewContext(fs.readFileSync(path.join(root,'service.js'),'utf8'),{
    window,document,location,URLSearchParams,innerWidth:1024,innerHeight:768,
    setTimeout(fn){timers.push(fn);return timers.length;},
    setInterval:()=>1,clearInterval(){},
  });
  // Before account.js loads, service.js should schedule a retry rather than silently aborting.
  assert.equal(timers.length,1);
  assert.equal(heading.children.length,0);
  // Now simulate account.js finishing slightly later.
  let savedItems=[
    {id:'r1',createdAt:'2026-12-10T00:00:00Z',kind:'hub',config:{kind:'hub',start:'2025-01-01',end:'2025-12-31'},symbols:['005930.KS']},
    {id:'r2',createdAt:'2026-12-12T00:00:00Z',kind:'hub',config:{kind:'hub',start:'2025-02-01',end:'2025-12-31'},symbols:['AAPL']},
    {id:'p1',createdAt:'2026-12-12T00:00:00Z',kind:'portfolio',config:{kind:'portfolio'},symbols:['NVDA']},
  ];
  const listeners=[];
  window.FolioAccount={
    ready:Promise.resolve(),
    user:()=>({id:'u1'}),
    onChange(fn){listeners.push(fn);},
    async request(url){assert.equal(url,'/api/research/saved');return {items:savedItems};},
  };
  await timers.shift()();
  assert.equal(heading.children.length,1);
  const sel1=heading.children[0].children[0];
  assert.equal(sel1.className,'fin-recent-select');
  assert.equal(sel1.children.length,3); // default option + 2 hub items (portfolio filtered out)
  assert.equal(sel1.children[2].selected,true);
  // Refresh after a new run completes must replace the wrapper rather than duplicating it.
  savedItems=[{id:'r3',createdAt:'2026-12-13T00:00:00Z',kind:'hub',config:{kind:'hub',start:'2025-03-01',end:'2025-12-31'},symbols:['MSFT']},...savedItems];
  await window.FinUX.refreshRecentRuns();
  assert.equal(heading.children.length,1);
  assert.equal(heading.children[0].children[0].children.length,4);
});
