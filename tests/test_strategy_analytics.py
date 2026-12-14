"""Regression tests for strategy_analytics: financial math, trade attribution, AI model comparison, and compatibility."""
import json
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import backtest_engine as engine
import data_service as data
import experiment_lab as lab
import server
import strategy_analytics as sa
from test_research import asset


class StrategyAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_patch = patch('data_service.DB', Path(self.temp.name) / 'market.sqlite3')
        self.db_patch.start()
        data.init()

    def tearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    def test_sortino_downside_drawdown_recovery_and_unrecovered(self):
        # Construct deterministic NAV trajectory: up -> peak -> drop -> recover -> drop (unrecovered)
        d0 = date(2025, 1, 1)
        vals = [100, 110, 120, 108, 96, 108, 120, 125, 115, 110]
        points = []
        nav = 1.0
        peak = 1.0
        for i, v in enumerate(vals):
            if i:
                nav *= v / vals[i - 1]
            peak = max(peak, nav)
            points.append(dict(
                date=(d0 + timedelta(days=i)).isoformat(),
                value=float(v * 100000),
                cash=0.0, cashKRW=0.0, cashUSD=0.0, fx=1400.0, flow=0.0,
                nav=nav, drawdown=nav / peak - 1.0, weights={'AAPL': 100.0},
            ))
        dd = sa.compute_drawdown_analysis(points)
        # Peak 120 (day 2) -> Trough 96 (day 4): -20%, recovered at day 6 (120)
        self.assertAlmostEqual(dd['mdd'], -0.2, places=5)
        self.assertEqual(dd['peakDate'], '2025-01-03')
        self.assertEqual(dd['troughDate'], '2025-01-05')
        self.assertEqual(dd['recoveryDate'], '2025-01-07')
        self.assertTrue(dd['recovered'])
        self.assertEqual(dd['declineDays'], 2)
        self.assertEqual(dd['recoveryDays'], 2)
        self.assertEqual(dd['maxConsecutiveLossDays'], 2)

        # Unrecovered case: truncate before recovery
        dd_unrec = sa.compute_drawdown_analysis(points[:6])
        self.assertFalse(dd_unrec['recovered'])
        self.assertIsNone(dd_unrec['recoveryDate'])
        self.assertIsNone(dd_unrec['recoveryDays'])

        rets = sa._daily_returns(points, 10_000_000)
        dv, sortino = sa.compute_downside_and_sortino(rets, risk_free=0.0)
        self.assertIsNotNone(dv)
        self.assertGreater(dv, 0)
        self.assertIsNotNone(sortino)

    def test_monthly_compounding_and_partial_months(self):
        # Start mid-month (2025-01-15) to mid-month (2025-03-15)
        start = date(2025, 1, 15)
        end = date(2025, 3, 15)
        days = (end - start).days + 1
        points = []
        nav = 1.0
        for i in range(days + 1):
            d = start + timedelta(days=i)
            if i:
                nav *= 1.001
            points.append(dict(date=d.isoformat(), value=10_000_000 * nav, nav=nav, drawdown=0.0, cash=0.0, weights={}))
        rows, summary = sa.compute_monthly_details(points, str(start), str(end))
        self.assertEqual([r['month'] for r in rows], ['2025-01', '2025-02', '2025-03'])
        self.assertTrue(rows[0]['isPartial'])   # Jan 15..31
        self.assertFalse(rows[1]['isPartial'])  # Feb 1..28 full month
        self.assertTrue(rows[2]['isPartial'])   # Mar 1..15
        # Compound product of monthly returns must equal total TWR
        comp = 1.0
        for r in rows:
            comp *= (1.0 + r['return'])
        self.assertAlmostEqual(comp - 1.0, nav - 1.0, places=5)
        self.assertAlmostEqual(summary['positiveRate'], 1.0, places=5)

    def test_partial_sell_weighted_avg_cost_winrate_and_no_sell_strategy(self):
        # Buy 10 @ 1000 (fee 10), Buy 10 @ 1200 (fee 12) => 20 units, total cost = 22,022, avg = 1101.1
        # Partial sell 10 @ 1150 (fee 11) => net 11,489 - 11,011 = +478 (WIN)
        # Full sell 10 @ 1050 (fee 10) => net 10,490 - 11,011 = -521 (LOSS)
        trades = [
            dict(timestamp=1, date='2025-01-02T06:31:00+00:00', signalAt='2025-01-01T00:00:00+00:00',
                 symbol='005930.KS', name='삼성전자', side='매수', units=10.0, price=1000.0,
                 currency='KRW', amountKRW=10000.0, feeKRW=10.0, fxFeeKRW=0.0, fx=1.0),
            dict(timestamp=2, date='2025-01-09T06:31:00+00:00', signalAt='2025-01-08T00:00:00+00:00',
                 symbol='005930.KS', name='삼성전자', side='매수', units=10.0, price=1200.0,
                 currency='KRW', amountKRW=12000.0, feeKRW=12.0, fxFeeKRW=0.0, fx=1.0),
            dict(timestamp=3, date='2025-01-16T06:31:00+00:00', signalAt='2025-01-15T00:00:00+00:00',
                 symbol='005930.KS', name='삼성전자', side='매도', units=10.0, price=1150.0,
                 currency='KRW', amountKRW=11500.0, feeKRW=11.0, fxFeeKRW=0.0, fx=1.0),
            dict(timestamp=4, date='2025-01-23T06:31:00+00:00', signalAt='2025-01-22T00:00:00+00:00',
                 symbol='005930.KS', name='삼성전자', side='매도', units=10.0, price=1050.0,
                 currency='KRW', amountKRW=10500.0, feeKRW=10.0, fxFeeKRW=0.0, fx=1.0),
        ]
        res = sa.analyze_trades_and_winrate(trades, [], signals=[], decisions={
            '2025-01-15': {'answer': {'action': 'TARGET', 'targets': [{'symbol': '005930.KS', 'pct': 50}, {'symbol': 'cash', 'pct': 50}], 'reason': '부분 차익 실현'}},
        })
        self.assertEqual(res['buyCount'], 2)
        self.assertEqual(res['sellCount'], 2)
        self.assertEqual(res['winCount'], 1)
        self.assertEqual(res['lossCount'], 1)
        self.assertAlmostEqual(res['winRate'], 0.5, places=5)
        self.assertEqual(res['trades'][0]['tradeType'], '신규 매수')
        self.assertEqual(res['trades'][1]['tradeType'], '분할·추가 매수')
        self.assertEqual(res['trades'][2]['tradeType'], '부분 매도')
        self.assertEqual(res['trades'][3]['tradeType'], '전량 매도')
        self.assertAlmostEqual(res['trades'][2]['realizedPnlKRW'], 478.0, places=2)
        self.assertAlmostEqual(res['trades'][3]['realizedPnlKRW'], -521.0, places=2)
        self.assertEqual(res['trades'][2]['reason'], '부분 차익 실현')

        # Buy-only strategy must report winRate=None (never 0)
        buy_only = sa.analyze_trades_and_winrate(trades[:1], [])
        self.assertIsNone(buy_only['winRate'])
        self.assertIsNone(buy_only['realizedPnlKRW'])

    def test_all_cash_strategy_cashflow_twr_allocation_100pct_and_tie_rankings(self):
        start, end = date(2025, 1, 1), date(2025, 3, 31)
        s_kr = asset('005930.KS', [70000 + i * 100 for i in range(180)], start=date(2024, 10, 1), currency='KRW')
        s_us = asset('AAPL', [200 + (i % 9) * 2 for i in range(180)], start=date(2024, 10, 1), currency='USD')
        fx = asset('KRW=X', [1400 + (i % 5) for i in range(180)], start=date(2024, 10, 1), currency='KRW')['bars']
        series = {'005930.KS': s_kr, 'AAPL': s_us}

        # 1) All-cash strategy (0 volatility -> sharpe None, sortino None, excluded from sharpe ranking)
        def hold_cash(t, point, trades):
            return None, dict(reason='현금 유지')

        cash_res = engine.simulate(
            dict(family='decisions', weights={'005930.KS': 0.5, 'AAPL': 0.5},
                 decisions=[dict(date='2025-01-01', weights={'005930.KS': 0.5, 'AAPL': 0.5})]),
            series, fx, start, end, 10_000_000, fee_kr=0.00015, fee_us=0.0005, fx_fee=0.001, policy=hold_cash,
        )
        cash_res.update(id='agent:gpt-5.4-nano', label='GPT-5.4 nano', category='agent', model='gpt-5.4-nano', status='completed')

        # 2) Monthly deposit strategy (cash-flow adjusted TWR + 100% allocation check)
        sched = [
            dict(date='2025-01-01', deposit=10_000_000, initialPurchase=10_000_000),
            dict(date='2025-02-01', deposit=1_000_000, initialPurchase=0),
            dict(date='2025-03-01', deposit=1_000_000, initialPurchase=0),
        ]
        dca_res = engine.simulate(
            dict(family='allocation', weights={'005930.KS': 0.5, 'AAPL': 0.5}),
            series, fx, start, end, 10_000_000, fee_kr=0.00015, fee_us=0.0005, fx_fee=0.001, schedule=sched,
        )
        dca_res.update(id='custom-1', label='적립식 전략', category='custom', status='completed', cashflowMode='with_monthly')

        # 3) Tie strategy (identical clone of dca_res for tie ranking verification)
        tie_res = json.loads(json.dumps(dca_res))
        tie_res.update(id='custom-2', label='동률 전략')

        hub_payload = dict(
            id='test-hub-1', kind='hub', version='weekly-1', status='completed',
            config=dict(kind='hub', weekly=True, start=str(start), end=str(end), capital=10_000_000,
                        monthly=0, riskFree=0, symbols=['005930.KS', 'AAPL'],
                        choices=['hold', 'agent'], tradeModels=['gpt-5.4-nano', 'gpt-5.4']),
            calendar=['2025-01-01', '2025-01-08'],
            market={},
            decisions={
                '2025-01-01': {'answer': {'action': 'HOLD', 'targets': [], 'reason': '관망', 'refs': ['cashPct']}},
                '2025-01-08': {'answer': {'action': 'HOLD', 'targets': [], 'reason': '관망 지속', 'refs': ['cashPct']}},
            },
            otherDecisions={
                'gpt-5.4': {
                    '2025-01-01': {'answer': {'action': 'TARGET', 'targets': [{'symbol': '005930.KS', 'pct': 0}, {'symbol': 'AAPL', 'pct': 100}, {'symbol': 'cash', 'pct': 0}], 'reason': '애플 매수', 'refs': ['AAPL']}},
                    # 2025-01-08 intentionally missing -> excluded from validWeeks!
                }
            },
            results=[cash_res, dca_res, tie_res],
            fairness=dict(mixedCashflow=True, note='혼합 납입'),
            ai=dict(status='disabled'),
            data=[],
        )
        lab.snapshot_save('test-hub-1', 'owner-1', [series, fx])

        enriched = sa.enrich_hub_result(hub_payload, owner_id='owner-1')
        # Strict JSON serialization guarantees zero NaN / Infinity
        raw_json = json.dumps(enriched, ensure_ascii=False, allow_nan=False)
        self.assertGreater(len(raw_json), 1000)

        # Price series loaded from snapshot with real adjusted close and SMA (no fake OHLC)
        self.assertIn('005930.KS', enriched['priceSeries'])
        self.assertIn('AAPL', enriched['priceSeries'])
        self.assertFalse(enriched['priceSeries']['005930.KS']['hasOHLC'])

        # All-cash checks
        nano_row = next(r for r in enriched['results'] if r['id'] == 'agent:gpt-5.4-nano')
        self.assertIsNone(nano_row['metrics']['sharpe'])
        self.assertIsNone(nano_row['metrics']['sortino'])
        self.assertAlmostEqual(nano_row['cashStats']['fullCashRatio'], 1.0, places=4)
        self.assertIsNone(nano_row['metrics']['winRate'])

        # Allocation 100% sum check on cash-flow strategy
        dca_row = next(r for r in enriched['results'] if r['id'] == 'custom-1')
        self.assertLess(dca_row['cashStats']['maxSumErrorPct'], 0.05)

        # Tie ranking check: custom-1 & custom-2 tie at rank 1 for TWR, nano at rank 3
        twr_ranks = enriched['analytics']['rankings']['profitability']['twr']
        ranks_by_id = {x['id']: x['rank'] for x in twr_ranks}
        self.assertEqual(ranks_by_id['custom-1'], 1)
        self.assertEqual(ranks_by_id['custom-2'], 1)
        self.assertEqual(ranks_by_id['agent:gpt-5.4-nano'], 3)
        self.assertTrue(enriched['analytics']['highlights']['bestReturn']['tied'])

        # Sharpe ranking must exclude all-cash (0-vol) strategy
        sharpe_ids = [x['id'] for x in enriched['analytics']['rankings']['efficiency']['sharpe']]
        self.assertNotIn('agent:gpt-5.4-nano', sharpe_ids)

        # Inter-model agreement excludes missing week (2025-01-08) -> validWeeks == 1
        ag = enriched['analytics']['aiComparison']['agreement'][0]
        self.assertEqual(ag['validWeeks'], 1)
        self.assertEqual(ag['totalWeeks'], 2)
        self.assertEqual(ag['actionAgreementRate'], 0.0)
        # HOLD vs TARGET(AAPL 100%) must NOT conflate HOLD with sell intent
        self.assertIsNone(ag['sellAgreementRate'])
        self.assertEqual(ag['buyOpportunities'], 1)
        self.assertEqual(ag['buyAgreementRate'], 0.0)

        # Verify 3 no-trade / missing states in weekly records
        wk_d2 = enriched['analytics']['aiComparison']['weekly']['2025-01-08']['models']
        self.assertEqual(wk_d2['gpt-5.4-nano']['tradeState'], 'hold')
        self.assertEqual(wk_d2['gpt-5.4']['tradeState'], 'failed_or_missing')

    def test_legacy_saved_result_backward_compatibility_and_static_assets(self):
        # Legacy saved record with no snapshot, no ledger, no analytics, no cashKRW/cashUSD fields
        legacy_points = [
            dict(date='2025-01-01', value=10_000_000, cash=10_000_000, nav=1.0, drawdown=0.0, weights={'AAPL': 0.0}),
            dict(date='2025-01-02', value=10_100_000, cash=0, nav=1.01, drawdown=0.0, weights={'AAPL': 100.0}),
            dict(date='2025-01-03', value=10_200_000, cash=0, nav=1.02, drawdown=0.0, weights={'AAPL': 100.0}),
        ]
        ref_m = sa.validation.recompute_metrics(legacy_points, [], 10_000_000)
        legacy = dict(
            id='legacy-run', kind='hub', version='hub-1.0', status='completed',
            config=dict(kind='hub', start='2025-01-01', end='2025-01-05', capital=10_000_000, symbols=['AAPL']),
            results=[dict(
                id='custom-1', label='구버전 전략', category='custom', status='completed',
                metrics=dict(final=10_200_000, contributed=10_000_000, profit=200_000, simpleReturn=0.02, twr=0.02,
                             cagr=ref_m['cagr'], mdd=0.0, volatility=ref_m['volatility'], sharpe=ref_m['sharpe'],
                             tradeCost=0, fxCost=0, cost=0, trades=0),
                points=legacy_points,
                trades=[],
            )],
            fairness=dict(mixedCashflow=False, note=''),
            ai=dict(status='disabled'),
            data=[],
        )
        before = json.dumps(legacy, sort_keys=True)
        enriched = sa.enrich_hub_result(legacy, owner_id='someone')
        # Original dict must not be mutated
        self.assertEqual(json.dumps(legacy, sort_keys=True), before)
        self.assertEqual(enriched['priceSeries'], {})
        self.assertEqual(enriched['validation']['overallStatus'], 'unverifiable')
        self.assertIsNone(enriched['analytics']['highlights']['bestReturn'])
        self.assertEqual(enriched['validation']['blockedStrategyIds'],['custom-1'])
        self.assertEqual(enriched['results'][0]['metrics']['final'],10_200_000)

        # Static assets including local ECharts bundle and strategy_charts.js serve 200 OK
        h = object.__new__(server.Handler)
        out = []
        h.send_bytes = lambda code, body, mime='': out.append((code, body, mime))
        h.json = lambda code, body: out.append((code, body, 'json'))
        for path in ('/strategy-hub', '/vendor/echarts.min.js', '/strategy_charts.js'):
            h.path = path
            h.do_GET()
            code, body, _ = out.pop()
            self.assertEqual(code, 200, path)
            self.assertGreater(len(body), 1000, path)


if __name__ == '__main__':
    unittest.main()
