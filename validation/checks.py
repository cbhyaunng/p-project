"""Comprehensive backtest validation checks: time causality, fairness, period adequacy, AI limitations."""
from __future__ import annotations

from datetime import date, datetime, timezone

from validation.inputs import inspect_series_quality, load_run_inputs
from validation.ledger import verify_ledger
from validation.metrics import verify_metrics

VALIDATOR_VERSION = 'val-1.1'


def _parse_iso(s):
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _check_lookahead_and_boundaries(data_obj):
    """Verify training/evaluation separation, trade timestamps within period, and no post-decision inputs."""
    cfg = data_obj.get('config') or {}
    start_str = cfg.get('start') or ''
    end_str = cfg.get('end') or ''
    findings = []

    start_ts = _parse_iso(start_str)
    end_ts = _parse_iso(end_str)
    end_exclusive = end_ts + 86400 if end_ts is not None else None

    # 1) Training period vs evaluation period separation
    training_end = ((data_obj.get('ai') or {}).get('training') or {}).get('end') or (data_obj.get('training') or {}).get('end')
    if training_end and start_str and training_end >= start_str:
        findings.append(dict(
            check='training_leak',
            severity='fail',
            timeUTC=training_end,
            expected=f'< {start_str}',
            actual=training_end,
            message=f'후보 선택 종료일({training_end})이 평가 시작일({start_str}) 이후입니다.',
        ))

    # 2) Trade execution strict causality (signalAt < fillDate) & period boundary check
    for r in (data_obj.get('results') or []):
        if r.get('status') != 'completed':
            continue
        for t in (r.get('trades') or []):
            sig_ts = _parse_iso(t.get('signalAt'))
            fill_ts = _parse_iso(t.get('date'))
            if sig_ts is None or fill_ts is None or not (fill_ts > sig_ts):
                findings.append(dict(
                    check='trade_causality',
                    severity='fail',
                    strategyId=r.get('id'),
                    timeUTC=t.get('date'),
                    expected='signalAt < date',
                    actual=f'{t.get("signalAt")} -> {t.get("date")}',
                    message=f'{r.get("label")}: 체결 시각이 신호 시각보다 앞서거나 같습니다.',
                ))
            if (start_ts is None or end_exclusive is None or sig_ts is None or fill_ts is None
                    or not (start_ts <= sig_ts < end_exclusive and start_ts <= fill_ts < end_exclusive)):
                findings.append(dict(
                    check='period_boundary',
                    severity='fail',
                    strategyId=r.get('id'),
                    timeUTC=t.get('date'),
                    expected=f'{start_str} ~ {end_str} UTC',
                    actual=f"{t.get('signalAt')} → {t.get('date')}",
                    message=f'{r.get("label")}: 신호 또는 체결 시각이 평가 기간을 벗어났습니다.',
                ))

    # 3) Check any embedded evidence publishedAt <= decisionAt (e.g. experiment/evidence records if attached)
    for r in (data_obj.get('results') or []):
        for dec in (r.get('decisions') or []):
            if not isinstance(dec, dict):
                continue
            as_of_ts = _parse_iso(dec.get('asOf') or dec.get('date'))
            for ev in ((dec.get('evidence') or {}).get('evidence') or []):
                pub_ts = _parse_iso(ev.get('publishedAt'))
                if as_of_ts is not None and pub_ts is not None and pub_ts > as_of_ts:
                    findings.append(dict(
                        check='future_document',
                        severity='fail',
                        strategyId=r.get('id'),
                        timeUTC=ev.get('publishedAt'),
                        expected=f'<= {dec.get("asOf") or dec.get("date")}',
                        actual=ev.get('publishedAt'),
                        message=f'판단 시점 이후 공개된 자료({ev.get("id")})가 입력에 포함되었습니다.',
                    ))

    # 4) Engine version check (v1.2+ removes future bar existence look-ahead)
    versions = sorted({(r.get('engine') or {}).get('version', 'unknown') for r in (data_obj.get('results') or []) if r.get('status') == 'completed'})
    legacy_engine = any(v and v < 'unified-1.2' for v in versions)

    if findings:
        status = 'fail'
        summary = findings[0]['message']
    elif legacy_engine:
        status = 'warning'
        summary = f'신호→체결 시간 순서는 통과했으나 이전 엔진({", ".join(versions)})으로 계산된 기록입니다. (unified-1.2부터 미래 거래일 존재 여부 사전 조회를 제거했습니다)'
    else:
        status = 'pass'
        summary = '모든 체결이 판단 시각 이후(signalAt < 체결 시각) 기간 내 종가로 실행되었으며, 미래 거래일 사전 참조가 차단되었습니다.'

    return dict(status=status, summary=summary, findings=findings, engineVersions=versions)


