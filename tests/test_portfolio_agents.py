"""Exercise parallel specialist, synthesis, persistence and manual retry without network access."""
import json
from threading import Barrier
from unittest.mock import patch
import unittest

import portfolio_agents as agents
import portfolio_diagnosis as pd
from backtest_types import InputError
from test_portfolio_diagnosis import (fixture_fx, fixture_quote, fixture_series, fixture_supp)
import test_portfolio_diagnosis as fixtures


class PortfolioAgents(unittest.TestCase):
    setUp=fixtures.PortfolioDiagnosisTests.setUp
    tearDown=fixtures.PortfolioDiagnosisTests.tearDown

    def diagnose(self, **overrides):
        req=dict(holdings=[dict(symbol='005930.KS',quantity=10),dict(symbol='AAPL',quantity=2)])
        req.update(overrides)
        return pd.run(req,owner_id='alice',quote_fn=fixture_quote,fx_fn=fixture_fx,
                      series_fn=fixture_series,supp_fn=fixture_supp)

    def provider(self,path,body):
        payload=json.loads(body['input'][1]['content'])
        self.requests.append(body)
        if body['model']==agents.MINI:
            if self.barrier:
                self.barrier.wait(timeout=5)
            role=next(k for k,t in agents.TASKS.items() if t in body['input'][0]['content'])
            answer=dict(summary='분석 '+role)
        else:
            role='final'
            self.reports.append(payload['reports'])
            answer=dict(summary='진단',strengths=[],agreements=['현금'],disagreements=['위험'],
                        risksPriorities=[],holdingReviews=[dict(symbol=h['symbol'],positives='',risks='',portfolioRole='')
                        for h in payload['holdings']],scenarios=[dict(id=k,title=k,rationale='',tradeoffs='',targetWeights=None)
                        for k in ('keep','new_money','rebalance')])
        if role in self.fail:
            raise agents.ai.AIError('연결 실패')
        return dict(model=body['model'],status='completed',usage=dict(input_tokens=200,output_tokens=100),
                    output=[dict(type='message',content=[dict(type='output_text',text=json.dumps(answer))])])

    def mock(self,*failed):
        self.fail=set(failed)
        self.barrier=None
        self.requests=[]
        self.reports=[]
        self.enterContext(patch.object(agents.ai,'api_key',return_value='test'))
        self.enterContext(patch.object(agents.ai,'call',side_effect=self.provider))

    def test_parallel_roles_and_budget(self):
        self.mock()
        self.barrier=Barrier(4)
        result=self.diagnose()['tradingAgents']
        self.assertEqual(result['status'],'completed',result['agents'])
        self.assertEqual(result['usage']['calls'],5)
        self.assertEqual(result['usage']['inputTokens'],1000)
        self.assertEqual(result['advice']['agreements'],['현금'])
        self.assertEqual(set(self.reports[0]),set(agents.ROLES))
        self.assertEqual([r['model'] for r in self.requests],[agents.MINI]*4+['gpt-5.4'])
        self.assertLess(sum(agents.token_count(r)+r['max_output_tokens'] for r in self.requests),25000)

    def test_partial_retry_owner_and_no_repeat(self):
        self.mock('macro')
        first=self.diagnose()
        self.assertEqual(first['tradingAgents']['status'],'partial')
        self.assertNotIn('macro',self.reports[0])
        req=dict(retryId=first['id'])
        with self.assertRaises(InputError):
            pd.run(req,owner_id='bob')
        again=pd.run(req,owner_id='alice')
        self.assertEqual(len(self.requests),6)
        self.assertEqual(again['tradingAgents']['advice'],first['tradingAgents']['advice'])
        self.fail.clear()
        result=pd.run(req,owner_id='alice')
        self.assertEqual(len(self.requests),8)
        self.assertEqual(result['tradingAgents']['status'],'completed')
        self.assertEqual(result['tradingAgents']['retryInputs'],{})
        self.assertEqual(set(self.reports[-1]),set(agents.ROLES))
        self.assertEqual(result['valuation'],first['valuation'])
        with self.assertRaises(InputError):
            pd.run(req,owner_id='alice')

    def test_only_synthesis_retry(self):
        self.mock('final')
        first=self.diagnose()
        self.assertEqual(first['tradingAgents']['status'],'partial')
        self.fail.clear()
        result=pd.run(dict(retryId=first['id']),owner_id='alice')
        self.assertEqual(result['tradingAgents']['status'],'completed')
        self.assertEqual(len(self.requests),6)
        self.assertEqual(self.reports[0],self.reports[1])

    def test_all_failed_never_synthesized(self):
        self.mock(*agents.ROLES)
        first=self.diagnose()
        self.assertEqual(len(self.requests),4)
        self.assertEqual(first['tradingAgents']['status'],'failed')
        self.assertIsNone(first['tradingAgents']['advice'])
        self.assertFalse(self.reports)

    def test_missing_prices_block_weights_and_empty_portfolio_calls(self):
        self.mock()
        req=dict(holdings=[dict(symbol='AAPL',quantity=1)])
        unavailable=pd.run(req,owner_id='alice',quote_fn=lambda s:None,fx_fn=fixture_fx,
                           series_fn=fixture_series,supp_fn=fixture_supp)
        self.assertEqual(unavailable['tradingAgents']['status'],'unavailable')
        self.assertFalse(self.requests)
        result=pd.run(dict(holdings=req['holdings']+[dict(symbol='005930.KS',quantity=1)]),
                      owner_id='alice',quote_fn=lambda s:None if s=='AAPL' else fixture_quote(s),
                      fx_fn=fixture_fx,series_fn=fixture_series,supp_fn=fixture_supp)
        schema=self.requests[-1]['text']['format']['schema']
        self.assertEqual(schema['properties']['scenarios']['items']['properties']['targetWeights'],{'type':'null'})
        self.assertFalse(result['valuation']['valuationComplete'])

    def test_ten_assets_budget_and_role_data(self):
        self.mock()
        result=self.diagnose()
        self.requests.clear()
        v,q=result['valuation'],result['quant']
        syms=[f'ABC{i}.KS' for i in range(10)]
        v['holdings']=[dict(v['holdings'][0],symbol=s,weight=.1) for s in syms]
        q['perAsset']={s:q['perAsset']['AAPL'] for s in syms}
        q['correlations']={s:{t:0.999 for t in syms} for s in syms}
        supplement={'bySymbol':{s:dict(news=[dict(title='기사 제목 '*15)]*4,
                                      financial={str(k):k*2.56 for k in range(14)}) for s in syms}}
        packets=agents.packets(v,q,supplement,result['conditions'])
        out=agents.review(v,q,result['conditions'],packets,lambda *a:None)
        self.assertEqual(out['status'],'completed')
        self.assertEqual(len(self.requests),5)
        self.assertLess(sum(agents.token_count(r)+r['max_output_tokens'] for r in self.requests),25000)
        for req in self.requests:
            packet=json.loads(req['input'][1]['content'])
            self.assertEqual([h['symbol'] for h in packet['holdings']],syms)
            if 'window' in packet:
                self.assertIn('metrics',packet)
                self.assertNotIn('news',packet)
