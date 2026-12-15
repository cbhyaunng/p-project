"""Financial analytics, trade enrichment, rankings and AI decision comparison for Strategy Hub.

All financial metrics are derived strictly from backtest_engine outputs and saved AI decisions
without invoking any external AI API or mutating stored database records.
"""
from __future__ import annotations

import calendar
import json
import math
import statistics
from datetime import date, datetime, timedelta, timezone

import backtest_engine as engine
import data_service as data
import experiment_lab as lab
import validation


def _finite(val):
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _round(val, digits=6):
    f = _finite(val)
    return round(f, digits) if f is not None else None


def _daily_returns(points, capital):
    """Reproduce exact daily time-weighted returns matching backtest_engine.metrics()."""
    if not points or len(points) < 2:
        return []
    out = []
    prev_val = _finite(points[0].get('value'))
    if prev_val is None or prev_val <= 0:
        prev_val = _finite(capital) or 0.0
    for i in range(1, len(points)):
        p = points[i]
        cur_val = _finite(p.get('value'))
        flow = _finite(p.get('flow')) or 0.0
        if cur_val is None or prev_val <= 0:
            prev_val = cur_val if (cur_val is not None and cur_val > 0) else prev_val
            continue
        ret = (cur_val - flow) / prev_val - 1.0
        if math.isfinite(ret):
            out.append((p.get('date', ''), ret))
        prev_val = cur_val
    return out


def compute_downside_and_sortino(daily_rets, risk_free=0.0):
    """Annualized downside deviation and Sortino ratio (calendar-day 365 convention)."""
    if len(daily_rets) < 2:
        return None, None
    rf = _finite(risk_free) or 0.0
    if rf <= -1.0:
        return None, None
    daily_rf = (1.0 + rf) ** (1.0 / 365.0) - 1.0
    rets = [r for _, r in daily_rets]
    downside_sq = [min(0.0, r - daily_rf) ** 2 for r in rets]
    dd_daily = math.sqrt(sum(downside_sq) / len(downside_sq))
    downside_vol = dd_daily * math.sqrt(365.0)
    if dd_daily <= 1e-12:
        return _round(downside_vol, 6), None
    mean_ret = statistics.mean(rets)
    sortino = (mean_ret - daily_rf) / dd_daily * math.sqrt(365.0)
    return _round(downside_vol, 6), _round(sortino, 6)


def compute_drawdown_analysis(points):
    """Compute MDD peak/trough/recovery dates, underwater duration, and consecutive loss streak."""
    if not points:
        return dict(
            mdd=None, peakDate=None, troughDate=None, recoveryDate=None,
            recovered=False, declineDays=None, recoveryDays=None,
            maxUnderwaterDays=0, maxConsecutiveLossDays=0,
        )
    # Build nav sequence safely if missing
    navs = []
    nav = 1.0
    prev = _finite(points[0].get('value')) or 1.0
    for i, p in enumerate(points):
        pnav = _finite(p.get('nav'))
        if pnav is not None and pnav > 0:
            nav = pnav
        elif i > 0 and prev > 0:
            flow = _finite(p.get('flow')) or 0.0
            v = _finite(p.get('value'))
            if v is not None:
                nav *= max(0.0, 1.0 + (v - flow) / prev - 1.0)
                prev = v
        navs.append((p.get('date', ''), nav))

    peak_nav = navs[0][1]
    peak_date = navs[0][0]
    mdd = 0.0
    mdd_peak_date = peak_date
    mdd_trough_date = peak_date
    mdd_trough_idx = 0
    mdd_peak_nav = peak_nav

    underwater_start = None
    max_underwater_days = 0
    cur_loss_streak = 0
    max_loss_streak = 0

    for idx, (d_str, cur_nav) in enumerate(navs):
        if idx > 0:
            if cur_nav < navs[idx - 1][1] - 1e-12:
                cur_loss_streak += 1
                max_loss_streak = max(max_loss_streak, cur_loss_streak)
            else:
                cur_loss_streak = 0

        if cur_nav >= peak_nav - 1e-12:
            if underwater_start is not None:
                try:
                    uw = (date.fromisoformat(d_str) - date.fromisoformat(underwater_start)).days
                    max_underwater_days = max(max_underwater_days, uw)
                except ValueError:
                    pass
                underwater_start = None
            peak_nav = cur_nav
            peak_date = d_str
        else:
            if underwater_start is None:
                underwater_start = peak_date
            dd = cur_nav / peak_nav - 1.0 if peak_nav > 0 else 0.0
            if dd < mdd:
                mdd = dd
                mdd_peak_date = peak_date
                mdd_trough_date = d_str
                mdd_trough_idx = idx
                mdd_peak_nav = peak_nav

    if underwater_start is not None:
        try:
            uw = (date.fromisoformat(navs[-1][0]) - date.fromisoformat(underwater_start)).days
            max_underwater_days = max(max_underwater_days, uw)
        except ValueError:
            pass

    recovery_date = None
    if mdd < -1e-12:
        for d_str, cur_nav in navs[mdd_trough_idx + 1:]:
            if cur_nav >= mdd_peak_nav - 1e-12:
                recovery_date = d_str
                break

    decline_days = None
    recovery_days = None
    if mdd < -1e-12:
        try:
            decline_days = max(0, (date.fromisoformat(mdd_trough_date) - date.fromisoformat(mdd_peak_date)).days)
            if recovery_date:
                recovery_days = max(0, (date.fromisoformat(recovery_date) - date.fromisoformat(mdd_trough_date)).days)
        except ValueError:
            pass
    else:
        mdd_peak_date = None
        mdd_trough_date = None

    return dict(
        mdd=_round(mdd, 6),
        peakDate=mdd_peak_date,
        troughDate=mdd_trough_date,
        recoveryDate=recovery_date,
        recovered=bool(recovery_date) if mdd < -1e-12 else True,
        declineDays=decline_days,
        recoveryDays=recovery_days,
        maxUnderwaterDays=max_underwater_days,
        maxConsecutiveLossDays=max_loss_streak,
    )


