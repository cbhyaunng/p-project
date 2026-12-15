"""Direct OpenAI portfolio reviewers. Legacy CLI reports retain their original provenance."""
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import json
import logging
import re

import openai_ai as ai
import tradingagents_adapter as legacy
from experiment_lab import token_count

ENGINE = dict(name='Finvestige', version='direct-1', model='gpt-5.4')
MINI = 'gpt-5.4-mini'
ROLES = dict(legacy.EXPECTED_AGENTS)
TASKS = {
    'equity': '재무·공시와 뉴스로 종목의 강점과 한계를 살피고 기업의 질과 보유 비중을 구분하세요.',
    'quant': '수정주가 관측 기간, 수익률, 변동성, 낙폭과 상관관계를 해석하세요. 개별 지표를 전체 성과로 간주하지 마세요.',
    'macro': '통화·산업 노출과 기사에 근거해 환율·금리·경기 변화에 대한 민감도를 조건부로 설명하세요. 현재 거시지표나 전망을 추측하지 마세요.',
    'risk': '집중도, 현금, 낙폭, 동조화와 사용자 제약을 바탕으로 위험 우선순위를 설명하세요.',
}
COMMON = (' 한국어로 간결하고 읽기 쉬운 완결된 문장(합쇼체)으로 작성하세요. '
          '입력 데이터의 비중·수익률·변동성·낙폭·ROE·영업이익률·성장률은 소수(예: 0.366 = 36.6%)이지만, '
          '작성하는 문장에는 반드시 백분율(%, 소수 첫째 자리)로 환산해 쓰고 "0.185/0.419/-0.219" 같은 슬래시 나열이나 "MDD1Y" 같은 영문 약어는 쓰지 마세요. '
          '제공된 계산값을 바꾸거나 누락된 자료·사용자 성향을 가정하지 마세요. 자료가 부족하면 한계를 명시하세요. 매매 지시는 금지합니다. '
          '종목은 종목 코드(예: 005930.KS) 대신 제공된 기업명·종목명(name, 예: 삼성전자, SK하이닉스)으로 표기하세요. '
          '내부 필드명이나 대괄호 태그([financial.AAPL], [metrics:NVDA], [concentration] 등)는 문장에 넣지 말고 자연스러운 한국어로만 작성하세요.')
FINAL = ('완료된 전문가 의견만 종합하세요. 근거가 일치하는 점과 충돌하는 점은 각각 agreements, disagreements로 '
         '구분하고 실제로 없으면 빈 배열을 쓰세요. 미완료 영역은 요약에 밝히세요. 보유 종목별로 한 줄씩 평가하고 '
         '유지, 신규자금, 재조정 순으로 시나리오를 한 개씩 제시하세요. 목표 비중은 현금 포함 0~100 백분율, 합계 100, '
         '제안이 어려우면 null입니다. 기업의 질과 비중 문제를 구분하세요.' + COMMON)
TEXT = {'type':'string'}
_INTERNAL_TAG_RE = re.compile(r'\s*\[[A-Za-z_][A-Za-z0-9_.:,\-\s]*\]')


def clean_text(value):
    text = str(value or '')
    cleaned = _INTERNAL_TAG_RE.sub('', text)
    cleaned = re.sub(r'\s+([.,;:!?])', r'\1', cleaned)
    cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
    return cleaned.strip()


def clean_advice(advice):
    if not isinstance(advice, dict):
        return advice
    out = dict(advice)
    out['summary'] = clean_text(out.get('summary'))
    out['strengths'] = [clean_text(x) for x in (out.get('strengths') or []) if clean_text(x)]
    out['agreements'] = [clean_text(x) for x in (out.get('agreements') or []) if clean_text(x)]
    out['disagreements'] = [clean_text(x) for x in (out.get('disagreements') or []) if clean_text(x)]
    out['risksPriorities'] = [
        dict(r, title=clean_text(r.get('title')), detail=clean_text(r.get('detail')))
        for r in (out.get('risksPriorities') or []) if isinstance(r, dict)
    ]
    out['holdingReviews'] = [
        dict(h, positives=clean_text(h.get('positives')), risks=clean_text(h.get('risks')), portfolioRole=clean_text(h.get('portfolioRole')))
        for h in (out.get('holdingReviews') or []) if isinstance(h, dict)
    ]
    out['scenarios'] = [
        dict(s, title=clean_text(s.get('title')), rationale=clean_text(s.get('rationale')), tradeoffs=clean_text(s.get('tradeoffs')))
        for s in (out.get('scenarios') or []) if isinstance(s, dict)
    ]
    return out


