import copy,tempfile,unittest
from pathlib import Path
from datetime import date,timedelta,datetime,timezone
from unittest.mock import patch
from engine import InputError,timestamp
from research_engine import simulate,rule_weights
from test_research import asset
import rule_strategies as rules

class RuleEngine(unittest.TestCase):
 def series(self):
  return {'A':asset('A',[100+i*.2+(i%5)*.1 for i in range(240)]),'B':asset('B',[150-i*.1+(i%7)*.2 for i in range(240)])}
 def simulate(self,family,series=None,**kwargs):
  return simulate(dict(family=family,weights={'A':.5,'B':.5},window=60 if family=='inverse_vol' else 63),series or self.series(),[],date(2020,4,1),date(2020,7,1),100000,**kwargs)
 def test_momentum_positive_top_negative_cash_and_tie(self):
  base={'B':.5,'A':.5}
  w,_=rule_weights('momentum',{'A':[100,120],'B':[100,110]},base);self.assertEqual(w,{'B':0,'A':1})
  w,_=rule_weights('momentum',{'A':[100,90],'B':[100,80]},base);self.assertEqual(sum(w.values()),0)
  w,_=rule_weights('momentum',{'A':[100,110],'B':[100,110]},base);self.assertEqual(w['A'],1)
 def test_inverse_vol_lower_risk_more_weight_and_floor(self):
  w,e=rule_weights('inverse_vol',{'A':[100,101,100,101],'B':[100,110,90,110]},{'A':.5,'B':.5})
  self.assertGreater(w['A'],w['B']);self.assertAlmostEqual(sum(w.values()),1)
  w,_=rule_weights('inverse_vol',{'A':[100]*5,'B':[100]*5},{'A':.5,'B':.5});self.assertEqual(w,{'A':.5,'B':.5})
 def test_monthly_decisions_and_execution_delay(self):
  out=self.simulate('monthly',fee_kr=.001)
  self.assertTrue(out['trades']);self.assertEqual(len(out['signals']),4)
  self.assertTrue(all(datetime.fromtimestamp(s['timestamp'],timezone.utc).day==1 for s in out['signals']))
  self.assertTrue(all(t['date']>t['signalAt'] for t in out['trades']))
  self.assertGreater(out['metrics']['tradeCost'],0)
  self.assertTrue(all(p['cash']>=-1e-6 for p in out['points']))
 def test_sell_then_buy_strict_order(self):
  out=self.simulate('monthly');sells=[t for t in out['trades'] if t['side']=='매도'];self.assertTrue(sells)
  first=sells[0]['timestamp'];buys=[t['timestamp'] for t in out['trades'] if t['side']=='매수' and t['timestamp']>=first]
  self.assertTrue(buys);self.assertGreater(min(buys),first)
 def test_momentum_all_negative_stays_cash(self):
  s={k:asset(k,[300-i for i in range(240)]) for k in ('A','B')}
  out=self.simulate('momentum',s);self.assertEqual(out['metrics']['trades'],0);self.assertEqual(out['metrics']['final'],100000)
 def test_warmup_rejected(self):
  with self.assertRaises(InputError):simulate(dict(family='inverse_vol',weights={'A':1},window=60),{'A':asset('A',[100]*30)},[],date(2020,1,10),date(2020,1,20),1000)
 def test_future_price_changes_do_not_change_past_decisions(self):
  original=self.series();modified=copy.deepcopy(original);cut=timestamp(date(2020,6,1))
  for item in modified.values():
   for bar in item['bars']:
    if bar['ts']>=cut:bar['price']*=3
  for family in ('monthly','momentum','inverse_vol'):
   before=self.simulate(family,original);after=self.simulate(family,modified)
   self.assertEqual([s for s in before['signals'] if s['timestamp']<cut],[s for s in after['signals'] if s['timestamp']<cut])
   self.assertEqual([t for t in before['trades'] if t['timestamp']<cut],[t for t in after['trades'] if t['timestamp']<cut])
 def test_constant_market_fee_conservation(self):
  s={k:asset(k,[100]*240) for k in ('A','B')}
  out=self.simulate('monthly',s,fee_kr=.001)
  self.assertAlmostEqual(out['metrics']['final']+out['metrics']['tradeCost'],100000,places=6)
 def test_pipeline_owner_and_no_ai(self):
  raw=dict(start='2020-04-01',end='2020-07-01',capital=100000,symbols=['AAPL','BND'],recordId='risk-a',kind='rules')
  with tempfile.TemporaryDirectory() as tmp,patch('data_service.DB',Path(tmp)/'market.sqlite3'),patch('data_service.get_series',side_effect=lambda s,*args:asset(s,[100+i*.1+(i%5)*.2 for i in range(240)])),patch('data_service.validate_series',return_value={}),patch('openai_ai.chat',side_effect=AssertionError('AI must not be called')):
   result=rules.run(raw,owner_id='A');self.assertEqual(len(result['results']),4)
   self.assertEqual({r['id'] for r in result['results']},{'monthly','timing','momentum','inverse_vol'})
   self.assertEqual(rules.recommendations.saved(result['id'],owner_id='A')['kind'],'rules')
   with self.assertRaises(InputError):rules.recommendations.saved(result['id'],owner_id='B')
  with self.assertRaises(InputError):rules.run(raw,owner_id=None)
  with self.assertRaises(InputError):rules.validate({**raw,'monthly':1000})
