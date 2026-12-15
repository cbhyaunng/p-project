"""Bounded point-in-time inputs for independent weekly decisions."""
import json
import math
import re
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

import evidence_collection as sources
from backtest_types import InputError

KINDS = ('fundamentals', 'macro', 'news')
MARKETS = {'^TNX':'미국 10년물 금리(%)', '^VIX':'VIX', 'CL=F':'WTI 선물(USD)', 'KRW=X':'원/달러'}
FRED = {'CPIAUCSL':'미국 CPI(지수)', 'UNRATE':'미국 실업률(%)', 'GDPC1':'미국 실질 GDP(십억 연쇄달러)',
        'DFF':'미국 실효 연방기금금리(%)'}


def options(raw):
    selected = raw.get('sources', [])
    if not isinstance(selected, list) or any(k not in KINDS for k in selected) or len(set(selected)) != len(selected):
        raise InputError('AI 참고 자료 선택을 확인하세요.')
    return [k for k in KINDS if k in selected]


def macro_history(start, end, progress, warnings):
    import yfinance as yf
    history = {}
    for ticker, label in MARKETS.items():
        progress('data', label+' 시세 확인 중')
        try:
            bars = yf.Ticker(ticker).history(start=str(start-timedelta(days=12)), end=str(end),
                                             auto_adjust=False, timeout=10, raise_errors=True)
            values = [(i.date(), float(v)) for i,v in bars['Close'].items() if math.isfinite(float(v))]
            # Use the previous fully elapsed UTC day, including for futures and FX.
            history[label] = [(d, d+timedelta(days=1), date.max, v, 'Yahoo Finance '+ticker, 8) for d,v in values]
            if not values:
                warnings.append(label+' 시세 없음')
        except Exception:
            warnings.append(label+' 시세 조회 실패')
    if not sources.key('FRED_API_KEY'):
        warnings.append('FRED_API_KEY 미설정 · 미국 CPI, 실업률, 실질 GDP, 실효 연방기금금리는 제외했습니다.')
        return history
    client = sources.Client()
    for series, label in FRED.items():
        progress('data', label+' 과거 발표치 확인 중')
        try:
            first = str(start-timedelta(days=370))
            rows = client.get('FRED','fred/series/observations',dict(series_id=series, file_type='json',
                realtime_start=first, realtime_end=str(end), observation_start=first, observation_end=str(end),
                output_type=1))['observations']
            history[label] = []
            for row in rows:
                if row['value']=='.' or not math.isfinite(float(row['value'])):
                    continue
                # At UTC midnight the preceding US calendar day is still in progress.
                obs, since, until = [date.fromisoformat(row[k]) for k in ('date','realtime_start','realtime_end')]
                history[label].append((obs, since+timedelta(days=2), min(until,date(9999,12,29))+timedelta(days=2),
                    float(row['value']), 'FRED '+series, 180 if series=='GDPC1' else 10 if series=='DFF' else 95))
            if not history[label]:
                warnings.append(label+' 발표 자료 없음')
        except Exception:
            warnings.append(label+' 과거 발표치 조회 실패')
    return history


def macro_at(history, day):
    result = {}
    for label, rows in history.items():
        eligible = [r for r in rows if r[1]<=day<=r[2] and 0<=(day-r[0]).days<=r[5]]
        if eligible:
            obs, since, _, value, provider, _ = max(eligible, key=lambda r:r[:2])
            result[label] = dict(value=round(value,5), observation=str(obs), available=str(since), source=provider)
    return result


def filing(rows):
    """Combine sections of a single accession without mixing filings or periods."""
    first = rows[0]
    items = []
    for row in rows:
        if row['url']!=first['url'] or row['publishedAt']!=first['publishedAt']:
            continue
        try:
            item = json.loads(row['text'])
        except ValueError:
            continue
        if not isinstance(item,dict):
            continue
        if 'periods' in item or item.get('source')=='DART':
            return item
        for a in item.get('accounts',[]):
            if not isinstance(a,dict):
                continue
            label = str(a.get('account_nm') or a.get('label') or a.get('concept') or '')
            if not re.search('매출|영업이익|순이익|자산총계|부채총계|자본총계|주당순이익|영업활동현금|revenue|net income|operating income|total assets|total liabilities|equity|earnings per share|operating activities',label,re.I):
                continue
            value = a.get('thstrm_amount', a.get('value'))
            if value in (None,'','-'):
                continue
            entry = [label[:90],str(value)[:40],str(a.get('currency') or a.get('unit') or '')[:16],
                     str(a.get('thstrm_nm') or item.get('endDate') or '')[:40]]
            if entry not in items:
                items.append(entry)
    return dict(accounts=items[:10]) if items else None


