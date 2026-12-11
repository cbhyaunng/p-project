"""Event-driven, KRW-valued fractional total-return backtester.

Adjusted units are virtual, NOT historical shares. Dividends must never be
added to these series again. No third-party dependency is needed by the kernel.
"""
from __future__ import annotations
from datetime import datetime, date, timedelta, timezone
from backtest_types import InputError, number, timestamp

UTC = timezone.utc


def validate_request(raw):
    try:
        start, end = date.fromisoformat(raw['start']), date.fromisoformat(raw['end'])
    except (ValueError, KeyError, TypeError):
        raise InputError('시작일과 종료일을 확인해 주세요.')
    if start >= end or (end-start).days > 365*31:
        raise InputError('종료일은 시작일 이후여야 하며 최대 30년을 비교할 수 있습니다.')
    if end > date.today():
        raise InputError('미래 날짜의 실제 투자 결과는 계산할 수 없습니다.')
    capital = number(raw.get('capital'), '투자 예산', 10000, 1e12)
    months = number(raw.get('months', 12), '분할 횟수', 1, 120)
    if months != int(months):
        raise InputError('분할 횟수는 정수여야 합니다.')
    months = int(months)
    last_month = start.year*12+start.month-1+months-1
    if date(last_month//12, last_month % 12+1, 1) > end:
        raise InputError('투자 기간 안에 모든 분할매수 회차가 들어가야 합니다.')
    portfolios = raw.get('portfolios', [])
    if not isinstance(portfolios, list) or not 1 <= len(portfolios) <= 2:
        raise InputError('포트폴리오는 1~2개 구성할 수 있습니다.')
    for p in portfolios:
        if not isinstance(p, dict):
            raise InputError('포트폴리오 형식이 올바르지 않습니다.')
        assets = p.get('assets', [])
        if not isinstance(assets, list) or not 1 <= len(assets) <= 5:
            raise InputError('포트폴리오마다 1~5개 자산을 선택해 주세요.')
        seen = set()
        for a in assets:
            if not isinstance(a, dict) or not isinstance(a.get('symbol'), str):
                raise InputError('종목 코드가 필요합니다.')
            if a['symbol'] in seen:
                raise InputError('같은 포트폴리오에 중복된 종목이 있습니다.')
            seen.add(a['symbol'])
            a['weight'] = number(a.get('weight'), '투자 비중', 0.01, 100)
        if abs(sum(a['weight'] for a in assets)-100) > .001:
            raise InputError(f"{p.get('name', '포트폴리오')}의 비중 합계를 100%로 맞춰 주세요.")
    return dict(start=start, end=end, capital=capital, months=months,
                fee_kr=number(raw.get('feeKR', .015), '한국 거래비용', 0, 5)/100,
                fee_us=number(raw.get('feeUS', .05), '미국 거래비용', 0, 5)/100,
                fx_fee=number(raw.get('feeFX', .1), '환전비용', 0, 5)/100,
                portfolios=portfolios)


def run_strategy(config, portfolio, series, fx_bars, dca=False, rebalance=False):
    """Translate the legacy A/B contract into the common engine schedule."""
    from backtest_engine import simulate
    start = config['start']
    dates = [start]
    if dca:
        for n in range(1, config['months']):
            month = start.year*12+start.month-1+n
            dates.append(date(month//12, month%12+1, 1))
    schedule = [dict(date=str(day), deposit=config['capital'] if i==0 else 0,
                     initialPurchase=config['capital']/len(dates)) for i, day in enumerate(dates)]
    result = simulate(dict(family='quarterly' if rebalance else 'allocation',
                           weights={a['symbol']:a['weight']/100 for a in portfolio['assets']}),
                      series, fx_bars, start, config['end'], config['capital'],
                      fee_kr=config['fee_kr'], fee_us=config['fee_us'], fx_fee=config['fx_fee'],
                      schedule=schedule, require_all_purchases=True)
    result.update(dca=dca, rebalance=rebalance)
    return result


def backtest(raw, series, fx_bars):
    cfg = validate_request(raw)
    results = []
    variants = [(False,False,'일시금'),(True,False,'분할매수'),
                (False,True,'일시금 · 분기 리밸런싱'),(True,True,'분할매수 · 분기 리밸런싱')]
    for idx,p in enumerate(cfg['portfolios']):
        for n,(dca,rebalance,label) in enumerate(variants):
            if rebalance and len(p['assets'])==1: continue
            r = run_strategy(cfg,p,series,fx_bars,dca,rebalance)
            r.update(id=f'{idx}-{n}',portfolio=idx,name=p.get('name',f'포트폴리오 {idx+1}'),label=label)
            results.append(r)
    return results
