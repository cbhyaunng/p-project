"""12 reference benchmarks & independent validation suite (BACKTEST_VALIDATION.md v1.0).

Covers CASH-01, BUY-01, FLOW-01, FX-01, FEE-01, DD-01, TIME-01, TIME-02, CAL-01,
DATA-01, REPLAY-01, FAIL-01 without making any live network or paid AI calls.
"""
import copy
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import backtest_engine as engine
from backtest_types import InputError, timestamp
import data_service as data
import experiment_lab as lab
import strategy_analytics as analytics
import validation
import weekly_hub


def _bars(pairs, hour=21):
    out = []
    for d_str, price in pairs:
        d = date.fromisoformat(d_str)
        ts = int(datetime(d.year, d.month, d.day, hour, tzinfo=timezone.utc).timestamp())
        out.append(dict(ts=ts, date=d_str, price=price))
    return out


def _series(symbol, currency, pairs, hour=21, name=None, stale=False, version='v1'):
    return dict(
        symbol=symbol, name=name or symbol, currency=currency,
        market='US' if currency == 'USD' else 'KR',
        source='test', adjustment='total_return', stale=stale, version=version,
        bars=_bars(pairs, hour=hour),
    )


def _wrap_hub(row, symbols, start_str, end_str, capital, risk_free=0.0, extra_rows=None):
    rows = [dict(row, id=row.get('id', 's1'), label=row.get('label', '전략1'), status='completed', category='custom', cashflowMode='initial_only')]
    for idx, er in enumerate(extra_rows or [], start=2):
        rows.append(dict(er, id=er.get('id', f's{idx}'), label=er.get('label', f'전략{idx}'), status='completed', category='rules', cashflowMode='initial_only'))
    return dict(
        id='val-test-run',
        kind='hub',
        config=dict(symbols=symbols, start=start_str, end=end_str, capital=capital, riskFree=risk_free),
        results=rows,
    )


