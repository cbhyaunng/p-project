"""On-demand data adapters. Provider failures are never replaced with fake prices."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import threading
import time
import urllib.request
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from engine import InputError, timestamp

BASE = Path(__file__).resolve().parent
DB = BASE/'data'/'market.sqlite3'
LOCK = threading.RLock()
SHORTCUTS = [
 ('005930.KS','삼성전자','KR','주식'),('000660.KS','SK하이닉스','KR','주식'),
 ('035420.KS','NAVER','KR','주식'),('035720.KS','카카오','KR','주식'),
 ('005380.KS','현대차','KR','주식'),('373220.KS','LG에너지솔루션','KR','주식'),
 ('069500.KS','KODEX 200','KR','ETF'),('114260.KS','KODEX 국고채3년','KR','채권 ETF'),
 ('091160.KS','KODEX 반도체','KR','ETF'),('122630.KS','KODEX 레버리지','KR','레버리지 ETF'),
 ('AAPL','Apple · 애플','US','주식'),('MSFT','Microsoft · 마이크로소프트','US','주식'),
 ('NVDA','NVIDIA · 엔비디아','US','주식'),('TSLA','Tesla · 테슬라','US','주식'),
 ('AMZN','Amazon · 아마존','US','주식'),('GOOGL','Alphabet · 알파벳','US','주식'),
 ('VOO','Vanguard S&P 500 ETF','US','ETF'),('QQQ','Invesco QQQ ETF','US','ETF'),
 ('SPY','SPDR S&P 500 ETF','US','ETF'),('BND','Vanguard Total Bond Market ETF','US','채권 ETF'),
 ('TLT','iShares 20+ Year Treasury Bond ETF','US','채권 ETF'),
 ('SCHD','Schwab U.S. Dividend Equity ETF','US','ETF'),
 ('TQQQ','ProShares UltraPro QQQ','US','레버리지 ETF'),
]


class DataError(Exception):
    def __init__(self, message, symbol=None, status='자료 부족', available=None):
        super().__init__(message)
        self.detail={'symbol':symbol,'status':status,'message':message,'available':available}


@contextmanager
def connection():
    DB.parent.mkdir(exist_ok=True)
    con=sqlite3.connect(DB, timeout=15)
    con.row_factory=sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with connection() as con:
        con.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS instruments(symbol TEXT PRIMARY KEY,name TEXT,market TEXT,currency TEXT,type TEXT,source TEXT,updated REAL);
        CREATE TABLE IF NOT EXISTS datasets(key TEXT PRIMARY KEY,symbol TEXT,payload TEXT,updated REAL);
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,payload TEXT);
        ''')
        for s,n,m,k in SHORTCUTS:
            con.execute('INSERT OR IGNORE INTO instruments VALUES(?,?,?,?,?,?,?)',(s,n,m,'KRW' if m=='KR' else 'USD',k,'shortcut',0))


def normalize(symbol):
    s=str(symbol).upper().strip()
    if not re.fullmatch(r'[A-Z0-9^][A-Z0-9.^=\-]{0,23}',s):
        raise InputError('종목 코드 형식을 확인해 주세요.')
    if s.startswith('DEMO-'):raise InputError('실제 종목 코드를 선택해 주세요.')
    if re.fullmatch(r'\d{6}',s): s += '.KS'
    return s


def instrument(symbol):
    symbol=normalize(symbol)
    with connection() as con:
        row=con.execute('SELECT * FROM instruments WHERE symbol=?',(symbol,)).fetchone()
    if row: return dict(row)
    market='KR' if symbol.endswith(('.KS','.KQ')) else 'US'
    return {'symbol':symbol,'name':symbol,'market':market,'currency':'KRW' if market=='KR' else 'USD','type':'유형 확인 전','source':'direct'}


def fetch_text(url):
    request=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 FolioLab/1.0'})
    with urllib.request.urlopen(request,timeout=12) as response:
        return response.read(15_000_000).decode('utf-8-sig')


def catalog_status():
    with connection() as con:
        counts=[dict(x) for x in con.execute('SELECT market,source,count(*) AS count FROM instruments GROUP BY market,source')]
        meta=con.execute("SELECT payload FROM meta WHERE key='catalog'").fetchone()
    return {'counts':counts,'sync':json.loads(meta[0]) if meta else None,
            'notice':'전체 목록은 동기화 후 제공됩니다. 초기 목록은 빠른 선택용이며 전체 목록이 아닙니다.'}


def sync_catalog():
    rows, errors, completed=[],[],[]
    for label,url,key in [
        ('NASDAQ','https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt','Symbol'),
        ('US_OTHER','https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt','ACT Symbol')]:
        try:
            count=0
            for r in csv.DictReader(io.StringIO(fetch_text(url)),delimiter='|'):
                s=r.get(key,'')
                if not s or s.startswith('File Creation') or r.get('Test Issue')=='Y':continue
                name=r.get('Security Name','')
                if re.search(r'\b(warrants?|units?|rights?)\b',name,re.I): continue
                s=s.replace('.','-')
                try: normalize(s)
                except InputError:continue
                rows.append((s,name,'US','USD','ETF' if r.get('ETF')=='Y' else '주식',label,time.time()))
                count+=1
            if not count: raise ValueError('empty list')
            completed.append(label)
        except Exception:
            errors.append(f'{label}: 종목 목록을 가져오지 못했습니다. 네트워크 또는 제공처 상태를 확인해 주세요.')
    try:
        import FinanceDataReader as fdr
    except ImportError:
        errors.append('한국 전체 목록: finance-datareader 설치가 필요합니다. requirements.txt를 설치해 주세요.')
        fdr=None
    if fdr:
        for source in ('KRX','ETF/KR'):
            try:
                frame=fdr.StockListing(source)
                count=0
                for r in frame.to_dict('records'):
                    s=str(r.get('Code',r.get('Symbol',''))).zfill(6)
                    if not re.fullmatch(r'\d{6}',s):continue
                    suffix='.KQ' if str(r.get('Market','')).upper()=='KOSDAQ' else '.KS'
                    rows.append((s+suffix,str(r.get('Name',s)),'KR','KRW','ETF' if source=='ETF/KR' else '주식',source,time.time()))
                    count+=1
                if not count: raise ValueError('empty list')
                completed.append(source)
            except Exception:
                errors.append(f'{source}: 종목 목록 수집에 실패했습니다.')
    with LOCK, connection() as con:
        # Refresh each successfully fetched source atomically, retaining failed sources.
        for source in completed:
            con.execute('DELETE FROM instruments WHERE source=?',(source,))
        con.executemany('INSERT OR REPLACE INTO instruments VALUES(?,?,?,?,?,?,?)',rows)
        status={'updated':datetime.now(timezone.utc).isoformat(),'loaded':len(rows),'sources':completed,'errors':errors,
                'complete':False,'coverageNote':'수집 성공과 전체 상장 범위의 완전성 검증은 별개입니다. 장외·상장폐지 종목 제외.'}
        con.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',('catalog',json.dumps(status,ensure_ascii=False)))
    return status


def search(q='',market='',mode='live'):
    q=q.strip()[:100]
    if mode!='live':raise InputError('실제 데이터 분석만 지원합니다.')
    escaped=q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
    with connection() as con:
        rows=con.execute("SELECT * FROM instruments WHERE (name LIKE ? ESCAPE '\\' OR symbol LIKE ? ESCAPE '\\') AND (?='' OR market=?) ORDER BY CASE WHEN symbol=? THEN 0 ELSE 1 END,source='shortcut' DESC,name LIMIT 40",('%'+escaped+'%','%'+escaped+'%',market,market,q.upper())).fetchall()
    result=[dict(x) for x in rows]
    # No whitelist: direct tickers are accepted even before full catalogue sync.
    if q and re.fullmatch(r'(?:\d{6}(?:\.(?:KS|KQ))?|[A-Za-z][A-Za-z0-9.\-]{0,14})',q):
        s=normalize(q)
        if not any(x['symbol']==s for x in result):
            x=instrument(s)
            if not market or x['market']==market:result.append(x)
        if re.fullmatch(r'\d{6}',q) and not any(x['symbol']==q+'.KQ' for x in result):
            result.append(instrument(q+'.KQ'))
    return {'items':result,'notice':'전체 목록 미동기화 상태에서는 빠른 선택·코드 직접 조회를 이용할 수 있습니다. 한국 코스닥은 .KQ를 선택하세요.'}


def bar_time(d,market):
    tz=ZoneInfo('Asia/Seoul' if market=='KR' else 'America/New_York')
    hour,minute=(15,30) if market=='KR' else (16,0)
    # Conservative publication convention: regular close + 1 minute.
    return int(datetime(d.year,d.month,d.day,hour,minute,tzinfo=tz).timestamp())+60


def get_series(symbol,start,end):
    symbol=normalize(symbol)
    key=f'{symbol}:{start}:{end}:total-return-v1'
    with connection() as con:
        uploaded=con.execute('SELECT payload FROM datasets WHERE key=?',('upload:'+symbol,)).fetchone()
        cached=con.execute('SELECT payload,updated FROM datasets WHERE key=?',(key,)).fetchone()
    if uploaded:return json.loads(uploaded[0])
    if cached and time.time()-cached['updated']<86400:return json.loads(cached['payload'])
    meta=instrument(symbol) if symbol!='KRW=X' else {'symbol':symbol,'name':'USD/KRW','currency':'KRW','market':'FX','type':'환율'}
    try:
        import yfinance as yf
        history=yf.Ticker(symbol).history(start=(start-timedelta(days=14)).isoformat(),
                    end=(end+timedelta(days=2)).isoformat(),interval='1d',auto_adjust=False,actions=True,timeout=12,raise_errors=True)
        if history.empty:raise DataError('가격 데이터가 없습니다. 코드와 상장 기간을 확인해 주세요.',symbol)
        col='Close' if symbol=='KRW=X' else 'Adj Close'
        if col not in history:raise DataError('배당·분할 조정 가격이 없어 총수익 모형으로 계산할 수 없습니다.',symbol)
        bars=[]
        for index,row in history.iterrows():
            d=index.date()
            p=float(row[col])
            if not math.isfinite(p) or p<=0:raise DataError('유효하지 않은 가격이 있습니다.',symbol)
            ts=timestamp(d+timedelta(days=1)) if symbol=='KRW=X' else bar_time(d,meta['market'])
            bars.append({'ts':ts,'date':d.isoformat(),'price':p})
        result={**meta,'bars':bars,'source':'Yahoo Finance · yfinance','adjustment':'fx' if symbol=='KRW=X' else 'total_return',
                'version':hashlib.sha256(json.dumps(bars).encode()).hexdigest()[:12],
                'fetchedAt':datetime.now(timezone.utc).isoformat()}
        with LOCK,connection() as con:
            con.execute('INSERT OR REPLACE INTO datasets VALUES(?,?,?,?)',(key,symbol,json.dumps(result,ensure_ascii=False),time.time()))
        return result
    except DataError:raise
    except ImportError:
        raise DataError('실제 데이터 조회에는 yfinance 설치가 필요합니다. CSV 업로드도 사용할 수 있습니다.',symbol,'일시적 조회 실패')
    except Exception:
        if cached:
            result=json.loads(cached['payload']);result['stale']=True;return result
        raise DataError('외부 데이터에 연결하지 못했습니다. 네트워크·제공처 상태를 확인하거나 CSV를 업로드해 주세요. 샘플 값으로 대체하지 않았습니다.',symbol,'일시적 조회 실패')


def validate_series(series,start,end):
    bars=series['bars'];s=series['symbol']
    if len(bars)<2:raise DataError('가격 관측치가 부족합니다.',s)
    before=[b for b in bars if b['ts']<=timestamp(start)]
    inside=[b for b in bars if timestamp(start)<b['ts']<timestamp(end+timedelta(days=1))]
    available={'start':bars[0]['date'],'end':bars[-1]['date']}
    if not before or before[-1]['ts']<timestamp(start)-7*86400 or not inside or inside[-1]['ts']<timestamp(end)-7*86400:
        raise DataError(f'{s}: 요청한 기간을 충분히 덮는 데이터가 없습니다. 데이터 범위는 {available["start"]}~{available["end"]}입니다.',s,'기간 제한',available)
    for a,b in zip(inside,inside[1:]):
        if b['ts']-a['ts']>8*86400:
            raise DataError(f'{s}: 8일을 넘는 내부 공백이 있어 거래정지·휴장·누락 여부를 확인해야 합니다.',s)
    return {'symbol':s,'name':series['name'],'status':'계산 가능','available':available,
            'source':series['source'],'version':series['version'],'fetchedAt':series['fetchedAt'],'stale':series.get('stale',False)}


def import_csv(text):
    if not isinstance(text,str) or len(text)>8_000_000:raise InputError('CSV는 8MB 이하로 업로드해 주세요.')
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    required={'date','symbol','name','market','currency','adjusted_close'}
    if not required.issubset(reader.fieldnames or []):
        raise InputError('CSV 열이 필요합니다: date,symbol,name,market,currency,adjusted_close')
    groups={};seen=set()
    for lineno,r in enumerate(reader,2):
        if lineno>100001:raise InputError('CSV는 최대 100,000행까지 지원합니다.')
        s=normalize(r['symbol'])
        try:
            d=date.fromisoformat(r['date']);p=float(r['adjusted_close'])
        except (ValueError,TypeError):raise InputError(f'{lineno}행의 날짜·가격을 확인해 주세요.')
        market=r['market'].upper();currency=r['currency'].upper()
        if (s=='KRW=X' and (market!='FX' or currency!='KRW')) or (s!='KRW=X' and (market,currency) not in [('KR','KRW'),('US','USD')]):
            raise InputError(f'{lineno}행의 시장·통화 조합이 올바르지 않습니다.')
        if not math.isfinite(p) or p<=0 or d>date.today():raise InputError(f'{lineno}행의 날짜·가격이 유효하지 않습니다.')
        if (s,d) in seen:raise InputError(f'{lineno}행에 종목·날짜가 중복됩니다.')
        seen.add((s,d))
        item=groups.setdefault(s,{'symbol':s,'name':r['name'][:120] or s,'market':market,'currency':currency,'type':r.get('type','CSV'),
                                 'source':'사용자 CSV · 조정 방식 사용자 확인','adjustment':'fx' if s=='KRW=X' else 'total_return',
                                 'bars':[],'fetchedAt':datetime.now(timezone.utc).isoformat()})
        if (item['market'],item['currency'])!=(market,currency):raise InputError('같은 종목의 통화·시장이 일관되지 않습니다.')
        ts=timestamp(d+timedelta(days=1)) if market=='FX' else bar_time(d,market)
        item['bars'].append({'ts':ts,'date':d.isoformat(),'price':p})
    if not groups:raise InputError('CSV에 데이터가 없습니다.')
    for item in groups.values():
        item['bars'].sort(key=lambda x:x['ts'])
        if len(item['bars'])<2:raise InputError('종목마다 최소 2일의 데이터가 필요합니다.')
        item['version']=hashlib.sha256(json.dumps(item['bars']).encode()).hexdigest()[:12]
    with LOCK,connection() as con:
        for s,item in groups.items():
            con.execute('INSERT OR REPLACE INTO datasets VALUES(?,?,?,?)',('upload:'+s,s,json.dumps(item,ensure_ascii=False),time.time()))
            if s!='KRW=X':con.execute('INSERT OR REPLACE INTO instruments VALUES(?,?,?,?,?,?,?)',(s,item['name'],item['market'],item['currency'],item['type'],'CSV',time.time()))
    return {'symbols':list(groups),'rows':len(seen)}
