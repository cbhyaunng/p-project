"""Owner-scoped four-way comparison; real prices, frozen training selection."""
import calendar,json,hashlib
from datetime import date,datetime,timedelta,timezone
import accounts,data_service as data,openai_ai,recommendations
import investment_agents,backtest_review,auto_assets
from engine import InputError,number,timestamp
from backtest_engine import simulate

LABELS=['단일 · 일시금','단일 · 적립식','분산 · 일시금','분산 · 적립식']
def months(start,end):
    result=[];i=0
    while True:
        m=start.year*12+start.month-1+i
        d=date(m//12,m%12+1,min(start.day,calendar.monthrange(m//12,m%12+1)[1]))
        if d>end:break
        result.append(d);i+=1
    return result

def validate(raw):
    try:start=date.fromisoformat(raw['start']);end=date.fromisoformat(raw['end'])
    except (KeyError,ValueError,TypeError):raise InputError('과거 비교 시작일·종료일을 확인하세요.')
    if not 90<=(end-start).days<=1096 or end>=datetime.now(timezone.utc).date():raise InputError('완료된 과거 날짜로 90일~3년 구간을 선택하세요.')
    symbols=raw.get('symbols',[])
    automatic=isinstance(symbols,list) and not symbols and raw.get('kind')!='rules'
    if not isinstance(symbols,list) or not (automatic or 2<=len(symbols)<=5) or any(not isinstance(s,str) for s in symbols):raise InputError('후보 자산을 2~5개 입력하세요.')
    symbols=[data.normalize(s) for s in symbols]
    if len(set(symbols))!=len(symbols):raise InputError('중복 종목을 제거하세요.')
    if raw.get('purpose') not in ('growth','balance','preserve'):raise InputError('투자 목적을 선택하세요.')
    if raw.get('execution') not in ('ai','rules','meeting'):raise InputError('AI 또는 규칙 기반 실행을 선택하세요.')
    backtest_review.validate_option(raw)
    investment_agents.validate_evidence(raw,symbols,start)
    return dict(start=start,end=end,symbols=symbols,capital=number(raw.get('capital'),'초기 투자금',10000,1e10),monthly=number(raw.get('monthly',0),'월 추가 납입액',0,1e8),purpose=raw['purpose'],execution=('ai' if automatic and raw['execution']=='rules' else raw['execution']),automatic=automatic)

def compare(weights,series,fx,start,end,capital,monthly,installment):
    dates = months(start,end)
    schedule = [dict(date=str(day), deposit=capital if i==0 else monthly,
                     initialPurchase=capital/len(dates) if installment else capital if i==0 else 0)
                for i,day in enumerate(dates)]
    return simulate({'family':'allocation','weights':weights},series,fx,start,end,capital,
                    fee_kr=.00015,fee_us=.0005,fx_fee=.001,schedule=schedule)


def choose(candidates,profile,execution):
    selected={kind:max([c for c in candidates if c['kind']==kind],key=lambda c:c['score'])['id'] for kind in ('single','diverse')}
    ai={'status':'disabled','message':'규칙 기반 선택입니다. AI 결과가 아닙니다.'}
    if execution=='ai':
        try:
            props={kind:{'type':'string','enum':[c['id'] for c in candidates if c['kind']==kind]} for kind in selected}
            obj=openai_ai.chat(openai_ai.MODEL,{'type':'object','properties':props,'required':list(props),'additionalProperties':False},{'profile':profile,'candidates':candidates},'Choose one single and one diverse portfolio from eligible candidates using training metrics only. Respect risk and purpose. Return only IDs; no invented assets or metrics.')
            if set(obj)!=set(props) or any(obj[k] not in props[k]['enum'] for k in props):raise openai_ai.AIError('AI 후보 검증에 실패했습니다.')
            selected=obj;ai={'status':'success','message':'AI가 과거 선택 구간의 적격 후보에서 단일·분산 구성을 선택했습니다.'}
        except openai_ai.AIError as e:ai={'status':'failed','message':str(e)+' 규칙 기반 후보를 표시합니다. AI 추천이 아닙니다.'}
    return selected,ai

def run(raw,progress=lambda *a:None,owner_id=None):
    r=validate(raw)
    if not owner_id:raise InputError('로그인이 필요합니다.')
    profile={'purpose':r['purpose']}
    raw={k:v for k,v in raw.items() if k not in ('recordId','profile','risk')}
    openai_ai.begin_run()
    discovery=None
    if r['automatic']:
        progress('agents','투자 목적에 맞는 종목을 선정합니다.')
        try:discovery=auto_assets.select(profile,r['purpose'],r['capital'],r['monthly'],r['start'],r['end'])
        except openai_ai.AIError as e:raise InputError('AI 종목 자동 선정 실패: '+str(e)) from e
        r['symbols']=[a['symbol'] for a in discovery['assets']]
    raw={**raw,'symbols':r['symbols'],'execution':r['execution'],'assetSelection':'auto' if r['automatic'] else 'manual'}
    train_end=r['start']-timedelta(days=1);train_start=r['start']-timedelta(days=366);warm=train_start-timedelta(days=30)
    progress('data','실제 가격·환율과 이전 1년 선택 구간을 확인합니다.');series={};checks=[];fx=[]
    for s in r['symbols']:
        item=data.get_series(s,warm,r['end']);checks.append(data.validate_series(item,train_start,r['end']));series[s]=item
    if any(x['currency']=='USD' for x in series.values()):
        item=data.get_series('KRW=X',warm,r['end']);checks.append(data.validate_series(item,train_start,r['end']));fx=item['bars']
    cutoff=timestamp(r['start']);training={s:{**x,'bars':[b for b in x['bars'] if b['ts']<cutoff]} for s,x in series.items()};trainfx=[b for b in fx if b['ts']<cutoff]
    portfolios=[('single',{s:1}) for s in series]+[('diverse',{s:1/len(series) for s in series})]+[('diverse',{s:.6 if s==focus else .4/(len(series)-1) for s in series}) for focus in series]
    candidates=[]
    for i,(kind,w) in enumerate(portfolios):
        m=simulate({'family':'allocation','weights':w},training,trainfx,train_start,train_end,r['capital'],fee_kr=.00015,fee_us=.0005,fx_fee=.001)['metrics']
        candidates.append(dict(id=str(i),kind=kind,weights=w,metrics=m,score=0))
    weights=[.35,.30,.25,.10]
    weights[0]+=.15 if r['purpose']=='growth' else 0;weights[1]+=.15 if r['purpose']=='preserve' else 0
    for kind in ('single','diverse'):
        rows=[c for c in candidates if c['kind']==kind]
        if not rows:raise InputError('선택 구간에서 계산 가능한 '+kind+' 후보가 없습니다. 자산·기간을 변경하세요. 조건은 자동 완화하지 않습니다.')
        vals=lambda c:[c['metrics']['cagr'],c['metrics']['mdd'],-c['metrics']['volatility'],-c['metrics']['tradeCost']-c['metrics']['fxCost']]
        for c in rows:c['score']=sum(w*sum(1 if vals(o)[i]<v else .5 if vals(o)[i]==v else 0 for o in rows)/len(rows) for i,(w,v) in enumerate(zip(weights,vals(c))))/sum(weights)*100
    progress('ai','선택 구간의 목적별 후보를 검토합니다.');selected,ai=choose(candidates,{**profile,'purpose':r['purpose']},r['execution']);results=[]
    meeting=None
    if r['execution']=='meeting':
        sources=investment_agents.validate_evidence(raw,r['symbols'],r['start'])
        market=investment_agents.market_evidence(training,train_start,train_end)
        selected,meeting=investment_agents.meeting(candidates,{**profile,'purpose':r['purpose']},market,sources,selected,progress)
        ai={'status':meeting['status'],'message':meeting['message'],'model':openai_ai.MODEL}
    for idx,(kind,installment) in enumerate([('single',False),('single',True),('diverse',False),('diverse',True)]):
        c=next(c for c in candidates if c['id']==selected[kind]);progress('evaluation',LABELS[idx]+' 계산 중')
        result=compare(c['weights'],series,fx,r['start'],r['end'],r['capital'],r['monthly'],installment)
        result.update(id=str(idx),label=LABELS[idx],weights=c['weights'],selection=c,installment=installment)
        results.append(result)
    result=dict(assetDiscovery=discovery,kind='four',version='1.2',createdAt=datetime.now(timezone.utc).isoformat(),config={**raw,'mode':'live','kind':'four'},training={'start':train_start.isoformat(),'end':train_end.isoformat()},results=results,ai=ai,data=checks,meeting=meeting)
    # If a meeting/provider failed, don't launch more paid calls in this run.
    result['review']=backtest_review.review(result,raw.get('reviewAI',False) and ai['status']!='failed',progress)
    if raw.get('reviewAI') and ai['status']=='failed':
        result['review']['ai'].update(status='skipped',message='앞선 AI 호출 실패로 추가 유료 해설을 실행하지 않았습니다.')
    result['usage']=openai_ai.usage()
    ident=hashlib.sha256(json.dumps([owner_id,result],sort_keys=True).encode()).hexdigest()[:20];result['id']=ident
    with data.LOCK,data.connection() as con:
        recommendations.ensure_research_schema(con);con.execute('INSERT INTO research_runs VALUES(?,?,?,?)',(ident,result['createdAt'],json.dumps(result,ensure_ascii=False,allow_nan=False),owner_id))
    return result
