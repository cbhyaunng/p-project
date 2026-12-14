"""Portfolio diagnosis & TradingAgents v1.0.2 adapter tests (no paid AI calls)."""
import json
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import portfolio_diagnosis as pd
import recommendations
import server
import tradingagents_adapter as ta
from backtest_types import InputError
from test_landing import Markup
from test_research import asset


def fixture_quote(symbol):
    if symbol == '005930.KS':
        return dict(symbol='005930.KS', name='삼성전자', market='KR', currency='KRW',
                    price=70000.0, priceBasis='unadjusted_close', priceBasisLabel='최근 거래일 비수정 종가 (Close)',
                    asOf='2026-12-10', source='test-unadjusted', assetClass='주식', sector='Technology')
    if symbol == 'AAPL':
        return dict(symbol='AAPL', name='Apple', market='US', currency='USD',
                    price=200.0, priceBasis='unadjusted_close', priceBasisLabel='최근 거래일 비수정 종가 (Close)',
                    asOf='2026-12-10', source='test-unadjusted', assetClass='주식', sector='Technology')
    return None


def fixture_fx():
    return dict(rate=1400.0, asOf='2026-12-10', source='test-fx')


def fixture_series(symbol, *args):
    base = 70000 if symbol == '005930.KS' else 200
    curr = 'KRW' if symbol == '005930.KS' else 'USD'
    return asset(symbol, [base * (1 + i * 0.0005 + (i % 7) * 0.002) for i in range(420)], start=date(2025, 10, 1), currency=curr)


def fixture_supp(symbol, asof):
    return dict(financial={'trailingPE': 20.0}, news=[{'title': 'Headline', 'url': 'https://example.org', 'publishedAt': '2026-12-09T00:00:00+00:00'}], warnings=[])


class PortfolioDiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch('data_service.DB', Path(self.temp.name) / 'market.sqlite3'),
            patch('tradingagents_adapter.HOMES_DIR', Path(self.temp.name) / 'ta_homes'),
        ]
        for p in self.patches:
            p.start()
        pd.data.init()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.temp.cleanup()

    def test_validation_fractional_qty_duplicate_and_optional_conditions(self):
        cfg = pd.validate(dict(holdings=[dict(symbol='005930.KS', quantity=2.5), dict(symbol='AAPL', quantity=0.75, avgPrice=180)], cashKRW=100000))
        self.assertEqual(cfg['holdings'][0]['quantity'], 2.5)
        self.assertIsNone(cfg['holdings'][0]['avgPrice'])
        self.assertEqual(cfg['purpose'], '')
        # Duplicate rejected
        with self.assertRaises(InputError):
            pd.validate(dict(holdings=[dict(symbol='AAPL', quantity=1), dict(symbol='aapl', quantity=2)]))
        # Non-positive quantity rejected
        with self.assertRaises(InputError):
            pd.validate(dict(holdings=[dict(symbol='AAPL', quantity=0)]))

    def test_valuation_unadjusted_price_fx_cash_no_avg_price_and_missing_price(self):
        cfg = pd.validate(dict(
            holdings=[dict(symbol='005930.KS', quantity=10), dict(symbol='AAPL', quantity=5, avgPrice=160)],
            cashKRW=300000, cashUSD=100,
        ))
        val = pd.compute_valuation(cfg, quote_fn=fixture_quote, fx_fn=fixture_fx)
        self.assertTrue(val['valuationComplete'])
        self.assertTrue(val['targetWeightProposalAllowed'])
        # 10*70000=700,000 + 5*200*1400=1,400,000 + 300,000 + 100*1400=140,000 => 2,540,000
        self.assertAlmostEqual(val['totals']['totalKRW'], 2540000.0, places=2)
        kr_row = next(h for h in val['holdings'] if h['symbol'] == '005930.KS')
        us_row = next(h for h in val['holdings'] if h['symbol'] == 'AAPL')
        self.assertIsNone(kr_row['pnlRate'])  # avgPrice omitted -> never show P&L
        self.assertAlmostEqual(us_row['pnlRate'], 0.25, places=4)
        self.assertEqual(kr_row['priceBasis'], 'unadjusted_close')

        # Missing price must NOT be zeroed out and must block full target weight proposals
        cfg_miss = pd.validate(dict(holdings=[dict(symbol='005930.KS', quantity=10), dict(symbol='UNKNOWN', quantity=3)]))
        val_miss = pd.compute_valuation(cfg_miss, quote_fn=fixture_quote, fx_fn=fixture_fx)
        self.assertFalse(val_miss['valuationComplete'])
        self.assertFalse(val_miss['targetWeightProposalAllowed'])
        self.assertEqual(len(val_miss['missingPrices']), 1)
        self.assertEqual(val_miss['missingPrices'][0]['symbol'], 'UNKNOWN')

    def test_tradingagents_jsonl_event_parsing_omission_failure_and_no_reasoning_leak(self):
        answer_md = '종합 평가입니다.\n```json\n' + json.dumps({
            'summary': '핵심 요약입니다.',
            'strengths': ['강점 1'],
            'risksPriorities': [{'title': '기술주 집중', 'priority': 'high', 'detail': '비중 과다'}],
            'holdingReviews': [{'symbol': 'AAPL', 'positives': '현금흐름', 'risks': '밸류에이션', 'portfolioRole': '이미 비중 높아 추가 매수 신중'}],
            'disagreements': ['기업 분석은 긍정적이나 위험 분석은 집중 경고'],
            'scenarios': [
                {'id': 'keep', 'title': '현재 구성 유지', 'rationale': '유지 이유', 'tradeoffs': '집중 지속', 'targetWeights': None},
                {'id': 'rebalance', 'title': '일부 비중 조정', 'rationale': '분산', 'tradeoffs': '매도 비용', 'targetWeights': {'005930.KS': 45, 'AAPL': 45, '__CASH__': 10}},
                {'id': 'bad', 'title': '잘못된 비중 테스트', 'rationale': '오류', 'tradeoffs': '없음', 'targetWeights': {'005930.KS': 80, 'FAKE': 50}},
            ],
        }, ensure_ascii=False) + '\n```'

        lines = [
            json.dumps({'v': 1, 'seq': 1, 'ts': '2026-12-12T00:00:00Z', 'session': 's1', 'event': {'type': 'session.started', 'model': 'openai/gpt-5.4', 'version': '1.0.2'}}),
            json.dumps({'v': 1, 'seq': 2, 'ts': '2026-12-12T00:00:01Z', 'session': 's1', 'run': 't1.equity.1', 'event': {'type': 'agent.started', 'agent': 'equity', 'label': 'Equity Research', 'tier': 'quick', 'model': 'openai/gpt-5.4'}}),
            json.dumps({'v': 1, 'seq': 3, 'ts': '2026-12-12T00:00:02Z', 'session': 's1', 'run': 't1.equity.1', 'event': {'type': 'model.reasoning.delta', 'text': 'SECRET_INTERNAL_COT'}}),
            json.dumps({'v': 1, 'seq': 4, 'ts': '2026-12-12T00:00:03Z', 'session': 's1', 'run': 't1.equity.1', 'event': {'type': 'agent.completed', 'report': '기업 분석 요약'}}),
            json.dumps({'v': 1, 'seq': 5, 'ts': '2026-12-12T00:00:04Z', 'session': 's1', 'run': 't1.risk.1', 'event': {'type': 'agent.started', 'agent': 'risk', 'label': 'Risk Analysis', 'tier': 'quick', 'model': 'openai/gpt-5.4'}}),
            json.dumps({'v': 1, 'seq': 6, 'ts': '2026-12-12T00:00:05Z', 'session': 's1', 'run': 't1.risk.1', 'event': {'type': 'agent.failed', 'error': {'kind': 'provider', 'message': 'rate limit'}}}),
            json.dumps({'v': 1, 'seq': 7, 'ts': '2026-12-12T00:00:06Z', 'session': 's1', 'event': {'type': 'turn.completed', 'answer': answer_md, 'sources': [], 'usage': {'inputTokens': 500, 'outputTokens': 200}, 'durationMs': 4200}}),
        ]
        parsed = ta.parse_events(lines)
        self.assertEqual(parsed['turnStatus'], 'completed')
        self.assertNotIn('SECRET_INTERNAL_COT', json.dumps(parsed))
        by_role = {a['role']: a for a in parsed['agents']}
        self.assertEqual(by_role['equity']['status'], 'completed')
        self.assertEqual(by_role['risk']['status'], 'failed')
        self.assertEqual(by_role['quant']['status'], 'omitted')
        self.assertEqual(by_role['macro']['status'], 'omitted')

        advice = ta.parse_and_validate_advice(parsed['answer'], ['005930.KS', 'AAPL'], target_weight_allowed=True)
        self.assertTrue(advice['structured'])
        self.assertEqual(advice['scenarios'][1]['targetWeights'], {'005930.KS': 45.0, 'AAPL': 45.0, '__CASH__': 10.0})
        self.assertTrue(advice['scenarios'][2]['weightsRejected'])
        self.assertIsNone(advice['scenarios'][2]['targetWeights'])

        # When valuation is incomplete, even valid target weights must be blocked
        blocked = ta.parse_and_validate_advice(parsed['answer'], ['005930.KS', 'AAPL'], target_weight_allowed=False)
        self.assertTrue(blocked['scenarios'][1]['weightsRejected'])
        self.assertIsNone(blocked['scenarios'][1]['targetWeights'])

    def test_adapter_timeout_and_owner_session_isolation(self):
        home_a = ta.owner_home('alice')
        home_b = ta.owner_home('bob')
        self.assertNotEqual(home_a, home_b)
        self.assertTrue(home_a.is_dir() and home_b.is_dir())

        cfg = pd.validate(dict(holdings=[dict(symbol='005930.KS', quantity=5)]))
        val = pd.compute_valuation(cfg, quote_fn=fixture_quote, fx_fn=fixture_fx)
        with patch.object(ta, 'status', return_value={'ready': True, 'issues': []}), \
             patch.object(ta, 'find_binary', return_value='/usr/bin/true'), \
             patch('openai_ai.api_key', return_value='test-key'), \
             patch('subprocess.run', side_effect=subprocess.TimeoutExpired(['ta'], 5)):
            out = ta.run_review(val, {}, {}, {}, owner_id='alice', timeout=5)
        self.assertEqual(out['status'], 'timeout')
        self.assertIn('시간', out['error'])

    def test_end_to_end_persistence_and_owner_scope(self):
        req = dict(holdings=[dict(symbol='005930.KS', quantity=10), dict(symbol='AAPL', quantity=3)], runAI=False)
        res = pd.run(req, owner_id='alice', quote_fn=fixture_quote, fx_fn=fixture_fx, series_fn=fixture_series, supp_fn=fixture_supp)
        self.assertEqual(res['kind'], 'portfolio')
        self.assertEqual(res['tradingAgents']['status'], 'disabled')
        saved = recommendations.saved(res['id'], owner_id='alice')
        self.assertEqual(saved['id'], res['id'])
        with self.assertRaises(InputError):
            recommendations.saved(res['id'], owner_id='bob')

    def test_pinned_binary_and_page_route_resources(self):
        st = ta.status()
        self.assertEqual(st['pinnedVersion'], '1.0.2')
        self.assertEqual(st['license'], 'Apache-2.0')
        self.assertTrue(st['installed'])
        self.assertEqual(st['version'], '1.0.2')

        h = object.__new__(server.Handler)
        out = []
        h.send_bytes = lambda code, body, mime='': out.append((code, body, mime))
        h.json = lambda code, body: out.append((code, body, 'json'))
        h.path = '/portfolio-diagnosis'
        h.do_GET()
        code, body, _ = out.pop()
        self.assertEqual(code, 200)
        p = Markup()
        p.feed(body.decode('utf-8'))
        self.assertEqual(len(p.ids), len(set(p.ids)))
        for required_id in ('pf-preset-select', 'pf-load-preset', 'pf-clear-form'):
            self.assertIn(required_id, p.ids)
        for res_path in p.resources:
            h.path = res_path
            h.do_GET()
            self.assertEqual(out.pop()[0], 200, res_path)

    def test_clean_text_strips_internal_bracket_tags_preserves_korean(self):
        import portfolio_agents as pa
        raw = '상위 1종목 28.7%로 편중돼 있습니다 [concentration][macro]. [financial.AAPL][holdings.AAPL] [중요]'
        cleaned = pa.clean_text(raw)
        self.assertNotIn('[concentration]', cleaned)
        self.assertNotIn('[financial.AAPL]', cleaned)
        self.assertNotIn('[holdings.AAPL]', cleaned)
        self.assertIn('[중요]', cleaned)
        self.assertIn('상위 1종목 28.7%로 편중돼 있습니다.', cleaned)


if __name__ == '__main__':
    unittest.main()
