"""Deterministic accounting, browser/Python parity and adapter regression tests."""
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import engine
import data_service as data
import server


def request(assets=None, **kwargs):
    raw = dict(start='2021-01-01', end='2021-06-30', capital=120000,
               months=6, feeKR=0, feeUS=0, feeFX=0, mode='live',
               portfolios=[dict(name='Test', assets=assets or [dict(symbol='TEST.KS', weight=100)])])
    raw.update(kwargs)
    return raw


def series(symbol='TEST.KS', currency='KRW', price=lambda d: 100):
    bars = []
    day = date(2020, 12, 28)
    while day <= date(2021, 7, 2):
        if day.weekday() < 5:
            bars.append(dict(ts=data.bar_time(day, 'KR' if currency=='KRW' else 'US'),
                             date=day.isoformat(), price=price(day)))
        day += timedelta(days=1)
    return dict(symbol=symbol, name=symbol, currency=currency, bars=bars,
                source='test fixture', version='1', fetchedAt='test')


def fx(price=lambda d: 1000):
    return [dict(b, ts=engine.timestamp(date.fromisoformat(b['date'])+timedelta(days=1)))
            for b in series(price=price)['bars']]


class Accounting(unittest.TestCase):
    def test_flat_prices_preserve_capital_and_cash(self):
        raw=request([dict(symbol='TEST.KS',weight=50),dict(symbol='TEST',weight=50)])
        results=engine.backtest(raw, {'TEST.KS':series(), 'TEST':series('TEST','USD')},fx())
        for r in results:
            self.assertAlmostEqual(r['metrics']['final'],raw['capital'])
            self.assertAlmostEqual(r['metrics']['mdd'],0)
            self.assertAlmostEqual(r['metrics']['volatility'],0)
            self.assertAlmostEqual(sum(h['value'] for h in r['holdings']) + r['points'][-1]['cash'],raw['capital'])
            for p in r['points']:
                self.assertGreaterEqual(p['cash']+1e-6,p['reserved'])
                self.assertGreaterEqual(p['cashKRW'],-1e-6)
                self.assertGreaterEqual(p['cashUSD'],-1e-6)

    def test_lump_and_split_hand_calculation(self):
        raw=request(end='2021-02-26',months=2)
        result=engine.backtest(raw,{'TEST.KS':series(price=lambda d:100 if d.month!=2 else 200)},[])
        self.assertAlmostEqual(result[0]['metrics']['final'],240000)
        self.assertAlmostEqual(result[1]['metrics']['final'],180000)
        self.assertAlmostEqual(result[1]['points'][15]['reserved'],60000)
        self.assertEqual(result[1]['metrics']['trades'],2)

    def test_fx_and_fee_costs(self):
        raw=request([dict(symbol='TEST',weight=100)],feeUS=1,feeFX=2)
        result=engine.backtest(raw,{'TEST':series('TEST','USD')},fx())[0]
        final=raw['capital']/1.02/1.01
        self.assertAlmostEqual(result['metrics']['final'],final)
        self.assertAlmostEqual(final+result['metrics']['tradeCost']+result['metrics']['fxCost'],raw['capital'])
        raw.update(feeUS=0,feeFX=0)
        result=engine.backtest(raw,{'TEST':series('TEST','USD')},fx(lambda d:1000 if d.month<3 or d.year==2020 else 1200))[0]
        self.assertAlmostEqual(result['metrics']['final'],144000)

    def test_drawdown_from_peak(self):
        raw=request()
        result=engine.backtest(raw,{'TEST.KS':series(price=lambda d:80 if d.month>=3 and d.year==2021 else 100)},[])[0]
        self.assertAlmostEqual(result['metrics']['mdd'],-.2)

    def test_rebalance_uses_later_close_and_protects_dca_reserve(self):
        raw=request([dict(symbol='TEST.KS',weight=50),dict(symbol='OTHER.KS',weight=50)])
        inputs={'TEST.KS':series(price=lambda d:100 if d.month<3 or d.year==2020 else 200), 'OTHER.KS':series('OTHER.KS')}
        results=engine.backtest(raw,inputs,[])
        for r in results[2:]:
            sells=[t for t in r['trades'] if t['side']=='매도']
            self.assertTrue(sells)
            for sell in sells:
                same=[t for t in r['trades'] if t['side']=='매수' and t['timestamp']==sell['timestamp']]
                self.assertFalse(same)
            self.assertTrue(all(p['cash']+1e-6>=p['reserved'] for p in r['points']))

    def test_validation(self):
        for change in [dict(capital=float('nan')), dict(months=1.5),dict(end='2020-01-01'),dict(months=120)]:
            with self.assertRaises(engine.InputError):engine.validate_request(request(**change))
        for weights in [[70,20],[0,100],[50,50]]:
            raw=request([dict(symbol='TEST',weight=w) for w in weights])
            with self.assertRaises(engine.InputError):engine.validate_request(raw)

    def test_browser_python_parity(self):
        raw=request([dict(symbol='TEST.KS',weight=40),dict(symbol='TEST',weight=60)],feeKR=.15,feeUS=.2,feeFX=.3)
        inputs={'TEST.KS':series(price=lambda d:100+d.month*2+d.day%7),
                'TEST':series('TEST','USD',lambda d:80+d.month*5-d.day%9)}
        fx_bars=fx(lambda d:1000+d.month*8-d.day)
        expected=engine.backtest(copy.deepcopy(raw),inputs,fx_bars)
        script="const fs=require('fs'),m=require('./static/offline.js'),p=JSON.parse(fs.readFileSync(0,'utf8')); process.stdout.write(JSON.stringify(m.backtest(p.raw,p.series,p.fx)));"
        actual=json.loads(subprocess.run(['node','-e',script],input=json.dumps(dict(raw=raw,series=inputs,fx=fx_bars)),text=True,capture_output=True,cwd=ROOT,check=True).stdout)
        for a,b in zip(actual,expected):
            for k,v in b['metrics'].items():self.assertAlmostEqual(a['metrics'][k],v,places=7,msg=k)
            self.assertEqual(len(a['trades']),len(b['trades']))
            for x,y in zip(a['points'],b['points']):
                self.assertEqual(x['date'],y['date'])
                self.assertAlmostEqual(x['value'],y['value'],places=7)