def compute_monthly_details(points, start_str=None, end_str=None):
    """Compound TWR monthly returns with partial-month detection and summary statistics."""
    if not points or len(points) < 2:
        return [], dict(best=None, worst=None, positiveRate=None, monthlyVolatility=None, count=0)

    # Group observation dates (each point[i] at UTC midnight represents prior calendar day close)
    month_bounds = {}
    for p in points[1:]:
        p_date_str = p.get('date')
        nav = _finite(p.get('nav'))
        if not p_date_str or nav is None:
            continue
        try:
            eff_day = date.fromisoformat(p_date_str) - timedelta(days=1)
        except ValueError:
            continue
        ym = eff_day.isoformat()[:7]
        if ym not in month_bounds:
            month_bounds[ym] = dict(month=ym, firstDay=eff_day, lastDay=eff_day, endNav=nav, days=1)
        else:
            b = month_bounds[ym]
            b['lastDay'] = eff_day
            b['endNav'] = nav
            b['days'] += 1

    rows = []
    prev_nav = 1.0
    for ym in sorted(month_bounds):
        b = month_bounds[ym]
        ret = b['endNav'] / prev_nav - 1.0 if prev_nav > 0 else None
        prev_nav = b['endNav']
        y, m = int(ym[:4]), int(ym[5:7])
        last_dom = calendar.monthrange(y, m)[1]
        is_partial = (b['firstDay'].day > 1) or (b['lastDay'].day < last_dom)
        rows.append(dict(
            month=ym,
            year=y,
            **{'return': _round(ret, 6)},
            startDate=b['firstDay'].isoformat(),
            endDate=b['lastDay'].isoformat(),
            days=b['days'],
            isPartial=is_partial,
        ))

    valid = [r for r in rows if r['return'] is not None]
    if not valid:
        return rows, dict(best=None, worst=None, positiveRate=None, monthlyVolatility=None, count=0)
    best = max(valid, key=lambda r: r['return'])
    worst = min(valid, key=lambda r: r['return'])
    pos_rate = sum(1 for r in valid if r['return'] > 0) / len(valid)
    m_vol = statistics.stdev([r['return'] for r in valid]) if len(valid) >= 2 else None
    summary = dict(
        best=dict(month=best['month'], **{'return': best['return']}),
        worst=dict(month=worst['month'], **{'return': worst['return']}),
        positiveRate=_round(pos_rate, 6),
        monthlyVolatility=_round(m_vol, 6),
        count=len(valid),
    )
    return rows, summary


