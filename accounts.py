"""Local Google authentication, revocable sessions and owner-scoped assessments."""
import hashlib
import importlib.util
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from pathlib import Path

BASE=Path(__file__).resolve().parent
DB=BASE/'data'/'accounts.sqlite3'
ENV_FILE=BASE/'.env'
SESSION_COOKIE='folio_session'
CHALLENGE_COOKIE='folio_login'
SESSION_SECONDS=7*24*60*60
VERSION='1.0'

class AccountError(Exception):
    def __init__(self,message,status=400):super().__init__(message);self.status=status

def client_id():
    value=os.environ.get('GOOGLE_CLIENT_ID','').strip()
    if not value:
        try:
            for line in ENV_FILE.read_text(encoding='utf-8').splitlines():
                key,sep,val=line.strip().partition('=')
                if sep and key.strip()=='GOOGLE_CLIENT_ID':value=val.strip().strip('\"\'')
        except FileNotFoundError:pass
    return value if re.fullmatch(r'[0-9]+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com',value) else ''

def google_ready():
    try:
        from google.oauth2 import id_token
        from google.auth.transport.requests import Request
        return True
    except ImportError:
        return False

def digest(value):return hashlib.sha256(value.encode()).hexdigest()

@contextmanager
def connection():
    DB.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB,timeout=15);con.row_factory=sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.executescript('''
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,google_sub TEXT UNIQUE NOT NULL,name TEXT NOT NULL,email TEXT NOT NULL,created REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),csrf TEXT NOT NULL,expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS login_challenges(token_hash TEXT PRIMARY KEY,nonce TEXT NOT NULL,expires REAL NOT NULL,attempts INTEGER NOT NULL DEFAULT 0);
    ''')
    try:
        with con:yield con
    finally:con.close()

def cookie_value(headers,name):
    try:
        jar=SimpleCookie();jar.load(headers.get('Cookie',''));item=jar.get(name)
        return item.value if item and re.fullmatch(r'[A-Za-z0-9_-]{20,160}',item.value) else ''
    except Exception:return ''

def cookie(name,value,max_age):
    # Server binds loopback HTTP only. A public HTTPS deployment requires Secure.
    return f'{name}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}'

def session(headers):
    token=cookie_value(headers,SESSION_COOKIE)
    if not token:return None
    with connection() as con:
        row=con.execute('SELECT u.id,u.name,u.email,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>?',(digest(token),time.time())).fetchone()
    return dict(row) if row else None

def public_user(user):return {k:user[k] for k in ('id','name','email')}

def require_user(headers,write=False):
    user=session(headers)
    if not user:raise AccountError('로그인이 필요하거나 만료되었어요. 페이지를 새로고침한 뒤 로그인해 주세요.',401)
    if write and not secrets.compare_digest(headers.get('X-CSRF-Token',''),user['csrf']):
        raise AccountError('계정이 변경되었거나 요청이 만료되었어요. 새로고침해 주세요.',403)
    return user

def status(headers):
    user=session(headers);cid=client_id();ready=google_ready();cookies=[]
    result={'user':public_user(user) if user else None,'csrf':user['csrf'] if user else None,'clientId':cid,'configured':bool(cid and ready)}
    if not cid:result['message']='GOOGLE_CLIENT_ID 설정이 필요해요. README의 구글 로그인 설정을 확인해 주세요.'
    elif not ready:result['message']='로그인 패키지 설치가 필요해요. requirements.txt를 설치해 주세요.'
    else:result['message']='구글 계정으로 로그인하고 검사 결과를 저장하세요.'
    if not user and cid and ready:
        raw=cookie_value(headers,CHALLENGE_COOKIE);now=time.time()
        with connection() as con:
            con.execute('DELETE FROM login_challenges WHERE expires<?',(now,));con.execute('DELETE FROM sessions WHERE expires<?',(now,))
            row=con.execute('SELECT nonce FROM login_challenges WHERE token_hash=? AND expires>? AND attempts<5',(digest(raw),now)).fetchone() if raw else None
            if row:nonce=row['nonce']
            else:
                raw=secrets.token_urlsafe(32);nonce=secrets.token_urlsafe(32)
                con.execute('INSERT INTO login_challenges VALUES(?,?,?,0)',(digest(raw),nonce,now+600))
                cookies.append(cookie(CHALLENGE_COOKIE,raw,600))
        result['nonce']=nonce
    return result,cookies