class BacktestValidationBenchmarksTest(unittest.TestCase):
    def test_cash_01_full_cash_zero_trades(self):
        """CASH-01: 100만 원 전액 현금 유지 -> 100만, 수익률 0%, MDD 0%, 거래 0건, 샤프/승률 None."""
        s = {'AAA': _series('AAA', 'KRW', [('2025-01-02', 10000), ('2025-01-03', 10500), ('2025-01-06', 9800)])}
        cand = dict(family='decisions', weights={'AAA': 1.0}, decisions=[dict(date='2025-01-03', weights={'AAA': 0.0})])
        res = engine.simulate(cand, s, [], date(2025, 1, 3), date(2025, 1, 6), 1_000_000)
        m = res['metrics']
        self.assertAlmostEqual(m['final'], 1_000_000.0, places=6)
        self.assertAlmostEqual(m['twr'], 0.0, places=10)
        self.assertAlmostEqual(m['mdd'], 0.0, places=10)
        self.assertEqual(m['trades'], 0)
        self.assertIsNone(m['sharpe'])

        hub_obj = _wrap_hub(res, ['AAA'], '2025-01-03', '2025-01-06', 1_000_000)
        v = validation.validate_run(hub_obj, series_map=s, fx_bars=[])
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')
        self.assertIsNone(validation.recompute_metrics(res['points'], res['trades'], 1_000_000)['winRate'])
        self.assertIsNone(validation.recompute_metrics(res['points'], res['trades'], 1_000_000)['sharpe'])

    def test_buy_01_simple_buy_and_hold_10pct(self):
        """BUY-01: 100만 원 -> 1만 원 전액 매수 -> 1만 1천 원 종료 -> 수량 100, 최종 110만 원, 수익률 10%."""
        s = {'AAA': _series('AAA', 'KRW', [('2025-01-02', 10000), ('2025-01-03', 10000), ('2025-01-06', 11000)])}
        res = engine.simulate(dict(family='allocation', weights={'AAA': 1.0}), s, [], date(2025, 1, 3), date(2025, 1, 6), 1_000_000)
        self.assertAlmostEqual(res['holdings'][0]['units'], 100.0, places=8)
        self.assertAlmostEqual(res['metrics']['final'], 1_100_000.0, places=6)
        self.assertAlmostEqual(res['metrics']['twr'], 0.10, places=8)
        v = validation.validate_run(_wrap_hub(res, ['AAA'], '2025-01-03', '2025-01-06', 1_000_000), series_map=s, fx_bars=[])
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')

    def test_flow_01_external_deposit_twr_vs_simple(self):
        """FLOW-01: 100만->110만 시점에 100만 추가 납입, 다음 날 189만 -> 납입 200만, 손익 -11만, 단순 -5.5%, TWR -1%, MDD -10%."""
        # Day1(01-03): buy 100u @ 10,000 -> Day2(01-06): price 11,000 (val 1,100,000) -> 01-07 00:00 deposit 1,000,000 (val 2,100,000),
        # 01-07 close price 11,000 -> buy 1,000,000/11,000 u -> total 190.9090909u @ 9,900 on 01-08 -> val 1,890,000!
        s = {'AAA': _series('AAA', 'KRW', [
            ('2025-01-02', 10000),
            ('2025-01-03', 10000),
            ('2025-01-06', 11000),
            ('2025-01-07', 11000),
            ('2025-01-08', 9900),
        ])}
        sched = [
            dict(date='2025-01-03', deposit=1_000_000, initialPurchase=1_000_000),
            dict(date='2025-01-07', deposit=1_000_000, initialPurchase=0),
        ]
        res = engine.simulate(dict(family='allocation', weights={'AAA': 1.0}), s, [], date(2025, 1, 3), date(2025, 1, 8), 1_000_000, schedule=sched)
        m = res['metrics']
        self.assertAlmostEqual(m['contributed'], 2_000_000.0, places=4)
        self.assertAlmostEqual(m['final'], 1_890_000.0, places=4)
        self.assertAlmostEqual(m['profit'], -110_000.0, places=4)
        self.assertAlmostEqual(m['simpleReturn'], -0.055, places=6)
        self.assertAlmostEqual(m['twr'], -0.01, places=6)
        self.assertAlmostEqual(m['mdd'], -0.10, places=6)
        v = validation.validate_run(_wrap_hub(res, ['AAA'], '2025-01-03', '2025-01-08', 1_000_000), series_map=s, fx_bars=[])
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')

    def test_fx_01_currency_gain_with_flat_usd_price(self):
        """FX-01: 130만 원, $100 x 10단위, 환율 1,300 -> 1,430, 현지 가격 고정 -> 평가액 143만 원, 원화 수익률 10%."""
        s = {'US1': _series('US1', 'USD', [('2025-01-02', 100.0), ('2025-01-03', 100.0), ('2025-01-06', 100.0)])}
        fx = _bars([('2025-01-02', 1300.0), ('2025-01-03', 1300.0), ('2025-01-06', 1430.0)])
        res = engine.simulate(dict(family='allocation', weights={'US1': 1.0}), s, fx, date(2025, 1, 3), date(2025, 1, 6), 1_300_000)
        self.assertAlmostEqual(res['holdings'][0]['units'], 10.0, places=8)
        self.assertAlmostEqual(res['metrics']['final'], 1_430_000.0, places=4)
        self.assertAlmostEqual(res['metrics']['twr'], 0.10, places=8)
        v = validation.validate_run(_wrap_hub(res, ['US1'], '2025-01-03', '2025-01-06', 1_300_000), series_map=s, fx_bars=fx)
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')

    def test_fee_01_buy_fee_exact_accounting(self):
        """FEE-01: 예산 100만 1천 원, 매수가 1만 원, 수수료 0.1% -> 100단위, 수수료 1천 원, 현금 0원, 평가액 100만 원."""
        s = {'AAA': _series('AAA', 'KRW', [('2025-01-02', 10000), ('2025-01-03', 10000), ('2025-01-06', 10000)])}
        res = engine.simulate(dict(family='allocation', weights={'AAA': 1.0}), s, [], date(2025, 1, 3), date(2025, 1, 6), 1_001_000, fee_kr=0.001)
        self.assertAlmostEqual(res['holdings'][0]['units'], 100.0, places=8)
        self.assertAlmostEqual(res['metrics']['tradeCost'], 1000.0, places=6)
        self.assertAlmostEqual(res['metrics']['cashKRW'], 0.0, places=6)
        self.assertAlmostEqual(res['metrics']['final'], 1_000_000.0, places=4)
        v = validation.validate_run(_wrap_hub(res, ['AAA'], '2025-01-03', '2025-01-06', 1_001_000), series_map=s, fx_bars=[])
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')

    def test_dd_01_drawdown_minus_25pct_unrecovered(self):
        """DD-01: 기준가 1 -> 1.2 -> 0.9 -> 1.1 -> MDD -25%, 미회복."""
        s = {'AAA': _series('AAA', 'KRW', [
            ('2025-01-02', 10000),
            ('2025-01-03', 10000),
            ('2025-01-06', 12000),
            ('2025-01-07', 9000),
            ('2025-01-08', 11000),
        ])}
        res = engine.simulate(dict(family='allocation', weights={'AAA': 1.0}), s, [], date(2025, 1, 3), date(2025, 1, 8), 1_000_000)
        self.assertAlmostEqual(res['metrics']['mdd'], -0.25, places=8)
        dd = analytics.compute_drawdown_analysis(res['points'])
        self.assertAlmostEqual(dd['mdd'], -0.25, places=6)
        self.assertFalse(dd['recovered'])
        self.assertIsNone(dd['recoveryDate'])
        v = validation.validate_run(_wrap_hub(res, ['AAA'], '2025-01-03', '2025-01-08', 1_000_000), series_map=s, fx_bars=[])
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')

    def test_time_01_future_bar_removal_does_not_alter_past_trades(self):
        """TIME-01 (P0 핵심): 1월 8일 B 시세 행 제거/변조가 1월 6일 A 매수·1월 7일 A 매도를 절대 바꾸지 않아야 한다."""
        base_series = {
            'A': _series('A', 'KRW', [('2025-01-05', 10000), ('2025-01-06', 10000), ('2025-01-07', 11000), ('2025-01-08', 11500)]),
            'B': _series('B', 'KRW', [('2025-01-05', 10000), ('2025-01-06', 10000), ('2025-01-07', 10000), ('2025-01-08', 10500)]),
        }
        # Remove B's 2025-01-08 bar (so on 2025-01-07 sell A -> want to buy B on next trading day, which no longer exists in period!)
        no_future_b = copy.deepcopy(base_series)
        no_future_b['B']['bars'] = [b for b in no_future_b['B']['bars'] if b['date'] != '2025-01-08']

        # Also test removing A's 2025-01-08 bar as documented in design section 2
        no_future_a = copy.deepcopy(base_series)
        no_future_a['A']['bars'] = [b for b in no_future_a['A']['bars'] if b['date'] != '2025-01-08']

        # Decisions: 01-06 buy 100% A, 01-07 rotate to 100% B
        cand = dict(
            family='decisions',
            weights={'A': 0.5, 'B': 0.5},
            decisions=[
                dict(date='2025-01-06', weights={'A': 1.0, 'B': 0.0}),
                dict(date='2025-01-07', weights={'A': 0.0, 'B': 1.0}),
            ],
        )
        r_full = engine.simulate(cand, base_series, [], date(2025, 1, 6), date(2025, 1, 8), 1_000_000)
        r_cut_b = engine.simulate(cand, no_future_b, [], date(2025, 1, 6), date(2025, 1, 8), 1_000_000)
        r_cut_a = engine.simulate(cand, no_future_a, [], date(2025, 1, 6), date(2025, 1, 8), 1_000_000)

        # In ALL three runs, trades up through 2025-01-07 MUST be identical (Jan 6 buy A, Jan 7 sell A)
        early_full = [(t['date'], t['symbol'], t['side'], round(t['units'], 8), round(t['amountKRW'], 2)) for t in r_full['trades'] if t['date'][:10] <= '2025-01-07']
        early_cut_b = [(t['date'], t['symbol'], t['side'], round(t['units'], 8), round(t['amountKRW'], 2)) for t in r_cut_b['trades'] if t['date'][:10] <= '2025-01-07']
        early_cut_a = [(t['date'], t['symbol'], t['side'], round(t['units'], 8), round(t['amountKRW'], 2)) for t in r_cut_a['trades'] if t['date'][:10] <= '2025-01-07']

        self.assertEqual(len(early_full), 2)
        self.assertEqual(early_full[0][1:3], ('A', '매수'))
        self.assertEqual(early_full[1][1:3], ('A', '매도'))
        self.assertEqual(early_full, early_cut_b, '1월 8일 B 시세 제거가 1월 7일 A 매도에 영향을 주었습니다!')
        self.assertEqual(early_full, early_cut_a, '1월 8일 A 시세 제거가 1월 7일 A 매도에 영향을 주었습니다!')

        # Full run buys B on Jan 8; cut_b expires the B buy order cleanly at period end
        self.assertEqual(len(r_full['trades']), 3)
        self.assertEqual(r_full['trades'][2]['symbol'], 'B')
        self.assertEqual(r_full['trades'][2]['date'][:10], '2025-01-08')
        self.assertEqual(len(r_cut_b['trades']), 2)
        self.assertTrue(any(o['symbol'] == 'B' and o['action'] == 'buy' for o in r_cut_b['expiredOrders']))
        self.assertTrue(any(e['kind'] == 'expired' and e['symbol'] == 'B' for e in r_cut_b['ledger']))

        # Independent validator passes both runs
        for r, sm in [(r_full, base_series), (r_cut_b, no_future_b), (r_cut_a, no_future_a)]:
            v = validation.validate_run(_wrap_hub(r, ['A', 'B'], '2025-01-06', '2025-01-08', 1_000_000), series_map=sm, fx_bars=[])
            self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')

    def test_time_02_future_news_and_price_leak_blocked(self):
        """TIME-02: 판단 시점 이후 공개 뉴스·가격 변조가 이전 판단 입력 해시를 바꾸지 않고, 주입 시 검증기가 fail 탐지."""
        # Build 70 trading days so experiment_lab.evidence has >=60 bars
        start_d = date(2024, 10, 1)
        bars = []
        d = start_d
        p = 10000.0
        for _ in range(95):
            if d.weekday() < 5:
                bars.append((d.isoformat(), round(p, 2)))
                p *= 1.002
            d += timedelta(days=1)
        snap = dict(series={'AAA': _series('AAA', 'KRW', bars)}, fx=[])
        as_of = '2025-01-15'
        past_doc = dict(id='doc-past', symbol='AAA', type='news', publishedAt='2025-01-10T09:00:00+00:00', text='과거 기사 내용')
        future_doc = dict(id='doc-future', symbol='AAA', type='news', publishedAt='2025-01-16T09:00:00+00:00', text='미래 기사 내용')
        cfg1 = dict(symbols=['AAA'], lookbackDays=120, documents=[past_doc])
        cfg2 = dict(symbols=['AAA'], lookbackDays=120, documents=[past_doc, future_doc])

        pack1 = lab.evidence(snap, cfg1, as_of, 'news', 6000)
        pack2 = lab.evidence(snap, cfg2, as_of, 'news', 6000)
        self.assertEqual(pack1['status'], 'ready')
        self.assertEqual(pack1['hash'], pack2['hash'], '미래 뉴스 추가가 과거 판단 시점 입력 해시를 바꿨습니다!')

        # Now inject a future document into an experiment cell record and verify validate_experiment catches it as fail
        exp_run = dict(
            id='exp-leak-test', kind='experiment',
            config=dict(symbols=['AAA'], start='2025-01-02', end='2025-01-20', capital=1_000_000),
            baselines=[],
            cells=[dict(
                id='gpt-5.4:news:medium:1', model='gpt-5.4', data='news', length='medium', repeat=1,
                status='completed',
                decisions=[dict(
                    date=as_of,
                    evidence=dict(asOf=as_of + 'T00:00:00+00:00', evidence=[future_doc]),
                )],
                result=engine.simulate(
                    dict(family='allocation', weights={'AAA': 1.0}),
                    snap['series'], [], date(2025, 1, 2), date(2025, 1, 20), 1_000_000,
                ),
            )],
        )
        ev = validation.validate_experiment(exp_run, series_map=snap['series'], fx_bars=[])
        self.assertEqual(ev['overallStatus'], 'fail')
        lookahead_check = next(c for c in ev['checks'] if c['id'] == 'lookahead_time')
        self.assertEqual(lookahead_check['status'], 'fail')
        self.assertIn('gpt-5.4:news:medium:1', ev['blockedStrategyIds'])

    def test_cal_01_leap_day_cross_market_holiday_and_monthly_compounding(self):
        """CAL-01: 윤일(2024-02-29)·한미 휴장일·월말 경계 -> 월별 복리==TWR, 기간 밖 체결 0건."""
        # KR open on 2024-02-19 (US Presidents' Day holiday), US open on 2024-03-01 (KR Samiljeol holiday)
        kr_pairs = [('2024-01-31', 50000), ('2024-02-01', 50500), ('2024-02-19', 51000), ('2024-02-29', 52000), ('2024-03-04', 53000), ('2024-03-29', 54000)]
        us_pairs = [('2024-01-31', 100.0), ('2024-02-01', 101.0), ('2024-02-20', 102.0), ('2024-02-29', 104.0), ('2024-03-01', 105.0), ('2024-03-28', 108.0)]
        fx_pairs = [('2024-01-31', 1330.0), ('2024-02-19', 1335.0), ('2024-02-29', 1332.0), ('2024-03-01', 1338.0), ('2024-03-29', 1345.0)]
        # Keep market-specific holidays while avoiding artificial multi-week data gaps.
        for pairs in (kr_pairs, us_pairs, fx_pairs):
            for day in ('02-07','02-14','02-21','02-27','03-06','03-13','03-20','03-27'):
                stamp = '2024-' + day
                pairs.append((stamp, max(pair for pair in pairs if pair[0] < stamp)[1]))
            pairs.sort()
        s = {'005930.KS': _series('005930.KS', 'KRW', kr_pairs, hour=6), 'AAPL': _series('AAPL', 'USD', us_pairs, hour=21)}
        fx = _bars(fx_pairs, hour=21)
        res = engine.simulate(dict(family='monthly', weights={'005930.KS': 0.5, 'AAPL': 0.5}), s, fx, date(2024, 2, 1), date(2024, 3, 29), 10_000_000)

        # No trade outside [2024-02-01, 2024-03-29]
        for t in res['trades']:
            self.assertGreaterEqual(t['date'][:10], '2024-02-01')
            self.assertLessEqual(t['date'][:10], '2024-03-29')

        # Monthly compound == TWR
        ref = validation.recompute_metrics(res['points'], res['trades'], 10_000_000)
        self.assertAlmostEqual(ref['monthlyTwr'], res['metrics']['twr'], places=6)

        v = validation.validate_run(_wrap_hub(res, ['005930.KS', 'AAPL'], '2024-02-01', '2024-03-29', 10_000_000), series_map=s, fx_bars=fx)
        self.assertEqual(v['strategyVerdicts']['s1']['status'], 'pass')
        # Cross-market holiday difference warning recorded transparently
        self.assertTrue(any('거래일 차이' in w for w in v['dataQuality']['warnings']))

    def test_data_01_quality_anomalies_and_unverifiable_legacy(self):
        """DATA-01: 중복 시각·음수 가격·NaN·8일 초과 공백·환율 누락 탐지 및 원본 미확보 시 unverifiable."""
        # Duplicate timestamp
        dup_s = {'A': dict(_series('A', 'KRW', [('2025-01-02', 100), ('2025-01-03', 105)]),
                           bars=[dict(ts=1735851600, date='2025-01-02', price=100), dict(ts=1735851600, date='2025-01-02', price=101)])}
        q_dup = validation.inspect_series_quality(dup_s, [], '2025-01-02', '2025-01-03', ['A'])
        self.assertEqual(q_dup['status'], 'fail')
        self.assertTrue(any(i['kind'] == 'duplicate_timestamp' for i in q_dup['issues']))

        # Negative and NaN price (must not crash canonical_hash!)
        bad_s = {'A': _series('A', 'KRW', [('2025-01-02', -50), ('2025-01-03', float('nan'))])}
        q_bad = validation.inspect_series_quality(bad_s, [], '2025-01-02', '2025-01-03', ['A'])
        self.assertEqual(q_bad['status'], 'fail')
        self.assertTrue(any(i['kind'] == 'invalid_price' for i in q_bad['issues']))

        # Missing FX for USD asset
        usd_s = {'AAPL': _series('AAPL', 'USD', [('2025-01-02', 200), ('2025-01-03', 205)])}
        q_fx = validation.inspect_series_quality(usd_s, [], '2025-01-02', '2025-01-03', ['AAPL'])
        self.assertEqual(q_fx['status'], 'fail')
        self.assertTrue(any(i['kind'] == 'missing_fx' for i in q_fx['issues']))

        # >8 calendar day gap
        gap_s = {'A': _series('A', 'KRW', [('2025-01-02', 100), ('2025-01-15', 105)])}
        q_gap = validation.inspect_series_quality(gap_s, [], '2025-01-02', '2025-01-15', ['A'])
        self.assertEqual(q_gap['status'], 'fail')
        self.assertTrue(any(i['kind'] == 'large_gap' for i in q_gap['issues']))

        # Legacy record without ledger or snapshot -> unverifiable, NOT silently passed
        good_s = {'A': _series('A', 'KRW', [('2025-01-02', 10000), ('2025-01-03', 10000), ('2025-01-06', 11000)])}
        res = engine.simulate(dict(family='allocation', weights={'A': 1.0}), good_s, [], date(2025, 1, 3), date(2025, 1, 6), 1_000_000)
        legacy_row = copy.deepcopy(res)
        legacy_row.pop('ledger', None)
        legacy_row['engine']['version'] = 'unified-1.1'
        hub_legacy = _wrap_hub(legacy_row, ['A'], '2025-01-03', '2025-01-06', 1_000_000)
        v_leg = validation.validate_run(hub_legacy, series_map=None, fx_bars=None)
        self.assertEqual(v_leg['overallStatus'], 'unverifiable')
        self.assertEqual(v_leg['strategyVerdicts']['s1']['status'], 'unverifiable')

        # Saved inputHash mismatch with provided cache -> cache_mismatch -> unverifiable
        hub_mismatch = _wrap_hub(res, ['A'], '2025-01-03', '2025-01-06', 1_000_000)
        hub_mismatch['inputHash'] = '0' * 64
        v_mis = validation.validate_run(hub_mismatch, series_map=good_s, fx_bars=[])
        self.assertEqual(v_mis['inputSource'], 'cache_mismatch')
        self.assertEqual(v_mis['dataQuality']['status'], 'unverifiable')

    def test_replay_01_weekly_pause_and_resume_determinism(self):
        """REPLAY-01: 주간 실행 중간 중단 후 저장 판단으로 재개 -> 원장·잔고·종료값 동일, 중복 주문/추가 AI 호출 0건."""
        # Build 95 trading days series in isolated temp SQLite DB
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        db_path = Path(tmp_dir.name) / 'test.sqlite3'

        start_d = date(2024, 9, 1)
        bars_a, bars_b = [], []
        d = start_d
        pa, pb = 50000.0, 20000.0
        for i in range(240):
            if d.weekday() < 5:
                bars_a.append((d.isoformat(), round(pa, 2)))
                bars_b.append((d.isoformat(), round(pb, 2)))
                pa *= (1.003 if (i % 7) < 4 else 0.996)
                pb *= (1.002 if (i % 5) < 3 else 0.997)
            d += timedelta(days=1)
        series_map = {'005930.KS': _series('005930.KS', 'KRW', bars_a, hour=6), '000660.KS': _series('000660.KS', 'KRW', bars_b, hour=6)}

        # Deterministic fake AI trade response (no network/paid API!)
        call_counter = {'trade': 0, 'report': 0}
        pause_once = {'armed': True}

        def fake_ask(result, owner, role, payload, schema, task, save):
            call_counter[role] += 1
            if role == 'trade':
                # Pause on 3rd AI call during first run to simulate interruption
                if pause_once['armed'] and call_counter['trade'] == 3:
                    pause_once['armed'] = False
                    raise weekly_hub.ai.AIError('모의 중단')
                utc = payload['utc']
                if utc <= '2025-01-08':
                    return dict(plan=dict(action='TARGET', weights={'005930.KS': 60, '000660.KS': 30, 'cash': 10}),
                                reason='초기 비중 배분', refs=['005930.KS', 'cashPct'])
                return dict(plan=dict(action='HOLD'), reason='보유 유지', refs=['005930.KS'])
            return dict(
                summary='요약', differences='차이', costs='비용', improvements='개선',
                dates=[payload['start']], metrics=['twr'],
            )

        raw_req = dict(
            start='2025-01-06', end='2025-04-10', capital=10_000_000, monthly=0, budget=1.0,
            symbols=['005930.KS', '000660.KS'], confirmed=True,
            choices=['hold', 'agent'], tradeModels=['gpt-5.4-mini'],
            rules=[
                dict(symbol='005930.KS', initialPct=50, buy='none', threshold=0, sell='none', sellThreshold=0, sellPct=0, stopLoss=0, everyWeeks=1, amount=0, unit='cash', maxBuys=0, reentry=False),
                dict(symbol='000660.KS', initialPct=50, buy='none', threshold=0, sell='none', sellThreshold=0, sellPct=0, stopLoss=0, everyWeeks=1, amount=0, unit='cash', maxBuys=0, reentry=False),
            ],
            feeKR=0.05, feeUS=0.1, feeFX=0.2, riskFree=0, preview=False, fresh=True,
        )

        with mock.patch.object(data, 'DB', db_path), \
             mock.patch.object(weekly_hub.hub, '_load_market_data', return_value=(series_map, [], [])), \
             mock.patch.object(weekly_hub, 'ask', side_effect=fake_ask):
            # 1) First run pauses on 3rd AI trade decision (after saving 2 decisions)
            paused = weekly_hub.run(dict(raw_req), owner_id='user-1')
            self.assertEqual(paused['status'], 'paused')
            self.assertEqual(len(paused['decisions']), 2)

            # 2) Resume from saved paused run — must reuse weeks 1..2 without calling AI again for them
            calls_before_resume = call_counter['trade']
            resumed = weekly_hub.run(dict(resumeId=paused['id'], budget=1.0, retry=True), owner_id='user-1')
            self.assertEqual(resumed['status'], 'completed')
            total_weeks = len(resumed['calendar'])
            self.assertEqual(call_counter['trade'] - calls_before_resume, total_weeks - 2)

            # 3) Run fresh straight-through without interruption and compare final ledger & metrics
            fresh = weekly_hub.run(dict(raw_req), owner_id='user-1')
            self.assertEqual(fresh['status'], 'completed')

            ag_resumed = next(r for r in resumed['results'] if r['id'] == 'agent')
            ag_fresh = next(r for r in fresh['results'] if r['id'] == 'agent')
            self.assertAlmostEqual(ag_resumed['metrics']['final'], ag_fresh['metrics']['final'], places=4)
            self.assertEqual(len(ag_resumed['ledger']), len(ag_fresh['ledger']))
            self.assertEqual(len(ag_resumed['trades']), len(ag_fresh['trades']))

            v = validation.validate_run(resumed, owner_id='user-1', series_map=series_map, fx_bars=[])
            self.assertEqual(v['strategyVerdicts']['agent']['status'], 'pass')
            self.assertEqual(v['blockedStrategyIds'], [])

    def test_fail_01_tampering_detection_and_ranking_block(self):
        """FAIL-01: 수수료 1원 변조, 체결 중복, 잔고 변조 -> 각각 fail 검출 및 실패 전략만 순위 차단."""
        s = {'AAA': _series('AAA', 'KRW', [('2025-01-02', 10000), ('2025-01-03', 10000), ('2025-01-06', 11000)])}
        good1 = engine.simulate(dict(family='allocation', weights={'AAA': 1.0}), s, [], date(2025, 1, 3), date(2025, 1, 6), 1_000_000, fee_kr=0.001)
        good2 = engine.simulate(dict(family='allocation', weights={'AAA': 1.0}), s, [], date(2025, 1, 3), date(2025, 1, 6), 1_000_000, fee_kr=0.002)

        # (a) 1 KRW fee tamper on strategy 1 while strategy 2 stays valid
        tampered_fee = copy.deepcopy(good1)
        tampered_fee['metrics']['tradeCost'] += 1.0
        tampered_fee['metrics']['cost'] += 1.0
        hub_a = _wrap_hub(tampered_fee, ['AAA'], '2025-01-03', '2025-01-06', 1_000_000, extra_rows=[good2])
        va = validation.validate_run(hub_a, series_map=s, fx_bars=[])
        self.assertEqual(va['overallStatus'], 'fail')
        self.assertEqual(va['strategyVerdicts']['s1']['status'], 'fail')
        self.assertEqual(va['strategyVerdicts']['s2']['status'], 'pass')
        self.assertEqual(va['blockedStrategyIds'], ['s1'])

        # (b) Duplicate trade insertion
        tampered_dup = copy.deepcopy(good1)
        tampered_dup['trades'].append(copy.deepcopy(tampered_dup['trades'][0]))
        hub_b = _wrap_hub(tampered_dup, ['AAA'], '2025-01-03', '2025-01-06', 1_000_000)
        vb = validation.validate_run(hub_b, series_map=s, fx_bars=[])
        self.assertEqual(vb['overallStatus'], 'fail')
        self.assertTrue(any(f['check'] == 'duplicate_trade' for f in vb['strategyVerdicts']['s1']['findings']))

        # (c) Cash balance tamper by 1 KRW
        tampered_cash = copy.deepcopy(good1)
        tampered_cash['metrics']['cashKRW'] += 1.0
        hub_c = _wrap_hub(tampered_cash, ['AAA'], '2025-01-03', '2025-01-06', 1_000_000)
        vc = validation.validate_run(hub_c, series_map=s, fx_bars=[])
        self.assertEqual(vc['overallStatus'], 'fail')
        self.assertTrue(any(f['check'] == 'final_cash_krw' for f in vc['strategyVerdicts']['s1']['findings']))

        # (d) Verify JSON strict serialization (allow_nan=False)
        serialized = json.dumps(va, ensure_ascii=False, allow_nan=False)
        self.assertIn(validation.VALIDATOR_VERSION, serialized)

        # (e) enrich_hub_result automatically blocks failed strategy from highlights and rankings
        # A rankable control needs verifiable original prices.
        with mock.patch('validation.checks.load_run_inputs', return_value=(s, [], 'snapshot')):
            enriched = analytics.enrich_hub_result(hub_a)
        self.assertIn('validation', enriched)
        self.assertEqual(enriched['validation']['overallStatus'], 'fail')
        self.assertIn('s1', enriched['analytics']['blockedStrategyIds'])
        # Only s2 remains in profitability ranking & highlights!
        twr_rank_ids = [r['id'] for r in enriched['analytics']['rankings']['profitability']['twr']]
        self.assertEqual(twr_rank_ids, ['s2'])
        self.assertEqual([w['id'] for w in enriched['analytics']['highlights']['bestReturn']['winners']], ['s2'])

    def test_saved_local_db_legacy_read_only_compatibility(self):
        """Existing local DB saved runs (if present) must validate read-only without NaN or crashes."""
        if not data.DB.is_file():
            return
        with data.connection() as con:
            rows = con.execute("SELECT id, payload, owner_id FROM research_runs ORDER BY created DESC LIMIT 5").fetchall()
        for rid, payload_str, owner in rows:
            obj = json.loads(payload_str)
            kind = obj.get('kind')
            if kind == 'hub':
                enriched = analytics.enrich_hub_result(obj, owner_id=owner)
                self.assertIn('validation', enriched)
                self.assertIn(enriched['validation']['overallStatus'], ('pass', 'warning', 'fail', 'unverifiable'))
                json.dumps(enriched['validation'], ensure_ascii=False, allow_nan=False)
            elif kind == 'experiment':
                ev = validation.validate_experiment(obj, owner_id=owner)
                self.assertIsNotNone(ev)
                json.dumps(ev, ensure_ascii=False, allow_nan=False)

    def test_saved_list_metadata_and_owner_scoped_delete(self):
        """Saved list exposes symbols/status/count metadata and delete_saved enforces ownership."""
        import recommendations
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        db_path = Path(tmp_dir.name) / 'saved_test.sqlite3'
        with mock.patch.object(data, 'DB', db_path):
            with data.LOCK, data.connection() as con:
                recommendations.ensure_research_schema(con)
                payload = dict(
                    id='run-a1', kind='hub', status='paused',
                    createdAt='2026-12-13T00:00:00+00:00',
                    config=dict(kind='hub', mode='live', start='2025-01-01', end='2025-12-31', symbols=['005930.KS', 'AAPL']),
                    results=[dict(id='user'), dict(id='hold')],
                )
                con.execute('INSERT INTO research_runs(id,created,payload,owner_id) VALUES(?,?,?,?)',
                            ('run-a1', payload['createdAt'], json.dumps(payload), 'owner-A'))
            lab.snapshot_save('run-a1', 'owner-A', [{}, []])

            items = recommendations.saved(owner_id='owner-A')
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]['symbols'], ['005930.KS', 'AAPL'])
            self.assertEqual(items[0]['status'], 'paused')
            self.assertEqual(items[0]['strategyCount'], 2)

            # Another owner cannot delete owner-A's record
            with self.assertRaises(InputError):
                recommendations.delete_saved('run-a1', owner_id='owner-B')

            # Owner-A deletes their own record + snapshot
            res = recommendations.delete_saved('run-a1', owner_id='owner-A')
            self.assertTrue(res['ok'])
            self.assertEqual(recommendations.saved(owner_id='owner-A'), [])


if __name__ == '__main__':
    unittest.main()
