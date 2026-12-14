"""Independent Decimal-precision ledger replayer.

Intentionally shares ZERO execution or accounting functions with backtest_engine.py.
Reconstructs cash (KRW/USD), asset units, fees, and daily valuation identities independently.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math


def _dec(v, default='0') -> Decimal:
    if v is None or isinstance(v, bool):
        return Decimal(default)
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        raise ValueError(f'유효하지 않은 숫자: {v!r}')
    if not d.is_finite():
        raise ValueError(f'비유한 숫자: {v!r}')
    return d


def _amount_tol(ref: Decimal) -> Decimal:
    return max(Decimal('0.01'), abs(ref) * Decimal('1e-12'))


def _qty_tol(ref: Decimal) -> Decimal:
    return max(Decimal('1e-10'), abs(ref) * Decimal('1e-12'))


def _parse_iso_ts(iso_str: str):
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def verify_ledger(row, series_map=None, fx_bars=None):
    """Independently replay a strategy's ledger & trades in Decimal and verify all accounting invariants."""
    ledger = row.get('ledger')
    trades = row.get('trades') or []
    points = row.get('points') or []
    holdings = row.get('holdings') or []
    metrics = row.get('metrics') or {}
    eng = row.get('engine') or {}

    if not points:
        return dict(
            ledgerStatus='unverifiable',
            costStatus='unverifiable',
            timingStatus='unverifiable',
            details=['일별 평가 기록(points)이 없어 원장을 검산할 수 없습니다.'],
            findings=[], hasLedger=False, maxWeightErrorPct=None,
        )

    has_explicit_ledger = isinstance(ledger, list) and len(ledger) > 0
    findings = []
    details = []

    # 1) Check trade duplicate IDs / timestamps & signal < fill ordering
    timing_findings = []
    seen_trade_keys = set()
    seen_order_ids = set()
    price_lookup = {}
    if series_map:
        for sym, item in series_map.items():
            price_lookup[sym] = {b['ts']: _dec(b['price']) for b in (item.get('bars') or []) if b.get('price') is not None}

    # Pop on use so a fill cannot satisfy more than one ledger event.
    by_order = {t['orderId']: t for t in trades if t.get('orderId')}
    for idx, t in enumerate(trades):
        sig_ts = _parse_iso_ts(t.get('signalAt'))
        fill_ts = _parse_iso_ts(t.get('date'))
        if sig_ts is None or fill_ts is None or not (fill_ts > sig_ts):
            timing_findings.append(dict(
                check='signal_before_fill',
                severity='fail',
                timeUTC=t.get('date'),
                eventId=t.get('orderId') or f'T{idx}',
                expected='signalAt < fillDate',
                actual=f'{t.get("signalAt")} -> {t.get("date")}',
                message='체결 시각이 판단(신호) 시각보다 앞서거나 같습니다. 미래 정보 참조 여부를 확인하세요.',
            ))
        oid = t.get('orderId')
        if oid:
            if oid in seen_order_ids:
                findings.append(dict(
                    check='duplicate_trade',
                    severity='fail',
                    timeUTC=t.get('date'),
                    eventId=oid,
                    expected='고유 주문 ID',
                    actual=oid,
                    message=f'주문 ID({oid})가 체결 기록에 중복되었습니다.',
                ))
            seen_order_ids.add(oid)
        tkey = (t.get('timestamp'), t.get('symbol'), t.get('side'), t.get('units'), t.get('price'), t.get('signalAt'), oid)
        if tkey in seen_trade_keys:
            findings.append(dict(
                check='duplicate_trade',
                severity='fail',
                timeUTC=t.get('date'),
                eventId=oid or f'T{idx}',
                expected='유일 체결 이벤트',
                actual=str(t.get('symbol')) + ' ' + str(t.get('date')),
                message=f'{t.get("symbol")} 동일 시각·수량 체결이 중복 기록되었습니다.',
            ))
        seen_trade_keys.add(tkey)

        # Verify fill price matches frozen source series price at exact timestamp
        sym = t.get('symbol')
        ts_int = t.get('timestamp')
        if sym in price_lookup and ts_int is not None:
            src_price = price_lookup[sym].get(ts_int)
            if src_price is None:
                timing_findings.append(dict(
                    check='fill_price_match',
                    severity='fail',
                    timeUTC=t.get('date'),
                    eventId=oid or f'T{idx}',
                    expected='원천 시세 존재',
                    actual='해당 시각 원천 시세 없음',
                    message=f'{sym} 체결 시각({t.get("date")})에 일치하는 원천 시세 행이 없습니다.',
                ))
            else:
                fill_price = _dec(t.get('price'))
                if abs(fill_price - src_price) > max(Decimal('1e-6'), abs(src_price) * Decimal('1e-9')):
                    timing_findings.append(dict(
                        check='fill_price_match',
                        severity='fail',
                        timeUTC=t.get('date'),
                        eventId=oid or f'T{idx}',
                        expected=str(src_price),
                        actual=str(fill_price),
                        message=f'{sym} 체결 가격({fill_price})이 원천 시세({src_price})와 일치하지 않습니다.',
                    ))

    # 2) Independent Decimal ledger replay (for v1.2+ with explicit ledger)
    cost_findings = []
    if has_explicit_ledger:
        seen_events = set()
        acct_krw = {}
        acct_usd = {}
        sym_units = {}
        ledger_fee_krw = Decimal('0')
        ledger_fx_krw = Decimal('0')
        ledger_buy_sell_count = 0
        deposit_total = Decimal('0')
        prev_seq = 0

        for ev in ledger:
            eid = ev.get('eventId')
            seq = ev.get('sequence', 0)
            if eid in seen_events:
                findings.append(dict(
                    check='duplicate_event',
                    severity='fail',
                    timeUTC=ev.get('timeUTC'),
                    eventId=eid,
                    expected='고유 eventId',
                    actual=eid,
                    message=f'원장 이벤트({eid})가 중복 적용되었습니다.',
                ))
                continue
            seen_events.add(eid)
            if seq <= prev_seq:
                findings.append(dict(
                    check='sequence_order',
                    severity='fail',
                    timeUTC=ev.get('timeUTC'),
                    eventId=eid,
                    expected=f'>{prev_seq}',
                    actual=str(seq),
                    message='원장 이벤트 순번이 단조 증가하지 않습니다.',
                ))
            prev_seq = seq

            aid = ev.get('accountId') or 'pool'
            acct_krw.setdefault(aid, Decimal('0'))
            acct_usd.setdefault(aid, Decimal('0'))
            kind = ev.get('kind')
            dk = _dec(ev.get('cashDeltaKRW'))
            du = _dec(ev.get('cashDeltaUSD'))
            dq = _dec(ev.get('unitsDelta'))
            fee = _dec(ev.get('feeKRW'))
            fxfee = _dec(ev.get('fxFeeKRW'))

            if fee < 0 or fxfee < 0:
                cost_findings.append(dict(
                    check='negative_cost',
                    severity='fail',
                    timeUTC=ev.get('timeUTC'),
                    eventId=eid,
                    expected='>= 0',
                    actual=f'fee={fee}, fxFee={fxfee}',
                    message='거래비용 또는 환전비용이 음수로 기록되었습니다.',
                ))

            acct_krw[aid] += dk
            acct_usd[aid] += du

            if acct_krw[aid] < Decimal('-0.01') or acct_usd[aid] < Decimal('-1e-6'):
                findings.append(dict(
                    check='negative_cash',
                    severity='fail',
                    timeUTC=ev.get('timeUTC'),
                    eventId=eid,
                    expected='>= 0',
                    actual=f'KRW={acct_krw[aid]:.2f}, USD={acct_usd[aid]:.4f}',
                    message=f'계좌({aid})의 현금 잔고가 음수가 되었습니다. 출금·수수료 기록을 확인하세요.',
                ))

            sym = ev.get('symbol')
            if kind == 'deposit':
                deposit_total += dk
            elif kind in ('buy', 'sell'):
                ledger_buy_sell_count += 1
                ledger_fee_krw += fee
                ledger_fx_krw += fxfee
                if sym:
                    sym_units[sym] = sym_units.get(sym, Decimal('0')) + dq
                    if sym_units[sym] < Decimal('-1e-9'):
                        findings.append(dict(
                            check='negative_units',
                            severity='fail',
                            timeUTC=ev.get('timeUTC'),
                            eventId=eid,
                            expected='>= 0',
                            actual=str(sym_units[sym]),
                            message=f'{sym} 보유 수량이 음수({sym_units[sym]})가 되었습니다.',
                        ))

                # Independent cash-flow vs gross+cost equation check per trade
                price = _dec(ev.get('price'))
                fx = _dec(ev.get('fx'), '1')
                cur = ev.get('currency')
                gross_krw = abs(dq) * price * (fx if cur == 'USD' else Decimal('1'))
                rate_key = 'feeUS' if cur == 'USD' else 'feeKR'
                # Cash in the purchase currency can be reused without conversion.
                converted = Decimal('0')
                fx_rate = _dec(eng.get('feeFX'))
                if kind == 'buy':
                    if cur == 'USD' and fx_rate >= 0:
                        converted = max(-dk, Decimal('0')) / (1 + fx_rate)
                    elif cur == 'KRW':
                        converted = max(-du, Decimal('0')) * fx
                for key, base, recorded, code in (
                        (rate_key, gross_krw, fee, 'trade_fee_rate'),
                        ('feeFX', converted, fxfee, 'fx_fee_rate')):
                    if key not in eng:
                        continue
                    calculated = base * _dec(eng[key])
                    if abs(recorded - calculated) > _amount_tol(calculated):
                        cost_findings.append(dict(check=code,severity='fail',eventId=eid,
                            timeUTC=ev.get('timeUTC'),expected=str(calculated),actual=str(recorded),
                            message=f'{sym} 체결 비용이 {key} 요율로 계산한 금액과 다릅니다.'))
                order = ev.get('orderId')
                trade = by_order.pop(order, None)
                if trade is None:
                    findings.append(dict(check='missing_trade', severity='fail', eventId=eid,
                        timeUTC=ev.get('timeUTC'), expected=str(order), actual='—',
                        message=f'{sym} 체결과 대응하는 주문 기록이 없습니다.'))
                else:
                    expected_fields = dict(symbol=sym, signalId=ev.get('signalId'),
                        accountId=aid, currency=cur, side='매수' if kind=='buy' else '매도',
                        timestamp=_parse_iso_ts(ev.get('timeUTC')))
                    for field, expected in expected_fields.items():
                        if expected is None or trade.get(field) != expected:
                            findings.append(dict(check='trade_'+field, severity='fail', eventId=eid,
                                timeUTC=ev.get('timeUTC'), expected=str(expected), actual=str(trade.get(field)),
                                message=f'{sym} 주문 {order}의 {field} 값이 원장과 다릅니다.'))
                    if _parse_iso_ts(trade.get('date')) != expected_fields['timestamp']:
                        timing_findings.append(dict(check='fill_time_match', severity='fail', eventId=eid,
                            timeUTC=ev.get('timeUTC'), expected=ev.get('timeUTC'), actual=trade.get('date'),
                            message=f'{sym} 체결 시각과 원장 시각이 다릅니다.'))
                    numbers = dict(units=dq if kind=='buy' else -dq, price=price, fx=fx,
                                   amountKRW=gross_krw, feeKRW=fee, fxFeeKRW=fxfee,
                                   cashKRW=acct_krw[aid], cashUSD=acct_usd[aid])
                    for field, expected in numbers.items():
                        actual = trade.get(field)
                        tol = _amount_tol(expected) if field.endswith('KRW') else _qty_tol(expected)
                        if field=='cashUSD':
                            tol=max(tol,Decimal('1e-6'))
                        if type(actual) not in (float,int) or not math.isfinite(actual) or abs(_dec(actual)-expected)>tol:
                            target = cost_findings if field in ('feeKRW','fxFeeKRW') else findings
                            target.append(dict(check='trade_'+field, severity='fail', eventId=eid,
                                timeUTC=ev.get('timeUTC'), expected=str(expected), actual=str(actual),
                                message=f'{sym} 주문 {order}의 {field} 값이 원장과 다릅니다.'))
                net_cash_krw_equiv = dk + du * fx
                if kind == 'buy':
                    # Cash spent (negative net_cash_krw_equiv) must equal gross + fee + fxFee
                    expected_outflow = -(gross_krw + fee + fxfee)
                    diff = abs(net_cash_krw_equiv - expected_outflow)
                    if diff > _amount_tol(gross_krw):
                        cost_findings.append(dict(
                            check='buy_cash_equation',
                            severity='fail',
                            timeUTC=ev.get('timeUTC'),
                            eventId=eid,
                            expected=f'{expected_outflow:.2f}원',
                            actual=f'{net_cash_krw_equiv:.2f}원',
                            message=f'매수 후 현금 차감이 {diff:.2f}원 차이 납니다. 해당 거래의 수수료·환전비용과 현금 출금 기록을 확인하세요.',
                        ))
                elif kind == 'sell':
                    # Cash received (positive net_cash_krw_equiv) must equal gross - fee - fxFee
                    expected_inflow = gross_krw - fee - fxfee
                    diff = abs(net_cash_krw_equiv - expected_inflow)
                    if diff > _amount_tol(gross_krw):
                        cost_findings.append(dict(
                            check='sell_cash_equation',
                            severity='fail',
                            timeUTC=ev.get('timeUTC'),
                            eventId=eid,
                            expected=f'{expected_inflow:.2f}원',
                            actual=f'{net_cash_krw_equiv:.2f}원',
                            message=f'매도 후 현금 입금이 {diff:.2f}원 차이 납니다. 해당 거래의 수수료와 현금 입금 기록을 확인하세요.',
                        ))

        # Reconcile replayed final balances vs engine reported final balances
        total_krw = sum(acct_krw.values(), Decimal('0'))
        total_usd = sum(acct_usd.values(), Decimal('0'))
        rep_krw = _dec(metrics.get('cashKRW'))
        rep_usd = _dec(metrics.get('cashUSD'))
        if abs(total_krw - rep_krw) > _amount_tol(rep_krw):
            findings.append(dict(
                check='final_cash_krw',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='FINAL',
                expected=f'{total_krw:.2f}원',
                actual=f'{rep_krw:.2f}원',
                message=f'원장 재생 원화 잔고({total_krw:.2f}원)가 보고된 잔고({rep_krw:.2f}원)와 {abs(total_krw - rep_krw):.2f}원 차이 납니다.',
            ))
        if abs(total_usd - rep_usd) > _qty_tol(rep_usd):
            findings.append(dict(
                check='final_cash_usd',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='FINAL',
                expected=f'{total_usd:.4f} USD',
                actual=f'{rep_usd:.4f} USD',
                message=f'원장 재생 달러 잔고({total_usd:.4f})가 보고된 잔고({rep_usd:.4f})와 차이 납니다.',
            ))

        # Reconcile final units per symbol
        for h in holdings:
            s = h.get('symbol')
            rep_u = _dec(h.get('units'))
            exp_u = sym_units.get(s, Decimal('0'))
            if abs(exp_u - rep_u) > _qty_tol(rep_u):
                findings.append(dict(
                    check='final_units',
                    severity='fail',
                    timeUTC=points[-1].get('date'),
                    eventId=s,
                    expected=str(exp_u),
                    actual=str(rep_u),
                    message=f'{s} 원장 재생 보유 수량({exp_u:.6f})이 보고된 수량({rep_u:.6f})과 일치하지 않습니다.',
                ))

        # Reconcile total contributed capital
        rep_contrib = _dec(metrics.get('contributed'))
        if abs(deposit_total - rep_contrib) > _amount_tol(rep_contrib):
            findings.append(dict(
                check='deposit_reconciliation',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='DEPOSIT',
                expected=f'{deposit_total:.2f}원',
                actual=f'{rep_contrib:.2f}원',
                message=f'원장 누적 입금액({deposit_total:.2f}원)이 보고된 납입원금({rep_contrib:.2f}원)과 일치하지 않습니다.',
            ))

        # Reconcile trade count & total costs
        if ledger_buy_sell_count != len(trades) or by_order or metrics.get('trades') != len(trades):
            findings.append(dict(
                check='trade_count_match',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='COUNT',
                expected=str(ledger_buy_sell_count),
                actual=str(len(trades)),
                message=f'원장 체결 건수({ledger_buy_sell_count}건)와 거래 내역 건수({len(trades)}건)가 다릅니다.',
            ))

        rep_trade_cost = _dec(metrics.get('tradeCost'))
        rep_fx_cost = _dec(metrics.get('fxCost'))
        rep_cost = _dec(metrics.get('cost'))
        if abs(ledger_fee_krw - rep_trade_cost) > _amount_tol(rep_trade_cost):
            cost_findings.append(dict(
                check='trade_fee_sum',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='COST',
                expected=f'{ledger_fee_krw:.2f}원',
                actual=f'{rep_trade_cost:.2f}원',
                message=f'원장 매매 수수료 합계({ledger_fee_krw:.2f}원)가 요약 값({rep_trade_cost:.2f}원)과 다릅니다.',
            ))
        if abs(ledger_fx_krw - rep_fx_cost) > _amount_tol(rep_fx_cost):
            cost_findings.append(dict(
                check='fx_fee_sum',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='COST',
                expected=f'{ledger_fx_krw:.2f}원',
                actual=f'{rep_fx_cost:.2f}원',
                message=f'원장 환전비용 합계({ledger_fx_krw:.2f}원)가 요약 값({rep_fx_cost:.2f}원)과 다릅니다.',
            ))
        if abs((ledger_fee_krw + ledger_fx_krw) - rep_cost) > _amount_tol(rep_cost):
            cost_findings.append(dict(
                check='total_cost_sum',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='COST',
                expected=f'{ledger_fee_krw + ledger_fx_krw:.2f}원',
                actual=f'{rep_cost:.2f}원',
                message='총 거래비용 합계가 매매 수수료와 환전비용 합계와 일치하지 않습니다.',
            ))
    else:
        # Legacy record without explicit ledger: still check trade cost sum & daily weight/cash identities
        trade_fee_sum = sum((_dec(t.get('feeKRW')) for t in trades), Decimal('0'))
        trade_fx_sum = sum((_dec(t.get('fxFeeKRW')) for t in trades), Decimal('0'))
        rep_cost = _dec(metrics.get('cost'))
        if abs((trade_fee_sum + trade_fx_sum) - rep_cost) > _amount_tol(rep_cost):
            cost_findings.append(dict(
                check='legacy_cost_sum',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='COST',
                expected=f'{trade_fee_sum + trade_fx_sum:.2f}원',
                actual=f'{rep_cost:.2f}원',
                message=f'체결 내역 비용 합계({trade_fee_sum + trade_fx_sum:.2f}원)가 요약 비용({rep_cost:.2f}원)과 다릅니다.',
            ))

    # 3) Daily point accounting check (non-negative cash, 100% weight sum, final value match)
    max_weight_err = Decimal('0')
    for p in points:
        val = _dec(p.get('value'))
        cash = _dec(p.get('cash'))
        ckrw = _dec(p.get('cashKRW')) if p.get('cashKRW') is not None else None
        cusd = _dec(p.get('cashUSD')) if p.get('cashUSD') is not None else None
        fx = _dec(p.get('fx'), '1')
        if ckrw is not None and cusd is not None:
            if ckrw < Decimal('-0.01') or cusd < Decimal('-1e-6'):
                findings.append(dict(
                    check='daily_negative_cash',
                    severity='fail',
                    timeUTC=p.get('date'),
                    eventId=p.get('date'),
                    expected='>= 0',
                    actual=f'KRW={ckrw:.2f}, USD={cusd:.4f}',
                    message=f'{p.get("date")} 일별 스냅샷에서 현금 잔고가 음수입니다.',
                ))
                break
            if abs((ckrw + cusd * fx) - cash) > _amount_tol(cash):
                findings.append(dict(
                    check='daily_cash_fx',
                    severity='fail',
                    timeUTC=p.get('date'),
                    eventId=p.get('date'),
                    expected=f'{ckrw + cusd * fx:.2f}원',
                    actual=f'{cash:.2f}원',
                    message=f'{p.get("date")} 원화+달러 환산 현금 합계가 총 현금과 일치하지 않습니다.',
                ))
                break
        if val > 0:
            w_sum = sum((_dec(w) for w in (p.get('weights') or {}).values()), Decimal('0'))
            cash_pct = cash / val * Decimal('100')
            err = abs((w_sum + cash_pct) - Decimal('100'))
            if err > max_weight_err:
                max_weight_err = err
            if err > Decimal('0.05'):
                findings.append(dict(
                    check='daily_weight_sum',
                    severity='fail',
                    timeUTC=p.get('date'),
                    eventId=p.get('date'),
                    expected='100.00%',
                    actual=f'{w_sum + cash_pct:.2f}%',
                    message=f'{p.get("date")} 종목+현금 비중 합계가 100%에서 {err:.2f}%p 벗어났습니다.',
                ))
                break

    # Final value == last point value == holdings + cash
    last_val = _dec(points[-1].get('value'))
    rep_final = _dec(metrics.get('final'))
    if abs(last_val - rep_final) > _amount_tol(rep_final):
        findings.append(dict(
            check='final_value_match',
            severity='fail',
            timeUTC=points[-1].get('date'),
            eventId='FINAL',
            expected=f'{last_val:.2f}원',
            actual=f'{rep_final:.2f}원',
            message=f'마지막 일별 평가액({last_val:.2f}원)이 요약 최종 평가액({rep_final:.2f}원)과 다릅니다.',
        ))

    if holdings:
        hold_sum = sum((_dec(h.get('value')) for h in holdings), Decimal('0'))
        last_cash = _dec(points[-1].get('cash'))
        if abs((hold_sum + last_cash) - rep_final) > _amount_tol(rep_final):
            findings.append(dict(
                check='holdings_plus_cash',
                severity='fail',
                timeUTC=points[-1].get('date'),
                eventId='FINAL',
                expected=f'{hold_sum + last_cash:.2f}원',
                actual=f'{rep_final:.2f}원',
                message='종료 시점 보유 종목 평가액 합계와 현금 합계가 최종 평가액과 일치하지 않습니다.',
            ))

    # Determine statuses (fail takes precedence over unverifiable per spec)
    if findings:
        ledger_status = 'fail'
    elif not has_explicit_ledger:
        ledger_status = 'unverifiable'
        details.append('구버전 저장 결과(원장 이벤트 없음)로, 일별 요약 대조만 수행했습니다.')
    else:
        ledger_status = 'pass'
        details.append(f'원장 이벤트 {len(ledger)}건 독립 Decimal 재생 일치 · 최대 비중 편차 {float(max_weight_err):.4f}%p')

    # Cost status
    if cost_findings:
        cost_status = 'fail'
    elif not trades:
        cost_status = 'not_applicable' if not has_explicit_ledger else 'pass'
    else:
        cost_status = 'pass'

    if timing_findings:
        timing_status = 'fail'
    elif not trades:
        timing_status = 'pass'
    elif not series_map:
        timing_status = 'warning'
        details.append('체결 시각 순서(신호 < 체결)는 통과했으나 원본 시세 미보관으로 체결가 원천 대조는 생략했습니다.')
    else:
        timing_status = 'pass'

    return dict(
        ledgerStatus=ledger_status,
        costStatus=cost_status,
        timingStatus=timing_status,
        hasLedger=has_explicit_ledger,
        maxWeightErrorPct=round(float(max_weight_err), 6),
        details=details,
        findings=findings + cost_findings + timing_findings,
    )