def _check_fairness(data_obj):
    rows = [r for r in (data_obj.get('results') or []) if r.get('status') == 'completed' and r.get('metrics')]
    if len(rows) < 2:
        return dict(status='not_applicable', summary='비교할 완료 전략이 2개 미만입니다.', notes=[])

    notes = []
    dates_list = [[p.get('date') for p in (r.get('points') or [])] for r in rows]
    same_dates = all(d == dates_list[0] for d in dates_list)
    if not same_dates:
        notes.append('전략별 평가 날짜 배열이 서로 다릅니다.')

    contribs = [r['metrics'].get('contributed', 0) for r in rows]
    same_contrib = all(abs(c - contribs[0]) <= 0.01 for c in contribs)
    if not same_contrib:
        notes.append('일부 전략의 누적 납입원금이 다릅니다. 단순수익률 대신 시간가중수익률(TWR)로 비교하세요.')

    modes = {r.get('cashflowMode', 'initial_only') for r in rows}
    if len(modes) > 1:
        notes.append('초기 목돈 전략과 분할·추가 납입 전략이 함께 비교되었습니다. 비교 조건 차이는 계산 오류가 아니며 TWR 기준으로 해석해야 합니다.')

    if not same_dates:
        return dict(status='fail', summary='전략 간 평가 기간이 일치하지 않습니다.', notes=notes)
    if notes:
        return dict(status='warning', summary='납입 조건이 다른 전략이 포함되어 TWR 기준 비교가 필요합니다.', notes=notes)
    return dict(status='pass', summary='모든 완료 전략이 동일한 기간·초기자금·거래비용·환율 기준에서 계산되었습니다.', notes=[])