def documents_at(docs, symbols, kinds, day):
    cutoff = datetime.combine(day,datetime.min.time(),timezone.utc)
    groups = {}
    for row in docs:
        kind = row['type']
        if kind not in kinds or row['symbol'] not in symbols:
            continue
        age = cutoff-datetime.fromisoformat(row['publishedAt'])
        if timedelta(0)<=age<timedelta(days=7 if kind=='news' else 180):
            groups.setdefault((kind,row['symbol']),[]).append(row)
    result = {}
    for (kind,symbol), rows in groups.items():
        rows.sort(key=lambda r:r['publishedAt'],reverse=True)
        if kind=='fundamentals':
            facts = filing(rows)
            if facts:
                result.setdefault(kind,{})[symbol] = dict(publishedAt=rows[0]['publishedAt'],
                    source=urlsplit(rows[0]['url']).hostname, facts=facts)
        else:
            articles = []
            seen = set()
            for row in rows:
                title = ' '.join(row['text'].splitlines()[0].split())[:200]
                key = re.sub(r'^\[.*?\]\s*','',title).casefold()
                if not key or key in seen:
                    continue
                seen.add(key)
                articles.append(dict(publishedAt=row['publishedAt'],source=urlsplit(row['url']).hostname,title=title))
                if len(articles)==(5 if symbol=='MARKET' else 3):
                    break
            if articles:
                result.setdefault(kind,{})[symbol] = articles
    return result


# Only bounded public inputs are cached. No account, prompt or AI response.
# One analysis job runs at a time. Reuse a completed series across source combinations.
_recent = {}


def cached(key, loader):
    now = time.monotonic()
    if key in _recent and now-_recent[key][0]<3600:
        return _recent[key][1]
    value = loader()
    if (isinstance(value,dict) and not value.get('documents')) or (isinstance(value,tuple) and not value[0]):
        return value
    if len(_recent)>=12:
        _recent.pop(next(iter(_recent)))
    _recent[key] = (now,value)
    return value


def collect(cfg, dates, series, owner, progress):
    kinds = cfg['sources']
    symbols = cfg['symbols']
    start, end = dates[0], dates[-1]
    warnings, docs = [], []
    types = [k for k in kinds if k!='macro']
    for kind in types:
        for i in range(0,len(symbols),5):
            group = symbols[i:i+5]
            names={s:series[s].get('name') for s in group}
            cache_key=(owner,tuple(names.items()),cfg['start'],cfg['end'],kind)
            bundle = cached(cache_key,lambda: sources.run(dict(start=cfg['start'],end=cfg['end'],symbols=group,
                            capital=cfg['capital'],types=[kind],cadence='weekly'),progress,owner,names=names,weekly_inputs=True))
            docs.extend(bundle['documents'])
            warnings.extend(bundle['warnings'])
            for item in bundle['coverage']:
                if item['issue']:
                    warnings.append(f"{item['symbol']} · {item['source']} · {item['issue']}")
    if 'news' in kinds:
        try:
            lower = datetime.combine(start-timedelta(days=7),datetime.min.time(),timezone.utc)
            upper = datetime.combine(end,datetime.min.time(),timezone.utc)
            docs.extend(sources.historical_news(sources.Client(),'MARKET','stock market',lower,upper,1500,progress))
        except Exception:
            warnings.append('시장 전체 뉴스 조회 실패')
    history = {}
    if 'macro' in kinds:
        def fetch_macro():
            issues=[]
            return macro_history(start,end,progress,issues),issues
        history,issues=cached((owner,'macro',start,end,bool(sources.key('FRED_API_KEY'))),fetch_macro)
        warnings.extend(issues)
    weekly = {}
    for day in dates:
        info = documents_at(docs,[*symbols,'MARKET'],kinds,day)
        macro = macro_at(history,day)
        if macro:
            info['macro'] = macro
        weekly[str(day)] = info
    return dict(weekly=weekly,warnings=list(dict.fromkeys(warnings)))