def analyze_trades_and_winrate(trades, points, signals=None, decisions=None):
    """Calculate fee-adjusted weighted-average-cost realized P&L, win rate, and trade context."""
    ordered = sorted(trades or [], key=lambda t: (t.get('timestamp', 0), t.get('date', ''), t.get('symbol', '')))
    point_by_date = {p.get('date', ''): idx for idx, p in enumerate(points or [])}
    sorted_point_dates = [p.get('date', '') for p in (points or [])]

    sig_by_date = {}
    for s in (signals or []):
        d = s.get('date') or (
            datetime.fromtimestamp(s['timestamp'], timezone.utc).date().isoformat()
            if 'timestamp' in s else ''
        )
        if d:
            sig_by_date.setdefault(d, []).append(s)

    dec_by_date = decisions or {}

    # Track holdings in KRW cost basis (including fees and FX conversion fees)
    qty = {}
    cost_krw = {}
    enriched = []
    sell_count = 0
    buy_count = 0
    win_count = 0
    loss_count = 0
    realized_total = 0.0
    total_volume_krw = 0.0

    # Holding periods (entry date -> full exit date or end of backtest)
    entry_date = {}
    holding_durations = []

    for idx, t in enumerate(ordered):
        sym = t.get('symbol', '')
        side = t.get('side', '')
        units = _finite(t.get('units')) or 0.0
        gross_krw = _finite(t.get('amountKRW')) or 0.0
        fee_krw = _finite(t.get('feeKRW')) or 0.0
        fx_fee_krw = _finite(t.get('fxFeeKRW')) or 0.0
        total_cost_fee = fee_krw + fx_fee_krw
        total_volume_krw += gross_krw

        q_before = qty.get(sym, 0.0)
        c_before = cost_krw.get(sym, 0.0)
        realized_pnl = None
        realized_pct = None
        trade_type = side

        exec_day = (t.get('date') or '')[:10]
        sig_day = (t.get('signalAt') or '')[:10]

        if side == '매수':
            buy_count += 1
            trade_type = '신규 매수' if q_before <= 1e-10 else '분할·추가 매수'
            if q_before <= 1e-10 and exec_day:
                entry_date[sym] = exec_day
            qty[sym] = q_before + units
            cost_krw[sym] = c_before + gross_krw + total_cost_fee
        elif side == '매도':
            sell_count += 1
            sold_q = min(units, q_before) if q_before > 1e-12 else 0.0
            if sold_q > 1e-12 and q_before > 1e-12:
                avg_unit_cost_krw = c_before / q_before
                basis = avg_unit_cost_krw * sold_q
                net_proceeds = gross_krw - total_cost_fee
                realized_pnl = net_proceeds - basis
                realized_pct = realized_pnl / basis if basis > 1e-8 else None
                realized_total += realized_pnl
                if realized_pnl > 1e-6:
                    win_count += 1
                else:
                    loss_count += 1
                rem_q = max(0.0, q_before - sold_q)
                if rem_q <= 1e-10:
                    qty[sym] = 0.0
                    cost_krw[sym] = 0.0
                    trade_type = '전량 매도'
                    if sym in entry_date and exec_day:
                        try:
                            holding_durations.append(
                                max(1, (date.fromisoformat(exec_day) - date.fromisoformat(entry_date.pop(sym))).days)
                            )
                        except ValueError:
                            entry_date.pop(sym, None)
                else:
                    qty[sym] = rem_q
                    cost_krw[sym] = max(0.0, c_before - basis)
                    trade_type = '부분 매도'
            else:
                trade_type = '매도'

        # Match before/after weights from daily valuation points
        w_before = None
        w_after = None
        if points and exec_day:
            # Valuation points are UTC midnight; a trade on exec_day settles before next UTC midnight (exec_day + 1)
            try:
                next_day = (date.fromisoformat(exec_day) + timedelta(days=1)).isoformat()
            except ValueError:
                next_day = ''
            if exec_day in point_by_date:
                w_before = _round((points[point_by_date[exec_day]].get('weights') or {}).get(sym), 2)
            if next_day in point_by_date:
                w_after = _round((points[point_by_date[next_day]].get('weights') or {}).get(sym), 2)
            elif sorted_point_dates and exec_day >= sorted_point_dates[-1]:
                w_after = _round((points[-1].get('weights') or {}).get(sym), 2)

        # Attach saved AI/strategy reason without new AI calls
        reason = None
        dec_action = None
        dec_targets = None
        dec_entry = dec_by_date.get(sig_day)
        if dec_entry and isinstance(dec_entry.get('answer'), dict):
            ans = dec_entry['answer']
            reason = ans.get('reason')
            dec_action = ans.get('action')
            dec_targets = ans.get('targets')
        elif sig_day in sig_by_date:
            reasons = [s.get('reason') or s.get('action') for s in sig_by_date[sig_day] if s.get('reason') or s.get('action')]
            reason = ' / '.join(dict.fromkeys(reasons)) if reasons else None

        enriched.append(dict(
            index=idx,
            symbol=sym,
            name=t.get('name', sym),
            side=side,
            tradeType=trade_type,
            signalAt=t.get('signalAt'),
            signalDate=sig_day,
            date=t.get('date'),
            execDate=exec_day,
            price=_round(t.get('price'), 4),
            currency=t.get('currency'),
            units=_round(units, 6),
            amountKRW=_round(gross_krw, 2),
            fx=_round(t.get('fx'), 4),
            feeKRW=_round(fee_krw, 2),
            fxFeeKRW=_round(fx_fee_krw, 2),
            totalCostKRW=_round(total_cost_fee, 2),
            weightBefore=w_before,
            weightAfter=w_after,
            realizedPnlKRW=_round(realized_pnl, 2),
            realizedPnlPct=_round(realized_pct, 6),
            reason=reason,
            decisionAction=dec_action,
            decisionTargets=dec_targets,
        ))

    # Include still-open positions in average holding duration up to end of period
    if points and entry_date:
        last_day = points[-1].get('date', '')
        for sym, start_d in list(entry_date.items()):
            if qty.get(sym, 0.0) > 1e-10 and last_day:
                try:
                    holding_durations.append(
                        max(1, (date.fromisoformat(last_day) - date.fromisoformat(start_d)).days)
                    )
                except ValueError:
                    pass

    win_rate = (win_count / sell_count) if sell_count > 0 else None
    avg_hold_days = statistics.mean(holding_durations) if holding_durations else None

    return dict(
        trades=enriched,
        buyCount=buy_count,
        sellCount=sell_count,
        winCount=win_count,
        lossCount=loss_count,
        winRate=_round(win_rate, 6),
        realizedPnlKRW=_round(realized_total, 2) if sell_count > 0 else None,
        totalVolumeKRW=_round(total_volume_krw, 2),
        avgHoldingDays=_round(avg_hold_days, 1),
    )


