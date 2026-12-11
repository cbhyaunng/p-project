import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import auto_assets,four_strategies as f,rule_strategies,openai_ai
from engine import InputError
from test_four import fixture

class AutoAssets(unittest.TestCase):
 def raw(self):return dict(start='2024-01-01',end='2024-04-01',capital=100000,monthly=0,symbols=[],purpose='balance',execution='rules',recordId='risk-a',kind='four')
 def response(self):return {'assets':[{'symbol':'SHY','reason':'단기 국채 비중 활용'},{'symbol':'BND','reason':'채권시장 분산'}],'summary':'성향을 반영한 채권 중심 후보입니다.'}
 def test_empty_enables_ai_but_rules_page_requires_assets(self):
  self.assertTrue(f.validate(self.raw())['automatic']);self.assertEqual(f.validate(self.raw())['execution'],'ai')
  with self.assertRaises(InputError):rule_strategies.validate(self.raw())
  with self.assertRaises(InputError):f.validate({**self.raw(),'symbols':['AAPL']})
 def test_invalid_and_duplicate_output_rejected(self):
  for symbols in [('AAPL','NOT_ALLOWED'),('SHY','SHY')]:
   value=self.response()
   for a,s in zip(value['assets'],symbols):a['symbol']=s
   with patch('openai_ai.chat',return_value=value),self.assertRaises(openai_ai.AIError):auto_assets.select({},'balance',100000,0,'2024-01-01','2024-04-01')
 def test_auto_selection_saved_and_evaluation_not_sent(self):
  calls=[]
  def chat(model,schema,payload,task,**kwargs):
   calls.append(payload)
   if 'universe' in payload:return self.response()
   return {k:schema['properties'][k]['enum'][0] for k in ['single','diverse']}
  with tempfile.TemporaryDirectory() as tmp,patch('data_service.DB',Path(tmp)/'db.sqlite'),patch('data_service.get_series',side_effect=lambda s,a,b:fixture(a,b)),patch('data_service.validate_series',return_value={}),patch('openai_ai.chat',side_effect=chat):
   out=f.run(self.raw(),owner_id='owner-a')
   self.assertEqual(len(out['results']),4);self.assertEqual(out['config']['symbols'],['SHY','BND'])
   self.assertEqual(out['config']['assetSelection'],'auto');self.assertEqual(len(calls),2)
   self.assertNotIn('results',calls[0]);self.assertNotIn('prices',calls[0])
   saved=f.recommendations.saved(out['id'],owner_id='owner-a')
   self.assertEqual(saved['assetDiscovery']['assets'][0]['symbol'],'SHY')
 def test_provider_error_stops_before_price_fetch(self):
  with patch('openai_ai.chat',side_effect=openai_ai.AIError('unavailable')),patch('data_service.get_series') as fetch:
   with self.assertRaises(InputError):f.run(self.raw(),owner_id='owner-a')
   fetch.assert_not_called()
