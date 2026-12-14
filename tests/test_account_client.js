'use strict';
const {test}=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');const fs=require('node:fs');
const source=fs.readFileSync('static/account.js','utf8');
const record={id:'risk-123',version:'1.0',createdAt:'2026-12-07T00:00:00Z',answers:[3,3,3,3,3,3,3,3,2,2]};
function setup(){
  let user={id:'account-A',name:'Test',email:'test@example.test'},saved=[record],failSave=false;const calls=[],local=new Map(),session=new Map(),events={};const notice={hidden:true,textContent:''};
  const storage=map=>({setItem:(k,v)=>map.set(k,v),getItem:k=>map.get(k)||null,removeItem:k=>map.delete(k)});
  const ctx={window:{addEventListener:(k,f)=>events[k]=f},document:{querySelector:s=>s==='#storage-notice'?notice:null},location:{protocol:'http:',href:'/',reload(){ctx.reloaded=true;}},localStorage:storage(local),sessionStorage:storage(session),setTimeout,clearTimeout,URL,console,fetch:async(path,options={})=>{
    calls.push([path,options]);if(path==='/api/auth/status')return {ok:true,json:async()=>({user,csrf:user?'csrf-'+user.id:null,token:'local-token',configured:true})};
    if(path==='/api/account/risk'){
      if(options.method==='POST'){if(failSave)return {ok:false,status:503,json:async()=>({error:'save failed'})};const r=JSON.parse(options.body).record;saved=[r,...saved.filter(x=>x.id!==r.id)];}
      return {ok:true,json:async()=>({items:saved})};
    }
    if(path==='/api/auth/logout')return {ok:true,json:async()=>({ok:true})};throw Error('unexpected '+path);
  }};
  vm.createContext(ctx);vm.runInContext(source,ctx);
  return {A:ctx.window.FolioAccount,ctx,calls,local,session,notice,setUser:u=>{user=u;},setRecords:r=>{saved=r;},fail:()=>{failSave=true;}};
}
test('bootstrap only loads authentication, never the removed questionnaire',async()=>{const s=setup();await s.A.ready;assert.equal(s.A.user().id,'account-A');assert.equal(s.calls.length,1);assert.equal(s.calls[0][0],'/api/auth/status');assert.equal(s.A.records,undefined);assert.equal(s.A.save,undefined);});
test('request retains session-bound CSRF',async()=>{const s=setup();await s.A.ready;await s.A.request('/api/auth/logout',{});assert.equal(s.calls.at(-1)[1].headers['X-CSRF-Token'],'csrf-account-A');});
test('expired session clears account identity',async()=>{const s=setup();await s.A.ready;s.setUser(null);await s.A.refresh();assert.equal(s.A.user(),null);});
test('guest records are never automatically imported at login bootstrap',async()=>{const s=setup();s.local.set('folio-risk-history-v1',JSON.stringify([record]));await s.A.ready;assert.equal(s.calls.some(([,o])=>o.method==='POST'),false);});

test('mypage route renders account identity, saved analysis links without questionnaire',async()=>{
  const s=setup();await s.A.ready;
  const nodes=new Map(['#account-body','#logout-account','#account-research'].map(k=>[k,{innerHTML:'',textContent:''}]));
  s.ctx.document.querySelector=k=>nodes.get(k)||null;
  const previous=s.ctx.fetch;
  s.ctx.fetch=async(path,options)=>path==='/api/research/saved'?{ok:true,json:async()=>({items:[{id:'analysis-1',createdAt:record.createdAt,config:{start:'2024-01-01',end:'2024-12-31'}}]})}:previous(path,options);
  s.A.renderPage('/mypage');
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(nodes.get('#account-body').innerHTML,/test@example.test/);
  assert.doesNotMatch(nodes.get('#account-body').innerHTML,/risk-result|투자성향|검사/);
  assert.match(nodes.get('#account-research').innerHTML,/research\?saved=analysis-1/);
  assert.match(nodes.get('#account-research').innerHTML,/data-kind-filter="hub"/);
  assert.match(nodes.get('#account-research').innerHTML,/data-del-id="analysis-1"/);
  assert.equal(typeof nodes.get('#logout-account').onclick,'function');
});

test('expired polling handles are cleared without losing newer or retryable jobs',async()=>{
 const s=setup();await s.A.ready;
 const key='finvestige-portfolio-job-account-A';
 s.session.set(key,'current');
 let status=503;
 s.ctx.fetch=async()=>({ok:false,status,json:async()=>({error:'offline'})});
 await assert.rejects(s.A.getJob('current',key));
 assert.equal(s.session.get(key),'current');
 status=404;
 await assert.rejects(s.A.getJob('previous',key));
 assert.equal(s.session.get(key),'current');
 await assert.rejects(s.A.getJob('current',key));
 assert.equal(s.session.has(key),false);
});
