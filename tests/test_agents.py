import copy
import json
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import backtest_review as review
import four_strategies as four
import investment_agents as agents
import openai_ai
import recommendations
from engine import InputError, timestamp, backtest
from test_four import fixture
from test_mvp import request as legacy_request, series as legacy_series


def answer(model, schema, payload, task, **kwargs):
    refs = schema['properties']['findings']['items']['properties']['evidenceIds']['items']['enum']
    out = dict(summary='제공 자료를 바탕으로 검토한 설명입니다.', findings=[dict(
        assessment='caution', text='평가 기간에 따라 결과가 달라질 수 있습니다.', evidenceIds=[refs[0]])])
    for kind in ('single', 'diverse'):
        if kind in schema['properties']:
            choices = schema['properties'][kind]['enum']
            out[kind] = choices[-1] if '위험 검토' in task else choices[0]
    if 'strategies' in schema['properties']:
        out['strategies'] = [dict(variant=v, benefit='투자방식의 장점입니다.', risk='투자방식의 주의점입니다.',
                                  suitableWhen='조건을 비교해서 판단하세요.', evidenceIds=[refs[0]]) for v in agents.VARIANTS]
    return out


class MeetingTests(unittest.TestCase):
    def setUp(self):
        self.candidates = [dict(id='a', kind='single', weights={'AAPL': 1}, metrics={}, score=1),
                           dict(id='b', kind='single', weights={'BND': 1}, metrics={}, score=0),
                           dict(id='c', kind='diverse', weights={'AAPL': .5, 'BND': .5}, metrics={}, score=1)]
        self.market = dict(id='MARKET', period={'start': '2023-01-01', 'end': '2023-12-31'}, correlations=[])
        self.source = dict(symbol='AAPL', title='공시 발췌', publishedAt='2023-12-01',
                           url='https://example.org/filing', excerpt='검증용 원문 발췌')

    def run_meeting(self, sources=None):
        return agents.meeting(self.candidates, {'risk': 3}, self.market, sources or [],
                              {'single': 'a', 'diverse': 'c'}, lambda *a: None)

    def test_five_roles_use_previous_reports_and_risk_revises_selection(self):
        sources = agents.validate_evidence({'researchEvidence': [self.source]}, ['AAPL'], date(2024, 1, 1))
        with patch('openai_ai.chat', side_effect=answer) as call:
            selected, result = self.run_meeting(sources)
        self.assertEqual(call.call_count, 5)
        self.assertEqual(result['proposal']['single'], 'a')
        self.assertEqual(selected['single'], 'b')
        self.assertEqual(call.call_args_list[3].args[2]['previousReports'][-1]['single'], 'a')
        self.assertEqual(call.call_args_list[4].args[2]['frozenSelection'], selected)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(len(result['agents'][-1]['strategies']), 4)
        self.assertEqual(result['agents'][0]['findings'][0]['evidenceIds'], ['S1'])

    def test_missing_variant_explanation_is_rejected(self):
        def incomplete(model, schema, payload, task, **kwargs):
            out=answer(model, schema, payload, task, **kwargs)
            if 'strategies' in out:out['strategies'][-1]['variant']=out['strategies'][0]['variant']
            return out
        with patch('openai_ai.chat',side_effect=incomplete):
            _,result=self.run_meeting()
        self.assertEqual(result['status'],'failed')

    def test_missing_news_is_not_fabricated_or_billed(self):
        with patch('openai_ai.chat', side_effect=answer) as call:
            _, result = self.run_meeting()
        self.assertEqual(call.call_count, 4)
        self.assertEqual(result['agents'][0]['status'], 'unavailable')

    def test_failed_stage_stops_calls_and_discards_proposal(self):
        def invalid(model, schema, payload, task, **kwargs):
            out = answer(model, schema, payload, task, **kwargs)
            if '위험 검토' in task:
                out['single'] = 'invented'
            return out
        with patch('openai_ai.chat', side_effect=invalid) as call:
            selected, result = self.run_meeting()
        self.assertEqual(call.call_count, 3)
        self.assertEqual(selected['single'], 'a')
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['agents'][-1]['status'], 'skipped')

    def test_missing_reference_unknown_reference_and_extra_fields_rejected(self):
        for changed in ('unknown', 'empty', 'extra'):
            def invalid(model, schema, payload, task, **kwargs):
                out = answer(model, schema, payload, task, **kwargs)
                if changed == 'unknown': out['findings'][0]['evidenceIds'] = ['FAKE']
                if changed == 'empty': out['findings'][0]['evidenceIds'] = []
                if changed == 'extra': out['invented'] = 42
                return out
            with patch('openai_ai.chat', side_effect=invalid) as call:
                _, result = self.run_meeting()
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(call.call_count, 1)

    def test_future_source_or_wrong_symbol_or_unsafe_url_rejected(self):
        for update in ({'publishedAt': '2024-01-01'}, {'symbol': 'MSFT'},
                       {'url': 'javascript:alert(1)'}, {'url': 'https://user:secret@example.org'}, {'excerpt': ''}):
            with self.assertRaises(InputError):
                agents.validate_evidence({'researchEvidence': [{**self.source, **update}]}, ['AAPL'], date(2024, 1, 1))

    def test_api_failure_is_explicit_and_no_retry(self):
        with patch('openai_ai.chat', side_effect=openai_ai.AIError('시간 초과')) as call:
            _, result = self.run_meeting()
        self.assertEqual(call.call_count, 1)
        self.assertIn('시간 초과', result['message'])
        self.assertEqual(result['status'], 'failed')

    def test_correlation_flat_or_short_data_is_unavailable(self):
        a = fixture(date(2023, 1, 1), date(2023, 2, 1))
        out = agents.market_evidence({'A': a, 'B': a}, date(2023, 1, 1), date(2023, 2, 1))
        self.assertIsNone(out['correlations'][0]['correlation'])


