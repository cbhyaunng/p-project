"""Explicit, bounded evidence collection. Never calls AI or uses current ratios."""
from email.utils import parsedate_to_datetime
import io
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import data_service as data
import experiment_lab as lab
import openai_ai
import public_filings
from backtest_types import InputError

UTC = timezone.utc
ENV_FILE = Path(__file__).resolve().parent / '.env'
MAX_REQUESTS = 90


def key(name):
    value = os.environ.get(name, '').strip()
    if not value:
        try:
            for line in ENV_FILE.read_text().splitlines():
                k, sep, v = line.partition('=')
                if sep and k.strip() == name:
                    value = v.strip().strip('\"\'')
        except OSError:
            pass
    if value and (not value.isascii() or any(c.isspace() or ord(c)<33 for c in value)):
        raise InputError(f'{name} 형식을 확인하세요.')
    return value


def validate(raw):
    cfg = lab.validate({**raw, 'documents': [], 'repeats': 1,
                        'cells': [{'data': 'price', 'length': 'short'}]})
    if 'resumeId' in cfg:
        raise InputError('수집할 종목과 기간을 선택하세요.')
    kinds = raw.get('types', ['news', 'fundamentals'])
    if not isinstance(kinds, list) or not kinds or any(k not in ('news', 'fundamentals') for k in kinds):
        raise InputError('수집할 자료 유형을 선택하세요.')
    cfg['types'] = list(dict.fromkeys(kinds))
    return cfg


class ProviderError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ProviderError('제공처 리디렉션을 차단했습니다.')


class Client:
    def __init__(self):
        self.count = 0
        self.last = 0

    def get(self, provider, path, params, binary=False):
        if self.count >= MAX_REQUESTS:
            raise ProviderError('요청 상한에 도달해 일부 기간 수집을 생략했습니다. 기간·종목 수를 줄여 주세요.')
        base = {'FRED':'https://api.stlouisfed.org/', 'SEC': 'https://data.sec.gov/', 'DART':'https://dart.fss.or.kr/', 'Google News': 'https://news.google.com/rss/', 'Finnhub': 'https://finnhub.io/api/v1/', 'OpenDART': 'https://opendart.fss.or.kr/api/'}[provider]
        headers = {'User-Agent': 'Finvestige/1.0', 'Accept': 'application/json'}
        params = dict(params)
        if provider == 'FRED':
            params['api_key'] = key('FRED_API_KEY')
        elif provider == 'Finnhub':
            headers['X-Finnhub-Token'] = key('FINNHUB_API_KEY')
        elif provider == 'Google News':
            headers['Accept'] = 'application/rss+xml, application/xml'
        elif provider == 'OpenDART':
            params['crtfc_key'] = key('DART_API_KEY')
        time.sleep(max(0, 1.05 - (time.monotonic()-self.last)))
        self.count += 1
        self.last = time.monotonic()
        try:
            req = urllib.request.Request(base+path+('?' + urllib.parse.urlencode(params,doseq=True) if params else ''), headers=headers)
            opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=openai_ai.tls_context()))
            with opener.open(req, timeout=20) as response:
                body = response.read(20_000_001)
            if len(body)>20_000_000:
                raise ProviderError('제공처 응답이 너무 큽니다. 기간을 줄여 주세요.')
            if binary:
                return body
            result = json.loads(body)
            if provider == 'OpenDART':
                status = result.get('status')
                if status == '013':return {'list': []}
                if status in ('010','011'):raise ProviderError('OpenDART 인증키가 등록되지 않았거나 사용할 수 없습니다.')
                if status == '020':raise ProviderError('OpenDART 일일 요청 한도를 초과했습니다. 잠시 후 다시 시도하세요.')
                if status != '000':raise ProviderError('OpenDART 인증·조회 한도·응답 상태를 확인하세요.')
            elif isinstance(result, dict) and result.get('error'):
                raise ProviderError(f'{provider} 이용 권한·조회 한도를 확인하세요.')
            return result
        except ProviderError:
            raise
        except urllib.error.HTTPError as e:
            code = e.code
            e.close()
            if code in (401, 403):
                raise ProviderError(f'{provider} 인증 또는 요금제·이용 권한을 확인하세요 (HTTP {code}).') from None
            if code == 429:
                raise ProviderError(f'{provider} 조회 한도를 초과했습니다 (HTTP 429). 잠시 후 다시 시도하세요.') from None
            raise ProviderError(f'{provider} 요청이 거절되었습니다 (HTTP {code}). 키·이용 권한·한도를 확인하세요.') from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                raise ProviderError('HTTPS 인증서 검증에 실패했습니다. certifi 업데이트와 네트워크 인증서를 확인하세요.') from None
            if isinstance(e.reason, TimeoutError):
                raise ProviderError(f'{provider} 응답 시간이 초과됐습니다. 잠시 후 다시 시도하세요.') from None
            raise ProviderError(f'{provider} 수집에 실패했습니다. 키·이용 권한·한도·네트워크를 확인하세요.') from None
        except TimeoutError:
            raise ProviderError(f'{provider} 응답 시간이 초과됐습니다. 잠시 후 다시 시도하세요.') from None
        except Exception:
            # Never expose URLs containing credentials or upstream error bodies.
            raise ProviderError(f'{provider} 수집에 실패했습니다. 키·이용 권한·한도·네트워크를 확인하세요.') from None


