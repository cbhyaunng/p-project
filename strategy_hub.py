"""Unified strategy comparison: custom, rule-based and AI strategies on one engine."""
import calendar
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

import auto_assets
import backtest_engine as engine
import backtest_review
import data_service as data
import experiment_lab as lab
import four_strategies
import openai_ai
import recommendations
import rule_strategies
import validation
from backtest_types import InputError, number, timestamp

VERSION = 'hub-1.0'
RULE_MAP = {r[0]: r for r in rule_strategies.RULES}
AI_VARIANTS = {
    'single_lump': ('single', False, 'AI 제안 · 단일 일시금'),
    'single_dca': ('single', True, 'AI 제안 · 단일 적립식'),
    'diverse_lump': ('diverse', False, 'AI 제안 · 분산 일시금'),
    'diverse_dca': ('diverse', True, 'AI 제안 · 분산 적립식'),
}


def months_schedule(start, end, capital, monthly, installment):
    dates = four_strategies.months(start, end)
    return [
        dict(
            date=str(day),
            deposit=capital if i == 0 else monthly,
            initialPurchase=capital / len(dates) if installment else (capital if i == 0 else 0),
        )
        for i, day in enumerate(dates)
    ]


def dca_schedule(start, end, capital, monthly, dca_months):
    dates = [start]
    for n in range(1, dca_months):
        m = start.year * 12 + start.month - 1 + n
        dates.append(date(m // 12, m % 12 + 1, 1))
    if dates[-1] > end:
        raise InputError('직접 설정 분할매수 회차가 평가 기간을 초과합니다.')
    by_day = {}
    for i, day in enumerate(dates):
        by_day[day] = dict(date=str(day), deposit=capital if i == 0 else 0, initialPurchase=capital / len(dates))
    if monthly > 0:
        for i, day in enumerate(four_strategies.months(start, end)):
            if i == 0:
                continue
            row = by_day.setdefault(day, dict(date=str(day), deposit=0, initialPurchase=0))
            row['deposit'] += monthly
    return [by_day[d] for d in sorted(by_day)]


def common(raw):
    if not isinstance(raw, dict):
        raise InputError('입력 형식을 확인해 주세요.')
    try:
        start = date.fromisoformat(raw['start'])
        end = date.fromisoformat(raw['end'])
    except (KeyError, TypeError, ValueError):
        raise InputError('평가 시작일과 종료일을 확인해 주세요.')
    span = (end - start).days
    if span + 1 < 90 or span > 1096 or end >= datetime.now(timezone.utc).date():
        raise InputError('시작일과 종료일을 포함해 90일 이상, 최대 3년의 완료된 과거 구간을 선택하세요.')
    capital = number(raw.get('capital'), '초기 투자금', 10000, 1e10)
    monthly = number(raw.get('monthly', 0), '월 추가 납입액', 0, 1e8)
    fees = dict(
        fee_kr=number(raw.get('feeKR', 0.015), '한국 거래비용', 0, 5) / 100,
        fee_us=number(raw.get('feeUS', 0.05), '미국 거래비용', 0, 5) / 100,
        fee_fx=number(raw.get('feeFX', 0.1), '환전비용', 0, 5) / 100,
        risk_free=number(raw.get('riskFree', 0), '무위험 수익률', 0, 5) / 100,
    )
    raw_symbols = raw.get('symbols', [])
    if not isinstance(raw_symbols, list) or len(raw_symbols) > 10 or any(not isinstance(s, str) for s in raw_symbols):
        raise InputError('공통 종목은 최대 10개까지 선택할 수 있습니다.')
    symbols = [data.normalize(s) for s in raw_symbols if s.strip()]
    if len(set(symbols)) != len(symbols):
        raise InputError('중복된 종목을 제거해 주세요.')

    return start, end, capital, monthly, fees, symbols


def validate(raw):
    start, end, capital, monthly, fees, symbols = common(raw)
    strategies = raw.get('strategies')
    if not isinstance(strategies, dict):
        raise InputError('비교할 전략을 하나 이상 선택해 주세요.')

    # 1) Custom strategies
    custom_raw = strategies.get('custom') or []
    if not isinstance(custom_raw, list) or len(custom_raw) > 2:
        raise InputError('직접 설정 전략은 최대 2개까지 구성할 수 있습니다.')
    custom = []
    for idx, item in enumerate(custom_raw):
        if not isinstance(item, dict):
            raise InputError('직접 설정 전략 형식이 올바르지 않습니다.')
        name = str(item.get('name') or f'직접 설정 {idx + 1}').strip()[:40]
        purchase = item.get('purchase', 'lump')
        if purchase not in ('lump', 'dca'):
            raise InputError('직접 설정 매수 방식을 확인해 주세요.')
        dca_months = int(number(item.get('dcaMonths', 6), '분할 횟수', 2, 36)) if purchase == 'dca' else 1
        if purchase == 'dca' and number(item.get('dcaMonths', 6), '분할 횟수', 2, 36) != dca_months:
            raise InputError('분할 횟수는 정수여야 합니다.')
        rebalance = item.get('rebalance', 'none')
        if rebalance not in ('none', 'quarterly', 'band'):
            raise InputError('직접 설정 리밸런싱 방식을 확인해 주세요.')
        band = number(item.get('band', 5), '리밸런싱 밴드', 1, 30) / 100 if rebalance == 'band' else 0
        weights_in = item.get('weights')
        weights = {}
        if weights_in:
            if not isinstance(weights_in, dict):
                raise InputError('직접 설정 비중 형식이 올바르지 않습니다.')
            for sym, w in weights_in.items():
                ns = data.normalize(sym)
                if symbols and ns not in symbols:
                    raise InputError(f'{ns}: 공통 종목에 포함된 자산만 비중을 지정할 수 있습니다.')
                weights[ns] = number(w, f'{ns} 비중', 0.01, 100)
            if abs(sum(weights.values()) - 100) > 0.05:
                raise InputError(f'{name}: 비중 합계를 100%로 맞춰 주세요.')
            total = sum(weights.values())
            weights = {s: w / total for s, w in weights.items()}
        custom.append(dict(
            id=f'custom-{idx + 1}', name=name, purchase=purchase,
            dcaMonths=dca_months, rebalance=rebalance, band=band, weights=weights,
        ))

    # 2) Rule-based strategies
    rules_raw = strategies.get('rules') or []
    if not isinstance(rules_raw, list) or any(r not in RULE_MAP for r in rules_raw):
        raise InputError('지원하지 않는 룰베이스 전략이 포함되어 있습니다.')
    rules = list(dict.fromkeys(rules_raw))

    # 3) AI strategy
    ai_raw = strategies.get('ai') or {}
    if not isinstance(ai_raw, dict):
        raise InputError('AI 전략 설정 형식이 올바르지 않습니다.')
    ai_enabled = bool(ai_raw.get('enabled'))
    ai_cfg = None
    if ai_enabled:
        purpose = ai_raw.get('purpose', 'balance')
        if purpose not in ('growth', 'balance', 'preserve'):
            raise InputError('AI 투자 목적을 선택해 주세요.')
        variants = ai_raw.get('variants') or ['diverse_lump', 'diverse_dca']
        if not isinstance(variants, list) or not variants or any(v not in AI_VARIANTS for v in variants):
            raise InputError('비교할 AI 전략 방식을 1개 이상 선택해 주세요.')
        variants = list(dict.fromkeys(variants))
        auto_select = bool(ai_raw.get('autoAssets')) and not symbols
        ai_cfg = dict(
            enabled=True, purpose=purpose, variants=variants,
            autoAssets=auto_select,
            prepared=ai_raw.get('prepared'),
        )

    if not custom and not rules and not ai_enabled:
        raise InputError('직접 설정·룰베이스·AI 전략 중 하나 이상을 선택해 주세요.')
    if not symbols and not (ai_enabled and ai_cfg['autoAssets']):
        raise InputError('공통 종목을 1~10개 선택하거나 AI 자동 종목 선정을 활성화해 주세요.')
    if (rules or ai_enabled) and symbols and len(symbols) < 2:
        raise InputError('룰베이스 또는 AI 전략을 비교하려면 공통 종목을 2~10개 선택해 주세요.')
    if any(c['rebalance'] in ('quarterly', 'band') for c in custom) and symbols and len(symbols) < 2:
        raise InputError('리밸런싱 전략은 2개 이상 종목이 필요합니다.')

    return dict(
        kind='hub', mode='live', start=start, end=end, capital=capital, monthly=monthly,
        fees=fees, feeKR=fees['fee_kr'] * 100, feeUS=fees['fee_us'] * 100,
        feeFX=fees['fee_fx'] * 100, riskFree=fees['risk_free'] * 100,
        symbols=symbols, custom=custom, rules=rules, ai=ai_cfg,
    )


def estimate(raw):
    cfg = validate(raw)
    ai = cfg['ai']
    has_prepared = bool(ai and isinstance(ai.get('prepared'), dict) and ai['prepared'].get('selected'))
    calls = 0
    if ai and not has_prepared:
        calls = 1 + (1 if ai['autoAssets'] else 0)
    count = len(cfg['custom']) + len(cfg['rules']) + (len(ai['variants']) if ai else 0)
    notes = []
    if calls == 0:
        notes.append('AI를 호출하지 않으며 유료 API 비용이 발생하지 않습니다.')
    else:
        notes.append(f'OpenAI({openai_ai.MODEL}) 유료 API가 최대 {calls}회 호출됩니다. 실패 시 자동 재호출하지 않으며, 다른 전략 결과는 보존합니다.')
    if cfg['monthly'] > 0 and (cfg['rules'] or any(c['rebalance'] == 'band' for c in cfg['custom'])):
        notes.append('월 추가 납입은 일시금·적립식·분기 리밸런싱에 적용되며, 룰베이스·밴드 리밸런싱은 초기 목돈 기준입니다. 결과에서 시간가중수익률(TWR)로 공정 비교합니다.')
    return dict(
        strategyCount=count,
        aiCalls=calls,
        billable=calls > 0,
        model=openai_ai.MODEL if calls > 0 else None,
        prepared=has_prepared,
        notes=notes,
    )


def _load_market_data(symbols, start, end, needs_training):
    train_start = start - timedelta(days=366)
    warm = (train_start - timedelta(days=30)) if needs_training else (start - timedelta(days=420))
    req_start = min(warm, start - timedelta(days=420))
    series = {}
    checks = []
    fx = []
    for s in symbols:
        item = data.get_series(s, req_start, end)
        checks.append(data.validate_series(item, start, end))
        series[s] = item
    if any(x['currency'] == 'USD' for x in series.values()):
        item = data.get_series('KRW=X', req_start, end)
        checks.append(data.validate_series(item, start, end))
        fx = item['bars']
    return series, fx, checks


def _build_ai_candidates(series, fx, start, capital, purpose, fees):
    train_end = start - timedelta(days=1)
    train_start = start - timedelta(days=366)
    cutoff = timestamp(start)
    training = {s: {**x, 'bars': [b for b in x['bars'] if b['ts'] < cutoff]} for s, x in series.items()}
    trainfx = [b for b in fx if b['ts'] < cutoff]
    for s, item in training.items():
        data.validate_series(item, train_start, train_end)
    if any(x['currency'] == 'USD' for x in training.values()):
        data.validate_series({'symbol': 'KRW=X', 'bars': trainfx, 'source': 'FX', 'currency': 'KRW', 'market': 'FX', 'name': 'USD/KRW', 'version': 'fx', 'fetchedAt': ''}, train_start, train_end)
    portfolios = (
        [('single', {s: 1.0}) for s in series]
        + [('diverse', {s: 1 / len(series) for s in series})]
        + [('diverse', {s: 0.6 if s == focus else 0.4 / (len(series) - 1) for s in series}) for focus in series]
    )
    candidates = []
    for i, (kind, w) in enumerate(portfolios):
        m = engine.simulate(
            {'family': 'allocation', 'weights': w},
            training, trainfx, train_start, train_end, capital,
            fee_kr=fees['fee_kr'], fee_us=fees['fee_us'], fx_fee=fees['fee_fx'], risk_free=fees['risk_free'],
        )['metrics']
        candidates.append(dict(id=str(i), kind=kind, weights=w, metrics=m, score=0))
    score_w = [0.35, 0.30, 0.25, 0.10]
    score_w[0] += 0.15 if purpose == 'growth' else 0
    score_w[1] += 0.15 if purpose == 'preserve' else 0
    for kind in ('single', 'diverse'):
        rows = [c for c in candidates if c['kind'] == kind]
        vals = lambda c: [c['metrics']['cagr'], c['metrics']['mdd'], -c['metrics']['volatility'], -c['metrics']['tradeCost'] - c['metrics']['fxCost']]
        for c in rows:
            c['score'] = sum(
                w * sum(1 if vals(o)[i] < v else 0.5 if vals(o)[i] == v else 0 for o in rows) / len(rows)
                for i, (w, v) in enumerate(zip(score_w, vals(c)))
            ) / sum(score_w) * 100
    return candidates, dict(start=train_start.isoformat(), end=train_end.isoformat())


def _select_ai_only(candidates, purpose):
    """Strict AI selection: never silently substitute rule-based picks on failure."""
    props = {kind: {'type': 'string', 'enum': [c['id'] for c in candidates if c['kind'] == kind]} for kind in ('single', 'diverse')}
    schema = {'type': 'object', 'properties': props, 'required': list(props), 'additionalProperties': False}
    chosen = openai_ai.chat(
        openai_ai.MODEL, schema,
        {'profile': {'purpose': purpose}, 'candidates': candidates},
        'Choose one single and one diverse portfolio from eligible candidates using training metrics only. '
        'Respect purpose. Return only IDs; no invented assets or metrics.',
    )
    if set(chosen) != set(props) or any(chosen[k] not in props[k]['enum'] for k in props):
        raise openai_ai.AIError('AI가 허용된 후보 ID 밖의 응답을 반환했습니다.')
    return chosen


def prepare_ai(raw, owner_id=None):
    """Generate AI proposal on training window only so the user can inspect before backtesting."""
    if not owner_id:
        raise InputError('로그인이 필요합니다.')
    cfg = validate(raw)
    if not cfg['ai']:
        raise InputError('AI 제안 전략을 선택한 뒤 실행해 주세요.')
    openai_ai.begin_run()
    symbols = list(cfg['symbols'])
    discovery = None
    if cfg['ai']['autoAssets']:
        discovery = auto_assets.select({'purpose': cfg['ai']['purpose']}, cfg['ai']['purpose'], cfg['capital'], cfg['monthly'], cfg['start'], cfg['end'])
        symbols = [a['symbol'] for a in discovery['assets']]
    series, fx, _ = _load_market_data(symbols, cfg['start'], cfg['end'], needs_training=True)
    candidates, training_window = _build_ai_candidates(series, fx, cfg['start'], cfg['capital'], cfg['ai']['purpose'], cfg['fees'])
    selected = _select_ai_only(candidates, cfg['ai']['purpose'])
    picked = {k: next(c for c in candidates if c['id'] == selected[k]) for k in ('single', 'diverse')}
    return dict(
        symbols=symbols,
        purpose=cfg['ai']['purpose'],
        training=training_window,
        selected=selected,
        candidates=picked,
        assetDiscovery=discovery,
        model=openai_ai.MODEL,
        usage=openai_ai.usage(),
        pointInTimeNote='평가 시작일 이전 1년 데이터만으로 후보를 선택했습니다.' + (' 단, 자동 종목 선정은 현재 등록된 12개 자산 목록과 모델 학습 지식의 과거 시점 편향이 남을 수 있습니다.' if discovery else ''),
    )


def _validate_prepared(prepared, symbols, purpose, start):
    if not isinstance(prepared, dict):
        return None
    if prepared.get('purpose') != purpose:
        return None
    train_end = (start - timedelta(days=1)).isoformat()
    train_start = (start - timedelta(days=366)).isoformat()
    if (prepared.get('training') or {}) != {'start': train_start, 'end': train_end}:
        return None
    cand = prepared.get('candidates')
    if not isinstance(cand, dict) or set(cand) != {'single', 'diverse'}:
        return None
    target_symbols = prepared.get('symbols') or symbols
    if symbols and sorted(target_symbols) != sorted(symbols):
        return None
    for kind in ('single', 'diverse'):
        w = (cand[kind] or {}).get('weights')
        if not isinstance(w, dict) or not w or any(s not in target_symbols or type(v) not in (int, float) or v <= 0 for s, v in w.items()):
            return None
        if abs(sum(w.values()) - 1) > 1e-4:
            return None
    return prepared


def run(raw, progress=lambda *a: None, owner_id=None):
    if not owner_id:
        raise InputError('로그인이 필요합니다.')
    cfg = validate(raw)
    openai_ai.begin_run()

    symbols = list(cfg['symbols'])
    discovery = None
    ai_block = dict(status='disabled', message='AI 전략을 선택하지 않아 AI를 호출하지 않았습니다.', model=None, training=None, assetDiscovery=None, pointInTimeNote=None)
    ai_picked = None
    ai_error = None

    if cfg['ai']:
        prepared = _validate_prepared(cfg['ai'].get('prepared'), symbols, cfg['ai']['purpose'], cfg['start'])
        if prepared:
            symbols = list(prepared['symbols'])
            discovery = prepared.get('assetDiscovery')
            ai_picked = prepared['candidates']
            ai_block = dict(
                status='success',
                message='사전 확인한 AI 제안 구성을 공통 백테스트 엔진으로 평가했습니다. 추가 AI 호출은 하지 않았습니다.',
                model=prepared.get('model') or openai_ai.MODEL,
                training=prepared['training'],
                assetDiscovery=discovery,
                pointInTimeNote=prepared.get('pointInTimeNote'),
            )
        elif cfg['ai']['autoAssets']:
            progress('ai', 'AI가 투자 목적에 맞는 종목을 선정하고 있습니다.')
            try:
                discovery = auto_assets.select({'purpose': cfg['ai']['purpose']}, cfg['ai']['purpose'], cfg['capital'], cfg['monthly'], cfg['start'], cfg['end'])
                symbols = [a['symbol'] for a in discovery['assets']]
            except openai_ai.AIError as e:
                ai_error = 'AI 종목 자동 선정 실패: ' + str(e)
                if not symbols:
                    raise InputError(ai_error) from e

    progress('data', '공통 가격·환율 데이터를 확인하고 있습니다.')
    series, fx, checks = _load_market_data(symbols, cfg['start'], cfg['end'], needs_training=bool(cfg['ai']))
    fees = cfg['fees']
    results = []

    # 1) Custom strategies
    for c in cfg['custom']:
        progress('evaluation', c['name'] + ' 계산 중')
        weights = c['weights'] if c['weights'] else {s: 1 / len(symbols) for s in symbols}
        if not set(weights).issubset(set(symbols)):
            results.append(dict(id=c['id'], category='custom', label=c['name'], status='insufficient', message='선택 종목과 비중 설정이 일치하지 않습니다.', weights=weights))
            continue
        try:
            if c['rebalance'] == 'band':
                res = engine.simulate(
                    dict(family='band', weights=weights, band=c['band']),
                    series, fx, cfg['start'], cfg['end'], cfg['capital'],
                    fee_kr=fees['fee_kr'], fee_us=fees['fee_us'], fx_fee=fees['fee_fx'], risk_free=fees['risk_free'],
                )
                cashflow_mode = 'initial_only'
                rule_note = f"밴드 {c['band']*100:.0f}%p 리밸런싱 · 초기 목돈 기준"
            else:
                sched = (
                    dca_schedule(cfg['start'], cfg['end'], cfg['capital'], cfg['monthly'], c['dcaMonths'])
                    if c['purchase'] == 'dca'
                    else months_schedule(cfg['start'], cfg['end'], cfg['capital'], cfg['monthly'], False)
                )
                family = 'quarterly' if c['rebalance'] == 'quarterly' else 'allocation'
                res = engine.simulate(
                    dict(family=family, weights=weights),
                    series, fx, cfg['start'], cfg['end'], cfg['capital'],
                    fee_kr=fees['fee_kr'], fee_us=fees['fee_us'], fx_fee=fees['fee_fx'], risk_free=fees['risk_free'],
                    schedule=sched,
                )
                cashflow_mode = 'with_monthly' if cfg['monthly'] > 0 else ('dca_initial' if c['purchase'] == 'dca' else 'initial_only')
                p_label = f"{c['dcaMonths']}회 분할매수" if c['purchase'] == 'dca' else '일시금'
                r_label = '분기 리밸런싱' if c['rebalance'] == 'quarterly' else '매수 후 보유'
                rule_note = f"{p_label} · {r_label}" + (f" · 월 {int(cfg['monthly']):,}원 추가 납입" if cfg['monthly'] > 0 else '')
            res.update(
                id=c['id'], category='custom', label=c['name'], status='completed',
                description=rule_note, cashflowMode=cashflow_mode, weights=weights,
            )
            results.append(res)
        except InputError as e:
            results.append(dict(id=c['id'], category='custom', label=c['name'], status='insufficient', message=str(e), weights=weights, cashflowMode='initial_only'))

    # 2) Rule-based strategies
    equal_weights = {s: 1 / len(symbols) for s in symbols}
    for rule_id in cfg['rules']:
        family, label, window, description = RULE_MAP[rule_id]
        progress('evaluation', f'룰베이스 · {label} 계산 중')
        try:
            res = engine.simulate(
                dict(family=family, weights=equal_weights, window=window),
                series, fx, cfg['start'], cfg['end'], cfg['capital'],
                fee_kr=fees['fee_kr'], fee_us=fees['fee_us'], fx_fee=fees['fee_fx'], risk_free=fees['risk_free'],
            )
            res.update(
                id='rule-' + rule_id, category='rules', label='룰베이스 · ' + label, status='completed',
                description=description + (' (초기 목돈 기준 · 월 추가 납입 미적용)' if cfg['monthly'] > 0 else ''),
                cashflowMode='initial_only', weights=equal_weights,
            )
            results.append(res)
        except InputError as e:
            results.append(dict(
                id='rule-' + rule_id, category='rules', label='룰베이스 · ' + label, status='insufficient',
                message=str(e), description=description, cashflowMode='initial_only', weights=equal_weights,
            ))

    # 3) AI-proposed strategies (isolated failure: never drop custom/rules or fake AI with rules)
    if cfg['ai']:
        if ai_picked is None and ai_error is None:
            progress('ai', '선택 구간(평가 전 1년)으로 AI 전략 제안을 생성하고 있습니다.')
            try:
                candidates, training_window = _build_ai_candidates(series, fx, cfg['start'], cfg['capital'], cfg['ai']['purpose'], fees)
                selected = _select_ai_only(candidates, cfg['ai']['purpose'])
                ai_picked = {k: next(c for c in candidates if c['id'] == selected[k]) for k in ('single', 'diverse')}
                ai_block = dict(
                    status='success',
                    message='AI가 평가 시작일 이전 1년 구간의 적격 후보에서 구성을 선택했습니다.',
                    model=openai_ai.MODEL,
                    training=training_window,
                    assetDiscovery=discovery,
                    pointInTimeNote='평가 시작일 이전 1년 데이터만으로 후보를 선택했습니다.' + (' 단, 자동 종목 선정은 현재 등록된 12개 자산 목록과 모델 학습 지식의 과거 시점 편향이 남을 수 있습니다.' if discovery else ''),
                )
            except (InputError, data.DataError) as e:
                ai_block.update(status='insufficient', message='AI 선택 구간(평가 전 1년) 자료 부족: ' + str(e), model=openai_ai.MODEL)
                ai_error = ai_block['message']
            except openai_ai.AIError as e:
                ai_block.update(status='failed', message='AI 제안 실패: ' + str(e) + ' (자동 재호출·룰베이스 대체 없음)', model=openai_ai.MODEL)
                ai_error = ai_block['message']

        if ai_picked is not None:
            for variant in cfg['ai']['variants']:
                kind, installment, label = AI_VARIANTS[variant]
                c = ai_picked[kind]
                progress('evaluation', label + ' 계산 중')
                try:
                    sched = months_schedule(cfg['start'], cfg['end'], cfg['capital'], cfg['monthly'], installment)
                    res = engine.simulate(
                        dict(family='allocation', weights=c['weights']),
                        series, fx, cfg['start'], cfg['end'], cfg['capital'],
                        fee_kr=fees['fee_kr'], fee_us=fees['fee_us'], fx_fee=fees['fee_fx'], risk_free=fees['risk_free'],
                        schedule=sched,
                    )
                    desc = ('초기자금 월별 균등 분할' if installment else '초기자금 일시금 매수') + (f" · 월 {int(cfg['monthly']):,}원 추가 납입" if cfg['monthly'] > 0 else '')
                    res.update(
                        id='ai-' + variant, category='ai', label=label, status='completed',
                        description=desc, weights=c['weights'], selection=c, installment=installment,
                        cashflowMode='with_monthly' if cfg['monthly'] > 0 else ('dca_initial' if installment else 'initial_only'),
                    )
                    results.append(res)
                except InputError as e:
                    results.append(dict(id='ai-' + variant, category='ai', label=label, status='insufficient', message=str(e), weights=c['weights']))
        else:
            fail_status = ai_block['status'] if ai_block['status'] in ('failed', 'insufficient') else 'failed'
            for variant in cfg['ai']['variants']:
                _, _, label = AI_VARIANTS[variant]
                results.append(dict(
                    id='ai-' + variant, category='ai', label=label, status=fail_status,
                    message=ai_error or ai_block['message'],
                ))

    completed = [r for r in results if r['status'] == 'completed']
    modes_present = {r.get('cashflowMode') for r in completed}
    mixed_cashflow = len(modes_present) > 1
    fairness = dict(
        engineVersion=engine.ENGINE_VERSION,
        samePeriod=f"{cfg['start']} ~ {cfg['end']}",
        sameFees=dict(feeKR=cfg['feeKR'], feeUS=cfg['feeUS'], feeFX=cfg['feeFX'], riskFree=cfg['riskFree']),
        mixedCashflow=mixed_cashflow,
        primaryMetric='twr' if mixed_cashflow else 'return',
        note=(
            '일부 전략은 월 추가 납입·분할매수가 적용되고 일부는 초기 목돈 기준입니다. 단순 수익률 대신 납입 시점을 보정한 시간가중수익률(TWR)로 비교하세요.'
            if mixed_cashflow
            else '모든 완료 전략이 동일한 기간·가격·환율·비용·납입 조건으로 공통 백테스트 엔진에서 계산되었습니다.'
        ),
    )

    overall = (
        'completed' if len(completed) == len(results)
        else ('partial' if completed else 'failed')
    )
    stored_cfg = dict(
        kind='hub', mode='live', start=str(cfg['start']), end=str(cfg['end']),
        capital=cfg['capital'], monthly=cfg['monthly'],
        feeKR=cfg['feeKR'], feeUS=cfg['feeUS'], feeFX=cfg['feeFX'], riskFree=cfg['riskFree'],
        symbols=symbols,
        strategies=dict(
            custom=cfg['custom'],
            rules=cfg['rules'],
            ai={k: v for k, v in cfg['ai'].items() if k != 'prepared'} if cfg['ai'] else {'enabled': False},
        ),
    )
    out = dict(
        kind='hub', version=VERSION, status=overall,
        createdAt=datetime.now(timezone.utc).isoformat(),
        config=stored_cfg, results=results, ai=ai_block, fairness=fairness,
        data=checks, usage=openai_ai.usage(),
        inputHash=validation.series_fingerprint(series, fx),
        limitations=[
            f'모든 완료 전략은 공통 백테스트 엔진({engine.ENGINE_VERSION} · 수정종가 · 원화 평가 · 신호 이후 다음 종가 체결 · 달력일 365 연환산)으로 계산했습니다.',
            '세금·슬리피지·현금 이자·실제 결제 지연은 제외합니다. 미국 자산 매도대금은 달러 현금으로 남아 환율 변동에 노출됩니다.',
            '전략별 매매 규칙(보유·분기/밴드/정기 리밸런싱·SMA·모멘텀·역변동성)과 납입 일정 차이를 함께 확인하세요.',
            '현재 상장 종목 사용에 따른 생존편향과 사후 기간 선택 편향이 남습니다. 과거 성과는 미래 수익을 보장하지 않습니다.',
        ],
    )
    if completed:
        out['review'] = backtest_review.review({**out, 'results': completed})
    ident = hashlib.sha256(json.dumps([owner_id, out], sort_keys=True, allow_nan=False).encode()).hexdigest()[:20]
    out['id'] = ident
    with data.LOCK, data.connection() as con:
        recommendations.ensure_research_schema(con)
        con.execute(
            'INSERT OR REPLACE INTO research_runs(id,created,payload,owner_id) VALUES(?,?,?,?)',
            (ident, out['createdAt'], json.dumps(out, ensure_ascii=False, allow_nan=False), owner_id),
        )
    lab.snapshot_save(ident, owner_id, [series, fx])
    return out
