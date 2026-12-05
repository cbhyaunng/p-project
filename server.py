"""Local-only MVP server. Run: python3 server.py --port 8765"""
import argparse
import json
import logging
import mimetypes
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
import data_service as data
import recommendations
import openai_ai
from engine import validate_request, backtest, InputError

STATIC=Path(__file__).resolve().parent/'static'
TOKEN=secrets.token_urlsafe(24)
logger=logging.getLogger('folio')
JOBS={}
JOB_LOCK=threading.Lock()


def start_research(raw):
    recommendations.validate(raw)
    with JOB_LOCK:
        if any(j['status']=='running' for j in JOBS.values()):
            raise InputError('이미 분석을 실행하고 있습니다. 현재 분석이 끝난 뒤 다시 실행해 주세요.')
        # Completed payloads live in SQLite; retain only recent polling handles.
        while len(JOBS)>=10:JOBS.pop(next(iter(JOBS)))
        ident=secrets.token_urlsafe(16)
        JOBS[ident]={'id':ident,'status':'running','stage':'data','message':'데이터 확인을 준비합니다.'}
    def update(stage,message):
        with JOB_LOCK:JOBS[ident].update(stage=stage,message=message)
    def worker():
        try:
            result=recommendations.run(raw,update)
            with JOB_LOCK:JOBS[ident].update(status='done',stage='done',message='분석 완료',result=result)
        except (InputError,data.DataError) as e:
            with JOB_LOCK:JOBS[ident].update(status='error',error=str(e),details=[e.detail] if isinstance(e,data.DataError) else [])
        except Exception:
            logger.exception('Research failed')
            with JOB_LOCK:JOBS[ident].update(status='error',error='분석 중 오류가 발생했습니다. 서버 로그와 입력 조건을 확인해 주세요.')
    threading.Thread(target=worker,daemon=True).start()
    return {'job':ident}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        logger.info(fmt,*args)

    def send_bytes(self,status,body,mime='application/json; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass

    def json(self,status,obj):
        self.send_bytes(status,json.dumps(obj,ensure_ascii=False,allow_nan=False).encode())

    def do_GET(self):
        url=urlparse(self.path);q=parse_qs(url.query)
        try:
            if url.path=='/api/health':
                self.json(200,{'ok':True,'token':TOKEN,'version':'2.1','catalog':data.catalog_status()});return
            if url.path=='/api/ai/status':self.json(200,openai_ai.status());return
            if url.path=='/api/research/saved':self.json(200,{'items':recommendations.saved()});return
            if url.path.startswith('/api/research/saved/'):
                self.json(200,recommendations.saved(url.path.rsplit('/',1)[-1]));return
            if url.path.startswith('/api/jobs/'):
                with JOB_LOCK:job=dict(JOBS.get(url.path.rsplit('/',1)[-1],{}))
                self.json(200 if job else 404,job or {'error':'분석 작업을 찾을 수 없습니다. 서버를 재시작했다면 저장한 결과를 확인하세요.'});return
            if url.path=='/api/search':
                self.json(200,data.search(q.get('q',[''])[0],q.get('market',[''])[0],q.get('mode',['live'])[0]));return
            if url.path=='/api/catalog':self.json(200,data.catalog_status());return
            if url.path=='/api/csv-template':
                self.send_bytes(200,b'date,symbol,name,market,currency,adjusted_close\n', 'text/csv; charset=utf-8');return
            name='index.html' if url.path=='/' else unquote(url.path).lstrip('/')
            p=(STATIC/name).resolve()
            if not p.is_relative_to(STATIC) or not p.is_file():self.json(404,{'error':'페이지를 찾을 수 없습니다.'});return
            self.send_bytes(200,p.read_bytes(),mimetypes.guess_type(str(p))[0] or 'application/octet-stream')
        except InputError as e:
            self.json(400,{'error':str(e)})
        except Exception:
            logger.exception('GET failed');self.json(500,{'error':'요청을 처리하지 못했습니다.'})

    def do_POST(self):
        if self.headers.get('X-Folio-Token')!=TOKEN:
            self.json(403,{'error':'페이지를 새로고침한 뒤 다시 시도해 주세요.'});return
        origin=self.headers.get('Origin')
        if origin and urlparse(origin).netloc!=self.headers.get('Host'):
            self.json(403,{'error':'이 요청은 허용되지 않습니다.'});return
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=10_000_000:raise InputError('요청 크기가 올바르지 않습니다.')
            raw=json.loads(self.rfile.read(size))
            if not isinstance(raw,dict):raise InputError('요청 형식을 확인해 주세요.')
            if self.path=='/api/ai/check':
                try:self.json(200,openai_ai.check_connection())
                except openai_ai.AIError as e:self.json(400,{'error':str(e)})
                return
            if self.path=='/api/import':
                if raw.get('confirmAdjusted') is not True:raise InputError('배당·분할 조정 가격임을 확인해 주세요.')
                self.json(200,data.import_csv(raw.get('text')));return
            if self.path=='/api/catalog/sync':
                self.json(200,data.sync_catalog());return
            if self.path=='/api/recommend':
                self.json(202,start_research(raw));return
            if self.path!='/api/backtest':self.json(404,{'error':'알 수 없는 요청입니다.'});return
            cfg=validate_request(raw)
            mode=raw.get('mode','live')
            if mode!='live':raise InputError('실제 데이터 분석만 지원합니다.')
            symbols={a['symbol'] for p in cfg['portfolios'] for a in p['assets']}
            for s in symbols:data.normalize(s)
            series={};errors=[];checks=[]
            needs_fx=any(data.instrument(s)['currency']=='USD' for s in symbols)
            fx_symbol='KRW=X'
            requested=sorted(symbols | ({fx_symbol} if needs_fx else set()))
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures={pool.submit(data.get_series,s,cfg['start'],cfg['end']):s for s in requested}
                for future in as_completed(futures):
                    s=futures[future]
                    try:
                        result=future.result()
                        checks.append(data.validate_series(result,cfg['start'],cfg['end']))
                        series[s]=result
                    except data.DataError as e:errors.append(e.detail)
            if errors:
                self.json(422,{'error':'일부 종목의 데이터를 확인할 수 없어 계산을 중단했습니다.','details':errors,'checked':checks});return
            fx_bars=series.pop(fx_symbol)['bars'] if needs_fx else []
            results=backtest(raw,series,fx_bars)
            self.json(200,{'results':results,'data':checks,'mode':mode,'config':raw,
                           'model':'배당 재투자 수정주가 · 가상 소수단위 · 원화 평가',
                           'limitations':['실제 주식 수량이 아닌 수정주가 기준 가상 단위입니다.',
                                          '세금·실제 결제 지연·슬리피지를 제외합니다.',
                                          '현지 정규장 종가+1분, 환율은 다음 UTC 날짜부터 이용하는 일별 모형입니다.',
                                          '조기 폐장·거래정지와 8일 이하의 내부 누락을 거래소 달력으로 완전히 검증하지 못합니다.']})
        except (InputError,ValueError,KeyError,TypeError) as e:
            self.json(400,{'error':str(e) if isinstance(e,InputError) else '입력 형식을 확인해 주세요.'})
        except Exception:
            logger.exception('POST failed');self.json(500,{'error':'계산 중 오류가 발생했습니다. 입력 조건을 확인해 주세요.'})


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765)
    args=parser.parse_args();data.init()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'Folio Lab is ready at http://127.0.0.1:{args.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:server.server_close()