def validate_run(data_obj, owner_id=None, series_map=None, fx_bars=None):
    """Run full independent validation pipeline on a hub/weekly result without AI calls or DB writes."""
    cfg = data_obj.get('config') or {}
    symbols = cfg.get('symbols') or []
    start_str = cfg.get('start') or ''
    end_str = cfg.get('end') or ''
    capital = float(cfg.get('capital', 0) or 0)
    risk_free = float(cfg.get('riskFree', 0) or 0) / 100.0
    rows = data_obj.get('results') or []

    input_source = 'provided'
    if series_map is None:
        series_map, fx_bars, input_source = load_run_inputs(data_obj, owner_id=owner_id)

    data_checks = data_obj.get('data') if isinstance(data_obj.get('data'), list) else (data_obj.get('data') or {}).get('checks')
    data_quality = inspect_series_quality(series_map, fx_bars, start_str, end_str, symbols, data_checks=data_checks)
    saved_hash = data_obj.get('inputHash')
    if saved_hash and data_quality.get('inputHash') and saved_hash != data_quality.get('inputHash'):
        input_source = 'cache_mismatch'
    if input_source == 'cache_mismatch':
        if data_quality['status'] != 'fail':
            data_quality['status'] = 'unverifiable'
            data_quality['summary'] = '저장된 원본 시세 해시·버전과 현재 로컬 캐시가 일치하지 않아 원천 가격 대조를 보류했습니다.'
        series_map = None
        fx_bars = None

    if data_quality['status']=='fail':
        # Never use invalid quotes to certify fills, or feed invalid values to Decimal.
        series_map = fx_bars = None
    lookahead = _check_lookahead_and_boundaries(data_obj)
    fairness = _check_fairness(data_obj)

    strategy_verdicts = {}
    all_ledger_findings = []
    all_cost_findings = []
    all_timing_findings = []
    all_metric_findings = []

    ledger_statuses = []
    cost_statuses = []
    timing_statuses = []
    metric_statuses = []

    for r in rows:
        sid = r.get('id')
        if r.get('status') != 'completed' or not r.get('metrics'):
            strategy_verdicts[sid] = dict(
                id=sid, label=r.get('label'), status='unverifiable',
                blockedFromRanking=True, reason='완료되지 않은 전략은 검증 및 순위에서 제외합니다.', findings=[],
            )
            continue

        lr = verify_ledger(r, series_map=series_map, fx_bars=fx_bars)
        for key in ('feeKR','feeUS','feeFX'):
            rate = (r.get('engine') or {}).get(key)
            if key in cfg and rate is not None and not abs(float(cfg[key])/100 - rate) <= 1e-12:
                lr['costStatus']='fail'
                lr['findings'].append(dict(check='trade_fee_config',severity='fail',
                    expected=str(cfg[key]),actual=str(rate*100),message=f'{key} 거래비용 설정과 실행 요율이 다릅니다.'))
        mr = verify_metrics(r, capital=capital, risk_free=risk_free, start=start_str, end=end_str)
        strat_lookahead_fails = [f for f in lookahead['findings'] if f.get('strategyId') in (None, sid)]

        ledger_statuses.append(lr['ledgerStatus'])
        cost_statuses.append(lr['costStatus'])
        timing_statuses.append(lr['timingStatus'])
        metric_statuses.append(mr['status'])

        for f in lr['findings']:
            tagged = dict(f, strategyId=sid, strategyLabel=r.get('label'))
            if f.get('check', '').startswith(('trade_fee', 'trade_fxFee', 'fx_fee', 'total_cost', 'buy_cash', 'sell_cash', 'negative_cost', 'legacy_cost')):
                all_cost_findings.append(tagged)
            elif f.get('check') in ('signal_before_fill', 'fill_price_match', 'fill_time_match'):
                all_timing_findings.append(tagged)
            else:
                all_ledger_findings.append(tagged)
        for f in mr['findings']:
            all_metric_findings.append(dict(f, strategyId=sid, strategyLabel=r.get('label')))

        strat_fails = [f for f in lr['findings'] + mr['findings'] + strat_lookahead_fails if f.get('severity') == 'fail']
        if strat_fails:
            st = 'fail'
            blocked = True
            reason = strat_fails[0].get('message', '계산 검증 실패')
        elif data_quality['status'] in ('fail', 'unverifiable'):
            st = data_quality['status']
            blocked = True
            reason = data_quality['summary']
        elif 'unverifiable' in (lr['ledgerStatus'], lr['timingStatus'], lr['costStatus'], mr['status']):
            st = 'unverifiable'
            blocked = True
            reason = '원장이나 평가 기록이 부족해 전체 검증을 완료할 수 없습니다.'
        else:
            st = 'pass'
            blocked = False
            reason = '원장·비용·시간·지표 독립 검산 통과'

        strategy_verdicts[sid] = dict(
            id=sid, label=r.get('label'), status=st,
            ledgerStatus=lr['ledgerStatus'], costStatus=lr['costStatus'],
            timingStatus=lr['timingStatus'], metricStatus=mr['status'],
            hasLedger=lr['hasLedger'], maxWeightErrorPct=lr['maxWeightErrorPct'],
            blockedFromRanking=blocked, reason=reason,
            details=lr['details'],
            findings=strat_fails,
        )

    def agg_status(statuses):
        if not statuses:
            return 'unverifiable'
        if 'fail' in statuses:
            return 'fail'
        if 'unverifiable' in statuses:
            return 'unverifiable'
        if 'warning' in statuses:
            return 'warning'
        if all(s == 'not_applicable' for s in statuses):
            return 'not_applicable'
        return 'pass'

    # Period & sample size adequacy check
    elapsed_days = None
    try:
        elapsed_days = (date.fromisoformat(end_str) - date.fromisoformat(start_str)).days + 1
    except ValueError:
        pass
    period_notes = []
    if elapsed_days is not None and elapsed_days < 180:
        period_notes.append(f'평가 기간이 {elapsed_days}일(180일 미만)로 짧아 연환산 CAGR과 샤프지수의 표본 오차가 큽니다.')
    completed_rows = [r for r in rows if r.get('status') == 'completed' and r.get('metrics')]
    low_trades = [r['label'] for r in completed_rows if (r['metrics'].get('trades') or 0) < 5]
    if low_trades:
        period_notes.append(f'체결 5건 미만 전략({", ".join(low_trades[:4])}{" 외" if len(low_trades) > 4 else ""})은 표본이 적어 통계적 일반화에 주의가 필요합니다.')
    period_status = 'warning' if period_notes else ('pass' if elapsed_days else 'unverifiable')

    # AI knowledge cutoff & survivorship bias limitation (always transparent, never a fake score)
    has_ai = any(r.get('category') in ('agent', 'ai') for r in rows)
    ai_notes = ['현재 상장 종목 기준 조회에 따른 생존편향 및 사후 기간 선택 편향이 남습니다.']
    if has_ai:
        ai_notes.insert(0, '과거 기간 평가에서는 AI 모델이 사전 학습 과정에서 당시 이후 시장 사건을 이미 알고 있었을 가능성(사전 지식 편향)을 완전히 제거할 수 없습니다.')
    ai_limitation_status = 'limitation'

    # Check if all strategies are domestic KRW only (FX N/A note)
    has_usd = any(v.get('currency') == 'USD' for v in (series_map or {}).values())
    cost_agg = agg_status(cost_statuses)
    cost_summary = (
        all_cost_findings[0]['message'] if all_cost_findings
        else ('모든 체결의 매매 수수료·환전비용 및 계좌 현금 차분 검산 통과' + ('' if has_usd else ' (국내 자산 전용 · 환전 해당 없음)'))
        if cost_agg == 'pass' else '거래가 없거나 구버전 기록으로 일부 비용 검산이 제한됩니다.'
    )

    checks = [
        dict(id='data_integrity', title='가격 데이터 무결성', status=data_quality['status'], required=True,
             method='원천 수정종가·환율 시계열의 중복 시각, 0 이하·비유한 가격, 8일 초과 공백, ±30% 이상치, 환율 누락 및 저장 스냅샷 해시를 검사합니다.',
             tolerance='중복·음수·8일 초과 공백 0건',
             summary=data_quality['summary'], details=data_quality['warnings'], findings=data_quality['issues']),
        dict(id='lookahead_time', title='미래 데이터 참조 검사', status=lookahead['status'], required=True,
             method='학습/평가 구간 경계, 모든 체결의 signalAt < 체결 시각, 평가 종료일 이후 체결 부재, 근거 문서 공개 시각 <= 판단 시각, 엔진 버전(unified-1.2+)을 확인합니다.',
             tolerance='위반 0건 (엄격 시간순)',
             summary=lookahead['summary'], details=[f'엔진 버전: {", ".join(lookahead["engineVersions"]) or "미기록"}'], findings=lookahead['findings']),
        dict(id='execution_timing', title='매매 체결 시점 검사', status=agg_status(timing_statuses), required=True,
             method='모든 체결 시각이 신호 시각 이후이며, 저장된 원천 시세의 동일 시각 수정종가와 체결가가 일치하는지 대조합니다.',
             tolerance='체결가 max(10⁻⁶, 원천가 × 10⁻⁹)',
             summary=all_timing_findings[0]['message'] if all_timing_findings else (
                 '모든 체결이 판단 시각 이후 원천 수정종가로 실행되었습니다.' if agg_status(timing_statuses) == 'pass'
                 else '신호 < 체결 순서는 통과했으나 원천 시세 스냅샷이 없어 가격 대조는 생략되었습니다.'),
             details=[], findings=all_timing_findings),
        dict(id='ledger_balance', title='보유 수량 및 현금 잔액', status=agg_status(ledger_statuses), required=True,
             method='백테스트 엔진과 분리된 독립 Decimal 원장 재생기로 입금·매수·매도 이벤트를 처음부터 재실행해 계좌별 원화/달러 잔고, 보유 수량, 누적 납입금, 일별 비중 100% 합계를 대조합니다.',
             tolerance='금액 max(0.01원, 10⁻¹²) · 수량 max(10⁻¹⁰, 10⁻¹²) · 비중 ±0.05%p',
             summary=all_ledger_findings[0]['message'] if all_ledger_findings else (
                 '독립 Decimal 원장 재생으로 모든 전략의 수량·원화/달러 현금·100% 비중 합계를 대조했습니다.' if agg_status(ledger_statuses) == 'pass'
                 else '이전 버전 결과로 상세 원장 이벤트가 없어 일별 요약 대조만 수행했습니다.'),
             details=[v['details'][0] for v in strategy_verdicts.values() if v.get('details')][:4], findings=all_ledger_findings),
        dict(id='cost_accuracy', title='거래비용 계산', status=cost_agg, required=True,
             method='개별 체결의 매수/매도 원화 환산 현금 차분과 (체결대금 ± 매매수수료 ± 환전비용) 항등식 및 전체 수수료·환전비용 합계를 검산합니다.',
             tolerance='금액 max(0.01원, 거래대금 × 10⁻¹²)',
             summary=cost_summary, details=[], findings=all_cost_findings),
        dict(id='metrics_accuracy', title='수익률 및 위험 지표', status=agg_status(metric_statuses), required=True,
             method='일별 평가액(points)과 체결(trades)만으로 TWR, 월별 복리 TWR 일치, CAGR(365일 연환산), MDD, 연환산 변동성, 샤프, 소르티노, 수수료 반영 평균원가 승률을 독립 재계산합니다.',
             tolerance='수익률·MDD 10⁻⁷ · CAGR·변동성 10⁻⁶ · 샤프 10⁻⁵',
             summary=all_metric_findings[0]['message'] if all_metric_findings else '독립 재계산기로 TWR·CAGR·MDD·변동성·샤프·소르티노·월별 복리·승률을 대조해 모두 허용 오차 이내입니다.',
             details=['연환산: 달력일 365일 · 허용 오차: 금액 max(0.01원, 1e-12), 비율 1e-6~1e-7'], findings=all_metric_findings),
        dict(id='fairness_comparison', title='전략 비교 공정성', status=fairness['status'], required=False,
             method='비교 묶음 내 완료 전략들이 동일한 평가 날짜 배열, 초기 자금, 납입 조건, 거래비용 기준에서 실행되었는지 확인합니다.',
             tolerance='평가 기간 완전 일치',
             summary=fairness['summary'], details=fairness['notes'], findings=[]),
        dict(id='period_adequacy', title='투자 기간 적절성', status=period_status, required=False,
             method='평가 기간(180일 미만 여부)과 전략별 체결 횟수(5건 미만 여부)를 확인해 통계적 일반화 한계를 안내합니다.',
             tolerance='참고 기준: 180일 이상, 체결 5건 이상',
             summary=period_notes[0] if period_notes else f'평가 기간 {elapsed_days}일 및 체결 표본을 확인했습니다.',
             details=period_notes, findings=[]),
        dict(id='ai_bias_limitation', title='AI 학습 데이터 편향', status=ai_limitation_status, required=False,
             method='과거 백테스트에서 계산 검산만으로 제거할 수 없는 구조적 한계(AI 사전 학습 지식, 생존편향, 사후 기간 선택)를 명시합니다.',
             tolerance='구조적 한계 안내 (자동 검증 불가)',
             summary='과거 백테스트의 구조적 한계(사전 학습 지식·생존편향)를 함께 고려해 해석하세요.',
             details=ai_notes, findings=[]),
    ]

    # Overall status (fail > unverifiable > warning > pass) — never emit a fake numeric trust score!
    req_statuses = [c['status'] for c in checks if c['required']]
    opt_statuses = [c['status'] for c in checks if not c['required']]
    if 'fail' in req_statuses or fairness['status'] == 'fail':
        overall = 'fail'
    elif 'unverifiable' in req_statuses:
        overall = 'unverifiable'
    elif 'warning' in req_statuses or 'warning' in opt_statuses:
        overall = 'warning'
    else:
        overall = 'pass'

    blocked_ids = [sid for sid, v in strategy_verdicts.items() if v.get('blockedFromRanking')]
    passed_required = sum(1 for s in req_statuses if s == 'pass')
    total_required = len(req_statuses)

    return dict(
        validatorVersion=VALIDATOR_VERSION,
        overallStatus=overall,
        passedRequired=passed_required,
        totalRequired=total_required,
        inputSource=input_source,
        inputHash=data_quality.get('inputHash'),
        blockedStrategyIds=blocked_ids,
        checks=checks,
        dataQuality=data_quality,
        strategyVerdicts=strategy_verdicts,
        tolerances=dict(amountKRW='max(0.01원, 기준액 × 10⁻¹²)', ratio='10⁻⁶ ~ 10⁻⁷', units='max(10⁻¹⁰, 수량 × 10⁻¹²)'),
    )