def obj(**fields):
    return dict(type='object', properties=fields, required=list(fields), additionalProperties=False)


def array(item):
    return dict(type='array', items=item)


def choices(values):
    return dict(type='string', enum=list(values))


def schema_for(v):
    symbols = [h['symbol'] for h in v['holdings']]
    weights = {'type':'null'}
    if v['targetWeightProposalAllowed']:
        weights = dict(anyOf=[weights, obj(**{s:dict(type='number') for s in symbols+['__CASH__']})])
    return obj(summary=TEXT, strengths=array(TEXT), agreements=array(TEXT), disagreements=array(TEXT),
               risksPriorities=array(obj(title=TEXT,priority=choices(['high','medium','low']),detail=TEXT)),
               holdingReviews=array(obj(symbol=choices(symbols),positives=TEXT,risks=TEXT,portfolioRole=TEXT)),
               scenarios=array(obj(id=choices(['keep','new_money','rebalance']),title=TEXT,
                                   rationale=TEXT,tradeoffs=TEXT,targetWeights=weights)))


def status():
    try:
        ai.credential()
        return dict(ready=True, issues=[], engine=ENGINE)
    except ai.AIError as e:
        return dict(ready=False, issues=[str(e)], engine=ENGINE)


def packets(v, q, supplement, conditions):
    # Keep every symbol and its weight, even when optional evidence must be trimmed.
    common = dict(asOf=v['asOf'],missingPrices=v['missingPrices'],cashWeight=v['totals']['cashWeight'],
                  holdings=[{k:h.get(k) for k in ('symbol','name','weight','currency','sector','assetClass')}
                            for h in v['holdings']])
    metrics = {s:{k:m[k] for k in ('observations','return1Y','volatility252','mdd1Y','firstDate','lastDate')}
               for s,m in q['perAsset'].items()}
    news, financial = {}, {}
    for s,item in supplement['bySymbol'].items():
        news[s] = [dict(date=str(n.get('publishedAt',''))[:10],title=str(n.get('title',''))[:85],
                        source=str(n.get('source',''))[:40]) for n in item['news'][:2]]
        financial[s] = dict(values=item.get('financial'),source=item.get('financialSource'),date=item.get('availableAt'))
    pairs = sorted(q['highCorrelationPairs'],key=lambda r:-r['correlation'])[:5]
    return dict(
        equity=dict(common,financial=financial,news=news),
        quant=dict(common,metrics=metrics,window=q['window'],correlations=q['correlations'],warnings=q['warnings']),
        macro=dict(common,fx=v['fx'],news=news,exposures=v['exposures']),
        risk=dict(common,metrics=metrics,conditions=conditions,concentration=v['concentration'],highestPairs=pairs))


def bounded(role, packet, task, schema):
    # Reserve space for the JSON schema, instructions and message overhead as well as the evidence.
    cap = dict(equity=3050,quant=2250,macro=2050,risk=2200,final=6500)[role]
    limit = cap - token_count(schema) - token_count(task) - 150
    data = copy.deepcopy(packet)
    for key in ('correlations','exposures','news','highestPairs','financial','metrics'):
        if token_count(data) <= limit:
            break
        if key not in data:
            continue
        if key=='correlations':
            data['highestPairs']=sorted(
                [[a,b,r] for a,values in data[key].items() for b,r in values.items() if a<b and r is not None],
                key=lambda item:-item[-1])[:4]
        if key=='news':
            data[key]={s:items[:1] for s,items in data[key].items()}
            if token_count(data)<=limit:
                break
        if key=='financial':
            for item in data[key].values():
                if isinstance(item['values'],dict):
                    item['values']=dict(list(item['values'].items())[:5])
            if token_count(data)<=limit:
                break
        if key=='metrics':
            data[key]={s:{k:round(n,5) if isinstance(n,float) else n for k,n in values.items()
                          if k in ('observations','return1Y','volatility252','mdd1Y')}
                       for s,values in data[key].items()}
            if token_count(data)<=limit:
                break
        data.pop(key)
        data.setdefault('omittedForLength',[]).append(key)
    if token_count(data)>limit:
        raise ai.AIError('분석 입력이 너무 깁니다. 보유 종목 수를 줄여 새로 진단해 주세요.')
    return data


