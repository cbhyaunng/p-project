"""V2 deterministic strategy engine. No LLM-generated code is executed."""
from bisect import bisect_right
from collections import deque
from datetime import date, datetime, timedelta, timezone
import math
import statistics
from engine import InputError, timestamp

DAY = 86400


def metrics(points, capital, trades, rebalances=0, risk_free=0):
    peak = capital
    for p in points:
        peak = max(peak, p['value'])
        p['drawdown'] = p['value']/peak-1
    returns = [b['value']/a['value']-1 for a,b in zip(points, points[1:])]
    sd = statistics.stdev(returns) if len(returns)>1 else 0
    daily_rf = (1+risk_free)**(1/365)-1
    final = points[-1]['value']
    days = len(points)-1
    return dict(final=final, profit=final-capital, **{'return': final/capital-1},
                cagr=(final/capital)**(365/days)-1,
                mdd=min(p['drawdown'] for p in points), volatility=sd*math.sqrt(365),
                sharpe=(statistics.mean(returns)-daily_rf)/sd*math.sqrt(365) if sd>1e-12 else None,
                tradeCost=sum(t['feeKRW'] for t in trades), fxCost=sum(t['fxFeeKRW'] for t in trades),
                trades=len(trades), rebalances=rebalances,
                cashKRW=points[-1]['cashKRW'],cashUSD=points[-1]['cashUSD'])


