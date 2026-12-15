"""Local-only MVP server. Run: python3 server.py --port 8765"""
# Direct `python3 server.py` must use the project environment as start.command does.
import os
import sys
from pathlib import Path

def use_project_python():
    project_env=Path(__file__).resolve().parent/'.venv'
    interpreter=project_env/'bin'/'python'
    if interpreter.is_file() and os.access(interpreter,os.X_OK) and Path(sys.prefix).resolve()!=project_env.resolve():
        print('Finvestige: 프로젝트 가상환경으로 전환합니다.',flush=True)
        os.execv(str(interpreter),[str(interpreter),str(Path(__file__).resolve()),*sys.argv[1:]])

if __name__=='__main__':
    use_project_python()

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
import four_strategies
import rule_strategies
import stock_analysis
import experiment_lab
import evidence_collection
import strategy_hub
import strategy_analytics
import portfolio_diagnosis
import portfolio_agents
import openai_ai
import ai_connection as connections
from contextvars import copy_context
import backtest_review
import accounts
import validation
import re
from engine import validate_request, backtest, InputError

import weekly_hub

STATIC=Path(__file__).resolve().parent/'static'
TOKEN=secrets.token_urlsafe(24)
logger=logging.getLogger('folio')
JOBS={}
JOB_LOCK=threading.Lock()