def compute_cash_and_allocation(points, symbols):
    """Compute daily cash/asset allocation breakdown on points (100% sum check) and cash statistics."""
    if not points:
        return dict(
            points=[],
            stats=dict(avgCash=None, maxCash=None, minCash=None, fullCashDays=0,
                       fullCashRatio=None, avgInvested=None, avgHoldingsCount=None, topAsset=None,
                       maxSumErrorPct=0.0),
        )
    obs = points[:-1] if len(points) > 1 else points
    cash_ratios = []
    holding_counts = []
    asset_weight_sums = {s: 0.0 for s in symbols}
    enriched_points = []
    full_cash_days = 0
    max_sum_err = 0.0

    for p in points:
        val = _finite(p.get('value')) or 0.0
        ep = dict(p)
        if val > 0:
            fx = _finite(p.get('fx')) or 1.0
            cash_krw = _finite(p.get('cashKRW'))
            cash_usd = _finite(p.get('cashUSD'))
            total_cash = _finite(p.get('cash')) or 0.0

            if cash_krw is not None and cash_usd is not None:
                krw_pct = max(0.0, cash_krw / val * 100.0)
                usd_pct = max(0.0, (cash_usd * fx) / val * 100.0)
            else:
                krw_pct = max(0.0, total_cash / val * 100.0)
                usd_pct = 0.0
            cash_pct = max(0.0, total_cash / val * 100.0)
            raw_w = p.get('weights') or {}
            asset_sum = sum(max(0.0, _finite(w) or 0.0) for w in raw_w.values())
            max_sum_err = max(max_sum_err, abs((asset_sum + krw_pct + usd_pct) - 100.0))
            ep['cashKRWPct'] = _round(krw_pct, 2) or 0.0
            ep['cashUSDPct'] = _round(usd_pct, 2) or 0.0
            ep['cashPct'] = _round(cash_pct, 2) or 0.0
        else:
            ep['cashKRWPct'] = 0.0
            ep['cashUSDPct'] = 0.0
            ep['cashPct'] = 0.0
        enriched_points.append(ep)

    for p in obs:
        val = _finite(p.get('value')) or 0.0
        if val <= 0:
            continue
        cr = max(0.0, min(1.0, (_finite(p.get('cash')) or 0.0) / val))
        cash_ratios.append(cr)
        if cr >= 0.999:
            full_cash_days += 1
        raw_w = p.get('weights') or {}
        held = 0
        for s in symbols:
            w = max(0.0, _finite(raw_w.get(s)) or 0.0)
            asset_weight_sums[s] = asset_weight_sums.get(s, 0.0) + w
            if w > 0.1:
                held += 1
        holding_counts.append(held)

    if not cash_ratios:
        return dict(points=enriched_points, stats=dict(
            avgCash=None, maxCash=None, minCash=None, fullCashDays=0,
            fullCashRatio=None, avgInvested=None, avgHoldingsCount=None, topAsset=None,
            maxSumErrorPct=_round(max_sum_err, 4),
        ))

    avg_cash = statistics.mean(cash_ratios)
    avg_weights = {s: w / len(cash_ratios) for s, w in asset_weight_sums.items()}
    top_sym = None
    if avg_weights:
        cand = max(avg_weights.items(), key=lambda kv: kv[1])
        if cand[1] > 0.1:
            top_sym = dict(symbol=cand[0], avgWeightPct=_round(cand[1], 2))

    return dict(
        points=enriched_points,
        stats=dict(
            avgCash=_round(avg_cash, 6),
            maxCash=_round(max(cash_ratios), 6),
            minCash=_round(min(cash_ratios), 6),
            fullCashDays=full_cash_days,
            fullCashRatio=_round(full_cash_days / len(cash_ratios), 6),
            avgInvested=_round(1.0 - avg_cash, 6),
            avgHoldingsCount=_round(statistics.mean(holding_counts), 2) if holding_counts else 0.0,
            topAsset=top_sym,
            avgAssetWeights={s: _round(v, 2) for s, v in avg_weights.items()},
            maxSumErrorPct=_round(max_sum_err, 4),
        ),
    )


def _rank_items(items, key_fn, higher_is_better=True):
    """Competition ranking (1, 1, 3). None/non-finite values are excluded (rank=None)."""
    valid = []
    for item in items:
        v = _finite(key_fn(item))
        if v is not None:
            valid.append((item, v))
    valid.sort(key=lambda pair: (-pair[1] if higher_is_better else pair[1], pair[0]['label']))
    ranked = []
    prev_val = None
    prev_rank = 0
    for idx, (item, val) in enumerate(valid, 1):
        if prev_val is not None and math.isclose(val, prev_val, rel_tol=1e-9, abs_tol=1e-9):
            rank = prev_rank
        else:
            rank = idx
            prev_rank = rank
            prev_val = val
        ranked.append(dict(id=item['id'], label=item['label'], category=item.get('category'), value=val, rank=rank))
    return ranked


def _pick_highlight(items, key_fn, higher_is_better=True):
    ranked = _rank_items(items, key_fn, higher_is_better=higher_is_better)
    if not ranked:
        return None
    winners = [r for r in ranked if r['rank'] == 1]
    return dict(
        winners=[dict(id=w['id'], label=w['label']) for w in winners],
        value=winners[0]['value'],
        tied=len(winners) > 1,
    )


