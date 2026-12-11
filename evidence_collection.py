"""Explicit, bounded evidence collection. Never calls AI or uses current ratios."""
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import data_service as data
import experiment_lab as lab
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
        base = {'Finnhub': 'https://finnhub.io/api/v1/', 'OpenDART': 'https://opendart.fss.or.kr/api/'}[provider]
        headers = {'User-Agent': 'Finvestige/1.0', 'Accept': 'application/json'}
        params = dict(params)
        if provider == 'Finnhub':
            headers['X-Finnhub-Token'] = key('FINNHUB_API_KEY')
        else:
            params['crtfc_key'] = key('DART_API_KEY')
        time.sleep(max(0, 1.05 - (time.monotonic()-self.last)))
        self.count += 1
        self.last = time.monotonic()
        try:
            req = urllib.request.Request(base+path+'?'+urllib.parse.urlencode(params), headers=headers)
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as response:
                body = response.read(20_000_001)
            if len(body)>20_000_000:
                raise ProviderError('제공처 응답이 너무 큽니다. 기간을 줄여 주세요.')
            if binary:
                return body
            result = json.loads(body)
            if provider == 'OpenDART':
                if result.get('status') == '013':return {'list': []}
                if result.get('status') != '000':raise ProviderError('OpenDART 인증·조회 한도·응답 상태를 확인하세요.')
            elif isinstance(result, dict) and result.get('error'):
                raise ProviderError('Finnhub 키·이용 권한·조회 한도를 확인하세요.')
            return result
        except ProviderError:
            raise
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
            r = row.get('content', row) if yahoo else row
            if yahoo:
                ts = r.get('pubDate') or row.get('providerPublishTime')
                published = datetime.fromtimestamp(ts, UTC) if isinstance(ts, (int,float)) else datetime.fromisoformat(ts.replace('Z','+00:00'))
                if published.tzinfo is None:continue
                url = (r.get('canonicalUrl') or {}).get('url') or row.get('link')
                text = '\n'.join(str(r.get(k) or '') for k in ('title','summary','description')).strip()
            else:
                published = datetime.fromtimestamp(row['datetime'], UTC)
                url = row['url']
                text = '\n'.join(str(row.get(k) or '') for k in ('headline','summary')).strip()
            yield dict(symbol=symbol, type='news', publishedAt=published.isoformat(), url=url, text=text[:12000])
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError, OSError):
            continue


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


def run(raw, progress=lambda *a:None, owner_id=None):
    if not owner_id:raise InputError('로그인 후 자료를 수집하세요.')
    cfg=validate(raw);client=Client();docs=[];seen=set();warnings=[];total=0;skipped=0
    lower=datetime.combine(date.fromisoformat(cfg['start'])-timedelta(days=180),datetime.min.time(),UTC)
    upper=datetime.combine(date.fromisoformat(cfg['end']),datetime.min.time(),UTC)
    finnhub=key('FINNHUB_API_KEY');dart=key('DART_API_KEY');codes=None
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
    for symbol in cfg['symbols']:
        kr=symbol.endswith(('.KS','.KQ'))
        for kind in cfg['types']:
            group_count=0;group_bytes=0
            progress('collect',f'{symbol} · {"뉴스" if kind=="news" else "재무·공시"} 수집 중 ({client.count}회 요청)')
            try:
                if kind=='news':
                    if finnhub and not kr:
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
                                rows=[rows[i*len(rows)//per_window] for i in range(per_window)]
                            collect(rows);cursor=end+timedelta(days=1)
                        if sampled:warnings.append(f'{symbol}: 자료 상한을 맞추기 위해 31일 구간별 최대 {per_window}개 기사를 시간 순서에서 균등 간격으로 선택했습니다.')
                        warnings.append(f'{symbol}: Finnhub 뉴스 보유 기간·요금제·응답 제한에 따라 누락이 있을 수 있습니다.')
                    else:
                        import yfinance as yf
                        try:rows=yf.Ticker(symbol).get_news(count=100)
                        except Exception:raise ProviderError('최근 뉴스 조회에 실패했습니다.') from None
                        collect(news_rows(rows,symbol,yahoo=True))
                        warnings.append(f'{symbol}: 최근 Yahoo 뉴스만 조회했습니다. 과거 전체 기사 수집은 지원하지 않습니다.'+(' 미국 과거 뉴스는 FINNHUB_API_KEY 설정이 필요합니다.' if not kr else ''))
                elif kr:
                    if not dart:raise ProviderError('한국 재무 수집에는 서버 .env의 DART_API_KEY가 필요합니다.')
                    if codes is None:codes=dart_codes(client)
                    corp=codes.get(symbol.split('.')[0])
                    if not corp:raise ProviderError('OpenDART 기업 코드를 찾지 못했습니다. ETF 등은 기업 재무가 없을 수 있습니다.')
                    collect(kr_financials(client,symbol,corp,lower,upper))
                    warnings.append(f'{symbol}: 정정 공시는 실제 접수일로 처리합니다. 과거 원본을 확보하지 못한 구간은 비어 있을 수 있습니다.')
                else:
                    if not finnhub:raise ProviderError('미국 재무 수집에는 서버 .env의 FINNHUB_API_KEY가 필요합니다.')
                    collect(us_financials(client,symbol))
                    warnings.append(f'{symbol}: Finnhub 공시 제공 범위는 계정 권한에 따릅니다. 시간대 없는 공시는 뉴욕 다음날부터 사용합니다.')
            except ProviderError as e:
                warnings.append(f'{symbol} · {kind}: {e}')
            except Exception:
                warnings.append(f'{symbol} · {kind}: 제공처 응답을 처리하지 못했습니다. 일부 수집 결과만 반환합니다.')
    coverage=[]
    for symbol in cfg['symbols']:
        for kind in cfg['types']:
            selected=sorted(d['publishedAt'] for d in docs if d['symbol']==symbol and d['type']==kind)
            missing=[day for day in cfg['dates'] if not any(datetime.fromisoformat(day).replace(tzinfo=UTC)-timedelta(days=180)<=datetime.fromisoformat(t)<=datetime.fromisoformat(day).replace(tzinfo=UTC) for t in selected)]
            coverage.append(dict(symbol=symbol,type=kind,count=len(selected),first=selected[0] if selected else None,last=selected[-1] if selected else None,missingDates=missing))
    if skipped:warnings.append(f'공개 시각·원문·본문 형식이 유효하지 않은 자료 {skipped}건을 제외했습니다.')
    return dict(kind='evidence',documents=sorted(docs,key=lambda d:(d['publishedAt'],d['id']),reverse=True),coverage=coverage,warnings=warnings,
                requestedFrom=lower.isoformat(),requestedTo=upper.isoformat(),requests=client.count,
                note='제공처가 반환한 제목·요약 및 공시 계정값입니다. 전 기간 완전성과 과거 원문 불변성을 보장하지 않습니다. AI는 호출하지 않았습니다.')
