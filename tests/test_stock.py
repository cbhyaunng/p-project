import unittest,tempfile,math,json
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
import stock_analysis as s
from engine import InputError,timestamp

def series(symbol,start,end):
 bars=[{'date':(start+timedelta(days=i)).isoformat(),'ts':timestamp(start+timedelta(days=i))+3600,'price':100+i*.1+math.sin(i)} for i in range((end-start).days+1)]
 return dict(symbol=symbol,name='Test security',market='US',currency='USD',source='isolated test',bars=bars)
def reply(model,schema,payload,task,**kwargs):
 if 'reports' in payload:return dict(summary='지표와 근거를 종합했습니다.',conflicts=['추세와 위험의 관점 차이가 있습니다.'],watch=['누락된 재무 항목 확인'])
 return dict(assessment='neutral',summary='제공된 근거에 따른 중립 의견입니다.',points=[dict(text='근거 검토 결과입니다.',evidenceIds=[payload['evidence'][0]['id']])])
class Stock(unittest.TestCase):
 def test_input(self):
  for raw in [{'symbol':'../file','asOf':'2024-01-01'},{'symbol':'AAPL','asOf':'2999-01-01'}]:
   with self.assertRaises(InputError):s.validate(raw)
 def test_metrics_flat_and_identical_beta(self):
  rows=series('A',date(2024,1,1),date(2024,4,1))['bars'];m=s.metrics(rows,rows)
  self.assertAlmostEqual(m['beta'],1);self.assertGreaterEqual(m['cvar95'],m['var95']);self.assertTrue(0<=m['rsi']<=100)
  for b in rows:b['price']=100
  m=s.metrics(rows,rows);self.assertEqual(m['rsi'],50);self.assertEqual(m['mdd'],0);self.assertIsNone(m['beta']);self.assertEqual(m['macd'],0)
 def test_missing_data_partial_result_and_owner(self):
  with tempfile.TemporaryDirectory() as tmp,patch('data_service.DB',Path(tmp)/'db'),patch('data_service.get_series',side_effect=series),patch('stock_analysis.supplementary',return_value=dict(financial=None,news=[],volume=None,warnings=['missing'])),patch('openai_ai.chat',side_effect=reply) as ai:
   out=s.run({'symbol':'AAPL','asOf':'2024-04-01'},owner_id='a')
   self.assertEqual(ai.call_count,3);self.assertIsNone(out['totalScore']);self.assertEqual(out['agents'][0]['status'],'unavailable')
   self.assertTrue(all(p['date']<='2024-04-01' for p in out['prices']))
   self.assertEqual(s.recommendations.saved(out['id'],owner_id='a')['kind'],'stock')
   with self.assertRaises(InputError):s.recommendations.saved(out['id'],owner_id='b')
 def test_full_pipeline_scores_and_failed_roles(self):
  extra=dict(financial={'trailingPE':20},news=[dict(title='News',excerpt='Report',url='https://example.com/news',publishedAt='2024-04-01T00:00:00Z')],volume=100,warnings=[])
  with tempfile.TemporaryDirectory() as tmp,patch('data_service.DB',Path(tmp)/'db'),patch('data_service.get_series',side_effect=series),patch('stock_analysis.supplementary',return_value=extra),patch('openai_ai.chat',side_effect=reply) as ai:
   out=s.run({'symbol':'AAPL','asOf':'2024-04-01'},owner_id='a');self.assertEqual(ai.call_count,5);self.assertEqual(out['totalScore'],50)
  with patch('openai_ai.chat',side_effect=s.openai_ai.AIError('fail')):
   r,u=s.analyze_role('technical','기술적 분석',[{'id':'PRICE'}]);self.assertEqual(r['status'],'failed')
 def test_past_fundamentals_not_requested(self):
  import sys,types
  from unittest.mock import Mock
  ticker=Mock();ticker.get_news.return_value=[]
  with patch('evidence_collection.historical_news',return_value=[]),patch('evidence_collection.public_reports',return_value=iter([])),patch.dict(sys.modules,{'yfinance':types.SimpleNamespace(Ticker=lambda x:ticker)}):
   result=s.supplementary('AAPL',date(2024,1,1));ticker.get_info.assert_not_called();self.assertIsNone(result['financial'])
 def test_invalid_evidence_id_is_rejected(self):
  value=dict(assessment='neutral',summary='test',points=[dict(text='test',evidenceIds=['wrong'])])
  with patch('openai_ai.chat',return_value=value):self.assertEqual(s.analyze_role('technical','기술적 분석',[{'id':'PRICE'}])[0]['status'],'failed')
