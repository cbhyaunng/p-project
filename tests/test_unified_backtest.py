"""Cross-entry-point, cash-flow and execution contract regressions."""
import copy
import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import backtest_engine as common
import engine
import four_strategies as four
import research_engine
import recommendations
import rule_strategies
from test_mvp import request, series, fx
from test_four import fixture


class UnifiedBacktest(unittest.TestCase):
    def setUp(self):
        self.start = date(2021, 1, 1)
        self.end = date(2021, 6, 30)
        self.prices = {'KR': series('KR', price=lambda d: 100+d.month*2+d.day%7),
                       'US': series('US', 'USD', lambda d: 80+d.month*5-d.day%9)}
        self.fx = fx(lambda d: 1000+d.month*8-d.day)
        self.weights = {'KR': .4, 'US': .6}
        self.fees = dict(fee_kr=.00015, fee_us=.0005, fx_fee=.001)

    def run_common(self, **options):
        return common.simulate(dict(family='allocation', weights=self.weights),
                               self.prices, self.fx, self.start, self.end, 120000,
                               **self.fees, **options)

    def assert_accounting(self, result):
        last = result['points'][-1]
        self.assertAlmostEqual(last['value'], last['cash']+sum(h['value'] for h in result['holdings']))
        self.assertAlmostEqual(result['metrics']['profit'], last['value']-last['contributed'])
        self.assertAlmostEqual(result['metrics']['cost'], sum(t['feeKRW']+t['fxFeeKRW'] for t in result['trades']))
        for p in result['points']:
            self.assertGreaterEqual(p['cashKRW'], -1e-6)
            self.assertGreaterEqual(p['cashUSD'], -1e-6)
            self.assertGreaterEqual(p['cash']+.01, p['reserved'])
        for t in result['trades']:
            self.assertGreater(t['date'], t['signalAt'])
        json.dumps(result, allow_nan=False)

    def test_all_research_callers_share_the_same_kernel(self):
        for module in (research_engine, four, recommendations, rule_strategies):
            self.assertIs(module.simulate, common.simulate)

    def test_identical_lump_sum_across_all_entry_points(self):
        raw=request([dict(symbol='KR',weight=40),dict(symbol='US',weight=60)],
                    feeKR=.015,feeUS=.05,feeFX=.1)
        legacy=engine.backtest(raw,self.prices,self.fx)[0]
        research=self.run_common()
        four_way=four.compare(self.weights,self.prices,self.fx,self.start,self.end,120000,0,False)
        for result in (legacy,research,four_way):
            self.assert_accounting(result)
            self.assertEqual(result['engine']['version'],common.ENGINE_VERSION)
            for key in research['metrics']:
                if research['metrics'][key] is None:self.assertIsNone(result['metrics'][key])
                else:self.assertAlmostEqual(result['metrics'][key],research['metrics'][key],places=7,msg=key)
            self.assertEqual(result['trades'],research['trades'])

    def test_identical_dca_for_matching_calendars(self):
        raw=request([dict(symbol='KR',weight=40),dict(symbol='US',weight=60)],feeKR=.015,feeUS=.05,feeFX=.1)
        a=engine.backtest(raw,self.prices,self.fx)[1]
        b=four.compare(self.weights,self.prices,self.fx,self.start,self.end,120000,0,True)
        self.assertEqual(a['metrics'],b['metrics'])
        self.assertEqual(a['trades'],b['trades'])
        self.assert_accounting(a)

    def test_different_existing_purchase_calendars_are_preserved(self):
        start=date(2021,1,15)
        raw=request(start=str(start),end='2021-03-31',months=3)
        a=engine.backtest(raw,{'TEST.KS':series()},[])[1]
        b=four.compare({'TEST.KS':1},{'TEST.KS':series()},[],start,date(2021,3,31),120000,0,True)
        self.assertEqual([x['date'] for x in a['schedule']],['2021-01-15','2021-02-01','2021-03-01'])
        self.assertEqual([x['date'] for x in b['schedule']],['2021-01-15','2021-02-15','2021-03-15'])

    def test_four_way_runs_once_not_once_per_asset_and_deposit(self):
        with patch('four_strategies.simulate',wraps=common.simulate) as spy:
            result=four.compare(self.weights,self.prices,self.fx,self.start,self.end,120000,10000,True)
        self.assertEqual(spy.call_count,1)
        self.assertEqual(result['metrics']['contributed'],170000)
        self.assert_accounting(result)

    def test_deposit_is_not_a_return_or_a_drawdown_recovery(self):
        points=[dict(date='2021-01-01',value=100,contributed=100,cashKRW=100,cashUSD=0),
                dict(date='2021-01-02',value=80,contributed=100,cashKRW=80,cashUSD=0),
                dict(date='2021-01-03',value=180,flow=100,contributed=200,cashKRW=180,cashUSD=0)]
        m=common.metrics(points,100,[])
        self.assertAlmostEqual(m['twr'],-.2)
        self.assertAlmostEqual(m['simpleReturn'],-.1)
        self.assertAlmostEqual(points[-1]['drawdown'],-.2)
        self.assertEqual(m['profit'],-20)
        self.assertAlmostEqual(common.monthly_returns(points)[0]['return'],-.2)

    def test_cash_only_late_contribution(self):
        start=date(2024,1,1);end=date(2024,4,1)
        prices={'A':fixture(start-timedelta(days=5),end-timedelta(days=2))}
        result=four.compare({'A':1},prices,[],start,end,100000,10000,True)
        self.assertEqual(result['metrics']['contributed'],130000)
        self.assertAlmostEqual(result['points'][-1]['cash'],35000)
        self.assertAlmostEqual(result['metrics']['profit'],-result['metrics']['cost'])
        self.assert_accounting(result)

    def test_legacy_unexecutable_last_purchase_still_rejected(self):
        raw=request(start='2021-01-01',end='2021-06-01',months=6)
        prices=series();prices['bars']=[b for b in prices['bars'] if b['date']<'2021-06-01']
        with self.assertRaises(engine.InputError):engine.backtest(raw,{'TEST.KS':prices},[])

    def test_quarterly_rebalancing_preserves_reserve_and_delays_buys(self):
        raw=request([dict(symbol='KR',weight=40),dict(symbol='US',weight=60)])
        result=engine.backtest(raw,self.prices,self.fx)[3]
        self.assert_accounting(result)
        sells=[t for t in result['trades'] if t['side']=='매도']
        self.assertTrue(sells)
        self.assertTrue(all(t['date'].startswith('2021-04') for t in sells))
        for sell in sells:
            self.assertFalse(any(t['side']=='매수' and t['timestamp']==sell['timestamp'] for t in result['trades']))

    def test_same_timestamp_assets_cannot_reuse_sale_proceeds(self):
        start=date(2021,1,1);end=date(2021,6,30)
        prices={'A':series('A',price=lambda d:200 if d.year==2021 and d.month>=3 else 100),
                'B':series('B')}
        result=common.simulate(dict(family='quarterly',weights={'A':.5,'B':.5}),prices,[],start,end,100000)
        sells=[t for t in result['trades'] if t['side']=='매도'];self.assertTrue(sells)
        for sell in sells:
            self.assertFalse(any(t['side']=='매수' and t['timestamp']==sell['timestamp'] for t in result['trades']))
        self.assert_accounting(result)

    def test_order_reservations_do_not_leave_affordable_krw_orders_unfilled(self):
        # Rising A generates cash at rebalance; B and C must both receive their budget.
        prices={'A':series('A',price=lambda d:200 if d.year==2021 and d.month>=3 else 100),
                'B':series('B'),'C':series('C')}
        raw=request([dict(symbol=s,weight=w) for s,w in [('A',50),('B',25),('C',25)]])
        result=engine.backtest(raw,prices,[])[3]
        self.assertAlmostEqual(result['points'][-1]['cash'],0,places=6)
        self.assert_accounting(result)

    def test_mixed_currency_rebalance_spends_available_krw_above_reserve(self):
        raw=request([dict(symbol='KR',weight=40),dict(symbol='US',weight=60)],
                    feeKR=.15,feeUS=.2,feeFX=.3)
        result=engine.backtest(raw,self.prices,self.fx)[3]
        purchase=next(t for t in result['trades'] if t['symbol']=='KR' and
                      t['side']=='매수' and t['date'].startswith('2021-04-05'))
        # The May/June tranches remain protected, but the April rebalance is funded.
        self.assertAlmostEqual(purchase['cashKRW'],40000,places=6)
        self.assertAlmostEqual(purchase['amountKRW'],1047.7467802384313,places=6)
        self.assert_accounting(result)

    def test_sorted_input_without_mutating_callers(self):
        before=copy.deepcopy(self.prices)
        expected=self.run_common()
        for item in self.prices.values():item['bars'].reverse()
        snapshot=copy.deepcopy(self.prices)
        actual=self.run_common()
        self.assertEqual(actual,expected)
        self.assertEqual(self.prices,snapshot)
        self.prices=before

    def test_future_changes_cannot_alter_past_trades(self):
        before=self.run_common()
        cutoff=engine.timestamp(date(2021,4,1))
        for item in self.prices.values():
            for bar in item['bars']:
                if bar['ts']>=cutoff:bar['price']*=2
        after=self.run_common()
        self.assertEqual([t for t in before['trades'] if t['timestamp']<cutoff],
                         [t for t in after['trades'] if t['timestamp']<cutoff])
        self.assertEqual([p for p in before['points'] if p['date']<'2021-04-01'],
                         [p for p in after['points'] if p['date']<'2021-04-01'])

    def test_invalid_weights_prices_and_schedule_rejected(self):
        for weight in (float('nan'),float('inf'),-1,True):
            with self.assertRaises(engine.InputError):
                common.simulate(dict(family='allocation',weights={'KR':weight}),self.prices,self.fx,self.start,self.end,10000)
        for price in (0,-1,float('nan')):
            broken=copy.deepcopy(self.prices);broken['KR']['bars'][0]['price']=price
            with self.assertRaises(engine.InputError):
                common.simulate(dict(family='allocation',weights=self.weights),broken,self.fx,self.start,self.end,10000)
        row=dict(date=str(self.start),deposit=120000,initialPurchase=120000)
        for schedule in ([row,row],[{**row,'initialPurchase':100}], [{**row,'deposit':float('nan')}], []):
            with self.assertRaises(engine.InputError):self.run_common(schedule=schedule)

    def test_metadata_and_result_are_serializable_without_mutating_candidate(self):
        result=self.run_common()
        self.assertEqual(result['engine']['annualization'],365)
        self.assertEqual(result['engine']['feeFX'],.001)
        self.assertEqual(result['engine']['baseCurrency'],'KRW')
        self.assert_accounting(result)


if __name__=='__main__':unittest.main()
