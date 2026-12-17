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

    def test_default_experiment_runs_only_mini(self):
        result = lab.run(config(),owner_id='alice')
        self.assertEqual(result['models'], ['gpt-5.4-mini'])
        self.assertEqual([c.args[0] for c in self.mocks[-1].call_args_list], ['gpt-5.4-mini']*3)
        self.assertEqual(lab.daily_usage('alice')['groups']['efficient']['calls'],3)

    def test_auto_collection_shared_by_models_and_resume(self):
        rows=documents()+[dict(documents()[0],text='FUTURE',publishedAt='2021-02-10T00:00:00Z')]
        collected=dict(documents=rows,coverage=[],warnings=[],requestedFrom='2020-07-05',requestedTo='2021-03-31')
        cells=[dict(data='all',length='medium',model=m) for m in ['gpt-5.4','gpt-5.4-mini']]
        def stop(*args,**kwargs):
            with lab._LOCK:lab._STOP.add('exp-auto')
            return response(*args,**kwargs)
        self.mocks[-1].side_effect=stop
        with patch('evidence_collection.run',return_value=collected) as fetch:
            first=lab.run(config(autoCollect=True,_runId='exp-auto',cells=cells),owner_id='alice')
            self.assertEqual(first['status'],'paused')
            self.mocks[-1].side_effect=response
            out=lab.run(dict(autoCollect=True,resumeId=first['id']),owner_id='alice')
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(fetch.call_args.args[0]['types'],['news','fundamentals'])
        self.assertEqual(out['status'],'completed')
        self.assertEqual(out['collection']['hash'],first['collection']['hash'])
        calls=self.mocks[-1].call_args_list
        self.assertEqual(calls[0].args[2],calls[3].args[2])
        self.assertNotIn('FUTURE',str(calls[0].args[2]))
        self.assertIn('FUTURE',str(calls[2].args[2]))

    def test_automatic_price_only_and_missing_news(self):
        with patch('evidence_collection.run',return_value=dict(documents=[],coverage=[],warnings=[],requestedFrom='',requestedTo='')) as fetch:
            lab.run(config(autoCollect=True),owner_id='alice')
            fetch.assert_not_called()
            out=lab.run(config(autoCollect=True,cells=[dict(data=d,length='short') for d in ['price','news']]),owner_id='alice')
        self.assertEqual(fetch.call_args.args[0]['types'],['news'])
        self.assertEqual([c['status'] for c in out['cells']],['completed','insufficient'])
        self.assertEqual(self.mocks[-1].call_count,6)

    def test_start_endpoint_enforces_automatic_sources(self):
        h=object.__new__(server.Handler);h.path='/api/experiment/start'
        raw=json.dumps(config(documents=documents(),autoCollect=False)).encode();h.rfile=io.BytesIO(raw)
        h.headers={'Content-Length':str(len(raw)),'X-Folio-Token':server.TOKEN,'Host':'localhost:8765','Origin':'http://localhost:8765'}
        out=[];h.json=lambda code,body:out.append((code,body))
        with patch('accounts.require_user',return_value={'id':'alice'}) as auth,patch('server.start_research',return_value={'job':'j'}) as job:
            h.do_POST()
        auth.assert_called_once_with(h.headers,write=True)
        self.assertEqual(out[0][0],202)
        self.assertEqual(job.call_args.args[0]['documents'],[])
        self.assertIs(job.call_args.args[0]['autoCollect'],True)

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

    def test_round_robin_by_kind_and_exhaustion(self):
        cfg = lab.validate(config(documents=documents()))
        snap = dict(series={s: market(s) for s in cfg['symbols']}, fx=[])
        def sequence(kind):
            rows = lab.evidence(snap, cfg, cfg['start'], 'all', 12000)['payload']['evidence']
            return [r['symbol'] for r in rows if r['type'] == kind][2:]
        for kind in ['price', 'news', 'fundamentals']:
            self.assertEqual(sequence(kind)[:4], ['A','B','A','B'])
        for doc in cfg['documents']:
            if doc['symbol'] == 'A':
                doc['text'] = doc['text'][:600]
        self.assertEqual(sequence('news')[:4], ['A','B','B','B'])
        cfg['evidenceOrder'] = 'legacy'
        self.assertEqual(sequence('price')[:4], ['A'] * 4)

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

    def test_budget_counts_exact_provider_payload_and_schema_limits_citations(self):
        cfg=lab.validate(config(documents=documents()));snap=dict(series={s:market(s) for s in ['A','B']},fx=[])
        packed=lab.evidence(snap,cfg,cfg['start'],'all',2000)
        serialized=json.dumps(packed['payload'],ensure_ascii=False,allow_nan=False)
        self.assertEqual(packed['tokens'],len(lab.encoding().encode(serialized,disallowed_special=())))
        schema=lab.decision_schema(['A','B'],['one','two','one'])
        self.assertEqual(schema['properties']['evidenceIds']['items']['enum'],['one','two'])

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

    def test_explicit_retry_preserves_decisions_and_failed_usage(self):
        cells=[dict(data='price',length=n) for n in ('short','medium')]
        def fail_second_month(*args,**kwargs):
            answer=response(*args,**kwargs)
            if self.mocks[-1].call_count==5:
                answer['allocation']['__CASH__']=2
            return answer
        self.mocks[-1].side_effect=fail_second_month
        original=lab.run(config(cells=cells),owner_id='alice')
        cell=original['cells'][1]
        self.assertIn('102%',cell['message'])
        retry=dict(resumeId=original['id'],retryFailed=dict(cellId=cell['id'],date='2021-02-01',attempt=0))
        with self.assertRaises(InputError):lab.run(retry,owner_id='bob')
        bad=copy.deepcopy(retry)
        bad['retryFailed']['date']='2021-01-01'
        with self.assertRaises(InputError):lab.run(bad,owner_id='alice')
        with patch.object(lab,'evidence',return_value={'status':'ready','hash':'changed'}):
            with self.assertRaises(InputError):lab.run(retry,owner_id='alice')
        self.assertEqual(self.mocks[-1].call_count,5)
        result=lab.run(retry,owner_id='alice')
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['cells'][0],original['cells'][0])
        updated=result['cells'][1]
        self.assertEqual(updated['decisions'][0],cell['decisions'][0])
        self.assertEqual(updated['failedAttempts'],[cell['decisions'][1]])
        self.assertEqual(result['callAttempts'],7)
        self.assertEqual(result['usage']['inputTokens'],7000)
        self.assertAlmostEqual(updated['costUSD'],.0046)
        with self.assertRaises(InputError):lab.run(retry,owner_id='alice')
        self.assertEqual(self.mocks[-1].call_count,7)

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
        changed=lab.snapshot_load('exp-test','alice')
        next(iter(changed['series'].values()))['bars'][0]['price']+=1
        with patch.object(lab,'snapshot_load',return_value=changed), self.assertRaisesRegex(InputError,'변경'):
            lab.run({'resumeId':'exp-test'},owner_id='alice')
        self.assertEqual(self.mocks[-1].call_count,1)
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

    def test_multi_model_comparison_identical_input_behavior_and_disagreement(self):
        # Different models return distinct allocations on the exact same evidence
        call_idx = {'n': 0}
        def model_response(model, schema, payload, task, **kwargs):
            lab.openai_ai.record_usage({'id': 't', 'model': model, 'status': 'completed', 'usage': {
                'input_tokens': 800, 'output_tokens': 120, 'input_tokens_details': {'cached_tokens': 0},
                'output_tokens_details': {'reasoning_tokens': 20}}})
            day = payload['asOf'][:10]
            call_idx['n'] += 1
            if model == 'gpt-5.4':
                alloc = {'A': 60, 'B': 30, '__CASH__': 10} if day != '2021-02-01' else {'A': 20, 'B': 20, '__CASH__': 60}
            elif model == 'gpt-5.4-mini':
                alloc = {'A': 40, 'B': 40, '__CASH__': 20} if day != '2021-02-01' else {'A': 50, 'B': 40, '__CASH__': 10}
            else:
                alloc = {'A': 50, 'B': 50, '__CASH__': 0}
            return dict(allocation=alloc, rationale=f'{model} 판단 근거 ({day})', evidenceIds=[payload['evidence'][0]['id']])

        cells = [dict(model=m, data='price', length='medium') for m in ('gpt-5.4', 'gpt-5.4-mini', 'gpt-5.4-nano')]
        with patch('openai_ai.chat', side_effect=model_response):
            res = lab.run(config(compareMode='model', cells=cells), owner_id='alice')
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(len(res['cells']), 3)
        self.assertEqual(len(res['modelComparison']), 1)
        comp = res['modelComparison'][0]
        self.assertTrue(comp['summary']['allIdenticalInput'])
        self.assertGreaterEqual(comp['summary']['disagreementDates'], 1)
        self.assertGreater(comp['summary']['avgMaxWeightGap'], 0)
        for c in res['cells']:
            self.assertIn('behavior', c)
            self.assertGreaterEqual(c['behavior']['avgCashWeight'], 0)
            self.assertGreaterEqual(c['behavior']['turnover'], 0)
        # Check group daily usage recorded in SQLite (primary vs efficient combined)
        usage = lab.daily_usage('alice')
        self.assertEqual(usage['groups']['primary']['calls'], 3)
        self.assertEqual(usage['groups']['efficient']['calls'], 6)

    def test_daily_budget_guard_pauses_before_exceeding_and_resumes_next_day(self):
        # Tight budget: safe_limit=7650 allows 1st call (~6800 max), blocks 2nd call (1100 used + ~6800 > 7650)
        cells = [dict(model='gpt-5.4', data='price', length='short')]
        req = config(compareMode='model', cells=cells, dailyBudgets={'primary': 8500, 'efficient': 2500000}, safetyMargin=10)
        with patch.object(lab, 'utc_day', return_value='2026-12-11'):
            paused = lab.run(req, owner_id='alice')
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pauseReason'], 'daily_budget')
        self.assertEqual(len(paused['cells'][0]['decisions']), 1)

        # Day 2 (UTC date changes = KST 09:00 reset): completes 2nd call then pauses before 3rd
        with patch.object(lab, 'utc_day', return_value='2026-12-12'):
            day2 = lab.run({'resumeId': paused['id']}, owner_id='alice')
        self.assertEqual(day2['status'], 'paused')
        self.assertEqual(len(day2['cells'][0]['decisions']), 2)
        # Day 3: completes final 3rd call without re-calling prior completed decisions
        with patch.object(lab, 'utc_day', return_value='2026-12-13'):
            resumed = lab.run({'resumeId': paused['id']}, owner_id='alice')
        self.assertEqual(resumed['status'], 'completed')
        self.assertNotIn('pauseMessage',resumed)
        self.assertEqual(len(resumed['cells'][0]['decisions']), 3)

    def test_estimate_groups_primary_and_efficient_separately(self):
        cells = [dict(model=m, data='price', length='medium') for m in ('gpt-5.4', 'gpt-5.4-mini', 'gpt-5.4-nano')]
        est = lab.estimate(config(compareMode='model', cells=cells, repeats=2), owner_id='alice')
        self.assertEqual(est['groups']['primary']['calls'], 6)
        self.assertEqual(est['groups']['efficient']['calls'], 12)
        self.assertEqual(est['maxCalls'], 18)

    def test_check_models_uses_metadata_only(self):
        def fake_call(path, payload=None, timeout=15):
            if path == '/models/gpt-5.4-nano':
                raise lab.openai_ai.AIError('not accessible')
            return {'id': path.rsplit('/', 1)[-1]}
        with patch.object(lab.openai_ai, 'api_key', return_value='k'), patch.object(lab.openai_ai, 'call', side_effect=fake_call):
            out = lab.openai_ai.check_models(['gpt-5.4', 'gpt-5.4-mini', 'gpt-5.4-nano'])
        self.assertFalse(out['allAccessible'])
        self.assertEqual([m['accessible'] for m in out['models']], [True, True, False])
        with self.assertRaises(lab.openai_ai.AIError):
            lab.openai_ai.check_models(['unknown-model'])

    def test_page_resources_and_single_shared_theme(self):
        parser=Markup();parser.feed((server.STATIC/'experiment.html').read_text())
        self.assertEqual(len(parser.ids),len(set(parser.ids)))
        for resource in parser.resources:self.assertTrue((server.STATIC/resource.lstrip('/')).is_file(),resource)
        self.assertIn('/theme.css',parser.resources);self.assertIn('/investment.css',parser.resources)
        h=object.__new__(server.Handler);h.path='/experiment-lab';out=[]
        h.send_bytes=lambda code,body,mime:out.append((code,body));h.do_GET();self.assertEqual(out[0][0],200)

if __name__=='__main__':unittest.main()
