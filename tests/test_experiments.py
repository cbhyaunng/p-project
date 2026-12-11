import copy
import io
import json
from datetime import date,timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import experiment_lab as lab
import backtest_engine as engine
import recommendations
import server
from backtest_types import InputError,timestamp
from test_research import asset
from test_landing import Markup


def config(**overrides):
    raw=dict(start='2021-01-01',end='2021-03-31',capital=100000,symbols=['A','B'],
             cadence='monthly',repeats=1,cells=[dict(data='price',length='short')],
             documents=[],rates=dict(input=1,cached=.5,output=2))
    raw.update(overrides);return raw


def market(symbol,*args):
    return asset(symbol,[100+i*.03+(i%7)*.1 for i in range(800)],start=date(2020,1,1))


def documents():
    return [dict(symbol=s,type=k,publishedAt='2020-12-20T00:00:00Z',url='https://example.org/filing/'+s+'/'+k,
                 text='Historical test source. '+('Revenue grew while costs increased. '*120)) for s in ['A','B'] for k in ['news','fundamentals']]


def response(model,schema,payload,task,**kwargs):
    lab.openai_ai.record_usage({'id':'test','model':model,'status':'completed','usage':{
        'input_tokens':1000,'output_tokens':100,'input_tokens_details':{'cached_tokens':100},'output_tokens_details':{'reasoning_tokens':30}}})
    symbols=payload['symbols'];allocation={s:100//len(symbols) for s in symbols}
    allocation['__CASH__']=100-sum(allocation.values())
    return dict(allocation=allocation,rationale='Test evidence rationale',evidenceIds=[payload['evidence'][0]['id']])


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patches=[patch('data_service.DB',Path(self.temp.name)/'market.sqlite3'),
                      patch('data_service.get_series',side_effect=market),patch('data_service.validate_series',return_value={'source':'test'}),
                      patch('openai_ai.chat',side_effect=response)]
        self.mocks=[p.start() for p in self.patches]
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def test_estimate_and_call_limit(self):
        e=lab.estimate(config());self.assertEqual(e['maxCalls'],3)
        self.assertEqual(e['evidenceTokenBudget'],6000)
        with self.assertRaises(InputError):lab.validate(config(start='2020-01-01',end='2022-12-31',cadence='weekly',repeats=3))
        with self.assertRaises(InputError):lab.validate(config(cells=[{'data':'price','length':'short'}]*2))
        with self.assertRaises(InputError):lab.validate(config(rates='invalid'))

    def test_document_publication_and_size_validation(self):
        rows=documents();parsed=lab.validate_documents(rows+rows,['A','B']);self.assertEqual(len(parsed),4)
        for change in [dict(publishedAt='2020-12-20'),dict(url='javascript:alert(1)'),dict(symbol='C'),dict(text='x'*30001)]:
            with self.assertRaises(InputError):lab.validate_documents([{**rows[0],**change}],['A','B'])

    def test_month_end_and_weekly_grid(self):
        self.assertEqual(lab.decision_dates(date(2024,1,31),date(2024,3,31),'monthly'),[date(2024,1,31),date(2024,2,29),date(2024,3,31)])
        self.assertEqual(len(lab.decision_dates(date(2024,1,1),date(2024,1,29),'weekly')),5)

    def test_budget_nested_prefix_and_no_future_data(self):
        cfg=lab.validate(config(documents=documents()))
        cfg['documents']+=lab.validate_documents([{**documents()[0],'publishedAt':'2021-01-01T00:00:01Z','text':'FUTURE_NEWS'}],['A','B'])
        snap=dict(series={s:market(s) for s in ['A','B']},fx=[])
        short=lab.evidence(snap,cfg,'2021-01-01','all',2000);long=lab.evidence(snap,cfg,'2021-01-01','all',12000)
        self.assertEqual(short['status'],'ready');self.assertLessEqual(short['tokens'],2000);self.assertLessEqual(long['tokens'],12000)
        self.assertEqual(short['payload']['evidence'],long['payload']['evidence'][:len(short['payload']['evidence'])])
        self.assertNotIn('FUTURE_NEWS',lab.dump(long))
        self.assertTrue(all(r.get('observedAt',0)<=timestamp(date(2021,1,1)) for r in long['payload']['evidence']))
        original=copy.deepcopy(snap)
        for item in snap['series'].values():
            for b in item['bars']:
                if b['ts']>timestamp(date(2021,1,1)):b['price']*=10
        self.assertEqual(long,lab.evidence(snap,cfg,'2021-01-01','all',12000))
        self.assertNotEqual(original,snap)

    def test_budget_counts_exact_provider_payload_and_schema_is_fixed(self):
        cfg=lab.validate(config(documents=documents()));snap=dict(series={s:market(s) for s in ['A','B']},fx=[])
        packed=lab.evidence(snap,cfg,cfg['start'],'all',2000)
        serialized=json.dumps(packed['payload'],ensure_ascii=False,allow_nan=False)
        self.assertEqual(packed['tokens'],len(lab.encoding().encode(serialized,disallowed_special=())))
        self.assertEqual(lab.decision_schema(['A','B'],['one']),lab.decision_schema(['A','B'],['one','two']))

    def test_data_kind_exclusion(self):
        cfg=lab.validate(config(documents=documents()));snap=dict(series={s:market(s) for s in ['A','B']},fx=[])
        for mode,kinds in [('price',{'price'}),('news',{'price','news'}),('fundamentals',{'price','fundamentals'}),('all',{'price','news','fundamentals'})]:
            result=lab.evidence(snap,cfg,cfg['start'],mode,12000)
            self.assertEqual({r['type'] for r in result['payload']['evidence']},kinds)

    def test_end_to_end_complete_stored_and_no_calls_on_read(self):
        result=lab.run(config(),owner_id='alice')
        self.assertEqual(result['status'],'completed');self.assertEqual(self.mocks[-1].call_count,3)
        self.assertEqual(len(result['baselines']),3)
        self.assertEqual(result['summary'][0]['completed'],1)
        self.assertIsNone(result['summary'][0]['stats']['return']['sd'])
        self.assertGreater(result['costUSD'],0)
        stored=recommendations.saved(result['id'],owner_id='alice');self.assertEqual(stored,result)
        self.assertEqual(self.mocks[-1].call_count,3)
        with self.assertRaises(InputError):recommendations.saved(result['id'],owner_id='bob')
        self.assertTrue(all(t['date']>t['signalAt'] for t in result['cells'][0]['result']['trades']))

    def test_missing_sources_never_call_or_fallback(self):
        result=lab.run(config(cells=[dict(data='news',length='short')]),owner_id='alice')
        self.assertEqual(self.mocks[-1].call_count,0);cell=result['cells'][0]
        self.assertEqual(cell['status'],'insufficient');self.assertNotIn('result',cell)
        self.assertEqual(result['summary'][0]['completed'],0)

    def test_all_conditions_can_execute_with_dated_real_source_contract(self):
        result=lab.run(config(documents=documents(),cells=[dict(data=mode,length='short') for mode in lab.MODES]),owner_id='alice')
        self.assertEqual(result['status'],'completed');self.assertEqual(len(result['cells']),4)
        self.assertEqual(self.mocks[-1].call_count,12)

    def test_failed_call_pauses_and_resume_does_not_retry_it(self):
        raw=config(cells=[dict(data='price',length='short'),dict(data='price',length='medium')])
        self.mocks[-1].side_effect=lab.openai_ai.AIError('provider failed')
        result=lab.run(raw,owner_id='alice');self.assertEqual(result['status'],'paused')
        self.assertEqual(self.mocks[-1].call_count,1);self.assertIsNone(result['costUSD'])
        self.mocks[-1].side_effect=response
        resumed=lab.run({'resumeId':result['id']},owner_id='alice')
        self.assertEqual(self.mocks[-1].call_count,4)
        self.assertEqual(resumed['cells'][0]['status'],'failed');self.assertEqual(resumed['cells'][1]['status'],'completed')
        self.assertIsNone(resumed['costUSD']);self.assertGreater(resumed['knownCostUSD'],0)

    def test_unknown_inflight_call_is_not_reissued(self):
        result=lab.run(config(),owner_id='alice');cell=result['cells'][0]
        cell['status']='running';cell['decisions']=[{**cell['decisions'][0],'status':'in_flight'}];cell.pop('result');result['status']='running';lab.save(result)
        count=self.mocks[-1].call_count
        out=lab.run({'resumeId':result['id']},owner_id='alice')
        self.assertEqual(self.mocks[-1].call_count,count);self.assertEqual(out['cells'][0]['status'],'interrupted')

    def test_cancel_and_resume_use_frozen_snapshot(self):
        def cancel_after_first(*args,**kwargs):
            output=response(*args,**kwargs)
            with lab._LOCK:lab._STOP.add('exp-test')
            return output
        self.mocks[-1].side_effect=cancel_after_first
        first=lab.run(config(_runId='exp-test'),owner_id='alice')
        self.assertEqual(first['status'],'paused');self.assertEqual(len(first['cells'][0]['decisions']),1)
        self.mocks[-1].side_effect=response;self.mocks[1].side_effect=AssertionError('must use frozen prices')
        resumed=lab.run({'resumeId':'exp-test'},owner_id='alice')
        self.assertEqual(resumed['status'],'completed');self.assertEqual(self.mocks[-1].call_count,3)
        self.assertEqual(first['dataHash'],resumed['dataHash'])

    def test_resume_owner_version_and_cancel_protection(self):
        result=lab.run(config(),owner_id='alice')
        with self.assertRaises(InputError):lab.run({'resumeId':result['id']},owner_id='bob')
        with self.assertRaises(InputError):lab.cancel(result['id'],'bob')
        with self.assertRaises(InputError):lab.cancel(None,'alice')
        with patch.object(lab,'PROMPT_VERSION','changed'):
            with self.assertRaises(InputError):lab.run({'resumeId':result['id']},owner_id='alice')
        with self.assertRaises(InputError):lab.run(config())

    def test_repeats_aggregated_without_mixing_failure(self):
        out=lab.run(config(repeats=2),owner_id='alice');g=out['summary'][0]
        self.assertEqual(g['completed'],2);self.assertEqual(g['stats']['return']['sd'],0)
        self.assertEqual(g['stats']['return']['n'],2)

    def test_invalid_ai_allocation_or_citation_is_rejected(self):
        cfg=lab.validate(config());snap=dict(series={s:market(s) for s in ['A','B']},fx=[])
        packed=lab.evidence(snap,cfg,cfg['start'],'price',2000)
        for answer in [dict(allocation={'A':100,'B':100,'__CASH__':0},rationale='bad',evidenceIds=['price:A']),
                       dict(allocation={'A':50,'B':50,'__CASH__':0},rationale='bad',evidenceIds=['unknown'])]:
            self.mocks[-1].side_effect=None;self.mocks[-1].return_value=answer
            with self.assertRaises(lab.openai_ai.AIError):lab.decide(packed,cfg['symbols'])

    def test_provider_tokens_cost_and_reasoning_not_double_counted(self):
        lab.openai_ai.begin_run();response('m',None,{'symbols':['A'],'evidence':[{'id':'x'}]},'')
        usage=lab.openai_ai.usage()
        self.assertAlmostEqual(lab.cost(usage,{'input':1,'cached':.5,'output':2}),.00115)
        self.assertIsNone(lab.cost(usage,{'input':None,'cached':None,'output':None}))

    def test_external_decisions_cash_and_future_execution(self):
        s={'A':market('A')};start=date(2021,1,1);end=date(2021,3,31)
        candidate=dict(family='decisions',weights={'A':1},decisions=[dict(date=str(start),weights={'A':0}),dict(date='2021-02-01',weights={'A':1})])
        out=engine.simulate(candidate,s,[],start,end,100000)
        self.assertEqual(out['points'][20]['cash'],100000)
        self.assertTrue(all(t['timestamp']>timestamp(date(2021,2,1)) for t in out['trades']))
        for value in (-.1,1.1,float('nan')):
            candidate['decisions'][0]['weights']['A']=value
            with self.assertRaises(InputError):engine.simulate(candidate,s,[],start,end,100000)

    def test_post_estimate_uses_existing_auth_csrf_contract(self):
        h=object.__new__(server.Handler);h.path='/api/experiment/estimate'
        raw=json.dumps(config()).encode();h.rfile=io.BytesIO(raw)
        h.headers={'Content-Length':str(len(raw)),'X-Folio-Token':server.TOKEN,'Host':'localhost:8765','Origin':'http://localhost:8765'}
        out=[];h.json=lambda code,body:out.append((code,body))
        with patch('accounts.require_user',return_value={'id':'alice'}) as auth:h.do_POST()
        self.assertEqual(out[0][0],200);auth.assert_called_once_with(h.headers,write=True)

    def test_page_resources_and_single_shared_theme(self):
        parser=Markup();parser.feed((server.STATIC/'experiment.html').read_text())
        self.assertEqual(len(parser.ids),len(set(parser.ids)))
        for resource in parser.resources:self.assertTrue((server.STATIC/resource.lstrip('/')).is_file(),resource)
        self.assertIn('/theme.css',parser.resources);self.assertIn('/investment.css',parser.resources)
        h=object.__new__(server.Handler);h.path='/experiment-lab';out=[]
        h.send_bytes=lambda code,body,mime:out.append((code,body));h.do_GET();self.assertEqual(out[0][0],200)

if __name__=='__main__':unittest.main()
