import copy
import os
import io
import json
from pathlib import Path
import tempfile
import unittest
from datetime import date,timedelta
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import InputError,timestamp
from research_engine import simulate
import recommendations as rec
import openai_ai
import data_service as data
import server


def asset(symbol,prices,currency='KRW',start=date(2020,1,1)):
    return dict(symbol=symbol,name=symbol,currency=currency,market='KR' if currency=='KRW' else 'US',
                source='test',version='test-1',fetchedAt='test',bars=[dict(date=(start+timedelta(days=i)).isoformat(),
                   ts=timestamp(start+timedelta(days=i))+3600,price=p) for i,p in enumerate(prices)])


def setup_request(**overrides):
    r=dict(mode='live',execution='rules',required=['TEST.KS','OTHER.KS'],optional=[],capital=100000,risk=3,
           horizon=6,priority='balance',trainStart='2021-01-01',trainEnd='2021-06-30',start='2021-07-01',end='2021-12-31')
    r.update(overrides);return r


class Strategies(unittest.TestCase):
    def test_hold_and_cost_accounting(self):
        s={'A':asset('A',[100]*20)}
        c=dict(family='allocation',weights={'A':1})
        r=simulate(c,s,[],date(2020,1,3),date(2020,1,15),10000,fee_kr=.01)
        self.assertAlmostEqual(r['metrics']['final'],10000/1.01)
        self.assertAlmostEqual(r['metrics']['final']+r['metrics']['tradeCost'],10000)
        self.assertEqual(r['metrics']['trades'],1)

    def test_fx_and_us_fee_accounting(self):
        s={'A':asset('A',[100]*20,'USD')}
        fx=asset('FX',[1000]*10+[1200]*10)['bars']
        r=simulate(dict(family='allocation',weights={'A':1}),s,fx,date(2020,1,3),date(2020,1,15),10000,fee_us=.01,fx_fee=.02)
        self.assertAlmostEqual(r['metrics']['final'],10000/1.02/1.01*1.2)
        self.assertGreater(r['metrics']['fxCost'],0)

    def test_sma_trades_at_next_close(self):
        s={'A':asset('A',[100,100,100,110,120,80,70,110,120,130])}
        r=simulate(dict(family='timing',weights={'A':1},window=3),s,[],date(2020,1,4),date(2020,1,10),10000)
        first=r['trades'][0]
        self.assertEqual(first['price'],120)
        self.assertEqual(first['timestamp'],timestamp(date(2020,1,5))+3600)
        self.assertTrue(all(t['date']>t['signalAt'] for t in r['trades']))
        self.assertEqual(r['trades'][1]['side'],'매도')
        self.assertEqual(r['trades'][1]['price'],70)

    def test_timing_preserves_cash_sleeves(self):
        s={'A':asset('A',[100,100,100,110,120,80,70,110,120,130]),'B':asset('B',[100]*10)}
        r=simulate(dict(family='timing',weights={'A':.5,'B':.5},window=3),s,[],date(2020,1,4),date(2020,1,10),10000)
        self.assertTrue(all(t['symbol']=='A' for t in r['trades']))
        self.assertGreaterEqual(r['points'][-1]['cashKRW'],5000)
        self.assertTrue(all(t['amountKRW']<=5000.001 for t in r['trades'] if t['side']=='매수'))

    def test_band_exact_boundary_and_exceedance(self):
        # 110 vs 90 yields exact 55/45 after buying equally at 100.
        c=dict(family='band',weights={'A':.5,'B':.5},band=.05)
        s={'A':asset('A',[100,100,100]+[110]*12),'B':asset('B',[100,100,100]+[90]*12)}
        r=simulate(c,s,[],date(2020,1,3),date(2020,1,14),10000)
        self.assertEqual(r['metrics']['rebalances'],0)
        s['A']=asset('A',[100,100,100]+[111]*12)
        r=simulate(c,s,[],date(2020,1,3),date(2020,1,14),10000)
        self.assertEqual(r['metrics']['rebalances'],1)
        sell=next(t for t in r['trades'] if t['side']=='매도')
        buys=[t for t in r['trades'] if t['side']=='매수' and t['timestamp']>sell['timestamp']]
        self.assertTrue(buys)
        self.assertFalse(any(t['side']=='매수' and t['timestamp']==sell['timestamp'] for t in r['trades']))

    def test_flat_sma_stays_in_cash(self):
        s={'A':asset('A',[100]*20)}
        r=simulate(dict(family='timing',weights={'A':1},window=3),s,[],date(2020,1,4),date(2020,1,15),10000)
        self.assertEqual(r['metrics']['final'],10000)
        self.assertIsNone(r['metrics']['sharpe'])
        self.assertEqual(r['metrics']['trades'],0)

    def test_incomplete_warmup_rejected(self):
        with self.assertRaises(InputError):simulate(dict(family='timing',weights={'A':1},window=200),{'A':asset('A',[100]*20)},[],date(2020,1,4),date(2020,1,15),10000)


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prices={'TEST.KS':asset('TEST.KS',[100+i*.05+(i%10)*.1 for i in range(732)]),
                    'OTHER.KS':asset('OTHER.KS',[100+i*.015+(i%13)*.2 for i in range(732)])}

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=patch.object(data,'DB',Path(self.temp.name)/'test.sqlite3');self.db.start();data.init()
        self.provider=patch.object(data,'get_series',side_effect=lambda s,*args:copy.deepcopy(self.prices[s]));self.provider.start()

    def tearDown(self):self.provider.stop();self.db.stop();self.temp.cleanup()

    def test_pipeline_and_persistence(self):
        result=rec.run(setup_request())
        self.assertEqual(len(result['results']),4)
        self.assertEqual({r['family'] for r in result['results']},{'allocation','timing','band','baseline'})
        self.assertEqual(result['ai']['status'],'disabled')
        self.assertEqual(rec.saved(result['id'])['selectionHash'],result['selectionHash'])
        self.assertTrue(all(r['points'][0]['value']==100000 for r in result['results']))

    def test_holdout_changes_cannot_change_selection(self):
        before=rec.run(setup_request())
        changed=copy.deepcopy(self.prices)
        for series in changed.values():
            for b in series['bars']:
                if b['ts']>=timestamp(date(2021,8,1)):b['price']*=2
        with patch.object(data,'get_series',side_effect=lambda s,*args:changed[s]):after=rec.run(setup_request())
        self.assertEqual(before['selectionHash'],after['selectionHash'])
        self.assertEqual(before['candidates'],after['candidates'])
        self.assertNotEqual(before['results'][0]['metrics']['final'],after['results'][0]['metrics']['final'])

    def test_ai_failure_is_explicit(self):
        with patch.object(openai_ai,'model_info',side_effect=openai_ai.AIError('not installed')):
            result=rec.run(setup_request(execution='ai',model='missing'))
        self.assertEqual(result['ai']['status'],'failed')
        self.assertIn('AI 추천이 아닙니다',result['ai']['message'])
        self.assertEqual(result['summarySource'],'rules')

    def test_ai_only_receives_selection_metrics(self):
        def choose(model,profile,candidates):
            self.assertNotIn('end',profile)
            self.assertTrue(all('metrics' not in c and 'points' not in c and 'selection' in c for c in candidates))
            return [dict(family=f,candidate_id=next(c['id'] for c in candidates if c['family']==f),focus='mdd') for f in rec.FAMILIES]
        with patch.object(openai_ai,'model_info',return_value={'name':'test','digest':'123'}),patch.object(openai_ai,'choose',side_effect=choose),patch.object(openai_ai,'summarize',side_effect=openai_ai.AIError('summary failed')):
            result=rec.run(setup_request(execution='ai',model='test'))
        self.assertEqual(result['ai']['status'],'success')
        self.assertEqual(result['summarySource'],'rules')
        self.assertIn('summaryError',result['ai'])

    def test_openai_full_pipeline_usage_and_secret_exclusion(self):
        def respond(path, payload):
            self.assertEqual(path, '/responses')
            self.assertEqual(payload['model'], openai_ai.MODEL)
            sent=json.loads(payload['input'][1]['content'])
            if 'candidates' in sent:
                self.assertEqual(len(sent['candidates']),9)
                obj={'selections':[{'family':f,'candidate_id':next(c['id'] for c in sent['candidates'] if c['family']==f),'focus':'mdd'} for f in rec.FAMILIES]}
            else:
                self.assertEqual(len(sent['evaluation_results']),4)
                self.assertTrue(all(set(r)=={'id','metrics'} for r in sent['evaluation_results']))
                obj={'insights':[{'candidate_id':r['id'],'metric':'mdd'} for r in sent['evaluation_results'][:3]]}
            return {'id':'resp_mock','model':openai_ai.MODEL,'status':'completed',
                    'usage':{'input_tokens':100,'output_tokens':50},
                    'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(obj)}]}]}
        with patch.dict(os.environ,{'OPENAI_API_KEY':'secret-test-value'}),patch.object(openai_ai,'call',side_effect=respond) as call:
            result=rec.run(setup_request(execution='ai',model='old-ollama-model',apiKey='secret-test-value'))
        self.assertEqual(call.call_count,2)
        self.assertEqual(result['ai']['status'],'success')
        self.assertEqual(result['summarySource'],'ai')
        self.assertEqual(result['ai']['usage']['inputTokens'],200)
        self.assertEqual(result['ai']['usage']['outputTokens'],100)
        self.assertEqual(result['config']['model'],openai_ai.MODEL)
        saved=rec.saved(result['id'])
        self.assertEqual(saved['ai']['usage']['calls'],2)
        self.assertNotIn('secret-test-value',json.dumps(saved))

    def test_request_constraints(self):
        changes=[{'trainEnd':'2021-07-01'},{'required':['TEST.KS']},{'optional':['EXTRA.KS']},
                 {'required':['TEST.KS','TEST.KS']},{'end':'2021-09-01'},{'feeFX':float('nan')}]
        for change in changes:
            with self.assertRaises(InputError):rec.validate(setup_request(**change))

    def test_candidates_obey_required_and_optional(self):
        raw=setup_request(optional=['EXTRA.KS'],allowAdditional=True)
        c=rec.candidate_set(rec.validate(raw))
        self.assertTrue(all(set(raw['required'])<=set(x['weights'])<=set(raw['required']+raw['optional']) for x in c))
        self.assertTrue(any('EXTRA.KS' in x['weights'] for x in c))
        self.assertTrue(all(abs(sum(x['weights'].values())-1)<1e-10 for x in c))


class AIValidation(unittest.TestCase):
    def test_unknown_candidate_rejected(self):
        candidates=[dict(id=f,family=f) for f in rec.FAMILIES]
        bad={'selections':[dict(family=f,candidate_id='invented',focus='return') for f in rec.FAMILIES]}
        with patch.object(openai_ai,'chat',return_value=bad) as chat:
            with self.assertRaises(openai_ai.AIError):openai_ai.choose('test',{},candidates)
            self.assertEqual(chat.call_count,2)

    def test_valid_ids_and_families(self):
        candidates=[dict(id=f,family=f) for f in rec.FAMILIES]
        rows=[dict(family=f,candidate_id=f,focus='return') for f in rec.FAMILIES]
        with patch.object(openai_ai,'chat',return_value={'selections':rows}):self.assertEqual(openai_ai.choose('test',{},candidates),rows)

    def test_bad_summary_evidence_rejected(self):
        with patch.object(openai_ai,'chat',return_value={'insights':[{'candidate_id':'fake','metric':'return'}]}):
            with self.assertRaises(openai_ai.AIError):openai_ai.summarize('test',[{'id':'A1','family':'allocation','metrics':{}}])

    def test_redirect_blocked(self):
        with self.assertRaises(openai_ai.AIError):openai_ai.NoRedirect().redirect_request(None,None,None,None,None,None)


class AsyncAPI(unittest.TestCase):
    def test_job_endpoint_enqueues_validated_request(self):
        h=object.__new__(server.Handler);h.path='/api/recommend';payload=json.dumps(setup_request()).encode()
        h.headers={'X-Folio-Token':server.TOKEN,'Content-Length':str(len(payload)),'Host':'127.0.0.1:8765','Origin':'http://127.0.0.1:8765'}
        h.rfile=io.BytesIO(payload);out=[];h.json=lambda c,v:out.append((c,v))
        with patch.object(server,'start_research',return_value={'job':'abc'}) as start, patch.object(server.accounts,'require_user',return_value={'id':'test-owner'}):h.do_POST()
        self.assertEqual(out,[(202,{'job':'abc'})]);start.assert_called_once()

    def test_job_snapshot_not_found(self):
        h=object.__new__(server.Handler);h.path='/api/jobs/not-found';out=[];h.json=lambda c,v:out.append(c)
        h.do_GET();self.assertEqual(out,[404])


if __name__=='__main__':unittest.main()