def compute_rankings_and_highlights(strategy_rows, blocked_ids=None):
    """Build KPI highlight cards and 3-pillar strategy rankings with tie handling, excluding failed strategies."""
    blocked = set(blocked_ids or ())
    ok = [r for r in strategy_rows if r.get('status') == 'completed' and r.get('metrics') and r.get('id') not in blocked]

    highlights = dict(
        bestReturn=_pick_highlight(ok, lambda r: r['metrics'].get('twr'), higher_is_better=True),
        lowestMdd=_pick_highlight(ok, lambda r: abs(r['metrics']['mdd']) if _finite(r['metrics'].get('mdd')) is not None else None, higher_is_better=False),
        bestSharpe=_pick_highlight(ok, lambda r: r['metrics'].get('sharpe'), higher_is_better=True),
        lowestCost=_pick_highlight(ok, lambda r: r['metrics'].get('cost'), higher_is_better=False),
    )

    rankings = dict(
        profitability=dict(
            twr=_rank_items(ok, lambda r: r['metrics'].get('twr'), higher_is_better=True),
            cagr=_rank_items(ok, lambda r: r['metrics'].get('cagr'), higher_is_better=True),
        ),
        riskControl=dict(
            mdd=_rank_items(ok, lambda r: abs(r['metrics']['mdd']) if _finite(r['metrics'].get('mdd')) is not None else None, higher_is_better=False),
            downsideVolatility=_rank_items(ok, lambda r: r['metrics'].get('downsideVolatility'), higher_is_better=False),
        ),
        efficiency=dict(
            sharpe=_rank_items(ok, lambda r: r['metrics'].get('sharpe'), higher_is_better=True),
            sortino=_rank_items(ok, lambda r: r['metrics'].get('sortino'), higher_is_better=True),
            monthlyVolatility=_rank_items(ok, lambda r: r['metrics'].get('monthlyVolatility'), higher_is_better=False),
        ),
    )
    return highlights, rankings


def _decision_direction_map(answer, prior_weights, symbols):
    """Classify each symbol's intended direction from an AI decision without conflating HOLD and SELL."""
    if not answer:
        return None
    action = answer.get('action')
    if action == 'HOLD':
        return {s: 0 for s in symbols}
    if action != 'TARGET':
        return None
    targets = {t['symbol']: float(t['pct']) for t in (answer.get('targets') or []) if 'symbol' in t and 'pct' in t}
    dirs = {}
    for s in symbols:
        cur = float(prior_weights.get(s, 0.0))
        tgt = targets.get(s, 0.0)
        diff = tgt - cur
        if diff > 0.5:
            dirs[s] = 1   # buy intent
        elif diff < -0.5:
            dirs[s] = -1  # sell intent
        else:
            dirs[s] = 0   # maintain
    return dirs


