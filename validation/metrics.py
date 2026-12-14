"""Independent financial metric recomputation and verification.

Computes TWR, CAGR, MDD, annualized volatility, Sharpe, Sortino, monthly compounding,
and fee-adjusted weighted-average-cost win rate directly from raw daily points and trades,
without calling backtest_engine.metrics() or backtest_engine.monthly_returns().
"""
from __future__ import annotations

from datetime import date, timedelta
import math


def _is_finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _sample_std(xs: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mu = sum(xs) / n
    return math.sqrt(sum((v - mu) ** 2 for v in xs) / (n - 1))


def recompute_metrics(points, trades, capital, risk_free=0.0):
    """Independently compute financial metrics from raw daily points & trades."""
    if not points or len(points) < 2:
        return None
    if not _is_finite(capital) or capital <= 0:
        return None

    nav = 1.0
    peak = 1.0
    mdd = 0.0
    prev_val = float(points[0]['value'])
    daily_rets = []
    month_end_nav = {}
    daily_path = [(1.0, 0.0)]

    for i in range(1, len(points)):
        p = points[i]
        cur_val = float(p['value'])
        flow = float(p.get('flow', 0.0) or 0.0)
        if not (_is_finite(cur_val) and _is_finite(flow) and prev_val > 0):
            return None
        r = (cur_val - flow) / prev_val - 1.0
        daily_rets.append(r)
        nav *= (1.0 + r)
        if nav > peak:
            peak = nav
        dd = nav / peak - 1.0 if peak > 0 else 0.0
        daily_path.append((nav, dd))
        if dd < mdd:
            mdd = dd
        prev_val = cur_val

        # Assign calendar month to previous calendar day (UTC midnight evaluation convention)
        eff_day = date.fromisoformat(p['date']) - timedelta(days=1)
        month_end_nav[eff_day.isoformat()[:7]] = nav

    final_val = float(points[-1]['value'])
    contributed = float(points[-1].get('contributed', capital))
    profit = final_val - contributed
    simple_ret = profit / contributed if contributed > 0 else None
    twr = nav - 1.0
    elapsed_days = len(points) - 1
    cagr = (nav ** (365.0 / elapsed_days) - 1.0) if (elapsed_days > 0 and nav >= 0) else None

    sd = _sample_std(daily_rets)
    vol = sd * math.sqrt(365.0)
    rf = float(risk_free or 0.0)
    daily_rf = (1.0 + rf) ** (1.0 / 365.0) - 1.0
    mean_r = sum(daily_rets) / len(daily_rets) if daily_rets else 0.0
    sharpe = ((mean_r - daily_rf) / sd * math.sqrt(365.0)) if sd > 1e-12 else None

    dd_sq = [min(0.0, r - daily_rf) ** 2 for r in daily_rets]
    dd_daily = math.sqrt(sum(dd_sq) / len(dd_sq)) if dd_sq else 0.0
    downside_vol = dd_daily * math.sqrt(365.0)
    sortino = ((mean_r - daily_rf) / dd_daily * math.sqrt(365.0)) if dd_daily > 1e-12 else None

    # Compound monthly returns check
    monthly = []
    prev_m = 1.0
    for ym in sorted(month_end_nav):
        mn = month_end_nav[ym]
        monthly.append((ym, mn / prev_m - 1.0))
        prev_m = mn
    compounded_monthly = 1.0
    for _, mr in monthly:
        compounded_monthly *= (1.0 + mr)
    monthly_twr = compounded_monthly - 1.0

    # Independent fee-adjusted average-cost win rate
    qty = {}
    basis = {}
    sells = 0
    wins = 0
    for t in sorted(trades or [], key=lambda x: (x.get('timestamp', 0), x.get('date', ''), x.get('symbol', ''))):
        s = t.get('symbol')
        q = float(t.get('units', 0.0) or 0.0)
        amt = float(t.get('amountKRW', 0.0) or 0.0)
        fee = float(t.get('feeKRW', 0.0) or 0.0) + float(t.get('fxFeeKRW', 0.0) or 0.0)
        if t.get('side') == '매수':
            qty[s] = qty.get(s, 0.0) + q
            basis[s] = basis.get(s, 0.0) + amt + fee
        elif t.get('side') == '매도':
            sells += 1
            cur_q = qty.get(s, 0.0)
            sold = min(q, cur_q)
            if sold > 1e-12 and cur_q > 1e-12:
                avg_c = basis[s] / cur_q
                pnl = (amt - fee) - avg_c * sold
                if pnl > 1e-6:
                    wins += 1
                rem = max(0.0, cur_q - sold)
                if rem <= 1e-10:
                    qty[s] = 0.0
                    basis[s] = 0.0
                else:
                    qty[s] = rem
                    basis[s] = max(0.0, basis[s] - avg_c * sold)

    win_rate = (wins / sells) if sells > 0 else None

    return dict(
        final=final_val,
        contributed=contributed,
        profit=profit,
        simpleReturn=simple_ret,
        twr=twr,
        monthlyTwr=monthly_twr, monthlyPath=monthly, dailyPath=daily_path,
        cagr=cagr,
        mdd=mdd,
        volatility=vol,
        downsideVolatility=downside_vol,
        sharpe=sharpe,
        sortino=sortino,
        winRate=win_rate,
        sellCount=sells,
        elapsedDays=elapsed_days,
    )


def verify_metrics(row, capital, risk_free=0.0, start=None, end=None):
    """Compare reported metrics against independent recomputation within strict tolerances."""
    m = row.get('metrics') or {}
    points = row.get('points') or []
    trades = row.get('trades') or []
    # Evaluation includes the starting instant and the exclusive end boundary.
    if points and start and end and row.get('ledger'):
        first = date.fromisoformat(start)
        expected_count = (date.fromisoformat(end)-first).days+2
        for i in range(max(len(points),expected_count)):
            expected = (first+timedelta(days=i)).isoformat() if i<expected_count else None
            actual = points[i].get('date') if i<len(points) else None
            if i>=expected_count or i>=len(points) or actual!=expected:
                return dict(status='fail', recomputed=None, findings=[dict(
                    check='daily_calendar', severity='fail', expected=expected, actual=actual,
                    message=f'{i+1}번째 평가 날짜가 달력과 일치하지 않습니다.')])
    ref = recompute_metrics(points, trades, capital, risk_free=risk_free)
    if ref is None:
        return dict(status='unverifiable', findings=[], recomputed=None)

    findings = []
    # Check non-finite values first
    for k in ('final', 'contributed', 'profit', 'simpleReturn', 'twr', 'cagr', 'mdd', 'volatility', 'cost'):
        v = m.get(k)
        if v is not None and not _is_finite(v):
            findings.append(dict(
                check=f'finite_{k}', severity='fail',
                expected='유한 숫자', actual=str(v),
                message=f'지표({k})에 비정상 수치({v})가 포함되어 있습니다.',
            ))

    def cmp_amount(key, label):
        rep = m.get(key)
        exp = ref.get(key)
        if rep is None or exp is None:
            return
        tol = max(0.01, abs(exp) * 1e-12)
        if abs(rep - exp) > tol:
            findings.append(dict(
                check=f'metric_{key}', severity='fail',
                expected=f'{exp:.4f}', actual=f'{rep:.4f}', tolerance=str(tol),
                message=f'{label} 검산 불일치: 기대 {exp:,.2f}원, 보고 {rep:,.2f}원',
            ))

    def cmp_ratio(key, label, tol=1e-6):
        rep = m.get(key)
        exp = ref.get(key)
        if exp is None and rep is None:
            return
        if (exp is None) != (rep is None):
            findings.append(dict(
                check=f'metric_{key}', severity='fail',
                expected=str(exp), actual=str(rep), tolerance=str(tol),
                message=f'{label} 산출 여부 불일치: 기대 {exp}, 보고 {rep}',
            ))
            return
        if abs(rep - exp) > tol:
            findings.append(dict(
                check=f'metric_{key}', severity='fail',
                expected=f'{exp:.8f}', actual=f'{rep:.8f}', tolerance=str(tol),
                message=f'{label} 검산 불일치: 기대 {exp:.6f}, 보고 {rep:.6f}',
            ))

    cmp_amount('final', '최종 평가액')
    cmp_amount('contributed', '총 납입원금')
    cmp_amount('profit', '순손익')
    cmp_ratio('simpleReturn', '단순수익률', tol=1e-7)
    cmp_ratio('twr', '시간가중수익률(TWR)', tol=1e-7)
    cmp_ratio('cagr', '연환산 수익률(CAGR)', tol=1e-6)
    cmp_ratio('mdd', '최대낙폭(MDD)', tol=1e-7)
    cmp_ratio('volatility', '연환산 변동성', tol=1e-6)
    cmp_ratio('sharpe', '샤프지수', tol=1e-5)
    if 'downsideVolatility' in m:
        cmp_ratio('downsideVolatility', '하방 변동성', tol=1e-5)
    if 'sortino' in m:
        cmp_ratio('sortino', '소르티노지수', tol=1e-4)
    if 'winRate' in m:
        cmp_ratio('winRate', '실현 거래 승률', tol=1e-5)

    for point, (nav, dd) in zip(points, ref.pop('dailyPath')):
        if any(not _is_finite(point.get(k)) or abs(point[k]-v)>1e-8
               for k,v in [('nav',nav),('drawdown',dd)]):
            findings.append(dict(check='daily_path',severity='fail',timeUTC=point.get('date'),
                expected=f'{nav}, {dd}',actual=f"{point.get('nav')}, {point.get('drawdown')}",
                message='일별 누적 지수 또는 낙폭이 검산값과 다릅니다.'))
            break
    reported = row.get('monthly')
    expected = ref.pop('monthlyPath')
    if reported is None and not row.get('ledger'):
        # Old records without a ledger remain readable but cannot be certified.
        reported = None
    elif not isinstance(reported,list) or len(reported)!=len(expected):
        findings.append(dict(check='monthly_count',severity='fail',expected=len(expected),
            actual=len(reported) if isinstance(reported,list) else None,message='월별 수익률 기록 수가 다릅니다.'))
    else:
        for item,(month,value) in zip(reported,expected):
            if (not isinstance(item,dict) or item.get('month')!=month or
                    not _is_finite(item.get('return')) or abs(item['return']-value)>1e-8):
                findings.append(dict(check='monthly_path',severity='fail',expected=f'{month} {value}',
                    actual=str(item)[:120],message=f'{month} 월별 수익률이 일별 복리 검산값과 다릅니다.'))
                break
    # Monthly compounding identity vs TWR
    if abs(ref['monthlyTwr'] - ref['twr']) > 1e-5:
        findings.append(dict(
            check='monthly_twr_identity', severity='fail',
            expected=f'{ref["twr"]:.6f}', actual=f'{ref["monthlyTwr"]:.6f}',
            message='월별 복리 수익률 연결값이 전체 시간가중수익률(TWR)과 일치하지 않습니다.',
        ))

    return dict(
        status='fail' if findings else 'pass',
        findings=findings,
        recomputed=ref,
    )
