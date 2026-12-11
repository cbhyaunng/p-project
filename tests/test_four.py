import unittest, tempfile,json
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
import four_strategies as f
from engine import timestamp,InputError

def fixture(start,end,price=lambda i:100,currency='KRW'):
 return dict(name='Test',symbol='AAPL',currency=currency,source='test',version='test',fetchedAt='test',bars=[dict(ts=timestamp(start+timedelta(days=i))+3600,price=price(i),date=(start+timedelta(days=i)).isoformat()) for i in range((end-start).days+1)])
class Four(unittest.TestCase):
 def test_schedule_month_end(self):
  self.assertEqual([d.isoformat() for d in f.months(date(2024,1,31),date(2024,3,31))],['2024-01-31','2024-02-29','2024-03-31'])
 def test_flat_deposits_not_return(self):
  start=date(2024,1,1);end=date(2024,4,1);series={'A':fixture(start-timedelta(days=5),end)}
  with patch('four_strategies.simulate',wraps=f.simulate):
   for installment in (True,False):
    r=f.compare({'A':1},series,[],start,end,100000,10000,installment)
    self.assertEqual(r['metrics']['contributed'],130000)
    self.assertLess(r['metrics']['twr'],0)
    self.assertGreater(r['metrics']['twr'],-.001)
    self.assertAlmostEqual(r['metrics']['profit'],-r['metrics']['cost'],places=6)
 def test_timing_differs_same_budget(self):
  start=date(2024,1,1);end=date(2024,4,1);series={'A':fixture(start-timedelta(days=5),end,lambda i:100+i)}
  a=f.compare({'A':1},series,[],start,end,100000,0,False);b=f.compare({'A':1},series,[],start,end,100000,0,True)
  self.assertGreater(a['metrics']['final'],b['metrics']['final']);self.assertEqual(a['metrics']['contributed'],b['metrics']['contributed'])
 def test_us_flat_fx_cost(self):
  start=date(2024,1,1);end=date(2024,4,1);item=fixture(start-timedelta(days=5),end,currency='USD');fx=[{**b,'price':1300} for b in item['bars']]
  r=f.compare({'A':1},{'A':item},fx,start,end,100000,0,False)
  self.assertAlmostEqual(r['metrics']['profit'],-r['metrics']['cost'],places=6)
 def test_no_future_close_cash_retained(self):
  start=date(2024,1,1);end=date(2024,4,1);item=fixture(start-timedelta(days=5),end-timedelta(days=2))
  r=f.compare({'A':1},{'A':item},[],start,end,100000,10000,True)
  self.assertEqual(r['metrics']['contributed'],130000);self.assertAlmostEqual(r['metrics']['profit'],-r['metrics']['cost'],places=6)
 def test_ai_invalid_is_labeled_fallback(self):
  rows=[dict(id='1',kind='single',score=1),dict(id='2',kind='diverse',score=1)]
  with patch('openai_ai.chat',return_value={'single':'bad','diverse':'2'}):
   selected,ai=f.choose(rows,{},'ai');self.assertEqual(ai['status'],'failed');self.assertEqual(selected['single'],'1')
 def test_owner_profile_and_complete_save(self):
  start=date(2024,1,1);end=date(2024,4,1);raw=dict(start=str(start),end=str(end),capital=100000,monthly=10000,symbols=['AAPL','BND'],purpose='balance',execution='rules',recordId='risk-a',kind='four')
  records=[dict(id='risk-a',answers=[4]*10)]
  with tempfile.TemporaryDirectory() as tmp,patch('data_service.DB',Path(tmp)/'market.sqlite3'),patch('data_service.get_series',side_effect=lambda s,a,b:fixture(a,b)),patch('data_service.validate_series',return_value={}):
   out=f.run(raw,owner_id='owner-a');self.assertEqual(len(out['results']),4)
   self.assertEqual(out['results'][0]['weights'],out['results'][1]['weights'])
   self.assertEqual(out['results'][2]['weights'],out['results'][3]['weights'])
   self.assertEqual(f.recommendations.saved(out['id'],owner_id='owner-a')['kind'],'four')
   with self.assertRaises(InputError):f.recommendations.saved(out['id'],owner_id='other')
  with self.assertRaises(InputError):f.run(raw,owner_id=None)
 def test_missing_confirmation_rejected(self):
  with self.assertRaises(InputError):f.validate(dict(start='2024-01-01',end='2024-05-01',symbols=['AAPL','BND'],purpose='balance',execution='rules'))
 def test_holdout_prices_never_change_training_selection(self):
  raw=dict(start='2024-01-01',end='2024-04-01',capital=100000,monthly=0,symbols=['AAPL','BND'],purpose='balance',execution='rules',recordId='risk-a',kind='four')
  outputs=[]
  for multiplier in (1,2):
   def get(s,a,b):
    item=fixture(a,b)
    for bar in item['bars']:
     if bar['ts']>=timestamp(date(2024,1,1)):bar['price']*=multiplier
    return item
   with tempfile.TemporaryDirectory() as tmp,patch('data_service.DB',Path(tmp)/'market.sqlite3'),patch('data_service.get_series',side_effect=get),patch('data_service.validate_series',return_value={}):outputs.append(f.run(raw,owner_id='owner-a'))
  self.assertEqual([r['selection'] for r in outputs[0]['results']],[r['selection'] for r in outputs[1]['results']])
