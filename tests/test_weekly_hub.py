import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import weekly_hub as w
from test_research import asset


def rule(s):
    return dict(symbol=s,initialPct=10,buy='lastDrop',threshold=5,unit='initial',amount=10,
                maxBuys=2,sell='avgGain',sellThreshold=20,sellPct=100,stopLoss=0,reentry=False,everyWeeks=1)


class Weekly(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(w.data,'DB',Path(temp.name)/'test.sqlite'))
        symbols=list('ABCDE')
        self.cfg=dict(kind='weekly',symbols=symbols,start='2021-01-01',end='2021-12-29',capital=100000,
                      budget=1,rules=list(map(rule,symbols)),choices=['hold','sma','rsi','agent'],text='secret')
        self.market={s:asset(s,[100+i%17 for i in range(500)],start=date(2020,10,1)) for s in symbols}
        self.enterContext(patch.object(w.hub,'_load_market_data',return_value=(self.market,[],[])))
        self.enterContext(patch.object(w.lab,'token_count',return_value=1200))
        self.calls=[]
        self.chat=self.enterContext(patch.object(w.ai,'chat',side_effect=self.answer))

    def answer(self,model,schema,payload,task,**kw):
        self.calls.append((model,payload,kw['output_limit']))
        w.ai.record_usage(dict(usage=dict(input_tokens=1000,output_tokens=300)))
        if task==w.REPORT_TASK:
            return dict(summary='결과',differences='차이',costs='비용',improvements='개선',dates=[payload['peakDate']],metrics=['mdd'])
        if task==w.PARSE_TASK:
            return dict(summary='분할',questions=[],unsupported=[],rules=self.cfg['rules'])
        if len(self.calls)==1:
            return dict(action='TARGET',targets=[dict(symbol=s,pct=100 if s=='A' else 0) for s in [*self.cfg['symbols'],'cash']],reason='매수',refs=['A'])
        return dict(action='HOLD',targets=[],reason='관망',refs=['B'])

    def test_weekly(self):
        result=w.run(self.cfg,owner_id='a')
        self.assertEqual(result['status'],'completed',result.get('notice'))
        self.assertEqual(len(self.calls),53)
        self.assertEqual(self.calls[0][::2],('gpt-5.4-mini',4096))
        self.assertEqual(self.calls[-1][::2],('gpt-5.4',4096))
        self.assertNotIn('secret',str(self.calls))
        self.assertTrue(self.calls[1][1]['lastFill'])
        self.assertEqual(len(result['results'][-1]['trades']),1)
        w.run(dict(self.cfg,text='new'),owner_id='a')
        self.assertEqual(len(self.calls),54)
        with self.assertRaises(w.InputError):
            w.recommendations.saved(result['id'],'b')
        self.assertEqual(w.run(dict(self.cfg,budget=0),owner_id='b')['status'],'paused')
        self.assertEqual(len(self.calls),54)

    def test_preview(self):
        out=w.run(dict(self.cfg,preview=True),owner_id='a')
        self.assertEqual(len(out['results']),4)
        self.chat.assert_not_called()
        self.assertEqual(w.indicators([dict(ts=i,price=5) for i in range(66)],65)['rsi'],50)

    def test_invalid_common_prices_skip_report(self):
        self.cfg.update(end='2021-04-01')
        bars=self.market['A']['bars']
        bars[:] = [b for b in bars if not '2021-02-01' <= b['date'] <= '2021-02-12']
        result=w.run(self.cfg,owner_id='a')
        self.assertEqual(result['status'],'completed',result.get('notice'))
        self.assertIn('reportBlockedReason',result)
        self.assertNotIn('report',result)
        self.assertFalse(any('accounts' in payload for _,payload,_ in self.calls))

    def test_resume(self):
        self.cfg.update(end='2021-04-01')
        def fail(*args,**kw):
            if args[3]==w.REPORT_TASK:
                raise w.ai.AIError('timeout')
            return self.answer(*args,**kw)
        self.chat.side_effect=fail
        result=w.run(self.cfg,owner_id='a')
        self.assertEqual(result['next'],'report')
        self.assertTrue(result['usage'][-1]['pending'])
        count=self.chat.call_count
        self.chat.side_effect=self.answer
        series,fx=w.lab.snapshot_load(result['id'],'a')
        next(iter(series.values()))['bars'][0]['price']+=1
        with patch.object(w.lab,'snapshot_load',return_value=(series,fx)), self.assertRaisesRegex(w.InputError,'변경'):
            w.run(dict(resumeId=result['id'],budget=1,retry=True),owner_id='a')
        self.assertEqual(count,self.chat.call_count)
        out=w.run(dict(resumeId=result['id'],budget=1,retry=True),owner_id='a')
        self.assertEqual(out['status'],'completed')
        self.assertEqual(self.chat.call_count,count+1)

    def test_parse(self):
        w.interpret(self.cfg,'a')
        self.assertTrue(w.interpret(self.cfg,'a')['cached'])
        self.assertEqual(self.chat.call_count,1)
        self.assertEqual(self.calls[0][::2],('gpt-5.4',1024))

    def test_conditions(self):
        p=dict(weights={'A':50},cash=1000,value=100000)
        trades=[dict(symbol='A',side='매수',units=5,price=100)]
        cfg=dict(rules=[rule('A')],capital=100000)
        self.assertEqual(w.personal(cfg,1,p,trades,{'A':dict(price=95)})[0]['A'],.51)
        self.assertEqual(w.personal(cfg,1,p,trades,{'A':dict(price=120)})[0]['A'],0)
        trades.append(dict(symbol='A',side='매도',units=5,price=120))
        self.assertIsNone(w.personal(cfg,2,p,trades,{'A':dict(price=80)})[0])
        with self.assertRaises(w.InputError):
            w.decision(dict(action='TARGET',targets=[],refs=['A'],reason='x'),['A'],['A'])

    def test_stop_then_resume(self):
        self.cfg.update(end='2021-04-01',_runId='weekly-test')
        def stop_first(*args,**kw):
            answer=self.answer(*args,**kw)
            w.stop(dict(id='weekly-test'),'a')
            return answer
        self.chat.side_effect=stop_first
        paused=w.run(self.cfg,owner_id='a')
        self.assertEqual(paused['status'],'paused')
        self.assertEqual(len(paused['decisions']),1)
        self.chat.side_effect=self.answer
        result=w.run(dict(resumeId=paused['id'],budget=1,retry=True),owner_id='a')
        self.assertEqual(result['status'],'completed')
        self.assertEqual(self.chat.call_count,len(result['decisions'])+1)
        self.assertEqual(w.estimate(self.cfg,'a')['reuse'],len(result['decisions']))
        self.assertEqual(w.estimate(self.cfg,'b')['reuse'],0)

    def test_future_and_strategy_independence(self):
        self.cfg.update(end='2021-04-01',fresh=True)
        w.run(self.cfg,owner_id='a')
        first=self.calls[0]
        self.calls.clear()
        self.market['A']['bars'][100]['price']*=2
        self.cfg['rules'][0]['initialPct']=40
        w.run(self.cfg,owner_id='a')
        self.assertEqual(first,self.calls[0])

    def test_stop_loss_and_rebalancing(self):
        trades=[dict(symbol='A',side='매수',units=5,price=100)]
        cfg=dict(rules=[dict(rule('A'),stopLoss=5)],capital=100000)
        p=dict(weights={'A':100},cash=0,value=100000)
        self.assertEqual(w.personal(cfg,1,p,trades,{'A':dict(price=90)})[0]['A'],0)
        cfg['rules']=[dict(rule(s),unit='target',amount=50,buy='always') for s in 'AB']
        p['weights']['B']=0
        self.assertEqual(w.personal(cfg,1,p,trades,{'A':dict(price=100),'B':dict(price=50)})[0],dict(A=.5,B=.5))

    def test_daily_reservation(self):
        w.lab.record_daily_usage('other','gpt-5.4-mini',dict(inputTokens=2499999,calls=1))
        result=w.run(dict(self.cfg,end='2021-04-01'),owner_id='a')
        self.assertEqual(result['status'],'paused')
        self.assertIn('일일',result['notice'])
        self.chat.assert_not_called()

    def test_invalid_report_references(self):
        self.chat.return_value=dict(summary='x',differences='x',costs='x',improvements='x',dates=['2099-01-01'],metrics=['mdd'])
        self.chat.side_effect=None
        result=w.run(dict(self.cfg,choices=['hold']),owner_id='a')
        self.assertEqual(result['status'],'paused')
        self.assertEqual(len(result['results']),2)
        self.assertNotIn('report',result)

    def test_constrained_plan(self):
        symbols=['005930.KS','AAPL']
        fields=w.trade_schema(symbols)['properties']
        self.assertEqual(fields['refs']['items']['enum'],['cashPct','fx',*symbols])
        self.assertEqual(fields['refs']['maxItems'],3)
        variants=fields['plan']['anyOf']
        self.assertEqual(variants[0]['required'],['action'])
        self.assertEqual(variants[1]['properties']['weights']['required'],[*symbols,'cash'])
        def trade(plan):
            return w.decision(w.unpack_trade(dict(plan=plan,refs=['AAPL'],reason='보유')),symbols,symbols)
        self.assertIsNone(trade(dict(action='HOLD')))
        plan=dict(action='TARGET',weights={'005930.KS':20,'AAPL':75,'cash':5})
        self.assertEqual(trade(plan),{'005930.KS':.2,'AAPL':.75})
        plan['weights']['cash']=10
        with self.assertRaisesRegex(w.InputError,'105%'):
            trade(plan)
        with self.assertRaisesRegex(w.InputError,'충돌'):
            trade(dict(plan,action='HOLD'))

    def test_legacy_resume_from_second_week(self):
        self.cfg.update(end='2021-04-01')
        def invalid_ref(*args,**kw):
            answer=self.answer(*args,**kw)
            if len(self.calls)==2:
                answer['refs']=['A.rsi']
            return answer
        self.chat.side_effect=invalid_ref
        with patch.dict(w.MODELS,trade=w.OLD_TRADE_MODEL),patch.object(w,'trade_schema',w.legacy_trade_schema),patch.object(w,'TRADE_TASK',w.LEGACY_TRADE_TASK):
            paused=w.run(self.cfg,owner_id='a')
        self.assertEqual(paused['next'],'2021-01-08')
        self.assertIn('근거',paused['notice'])
        def upgraded(*args,**kw):
            if args[3]==w.REPORT_TASK:
                return self.answer(*args,**kw)
            return dict(plan=dict(action='HOLD'),reason='관망',refs=['A'])
        self.chat.side_effect=upgraded
        result=w.run(dict(resumeId=paused['id'],budget=1,retry=True),owner_id='a')
        self.assertEqual(self.chat.call_args_list[2].args[2]['utc'],'2021-01-08')
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['decisions']['2021-01-01'],paused['decisions']['2021-01-01'])
        self.assertEqual(len(result['results']),5)
        self.assertEqual(w.estimate(self.cfg,'a')['reuse'],0)

    def test_resume_capped_structured_trade(self):
        self.cfg.update(end='2021-04-01')
        def capped(*args,**kw):
            if args[2].get('utc')=='2021-01-08':
                w.ai.record_usage(dict(usage=dict(input_tokens=599,output_tokens=512)))
                raise w.ai.AIError('incomplete')
            return self.answer(*args,**kw)
        self.chat.side_effect=capped
        with patch.dict(w.MODELS,trade=w.OLD_TRADE_MODEL):
            paused=w.run(self.cfg,owner_id='a')
        self.assertEqual(paused['next'],'2021-01-08')
        self.assertEqual(len(paused['decisions']),1)
        self.chat.side_effect=self.answer
        result=w.run(dict(resumeId=paused['id'],budget=1,retry=True),owner_id='a')
        self.assertEqual(self.chat.call_args_list[2].args[2]['utc'],'2021-01-08')
        self.assertEqual(self.chat.call_args_list[2].kwargs['output_limit'],4096)
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['decisions']['2021-01-01'],paused['decisions']['2021-01-01'])
        self.assertEqual(result['results'][-1]['id'],'agent')
        self.assertEqual(w.estimate(self.cfg,'a')['reuse'],0)


    def test_single_model_required_before_new_comparison(self):
        for model in w.ai.EXPERIMENT_MODELS:
            w.validate(dict(self.cfg,tradeModels=[model]))
        multiple=dict(self.cfg,tradeModels=['gpt-5.4','gpt-5.4-mini'],saved=True)
        for run in (w.run,w.estimate):
            with self.assertRaisesRegex(w.InputError,'한 모델'):
                run(multiple,owner_id='a') if run is w.run else run(multiple,'a')
        self.chat.assert_not_called()

    def test_legacy_models_separate_accounts_resume_and_cache(self):
        models=['gpt-5.4-mini','gpt-5.4','gpt-5.4-nano']
        self.cfg.update(end='2021-04-01',tradeModels=models)
        seen=[]
        def answer(model,schema,payload,task,**kw):
            if 'utc' not in payload:
                return self.answer(model,schema,payload,w.REPORT_TASK,**kw)
            seen.append((model,payload['utc']))
            if model==models[1] and payload['utc']=='2021-01-08' and seen.count(seen[-1])==1:
                raise w.ai.AIError('timeout')
            w.ai.record_usage(dict(usage=dict(input_tokens=600,output_tokens=300)))
            weights={s:0 for s in [*self.cfg['symbols'],'cash']}
            weights[self.cfg['symbols'][models.index(model)]]=100
            return dict(plan=dict(action='TARGET',weights=weights),reason=model,refs=['A'])
        self.chat.side_effect=answer
        # Create an old checkpoint under the former multi-model policy.
        original=w.trade_models
        with patch.object(w,'trade_models',side_effect=lambda raw,**kw:original(raw,saved=True)):
            paused=w.run(self.cfg,owner_id='a')
        self.assertEqual(paused['activeModel'],models[1])
        self.assertEqual(len(paused['otherDecisions'][models[1]]),1)
        result=w.run(dict(resumeId=paused['id'],budget=1,retry=True),owner_id='a')
        self.assertEqual(result['status'],'completed',result.get('notice'))
        agents=[r for r in result['results'] if r.get('model')]
        self.assertEqual([r['model'] for r in agents],models)
        self.assertEqual([r['trades'][0]['symbol'] for r in agents],['A','B','C'])
        targets=result['comparison']['modelTargets']['2021-01-01']
        self.assertEqual([targets[m][s] for m,s in zip(models,'ABC')],[100]*3)
        self.assertEqual(seen.count((models[1],'2021-01-01')),1)
        seen.clear()
        cached=w.run(dict(self.cfg,tradeModels=models[:1]),owner_id='a')
        self.assertEqual(seen,[])
        self.assertEqual(cached['results'][-1]['trades'][0]['symbol'],'A')
        for invalid in [[],['other'],models[:1]*2]:
            with self.assertRaises(w.InputError):w.validate(dict(self.cfg,tradeModels=invalid))


class TradeResponse(unittest.TestCase):
    def test_output_limit_includes_reasoning(self):
        import json
        model,limit=w.MODELS['trade']
        answer=dict(plan=dict(action='HOLD'),reason='관망',refs=['fx'])
        def response(url,body):
            if body['max_output_tokens']<700:
                return dict(status='incomplete',incomplete_details=dict(reason='max_output_tokens'))
            return dict(status='completed',usage=dict(output_tokens=700,output_tokens_details=dict(reasoning_tokens=600)),
                        output=[dict(type='message',content=[dict(type='output_text',text=json.dumps(answer))])])
        with patch.object(w.ai,'api_key',return_value='test'),patch.object(w.ai,'call',side_effect=response):
            w.ai.begin_run()
            def request(cap):
                return w.ai.chat(model,w.trade_schema(['A']),{},w.TRADE_TASK,research_report=True,
                                 allow_experiment=True,output_limit=cap)
            with self.assertRaisesRegex(w.ai.AIError,'응답 길이'):
                request(512)
            self.assertEqual(request(limit),answer)
            self.assertEqual(w.ai.usage()['reasoningTokens'],600)
