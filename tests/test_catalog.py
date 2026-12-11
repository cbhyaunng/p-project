"""Directory failure/recovery tests. Fixtures never enter the user's database."""
import io
import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import date
from email.message import Message
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog_sources as sources
import data_service as data

NASDAQ = ('Symbol|Security Name|ETF|Test Issue\n'
          'AAPL|Apple Inc.|N|N\nQQQ|Invesco ETF|Y|N\n'
          'TEST|Test security|N|Y\nABCW|ABC Warrants|N|N\n'
          'File Creation Time: 1204202616:00||||\n')
COMBINED = ('Symbol|Security Name|ETF|Test Issue|Listing Exchange\n'
            'AAPL|Apple Inc.|N|N|Q\nBRK.B|Berkshire|N|N|N\n'
            'BND|Vanguard Bond ETF|Y|N|P\n'
            'File Creation Time: 1204202616:00||||\n')
KR = ('Code,Name,Market\n005930,삼성전자,KOSPI\n000660,SK하이닉스,KOSPI\n'
      '123450,코스닥주식,KOSDAQ GLOBAL\n0000A0,신규주식,KOSDAQ\n123456,코넥스주식,KONEX\n')


class DirectoryReaders(unittest.TestCase):
    def test_certificates_remain_verified_and_korean_encoding(self):
        response = MagicMock()
        response.read.return_value = '{"이름":"삼성"}'.encode('cp949')
        response.headers = Message()
        response.__enter__.return_value = response
        with patch.object(sources.urllib.request, 'urlopen', return_value=response) as opener:
            self.assertEqual(sources.fetch_text('https://example.test/list'), '{"이름":"삼성"}')
        context = opener.call_args.kwargs['context']
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertEqual(opener.call_args.kwargs['timeout'], 12)

    def test_us_primary_preserves_etfs_and_excludes_tests_warrants(self):
        rows, skipped = sources.parse_us(NASDAQ, 'NASDAQ')
        self.assertEqual([r[0] for r in rows], ['AAPL', 'QQQ'])
        self.assertEqual(rows[1][4], 'ETF')
        self.assertEqual(skipped, 0)

    def test_us_fallback_to_combined_directory_filters_exchange(self):
        with patch.object(sources, 'fetch_text', side_effect=[TimeoutError(), TimeoutError(), COMBINED]):
            rows, info = sources.load_us('US_OTHER')
        self.assertEqual([r[0] for r in rows], ['BRK-B', 'BND'])
        self.assertTrue(info['url'].endswith('nasdaqtraded.txt'))
        self.assertIn('대체 경로', info['warnings'][0])

    def test_truncated_or_malformed_us_response_is_rejected(self):
        for text in [NASDAQ.split('File Creation')[0], '<html>blocked</html>',
                     NASDAQ.replace('AAPL|Apple Inc.|N|N', 'AAPL||N|N')]:
            with self.subTest(text=text), self.assertRaises(sources.CatalogError):
                sources.parse_us(text, 'NASDAQ')

    def test_kr_mapping_includes_alphanumeric_codes_and_excludes_konex(self):
        rows, excluded = sources.parse_kr(KR)
        self.assertEqual([r[0] for r in rows], ['005930.KS','000660.KS','123450.KQ','0000A0.KQ'])
        self.assertEqual(excluded, 1)

    def test_kr_uses_published_file_without_krx_date_endpoint(self):
        missing = urllib.error.HTTPError('https://example.test', 404, 'missing', None, None)
        self.addCleanup(missing.close)
        with patch.object(sources, 'fetch_text', side_effect=[missing, KR]) as fetch:
            rows, info = sources.load_kr(date(2026, 12, 7))
        self.assertEqual(info['asOf'], '2026-12-04')
        self.assertTrue(all('raw.githubusercontent.com' in call.args[0] for call in fetch.call_args_list))
        self.assertEqual(len(rows), 4)

    def test_kr_does_not_retry_dns_or_malformed_data_as_missing_dates(self):
        for failure in [urllib.error.URLError(socket.gaierror(8, 'secret')), '<html>login</html>']:
            with patch.object(sources, 'fetch_text', side_effect=[failure]) as fetch:
                with self.assertRaises(Exception):
                    sources.load_kr(date(2026, 12, 7))
                self.assertEqual(fetch.call_count, 1)

    def test_kr_missing_files_have_bounded_lookback(self):
        missing = urllib.error.HTTPError('https://example.test', 404, 'missing', None, None)
        self.addCleanup(missing.close)
        with patch.object(sources, 'fetch_text', side_effect=missing) as fetch:
            with self.assertRaisesRegex(sources.CatalogError, '14일'):
                sources.load_kr(date(2026, 12, 7))
        self.assertEqual(fetch.call_count, 10)

    def test_etf_does_not_discard_alphanumeric_codes(self):
        payload = {'result':{'etfItemList':[{'itemcode':'0000A0','itemname':'테스트 ETF'}]}}
        with patch.object(sources, 'fetch_text', return_value=json.dumps(payload)):
            rows, _ = sources.load_etf()
        self.assertEqual(rows[0][0], '0000A0.KS')

    def test_diagnostics_distinguish_failures_without_raw_bodies(self):
        for exc, expected in [(urllib.error.URLError(socket.gaierror(8,'secret')), 'DNS'),
                              (urllib.error.URLError(ssl.SSLCertVerificationError('secret')), 'SSL'),
                              (TimeoutError('secret'), '시간 초과'),
                              (urllib.error.HTTPError('secret',403,'secret',None,None), 'HTTP 403'),
                              (ValueError('secret'), '응답 형식')]:
            detail = sources.error_detail(exc)
            self.assertIn(expected, detail)
            self.assertNotIn('secret', detail)
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()


