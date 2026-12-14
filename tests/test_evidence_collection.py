"""Provider fixtures only: no live credentials, network or AI requests."""
import io
import json
import ssl
import unittest
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import evidence_collection as ec
import server
from backtest_types import InputError
from test_experiments import config


def doc(symbol='A',kind='news',at='2020-12-20T00:00:00Z',text='reported evidence'):
    return dict(symbol=symbol,type=kind,publishedAt=at,text=text,url='https://example.org/source')


class EvidenceCollectionTests(unittest.TestCase):
    def setUp(self):
        self.keys=patch.object(ec,'key',return_value='fixture-key');self.keys.start();self.addCleanup(self.keys.stop)
        ai=patch('openai_ai.chat',side_effect=AssertionError('Collection must never call AI'))
        self.ai=ai.start();self.addCleanup(ai.stop)

    def test_korean_search_requires_matching_company_publisher_time_and_source(self):
        def item(title='삼성전자 실적', day='Sun, 20 Dec 2020 10:00:00 +0900',
                 link='https://news.google.com/rss/articles/a', publisher='신문'):
            return f'<item><title>{title}</title><pubDate>{day}</pubDate><link>{link}</link><source>{publisher}</source></item>'
        entries=[item(),item(),item(title='다른 기업'),item(day='unknown'),item(publisher=''),
                 item(link='http://example.org'),item(day='Wed, 31 Mar 2021 00:00:01 GMT')]
        feed=('<rss><channel>'+''.join(entries)+'</channel></rss>').encode()
        with patch.object(ec.Client,'get',return_value=feed) as fetch:
            result=ec.run(config(symbols=['005930.KS'],types=['news']),owner_id='owner',names={'005930.KS':'삼성전자'})
        self.assertEqual(len(result['documents']),1)
        self.assertEqual(result['documents'][0]['publishedAt'],'2020-12-20T01:00:00+00:00')
        self.assertIn('Google News',result['coverage'][0]['source'])
        self.assertTrue(all(c.args[0]=='Google News' and 'before:' in c.args[2]['q'] for c in fetch.call_args_list))
        ec.key.assert_not_called()

    def test_financial_count_is_unique_per_filing(self):
        rows=[doc(kind='fundamentals',text=text) for text in ['balance','income']]
        with patch.object(ec,'us_financials',return_value=rows):
            result=ec.run(config(symbols=['A'],types=['fundamentals']),owner_id='owner')
        self.assertEqual(len(result['documents']),2)
        self.assertEqual(result['coverage'][0]['items'],1)

    def test_requires_owner_and_valid_conditions(self):
        with self.assertRaises(InputError):ec.run(config())
        for fields in [dict(types=[]),dict(types=['ratios']),dict(symbols=[]),dict(resumeId='old')]:
            with self.assertRaises(InputError):ec.validate(config(**fields))
        self.assertEqual(ec.validate(config(types=['news','news']))['types'],['news'])

    def test_missing_keys_uses_public_filings_and_reports_empty_coverage(self):
        with patch.object(ec,'key',return_value=''),patch.object(ec,'public_reports',return_value=[]) as fetch:
            result=ec.run(config(types=['fundamentals'],symbols=['A','005930.KS']),owner_id='owner')
        self.assertEqual(fetch.call_count,2)
        self.ai.assert_not_called()
        self.assertEqual(result['documents'],[])
        self.assertIn('SEC EDGAR',result['coverage'][1]['source'])
        self.assertIn('DART',result['coverage'][0]['source'])
        self.assertTrue(all(len(c['missingDates'])==3 for c in result['coverage']))

    def test_publication_dates_are_conservative(self):
        self.assertEqual(ec.publication('2021-01-01 10:00:00').isoformat(),'2021-01-02T05:00:00+00:00')
        self.assertEqual(ec.publication('2021-07-01').isoformat(),'2021-07-02T04:00:00+00:00')
        self.assertEqual(ec.publication('2021-01-01','Asia/Seoul').isoformat(),'2021-01-01T15:00:00+00:00')
        self.assertEqual(ec.publication('2021-01-01T08:00:00+09:00').isoformat(),'2020-12-31T23:00:00+00:00')

    def test_news_bounded_deduplicated_and_coverage_detects_gaps(self):
        rows=[dict(datetime=int(datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).timestamp()),headline=text,url=url)
              for ts,text,url in [('2020-12-20','valid','https://example.org'),('2019-01-01','old','https://example.org'),
                                  ('2021-03-31T00:00:01','future','https://example.org'),('2020-12-21','bad','javascript:alert(1)')]]
        with patch.object(ec.Client,'get',return_value=rows) as get:
            result=ec.run(config(symbols=['A'],types=['news']),owner_id='owner')
        self.assertEqual(len(result['documents']),1);self.assertEqual(result['coverage'][0]['missingDates'],[])
        params=[call.args[2] for call in get.call_args_list]
        self.assertEqual(params[0]['from'],'2020-07-05');self.assertEqual(params[-1]['to'],'2021-03-31')
        self.assertTrue(any('제외' in w for w in result['warnings']))

    def test_recent_yahoo_fallback_does_not_import_current_news(self):
        rows=[{'content':{'pubDate':'2025-12-20T00:00:00Z','title':'future','canonicalUrl':{'url':'https://example.org'}}},
              {'content':{'pubDate':'2020-12-20T00:00:00Z','title':'old','canonicalUrl':{'url':'https://example.org'}}}]
        with patch.object(ec,'key',return_value=''),patch.object(ec,'historical_news',return_value=[]),patch('yfinance.Ticker') as ticker:
            ticker.return_value.get_news.return_value=rows
            result=ec.run(config(symbols=['A'],types=['news']),owner_id='owner')
        self.assertEqual([d['text'] for d in result['documents']],['old'])
        self.assertTrue(any('최근 Yahoo' in w for w in result['warnings']))

    def test_report_uses_publication_not_period_end(self):
        report=dict(accessNumber='0000320193-21-000001',cik='320193',filedDate='2021-01-15',endDate='2020-12-31',
                    report={'bs':[{'label':'Cash','unit':'USD','value':100}]})
        with patch.object(ec.Client,'get',return_value={'data':[report]}) as get:
            result=ec.run(config(symbols=['A'],types=['fundamentals']),owner_id='owner')
        self.assertEqual(len(result['documents']),1)
        self.assertEqual(result['documents'][0]['publishedAt'],'2021-01-16T05:00:00+00:00')
        self.assertIn('2021-01-01',result['coverage'][0]['missingDates'])
        self.assertIn('320193/000032019321000001',result['documents'][0]['url'])
        self.assertNotIn('from',get.call_args.args[2])

    def test_dart_correction_not_backdated(self):
        client=Mock()
        def get(provider,path,params,**kwargs):
            if path=='list.json':return {'list':[{'rcept_no':'20201220000001','rcept_dt':'20201220'}],'total_page':1}
            return {'list':[dict(rcept_no='20201220000001',account_nm='Revenue',thstrm_amount='100'),
                            dict(rcept_no='20220401000001',account_nm='Future correction',thstrm_amount='999')]}
        client.get.side_effect=get
        rows=list(ec.kr_financials(client,'005930.KS','00126380',datetime(2020,7,5),datetime(2021,3,31)))
        self.assertTrue(rows);self.assertTrue(all(r['publishedAt']=='2020-12-20T15:00:00+00:00' for r in rows))
        self.assertNotIn('Future correction',json.dumps(rows))
        self.assertTrue(all(c.args[2]['fs_div']=='CFS' for c in client.get.call_args_list if c.args[1]!='list.json'))

    def test_dart_corp_zip_and_unsafe_xml(self):
        def archive(xml):
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:z.writestr('CORPCODE.xml',xml)
            return buf.getvalue()
        client=Mock();client.get.return_value=archive('<result><list><stock_code>005930</stock_code><corp_code>00126380</corp_code></list></result>')
        self.assertEqual(ec.dart_codes(client),{'005930':'00126380'})
        client.get.return_value=archive('<!DOCTYPE x><result/>')
        with self.assertRaises(ec.ProviderError):ec.dart_codes(client)

    def test_partial_provider_failure_preserves_collected_rows(self):
        with patch.object(ec,'historical_news',return_value=[]),patch('yfinance.Ticker') as ticker,patch.object(ec.Client,'get',side_effect=[[],ec.ProviderError('bounded failure')]),patch.object(ec,'us_financials',return_value=iter([doc(kind='fundamentals')])):
            result=ec.run(config(symbols=['A']),owner_id='owner')
        self.assertEqual(len(result['documents']),1);self.assertTrue(any('bounded failure' in w for w in result['warnings']))

    def test_cap_returns_partial_documents_and_warning(self):
        rows=[doc(kind="fundamentals",text=str(i)) for i in range(1001)]
        with patch.object(ec,'us_financials',return_value=iter(rows)):
            result=ec.run(config(symbols=['A'],types=['fundamentals']),owner_id='owner')
        self.assertEqual(len(result['documents']),1000)
        self.assertTrue(any('상한' in w for w in result['warnings']))

    def test_group_quota_keeps_room_for_other_evidence(self):
        rows=[doc(kind='fundamentals',text=str(i)) for i in range(1001)]
        with patch.object(ec,'us_financials',side_effect=lambda client,symbol:iter([{**r,'symbol':symbol} for r in rows])):
            result=ec.run(config(symbols=['A','B'],types=['fundamentals']),owner_id='owner')
        self.assertEqual([c['count'] for c in result['coverage']],[500,500])
        self.assertEqual(len(result['warnings']),2)

    def test_transport_redacts_secrets_and_limits_requests(self):
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=RuntimeError('https://secret?token=fixture-key')
            with self.assertRaises(ec.ProviderError) as error:ec.Client().get('OpenDART','list.json',{})
        self.assertNotIn('fixture-key',str(error.exception))
        client=ec.Client();client.count=ec.MAX_REQUESTS
        with patch('urllib.request.build_opener') as opener:
            with self.assertRaises(ec.ProviderError):client.get('Finnhub','company-news',{})
            opener.assert_not_called()

    def test_transport_uses_verified_tls_and_classifies_provider_errors(self):
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=urllib.error.HTTPError('https://finnhub.io/api/v1/company-news?token=fixture-key',401,'Unauthorized',{},None)
            with self.assertRaises(ec.ProviderError) as error:ec.Client().get('Finnhub','company-news',{})
            handlers=opener.call_args.args
            https=[h for h in handlers if isinstance(h,urllib.request.HTTPSHandler)]
            self.assertEqual(len(https),1)
            self.assertEqual(https[0]._context.verify_mode,ssl.CERT_REQUIRED)
            self.assertTrue(https[0]._context.check_hostname)
        self.assertIn('HTTP 401',str(error.exception));self.assertNotIn('fixture-key',str(error.exception))
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=urllib.error.HTTPError('https://finnhub.io/api/v1/company-news',429,'Too Many Requests',{},None)
            with self.assertRaises(ec.ProviderError) as error:ec.Client().get('Finnhub','company-news',{})
        self.assertIn('한도',str(error.exception))
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=urllib.error.URLError(ssl.SSLCertVerificationError('cert fail'))
            with self.assertRaises(ec.ProviderError) as error:ec.Client().get('OpenDART','list.json',{})
        self.assertIn('인증서',str(error.exception))
        for status,expected in [('010','인증키'),('020','한도')]:
            resp=Mock();resp.read.return_value=json.dumps({'status':status}).encode()
            ctx=Mock();ctx.__enter__=Mock(return_value=resp);ctx.__exit__=Mock(return_value=False)
            with patch('urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=ctx
                with self.assertRaises(ec.ProviderError) as error:ec.Client().get('OpenDART','list.json',{})
            self.assertIn(expected,str(error.exception))

    def test_job_dispatch_uses_collector_and_owner(self):
        class Immediate:
            def __init__(self,target,**kw):self.target=target
            def start(self):self.target()
        with patch.dict(server.JOBS,{},clear=True),patch('server.threading.Thread',Immediate),patch.object(ec,'run',return_value={'kind':'evidence','documents':[]}) as run:
            response=server.start_research(config(kind='evidence'),owner_id='alice')
            job=server.JOBS[response['job']]
            self.assertEqual(job['ownerId'],'alice');self.assertEqual(job['result']['kind'],'evidence')
            self.assertEqual(run.call_args.kwargs['owner_id'],'alice')

if __name__=='__main__':unittest.main()