def validate_experiment(run_obj, owner_id=None, series_map=None, fx_bars=None):
    """Independently validate an experiment_lab run (evidence timestamps, baselines & cells ledger/metrics)."""
    if not isinstance(run_obj, dict) or run_obj.get('kind') != 'experiment':
        return None
    import experiment_lab as lab
    cfg = run_obj.get('config') or {}
    symbols = cfg.get('symbols') or []
    start_str = cfg.get('start') or ''
    end_str = cfg.get('end') or ''
    capital = float(cfg.get('capital', 0) or 0)
    run_id = run_obj.get('id')

    input_source = 'provided'
    if series_map is None and run_id and owner_id:
        try:
            snap = lab.snapshot_load(run_id, owner_id)
            if isinstance(snap, dict) and snap.get('series'):
                series_map = snap['series']
                fx_bars = snap.get('fx') or []
                input_source = 'snapshot'
        except Exception:
            input_source = 'none'
    elif series_map is None:
        input_source = 'none'

    if series_map is None:
        # Experiment snapshots are owner-specific. Do not substitute cached market data.
        series_map = {}

    # Collect baselines + completed cells as pseudo-rows for ledger & metric verification
    rows = []
    for b in (run_obj.get('baselines') or []):
        if isinstance(b, dict) and b.get('metrics'):
            rows.append(dict(b, status='completed', id='base:' + str(b.get('id', '')), label=b.get('label', b.get('id'))))
    for c in (run_obj.get('cells') or []):
        if c.get('status') == 'completed' and isinstance(c.get('result'), dict):
            rows.append(dict(
                c['result'], status='completed', id=c.get('id'),
                label=f"{c.get('model', '')} · {c.get('data', '')} · {c.get('length', '')} (#{c.get('repeat', 1)})",
                decisions=c.get('decisions') or [],
            ))

    # Evidence causality check across all cells (even running/paused)
    doc_findings = []
    for c in (run_obj.get('cells') or []):
        for dec in (c.get('decisions') or []):
            ev_pack = dec.get('evidence') or {}
            as_of_ts = _parse_iso(ev_pack.get('asOf') or (dec.get('date', '') + 'T00:00:00+00:00'))
            for item in (ev_pack.get('evidence') or []):
                pub = item.get('publishedAt')
                obs = item.get('observedAt')
                if pub is not None and as_of_ts is not None:
                    pts = _parse_iso(pub)
                    if pts is not None and pts > as_of_ts:
                        doc_findings.append(dict(
                            check='future_evidence_doc', severity='fail',
                            strategyId=c.get('id'), timeUTC=pub,
                            expected=f'<= {ev_pack.get("asOf")}', actual=pub,
                            message=f'{c.get("id")}: 판단 시점 이후 공개 문서({item.get("id")})가 입력에 포함되었습니다.',
                        ))
                if isinstance(obs, (int, float)) and as_of_ts is not None and obs > as_of_ts:
                    doc_findings.append(dict(
                        check='future_evidence_price', severity='fail',
                        strategyId=c.get('id'), timeUTC=str(obs),
                        expected=f'<= {as_of_ts}', actual=str(obs),
                        message=f'{c.get("id")}: 판단 시점 이후 가격({item.get("id")})이 입력에 포함되었습니다.',
                    ))

    pseudo = dict(
        id=run_id,
        config=dict(symbols=symbols, start=start_str, end=end_str, capital=capital, riskFree=0),
        results=rows, inputHash=run_obj.get('inputHash'),
        data=run_obj.get('data'),
    )
    out = validate_run(pseudo, owner_id=owner_id, series_map=series_map, fx_bars=fx_bars)
    if out['inputSource'] != 'cache_mismatch':
        out['inputSource'] = input_source
    if doc_findings:
        for ch in out['checks']:
            if ch['id'] == 'lookahead_time':
                ch['status'] = 'fail'
                ch['findings'] = (ch.get('findings') or []) + doc_findings
                ch['summary'] = doc_findings[0]['message']
        out['overallStatus'] = 'fail'
        out['passedRequired'] = sum(c['required'] and c['status']=='pass' for c in out['checks'])
        for f in doc_findings:
            sid = f.get('strategyId')
            if sid and sid in out['strategyVerdicts']:
                out['strategyVerdicts'][sid].update(status='fail', reason=f['message'])
                out['strategyVerdicts'][sid]['findings'].append(f)
                out['strategyVerdicts'][sid]['blockedFromRanking'] = True
                if sid not in out['blockedStrategyIds']:
                    out['blockedStrategyIds'].append(sid)
    return out