class DataAndAPI(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=patch.object(data,'DB',Path(self.temp.name)/'test.sqlite3')
        self.db.start();data.init()

    def tearDown(self):
        self.db.stop();self.temp.cleanup()

    def test_csv_atomic_validation_and_round_trip(self):
        header='date,symbol,name,market,currency,adjusted_close\n'
        valid='2021-01-01,NEW,New stock,US,USD,100\n2021-01-04,NEW,New stock,US,USD,101\n'
        with self.assertRaises(engine.InputError):data.import_csv(header+valid+valid)
        with data.connection() as con:self.assertEqual(con.execute('SELECT count(*) FROM datasets').fetchone()[0],0)
        result=data.import_csv(header+valid)
        self.assertEqual(result['rows'],2)
        loaded=data.get_series('NEW',date(2021,1,1),date(2021,1,4))
        self.assertEqual(loaded['bars'][-1]['price'],101)
        self.assertEqual(data.instrument('NEW')['currency'],'USD')

    def test_search_does_not_whitelist(self):
        found=data.search('UNLISTED')['items']
        self.assertTrue(any(x['symbol']=='UNLISTED' for x in found))
        self.assertEqual(data.search("%' OR 1=1 --")['items'],[])
        self.assertFalse(data.catalog_status()['sync'])

    def test_short_coverage_and_internal_gap_rejected(self):
        item=series()
        with self.assertRaises(data.DataError):data.validate_series(item,date(2019,1,1),date(2021,6,30))
        item['bars']=[b for b in item['bars'] if not '2021-03-' in b['date']]
        with self.assertRaises(data.DataError):data.validate_series(item,date(2021,1,1),date(2021,6,30))

    def call_handler(self, raw, token=server.TOKEN):
        h=object.__new__(server.Handler)
        payload=json.dumps(raw).encode()
        h.path='/api/backtest';h.rfile=io.BytesIO(payload)
        h.headers={'X-Folio-Token':token,'Content-Length':str(len(payload)), 'Host':'127.0.0.1:8765','Origin':'http://127.0.0.1:8765'}
        out=[];h.json=lambda code,body:out.append((code,body))
        h.do_POST()
        return out[0]

    def test_api_blocks_invalid_token(self):
        self.assertEqual(self.call_handler(request(),token='invalid')[0],403)

    def test_provider_failure_has_no_synthetic_result(self):
        with patch.object(data,'get_series',side_effect=data.DataError('Provider unavailable','TEST.KS')):
            code,body=self.call_handler(request())
        self.assertEqual(code,422)
        self.assertNotIn('results',body)

    def test_api_success_with_supplied_data(self):
        with patch.object(data,'get_series',return_value=series()):
            code,body=self.call_handler(request())
        self.assertEqual(code,200)
        self.assertEqual(body['results'][0]['metrics']['final'],120000)


if __name__=='__main__':unittest.main()
