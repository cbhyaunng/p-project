import unittest
from datetime import date, timedelta
from unittest.mock import patch
import weekly_evidence as e


class Evidence(unittest.TestCase):
    def test_sources(self):
        for bad in ['macro', ['news','news'], ['unknown'], [{}]]:
            with self.assertRaises(e.InputError):
                e.options(dict(sources=bad))
        self.assertEqual(e.options({}),[])

    def test_news_filing_cutoff(self):
        def row(day,text,kind='news'):
            return dict(type=kind,symbol='A',publishedAt='2024-01-'+day+'T00:00:00+00:00',
                        text=text,url='https://example.org/'+day)
        docs=[row('01','expired'),row('09','future'),row('05','abc'),row('06','abc'),
              row('07','today'),row('05','{"source":"DART","accounts":[["매출",123]]}','fundamentals'),
              row('09','{"source":"DART","accounts":[["매출",999]]}','fundamentals')]
        info=e.documents_at(docs,['A'],e.KINDS,date(2024,1,8))
        self.assertEqual([x['title'] for x in info['news']['A']],['today','abc'])
        self.assertEqual(info['fundamentals']['A']['facts']['accounts'][0][1],123)
        self.assertFalse(e.documents_at(docs,['A'],['macro'],date(2024,1,8)))

    def test_vintage_revision(self):
        day=date(2024,1,10)
        history={'CPI':[(day-timedelta(days=30),day,day,13,'FRED',95),
                        (day-timedelta(days=30),day+timedelta(days=1),date.max,14,'FRED',95)]}
        self.assertFalse(e.macro_at(history,day-timedelta(days=1)))
        self.assertEqual(e.macro_at(history,day)['CPI']['value'],13)
        self.assertEqual(e.macro_at(history,day+timedelta(days=1))['CPI']['value'],14)

    def test_provider_contract(self):
        cfg=dict(start='2024-01-01',end='2024-04-18',capital=50000,symbols=['AAPL'],sources=['fundamentals'])
        def run(raw,*args,**kw):
            e.sources.validate(raw)
            return dict(documents=[],warnings=['missing'],coverage=[])
        with patch.object(e.sources,'run',side_effect=run),patch.object(e,'macro_history') as macro:
            out=e.collect(cfg,[date(2024,1,1)],{'AAPL':{}},'owner',lambda *a:None)
            self.assertEqual(out['weekly'],{'2024-01-01':{}})
            macro.assert_not_called()
