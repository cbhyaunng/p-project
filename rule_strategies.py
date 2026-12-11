"""Four fixed trading rules. No AI calls or parameter optimization."""
from datetime import timedelta,datetime,timezone
import hashlib,json
import accounts,data_service as data,recommendations,four_strategies
import backtest_review,openai_ai
from engine import InputError
from backtest_engine import simulate

RULES=[('monthly','정기 리밸런싱',0,'시작 시 동일 비중 매수, 이후 매월 1일 관측 시점에 동일 비중으로 조정합니다.'),
 ('timing','이동평균 추세',60,'각 자산의 최근 60개 종가 평균보다 높으면 해당 자산 몫으로 매수, 낮으면 매도, 같으면 유지합니다. 신호 이후 다음 종가에 체결합니다.'),
 ('momentum','모멘텀',63,'시작 및 매월 1일에 최근 63거래 구간 수익률이 가장 높은 자산 1개에 배분합니다. 최고 수익률도 0 이하이면 현금입니다. 동률은 코드순입니다.'),
 ('inverse_vol','변동성 역수 배분',60,'시작 및 매월 1일에 최근 60개 일별 수익률 표본표준편차의 역수로 비중을 정합니다. 변동성 하한은 일 0.01%입니다. 리스크 패리티 최적화는 아닙니다.')]

def validate(raw):
    r=four_strategies.validate({**raw,'kind':'rules','execution':'rules','purpose':'balance','monthly':0})
    if raw.get('monthly') not in (None,'',0,'0'):raise InputError('룰베이스 비교는 초기 목돈만 사용합니다. 월 추가 납입은 투자방식 비교에서 사용하세요.')
    return r

def run(raw,progress=lambda *a:None,owner_id=None):
    r=validate(raw)
    if not owner_id:raise InputError('로그인이 필요합니다.')
    openai_ai.begin_run()
    progress('data','실제 가격과 신호 준비 데이터를 확인합니다.');series={};checks=[];fx=[]
    warm=r['start']-timedelta(days=420)
    for s in r['symbols']:
        item=data.get_series(s,warm,r['end']);checks.append(data.validate_series(item,r['start'],r['end']));series[s]=item
    if any(x['currency']=='USD' for x in series.values()):
        item=data.get_series('KRW=X',warm,r['end']);checks.append(data.validate_series(item,r['start'],r['end']));fx=item['bars']
    weights={s:1/len(series) for s in series};results=[]
    for family,label,window,description in RULES:
        progress('evaluation',label+' 계산 중')
        result=simulate(dict(family=family,weights=weights,window=window),series,fx,r['start'],r['end'],r['capital'],fee_kr=.00015,fee_us=.0005,fx_fee=.001)
        result.update(id=family,label=label,description=description,weights=weights)
        results.append(result)
    result=dict(kind='rules',version='1.0',createdAt=datetime.now(timezone.utc).isoformat(),config={'mode':'live','kind':'rules','capital':r['capital'],'start':str(r['start']),'end':str(r['end']),'symbols':r['symbols'],'execution':'rules'},results=results,data=checks,ai={'status':'disabled','message':'고정 규칙으로 계산했으며 AI 호출·성과 최적화를 하지 않았습니다.'})
    result['config']['reviewAI']=raw.get('reviewAI',False)
    result['review']=backtest_review.review(result,raw.get('reviewAI',False),progress)
    result['usage']=openai_ai.usage()
    ident=hashlib.sha256(json.dumps([owner_id,result],sort_keys=True).encode()).hexdigest()[:20];result['id']=ident
    with data.LOCK,data.connection() as con:
        recommendations.ensure_research_schema(con);con.execute('INSERT INTO research_runs(id,created,payload,owner_id) VALUES(?,?,?,?)',(ident,result['createdAt'],json.dumps(result,ensure_ascii=False,allow_nan=False),owner_id))
    return result
