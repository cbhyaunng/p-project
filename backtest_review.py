"""Deterministic comparison audit plus optional three-agent interpretation."""
import math
import openai_ai
from investment_agents import request, report_schema
from engine import InputError


def validate_option(raw):
    if type(raw.get('reviewAI', False)) is not bool:
        raise InputError('AI 해설 사용 여부를 확인하세요.')


def audit(result):
    rows = result['results']; cfg = result['config']; four = result.get('kind') == 'four'
    checks = []; facts = []; explanations = []
    def check(ident, title, status, detail):
        checks.append(dict(id=ident, title=title, status=status, detail=detail))
    def finite(x):
        return isinstance(x, (float, int)) and not isinstance(x, bool) and math.isfinite(x)
    dates = [[p.get('date') for p in r.get('points', [])] for r in rows]
    same_dates = bool(dates and dates[0]) and all(ds == dates[0] for ds in dates)
    check('period', '동일 평가 시점', 'pass' if same_dates else 'fail',
          '모든 전략의 평가 날짜를 대조했습니다.' if same_dates else '평가 날짜가 달라 직접 비교에 주의가 필요합니다.')
    amounts = [r['metrics'].get('contributed', float(cfg.get('capital', 0))) for r in rows]
    same_capital = bool(amounts) and all(finite(x) and math.isclose(x, amounts[0], abs_tol=.01) for x in amounts)
    check('capital', '동일 납입원금', 'pass' if same_capital else 'fail', '최종 자산만 비교하기 전에 외부 납입원금을 대조합니다.')
    if four:
        schedules = [[(x['date'], x['deposit']) for x in r.get('schedule', [])] for r in rows]
        same_flows = bool(schedules and schedules[0]) and all(s == schedules[0] for s in schedules)
        check('cashflows', '동일 외부 납입 일정', 'pass' if same_flows else 'fail', '초기자금 집행 시점과 외부 추가 납입을 구분했습니다. 미투자 목돈도 총자산에 포함됩니다.')
    reconciliation = True; costs_match = True; metrics_finite = True
    for i, row in enumerate(rows):
        m = row['metrics']; points = row.get('points', []); capital = amounts[i]
        cost = m.get('cost', m.get('tradeCost', 0)+m.get('fxCost', 0))
        actual_cost = sum(t.get('feeKRW', 0)+t.get('fxFeeKRW', 0) for t in row.get('trades', []))
        numeric = [m.get('final'), m.get('profit'), m.get('mdd'), cost, capital]
        ok = all(finite(x) for x in numeric)
        metrics_finite &= ok
        reconciliation &= bool(ok and points and math.isclose(points[-1]['value'], m['final'], abs_tol=.01)
                               and math.isclose(m['final']-capital, m['profit'], abs_tol=.01))
        costs_match &= bool(ok and math.isclose(actual_cost, cost, rel_tol=1e-7, abs_tol=.01))
        facts.append(dict(id='R'+str(i+1), resultId=row['id'], label=((row.get('name', '')+' · ') if row.get('name') else '')+row['label'],
                          metrics=m, capital=capital, totalCost=cost, weights=row.get('weights', {})))
    check('numbers', '유효한 금액·지표', 'pass' if metrics_finite else 'fail', '원금·손익·최종자산·낙폭·비용의 유한 수치를 확인했습니다.')
    check('reconciliation', '원금·손익·차트 대조', 'pass' if reconciliation else 'fail', '최종자산 − 납입원금 = 손익, 차트 마지막 값 = 최종자산을 확인했습니다.')
    check('costs', '거래 내역과 비용 대조', 'pass' if costs_match else 'fail', '각 체결의 매매·환전 비용 합계와 요약 비용을 대조했습니다. 세금·슬리피지·현금 이자는 제외됩니다.')
    training_end = (result.get('training') or {}).get('end', cfg.get('trainEnd'))
    if training_end:
        chronological = training_end < cfg['start']
        check('holdout', '선택·평가 기간 분리', 'pass' if chronological else 'fail',
              '선택 종료일이 평가 시작일보다 앞섭니다. 현재 상장 종목 사용·사용자의 사후 선택 편향과 LLM 학습 지식의 시간 누출 가능성은 남습니다.')
    else:
        check('holdout', '선택 구간 검증 범위', 'warning', '별도 후보 학습·선택 구간이 없는 사용자 지정 또는 고정 규칙 비교입니다.')
    if four:
        groups = [[r for r in rows if r.get('installment') == x] for x in (False, True)]
        pair_ok = len(rows) == 4 and len(groups[0]) == len(groups[1]) == 2 and all(
            a.get('weights') == b.get('weights') for a, b in zip(groups[0], groups[1]))
        check('pairs', '일시금·적립식 구성 일치', 'pass' if pair_ok else 'fail', '같은 단일·분산 구성끼리 집행 방식만 바뀌는지 확인했습니다.')
        for a, b in zip(groups[0], groups[1]):
            delta = a['metrics']['final']-b['metrics']['final']
            explanations.append(dict(title=a['label']+' / '+b['label'],
                text='같은 구성의 초기 목돈 집행 시점을 비교합니다. 차이는 투자 노출 기간·매수 가격·비용이 함께 반영된 결과이며 원인별 기여도를 분해한 값은 아닙니다.',
                delta=delta, unit='원', evidenceIds=['pairs', 'cashflows']))
    check('attribution', '유리했던 원인의 해석 범위', 'warning', '구성과 규칙이 다른 전략의 성과 차이를 한 요인의 효과로 단정할 수 없습니다. 자산별 기여도·시작일 민감도 재실험은 수행하지 않았습니다.')
    if any(r.get('riskExceeded') for r in rows):
        check('risk_limit', '지정한 과거 낙폭 기준', 'warning', '일부 전략의 평가 구간 낙폭이 지정한 낙폭 기준을 초과했습니다. 최종자산이 높더라도 위험 기준을 함께 확인하세요.')
    if any(x.get('stale') for x in result.get('data', [])):
        check('cache', '이전 가격 캐시', 'warning', '일부 데이터는 이전에 저장한 캐시입니다. 데이터 출처·기준일을 확인하세요.')
    check('future', '일반화 범위', 'warning', '이 기간의 결과는 미래 수익·손실 상한을 보장하지 않습니다. 가격 데이터와 거래소 달력의 완전성까지 검증한 것은 아닙니다.')
    # Never promote a winner when mechanical comparison fails.
    failures = any(c['status'] == 'fail' for c in checks)
    highlights = []
    if facts and not failures:
        for metric, label, reverse in [('final', '최종 자산', True), ('mdd', '최대낙폭이 작음', True), ('volatility', '변동성이 낮음', False)]:
            eligible = [f for f in facts if finite(f['metrics'].get(metric))]
            if eligible:
                value = (max if reverse else min)(f['metrics'][metric] for f in eligible)
                winners = [f for f in eligible if math.isclose(f['metrics'][metric], value, rel_tol=1e-9, abs_tol=1e-9)]
                highlights.append(dict(metric=metric, title=label, labels=[f['label'] for f in winners], value=value, evidenceIds=[f['id'] for f in winners]))
    return dict(version='1.0', status='attention' if failures else 'checked', checks=checks,
                facts=facts, highlights=highlights, comparisons=explanations,
                message='검증 실패 항목이 있어 우열 판단을 보류합니다.' if failures else '수치·비교 조건을 점검했습니다. 경고 항목과 해석 범위를 함께 확인하세요.',
                ai={'status': 'disabled', 'message': '계산에 근거한 자동 해설·검증입니다. AI 해설은 실행하지 않았습니다.', 'agents': []})