class ReviewTests(unittest.TestCase):
    def result(self):
        start, end = date(2024, 1, 1), date(2024, 4, 1)
        series = {'AAPL': fixture(start-timedelta(days=5), end, lambda i: 100+i)}
        rows = []
        for i, installment in enumerate((False, True, False, True)):
            r = four.compare({'AAPL': 1}, series, [], start, end, 100000, 10000, installment)
            rows.append(dict(r, id=str(i), label=four.LABELS[i], installment=installment, weights={'AAPL': 1}))
        return dict(kind='four', config={'start': str(start), 'end': str(end), 'capital': 100000},
                    training={'end': '2023-12-31'}, results=rows, data=[])

    def test_deposits_are_not_profit_and_fair_comparison_passes(self):
        result = self.result()
        out = review.audit(result)
        self.assertEqual(out['status'], 'checked')
        self.assertTrue(all(c['status'] == 'pass' for c in out['checks'] if c['id'] in ('capital','cashflows','pairs','costs','reconciliation')))
        self.assertEqual(out['facts'][0]['capital'], 130000)
        self.assertEqual(len(out['comparisons']), 2)

    def test_mismatched_cashflows_suppress_winners_and_ai(self):
        result = self.result();result['results'][1]['schedule'][1]['deposit'] += 1
        with patch('openai_ai.chat') as call:
            out = review.review(result, True)
        self.assertEqual(out['status'], 'attention')
        self.assertFalse(out['highlights']);call.assert_not_called()

    def test_cost_and_chart_mismatch_are_detected(self):
        for field in ('cost', 'final'):
            result = self.result();result['results'][0]['metrics'][field] += 100
            out = review.audit(result)
            self.assertEqual(out['status'], 'attention')

    def test_three_agents_critic_receives_analysis_and_final_receives_critic(self):
        with patch('openai_ai.chat', side_effect=answer) as call:
            out = review.review(self.result(), True)
        self.assertEqual(out['ai']['status'], 'success')
        self.assertEqual(call.call_count, 3)
        self.assertEqual(call.call_args_list[2].args[2]['previousReports'][1]['label'], '비교 조건 검토')

    def test_review_failure_preserves_metrics_and_checks(self):
        result = self.result();before = copy.deepcopy(result)
        with patch('openai_ai.chat', side_effect=openai_ai.AIError('실패')) as call:
            out = review.review(result, True)
        self.assertEqual(result, before)
        self.assertEqual(out['ai']['status'], 'failed')
        self.assertEqual(len(out['ai']['agents']), 3)
        self.assertTrue(out['highlights']);self.assertEqual(call.call_count, 1)

    def test_rules_mode_no_api_calls(self):
        with patch('openai_ai.chat') as call:
            review.review(self.result(), False)
        call.assert_not_called()

    def test_legacy_backtest_audit(self):
        raw = legacy_request()
        out = review.audit(dict(config=raw, results=backtest(raw, {'TEST.KS': legacy_series()}, []), data=[]))
        self.assertEqual(out['status'], 'checked')
        self.assertTrue(out['highlights'])

    def test_renderer_escapes_untrusted_sources_and_supports_old_saves(self):
        root = Path(__file__).resolve().parents[1]
        script = """
const fs=require('fs'),vm=require('vm'),assert=require('assert');
global.window={};vm.runInThisContext(fs.readFileSync('static/analysis-reports.js','utf8'));
const host={innerHTML:'',hidden:true}, R=window.FinvestigeReports;
R.mount(host,{});assert(host.innerHTML.includes('이전 버전'));
R.mount(host,{meeting:{status:'failed',message:'<script>bad</script>',asOf:'2023-12-31',selected:{},agents:[],evidence:[{id:'S1',url:'javascript:alert(1)',title:'<img src=x>',excerpt:'<svg/onload=alert(1)>'}]}});
assert(!host.innerHTML.includes('<script>'));assert(!host.innerHTML.includes('href="javascript:'));assert(host.innerHTML.includes('&lt;img'));
console.log('Renderer checks passed');
"""
        subprocess.run(['node', '-e', script], cwd=root, check=True, capture_output=True)


