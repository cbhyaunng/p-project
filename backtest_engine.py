"""Single event-driven backtest kernel for all Finvestige strategies.

KRW valuation, adjusted fractional units, next-close execution, calendar-day
returns (365 annualization). No network access or LLM-generated code execution.
"""
from bisect import bisect_right
from collections import deque
from datetime import date, datetime, timedelta, timezone
import math
import statistics
from backtest_types import InputError, timestamp

ENGINE_VERSION = "unified-1.2"

DAY = 86400


def metrics(points, capital, trades, rebalances=0, risk_free=0):
    """External deposits occur at the valuation instant, after prior P&L.

    Cash-flow-adjusted NAV drives returns, drawdown and annualized statistics.
    Deposits never count as investment profit; uninvested capital stays in NAV.
    """
    nav = peak = 1.0
    previous = capital
    returns = []
    for i, point in enumerate(points):
        if i:
            flow = point.get('flow', 0)
            ret = (point['value'] - flow) / previous - 1
            returns.append(ret)
            nav *= 1 + ret
        peak = max(peak, nav)
        point['nav'] = nav
        point['drawdown'] = nav / peak - 1
        previous = point['value']
    sd = statistics.stdev(returns) if len(returns) > 1 else 0
    daily_rf = (1 + risk_free) ** (1 / 365) - 1
    final = points[-1]['value']
    contributed = points[-1].get('contributed', capital)
    trade_cost = sum(t['feeKRW'] for t in trades)
    fx_cost = sum(t['fxFeeKRW'] for t in trades)
    return dict(final=final, contributed=contributed, profit=final-contributed,
                simpleReturn=(final-contributed)/contributed, twr=nav-1,
                **{'return': nav-1}, cagr=nav**(365/(len(points)-1))-1,
                mdd=min(p['drawdown'] for p in points), volatility=sd*math.sqrt(365),
                sharpe=(statistics.mean(returns)-daily_rf)/sd*math.sqrt(365) if sd>1e-12 else None,
                tradeCost=trade_cost, fxCost=fx_cost, cost=trade_cost+fx_cost,
                trades=len(trades), rebalances=rebalances,
                cashKRW=points[-1]['cashKRW'], cashUSD=points[-1]['cashUSD'])


def monthly_returns(points):
    ends = {}
    for point in points[1:]:
        month = (date.fromisoformat(point['date'])-timedelta(days=1)).isoformat()[:7]
        ends[month] = point['nav']
    previous = 1.0
    result = []
    for month, nav in ends.items():
        result.append(dict(month=month, **{'return': nav/previous-1}))
        previous = nav
    return result


def purchase_plan(rows, start, end, capital):
    """Validate explicit cash-flow and initial-capital release schedules."""
    plan = {}
    for row in rows:
        try:
            day = date.fromisoformat(row['date'])
            deposit = row['deposit']
            purchase = row['initialPurchase']
        except (KeyError, TypeError, ValueError):
            raise InputError('납입·매수 일정 형식이 올바르지 않습니다.')
        if (not start <= day <= end or timestamp(day) in plan or
                any(type(x) not in (int, float) or not math.isfinite(x) or x < 0
                    for x in (deposit, purchase))):
            raise InputError('납입·매수 일정의 날짜·금액을 확인하세요.')
        plan[timestamp(day)] = dict(date=str(day), deposit=deposit, initialPurchase=purchase)
    if (timestamp(start) not in plan or plan[timestamp(start)]['deposit'] != capital or
            not math.isclose(sum(r['initialPurchase'] for r in plan.values()), capital, abs_tol=1e-6)):
        raise InputError('초기 납입금과 초기자금 매수 일정의 합계가 일치해야 합니다.')
    return dict(sorted(plan.items()))


def rule_weights(family, history, base):
    """Signals use only the rolling closes already observed at decision time."""
    if family=='monthly':return dict(base),{}
    if family=='momentum':
        values={s:xs[-1]/xs[0]-1 for s,xs in history.items()}
        best=sorted(values,key=lambda s:(-values[s],s))[0]
        return {s:float(s==best and values[best]>0) for s in base},{'momentum':values}
    if family=='inverse_vol':
        vol={s:statistics.stdev([b/a-1 for a,b in zip(xs,xs[1:])]) for s,xs in history.items()}
        inverse={s:1/max(v,.0001) for s,v in vol.items()};total=sum(inverse.values())
        return {s:v/total for s,v in inverse.items()},{'dailyVolatility':vol,'floor':.0001}
    raise InputError('지원하지 않는 배분 규칙입니다.')