def start_research(raw,owner_id=None):
    runner={"weekly":weekly_hub,"four":four_strategies,"rules":rule_strategies,"stock":stock_analysis,"experiment":experiment_lab,"evidence":evidence_collection,"hub":strategy_hub,"portfolio":portfolio_diagnosis}.get(raw.get("kind"),recommendations)
    runner.validate(raw)
    if runner is weekly_hub:
        raw={**raw,'_runId':raw.get('resumeId') or 'weekly-'+secrets.token_hex(12)}
    if raw.get('kind')=='experiment':
        raw={**raw,'_runId':raw.get('resumeId') or 'exp-'+secrets.token_hex(12)}
    with JOB_LOCK:
        if any(j['status']=='running' for j in JOBS.values()):
            raise InputError('이미 분석을 실행하고 있습니다. 현재 분석이 끝난 뒤 다시 실행해 주세요.')
        # Completed payloads live in SQLite; retain only recent polling handles.
        while len(JOBS)>=10:JOBS.pop(next(iter(JOBS)))
        ident=secrets.token_urlsafe(16)
        JOBS[ident]={'id':ident,'status':'running','stage':'data','message':'데이터 확인을 준비합니다.','progress':5,'ownerId':owner_id}
    if raw.get('kind')=='experiment':JOBS[ident]['experimentId']=raw['_runId']
    if runner is weekly_hub:JOBS[ident]['runId']=raw['_runId']
    job_kind=raw.get('kind') or 'recommend'
    stage_pct={
        'weekly':{'data':15,'weekly':25,'report':90},
        'hub':{'ai':20,'data':30,'evaluation':55},
        'portfolio':{'data':20,'quant':42,'evidence':62,'agents':70,'summary':94},
        'stock':{'data':25,'agents':60,'summary':85},
        'experiment':{'data':15,'coverage':30,'experiment':35},
    }.get(job_kind,{'data':20,'candidates':40,'ai':55,'evaluation':75,'summary':90,'report':90})
    eval_hits=[0]
    def update(stage,message):
        with JOB_LOCK:
            cur=JOBS[ident].get('progress',5)
            if stage=='coverage':
                pct=max(cur,stage_pct.get('coverage',30))
                JOBS[ident].update(stage='data',coverage=message,message='수집한 자료를 판단일별로 확인합니다.',progress=pct)
            else:
                text=str(message or '')
                m=re.search(r'(?:^|\s)(\d+)/(\d+)(?=\s|$)',text)
                if m and int(m.group(2))>0 and int(m.group(1))<=int(m.group(2)):
                    done_step=int(m.group(1))-1
                    total_step=int(m.group(2))
                    base=stage_pct.get(stage,25)
                    ceiling=88 if stage=='weekly' else 92
                    pct=max(cur,min(ceiling,round(base+(ceiling-base)*(done_step/total_step))))
                elif stage=='evaluation':
                    eval_hits[0]+=1
                    pct=max(cur,min(90,stage_pct.get('evaluation',50)+eval_hits[0]*8))
                else:
                    pct=max(cur,stage_pct.get(stage,min(85,cur+10)))
                JOBS[ident].update(stage=stage,message=message,progress=pct)
    def worker():
        try:
            result=runner.run(raw,update,owner_id=owner_id)
            if isinstance(result,dict) and result.get('kind')=='portfolio':
                result=portfolio_agents.public_result(result)
            elif isinstance(result,dict) and result.get('kind')=='hub':
                result=strategy_analytics.enrich_hub_result(result,owner_id=owner_id)
            elif isinstance(result,dict) and result.get('kind')=='experiment':
                result=dict(result,validation=validation.validate_experiment(result,owner_id=owner_id))
            with JOB_LOCK:JOBS[ident].update(status='done',stage='done',message='분석 완료',progress=100,result=result)
        except (InputError,data.DataError) as e:
            with JOB_LOCK:JOBS[ident].update(status='error',error=str(e),details=[e.detail] if isinstance(e,data.DataError) else [])
        except Exception:
            logger.exception('Research failed')
            with JOB_LOCK:JOBS[ident].update(status='error',error='분석 중 오류가 발생했습니다. 서버 로그와 입력 조건을 확인해 주세요.')
    threading.Thread(target=partial(copy_context().run,worker),daemon=True).start()
    return {'job':ident, **({'runId':raw['_runId']} if runner is weekly_hub else {})}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        if not getattr(self,'path','').startswith('/auth/callback'):
            logger.info(fmt,*args)

    def send_bytes(self,status,body,mime='application/json; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','strict-origin-when-cross-origin')
        self.send_header('Cross-Origin-Opener-Policy','same-origin-allow-popups')
        for item in getattr(self,'response_cookies',[]):self.send_header('Set-Cookie',item)
        self.response_cookies=[]
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' https://accounts.google.com/gsi/client; style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style; img-src 'self' data:; connect-src 'self' https://accounts.google.com/gsi/; frame-src https://accounts.google.com/gsi/; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass

    def json(self,status,obj):
        self.send_bytes(status,json.dumps(obj,ensure_ascii=False,allow_nan=False).encode())

    def do_GET(self):
        url=urlparse(self.path);q=parse_qs(url.query)
        try:
            if url.path=='/auth/callback':
                if self.headers.get('Host') != '127.0.0.1:'+str(self.server.server_port):
                    raise InputError('로컬 콜백 주소를 확인하세요.')
                target=connections.callback(q)
                self.send_response(303)
                self.send_header('Cache-Control','no-store')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('Location',target)
                self.end_headers()
                return
            if url.path=='/api/ai/connections':
                user=accounts.require_user(self.headers)
                connections.select(user['id'],'api')
                self.json(200,dict(connections.info(user['id']),api=openai_ai.status()['configured']))
                return
            if url.path in ('/api/ai/status','/api/portfolio/status'):
                user=accounts.session(self.headers)
                connections.select(user and user['id'],self.headers.get('X-AI-Mode'))
            if url.path=='/api/auth/status':
                result,cookies=accounts.status(self.headers);self.response_cookies=cookies
                self.json(200,{**result,'token':TOKEN});return
            if url.path=='/api/health':
                self.json(200,{'ok':True,'token':TOKEN,'version':'2.1','weeklyTradeSchema':2,'weeklySources':True,'weeklyPair':True,'experimentRetry':True,'weeklyModels':list(weekly_hub.ai.EXPERIMENT_MODELS),'weeklyTradeOutputLimit':weekly_hub.MODELS['trade'][1],'catalog':data.catalog_status()});return
            if url.path=='/api/ai/status':self.json(200,openai_ai.status());return
            if url.path=='/api/experiment/budget':
                user=accounts.require_user(self.headers)
                self.json(200,experiment_lab.daily_usage(user['id']));return
            if url.path=='/api/portfolio/status':
                self.json(200,portfolio_agents.status());return
            if url.path=='/api/research/saved':
                user=accounts.require_user(self.headers)
                self.json(200,{'items':recommendations.saved(owner_id=user['id'])});return
            if url.path.startswith('/api/research/saved/'):
                user=accounts.require_user(self.headers)
                saved_item=recommendations.saved(url.path.rsplit('/',1)[-1],owner_id=user['id'])
                if isinstance(saved_item,dict) and saved_item.get('kind')=='portfolio':
                    saved_item=portfolio_agents.public_result(saved_item)
                elif isinstance(saved_item,dict) and saved_item.get('kind')=='hub':
                    saved_item=strategy_analytics.enrich_hub_result(saved_item,owner_id=user['id'])
                elif isinstance(saved_item,dict) and saved_item.get('kind')=='experiment':
                    saved_item=dict(saved_item,validation=validation.validate_experiment(saved_item,owner_id=user['id']))
                self.json(200,saved_item);return
            if url.path.startswith('/api/jobs/'):
                with JOB_LOCK:job=dict(JOBS.get(url.path.rsplit('/',1)[-1],{}))
                if job:
                    user=accounts.require_user(self.headers)
                    if job.get('ownerId')!=user['id']:job={}
                    else:job.pop('ownerId',None)
                self.json(200 if job else 404,job or {'error':'분석 작업을 찾을 수 없습니다. 서버를 재시작했다면 저장한 결과를 확인하세요.'});return
            if url.path=='/api/search':
                self.json(200,data.search(q.get('q',[''])[0],q.get('market',[''])[0],q.get('mode',['live'])[0]));return
            if url.path=='/api/catalog':self.json(200,data.catalog_status());return
            if url.path=='/api/csv-template':
                self.send_bytes(200,b'date,symbol,name,market,currency,adjusted_close\n', 'text/csv; charset=utf-8');return
            pages={'/':'home.html',
                   '/strategy-hub':'strategy_hub.html',
                   '/portfolio-diagnosis':'portfolio.html',
                   '/experiment-lab':'experiment.html','/stock-analysis':'stock.html','/rule-strategies':'rules.html','/strategy-result':'four-result.html','/strategy-compare':'four.html','/ai-strategy':'home.html','/login':'home.html','/mypage':'home.html','/research':'index.html','/backtest':'legacy.html'}
            name=pages.get(url.path,unquote(url.path).lstrip('/'))
            p=(STATIC/name).resolve()
            if not p.is_relative_to(STATIC) or not p.is_file():self.json(404,{'error':'페이지를 찾을 수 없습니다.'});return
            self.send_bytes(200,p.read_bytes(),mimetypes.guess_type(str(p))[0] or 'application/octet-stream')
        except connections.AIError as e:
            self.json(400,{'error':str(e)})
        except accounts.AccountError as e:
            self.json(e.status,{'error':str(e)})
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
            if self.path.startswith('/api/auth/') or self.path.startswith('/api/account/') or self.path=='/api/recommend' or self.path.startswith('/api/research/') or self.path.startswith('/api/experiment/') or self.path.startswith('/api/hub/'):
                host=self.headers.get('Host','')
                if not re.fullmatch(r'(localhost|127\.0\.0\.1)(:[0-9]{1,5})?',host) or origin!='http://'+host:
                    raise accounts.AccountError('같은 로컬 사이트에서 보낸 요청만 허용합니다.',403)
            if self.path.startswith('/api/account/ai/'):
                user=accounts.require_user(self.headers,write=True)
                owner=user['id']
                action=self.path.split('/')[-1]
                if action=='begin':
                    result=connections.begin(user,origin)
                elif action=='finish':
                    result=connections.finish(user,raw.get('ticket'))
                elif action=='disconnect':
                    result=connections.disconnect(owner)
                elif action=='save':
                    result=connections.save_mode(owner,raw.get('mode'))
                elif action=='test':
                    connections.select(owner,raw.get('mode'))
                    result=openai_ai.check_models()
                else:
                    raise InputError('알 수 없는 연결 요청입니다.')
                self.json(200,result)
                return
            if self.path in ('/api/recommend','/api/experiment/start','/api/experiment/check-models',
                             '/api/experiment/estimate','/api/hub/weekly','/api/hub/interpret',
                             '/api/hub/prepare-ai','/api/hub/estimate','/api/hub/check','/api/ai/check'):
                user=accounts.session(self.headers)
                if user:
                    accounts.require_user(self.headers,write=True)
                owner=user and user['id']
                mode=self.headers.get('X-AI-Mode')
                connections.select(owner,mode)
                if self.path in ('/api/recommend','/api/experiment/start','/api/hub/weekly',
                                 '/api/hub/interpret','/api/hub/prepare-ai'):
                    offline=(self.path=='/api/recommend' and raw.get('kind')=='portfolio'
                             and raw.get('runAI') is False and not raw.get('retryId'))
                    offline=offline or (self.path=='/api/hub/weekly' and raw.get('preview') is True and not raw.get('resumeId'))
                    if not offline and connections.plus() and self.headers.get('X-Plan-Consent')!='yes':
                        raise InputError('ChatGPT 구독 사용에 동의한 후 실행하세요.')
                    if not offline and owner and not connections.plus() and connections.info(owner)['mode']=='plus' and self.headers.get('X-API-Consent')!='yes':
                        raise InputError('유료 API 전환을 확인하세요.')
            if self.path=='/api/auth/login':
                result,cookies=accounts.login(self.headers,raw);self.response_cookies=cookies;self.json(200,result);return
            if self.path=='/api/auth/logout':
                self.response_cookies=accounts.logout(self.headers);self.json(200,{'ok':True});return
            if self.path=='/api/ai/check':
                try:self.json(200,openai_ai.check_connection())
                except openai_ai.AIError as e:self.json(400,{'error':str(e)})
                return
            if self.path=='/api/import':
                if raw.get('confirmAdjusted') is not True:raise InputError('배당·분할 조정 가격임을 확인해 주세요.')
                self.json(200,data.import_csv(raw.get('text')));return
            if self.path=='/api/catalog/sync':
                self.json(200,data.sync_catalog());return
            if self.path=='/api/experiment/start':
                user=accounts.require_user(self.headers,write=True)
                self.json(202,start_research(dict(raw,kind='experiment',autoCollect=True,documents=[]),owner_id=user['id']));return
            if self.path=='/api/experiment/estimate':
                user=accounts.require_user(self.headers,write=True)
                self.json(200,experiment_lab.estimate(raw,owner_id=user['id']));return
            if self.path=='/api/experiment/check-models':
                accounts.require_user(self.headers,write=True)
                try:self.json(200,openai_ai.check_models(raw.get('models')))
                except openai_ai.AIError as e:self.json(400,{'error':str(e)})
                return
            if self.path=='/api/experiment/stop':
                user=accounts.require_user(self.headers,write=True)
                self.json(200,experiment_lab.cancel(raw.get('id'),user['id']));return
            if self.path=='/api/hub/weekly':
                user=accounts.require_user(self.headers,write=True)
                self.json(202,start_research(dict(raw,kind='weekly'),owner_id=user['id']));return
            if self.path=='/api/hub/check':
                user=accounts.require_user(self.headers,write=True)
                try:self.json(200,weekly_hub.estimate(raw,user['id']))
                except data.DataError as e:self.json(400,{'error':str(e)})
                return
            if self.path in ('/api/hub/interpret','/api/hub/stop'):
                user=accounts.require_user(self.headers,write=True)
                operation=weekly_hub.interpret if self.path.endswith('interpret') else weekly_hub.stop
                try:self.json(200,operation(raw,user['id']))
                except openai_ai.AIError as e:self.json(400,{'error':str(e)})
                return
            if self.path=='/api/hub/estimate':
                accounts.require_user(self.headers,write=True)
                self.json(200,strategy_hub.estimate(raw));return
            if self.path=='/api/hub/prepare-ai':
                user=accounts.require_user(self.headers,write=True)
                try:self.json(200,strategy_hub.prepare_ai(raw,owner_id=user['id']))
                except (openai_ai.AIError,data.DataError) as e:self.json(400,{'error':str(e)})
                return
            if self.path=='/api/research/delete':
                user=accounts.require_user(self.headers,write=True)
                self.json(200,recommendations.delete_saved(raw.get('id'),owner_id=user['id']));return
            if self.path=='/api/recommend':
                user=accounts.require_user(self.headers,write=True)
                self.json(202,start_research(raw,owner_id=user['id']));return
            if self.path!='/api/backtest':self.json(404,{'error':'알 수 없는 요청입니다.'});return
            cfg=validate_request(raw)
            # Anonymous A/B comparisons always use local, non-billable review.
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
            output={'results':results,'data':checks,'mode':mode,'config':raw,
                           'model':'배당 재투자 수정주가 · 가상 소수단위 · 원화 평가',
                           'limitations':['실제 주식 수량이 아닌 수정주가 기준 가상 단위입니다.',
                                          '세금·실제 결제 지연·슬리피지를 제외합니다.',
                                          '현지 정규장 종가+1분, 환율은 다음 UTC 날짜부터 이용하는 일별 모형입니다.',
                                          '조기 폐장·거래정지와 8일 이하의 내부 누락을 거래소 달력으로 완전히 검증하지 못합니다.']}
            output['review']=backtest_review.review(output)
            self.json(200,output)
        except connections.AIError as e:
            self.json(400,{'error':str(e)})
        except accounts.AccountError as e:
            self.json(e.status,{'error':str(e)})
        except (InputError,ValueError,KeyError,TypeError) as e:
            self.json(400,{'error':str(e) if isinstance(e,InputError) else '입력 형식을 확인해 주세요.'})
        except Exception:
            logger.exception('POST failed');self.json(500,{'error':'계산 중 오류가 발생했습니다. 입력 조건을 확인해 주세요.'})


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765)
    args=parser.parse_args()
    if not accounts.google_ready():
        parser.exit(1, '구글 로그인 패키지가 없습니다. 프로젝트 폴더에서 .venv/bin/python -m pip install -r requirements.txt 를 실행하세요.\n')
    data.init()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'Finvestige is ready at http://localhost:{args.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:server.server_close()