def compute_ai_comparison(data_obj, enriched_rows):
    """Build AI model behavior table, weekly decision comparison, and inter-model agreement matrix."""
    cfg = data_obj.get('config') or {}
    if not cfg.get('weekly'):
        return None
    symbols = cfg.get('symbols') or []
    calendar_days = data_obj.get('calendar') or []
    models = cfg.get('aiVariants') or cfg.get('tradeModels') or (['gpt-5.4-mini'] if 'agent' in (cfg.get('choices') or []) else [])
    if not models or 'agent' not in (cfg.get('choices') or []) or cfg.get('preview'):
        return None

    def history_for(model):
        if model == models[0]:
            return data_obj.get('decisions') or {}
        return (data_obj.get('otherDecisions') or {}).get(model) or {}

    row_by_model = {r.get('variant') or r.get('model'): r for r in enriched_rows if r.get('category') == 'agent' and r.get('model')}

    # 1) Model behavior summary table
    model_behaviors = []
    for m in models:
        hist = history_for(m)
        row = row_by_model.get(m)
        label = row['label'] if row else m.replace('gpt', 'GPT').replace('-mini', ' mini').replace('-nano', ' nano')
        total_dec = len(hist)
        target_dec = 0
        hold_dec = 0
        target_no_fill = 0
        fills_by_day = {}
        if row:
            for t in (row.get('enrichedTrades') or []):
                fills_by_day.setdefault(t.get('signalDate', ''), []).append(t)

        for d, rec in hist.items():
            ans = (rec or {}).get('answer') or {}
            if ans.get('action') == 'HOLD':
                hold_dec += 1
            elif ans.get('action') == 'TARGET':
                target_dec += 1
                if not fills_by_day.get(d):
                    target_no_fill += 1

        missing_dec = max(0, len(calendar_days) - total_dec)
        tm = (row or {}).get('tradeSummary') or {}
        cs = (row or {}).get('cashStats') or {}
        rm = (row or {}).get('metrics') or {}
        model_behaviors.append(dict(
            model=m,
            id=row['id'] if row else 'agent:' + m,
            label=label,
            status=row['status'] if row else 'pending',
            totalDecisions=total_dec,
            missingDecisions=missing_dec,
            targetDecisions=target_dec,
            holdDecisions=hold_dec,
            targetNoFillCount=target_no_fill,
            buyCount=tm.get('buyCount', 0),
            sellCount=tm.get('sellCount', 0),
            avgCash=cs.get('avgCash'),
            avgHoldingsCount=cs.get('avgHoldingsCount'),
            topAsset=cs.get('topAsset'),
            avgHoldingDays=tm.get('avgHoldingDays'),
            totalCostKRW=_round(rm.get('cost'), 2),
        ))

    # 2) Weekly side-by-side records + per-date prior weights for direction classification
    weekly_records = {}
    dir_cache = {m: {} for m in models}
    target_weight_cache = {m: {} for m in models}
    market = data_obj.get('market') or {}

    for d in calendar_days:
        ts_key = None
        try:
            ts_int = int(datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp())
            ts_key = str(ts_int) if str(ts_int) in market else (ts_int if ts_int in market else None)
        except ValueError:
            ts_key = None
        m_snap = market.get(ts_key) if ts_key is not None else None

        entries = {}
        for m in models:
            hist = history_for(m)
            rec = hist.get(d)
            ans = (rec or {}).get('answer')
            row = row_by_model.get(m)
            prior_point = None
            fills = []
            if row:
                for p in (row.get('points') or []):
                    if p.get('date') == d:
                        prior_point = p
                        break
                fills = [t for t in (row.get('enrichedTrades') or []) if t.get('signalDate') == d]

            prior_w = (prior_point.get('weights') or {}) if prior_point else {}
            prior_cash_pct = (
                _round(prior_point['cash'] / prior_point['value'] * 100.0, 2)
                if prior_point and (_finite(prior_point.get('value')) or 0) > 0
                else None
            )

            # Classify 3 no-trade / execution states explicitly
            if not ans:
                trade_state = 'failed_or_missing'
                trade_state_label = '판단 미생성 (호출 실패·중단 또는 대기)'
            elif ans.get('action') == 'HOLD':
                trade_state = 'hold'
                trade_state_label = 'HOLD 선택 (기존 보유 유지)'
            elif fills:
                trade_state = 'filled'
                trade_state_label = f'목표 비중 제안 후 {len(fills)}건 체결'
            else:
                trade_state = 'target_no_fill'
                trade_state_label = '목표 비중 제안 (실제 체결 없음)'

            targets_map = None
            if ans and ans.get('action') == 'TARGET':
                targets_map = {t['symbol']: t['pct'] for t in (ans.get('targets') or [])}
                target_weight_cache[m][d] = targets_map
            elif ans and ans.get('action') == 'HOLD' and prior_point:
                # Effective target on HOLD is current allocation
                eff = {s: round(float(prior_w.get(s, 0.0)), 2) for s in symbols}
                eff['cash'] = prior_cash_pct if prior_cash_pct is not None else 0.0
                target_weight_cache[m][d] = eff

            dirs = _decision_direction_map(ans, prior_w, symbols)
            if dirs is not None:
                dir_cache[m][d] = dirs

            entries[m] = dict(
                model=m,
                label=row['label'] if row else m,
                action=ans.get('action') if ans else None,
                targets=targets_map,
                reason=ans.get('reason') if ans else None,
                refs=ans.get('refs') if ans else None,
                reused=bool((rec or {}).get('reused')),
                priorWeights={s: _round(prior_w.get(s, 0.0), 2) for s in symbols} if prior_point else None,
                priorCashPct=prior_cash_pct,
                fills=fills,
                tradeState=trade_state,
                tradeStateLabel=trade_state_label,
            )

        weekly_records[d] = dict(date=d, market=m_snap, models=entries)

    # 3) Inter-model agreement matrix (pairs of models)
    agreement_pairs = []
    if len(models) >= 2:
        for i in range(len(models)):
            for j in range(i + 1, len(models)):
                ma, mb = models[i], models[j]
                ha, hb = history_for(ma), history_for(mb)
                valid_weeks = 0
                action_same = 0
                buy_union = buy_same = 0
                sell_union = sell_same = 0
                weight_gaps = []

                for d in calendar_days:
                    aa = (ha.get(d) or {}).get('answer')
                    ab = (hb.get(d) or {}).get('answer')
                    if not aa or not ab:
                        continue
                    valid_weeks += 1
                    if aa.get('action') == ab.get('action'):
                        action_same += 1

                    da = dir_cache[ma].get(d)
                    db = dir_cache[mb].get(d)
                    if da is not None and db is not None:
                        for s in symbols:
                            if da[s] == 1 or db[s] == 1:
                                buy_union += 1
                                if da[s] == 1 and db[s] == 1:
                                    buy_same += 1
                            if da[s] == -1 or db[s] == -1:
                                sell_union += 1
                                if da[s] == -1 and db[s] == -1:
                                    sell_same += 1

                    wa = target_weight_cache[ma].get(d)
                    wb = target_weight_cache[mb].get(d)
                    if wa is not None and wb is not None:
                        keys = [*symbols, 'cash']
                        # L1/2 distance in percentage points (0..100%p)
                        l1_half = sum(abs(float(wa.get(k, 0.0)) - float(wb.get(k, 0.0))) for k in keys) / 2.0
                        weight_gaps.append(l1_half)

                agreement_pairs.append(dict(
                    modelA=ma,
                    modelB=mb,
                    labelA=(row_by_model.get(ma) or {}).get('label', ma),
                    labelB=(row_by_model.get(mb) or {}).get('label', mb),
                    validWeeks=valid_weeks,
                    totalWeeks=len(calendar_days),
                    actionAgreementRate=_round(action_same / valid_weeks, 6) if valid_weeks else None,
                    buyAgreementRate=_round(buy_same / buy_union, 6) if buy_union else None,
                    buyOpportunities=buy_union,
                    sellAgreementRate=_round(sell_same / sell_union, 6) if sell_union else None,
                    sellOpportunities=sell_union,
                    avgWeightGapPctPoints=_round(statistics.mean(weight_gaps), 2) if weight_gaps else None,
                ))

    return dict(
        models=models,
        modelLabels={m: (row_by_model.get(m) or {}).get('label', m) for m in models},
        behaviors=model_behaviors,
        weekly=weekly_records,
        agreement=agreement_pairs,
    )