def simulate(candidate, series, fx_bars, start, end, capital, fee_kr=0, fee_us=0, fx_fee=0, risk_free=0, *, schedule=None, require_all_purchases=False, policy=None):
    """Signals observe a close; eligible orders execute strictly after that close.

    Timing portfolios use independent cash sleeves. Band portfolios pool cash.
    All timestamps are UTC seconds and evaluation is daily UTC midnight.
    """
    if start > end or any(type(x) not in (int, float) or not math.isfinite(x)
                          for x in (capital, fee_kr, fee_us, fx_fee, risk_free)):
        raise InputError('기간·자금·비용 입력을 확인하세요.')
    if capital <= 0 or not all(0 <= x < 1 for x in (fee_kr, fee_us, fx_fee)) or risk_free <= -1:
        raise InputError('자금·비용·무위험 수익률 범위를 확인하세요.')
    t0,t1=timestamp(start),timestamp(end+timedelta(days=1))
    weights=candidate['weights'];symbols=list(weights)
    family=candidate['family'];window=candidate.get('window',0);band=candidate.get('band',0)
    if family not in ('allocation','timing','band','baseline','monthly','momentum','inverse_vol','quarterly','decisions'):
        raise InputError('알 수 없는 전략 유형입니다.')
    if not weights or any(type(w) not in (int,float) or not math.isfinite(w) or w<=0 for w in weights.values()) or abs(sum(weights.values())-1)>1e-8:
        raise InputError('목표 비중이 올바르지 않습니다.')
    if family=='timing' and (not isinstance(window,int) or window<2):raise InputError('SMA 기간 오류')
    if family=='band' and not 0<band<1:raise InputError('밴드 범위 오류')
    if family == 'quarterly' and schedule is None:
        schedule = [dict(date=str(start), deposit=capital, initialPurchase=capital)]
    plan = purchase_plan(schedule, start, end, capital) if schedule is not None else None
    if plan is not None and family not in ('allocation', 'baseline', 'quarterly'):
        raise InputError('납입 일정은 보유·분기 리밸런싱 전략에만 사용할 수 있습니다.')
    reserved = capital if plan and sum(r['initialPurchase'] > 0 for r in plan.values()) > 1 else 0.0
    contributed = capital
    deferred_rebalance = False
    decisions = {}
    if family == 'decisions':
        for row in candidate.get('decisions', []):
            try:
                decision_day = date.fromisoformat(row['date'])
                desired = row['weights']
            except (KeyError, TypeError, ValueError):
                raise InputError('AI 판단 일정 형식이 올바르지 않습니다.')
            t = timestamp(decision_day)
            if (not t0 <= t < t1 or t in decisions or not isinstance(desired,dict) or set(desired)!=set(symbols)
                    or any(type(w) not in (int,float) or not math.isfinite(w) or not 0<=w<=1 for w in desired.values())
                    or sum(desired.values())>1+1e-8):
                raise InputError('AI 판단 날짜·비중을 확인하세요.')
            decisions[t] = dict(desired)
        if t0 not in decisions:raise InputError('시작일의 AI 판단이 필요합니다.')
    dynamic=family in ('monthly','momentum','inverse_vol','decisions')
    if family in ('momentum','inverse_vol') and (type(window) is not int or window<2):raise InputError('관측 기간 오류')
    history_size=window+1 if family in ('momentum','inverse_vol') else window or 1
    units={s:0.0 for s in symbols};prices={};hist={s:deque(maxlen=history_size) for s in symbols}
    # Each timing asset owns its initial budget and all its later proceeds.
    cash={s:{'KRW':capital*weights[s],'USD':0.0} for s in symbols} if family=='timing' else {'pool':{'KRW':capital,'USD':0.0}}
    account=lambda s:cash[s if family=='timing' else 'pool']
    fx=None;events={};times={s:[] for s in symbols};orders={};trades=[];points=[];signals=[];ledger=[]
    target=None;rebalances=0;policy_signal=None;policy_signal_id=None
    seq_counter=0;sig_counter=0;ord_counter=0
    def next_seq():
        nonlocal seq_counter; seq_counter+=1; return seq_counter
    def next_sig():
        nonlocal sig_counter; sig_counter+=1; return f'S{sig_counter:05d}'
    def next_ord():
        nonlocal ord_counter; ord_counter+=1; return f'O{ord_counter:05d}'
    def iso_utc(ts_val):
        return datetime.fromtimestamp(ts_val,timezone.utc).isoformat()
    def record_ledger(kind,t,account_id,symbol=None,currency='KRW',units_delta=0.0,
                      cash_krw=0.0,cash_usd=0.0,price=None,fx_val=None,fee_krw=0.0,fx_fee_krw=0.0,
                      signal_id=None,order_id=None,reason=''):
        seq=next_seq()
        ledger.append(dict(
            sequence=seq,eventId=f'E{seq:06d}',signalId=signal_id,orderId=order_id,accountId=account_id,
            kind=kind,timeUTC=iso_utc(t),symbol=symbol,currency=currency,
            unitsDelta=units_delta,cashDeltaKRW=cash_krw,cashDeltaUSD=cash_usd,
            price=price,fx=fx_val,feeKRW=fee_krw,fxFeeKRW=fx_fee_krw,reason=reason,
        ))
    def event(t,kind,s=None,p=None):events.setdefault(t,[]).append((kind,s,p))
    def ordered_bars(bars):
        ordered = sorted(bars, key=lambda b: b['ts'])
        if (len({b['ts'] for b in ordered}) != len(ordered) or
                any(type(b['price']) not in (int,float) or not math.isfinite(b['price']) or b['price'] <= 0
                    or type(b['ts']) not in (int,float) or not math.isfinite(b['ts']) for b in ordered)):
            raise InputError('가격·환율은 양수이며 시각별로 유일해야 합니다.')
        return ordered
    for s in symbols:
        if s not in series or series[s]['currency'] not in ('KRW', 'USD'):
            raise InputError(f'{s}: 지원하는 가격·통화 정보가 필요합니다.')
        for b in ordered_bars(series[s]['bars']):
            if b['ts']<=t0:prices[s]=b['price'];hist[s].append(b['price'])
            elif b['ts']<t1:event(b['ts'],'price',s,b['price']);times[s].append(b['ts'])
        if s not in prices or not times[s]:raise InputError(f'{s}: 시작 이전·기간 내 가격이 필요합니다.')
        if family in ('timing','momentum','inverse_vol') and len(hist[s])<history_size:raise InputError(f'{s}: SMA {window}거래일 준비 데이터가 부족합니다.')
    for b in ordered_bars(fx_bars):
        if b['ts']<=t0:fx=b['price']
        elif b['ts']<t1:event(b['ts'],'fx',p=b['price'])
    if any(series[s]['currency']=='USD' for s in symbols) and fx is None:raise InputError('시작 이전 환율이 필요합니다.')
    fx=fx or 1
    # Initial capital deposit ledger events (per timing sleeve or shared pool)
    if family=='timing':
        for s in symbols:
            record_ledger('deposit',t0,s,symbol=None,currency='KRW',cash_krw=capital*weights[s],fx_val=fx,reason='초기 투자금')
    else:
        record_ledger('deposit',t0,'pool',symbol=None,currency='KRW',cash_krw=capital,fx_val=fx,reason='초기 투자금')
    if plan and require_all_purchases:
        for t, row in plan.items():
            if row['initialPurchase'] or (t != t0 and row['deposit']):
                for s in symbols:
                    if not any(x > t for x in times[s]):
                        raise InputError(f'{s}: 마지막 분할매수를 실행할 거래일이 기간 안에 없습니다.')
    for t in range(t0,t1+1,DAY):event(t,'day')
    def cash_value():return sum(a['KRW']+a['USD']*fx for a in cash.values())
    def value(s):return units[s]*prices[s]*(fx if series[s]['currency']=='USD' else 1)
    def total():return cash_value()+sum(value(s) for s in symbols)
    def acct_id(s):return s if family=='timing' else 'pool'
    def log(t,s,side,q,gross,fee,exchange,signal,signal_id,order_id):
        a=account(s)
        trades.append(dict(timestamp=t,date=iso_utc(t),symbol=s,
                           name=series[s]['name'],side=side,units=q,price=prices[s],currency=series[s]['currency'],
                           amountKRW=gross,feeKRW=fee,fxFeeKRW=exchange,fx=fx,cashKRW=a['KRW'],cashUSD=a['USD'],
                           signalAt=iso_utc(signal),signalId=signal_id,orderId=order_id,accountId=acct_id(s)))
    def buy(s,budget,t,signal,signal_id,order_id):
        a=account(s);usd=series[s]['currency']=='USD'
        krw_before,usd_before=a['KRW'],a['USD']
        budget=max(0,min(budget,a['KRW']+a['USD']*fx-reserved));exchange=0
        if budget<1e-8:return
        if usd:
            existing=min(a['USD'],budget/fx)
            spend=min(max(0,a['KRW']-reserved),max(0,budget-existing*fx))
            acquired=spend/(1+fx_fee)/fx
            exchange=spend-acquired*fx;a['KRW']-=spend
            amount=existing+acquired;a['USD']-=existing
            qty=amount/(prices[s]*(1+fee_us));fee=qty*prices[s]*fee_us*fx
        else:
            need=max(0,budget-max(0,a['KRW']-reserved))
            sold=min(a['USD'],need/(fx*(1-fx_fee)))
            exchange=sold*fx*fx_fee;a['USD']-=sold;a['KRW']+=sold*fx-exchange
            amount=min(budget,max(0,a['KRW']-reserved));a['KRW']-=amount
            qty=amount/(prices[s]*(1+fee_kr));fee=qty*prices[s]*fee_kr
        units[s]+=qty
        gross_krw=qty*prices[s]*(fx if usd else 1)
        log(t,s,'매수',qty,gross_krw,fee,exchange,signal,signal_id,order_id)
        record_ledger('buy',t,acct_id(s),symbol=s,currency=series[s]['currency'],units_delta=qty,
                      cash_krw=a['KRW']-krw_before,cash_usd=a['USD']-usd_before,
                      price=prices[s],fx_val=fx,fee_krw=fee,fx_fee_krw=exchange,
                      signal_id=signal_id,order_id=order_id,reason='매수 체결')
    def sell(s,qty,t,signal,signal_id,order_id):
        a=account(s);qty=min(qty,units[s]);usd=series[s]['currency']=='USD'
        if qty<=1e-12:return
        krw_before,usd_before=a['KRW'],a['USD']
        gross=qty*prices[s];fee=gross*(fee_us if usd else fee_kr)
        a['USD' if usd else 'KRW']+=gross-fee;units[s]-=qty
        gross_krw=gross*(fx if usd else 1);fee_krw=fee*(fx if usd else 1)
        log(t,s,'매도',qty,gross_krw,fee_krw,0,signal,signal_id,order_id)
        record_ledger('sell',t,acct_id(s),symbol=s,currency=series[s]['currency'],units_delta=-qty,
                      cash_krw=a['KRW']-krw_before,cash_usd=a['USD']-usd_before,
                      price=prices[s],fx_val=fx,fee_krw=fee_krw,fx_fee_krw=0.0,
                      signal_id=signal_id,order_id=order_id,reason='매도 체결')
    def timing_signal(s,t):
        average=sum(hist[s])/window
        if prices[s]>average and units[s]<1e-12:
            a=account(s);sid=next_sig();oid=next_ord()
            orders[s]=('buy',a['KRW']+a['USD']*fx,t,sid,oid)
            signals.append(dict(symbol=s,timestamp=t,signalId=sid,orderId=oid,action='매수',sma=average,observedPrice=prices[s]))
        elif prices[s]<average and units[s]>1e-12:
            sid=next_sig();oid=next_ord()
            orders[s]=('sell',units[s],t,sid,oid)
            signals.append(dict(symbol=s,timestamp=t,signalId=sid,orderId=oid,action='매도',sma=average,observedPrice=prices[s]))
    def schedule_buys(t,sig_id=None):
        nonlocal target
        deficits={s:max(0,target[s]-value(s)) for s in symbols}
        gap=sum(deficits.values());available=max(0,cash_value()-reserved)
        sig_time=policy_signal if policy_signal is not None else t
        eff_sig_id=sig_id or policy_signal_id
        for s,amount in deficits.items():
            if amount>.01:
                orders[s]=('buy',amount*min(1,available/gap),sig_time,eff_sig_id,next_ord())
        target=None
    for t in sorted(events):
        day=False
        for kind,s,p in sorted(events[t],key=lambda e:{'fx':0,'price':1,'day':2}[e[0]]):
            if kind=='fx':fx=p
            elif kind=='price':
                prices[s]=p;hist[s].append(p)
                if s in orders and t>orders[s][2]:
                    action,amount,signal,sid,oid=orders.pop(s)
                    if action=='buy':
                        # Leave other pending allocations available even when FX moves.
                        locked=sum(x[1] for x in orders.values() if x[0]=='buy') if family!='timing' else 0
                        buy(s,min(amount,max(0,cash_value()-reserved-locked)),t,signal,sid,oid)
                    else:sell(s,amount,t,signal,sid,oid)
                # No future look-ahead: submit timing signal whenever t < t1 without checking future bars
                if family=='timing' and s not in orders and t<t1:timing_signal(s,t)
            else:day=True
        if target is not None and not any(x[0]=='sell' for x in orders.values()):schedule_buys(t)
        if day:
            row = plan.get(t) if plan else None
            flow = row['deposit'] if row and t != t0 else 0
            if flow:
                cash['pool']['KRW'] += flow
                contributed += flow
                record_ledger('deposit',t,'pool',symbol=None,currency='KRW',cash_krw=flow,fx_val=fx,reason='추가 납입')
            v=total()
            points.append(dict(date=datetime.fromtimestamp(t,timezone.utc).date().isoformat(),value=v,cash=cash_value(),
                               reserved=reserved,contributed=contributed,flow=flow,
                               cashKRW=sum(a['KRW'] for a in cash.values()),cashUSD=sum(a['USD'] for a in cash.values()),fx=fx,
                               weights={s:value(s)/v*100 for s in symbols},
                               units={s:units[s] for s in symbols}))
            if t==t1:continue
            if plan is not None:
                if row:
                    reserved = max(0, reserved-row['initialPurchase'])
                    budget = row['initialPurchase'] + flow
                    if budget:
                        sid=next_sig()
                        for s in symbols:
                            old = orders.get(s)
                            amount = old[1] if old and old[0] == 'buy' else 0
                            if old and old[0] == 'sell':
                                raise AssertionError('Scheduled purchase overlaps a pending sale')
                            orders[s] = ('buy', amount+budget*weights[s], t, old[3] if old else sid, old[4] if old else next_ord())
                decision_date = datetime.fromtimestamp(t,timezone.utc).date()
                if family == 'quarterly' and t > t0 and decision_date.day == 1 and decision_date.month in (1,4,7,10):
                    deferred_rebalance = True
                if deferred_rebalance and not orders and target is None:
                    # No future look-ahead: accept quarterly rebalance order without peeking at future bars
                    sid=next_sig(); policy_signal=t; policy_signal_id=sid
                    target = {s:(v-reserved)*weights[s] for s in symbols}
                    rebalances += 1
                    signals.append(dict(timestamp=t,signalId=sid,action='분기 리밸런싱',weights=dict(weights)))
                    for s in symbols:
                        excess = value(s)-target[s]
                        if excess>.01:
                            orders[s] = ('sell',excess/(prices[s]*(fx if series[s]['currency']=='USD' else 1)),t,sid,next_ord())
                    if not orders:schedule_buys(t,sid)
                    deferred_rebalance = False
            elif dynamic:
                decision_date=datetime.fromtimestamp(t,timezone.utc).date()
                due = t in decisions if family=='decisions' else (t==t0 or decision_date.day==1)
                if due and (orders or target is not None) and family=='decisions':
                    signals.append(dict(timestamp=t,signalId=next_sig(),action='조정 생략: 이전 주문 진행 중',weights={} if policy else decisions[t]))
                if due and not orders and target is None:
                    # No future look-ahead: evaluate signal & submit orders without inspecting future bars
                    desired,evidence=(decisions[t],{}) if family=='decisions' else rule_weights(family,{s:list(hist[s]) for s in symbols},weights)
                    sid=next_sig()
                    if policy is not None:
                        policy_signal=t; policy_signal_id=sid
                        desired,evidence=policy(t,points[-1],trades)
                        if desired is None:
                            signals.append(dict(timestamp=t,signalId=sid,action='무거래',**evidence))
                            continue
                        if (set(desired)!=set(symbols) or any(not math.isfinite(x) or x<0 for x in desired.values())
                                or sum(desired.values())>1+1e-8):
                            raise InputError('계좌의 목표 비중이 올바르지 않습니다.')
                    else:
                        policy_signal=t; policy_signal_id=sid
                    sells={s:max(0,value(s)-v*desired[s]) for s in symbols}
                    signals.append(dict(timestamp=t,signalId=sid,action='목표 비중 설정',weights=desired,**evidence))
                    target={s:v*desired[s] for s in symbols}
                    if t!=t0:rebalances+=1
                    for s,excess in sells.items():
                        if excess>.01:orders[s]=('sell',excess/(prices[s]*(fx if series[s]['currency']=='USD' else 1)),t,sid,next_ord())
                    if not orders:schedule_buys(t,sid)
            elif t==t0:
                sid=next_sig()
                for s in symbols:
                    if family=='timing':timing_signal(s,t)
                    else:orders[s]=('buy',capital*weights[s],t,sid,next_ord())
            elif family=='band' and not orders and target is None and any(abs(value(s)/v-weights[s])>band+1e-12 for s in symbols):
                # No future look-ahead: submit band rebalance orders without checking future bars
                sid=next_sig(); policy_signal=t; policy_signal_id=sid
                target={s:v*weights[s] for s in symbols};rebalances+=1
                signals.append(dict(timestamp=t,signalId=sid,action='밴드 리밸런싱',weights=dict(weights)))
                for s in symbols:
                    excess=value(s)-target[s]
                    if excess>.01:orders[s]=('sell',excess/(prices[s]*(fx if series[s]['currency']=='USD' else 1)),t,sid,next_ord())
                if not orders:schedule_buys(t,sid)
        if any(min(a.values()) < -1e-5 for a in cash.values()) or cash_value()+.01 < reserved:
            raise AssertionError('Cash accounting invariant violated')
    # Expire any remaining unfilled orders / pending buy targets at end of evaluation period
    expired_orders=[]
    for s,(action,amount,signal,sid,oid) in list(orders.items()):
        record_ledger('expired',t1,acct_id(s),symbol=s,currency=series[s]['currency'],
                      fx_val=fx,signal_id=sid,order_id=oid,
                      reason=f'기간 종료로 미체결 만료 ({action})')
        expired_orders.append(dict(timestamp=t1,date=iso_utc(t1),signalId=sid,orderId=oid,symbol=s,action=action,reason='기간 종료 시 체결 가능한 후속 종가 없음'))
    if target is not None:
        record_ledger('expired',t1,'pool',symbol=None,currency='KRW',
                      fx_val=fx,signal_id=policy_signal_id,order_id=None,
                      reason='매도 후 기간 종료로 매수 단계 미체결 만료')
        expired_orders.append(dict(timestamp=t1,date=iso_utc(t1),signalId=policy_signal_id,orderId=None,symbol=None,action='buy_after_sell',reason='매도 체결 전 또는 후속 매수일 없이 기간 종료'))
    m=metrics(points,capital,trades,rebalances,risk_free)
    result = dict(metrics=m,points=points,trades=trades,signals=signals,ledger=ledger,expiredOrders=expired_orders,monthly=monthly_returns(points),
                  holdings=[dict(symbol=s,name=series[s]['name'],currency=series[s]['currency'],units=units[s],
                                 value=value(s),weight=value(s)/m['final']*100) for s in symbols],
                  engine=dict(name='Finvestige',version=ENGINE_VERSION,baseCurrency='KRW',
                              annualization=365,valuation='UTC midnight',execution='strictly later close',
                              feeKR=fee_kr,feeUS=fee_us,feeFX=fx_fee,riskFree=risk_free,
                              slippage=0,cashInterest=0,family=family,
                              start=str(start),end=str(end),capital=capital,weights=dict(weights),
                              window=window,band=band,
                              dataVersions={s:series[s].get('version') for s in symbols}))
    if plan is not None:result['schedule'] = list(plan.values())
    return result