class DirectorySync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(data, 'DB', Path(self.tmp.name)/'market.sqlite3')
        self.db_patch.start()
        data.init()
        with data.connection() as con:
            con.execute('INSERT INTO instruments VALUES(?,?,?,?,?,?,?)',
                        ('OLD','Old record','US','USD','주식','NASDAQ',1))
            con.execute('INSERT INTO datasets VALUES(?,?,?,?)', ('saved','AAPL','{}',1))

    def tearDown(self):
        self.db_patch.stop()
        self.tmp.cleanup()

    def test_partial_failure_preserves_failed_sources_and_prices(self):
        etf = [('114260.KS','KODEX 국고채3년','KR','KRW','ETF')]
        with patch.object(sources,'load_us',side_effect=TimeoutError()), \
             patch.object(sources,'load_kr',side_effect=ValueError('private response')), \
             patch.object(sources,'load_etf',return_value=(etf, {'warnings':[]})):
            status = data.sync_catalog()
        self.assertEqual(status['status'], 'partial')
        self.assertEqual(status['sources'], ['ETF/KR'])
        self.assertEqual(len(status['errors']), 3)
        self.assertFalse(status['complete'])
        self.assertEqual(data.instrument('114260.KS')['type'], '채권 ETF')
        self.assertEqual(data.instrument('OLD')['source'], 'NASDAQ')
        with data.connection() as con:
            self.assertEqual(con.execute('SELECT count(*) FROM datasets').fetchone()[0], 1)
        self.assertIn('일부 목록', data.catalog_status()['notice'])

    def test_success_replaces_sources_and_searches_alphanumeric_symbols(self):
        def us(source):
            return sources.parse_us(COMBINED,source,combined=True)[0], {'warnings':[]}
        with patch.object(sources,'load_us',side_effect=us), \
             patch.object(sources,'load_kr',return_value=(sources.parse_kr(KR)[0], {'asOf':'2026-12-04','warnings':[]})), \
             patch.object(sources,'load_etf',return_value=([('069500.KS','KODEX 200','KR','KRW','ETF')],{'warnings':[]})):
            status = data.sync_catalog()
        self.assertEqual(status['status'], 'success')
        self.assertEqual(status['errors'], [])
        self.assertEqual(data.instrument('OLD')['source'], 'direct')
        self.assertEqual(data.instrument('BRK-B')['source'], 'US_OTHER')
        self.assertTrue(any(x['symbol']=='0000A0.KQ' for x in data.search('0000a0')['items']))
        self.assertEqual(data.normalize('0000a0'), '0000A0.KS')

    def test_all_failures_are_not_marked_success_and_preserve_catalog(self):
        before = data.catalog_status()['counts']
        with patch.object(sources,'load_us',side_effect=TimeoutError()), \
             patch.object(sources,'load_kr',side_effect=TimeoutError()), \
             patch.object(sources,'load_etf',side_effect=TimeoutError()):
            status = data.sync_catalog()
        self.assertEqual(status['status'], 'failed')
        self.assertEqual(before, data.catalog_status()['counts'])
        self.assertEqual(status['loaded'], 0)

    def test_browser_status_handles_legacy_errors_and_escapes_text(self):
        script = r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const code=fs.readFileSync('static/app.js','utf8');
const esc=code.slice(code.indexOf('const esc='),code.indexOf('const pct='));
const render=code.slice(code.indexOf('function catalogHTML('),code.indexOf('async function openData('));
const ctx={};vm.createContext(ctx);vm.runInContext(esc+render,ctx);
let html=ctx.catalogHTML({counts:[{market:'KR',source:'ETF/KR',count:854}],notice:'<script>',sync:{sources:['ETF/KR'],errors:['SSL <img>'],updated:'2026-12-06T16:00:00Z'}});
assert(html.includes('일부 목록 동기화 완료'));assert(html.includes('&lt;img&gt;'));
assert(!html.includes('<script>'));assert(html.includes('한국 ETF'));
html=ctx.catalogHTML({counts:[],notice:'',sync:{sources:[],errors:['DNS']}});
assert(html.includes('목록 동기화 실패'));
html=ctx.catalogHTML({counts:[],notice:'',sync:null});assert(html.includes('목록 동기화 전'));
'''
        subprocess.run(['node','-e',script],check=True,cwd=Path(__file__).resolve().parents[1])


if __name__ == '__main__':
    unittest.main()