def verify_google_credential(credential,audience):
    if not isinstance(credential,str) or not 100<len(credential)<16000:raise AccountError('구글 로그인 응답 형식이 올바르지 않습니다.')
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import id_token
        class BoundedRequest(Request):
            def __call__(self,*args,**kwargs):
                kwargs['timeout']=10
                return super().__call__(*args,**kwargs)
        claims=id_token.verify_oauth2_token(credential,BoundedRequest(),audience=audience)
    except ImportError:raise AccountError('구글 로그인 패키지를 먼저 설치해 주세요.',503) from None
    except ValueError:raise AccountError('구글 로그인 검증에 실패했어요. 다시 로그인해 주세요.',401) from None
    except Exception:raise AccountError('구글 인증 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.',503) from None
    if claims.get('iss') not in ('accounts.google.com','https://accounts.google.com') or claims.get('aud')!=audience:
        raise AccountError('이 앱에 발급된 로그인 정보가 아닙니다.',401)
    if not isinstance(claims.get('exp'),(int,float)) or claims['exp']<=time.time():raise AccountError('로그인 정보가 만료되었습니다.',401)
    if not isinstance(claims.get('sub'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,255}',claims['sub']):raise AccountError('구글 계정 식별자를 확인할 수 없습니다.',401)
    return claims

def login(headers,raw):
    cid=client_id()
    if not cid:raise AccountError('GOOGLE_CLIENT_ID를 먼저 설정해 주세요.',503)
    challenge=cookie_value(headers,CHALLENGE_COOKIE)
    with connection() as con:
        row=con.execute('SELECT * FROM login_challenges WHERE token_hash=? AND expires>?',(digest(challenge),time.time())).fetchone()
        if not row or not secrets.compare_digest(headers.get('X-CSRF-Token',''),row['nonce']):raise AccountError('로그인 요청이 만료되었어요. 로그인 창을 다시 열어 주세요.',403)
        if row['attempts']>=5:raise AccountError('로그인 시도가 많아요. 로그인 창을 다시 열어 주세요.',429)
        changed=con.execute('UPDATE login_challenges SET attempts=attempts+1 WHERE token_hash=? AND attempts<5',(digest(challenge),)).rowcount
        if not changed:raise AccountError('로그인 시도가 많아요. 잠시 후 다시 시도해 주세요.',429)
        nonce=row['nonce']
    claims=verify_google_credential(raw.get('credential'),cid)
    if not isinstance(claims.get('nonce'),str) or not secrets.compare_digest(claims['nonce'],nonce):raise AccountError('로그인 요청과 구글 응답이 일치하지 않습니다.',401)
    token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);now=time.time()
    with connection() as con:
        consumed=con.execute('DELETE FROM login_challenges WHERE token_hash=? AND expires>?',(digest(challenge),now)).rowcount
        if not consumed:raise AccountError('이미 사용했거나 만료된 로그인 요청입니다.',401)
        user=con.execute('SELECT * FROM users WHERE google_sub=?',(claims['sub'],)).fetchone()
        name=str(claims.get('name') or 'FolioLab 사용자')[:100];email=str(claims.get('email') or '')[:254]
        if user:
            uid=user['id'];con.execute('UPDATE users SET name=?,email=? WHERE id=?',(name,email,uid))
        else:
            uid=secrets.token_urlsafe(18);con.execute('INSERT INTO users VALUES(?,?,?,?,?)',(uid,claims['sub'],name,email,now))
        old=cookie_value(headers,SESSION_COOKIE)
        if old:con.execute('DELETE FROM sessions WHERE token_hash=?',(digest(old),))
        con.execute('INSERT INTO sessions VALUES(?,?,?,?)',(digest(token),uid,csrf,now+SESSION_SECONDS))
    return {'user':{'id':uid,'name':name,'email':email},'csrf':csrf},[cookie(SESSION_COOKIE,token,SESSION_SECONDS),cookie(CHALLENGE_COOKIE,'',0)]

def logout(headers):
    require_user(headers,write=True)
    with connection() as con:con.execute('DELETE FROM sessions WHERE token_hash=?',(digest(cookie_value(headers,SESSION_COOKIE)),))
    return [cookie(SESSION_COOKIE,'',0),cookie(CHALLENGE_COOKIE,'',0)]