def simulate(candidate, series, fx_bars, start, end, capital, fee_kr=0, fee_us=0, fx_fee=0, risk_free=0):
    """Signals observe a close; eligible orders execute strictly after that close.

    Timing portfolios use independent cash sleeves. Band portfolios pool cash.
    All timestamps are UTC seconds and evaluation is daily UTC midnight.
    """
    t0,t1=timestamp(start),timestamp(end+timedelta(days=1))
    weights=candidate['weights'];symbols=list(weights)
    family=candidate['family'];window=candidate.get('window',0);band=candidate.get('band',0)
    if family not in ('allocation','timing','band','baseline'):
        raise InputError('알 수 없는 전략 유형입니다.')
    if abs(sum(weights.values())-1)>1e-8 or any(w<=0 for w in weights.values()):
        raise InputError('목표 비중이 올바르지 않습니다.')
    if family=='timing' and (not isinstance(window,int) or window<2):raise InputError('SMA 기간 오류')
    if family=='band' and not 0<band<1:raise InputError('밴드 범위 오류')
    units={s:0.0 for s in symbols};prices={};hist={s:deque(maxlen=window or 1) for s in symbols}
    # Each timing asset owns its initial budget and all its later proceeds.
    cash={s:{'KRW':capital*weights[s],'USD':0.0} for s in symbols} if family=='timing' else {'pool':{'KRW':capital,'USD':0.0}}
    account=lambda s:cash[s if family=='timing' else 'pool']
    fx=None;events={};times={s:[] for s in symbols};orders={};trades=[];points=[];signals=[]
    target=None;rebalances=0
    def event(t,kind,s=None,p=None):events.setdefault(t,[]).append((kind,s,p))
    for s in symbols:
        for b in series[s]['bars']:
            if b['ts']<=t0:prices[s]=b['price'];hist[s].append(b['price'])
            elif b['ts']<t1:event(b['ts'],'price',s,b['price']);times[s].append(b['ts'])
        if s not in prices or not times[s]:raise InputError(f'{s}: 시작 이전·기간 내 가격이 필요합니다.')
        if family=='timing' and len(hist[s])<window:raise InputError(f'{s}: SMA {window}거래일 준비 데이터가 부족합니다.')
    for b in fx_bars:
        if b['ts']<=t0:fx=b['price']
        elif b['ts']<t1:event(b['ts'],'fx',p=b['price'])
    if any(series[s]['currency']=='USD' for s in symbols) and fx is None:raise InputError('시작 이전 환율이 필요합니다.')
    fx=fx or 1
    for t in range(t0,t1+1,DAY):event(t,'day')
    def cash_value():return sum(a['KRW']+a['USD']*fx for a in cash.values())
    def value(s):return units[s]*prices[s]*(fx if series[s]['currency']=='USD' else 1)
    def total():return cash_value()+sum(value(s) for s in symbols)
    def log(t,s,side,q,gross,fee,exchange,signal):
        a=account(s)
        trades.append(dict(timestamp=t,date=datetime.fromtimestamp(t,timezone.utc).isoformat(),symbol=s,
                           name=series[s]['name'],side=side,units=q,price=prices[s],currency=series[s]['currency'],
                           amountKRW=gross,feeKRW=fee,fxFeeKRW=exchange,fx=fx,cashKRW=a['KRW'],cashUSD=a['USD'],
                           signalAt=datetime.fromtimestamp(signal,timezone.utc).isoformat()))
    def buy(s,budget,t,signal):
        a=account(s);usd=series[s]['currency']=='USD'
        budget=max(0,min(budget,a['KRW']+a['USD']*fx));exchange=0
        if budget<1e-8:return
        if usd:
            existing=min(a['USD'],budget/fx)
            spend=min(a['KRW'],max(0,budget-existing*fx))
            acquired=spend/(1+fx_fee)/fx
            exchange=spend-acquired*fx;a['KRW']-=spend
            amount=existing+acquired;a['USD']-=existing
            qty=amount/(prices[s]*(1+fee_us));fee=qty*prices[s]*fee_us*fx
        else:
            need=max(0,budget-a['KRW'])
            sold=min(a['USD'],need/(fx*(1-fx_fee)))
            exchange=sold*fx*fx_fee;a['USD']-=sold;a['KRW']+=sold*fx-exchange
            amount=min(budget,a['KRW']);a['KRW']-=amount
            qty=amount/(prices[s]*(1+fee_kr));fee=qty*prices[s]*fee_kr
        units[s]+=qty;log(t,s,'매수',qty,qty*prices[s]*(fx if usd else 1),fee,exchange,signal)
    def sell(s,qty,t,signal):
        a=account(s);qty=min(qty,units[s]);usd=series[s]['currency']=='USD'
        gross=qty*prices[s];fee=gross*(fee_us if usd else fee_kr)
        a['USD' if usd else 'KRW']+=gross-fee;units[s]-=qty
        if qty>1e-12:log(t,s,'매도',qty,gross*(fx if usd else 1),fee*(fx if usd else 1),0,signal)
    def timing_signal(s,t):
        average=sum(hist[s])/window
        if prices[s]>average and units[s]<1e-12:
            a=account(s);orders[s]=('buy',a['KRW']+a['USD']*fx,t)
            signals.append(dict(symbol=s,timestamp=t,action='매수',sma=average))
        elif prices[s]<average and units[s]>1e-12:
            orders[s]=('sell',units[s],t)
            signals.append(dict(symbol=s,timestamp=t,action='매도',sma=average))
    def schedule_buys(t):
        nonlocal target
        deficits={s:max(0,target[s]-value(s)) for s in symbols}
        gap=sum(deficits.values());available=cash_value()
        for s,amount in deficits.items():
            if amount>.01:orders[s]=('buy',amount*min(1,available/gap),t)
        target=None
    for t in sorted(events):
        day=False
        for kind,s,p in sorted(events[t],key=lambda e:{'fx':0,'price':1,'day':2}[e[0]]):
            if kind=='fx':fx=p
            elif kind=='price':
                prices[s]=p;hist[s].append(p)
                if s in orders and t>orders[s][2]:
                    action,amount,signal=orders.pop(s)
                    if action=='buy':
                        # Leave other pending allocations available even when FX moves.
                        locked=sum(x[1] for x in orders.values() if x[0]=='buy') if family!='timing' else 0
                        buy(s,min(amount,max(0,cash_value()-locked)),t,signal)
                    else:sell(s,amount,t,signal)
                if family=='timing' and s not in orders and bisect_right(times[s],t)<len(times[s]):timing_signal(s,t)
            else:day=True
        if target is not None and not any(x[0]=='sell' for x in orders.values()):schedule_buys(t)
        if day:
            v=total()
            points.append(dict(date=datetime.fromtimestamp(t,timezone.utc).date().isoformat(),value=v,cash=cash_value(),
                               cashKRW=sum(a['KRW'] for a in cash.values()),cashUSD=sum(a['USD'] for a in cash.values()),fx=fx,
                               weights={s:value(s)/v*100 for s in symbols}))
            if t==t1:continue
            if t==t0:
                for s in symbols:
                    if family=='timing':timing_signal(s,t)
                    else:orders[s]=('buy',capital*weights[s],t)
            elif family=='band' and not orders and target is None and any(abs(value(s)/v-weights[s])>band+1e-12 for s in symbols):
                upcoming=[next((x for x in times[s] if x>t),None) for s in symbols]
                if all(upcoming) and all(any(x>max(upcoming) for x in times[s]) for s in symbols):
                    target={s:v*weights[s] for s in symbols};rebalances+=1
                    for s in symbols:
                        excess=value(s)-target[s]
                        if excess>.01:orders[s]=('sell',excess/(prices[s]*(fx if series[s]['currency']=='USD' else 1)),t)
                    if not orders:schedule_buys(t)
        if any(min(a.values()) < -1e-5 for a in cash.values()):raise AssertionError('Negative cash')
    m=metrics(points,capital,trades,rebalances,risk_free)
    month_ends={}
    for p in points[1:]:month_ends[(date.fromisoformat(p['date'])-timedelta(days=1)).isoformat()[:7]]=p['value']
    previous=capital;monthly=[]
    for month,v in month_ends.items():monthly.append({'month':month,'return':v/previous-1});previous=v
    return dict(metrics=m,points=points,trades=trades,signals=signals,monthly=monthly,
                holdings=[dict(symbol=s,name=series[s]['name'],currency=series[s]['currency'],units=units[s],value=value(s)) for s in symbols])