def _format_price_series(series_map, start_str, end_str):
    """Build chart-ready adjusted-close series with SMA20/SMA60 (and optional real OHLCV if present)."""
    out = {}
    if not series_map:
        return out
    for sym, item in series_map.items():
        if not isinstance(item, dict) or not item.get('bars'):
            continue
        bars = sorted(item['bars'], key=lambda b: b.get('ts', 0))
        closes = []
        formatted = []
        has_ohlc = True
        has_volume = False
        for b in bars:
            d = b.get('date')
            p = _finite(b.get('price'))
            if not d or p is None:
                continue
            closes.append(p)
            sma20 = sum(closes[-20:]) / 20.0 if len(closes) >= 20 else None
            sma60 = sum(closes[-60:]) / 60.0 if len(closes) >= 60 else None
            o = _finite(b.get('open'))
            h = _finite(b.get('high'))
            l = _finite(b.get('low'))
            c = _finite(b.get('close'))
            vol = _finite(b.get('volume'))
            if o is None or h is None or l is None or c is None:
                has_ohlc = False
            if vol is not None:
                has_volume = True
            if start_str and d < start_str:
                continue
            if end_str and d > end_str:
                continue
            rec = dict(date=d, price=_round(p, 4), sma20=_round(sma20, 4), sma60=_round(sma60, 4))
            if o is not None and h is not None and l is not None and c is not None:
                rec.update(open=_round(o, 4), high=_round(h, 4), low=_round(l, 4), close=_round(c, 4))
            if vol is not None:
                rec['volume'] = _round(vol, 2)
            formatted.append(rec)
        if formatted:
            out[sym] = dict(
                symbol=sym,
                name=item.get('name', sym),
                currency=item.get('currency', 'KRW'),
                market=item.get('market', ''),
                source=item.get('source', ''),
                adjustment=item.get('adjustment', 'total_return'),
                basisLabel='배당·분할 반영 수정종가 기준 모의 체결',
                hasOHLC=has_ohlc,
                hasVolume=has_volume,
                bars=formatted,
            )
    return out


def load_price_series(data_obj, owner_id=None):
    """Load real historical prices for chart display from snapshot or local cache (no AI calls, no DB writes)."""
    cfg = data_obj.get('config') or {}
    symbols = cfg.get('symbols') or []
    start_str = cfg.get('start') or ''
    end_str = cfg.get('end') or ''
    if not symbols:
        return {}

    # 1) Prefer already embedded priceSeries
    if isinstance(data_obj.get('priceSeries'), dict) and data_obj['priceSeries']:
        return data_obj['priceSeries']

    # 2) Prefer frozen snapshot saved during weekly_hub execution
    run_id = data_obj.get('id')
    if run_id and owner_id:
        try:
            snap_series, _ = lab.snapshot_load(run_id, owner_id)
            if isinstance(snap_series, dict) and snap_series:
                return _format_price_series(snap_series, start_str, end_str)
        except Exception:
            pass

    # 3) Fallback to local SQLite datasets cache (read-only, no external network calls)
    series_map = {}
    try:
        with data.connection() as con:
            for sym in symbols:
                # Prefer user upload if present, else any cached dataset covering the period
                row = con.execute('SELECT payload FROM datasets WHERE key=?', ('upload:' + sym,)).fetchone()
                if row:
                    series_map[sym] = json.loads(row[0])
                    continue
                rows = con.execute(
                    'SELECT payload FROM datasets WHERE symbol=? ORDER BY updated DESC LIMIT 10',
                    (sym,),
                ).fetchall()
                best = None
                for r in rows:
                    cand = json.loads(r[0])
                    bars = cand.get('bars') or []
                    if not bars:
                        continue
                    dates = [b.get('date', '') for b in bars]
                    if dates[0] <= start_str and dates[-1] >= end_str:
                        best = cand
                        break
                    if best is None:
                        best = cand
                if best is not None:
                    series_map[sym] = best
    except Exception:
        pass

    return _format_price_series(series_map, start_str, end_str)


