"""Unified strategy hub tests: common inputs, partial failure, fairness, persistence."""
import copy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import openai_ai
import recommendations
import server
import strategy_hub as hub
from backtest_types import InputError, timestamp
from test_landing import Markup
from test_research import asset


def market_data(symbol, *args):
    base = 100 if symbol == 'A' else 120
    return asset(symbol, [base + i * 0.05 + (i % 9) * 0.2 for i in range(1100)], start=date(2019, 1, 1))


def base_request(**overrides):
    req = dict(
        kind='hub',
        start='2021-01-01',
        end='2021-09-30',
        capital=10000000,
        monthly=0,
        feeKR=0.015,
        feeUS=0.05,
        feeFX=0.1,
        riskFree=0,
        symbols=['A', 'B'],
        strategies=dict(
            custom=[dict(name='내 균등 전략', purchase='lump', rebalance='quarterly', weights={'A': 50, 'B': 50})],
            rules=['monthly', 'timing'],
            ai=dict(enabled=False),
        ),
    )
    req.update(overrides)
    return req


class StrategyHubTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch('data_service.DB', Path(self.temp.name) / 'market.sqlite3'),
            patch('data_service.get_series', side_effect=market_data),
            patch('data_service.validate_series', return_value={'source': 'test-fixture'}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def test_disabled_ai_training_survives_result_validation(self):
        import strategy_analytics
        result = hub.run(base_request(), owner_id='qa')
        self.assertIsNone(result['ai']['training'])
        out = strategy_analytics.enrich_hub_result(result, owner_id='qa')
        self.assertEqual(out['validation']['blockedStrategyIds'], [])

    def test_estimate_and_validation(self):
        est = hub.estimate(base_request())
        self.assertEqual(est['aiCalls'], 0)
        self.assertFalse(est['billable'])
        self.assertEqual(est['strategyCount'], 3)

        ai_req = base_request(strategies=dict(
            custom=[], rules=['monthly'],
            ai=dict(enabled=True, purpose='balance', variants=['diverse_lump', 'diverse_dca']),
        ))
        est_ai = hub.estimate(ai_req)
        self.assertEqual(est_ai['aiCalls'], 1)
        self.assertTrue(est_ai['billable'])
        self.assertEqual(est_ai['strategyCount'], 3)

        with self.assertRaises(InputError):
            hub.validate(base_request(strategies=dict(custom=[], rules=[], ai=dict(enabled=False))))
        with self.assertRaises(InputError):
            hub.validate(base_request(symbols=['A']))
        with self.assertRaises(InputError):
            hub.validate(base_request(strategies=dict(
                custom=[dict(name='bad', purchase='lump', rebalance='none', weights={'A': 60, 'B': 60})],
                rules=[], ai=dict(enabled=False),
            )))

    def test_custom_and_rules_run_without_ai_and_flag_mixed_cashflows(self):
        with patch('openai_ai.chat', side_effect=AssertionError('AI must not be called')):
            res = hub.run(base_request(monthly=300000), owner_id='alice')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(res['ai']['status'], 'disabled')
        self.assertEqual(len(res['results']), 3)
        self.assertTrue(all(r['status'] == 'completed' for r in res['results']))
        self.assertTrue(all(r['engine']['version'] == hub.engine.ENGINE_VERSION for r in res['results']))
        self.assertTrue(res['fairness']['mixedCashflow'])
        self.assertEqual(res['fairness']['primaryMetric'], 'twr')

        saved = recommendations.saved(res['id'], owner_id='alice')
        self.assertEqual(saved['id'], res['id'])
        with self.assertRaises(InputError):
            recommendations.saved(res['id'], owner_id='bob')

    def test_ai_partial_failure_preserves_other_strategies_and_no_retry(self):
        req = base_request(strategies=dict(
            custom=[dict(name='직접 1', purchase='lump', rebalance='none', weights={'A': 60, 'B': 40})],
            rules=['monthly'],
            ai=dict(enabled=True, purpose='growth', variants=['diverse_lump']),
        ))
        with patch('openai_ai.chat', side_effect=openai_ai.AIError('provider down')) as mock_ai:
            res = hub.run(req, owner_id='alice')
        self.assertEqual(mock_ai.call_count, 1)
        self.assertEqual(res['status'], 'partial')
        self.assertEqual(res['ai']['status'], 'failed')
        by_id = {r['id']: r for r in res['results']}
        self.assertEqual(by_id['custom-1']['status'], 'completed')
        self.assertEqual(by_id['rule-monthly']['status'], 'completed')
        self.assertEqual(by_id['ai-diverse_lump']['status'], 'failed')
        self.assertNotIn('metrics', by_id['ai-diverse_lump'])

    def test_prepare_ai_then_run_avoids_second_call_and_blocks_future_leakage(self):
        req = base_request(strategies=dict(
            custom=[dict(name='직접 1', purchase='dca', dcaMonths=4, rebalance='none', weights={'A': 50, 'B': 50})],
            rules=['inverse_vol'],
            ai=dict(enabled=True, purpose='balance', variants=['single_lump', 'diverse_lump']),
        ))
        seen_payloads = []

        def fake_ai(model, schema, payload, task, **kw):
            seen_payloads.append(copy.deepcopy(payload))
            single_id = next(c['id'] for c in payload['candidates'] if c['kind'] == 'single')
            diverse_id = next(c['id'] for c in payload['candidates'] if c['kind'] == 'diverse')
            return {'single': single_id, 'diverse': diverse_id}

        with patch('openai_ai.chat', side_effect=fake_ai) as mock_ai:
            prepared = hub.prepare_ai(req, owner_id='alice')
        self.assertEqual(mock_ai.call_count, 1)

        # Mutating post-start evaluation prices must not change training candidate metrics
        def mutated_market(symbol, *args):
            item = market_data(symbol, *args)
            cut = timestamp(date(2021, 1, 1))
            for b in item['bars']:
                if b['ts'] >= cut:
                    b['price'] *= 5
            return item

        with patch('data_service.get_series', side_effect=mutated_market), patch('openai_ai.chat', side_effect=fake_ai):
            prepared2 = hub.prepare_ai(req, owner_id='alice')
        self.assertEqual(prepared['candidates'], prepared2['candidates'])

        # Running with prepared proposal makes zero additional AI calls
        req_with_prep = copy.deepcopy(req)
        req_with_prep['strategies']['ai']['prepared'] = prepared
        with patch('openai_ai.chat', side_effect=AssertionError('Prepared AI must not re-call AI')):
            res = hub.run(req_with_prep, owner_id='alice')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(len(res['results']), 4)
        self.assertEqual(res['ai']['status'], 'success')

    def test_insufficient_warmup_marks_only_affected_rule(self):
        def short_market(symbol, *args):
            # Only 20 bars before start: enough for lump allocation, not for SMA 60 / momentum 63
            return asset(symbol, [100 + i * 0.2 for i in range(320)], start=date(2020, 12, 1))

        req = base_request(strategies=dict(
            custom=[dict(name='직접 1', purchase='lump', rebalance='none', weights={'A': 50, 'B': 50})],
            rules=['timing', 'momentum'],
            ai=dict(enabled=False),
        ))
        with patch('data_service.get_series', side_effect=short_market):
            res = hub.run(req, owner_id='alice')
        self.assertEqual(res['status'], 'partial')
        by_id = {r['id']: r for r in res['results']}
        self.assertEqual(by_id['custom-1']['status'], 'completed')
        self.assertEqual(by_id['rule-timing']['status'], 'insufficient')
        self.assertEqual(by_id['rule-momentum']['status'], 'insufficient')

    def test_usd_training_validation_uses_real_validator(self):
        kr = asset('005930.KS', [70000 + i * 20 for i in range(1100)], start=date(2019, 1, 1), currency='KRW')
        us = asset('AAPL', [150 + i * 0.1 for i in range(1100)], start=date(2019, 1, 1), currency='USD')
        fx = asset('KRW=X', [1300 + (i % 10) for i in range(1100)], start=date(2019, 1, 1), currency='KRW')
        for item in (kr, us, fx):
            item.setdefault('source', 'test'); item.setdefault('version', 'v1'); item.setdefault('fetchedAt', '2021-01-01T00:00:00Z')
        import data_service as ds
        with patch.object(ds, 'validate_series', ds.validate_series.__wrapped__ if hasattr(ds.validate_series, '__wrapped__') else ds.validate_series):
            pass
        # Call real validate_series directly outside setUp patch
        self.patches[2].stop()
        try:
            cands, win = hub._build_ai_candidates({'005930.KS': kr, 'AAPL': us}, fx['bars'], date(2021, 1, 1), 10000000, 'balance', dict(fee_kr=.00015, fee_us=.0005, fee_fx=.001, risk_free=0))
            self.assertTrue(len(cands) >= 3)
            self.assertEqual(win['end'], '2020-12-31')
        finally:
            self.patches[2].start()

    def test_hub_route_and_assets_valid(self):
        h = object.__new__(server.Handler)
        out = []
        h.send_bytes = lambda status, body, mime='': out.append((status, body, mime))
        h.json = lambda status, body: out.append((status, body, 'json'))
        h.path = '/strategy-hub'
        h.do_GET()
        status, body, _ = out.pop()
        self.assertEqual(status, 200)
        p = Markup()
        p.feed(body.decode('utf-8'))
        self.assertEqual(len(p.ids), len(set(p.ids)))
        for res_path in p.resources:
            h.path = res_path
            h.do_GET()
            self.assertEqual(out.pop()[0], 200, res_path)
        self.assertIn(b'data-max="10"', body)

    def test_symbol_limit_allows_10_and_rejects_11(self):
        ten = [f'S{i:02d}' for i in range(10)]
        cfg = hub.validate(dict(
            start='2024-01-01', end='2024-12-31', capital=10_000_000, monthly=0,
            symbols=ten, strategies=dict(rules=['monthly']),
        ))
        self.assertEqual(len(cfg['symbols']), 10)
        with self.assertRaises(InputError):
            hub.validate(dict(
                start='2024-01-01', end='2024-12-31', capital=10_000_000, monthly=0,
                symbols=ten + ['S10'], strategies=dict(rules=['monthly']),
            ))


if __name__ == '__main__':
    unittest.main()
