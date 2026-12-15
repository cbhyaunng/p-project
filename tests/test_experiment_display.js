const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

test('one submit starts the selected combinations and displays collection coverage', async()=>{
 const read=ext=>fs.readFileSync(path.join(__dirname,'../static/experiment.'+ext),'utf8');
 const html=read('html');
 assert.doesNotMatch(html,/evidence-file|evidence-json|collect-evidence|근거 JSON/);
 const nodes={};
 for(const [,id] of html.matchAll(/id="([^"]+)"/g)){
  nodes['#'+id]={addEventListener(){},scrollIntoView(){},reportValidity:()=>true};
 }
 nodes['input[name="compareMode"]:checked']={value:'data'};
 nodes['#single-model'].value='gpt-5.4-mini';
 nodes['#data-mode-length'].value='medium';
 const document={
  querySelector:key=>nodes[key],
  querySelectorAll:key=>key==='[name="dataChoice"]:checked'?[{value:'price'},{value:'all'}]:[]
 };
 const requests=[];
 const api={user:()=>({id:'test'}),ready:Promise.resolve(),header(){},async refresh(){},
  getJob(id){return this.request("/api/jobs/"+id);},
  async request(url,body){
   requests.push([url,body]);
   if(body)return {job:'one'};
   return {status:'error',error:'fixture stop',coverage:[{symbol:'005930.KS',source:'Google News',items:7,count:7,type:'news',missingDates:[]}]};
  }};
 function FormData(){return Object.entries({symbols:'005930.KS',capital:'100000',start:'2025-01-01',end:'2025-03-31',cadence:'monthly',repeats:'1'});}
 await vm.runInNewContext(read('js'),{window:{FolioAccount:api},document,FormData,location:{search:''},URLSearchParams,sessionStorage:{getItem(){},setItem(){},removeItem(){}}});
 const submit=()=>nodes['#experiment-form'].onsubmit({preventDefault(){}});
 await Promise.all([submit(),submit()]);
 assert.deepEqual(requests.map(r=>r[0]),['/api/experiment/start','/api/jobs/one']);
 assert.equal(requests[0][1].cells.map(c=>c.data).join(','),'price,all');
 assert.equal('documents' in requests[0][1],false);
 assert.match(nodes['#collection-result'].innerHTML,/7건.*Google News/s);
 assert.equal(nodes['#experiment-submit'].disabled,false);
});

test('lab examples preserve the comparison mode and require a separate submit',async()=>{
 const read=ext=>fs.readFileSync(path.join(__dirname,'../static/experiment.'+ext),'utf8');
 const html=read('html'),nodes={},groups={},calls=[];
 assert.match(html,/<button type="button"[^>]*id="experiment-load-preset"/);
 for(const [,id] of html.matchAll(/id="([^"]+)"/g))nodes['#'+id]={addEventListener(){}};
 function inputs(markup){
  for(const [,name,value] of markup.matchAll(/<input type="checkbox" name="([^"]+)" value="([^"]+)"/g)){
   (groups[name]??=[]).push({value});
  }
 }
 inputs(html);
 const fields=Object.fromEntries(['symbols','capital','start','end','cadence','repeats'].map(k=>[k,{value:''}]));
 nodes['#experiment-form'].elements=fields;
 nodes['#candidate-picker'].restoreSymbols=symbols=>fields.symbols.value=symbols.join(',');
 const mode=nodes['input[name="compareMode"]:checked']={value:'data'};
 const document={querySelector:key=>nodes[key],querySelectorAll(key){
  const name=key.match(/name="([^"]+)"/)?.[1];
  return (groups[name]||[]).filter(el=>!key.endsWith(':checked')||el.checked);
 }};
 const window={FolioAccount:{user:()=>({id:1}),header(){},request:url=>calls.push(url)},confirm:()=>false};
 await vm.runInNewContext(read('js'),{document,window,URLSearchParams,location:{search:''},sessionStorage:{getItem(){}}});
 inputs(nodes['#condition-grid'].innerHTML);
 const load=nodes['#experiment-load-preset'].onclick;
 load();
 assert.equal(fields.symbols.value,'005930.KS,AAPL');
 assert.equal(fields.start.value,'2025-01-01');
 assert.equal(fields.end.value,'2025-03-31');
 assert.equal(fields.cadence.value,'monthly');
 assert.equal(fields.repeats.value,'1');
 assert.match(nodes['#experiment-plan'].textContent,/4개 조합.*뉴스.*재무/);
 fields.capital.value='123456';
 load();
 assert.equal(fields.capital.value,'123456');
 window.confirm=()=>true;
 for(const [purpose,count] of [['model',2],['length',3],['advanced',8]]){
  mode.value=purpose;
  load();
  assert.equal(fields.capital.value,'10000000');
  assert.equal(mode.value,purpose);
  assert.ok(nodes['#experiment-plan'].textContent.startsWith(count+'개 조합'));
 }
 assert.deepEqual(calls,[]);
});