def publication(value, zone='America/New_York'):
    """Unzoned filing timestamps are conservatively available next local day."""
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if dt.tzinfo is None:
        dt = datetime.combine(dt.date()+timedelta(days=1), datetime.min.time(), ZoneInfo(zone))
    return dt.astimezone(UTC)


def news_rows(rows, symbol, yahoo=False):
    for row in rows:
        try:
            r = (row.get('content') or row) if yahoo else row
            if yahoo:
                ts = r.get('pubDate') or r.get('providerPublishTime') or row.get('providerPublishTime')
                published = datetime.fromtimestamp(ts, UTC) if isinstance(ts, (int,float)) else datetime.fromisoformat(ts.replace('Z','+00:00'))
                if published.tzinfo is None:continue
                url = (r.get('canonicalUrl') or {}).get('url') or r.get('link') or row.get('link')
                text = '\n'.join(str(r.get(k) or '') for k in ('title','summary','description')).strip()
            else:
                published = datetime.fromtimestamp(row['datetime'], UTC)
                url = row['url']
                text = '\n'.join(str(row.get(k) or '') for k in ('headline','summary')).strip()
            yield dict(symbol=symbol, type='news', publishedAt=published.isoformat(), url=url, text=text[:12000])
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError, OSError):
            continue


def search_name(symbol, name=None):
    if not name or name == symbol:
        name = data.instrument(symbol)['name']
    if symbol.endswith(('.KS','.KQ')):
        return name if name != symbol else ''
    name = re.split(r'\s+(?:-|·)\s+', name)[0].strip()
    name = re.sub(r',?\s+(?:Inc\.?|Corp\.?|Corporation|Company|Ltd\.?|plc|Co\.?)$', '', name, flags=re.I)
    return name if name and name != symbol else (symbol if len(symbol)>=3 else '')


