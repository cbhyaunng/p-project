"""Event-driven, KRW-valued fractional total-return backtester.

Adjusted units are virtual, NOT historical shares. Dividends must never be
added to these series again. No third-party dependency is needed by the kernel.
"""
from __future__ import annotations
from datetime import datetime, date, timedelta, timezone
from bisect import bisect_right
import math
import statistics

UTC = timezone.utc


class InputError(ValueError):
    pass


def number(value, label, low, high):
    if isinstance(value, bool):
        raise InputError(f'{label}에 올바른 숫자를 입력해 주세요.')
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise InputError(f'{label}에 올바른 숫자를 입력해 주세요.')
    if not math.isfinite(n) or not low <= n <= high:
        raise InputError(f'{label}은 {low:g}~{high:g} 범위여야 합니다.')
    return n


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


def timestamp(d):
    return int(datetime.combine(d, datetime.min.time(), UTC).timestamp())


def run_strategy(config, portfolio, series, fx_bars, dca=False, rebalance=False):
    start, end = config['start'], config['end']
    t0, t1 = timestamp(start), timestamp(end+timedelta(days=1))
    assets = portfolio['assets']
    symbols = [a['symbol'] for a in assets]
    weights = {a['symbol']: a['weight']/100 for a in assets}
    units = {s: 0.0 for s in symbols}
    prices = {}
    cash = {'KRW': config['capital'], 'USD': 0.0}
    reserved = config['capital'] if dca else 0.0
    fx = None
    trades, valuations = [], []
    trade_cost, fx_cost = 0.0, 0.0
    pending_buys, pending_sells = {}, {}
    rebalance_targets = None
    events = {}
    trade_times = {}
    for s in symbols:
        trade_times[s] = []
        for b in series[s]['bars']:
            if b['ts'] <= t0:
                prices[s] = b['price']
            elif b['ts'] < t1:
                events.setdefault(b['ts'], []).append(('price', s, b['price']))
                trade_times[s].append(b['ts'])
    for b in fx_bars:
        if b['ts'] <= t0:
            fx = b['price']
        elif b['ts'] < t1:
            events.setdefault(b['ts'], []).append(('fx', None, b['price']))
    needs_fx = any(series[s]['currency'] == 'USD' for s in symbols)
    if needs_fx and fx is None:
        raise InputError('시작 시점 이전의 환율 데이터가 필요합니다.')
    fx = fx or 1.0
    for s in symbols:
        if s not in prices or not trade_times[s]:
            raise InputError(f'{s}: 시작 시점의 평가가격 또는 기간 내 거래 데이터가 없습니다.')
    for offset in range((end-start).days+2):
        ts = t0+offset*86400
        events.setdefault(ts, []).append(('day', None, None))
    purchase_dates = [start]
    if dca:
        for n in range(1, config['months']):
            m = start.year*12+start.month-1+n
            purchase_dates.append(date(m//12, m % 12+1, 1))
    purchase_times = {timestamp(d) for d in purchase_dates}
    for pt in purchase_times:
        for s in symbols:
            if bisect_right(trade_times[s], pt) == len(trade_times[s]):
                raise InputError(f'{s}: 마지막 분할매수를 실행할 거래일이 기간 안에 없습니다.')

    def money():
        return cash['KRW']+cash['USD']*fx

    def value(s):
        return units[s]*prices[s]*(fx if series[s]['currency']=='USD' else 1)

    def total():
        return money()+sum(value(s) for s in symbols)

    def record(ts, s, side, qty, amount, fee, exchange_fee=0):
        trades.append({'timestamp': ts, 'date': datetime.fromtimestamp(ts, UTC).isoformat(),
                       'symbol':s, 'name':series[s]['name'] if s in series else '원/달러 환전',
                       'side':side, 'units':qty, 'price':prices.get(s),
                       'currency':series[s]['currency'] if s in series else 'KRW',
                       'amountKRW':amount, 'feeKRW':fee, 'fxFeeKRW':exchange_fee,
                       'fx':fx, 'cashKRW':cash['KRW'], 'cashUSD':cash['USD']})

    def buy(s, budget, ts):
        nonlocal fx_cost, trade_cost
        locked = sum(pending_buys.values())
        budget = max(0, min(budget, money()-reserved-locked))
        if budget < 1e-6:
            return
        usd = series[s]['currency']=='USD'
        rate = config['fee_us'] if usd else config['fee_kr']
        convfee = 0.0
        if usd:
            existing = min(cash['USD'], budget/fx)
            remaining = max(0, budget-existing*fx)
            spent_krw = min(max(0, cash['KRW']-reserved), remaining)
            acquired = spent_krw/(1+config['fx_fee'])/fx
            convfee = spent_krw-acquired*fx
            cash['KRW'] -= spent_krw
            cash['USD'] += acquired
            amount = existing+acquired
            cash['USD'] -= amount
            qty = amount/(prices[s]*(1+rate))
            fee = qty*prices[s]*rate*fx
        else:
            available_krw = max(0, cash['KRW']-reserved-locked)
            needed = max(0, budget-available_krw)
            sold_usd = min(cash['USD'], needed/(fx*(1-config['fx_fee'])))
            convfee = sold_usd*fx*config['fx_fee']
            cash['USD'] -= sold_usd
            cash['KRW'] += sold_usd*fx-convfee
            amount = min(budget, max(0, cash['KRW']-reserved-locked))
            cash['KRW'] -= amount
            qty = amount/(prices[s]*(1+rate))
            fee = qty*prices[s]*rate
        fx_cost += convfee
        trade_cost += fee
        units[s] += qty
        record(ts,s,'매수',qty,qty*prices[s]*(fx if usd else 1),fee,convfee)

    def sell(s, qty, ts):
        nonlocal trade_cost
        qty = min(units[s], max(0,qty))
        usd = series[s]['currency']=='USD'
        gross = qty*prices[s]
        fee = gross*(config['fee_us'] if usd else config['fee_kr'])
        cash['USD' if usd else 'KRW'] += gross-fee
        units[s] -= qty
        trade_cost += fee*(fx if usd else 1)
        if qty > 1e-12:
            record(ts,s,'매도',qty,gross*(fx if usd else 1),fee*(fx if usd else 1))

    def schedule_rebalance(ts):
        nonlocal rebalance_targets
        # Require a sell session and a subsequent buy session for every asset.
        next_sells = []
        for s in symbols:
            i = bisect_right(trade_times[s],ts)
            if i == len(trade_times[s]): return
            next_sells.append(trade_times[s][i])
        last_sell = max(next_sells)
        if any(bisect_right(trade_times[s],last_sell)==len(trade_times[s]) for s in symbols):
            return
        invested_total = total()-reserved
        rebalance_targets = {s:invested_total*weights[s] for s in symbols}
        for s in symbols:
            excess = value(s)-rebalance_targets[s]
            if excess > .01:
                pending_sells[s] = excess/(prices[s]*(fx if series[s]['currency']=='USD' else 1))
        if not pending_sells:
            schedule_rebalance_buys()

    def schedule_rebalance_buys():
        nonlocal rebalance_targets
        available = max(0,money()-reserved)
        deficits = {s:max(0,rebalance_targets[s]-value(s)) for s in symbols}
        gap = sum(deficits.values())
        if gap > 0:
            for s,d in deficits.items():
                if d > .01: pending_buys[s] = min(1,available/gap)*d
        rebalance_targets = None

    deferred_rebalance = False
    for ts in sorted(events):
        day_event = False
        for kind,s,p in sorted(events[ts],key=lambda e: {'fx':0,'price':1,'day':2}[e[0]]):
            if kind == 'fx':
                fx = p
            elif kind == 'price':
                prices[s] = p
                was_sell = s in pending_sells
                if was_sell:
                    sell(s,pending_sells.pop(s),ts)
                elif s in pending_buys:
                    buy(s,pending_buys.pop(s),ts)
            else:
                day_event = True
        # Do not let a same-timestamp asset buy with proceeds from another
        # asset's close. Buy orders become eligible at a strictly later event.
        if not pending_sells and rebalance_targets is not None:
            schedule_rebalance_buys()
        if day_event:
            valuations.append({'date':datetime.fromtimestamp(ts,UTC).date().isoformat(),
                               'value':total(), 'cash':money(), 'reserved':reserved,
                               'cashKRW':cash['KRW'],'cashUSD':cash['USD'],'fx':fx})
            if ts == t1: continue
            dt = datetime.fromtimestamp(ts,UTC).date()
            if ts in purchase_times:
                tranche = config['capital']/(config['months'] if dca else 1)
                if dca: reserved = max(0,reserved-tranche)
                for s in symbols: pending_buys[s] = pending_buys.get(s,0)+tranche*weights[s]
            if rebalance and ts > t0 and dt.day==1 and dt.month in (1,4,7,10):
                deferred_rebalance = True
            if deferred_rebalance and not pending_buys and not pending_sells:
                schedule_rebalance(ts)
                deferred_rebalance = False
        if min(cash.values()) < -0.0001 or money()+.01 < reserved:
            raise AssertionError('Cash accounting invariant violated')
    peak = config['capital']
    for point in valuations:
        peak = max(peak,point['value'])
        point['drawdown'] = point['value']/peak-1
    returns = [b['value']/a['value']-1 for a,b in zip(valuations,valuations[1:])]
    final = valuations[-1]['value']
    month_ends = {}
    for p in valuations:
        # A midnight valuation closes the previous UTC day.
        d = (date.fromisoformat(p['date'])-timedelta(days=1)).isoformat()[:7]
        if p is not valuations[0]: month_ends[d] = p['value']
    previous = config['capital']
    monthly = []
    for m,v in month_ends.items():
        monthly.append({'month':m,'return':v/previous-1})
        previous = v
    metrics = {'final':final,'profit':final-config['capital'],
               'return':final/config['capital']-1,
               'mdd':min(p['drawdown'] for p in valuations),
               'volatility':statistics.stdev(returns)*math.sqrt(365) if len(returns)>1 else None,
               'cagr':(final/config['capital'])**(365/(end-start+timedelta(days=1)).days)-1,
               'tradeCost':trade_cost,'fxCost':fx_cost,'trades':len(trades),
               'cashKRW':cash['KRW'],'cashUSD':cash['USD']}
    return {'metrics':metrics,'points':valuations,'monthly':monthly,'trades':trades,
            'holdings':[{'symbol':s,'name':series[s]['name'],'currency':series[s]['currency'],
                         'units':units[s],'value':value(s),'weight':value(s)/final*100} for s in symbols],
            'dca':dca,'rebalance':rebalance}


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
