import json
import unittest
from datetime import date,datetime,timezone
from unittest.mock import Mock,patch
import evidence_collection as ec
import public_filings as filings
import stock_analysis
from test_experiments import config

UTC=timezone.utc


class PublicEvidence(unittest.TestCase):
    def test_sec_filing_date_and_accession_isolate_amendments(self):
        original=dict(accn='0000320193-20-000001',form='10-K',filed='2020-12-31',end='2020-09-30',val=100)
        revision=dict(original,form='10-K/A',accn='0000320193-21-000001',filed='2021-03-31',val=999)
        response={'cik':320193,'facts':{'us-gaap':{'Assets':{'units':{'USD':[original,revision]}}}}}
        with patch.object(ec,'key',return_value=''),patch.object(filings,'sec_cik',return_value=320193),patch.object(ec.Client,'get',return_value=response):
            result=ec.run(config(symbols=['AAPL'],types=['fundamentals']),owner_id='test')
        self.assertEqual(len(result['documents']),1)
        self.assertEqual(result['documents'][0]['publishedAt'],'2021-01-01T05:00:00+00:00')
        self.assertNotIn('999',result['documents'][0]['text'])
        self.assertEqual(result['coverage'][0]['missingDates'],['2021-01-01'])

    def test_dart_uses_original_report_and_unit(self):
        client=Mock()
        listing='<table><tr><td><a href="/dsaf001/main.do?rcpNo=20201220000001">분기보고서 (2020.09)</a></td><td>2020.12.20</td></tr></table>'
        section="""var node2 = {};node2['text'] = "1. 요약재무정보";node2['rcpNo']="20201220000001";
        node2['dcmNo']="1";node2['eleId']="3";node2['offset']="45";node2['length']="78";node2['dtd']="dart4.xsd";"""
        body='<p>(단위 : 백만원)</p><table><tr><td>매출액</td><td>10,000</td><td>999</td></tr><tr><td>영업이익</td><td>(100)</td></tr></table>'
        client.get.side_effect=[x.encode() for x in (listing,section,body)]
        rows=list(ec.public_reports(client,'005930.KS',datetime(2020,1,1,tzinfo=UTC),datetime(2021,1,1,tzinfo=UTC)))
        self.assertEqual(rows[0]['publishedAt'],'2020-12-20T15:00:00+00:00')
        self.assertEqual(json.loads(rows[0]['text'])['unit'],'백만원')
        self.assertNotIn('999',rows[0]['text'])
        self.assertIsNone(filings.dart_section(section.encode(),'20201220000002'))

    def test_us_news_fallback_filters_other_issuers_and_future(self):
        def item(title,date):
            return f'<item><title>{title}</title><pubDate>{date} 10:00:00 GMT</pubDate><link>https://news.google.com/rss/articles/1</link><source>Publisher</source></item>'
        feed=('<rss><channel>'+item('Apple stock','Sun, 20 Dec 2020')+item('Pineapple','Mon, 21 Dec 2020')+item('Apple future','Thu, 01 Apr 2021')+'</channel></rss>').encode()
        with patch.dict(ec._feeds,{},clear=True),patch.object(ec,'key',return_value=''),patch.object(ec.Client,'get',return_value=feed) as get:
            result=ec.run(config(symbols=['AAPL'],types=['news']),owner_id='test',names={'AAPL':'Apple Inc. - Common Stock'})
        self.assertEqual([d['text'] for d in result['documents']],['[Publisher] Apple stock'])
        self.assertEqual(get.call_args.args[2]['ceid'],'US:en')

    def test_historical_stock_uses_filing_not_current_ratios(self):
        row=dict(text='{"source":"DART","unit":"백만원"}',url='https://dart.fss.or.kr/',publishedAt='2020-12-20T15:00:00+00:00')
        with patch('yfinance.Ticker') as yf,patch.object(ec,'public_reports',return_value=iter([row])),patch.object(ec,'historical_news',return_value=[]):
            result=stock_analysis.supplementary('005930.KS',date(2021,1,1))
        yf.return_value.get_info.assert_not_called()
        self.assertEqual(result['financialSource'],'DART')
        self.assertEqual(result['availableAt'],row['publishedAt'])

    def test_malformed_news_item_does_not_discard_later_news(self):
        good=dict(title='Issuer earnings',providerPublishTime=1700000000,link='https://example.com/a')
        self.assertEqual(len(list(ec.news_rows([{},good],'AAPL',yahoo=True))),1)