def enrich_hub_result(data_obj, owner_id=None):
    """Return a non-mutating enriched copy of a hub/weekly result with analytics & priceSeries."""
    if not isinstance(data_obj, dict) or data_obj.get('kind') != 'hub':
        return data_obj

    cfg = data_obj.get('config') or {}
    symbols = cfg.get('symbols') or []
    capital = _finite(cfg.get('capital')) or 0.0
    risk_free = (_finite(cfg.get('riskFree')) or 0.0) / 100.0
    start_str = cfg.get('start') or ''
    end_str = cfg.get('end') or ''
    models = cfg.get('aiVariants') or cfg.get('tradeModels') or (['gpt-5.4-mini'] if cfg.get('weekly') else [])

    def decisions_for_row(row):
        if row.get('category') != 'agent':
            return None
        m = row.get('variant') or row.get('model') or (models[0] if models else None)
        if not m:
            return None
        if models and m == models[0]:
            return data_obj.get('decisions') or {}
        return (data_obj.get('otherDecisions') or {}).get(m) or {}

    enriched_rows = []
    all_months = set()

    for row in (data_obj.get('results') or []):
        r = dict(row)
        if r.get('status') != 'completed' or not r.get('metrics'):
            enriched_rows.append(r)
            continue

        points = r.get('points') or []
        trades = r.get('trades') or []
        signals = r.get('signals') or []
        m = dict(r['metrics'])

        daily_rets = _daily_returns(points, capital)
        downside_vol, sortino = compute_downside_and_sortino(daily_rets, risk_free=risk_free)
        dd_info = compute_drawdown_analysis(points)
        monthly_rows, monthly_summary = compute_monthly_details(points, start_str, end_str)
        for mr in monthly_rows:
            all_months.add(mr['month'])

        trade_analysis = analyze_trades_and_winrate(trades, points, signals=signals, decisions=decisions_for_row(r))
        alloc_info = compute_cash_and_allocation(points, symbols)

        avg_val = statistics.mean([_finite(p.get('value')) for p in points if _finite(p.get('value')) is not None]) if points else None
        total_vol = trade_analysis['totalVolumeKRW'] or 0.0
        turnover = (total_vol / 2.0 / avg_val) if (avg_val and avg_val > 0) else None
        cost_ratio = ((_finite(m.get('cost')) or 0.0) / capital) if capital > 0 else None

        # Merge new derived metrics without overwriting existing engine values
        m['downsideVolatility'] = downside_vol
        m['sortino'] = sortino
        m['winRate'] = trade_analysis['winRate']
        m['buyCount'] = trade_analysis['buyCount']
        m['sellCount'] = trade_analysis['sellCount']
        m['winCount'] = trade_analysis['winCount']
        m['lossCount'] = trade_analysis['lossCount']
        m['realizedPnlKRW'] = trade_analysis['realizedPnlKRW']
        m['totalVolumeKRW'] = trade_analysis['totalVolumeKRW']
        m['turnover'] = _round(turnover, 4)
        m['costToCapitalRatio'] = _round(cost_ratio, 6)
        if m.get('avgCash') is None:
            m['avgCash'] = alloc_info['stats']['avgCash']
        m['monthlyVolatility'] = monthly_summary['monthlyVolatility']
        m['positiveMonthRate'] = monthly_summary['positiveRate']

        r['metrics'] = m
        r['points'] = alloc_info['points']
        r['drawdownAnalysis'] = dd_info
        r['monthlyDetails'] = monthly_rows
        r['monthlySummary'] = monthly_summary
        r['enrichedTrades'] = trade_analysis['trades']
        r['tradeSummary'] = {k: v for k, v in trade_analysis.items() if k != 'trades'}
        r['cashStats'] = alloc_info['stats']
        enriched_rows.append(r)

    val = validation.validate_run({**data_obj, 'results': enriched_rows}, owner_id=owner_id)
    blocked_ids = set(val.get('blockedStrategyIds') or [])
    highlights, rankings = compute_rankings_and_highlights(enriched_rows, blocked_ids=blocked_ids)
    ai_comparison = compute_ai_comparison(data_obj, enriched_rows)
    price_mismatch = val['dataQuality']['status'] in ('fail','unverifiable')
    price_series = {} if price_mismatch else load_price_series(data_obj, owner_id=owner_id)

    analytics = dict(
        version='analytics-1.0',
        annualization=365,
        riskFreeRate=risk_free,
        months=sorted(all_months),
        highlights=highlights,
        rankings=rankings,
        aiComparison=ai_comparison,
        blockedStrategyIds=sorted(blocked_ids),
        metricDefinitions=dict(
            twr='외부 현금흐름(납입) 영향을 제거한 시간가중 누적수익률입니다.',
            cagr='달력일 365일 기준으로 연환산한 복리수익률입니다.',
            mdd='투자 기간 중 직전 최고점 대비 최대 하락 폭입니다.',
            volatility='일별 수익률 표본 표준편차에 √365를 곱한 연환산 변동성입니다.',
            downsideVolatility='일별 무위험수익률 미만 하방 편차의 제곱평균제곱근에 √365를 곱한 하방 변동성입니다.',
            sharpe='(일별 평균수익률 − 일별 무위험수익률) ÷ 일별 표준편차 × √365. 변동성이 0이면 계산하지 않습니다.',
            sortino='(일별 평균수익률 − 일별 무위험수익률) ÷ 일별 하방편차 × √365. 하방편차가 0이면 계산하지 않습니다.',
            winRate='매도 체결 건수 중 수수료·환전비용을 반영한 평균매입단가 대비 실현손익이 양수(+)인 비율입니다. 매도가 없으면 — 표시합니다.',
            turnover='(총 매매대금 ÷ 2) ÷ 기간 평균 평가금액 기준의 단방향 포트폴리오 회전율입니다.',
            avgCash='투자 기간 동안 매일 평가액 대비 원화+외화 현금 보유 비율의 평균입니다.',
        ),
    )

    out = dict(data_obj)
    out['results'] = enriched_rows
    out['analytics'] = analytics
    out['priceSeries'] = price_series
    out['priceSeriesMismatch'] = price_mismatch
    out['validation'] = val
    # Old free-text reports cannot be safely redacted by strategy name.
    report_ids = set(data_obj.get('reportStrategyIds') or [])
    eligible_ids = {r.get('id') for r in enriched_rows if r.get('status')=='completed'} - blocked_ids
    if (data_obj.get('report') or data_obj.get('comparison')) and (
            (blocked_ids and not report_ids) or not report_ids.issubset(eligible_ids)):
        out.pop('report', None)
        out.pop('comparison', None)
        out['reportBlockedReason'] = '검증에서 제외된 전략이 포함될 수 있어 기존 종합 해설을 숨겼습니다.'
    return out
