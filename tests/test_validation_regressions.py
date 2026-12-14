import copy
from datetime import date
import unittest
from unittest.mock import patch

from test_backtest_validation import _series, _wrap_hub
import backtest_engine as engine
import validation
import strategy_analytics as analytics


class ValidationRegressions(unittest.TestCase):
    def setUp(self):
        self.series = {'AAA': _series('AAA','KRW', [('2025-01-02',10000),
                       ('2025-01-03',10000), ('2025-01-06',11000)])}
        self.row = engine.simulate(dict(family='allocation',weights={'AAA':1.0}),
            self.series, [], date(2025,1,3), date(2025,1,6), 1_000_000, fee_kr=.001)

    def wrap(self, row):
        return _wrap_hub(row,['AAA'],'2025-01-03','2025-01-06',1_000_000)

    def verify(self, row):
        return validation.validate_run(self.wrap(row), series_map=self.series, fx_bars=[])

    def test_trade_fields_match_single_ledger_event(self):
        self.assertEqual(self.verify(self.row)['blockedStrategyIds'], [])
        for key in ['feeKRW','fxFeeKRW','units','amountKRW','fx','timestamp','cashKRW','cashUSD']:
            with self.subTest(field=key):
                bad=copy.deepcopy(self.row)
                bad['trades'][0][key]+=1
                self.assertEqual(self.verify(bad)['blockedStrategyIds'],['s1'])
        for key in ['symbol','accountId','signalId','orderId','currency','side']:
            with self.subTest(field=key):
                bad=copy.deepcopy(self.row)
                bad['trades'][0][key]='changed'
                self.assertEqual(self.verify(bad)['blockedStrategyIds'],['s1'])

    def test_fee_settings(self):
        data=self.wrap(self.row)
        data['config']['feeKR']=5
        val=validation.validate_run(data,series_map=self.series,fx_bars=[])
        self.assertEqual(val['blockedStrategyIds'],['s1'])

    def test_execution_rate_matches_charge(self):
        self.row['engine']['feeKR']=.002
        result=self.verify(self.row)
        self.assertIn('trade_fee_rate',[f['check'] for f in result['strategyVerdicts']['s1']['findings']])

    def test_period_boundaries(self):
        for field, value in [('date','2025-01-07T00:00:00+00:00'), ('date','2025-01-07T12:00:00Z'),
                             ('signalAt','2025-01-02T23:59:59Z')]:
            bad=copy.deepcopy(self.row)
            bad['trades'][0][field]=value
            result=self.verify(bad)
            self.assertIn('period_boundary',[f['check'] for f in result['strategyVerdicts']['s1']['findings']])

    def test_calendar_and_monthly_report(self):
        for field in ['date','missing','monthly','month','nav','drawdown']:
            with self.subTest(field=field):
                bad=copy.deepcopy(self.row)
                if field=='date':bad['points'][1]['date']='2024-12-01'
                elif field=='missing':bad['monthly']=[]
                elif field=='monthly':bad['monthly'][0]['return']+=.1
                elif field=='month':bad['monthly'][0]['month']='2024-10'
                else:bad['points'][1][field]+=.1
                self.assertEqual(self.verify(bad)['blockedStrategyIds'],['s1'])

    def test_data_failure_hash_or_missing_excludes_ranking_and_saved_report(self):
        for mode in ['duplicate','hash','missing','legacy']:
            with self.subTest(mode=mode):
                data=self.wrap(copy.deepcopy(self.row))
                data['report']={'summary':'old'}
                series=copy.deepcopy(self.series)
                if mode=='duplicate':series['AAA']['bars'].append(series['AAA']['bars'][0])
                if mode=='hash':data['inputHash']='0'*64
                if mode=='missing':series=None
                if mode=='legacy':data['results'][0].pop('ledger')
                with patch('validation.checks.load_run_inputs',return_value=(series,[], 'snapshot' if series else 'none')),patch.object(analytics,'load_price_series',return_value={}):
                    out=analytics.enrich_hub_result(data)
                self.assertEqual(out['validation']['blockedStrategyIds'],['s1'])
                self.assertEqual(out['validation']['strategyVerdicts']['s1']['status'],'fail' if mode=='duplicate' else 'unverifiable')
                self.assertFalse(out['analytics']['rankings']['profitability']['twr'])
                self.assertFalse(out.get('report'))
                self.assertIn('report',data)