test('saved experiment view strips hash citation tags, maps tickers to company names, and humanizes evidence badges',async()=>{
 const read=ext=>fs.readFileSync(path.join(__dirname,'../static/experiment.'+ext),'utf8');
 const html=read('html'),nodes={};
 const mkNode=()=>({innerHTML:'',textContent:'',hidden:false,value:'',style:{},
  addEventListener(){},append(){},prepend(){},setAttribute(){},scrollIntoView(){},
  querySelector:()=>mkNode(),querySelectorAll:()=>[],selectedOptions:[{textContent:'누적수익률'}]});
 for(const [,id] of html.matchAll(/id="([^"]+)"/g))nodes['#'+id]=mkNode();
 nodes['#date-compare']=mkNode();
 nodes['#comparison-detail']=mkNode();
 nodes['#comparison-chart']=mkNode();
 nodes['#er-legend']=mkNode();
 nodes['#er-hint']=mkNode();
 nodes['#er-metric']={...mkNode(),value:'nav'};
 nodes['#erp-0']=mkNode();nodes['#erp-1']=mkNode();nodes['#erp-4']=mkNode();
 nodes['#exp-original']=mkNode();nodes['#er-heat-original']=mkNode();
 nodes['#exp-report-root']=mkNode();
 nodes['input[name="compareMode"]:checked']={value:'model'};
 nodes['#fixed-data'].value='price';
 nodes['#fixed-length'].value='medium';
 const savedPayload={
  id:'exp-test-1',kind:'experiment',status:'completed',compareMode:'model',
  config:{symbols:['005930.KS','AAPL'],capital:10000000,start:'2025-01-01',end:'2025-03-31',cadence:'monthly',repeats:1,cells:[]},
  data:[{symbol:'005930.KS',name:'삼성전자'},{symbol:'AAPL',name:'Apple Inc. - Common Stock'}],
  baselines:[],
  summary:[{model:'gpt-5.4-mini',data:'all',length:'medium',completed:1,total:1,stats:{return:{mean:.05},mdd:{mean:-.04}}}],
  cells:[{
   id:'c1',model:'gpt-5.4-mini',data:'all',length:'medium',repeat:1,status:'completed',
   decisions:[{
    date:'2025-01-01',evidenceTokens:5000,tokenBudget:6000,evidenceHash:'abcdef1234567890',seconds:2.1,
    usage:{inputTokens:5100,outputTokens:220},
    evidence:{evidence:[
     {id:'price:AAPL',type:'price',symbol:'AAPL'},
     {id:'0f33d1665c5a4734:0',type:'fundamentals',symbol:'005930.KS',text:'{"source":"DART","report":"분기보고서"}'},
     {id:'5a4b67727d50bf1f:0',type:'news',symbol:'AAPL',url:'https://example.com/n1',publishedAt:'2024-12-20T00:00:00Z'}
    ]},
    answer:{
     allocation:{'005930.KS':30,AAPL:50,__CASH__:20},
     evidenceIds:['price:AAPL','0f33d1665c5a4734:0','5a4b67727d50bf1f:0'],
     rationale:'005930.KS은 실적 개선이 확인됩니다 [0f33d1665c5a4734:0]. AAPL은 모멘텀이 양호합니다 [price:AAPL].'
    }
   }],
   result:{metrics:{return:.05,mdd:-.04,sharpe:1.2,cost:1000},points:[{date:'2025-01-01',nav:1,drawdown:0,value:10000000}],
    trades:[{signalAt:'2025-01-01T00:00:00Z',date:'2025-01-02T00:00:00Z',symbol:'005930.KS',side:'매수',amountKRW:3000000}],
    signals:[{date:'2025-01-01',action:'REBALANCE',reason:'005930.KS 비중 조정 [price:AAPL]'}]}
  }],
  modelComparison:[{
   data:'all',length:'medium',
   summary:{comparedDates:1,disagreementDates:1,avgMaxWeightGap:15,allIdenticalInput:true},
   dates:[{
    date:'2025-01-01',maxWeightGap:15,cashGap:10,identicalEvidenceHash:true,directionDisagreement:['005930.KS'],
    models:{
     'gpt-5.4-mini':{
      allocation:{'005930.KS':30,AAPL:50,__CASH__:20},
      evidenceIds:['price:AAPL','0f33d1665c5a4734:0','5a4b67727d50bf1f:0'],
      rationale:'005930.KS은 실적 개선이 확인됩니다 [0f33d1665c5a4734:0]. AAPL은 모멘텀이 양호합니다 [price:AAPL].'
     }
    }
   }]
  }]
 };
 const document={querySelector:k=>nodes[k]??(nodes[k]=mkNode()),querySelectorAll:()=>[]};
 const ExperimentResults={eligible:()=>true,mount(){}};
 const api={user:()=>({id:'u1'}),ready:Promise.resolve(),header(){},async refresh(){},async request(){return savedPayload;}};
 await vm.runInNewContext(read('js'),{
  window:{FolioAccount:api},document,ExperimentResults,location:{search:'?saved=exp-test-1'},
  URLSearchParams,sessionStorage:{getItem(){},setItem(){},removeItem(){}},history:{replaceState(){}}
 });
 const cmpHtml=nodes['#date-compare'].innerHTML;
 const detHtml=nodes['#comparison-detail'].innerHTML;
 assert.doesNotMatch(cmpHtml,/0f33d1665c5a4734:0|\[price:AAPL\]|005930\.KS/);
 assert.match(cmpHtml,/삼성전자는 실적 개선이 확인됩니다/);
 assert.match(cmpHtml,/Apple Inc\. 주가/);
 assert.match(cmpHtml,/삼성전자 재무·공시/);
 assert.match(cmpHtml,/exp-bullet-list/);
 assert.match(cmpHtml,/방향 차이만 \(1\)/);
 assert.doesNotMatch(detHtml,/0f33d1665c5a4734:0|\[price:AAPL\]/);
 assert.match(detHtml,/삼성전자 30%/);
 assert.match(detHtml,/exp-side-badge buy/);
});

