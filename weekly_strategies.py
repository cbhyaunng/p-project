"""Long-only weekly policies. Inputs are observations available by the decision time."""
import math
import statistics
from bisect import bisect_right
from collections import defaultdict

from backtest_types import InputError

LABELS = dict(regime='시장 국면 전환', vol_target='변동성 타기팅',
              dual='듀얼 모멘텀', ensemble='기술적 지표 앙상블', bollinger='볼린저밴드 평균회귀')


def portfolio_history(series, fx):
    """Equal-weight KRW basket. Carry the previous close across individual holidays."""
    updates = defaultdict(dict)
    for s, item in series.items():
        for b in item['bars']:
            updates[b['ts']][s] = b['price']
    usd = {s for s, item in series.items() if item['currency'] == 'USD'}
    if usd:
        for b in fx:
            updates[b['ts']][None] = b['price']
    latest, history = {}, {}
    for ts, changes in sorted(updates.items()):
        latest.update(changes)
        if (usd and None not in latest) or not series.keys() <= latest.keys():
            continue
        # Ignore FX-only days, but include a later FX fix on a trading day.
        day = ts // 86400
        if day in history or changes.keys() & series.keys():
            history[day] = (ts, [latest[s] * (latest[None] if s in usd else 1) for s in series])
    return [((day+1)*86400, values) for day,(_,values) in history.items()]


def basket_vol(history, t):
    end = bisect_right(history, t, key=lambda row: row[0])
    if end < 21:
        raise InputError('변동성 타기팅에 판단 시점 이전 원화 평가 자료 21일이 필요합니다.')
    prices = [p for _, p in history[end-21:end]]
    returns = [statistics.mean(y/x-1 for x,y in zip(a,b)) for a,b in zip(prices,prices[1:])]
    return statistics.pstdev(returns) * math.sqrt(252)


def target(vol):
    return min(1., .15/vol) if vol > 0 else 1.


def ema(values, n):
    avg = values[0]
    for value in values[1:]:
        avg += (value-avg)*2/(n+1)
        yield avg


def features(bars, t, base):
    end = bisect_right(bars, t, key=lambda b:b['ts'])
    prices = [b['price'] for b in bars[max(0,end-120):end]]
    mid = statistics.mean(prices[-20:])
    width = 2 * statistics.pstdev(prices[-20:])
    macd = [a-b for a,b in zip(ema(prices,12),ema(prices,26))]
    signal = list(ema(macd,9))[-1]
    return dict(base, mid=mid, lower=mid-width, upper=mid+width,
                macdGap=macd[-1]-signal, momentum=prices[-1]/prices[-61]-1,
                annual=base['vol20']*math.sqrt(252)/100)


def band(x):
    if x['upper'] == x['lower']:
        return 0
    return int(x['price'] <= x['lower']) - int(x['price'] >= x['upper'])


def reversion(x, old):
    edge = band(x)
    if edge:
        return (1., '하단 매수') if edge > 0 else (0., '상단 청산')
    if old == 1 and x['price'] >= x['mid']:
        return .5, '중심선 회복 · 절반 축소'
    return old, '기존 단계 유지'


def ensemble(x):
    def sign(v):
        return int(v>0)-int(v<0)
    votes = [int(x['rsi']<=30)-int(x['rsi']>=70), sign(x['macdGap']),
             sign(x['spread']), band(x), sign(x['r20'])]
    score = sum(votes)
    fraction = next(w for cutoff,w in [(4,1),(2,.8),(0,.5),(-2,.3),(-4,.1),(-5,0)] if score>=cutoff)
    note = ' '.join(f'{name}{v:+d}' for name,v in zip(('RSI','MACD','이평','밴드','모멘텀'),votes))
    return fraction, f'{score:+d}점 ({note})'


def regime(x, old):
    if x['annual'] >= .35:
        return target(x['annual']), f"고변동성 {x['annual']:.1%} · 위험 축소"
    if abs(x['spread']) <= .02*x['sma60']:
        fraction, action = reversion(x,old)
        return fraction, '횡보 · '+action
    if x['spread']>0 and x['price']>x['sma60']:
        return (1., '상승 · 20일 모멘텀 양수') if x['r20']>0 else (0., '상승 · 모멘텀 약화')
    if x['spread']<0 and x['price']<x['sma60']:
        return .2, '하락 · 80% 현금'
    return .5, '혼조 · 절반 투자'


def decide(name, inputs, states, volatility=None):
    n = len(inputs)
    if name == 'vol_target':
        exposure = target(volatility)
        weights = dict.fromkeys(inputs,exposure/n)
        note = f'원화 동일비중 바스켓 연환산 변동성 {volatility:.1%} · 목표 15% · 총 투자 {exposure:.1%}'
    elif name == 'dual':
        rank = sorted(inputs,key=lambda s:(-inputs[s]['momentum'],s))
        winners = {s for s in rank[:2] if inputs[s]['momentum']>0}
        weights = {s:1/min(2,n) if s in winners else 0 for s in inputs}
        note = '60거래일 수익률 순위 · '+' / '.join(
            f"{s} {inputs[s]['momentum']:+.1%} → {weights[s]:.0%}" for s in rank)
    else:
        weights, reasons = {}, []
        for s,x in inputs.items():
            if name == 'ensemble':
                fraction, info = ensemble(x)
            elif name == 'bollinger':
                fraction, info = reversion(x,states[s])
            elif name == 'regime':
                fraction, info = regime(x,states[s])
            else:
                raise InputError('알 수 없는 주간 전략입니다.')
            states[s] = fraction
            weights[s] = fraction/n
            reasons.append(f'{s} {info} → {weights[s]:.1%}')
        note = ' / '.join(reasons)
    cash = max(0.,1-sum(weights.values()))
    return weights, dict(reason=f'{note} · 목표 현금 {cash:.1%}')