class IntegratedMeetingTests(unittest.TestCase):
    def run_analysis(self, multiplier=1, ai_failure=False):
        raw = dict(start='2024-01-01', end='2024-04-01', capital=100000, monthly=0,
                   symbols=['AAPL','BND'], purpose='balance', execution='meeting',
                   recordId='risk-a', essentialConfirm=True, kind='four', reviewAI=True)
        def get(s, start, end):
            item = fixture(start, end)
            for bar in item['bars']:
                if bar['ts'] >= timestamp(date(2024,2,1)):bar['price'] *= multiplier
            return item
        with tempfile.TemporaryDirectory() as tmp, patch('data_service.DB',Path(tmp)/'market.sqlite3'), \
             patch('data_service.get_series',side_effect=get), patch('data_service.validate_series',return_value={}), \
             patch('openai_ai.chat',side_effect=openai_ai.AIError('通信失敗') if ai_failure else answer) as call:
            out=four.run(raw,owner_id='owner-a')
            saved=recommendations.saved(out['id'],owner_id='owner-a')
            self.assertEqual(saved['review'],out['review'])
            self.assertEqual(saved['meeting'],out['meeting'])
            with self.assertRaises(InputError):recommendations.saved(out['id'],owner_id='other')
            return out,call.call_args_list

    def test_meeting_inputs_independent_of_holdout_and_saved_owner_scope(self):
        one,first=self.run_analysis(1);two,second=self.run_analysis(2)
        self.assertEqual(len(first),7)
        self.assertEqual([x.args[2] for x in first[:4]],[x.args[2] for x in second[:4]])
        self.assertEqual(one['meeting']['selectionHash'],two['meeting']['selectionHash'])
        self.assertNotEqual(one['results'][0]['metrics']['final'],two['results'][0]['metrics']['final'])

    def test_failed_meeting_still_saves_backtest_no_more_paid_calls(self):
        out,calls=self.run_analysis(ai_failure=True)
        self.assertEqual(len(calls),1)
        self.assertEqual(out['meeting']['status'],'failed')
        self.assertEqual(out['review']['ai']['status'],'skipped')
        self.assertEqual(len(out['results']),4)

    def test_invalid_paid_toggle_rejected_before_work(self):
        with self.assertRaises(InputError):review.validate_option({'reviewAI':'false'})
