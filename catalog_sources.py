"""Bounded, verified HTTPS readers for real instrument directories."""
import csv
import io
import json
import re
import socket
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


class CatalogError(ValueError):
    """A safe, user-facing description; never include a raw response body."""


def fetch_text(url):
    # python.org macOS installs can lack the default CA file. Keep verification
    # enabled and add certifi without discarding an existing system CA store.
    import certifi
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 FolioLab/2.1'})
    with urllib.request.urlopen(request, timeout=12, context=context) as response:
        payload = response.read(15_000_001)
        if len(payload) > 15_000_000:
            raise CatalogError('응답 크기 제한을 초과했습니다.')
        charset = response.headers.get_content_charset()
    if charset:
        return payload.decode(charset).lstrip('\ufeff')
    try:
        return payload.decode('utf-8-sig')
    except UnicodeDecodeError:
        return payload.decode('cp949')


def error_detail(exc):
    if isinstance(exc, CatalogError):
        return str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        return f'HTTP {exc.code}: 제공처가 요청을 거절했거나 자료가 없습니다.'
    if isinstance(exc, urllib.error.URLError):
        return error_detail(exc.reason)
    if isinstance(exc, ssl.SSLCertVerificationError):
        return 'SSL 인증서 검증 실패: certifi 업데이트와 네트워크 인증서를 확인해 주세요.'
    if isinstance(exc, socket.gaierror):
        return 'DNS 조회 실패: 데이터 제공처 주소를 찾지 못했습니다.'
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return '응답 시간 초과: 잠시 후 다시 동기화해 주세요.'
    if isinstance(exc, ImportError):
        return '필수 패키지가 없습니다. requirements.txt를 설치해 주세요.'
    if isinstance(exc, (ValueError, KeyError, UnicodeError, csv.Error)):
        return '응답 형식이 예상과 다릅니다. 제공처 데이터 형식을 확인해야 합니다.'
    return '연결 또는 처리 실패 (' + type(exc).__name__ + ').'


def parse_us(text, source, combined=False):
    key = 'Symbol' if source == 'NASDAQ' or combined else 'ACT Symbol'
    reader = csv.DictReader(io.StringIO(text), delimiter='|')
    required = {key, 'Security Name', 'ETF', 'Test Issue'}
    if combined:
        required.add('Listing Exchange')
    if not required.issubset(reader.fieldnames or []):
        raise CatalogError('미국 목록의 필수 열이 없습니다.')
    rows, footer, skipped = [], False, 0
    for r in reader:
        if any(str(v).startswith('File Creation Time') for v in r.values()):
            footer = True
            continue
        if combined and ((r.get('Listing Exchange') == 'Q') != (source == 'NASDAQ')):
            continue
        if r.get('Test Issue') == 'Y':
            continue
        symbol, name = (r.get(key) or '').strip(), (r.get('Security Name') or '').strip()
        if not symbol or not name or r.get('ETF') not in ('Y', 'N'):
            raise CatalogError('미국 목록에 불완전한 행이 있어 기존 목록을 유지합니다.')
        if re.search(r'\b(warrants?|units?|rights?)\b', name, re.I):
            continue
        symbol = symbol.replace('.', '-')
        if not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,23}', symbol):
            skipped += 1
            continue
        rows.append((symbol, name, 'US', 'USD', 'ETF' if r['ETF'] == 'Y' else '주식'))
    if not footer or not rows:
        raise CatalogError('미국 목록이 비어 있거나 끝 표시가 없어 기존 목록을 유지합니다.')
    return rows, skipped


def load_us(source):
    filename = 'nasdaqlisted.txt' if source == 'NASDAQ' else 'otherlisted.txt'
    attempts = [
        (f'https://www.nasdaqtrader.com/dynamic/SymDir/{filename}', False),
        (f'https://nasdaqtrader.com/dynamic/SymDir/{filename}', False),
        ('https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt', True),
    ]
    failures = []
    for url, combined in attempts:
        try:
            rows, skipped = parse_us(fetch_text(url), source, combined)
            warnings = [f'대체 경로 사용. 앞선 시도: {" / ".join(failures)}'] if failures else []
            if skipped:
                warnings.append(f'가격 제공처 코드로 변환하지 못한 미국 증권 {skipped}개 제외.')
            return rows, {'provider': 'Nasdaq Trader', 'url': url, 'warnings': warnings}
        except Exception as exc:
            failures.append(error_detail(exc))
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
    raise CatalogError('미국 목록의 3개 경로 모두 실패. ' + ' / '.join(dict.fromkeys(failures)))


