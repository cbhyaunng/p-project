"""Read dated public filings without relying on present-day financial ratios."""
import json
import math
import re
from datetime import date

from bs4 import BeautifulSoup


def sec_cik(symbol):
    # Use the issuer identifier, not the accession number (which may be an agent's).
    import yfinance as yf
    rows = yf.Ticker(symbol).get_sec_filings() or []
    for row in rows:
        match = re.fullmatch(r'https://finance\.yahoo\.com/sec-filing/([^/]+)/[\d-]+_(\d{1,10})', row.get('edgarUrl', ''))
        if match and match[1].upper() == symbol:
            return int(match[2])
    return None


def sec_reports(client, symbol, lower, upper, publication):
    cik = sec_cik(symbol)
    if not cik:
        return
    facts = client.get('SEC', f'api/xbrl/companyfacts/CIK{cik:010d}.json', {})
    if int(facts['cik']) != cik:
        return
    fields = ('RevenueFromContractWithCustomerExcludingAssessedTax', 'Revenues', 'SalesRevenueNet',
              'OperatingIncomeLoss', 'NetIncomeLoss', 'Assets', 'Liabilities', 'StockholdersEquity',
              'CashAndCashEquivalentsAtCarryingValue', 'NetCashProvidedByUsedInOperatingActivities')
    reports = {}
    for tag in fields:
        for row in facts['facts'].get('us-gaap', {}).get(tag, {}).get('units', {}).get('USD', []):
            try:
                accession, form, value = row['accn'], row['form'], row['val']
                if form not in ('10-K','10-Q','10-K/A','10-Q/A') or not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession):
                    continue
                published = publication(row['filed'])
                end = date.fromisoformat(row['end'])
                start = date.fromisoformat(row['start']) if row.get('start') else None
                if not lower <= published <= upper or end > date.fromisoformat(row['filed']) or not math.isfinite(value):
                    continue
                period = f'{start}/{end}' if start else str(end)
                group = reports.setdefault((published, accession, form), {})
                group.setdefault(end, {}).setdefault(period, {})[tag] = value
            except (TypeError, KeyError, ValueError, OverflowError):
                continue
    for (published, accession, form), periods in sorted(reports.items(), reverse=True):
        # Group by filing, preserve quarterly vs year-to-date durations.
        values = periods[max(periods)]
        url = f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-", "")}/{accession}-index.html'
        yield dict(symbol=symbol, type='fundamentals', publishedAt=published.isoformat(), url=url,
                   text=json.dumps(dict(source='SEC EDGAR', form=form, unit='USD', periods=values),separators=(',',':')))


def dart_section(body, receipt):
    for node in re.split(r'var\s+node\d+\s*=\s*\{\}', body.decode('utf-8')):
        params = dict(re.findall(r"""node\d+\[['"](\w+)['"]\]\s*=\s*["']([^"']*)["']""", node))
        if params.get('rcpNo') != receipt or '요약재무정보' not in re.sub(r'\s+', '', params.get('text', '')):
            continue
        fields = ('rcpNo','dcmNo','eleId','offset','length')
        if all(re.fullmatch(r'\d+',params.get(k,'')) for k in fields) and re.fullmatch(r'dart\d*\.xsd',params.get('dtd','')):
            return {k:params[k] for k in (*fields,'dtd')}


def dart_summary(body, title):
    soup = BeautifulSoup(body.decode('utf-8'), 'html.parser')
    labels = ('매출액','매출','수익(매출액)','영업수익','영업이익','영업이익(손실)','당기순이익','분기순이익',
              '반기순이익','연결총당기순이익','연결당기순이익','자산총계','부채총계','자본총계','유동자산','유동부채')
    # Preserve the original unit and period headers. Never merge separate and consolidated tables.
    for table in soup.find_all('table'):
        rows = []
        for tr in table.find_all('tr'):
            cells = [' '.join(td.stripped_strings).strip() for td in tr.find_all(['td','th'])]
            if len(cells) < 2:
                continue
            label = re.sub(r'\s+', '', cells[0]).strip('[]')
            if label in labels and re.search(r'\d',cells[1]):
                rows.append([label,cells[1][:60]])
            elif re.search(r'20\d\d[년./-]|제\s*\d+\s*기', cells[1]):
                rows.append(['기간',cells[1][:80]])
        if len([r for r in rows if r[0]!='기간']) < 2:
            continue
        before = ' '.join(reversed([str(x).strip() for x in table.find_all_previous(string=True,limit=30)]))
        units = re.findall(r'단위\s*[:：]\s*([^)\s,]{1,12})',before)
        if not units:
            continue
        return json.dumps(dict(source='DART',report=title,unit=units[-1],accounts=rows),ensure_ascii=False,separators=(',',':'))


def dart_reports(client, symbol, lower, upper, publication):
    params = dict(textCrpNm=symbol.split('.')[0], startDate=lower.strftime('%Y%m%d'),
                  endDate=upper.strftime('%Y%m%d'),publicType=['A001','A002','A003'],pageCount=100)
    listing = client.get('DART','dsab007/detailSearch.ax',params,binary=True)
    seen = set()
    for tr in BeautifulSoup(listing.decode('utf-8'),'html.parser').select('tr'):
        ref = tr.find('a', href=re.compile(r'^/dsaf001/main\.do\?rcpNo=\d{14}$'))
        if not ref:
            continue
        receipt = ref['href'].split('=')[-1]
        title = ' '.join(ref.get_text(' ',strip=True).split())
        dates = [td.get_text(strip=True) for td in tr.find_all('td') if re.fullmatch(r'\d{4}\.\d{2}\.\d{2}',td.get_text(strip=True))]
        if receipt in seen or not dates or not re.search(r'(사업|분기|반기)보고서',title):
            continue
        published = publication(dates[-1].replace('.','-'),'Asia/Seoul')
        if not lower <= published <= upper:
            continue
        seen.add(receipt)
        body = client.get('DART','dsaf001/main.do',dict(rcpNo=receipt),binary=True)
        section = dart_section(body, receipt)
        if not section:
            continue
        text = dart_summary(client.get('DART','report/viewer.do',section,binary=True),title)
        if text:
            yield dict(symbol=symbol,type='fundamentals',publishedAt=published.isoformat(),
                       url='https://dart.fss.or.kr'+ref['href'],text=text)