def call(role, packet, v):
    final = role=='final'
    task = FINAL if final else TASKS[role]+COMMON+' 근거와 한계를 포함해 350자 이내로 요약하세요.'
    schema = schema_for(v) if final else obj(summary=TEXT)
    model = ENGINE['model'] if final else MINI
    row = dict(role=role,label=ROLES.get(role,'종합 분석'),model=model,status='failed',summary='',error=None)
    ai.begin_run()
    try:
        payload = bounded(role,packet,task,schema)
        row['omittedForLength']=payload.get('omittedForLength',[])
        answer = ai.chat(model,schema,payload,task,research_report=True,allow_experiment=True,
                         output_limit=3800 if final else 1050)
        if not isinstance(answer.get('summary'),str) or not answer['summary'].strip():
            raise ai.AIError('분석 요약이 비어 있습니다.')
        if final:
            symbols=[h['symbol'] for h in v['holdings']]
            if (sorted(h['symbol'] for h in answer['holdingReviews'])!=sorted(symbols)
                    or sorted(s['id'] for s in answer['scenarios'])!=['keep','new_money','rebalance']):
                raise ai.AIError('종목 또는 시나리오가 누락되어 종합 의견을 표시할 수 없습니다.')
            advice=legacy.parse_and_validate_advice(json.dumps(answer,ensure_ascii=False),symbols,
                                                     v['targetWeightProposalAllowed'])
            advice['agreements']=answer['agreements'][:5]
            row['advice']=clean_advice(advice)
        row.update(status='completed',summary=clean_text(answer['summary'])[:600])
    except ai.AIError as exc:
        row['error']=str(exc)
    except Exception:
        logging.getLogger(__name__).exception('Portfolio reviewer failed: %s',role)
        row['error']='분석 자료나 응답을 처리하지 못했습니다. 입력 자료와 연결 상태를 확인해 주세요.'
    row['usage']=ai.usage()
    return row


def review(v,q,conditions,inputs,progress,prior=None):
    prior=prior or {}
    rows={a['role']:a for a in prior.get('agents',[]) if a['status']=='completed'}
    pending=[k for k in ROLES if k not in rows]
    attempts=[]
    if pending:
        progress('agents',f'전문 분석 {len(pending)}개를 병렬로 실행합니다.')
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs=[pool.submit(copy_context().run,call,k,inputs[k],v) for k in pending]
            for i,future in enumerate(as_completed(jobs),1):
                row=future.result()
                rows[row['role']]=row
                attempts.append(row)
                progress('agents',f"전문 분석 {i}/{len(jobs)} 처리 · {row['label']}")
    agents=[rows[k] for k in ROLES]
    good={r['role']:r['summary'] for r in agents if r['status']=='completed'}
    failed=[k for k in ROLES if k not in good]
    final=prior.get('synthesis')
    if good and (any(a['status']=='completed' for a in attempts) or not final or final['status']=='failed'):
        progress('summary','전문 분석 의견을 비교하고 종합 진단을 작성합니다.')
        packet=dict(asOf=v['asOf'],conditions=conditions,missingPrices=v['missingPrices'],
                    totals=v['totals'],concentration=v['concentration'],targetWeightProposalAllowed=v['targetWeightProposalAllowed'],
                    holdings=[{k:h.get(k) for k in ('symbol','name','weight','currency','pnlRate','sector')} for h in v['holdings']],
                    reports=good,failed=failed,metrics=q['perAsset'])
        final=call('final',packet,v)
        attempts.append(final)
    usage={k:prior.get('usage',{}).get(k,0)+sum(a['usage'][k] for a in attempts)
           for k in ('inputTokens','outputTokens','reasoningTokens','cachedInputTokens','calls')}
    advice=(final or {}).get('advice',prior.get('advice')) if final and final['status']=='completed' else None
    errors=[]
    if failed:
        errors.append('전문 분석 미완료 영역은 '+', '.join(ROLES[k] for k in failed)+'입니다.')
    if final and final['error']:
        errors.append('종합 분석 실패 · '+final['error'])
    return dict(engine=ENGINE,agents=agents,advice=advice,sources=[],usage=usage,
                synthesis={k:v for k,v in final.items() if k!='advice'} if final else None,
                status='completed' if not errors else ('partial' if good else 'failed'),
                error=' '.join(errors) or None,retryRoles=failed,retryInputs={k:inputs[k] for k in failed})


def public_result(result):
    # Retry material is only consumed server-side, never accepted from the browser.
    review=dict(result.get('tradingAgents') or {})
    review.pop('retryInputs',None)
    return dict(result,tradingAgents=review)