test('failed saved experiment retries only with confirmation and the matching checkpoint',async()=>{
 const nodes={},requests=[];
 const node=()=>({addEventListener(){},scrollIntoView(){},style:{},setAttribute(){},
  querySelectorAll:()=>[],querySelector:node,append(){},prepend(){},selectedOptions:[{textContent:''}]});
 const document={querySelector:key=>nodes[key]??(nodes[key]=node()),querySelectorAll:()=>[]};
 const saved={id:'exp-retry',kind:'experiment',status:'paused',compareMode:'data',
  config:{symbols:['AAPL'],start:'2025-01-01',end:'2025-12-31',capital:10000000,repeats:1,dates:Array(12).fill('day')},
  summary:[],baselines:[],data:[],cells:[{id:'all-cell',status:'failed',data:'all',length:'medium',model:'gpt-5.4-mini',repeat:1,
  decisions:[{date:'2025-01-01',status:'completed'},{date:'2025-02-01',status:'failed',error:'invalid'}]}]};
 const api={user:()=>({id:'u'}),ready:Promise.resolve(),header(){},async refresh(){},async request(url,body){
  if(url==='/api/health')return {experimentRetry:true};
  if(body){requests.push(body);throw Error('stop');}
  return saved;
 }};
 const window={FolioAccount:api,confirm:()=>false};
 await vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../static/experiment.js'),'utf8'),{
  window,document,ExperimentResults:{eligible:()=>true,mount(){}},location:{search:'?saved=exp-retry'},
  URLSearchParams,sessionStorage:{getItem(){}},history:{replaceState(){}}
 });
 const button=nodes['#retry-failed'];
 assert.equal(button.hidden,false);
 assert.match(button.textContent,/2025-02-01/);
 await button.onclick();
 assert.equal(requests.length,0);
 window.confirm=msg=>{assert.match(msg,/11회/);return true;};
 await button.onclick();
 assert.equal(requests.length,1);
 assert.equal(requests[0].resumeId,saved.id);
 assert.deepEqual({...requests[0].retryFailed},{cellId:'all-cell',date:'2025-02-01',attempt:0});
});

test('three export buttons create files for a saved result without another request',async()=>{
 const nodes={},requests=[],downloads=[],blobs=[];
 const node=()=>({addEventListener(){},scrollIntoView(){},style:{},setAttribute(){},
  querySelectorAll:()=>[],querySelector:node,append(){},prepend(){},selectedOptions:[{textContent:''}]});
 const document={querySelector:key=>nodes[key]??(nodes[key]=node()),querySelectorAll:()=>[],
  createElement:()=>({click(){downloads.push(this.download);}})};
 const saved={id:'exp-download',_owner:'private',kind:'experiment',status:'completed',compareMode:'data',
  config:{symbols:['AAPL'],start:'2025-01-01',end:'2025-12-31',capital:10000000,repeats:1},
  summary:[],baselines:[],data:[],cells:[]};
 const api={user:()=>({id:'u'}),ready:Promise.resolve(),header(){},async refresh(){},async request(url){requests.push(url);return saved;}};
 const context={window:{FolioAccount:api},document,ExperimentResults:{...require('../static/experiment-results.js'),mount(){}},
  location:{search:'?saved=exp-download'},URLSearchParams,sessionStorage:{getItem(){}},history:{replaceState(){}},
  URL:{createObjectURL(b){blobs.push(b);return 'blob:test';},revokeObjectURL(){}},Blob,setTimeout:fn=>fn()};
 await vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../static/experiment.js'),'utf8'),context);
 assert.equal(nodes['#experiment-exports'].hidden,false);
 for(const name of ['trades','ledger','run'])nodes['#export-'+name].onclick();
 assert.deepEqual(downloads,['finvestige-trades-exp-download.csv','finvestige-ledger-exp-download.csv','finvestige-exp-download.json']);
 assert.match(await blobs[0].text(),/체결시각/);
 assert.match(await blobs[1].text(),/총평가액/);
 const json=JSON.parse(await blobs[2].text());
 assert.equal(json.id,saved.id);
 assert.ok(!('_owner' in json));
 assert.equal(requests.length,1);
});