def headlines(body, symbol, name, lower, upper):
    """Use only publisher-labelled RSS headlines, never generated article bodies."""
    if b'<!DOCTYPE' in body.upper():
        raise ProviderError('뉴스 피드 형식이 올바르지 않습니다.')
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise ProviderError('과거 뉴스 피드를 읽지 못했습니다.') from None
    for item in root.findall('./channel/item'):
        title = (item.findtext('title') or '').strip()
        source = (item.findtext('source') or '').strip()
        link = (item.findtext('link') or '').strip()
        try:
            published = parsedate_to_datetime(item.findtext('pubDate') or '')
            if not published.tzinfo or not lower <= published <= upper:
                continue
            if not source or not link.startswith('https://news.google.com/'):
                continue
            title = title.removesuffix(' - ' + source)
            if symbol.endswith(('.KS','.KQ')):
                if name.replace(' ', '').casefold() not in title.replace(' ', '').casefold():
                    continue
            elif not any(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',title,re.I) for term in (name,symbol) if len(term)>=2):
                continue
            yield dict(symbol=symbol, type='news', publishedAt=published.astimezone(UTC).isoformat(),
                       url=link, text=f'[{source[:100]}] {title[:600]}')
        except (ValueError, TypeError, OverflowError):
            continue


def cached_feed(client,query,kr,locale):
    # Only cache public article feeds. Never cache tokens, account data or AI output.
    key = (query,kr,int(time.time()//3600))
    cached = _feeds.get(key)
    if cached is not None:
        return cached
    body = client.get('Google News','search',dict(q=query,**locale),binary=True)
    if len(body)<=500_000 and b'<item>' in body:
        if len(_feeds)>=48:
            _feeds.pop(next(iter(_feeds)),None)
        _feeds[key]=body
    return body


_feeds = {}


def historical_news(client, symbol, name, lower, upper, slots, progress):
    name = search_name(symbol,name)
    if not name:
        raise ProviderError('종목명을 확인하지 못했습니다.')
    kr = symbol.endswith(('.KS','.KQ'))
    locale = dict(hl='ko',gl='KR',ceid='KR:ko') if kr else dict(hl='en-US',gl='US',ceid='US:en')
    span = (upper.date()-lower.date()).days + 1
    windows = min(12, (span+89)//90)
    width = (span+windows-1)//windows
    seen = set()
    # Prioritize the weeks immediately preceding the first decision. A later
    # rate limit must not make a short experiment depend on its oldest window.
    order = list(range(windows))
    if windows > 1:
        first = min(windows-1, 179//width)
        order.remove(first)
        order.insert(0, first)
    for count,index in enumerate(order,1):
        start = lower + timedelta(days=index*width)
        if start > upper:
            break
        end = min(upper, start+timedelta(days=width)-timedelta(seconds=1))
        progress('collect', f'{name} · 과거 뉴스 조회 {count}/{windows}')
        term = f'"{name}"' if kr or symbol=='MARKET' else f'"{name}" stock'
        query = f'{term} after:{start.date()-timedelta(days=1)} before:{end.date()+timedelta(days=2)}'
        body = cached_feed(client,query,kr,locale)
        rows = sorted(headlines(body, symbol, name, start, end), key=lambda r:r['publishedAt'])
        per_window = max(1, slots//windows)
        # Keep the earliest available headline in each time bucket.
        bucket_seconds = max(1, ((end-start).total_seconds()+1)/per_window)
        buckets = set()
        for row in rows:
            bucket = int((datetime.fromisoformat(row['publishedAt'])-start).total_seconds()/bucket_seconds)
            if bucket in buckets or row['url'] in seen:
                continue
            seen.add(row['url'])
            buckets.add(bucket)
            yield row


def us_financials(client, symbol):
    # from/to would filter accounting period end, NOT publication date.
    for freq in ('annual','quarterly'):
        result = client.get('Finnhub', 'stock/financials-reported', {'symbol':symbol,'freq':freq})
        for row in result.get('data', []):
            try:
                published = publication(row.get('acceptedDate') or row['filedDate'])
                accession = row['accessNumber'];cik = str(int(row.get('cik') or result['cik']))
                if not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession):continue
                report = row.get('report')
                if not isinstance(report, dict) or not any(report.values()):continue
                meta = {k:row.get(k) for k in ('form','year','quarter','startDate','endDate','filedDate','acceptedDate')}
                # Preserve labels, units and period metadata; split without cutting JSON.
                for section, accounts in report.items():
                    if not isinstance(accounts, list):continue
                    for i in range(0,len(accounts),15):
                        text = json.dumps({'source':'Finnhub as reported','publicationPolicy':'시간대 미표기 공시는 뉴욕 다음날부터 사용',**meta,'section':section,'accounts':accounts[i:i+15]},ensure_ascii=False)
                        if len(text)>30000:continue
                        yield dict(symbol=symbol,type='fundamentals',publishedAt=published.isoformat(),
                                   url=f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-", "")}/{accession}-index.html',text=text)
            except (KeyError,TypeError,ValueError,OverflowError):
                continue


def dart_codes(client):
    body = client.get('OpenDART','corpCode.xml',{},binary=True)
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            entry = archive.getinfo('CORPCODE.xml')
            if entry.file_size>60_000_000:raise ValueError()
            xml = archive.read(entry)
        if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper():raise ValueError()
        root = ET.fromstring(xml)
        return {r.findtext('stock_code','').strip():r.findtext('corp_code','').strip() for r in root.findall('list') if r.findtext('stock_code','').strip()}
    except Exception:
        raise ProviderError('OpenDART 기업 코드 응답을 확인하지 못했습니다.') from None


def kr_financials(client, symbol, corp, lower, upper):
    # Match returned financial figures to the actual receipt. Never backdate a correction.
    receipts = {}
    page = 1
    while True:
        listing = client.get('OpenDART','list.json',dict(corp_code=corp,bgn_de=lower.strftime('%Y%m%d'),end_de=upper.strftime('%Y%m%d'),pblntf_ty='A',page_count=100,page_no=page))
        for r in listing.get('list',[]):
            receipts[r['rcept_no']] = r['rcept_dt']
        if page>=int(listing.get('total_page',1)):break
        page+=1
    for year in range(lower.year-1,upper.year+1):
        for report in ('11011','11013','11012','11014'):
            for division in ('CFS','OFS'):
                result = client.get('OpenDART','fnlttSinglAcntAll.json',dict(corp_code=corp,bsns_year=year,reprt_code=report,fs_div=division))
                rows = result.get('list',[])
                if not rows:continue
                groups = {}
                for row in rows:
                    receipt = row.get('rcept_no')
                    if receipt not in receipts or not re.fullmatch(r'\d{14}',receipt):continue
                    groups.setdefault(receipt,[]).append(row)
                for receipt, accounts in groups.items():
                    try:
                        day = datetime.strptime(receipts[receipt],'%Y%m%d').date()
                        published = publication(str(day),'Asia/Seoul')
                    except (TypeError,ValueError):continue
                    fields = ('bsns_year','reprt_code','sj_nm','account_nm','account_detail','thstrm_nm','thstrm_amount','thstrm_add_amount','frmtrm_nm','frmtrm_amount','frmtrm_q_nm','frmtrm_q_amount','currency')
                    for i in range(0,len(accounts),15):
                        text = json.dumps({'source':'OpenDART','fs_div':division,'publicationPolicy':'공시 접수일 다음날 한국시간부터 사용',
                                           'accounts':[{k:row.get(k) for k in fields} for row in accounts[i:i+15]]},ensure_ascii=False)
                        yield dict(symbol=symbol,type='fundamentals',publishedAt=published.isoformat(),url='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+receipt,text=text)
                # Prefer consolidated, fallback to separate only when no consolidated rows.
                break


def public_reports(client,symbol,lower,upper):
    fetch = public_filings.dart_reports if symbol.endswith(('.KS','.KQ')) else public_filings.sec_reports
    yield from fetch(client,symbol,lower,upper,publication)


def run(raw, progress=lambda *a:None, owner_id=None, *, names=None, weekly_inputs=False):
    if not owner_id:raise InputError('로그인 후 자료를 수집하세요.')
    cfg=validate(raw);client=Client();docs=[];seen=set();warnings=[];total=0;skipped=0
    lower=datetime.combine(date.fromisoformat(cfg['start'])-timedelta(days=180),datetime.min.time(),UTC)
    upper=datetime.combine(date.fromisoformat(cfg['end']),datetime.min.time(),UTC)
    if weekly_inputs and cfg['types']==['news']:
        lower+=timedelta(days=173)
    korean = [s.endswith(('.KS','.KQ')) for s in cfg['symbols']]
    finnhub = key('FINNHUB_API_KEY') if not all(korean) else ''
    dart = key('DART_API_KEY') if any(korean) and 'fundamentals' in cfg['types'] else ''
    codes=None
    slots=1000//(len(cfg['symbols'])*len(cfg['types']))
    bytes_per_group=2_000_000//(len(cfg['symbols'])*len(cfg['types']))
    group_count=0;group_bytes=0
    def collect(rows):
        nonlocal total,skipped,group_count,group_bytes
        for row in rows:
            try:
                item=lab.validate_documents([row],cfg['symbols'])[0]
                ts=datetime.fromisoformat(item['publishedAt'])
                if not lower<=ts<=upper:continue
            except (InputError,ValueError,IndexError):
                skipped+=1;continue
            if item['id'] in seen:continue
            size=len(item['text'].encode())
            if group_count>=slots or group_bytes+size>bytes_per_group:
                raise ProviderError('종목·유형별 자료 상한에 도달했습니다. 일부 자료만 반환합니다. 기간을 줄여 주세요.')
            total+=size;group_count+=1;group_bytes+=size;seen.add(item['id']);docs.append(item)
    providers = {}
    issues = {}
    for symbol in cfg['symbols']:
        kr=symbol.endswith(('.KS','.KQ'))
        for kind in cfg['types']:
            group_count=0;group_bytes=0
            progress('collect',f'{symbol} · {"뉴스" if kind=="news" else "재무·공시"} 수집 중')
            providers[symbol,kind] = 'OpenDART' if kr else 'Finnhub'
            try:
                if kind=='news':
                    if finnhub and not kr:
                        try:
                            cursor=lower.date()
                            per_window=max(1,slots//(((upper.date()-lower.date()).days//31)+1))
                            sampled=False
                            while cursor<=upper.date():
                                end=min(cursor+timedelta(days=30),upper.date())
                                rows=client.get('Finnhub','company-news',{'symbol':symbol,'from':str(cursor),'to':str(end)})
                                if not isinstance(rows,list):raise ProviderError('Finnhub 뉴스 응답 형식을 확인하지 못했습니다.')
                                rows=sorted(list(news_rows(rows,symbol)),key=lambda r:r['publishedAt'])
                                if len(rows)>per_window:
                                    sampled=True
                                    if weekly_inputs:
                                        # Later headlines must not determine earlier sampling offsets.
                                        buckets={}
                                        for article in rows:
                                            stamp=datetime.fromisoformat(article['publishedAt'])
                                            bucket=(stamp.date()-cursor).days*86400+stamp.hour*3600+stamp.minute*60+stamp.second
                                            buckets.setdefault(bucket*per_window//(31*86400),article)
                                        rows=list(buckets.values())
                                    else:
                                        rows=[rows[i*len(rows)//per_window] for i in range(per_window)]
                                collect(rows);cursor=end+timedelta(days=1)
                            if sampled:warnings.append(f'{symbol}: 자료 상한을 맞추기 위해 31일 구간별 최대 {per_window}개 기사를 시간 순서에서 균등 간격으로 선택했습니다.')
                            warnings.append(f'{symbol}: Finnhub 뉴스 보유 기간·요금제·응답 제한에 따라 누락이 있을 수 있습니다.')
                        except ProviderError as exc:
                            warnings.append(f'{symbol}: {exc}')
                            if group_count:issues[symbol,kind]='일부 수집'
                    if not group_count:
                        try:
                            collect(historical_news(client,symbol,(names or {}).get(symbol),lower,upper,slots,progress))
                        except ProviderError as exc:
                            warnings.append(f'{symbol}: {exc}')
                            if '429' in str(exc):
                                issues[symbol,kind]='뉴스 조회 한도 도달'
                            elif group_count:
                                issues[symbol,kind]='일부 수집'
                        if group_count:
                            providers[symbol,kind]='Google News · 기사 제목'
                            continue
                        providers[symbol,kind]='Yahoo Finance · 최근 뉴스'
                        import yfinance as yf
                        try:rows=yf.Ticker(symbol).get_news(count=100)
                        except Exception:raise ProviderError('최근 뉴스 조회에 실패했습니다.') from None
                        collect(news_rows(rows,symbol,yahoo=True))
                        warnings.append(f'{symbol}: 최근 Yahoo 뉴스만 조회했습니다. 과거 전체 기사 수집은 지원하지 않습니다.')
                        if not group_count:issues.setdefault((symbol,kind),'해당 기간 기사 없음')
                else:
                    try:
                        if kr and dart:
                            if codes is None:codes=dart_codes(client)
                            corp=codes.get(symbol.split('.')[0])
                            if corp:collect(kr_financials(client,symbol,corp,lower,upper))
                        elif not kr and finnhub:
                            collect(us_financials(client,symbol))
                    except ProviderError as exc:
                        warnings.append(f'{symbol}: {exc}')
                        if group_count:issues[symbol,kind]='일부 수집'
                    if group_count:continue
                    providers[symbol,kind]='DART · 요약재무정보' if kr else 'SEC EDGAR · XBRL'
                    collect(public_reports(client,symbol,lower,upper))
                if not group_count:
                    issues.setdefault((symbol,kind),'기간 내 자료 없음')
            except ProviderError as e:
                issues[symbol,kind] = ('연동 설정 필요' if 'API_KEY' in str(e)
                                       else '일부 수집' if group_count else '조회 실패')
                warnings.append(f'{symbol} · {kind}: {e}')
            except Exception:
                issues[symbol,kind] = '일부 수집' if group_count else '조회 실패'
                warnings.append(f'{symbol} · {kind}: 제공처 응답을 처리하지 못했습니다. 일부 수집 결과만 반환합니다.')
    coverage=[]
    for symbol in cfg['symbols']:
        for kind in cfg['types']:
            selected=sorted(d['publishedAt'] for d in docs if d['symbol']==symbol and d['type']==kind)
            missing=[day for day in cfg['dates'] if not any(datetime.fromisoformat(day).replace(tzinfo=UTC)-timedelta(days=180)<=datetime.fromisoformat(t)<=datetime.fromisoformat(day).replace(tzinfo=UTC) for t in selected)]
            urls = {d['url'] for d in docs if d['symbol']==symbol and d['type']==kind}
            coverage.append(dict(symbol=symbol,type=kind,count=len(selected),source=providers[symbol,kind],issue=issues.get((symbol,kind)),items=len(urls),first=selected[0] if selected else None,last=selected[-1] if selected else None,missingDates=missing))
    if skipped:warnings.append(f'공개 시각·원문·본문 형식이 유효하지 않은 자료 {skipped}건을 제외했습니다.')
    return dict(kind='evidence',documents=sorted(docs,key=lambda d:(d['publishedAt'],d['id']),reverse=True),coverage=coverage,warnings=warnings,
                requestedFrom=lower.isoformat(),requestedTo=upper.isoformat(),requests=client.count,
                note='제공처가 반환한 제목·요약 및 공시 계정값입니다. 전 기간 완전성과 과거 원문 불변성을 보장하지 않습니다. AI는 호출하지 않았습니다.')