def parse_kr(text):
    reader = csv.DictReader(io.StringIO(text))
    fields = set(reader.fieldnames or [])
    if not {'Code', 'Name'}.issubset(fields) or not ({'Market', 'MarketId'} & fields):
        raise CatalogError('한국 주식 목록의 필수 열이 없습니다.')
    rows, excluded = [], 0
    for r in reader:
        code = (r.get('Code') or '').strip().zfill(6)
        name = (r.get('Name') or '').strip()
        market = (r.get('Market') or r.get('MarketId') or '').strip().upper()
        if market in ('KONEX', 'KNX'):
            excluded += 1
            continue
        if market in ('KOSDAQ', 'KOSDAQ GLOBAL', 'KSQ'):
            suffix = '.KQ'
        elif market in ('KOSPI', 'STK'):
            suffix = '.KS'
        else:
            raise CatalogError('한국 주식의 시장 구분을 확인할 수 없어 기존 목록을 유지합니다.')
        if not re.fullmatch(r'[0-9][0-9A-Z]{5}', code) or not name:
            raise CatalogError('한국 주식 목록에 불완전한 행이 있어 기존 목록을 유지합니다.')
        rows.append((code + suffix, name, 'KR', 'KRW', '주식'))
    if not rows:
        raise CatalogError('한국 주식 목록이 비어 있어 기존 목록을 유지합니다.')
    return rows, excluded


def load_kr(today=None):
    # FDR's KRX reader first calls KRX over HTTP for the latest trading date.
    # Read FDR's published daily files directly so that endpoint is not required.
    today = today or datetime.now(ZoneInfo('Asia/Seoul')).date()
    for offset in range(14):
        as_of = today - timedelta(days=offset)
        if as_of.weekday() >= 5:
            continue
        url = ('https://raw.githubusercontent.com/FinanceData/fdr_krx_data_cache/'
               f'refs/heads/master/data/listing/krx/{as_of.isoformat()}.csv')
        try:
            text = fetch_text(url)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                exc.close()
                continue  # Weekend, holiday, or not published yet; bounded lookback.
            raise
        rows, excluded = parse_kr(text)
        warnings = [f'한국 주식 목록 기준일: {as_of.isoformat()} (제공처 게시 자료).']
        if excluded:
            warnings.append(f'코넥스 {excluded}개는 현재 가격 코드 매핑 대상에서 제외됩니다.')
        return rows, {'provider': 'FinanceDataReader 공개 KRX 캐시', 'url': url,
                      'asOf': as_of.isoformat(), 'warnings': warnings}
    raise CatalogError('최근 14일 내 게시된 한국 주식 목록이 없습니다. 기존 목록을 유지합니다.')


def load_etf():
    # Same real provider as FinanceDataReader ETF/KR, with an explicit timeout.
    url = 'https://finance.naver.com/api/sise/etfItemList.nhn'
    items = json.loads(fetch_text(url))['result']['etfItemList']
    rows = []
    for r in items:
        code, name = str(r['itemcode']).strip().zfill(6), str(r['itemname']).strip()
        if not re.fullmatch(r'[0-9][0-9A-Z]{5}', code) or not name:
            raise CatalogError('한국 ETF 목록에 불완전한 행이 있어 기존 목록을 유지합니다.')
        rows.append((code + '.KS', name, 'KR', 'KRW', 'ETF'))
    if not rows:
        raise CatalogError('한국 ETF 목록이 비어 있어 기존 목록을 유지합니다.')
    return rows, {'provider': '네이버 금융 ETF 목록', 'url': url, 'warnings': []}