def review(result, enabled=False, progress=lambda *args: None):
    report = audit(result)
    if not enabled:
        return report
    if report['status'] == 'attention':
        report['ai'].update(status='skipped', message='비교 검증 실패 항목이 있어 AI 해설을 실행하지 않았습니다.')
        return report
    evidence = report['facts'] + report['checks']
    ids = [r['id'] for r in evidence]
    agents = []
    stages = [('성과 분석', 'Explain measured differences and conditional hypotheses. Separate observed outcomes from untested causal explanations.'),
              ('비교 조건 검토', 'Challenge the previous performance explanation using the deterministic checks. Identify unsupported causality, cashflow confusion and unfair comparisons. Do not override check statuses.'),
              ('설명 수정', 'Rewrite the performance explanation in light of the critic. Address the critique explicitly and preserve all failed checks and caveats. Explain tradeoffs, not a universal best strategy.')]
    report['ai'] = dict(status='running', message='', agents=agents, model=openai_ai.MODEL)
    try:
        for label, task in stages:
            value = request(label, report_schema(ids), {'evidence': evidence, 'previousReports': list(agents),
                            'period': {'start': result['config']['start'], 'end': result['config']['end']}}, task, progress)
            agents.append(dict(role=label, label=label, status='success', **value))
        report['ai'].update(status='success', message='성과 분석 → 비교 조건 검토 → 설명 수정 완료. 근거 연결은 검증했으며 문장의 사실성까지 보장하지 않습니다.')
    except openai_ai.AIError as error:
        report['ai'].update(status='failed', message=str(error)+' 계산 기반 해설·검증을 유지합니다. 자동 재호출하지 않습니다.')
        for label, _ in stages[len(agents):]:
            agents.append(dict(role=label, label=label, status='failed' if not any(a['status']=='failed' for a in agents) else 'skipped', summary='AI 해설을 완료하지 못했습니다.', findings=[]))
    return report
