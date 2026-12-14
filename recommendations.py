"""Bounded candidate search, chronological holdout evaluation and grounded AI."""
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
import hashlib
import json
import statistics
import calendar
import data_service as data
import openai_ai
import backtest_review
from engine import InputError, number, timestamp
from backtest_engine import simulate

FAMILIES={'allocation':'분산 중심','timing':'매수·매도 시점','band':'밴드 리밸런싱'}
# Return, drawdown, volatility, cost: common comparison baseline.
DEFAULT_WEIGHTS=[.35,.30,.25,.10]


def validate(raw):
    if not isinstance(raw,dict):raise InputError('입력 형식을 확인해 주세요.')
    backtest_review.validate_option(raw)
    allowed=('mode','execution','model','capital','horizon','priority','required','optional','allowAdditional','trainStart','trainEnd','start','end','feeKR','feeUS','feeFX','riskFree','maxDrawdown')
    r={k:raw[k] for k in allowed if k in raw}
    for k in ('trainStart','trainEnd','start','end'):
        try:r[k]=date.fromisoformat(raw[k])
        except (KeyError,ValueError,TypeError):raise InputError('선택·평가 구간의 날짜를 확인해 주세요.')
    if not r['trainStart']<r['trainEnd']<r['start']<r['end']<=date.today():raise InputError('전략 선택 구간은 평가 구간보다 앞서야 합니다. 미래 날짜는 사용할 수 없습니다.')
    if (r['trainEnd']-r['trainStart']).days<90 or (r['end']-r['trainStart']).days>365*20:raise InputError('선택 구간은 최소 90일, 전체 구간은 최대 20년입니다.')
    r['capital']=number(raw.get('capital'),'투자 예산',10000,1e12)
    r['horizon']=number(raw.get('horizon',36),'계획 투자기간',6,60)
    if r['horizon'] not in (6,12,36,60):raise InputError('계획 투자기간을 선택해 주세요.')
    # Calendar-month horizon, inclusive evaluation window.
    m=r['start'].year*12+r['start'].month-1+int(r['horizon'])
    next_date=date(m//12,m%12+1,min(r['start'].day,calendar.monthrange(m//12,m%12+1)[1]))
    if abs((r['end']-(next_date-timedelta(days=1))).days)>3:raise InputError('평가 구간 길이를 계획 투자기간에 맞춰 주세요. 기간을 자동 변경하지 않았습니다.')
    if raw.get('priority','balance') not in ('growth','balance','risk'):raise InputError('비교 우선순위를 선택해 주세요.')
    r['priority']=raw.get('priority','balance')
    r['maxDrawdown']=None if raw.get('maxDrawdown') in (None,'') else number(raw['maxDrawdown'],'과거 낙폭 한도',1,100)/100
    for k,default in [('feeKR',.015),('feeUS',.05),('feeFX',.1),('riskFree',0)]:r[k]=number(raw.get(k,default),k,0,5)/100
    if raw.get('mode','live')!='live':raise InputError('실제 데이터 분석만 지원합니다.')
    r['mode']='live'
    if raw.get('execution','ai') not in ('ai','rules'):raise InputError('실행 방식을 확인해 주세요.')
    r['execution']=raw.get('execution','ai');r['model']=openai_ai.MODEL
    for key,limit in [('required',5),('optional',5)]:
        xs=raw.get(key,[])
        if not isinstance(xs,list) or len(xs)>limit or any(not isinstance(x,str) for x in xs):raise InputError('종목은 필수·추가 후보 각각 최대 5개입니다.')
        r[key]=[data.normalize(x) for x in xs]
        if len(set(r[key]))!=len(r[key]):raise InputError('종목이 중복되었습니다.')
    if not r['required']:raise InputError('포함할 종목을 선택해 주세요.')
    if set(r['required'])&set(r['optional']):raise InputError('필수·추가 후보의 종목이 중복되었습니다.')
    if r['optional'] and raw.get('allowAdditional') is not True:raise InputError('추가 후보 사용을 먼저 허용해 주세요.')
    if len(set(r['required']+r['optional']))<2:raise InputError('분산·밴드 전략 비교에는 최소 2개 자산이 필요합니다. 종목을 추가해 주세요.')
    return r


def candidate_set(r):
    groups=[r['required']]
    for count in range(1,min(5-len(r['required']),len(r['optional']))+1):
        for extra in combinations(r['optional'],count):
            groups.append(r['required']+list(extra))
            if len(groups)>=5:break
        if len(groups)>=5:break
    allocations=[]
    for group in groups:
        if len(group)<2:continue
        allocations.append({s:1/len(group) for s in group})
        for focus in group:
            allocations.append({s:.6 if s==focus else .4/(len(group)-1) for s in group})
    # Stable de-duplication, capped before any evaluation.
    unique={json.dumps(w,sort_keys=True):w for w in allocations}
    allocations=list(unique.values())[:6]
    candidates=[]
    for i,w in enumerate(allocations):
        candidates.append(dict(id=f'A{i+1}',family='allocation',weights=w))
        for window in (60,120,200):candidates.append(dict(id=f'T{i+1}-{window}',family='timing',weights=w,window=window))
        for band in (.03,.05,.10):candidates.append(dict(id=f'B{i+1}-{int(band*100)}',family='band',weights=w,band=band))
    return candidates


def score(candidates,r):
    weights=DEFAULT_WEIGHTS[:]
    if r['priority']=='growth':weights[0]+=.15
    if r['priority']=='risk':weights[1]+=.10;weights[2]+=.05
    weights=[w/sum(weights) for w in weights]
    for family in FAMILIES:
        rows=[c for c in candidates if c['family']==family and c['eligible']]
        values=lambda c:[c['selection']['cagr'],c['selection']['mdd'],-c['selection']['volatility'],-(c['selection']['tradeCost']+c['selection']['fxCost'])]
        for c in rows:
            # Ties get equal midpoint rank; score is not a probability.
            ranks=[sum(1 if values(other)[i]<v else .5 if values(other)[i]==v else 0 for other in rows)/len(rows) for i,v in enumerate(values(c))]
            c['score']=sum(w*p for w,p in zip(weights,ranks))*100
    return dict(zip(['cagr','mdd','volatility','cost'],weights))


def run(raw,progress=lambda stage,message:None,owner_id=None):
    r=validate(raw);openai_ai.begin_run();progress('data','선택 종목의 가격·환율과 준비 구간을 확인하고 있어요.')
    symbols=r['required']+r['optional'];series={};checks=[]
    warm=r['trainStart']-timedelta(days=420)
    for s in symbols:
        item=data.get_series(s,warm,r['end'])
        checks.append(data.validate_series(item,r['trainStart'],r['end']))
        if sum(b['ts']<=timestamp(r['trainStart']) for b in item['bars'])<200:raise InputError(f'{s}: SMA 200거래일 준비 데이터가 부족합니다. 선택 구간을 늦춰 주세요.')
        series[s]=item
    fx=[]
    if any(x['currency']=='USD' for x in series.values()):
        fx_symbol='KRW=X'
        item=data.get_series(fx_symbol,warm,r['end']);checks.append(data.validate_series(item,r['trainStart'],r['end']));fx=item['bars']
    args=dict(capital=r['capital'],fee_kr=r['feeKR'],fee_us=r['feeUS'],fx_fee=r['feeFX'],risk_free=r['riskFree'])
    candidates=candidate_set(r)
    # Physically remove holdout bars before selection to prevent accidental leakage.
    cutoff=timestamp(r['trainEnd']+timedelta(days=1))
    training={s:{**x,'bars':[b for b in x['bars'] if b['ts']<cutoff]} for s,x in series.items()}
    train_fx=[b for b in fx if b['ts']<cutoff]
    for i,c in enumerate(candidates):
        progress('candidates',f'선택 구간 후보 계산 중 · {i+1}/{len(candidates)}')
        result=simulate(c,training,train_fx,r['trainStart'],r['trainEnd'],**args)
        c['selection']=result['metrics'];c['eligible']=r['maxDrawdown'] is None or abs(c['selection']['mdd'])<=r['maxDrawdown']+1e-10
        c['score']=None
    weights=score(candidates,r)
    short=[];missing=[]
    for family in FAMILIES:
        rows=sorted([c for c in candidates if c['family']==family and c['eligible']],key=lambda c:(-c['score'],c['id']))
        if not rows:missing.append(FAMILIES[family])
        short.extend(rows[:3])
    if missing:raise InputError('과거 낙폭 조건을 만족하는 후보가 없습니다: '+', '.join(missing)+'. 조건을 자동 완화하지 않았습니다.')
    ai={'status':'disabled','message':'사용자가 규칙 기반 비교를 선택했습니다. AI 추천이 아닙니다.','model':None,'promptVersion':openai_ai.PROMPT_VERSION,
        'provider':'OpenAI','generationSettings':dict(openai_ai.GENERATION_SETTINGS)}
    selection=[{'family':f,'candidate_id':next(c['id'] for c in short if c['family']==f),'focus': 'return' if r['priority']=='growth' else 'mdd' if r['priority']=='risk' else 'volatility'} for f in FAMILIES]
    if r['execution']=='ai':
        progress('ai','GPT-5.4가 선택 구간의 적격 후보를 검토하고 있어요.')
        try:
            info=openai_ai.model_info(r['model'])
            selection=openai_ai.choose(r['model'],{'priority':r['priority'],'horizon':r['horizon']},short)
            ai.update(status='success',message='GPT-5.4가 후보를 선택했습니다. 수치와 설명 근거는 계산 엔진으로 검증합니다.',model=info)
        except openai_ai.AIError as e:ai.update(status='failed',message=str(e)+' 규칙 기반 상위 후보를 표시합니다. AI 추천이 아닙니다.')
    # Freeze selection before any holdout evaluation occurs.
    frozen=[{**next(c for c in candidates if c['id']==s['candidate_id']),'focus':s['focus']} for s in selection]
    selection_hash=hashlib.sha256(json.dumps(frozen,sort_keys=True).encode()).hexdigest()[:16]
    ai['selections']=selection
    baseline=dict(id='BASE',family='baseline',weights={s:1/len(r['required']) for s in r['required']},selection=None,score=None)
    progress('evaluation','전략을 고정했어요. 별도 평가 구간에서 같은 예산으로 검증합니다.')
    results=[]
    for c in frozen+[baseline]:
        result=simulate(c,series,fx,r['start'],r['end'],**args)
        result.update(c)
        result['label']=FAMILIES.get(c['family'],'동일 비중 기준선')
        result['allocation']=[{'symbol':s,'name':series[s]['name'],'weight':w*100,'currency':series[s]['currency']} for s,w in c['weights'].items()]
        result['riskExceeded']=r['maxDrawdown'] is not None and abs(result['metrics']['mdd'])>r['maxDrawdown']+1e-10
        results.append(result)
    insights=[{'candidate_id':c['id'],'metric':c['focus']} for c in frozen]
    summary_status='rules'
    if ai['status']=='success':
        progress('summary','AI가 비교할 지표를 선택하고 있어요. 표시 수치는 원본 계산에서 가져옵니다.')
        try:insights=openai_ai.summarize(r['model'],results);summary_status='ai'
        except openai_ai.AIError as e:ai['summaryError']=str(e)
    ai['insightEvidence']=insights
    ai['usage']=openai_ai.usage()
    safe_config={k:raw[k] for k in r if k in raw}
    safe_config['model']=openai_ai.MODEL
    safe_config['mode']='live'
    result=dict(version='2.1',createdAt=datetime.now(timezone.utc).isoformat(),config=safe_config,ai=ai,results=results,
                insights=insights,summarySource=summary_status,data=checks,selectionHash=selection_hash,
                scoreWeights=weights,candidates=[{k:v for k,v in c.items() if k in ('id','family','selection','score','eligible','weights','window','band')} for c in candidates],
                model='배당 재투자 수정주가 · 가상 소수단위 · 원화 평가',
                limitations=['현재 상장 종목 선택에 따른 생존편향이 있습니다.','조기 폐장·거래정지·짧은 누락은 완전히 검증하지 못합니다.',
                             '현금 이자·세금·슬리피지·실제 결제 지연은 제외합니다.','최종 평가점은 종료일 다음 날 한국시간 09:00입니다.',
                             '설문 성향은 공인 투자 적합성 진단이 아니며 과거 낙폭 한도는 미래 손실 상한이 아닙니다.'])
    result['review']=backtest_review.review(result,raw.get('reviewAI',False) and ai['status']!='failed' and not ai.get('summaryError'),progress)
    if raw.get('reviewAI') and (ai['status']=='failed' or ai.get('summaryError')):
        result['review']['ai'].update(status='skipped',message='앞선 AI 호출 실패로 추가 유료 해설을 실행하지 않았습니다.')
    result['config']['reviewAI']=raw.get('reviewAI',False)
    ai['usage']=openai_ai.usage()
    progress('save','계산 결과와 AI 선택 기록을 로컬에 저장하고 있어요.')
    with data.LOCK,data.connection() as con:
        ensure_research_schema(con)
        ident=hashlib.sha256(json.dumps([owner_id,result],sort_keys=True).encode()).hexdigest()[:20]
        result['id']=ident
        con.execute('INSERT INTO research_runs(id,created,payload,owner_id) VALUES(?,?,?,?)',(ident,result['createdAt'],json.dumps(result,ensure_ascii=False,allow_nan=False),owner_id))
    return result


def ensure_research_schema(con):
    con.execute('CREATE TABLE IF NOT EXISTS research_runs(id TEXT PRIMARY KEY,created TEXT,payload TEXT,owner_id TEXT)')
    if 'owner_id' not in {row[1] for row in con.execute('PRAGMA table_info(research_runs)')}:
        con.execute('ALTER TABLE research_runs ADD COLUMN owner_id TEXT')


def saved(ident=None,owner_id=None):
    with data.LOCK,data.connection() as con:
        ensure_research_schema(con)
        if ident:
            row=con.execute('SELECT payload FROM research_runs WHERE id=? AND owner_id IS ?',(ident,owner_id)).fetchone()
            if not row:raise InputError('저장한 결과를 찾을 수 없습니다.')
            result=json.loads(row[0])
            if result.get('config',{}).get('mode')!='live':raise InputError('실제 데이터 분석 결과만 열 수 있습니다.')
            return result
        rows=con.execute('SELECT id,created,payload FROM research_runs WHERE owner_id IS ? ORDER BY created DESC',(owner_id,))
        items=[]
        for x in rows:
            payload=json.loads(x['payload'])
            config=payload.get('config',{})
            if config.get('mode')!='live':continue
            kind=config.get('kind') or payload.get('kind')
            syms=config.get('symbols') or ([config['symbol']] if config.get('symbol') else [h.get('symbol') for h in (config.get('holdings') or []) if isinstance(h,dict) and h.get('symbol')])
            strategy_count=len(payload.get('results') or []) if kind in ('hub','rules','four') else (len(payload.get('cells') or []) if kind=='experiment' else None)
            items.append(dict(
                id=x['id'],createdAt=x['created'],kind=kind,config=config,
                status=payload.get('status','completed'),
                symbols=[s for s in syms if s][:6],
                strategyCount=strategy_count,
            ))
            if len(items)==100:break
        return items


def delete_saved(ident,owner_id=None):
    if not isinstance(ident,str) or not ident.strip():
        raise InputError('삭제할 기록 ID를 확인해 주세요.')
    with data.LOCK,data.connection() as con:
        ensure_research_schema(con)
        cur=con.execute('DELETE FROM research_runs WHERE id=? AND owner_id IS ?',(ident.strip(),owner_id))
        if cur.rowcount<1:
            raise InputError('삭제할 저장 기록을 찾을 수 없습니다.')
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='experiment_snapshots'").fetchone():
            con.execute('DELETE FROM experiment_snapshots WHERE id=? AND owner IS ?',(ident.strip(),owner_id))
    return dict(ok=True,id=ident.strip())
