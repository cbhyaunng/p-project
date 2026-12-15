"""Local Sign in with ChatGPT. Never pass OAuth credentials to CLI tools or the browser."""
import base64
import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
import urllib.request
import uuid
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlencode, urlparse

AUTH = 'https://auth.openai.com'
RESOURCE = 'https://api.openai.com/v1'
SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
ROOT = Path(__file__).resolve().parent / 'data' / 'ai-private'
current = ContextVar('ai_connection', default=(None, 'api'))
lock = threading.RLock()
pending = {}
tickets = {}


class AIError(Exception):
    pass


def plus():
    return current.get()[1] == 'plus'


def path(owner):
    if not owner:
        raise AIError('로그인이 필요합니다.')
    return ROOT / (hashlib.sha256(str(owner).encode()).hexdigest() + '.json')


def load(owner):
    with lock:
        try:
            return json.loads(path(owner).read_text())
        except FileNotFoundError:
            return {}
        except (ValueError, OSError):
            raise AIError('AI 설정을 읽을 수 없습니다. 연결 파일을 확인하세요.') from None


def write(target, value):
    ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=ROOT, mode='w', delete=False) as f:
        try:
            json.dump(value, f)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(f.name, target)
        finally:
            Path(f.name).unlink(missing_ok=True)


def select(owner, mode=None):
    if mode is None:
        mode = load(owner).get('mode', 'api') if owner else 'api'
    if mode not in ('api', 'plus') or (mode == 'plus' and not owner):
        raise AIError('AI 연결 방식을 확인하세요.')
    current.set((owner, mode))


def info(owner):
    data = load(owner)
    return dict(mode=data.get('mode', 'api'), linked=bool(data.get('access_token')),
                email=data.get('email', '') if data.get('access_token') else '')


def save_mode(owner, mode):
    with lock:
        data = load(owner)
        if mode not in ('api', 'plus') or (mode == 'plus' and not data.get('access_token')):
            raise AIError('먼저 ChatGPT를 연결하세요.')
        write(path(owner), dict(data, mode=mode))
        return info(owner)


def begin(user, origin):
    try:
        from google.auth import jwt
        import cryptography
    except ImportError:
        raise AIError('requirements.txt 의 google-auth 및 cryptography를 설치하세요.') from None
    with lock:
        host = ROOT / 'host'
        if not host.exists():
            write(host, uuid.uuid4().urn)
        saved = load(user['id'])
        verifier, state, nonce = (secrets.token_urlsafe(48) for _ in range(3))
        callback = 'http://127.0.0.1:' + str(urlparse(origin).port) + '/auth/callback'
        params = dict(client_id=saved.get('client_id', 'dynamic_agent_client'),
                      ext_agent_host_id=json.loads(host.read_text()), response_type='code',
                      redirect_uri=callback, scope=SCOPES, resource=RESOURCE, state=state,
                      nonce=nonce, code_challenge_method='S256',
                      code_challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='))
        if 'client_id' not in saved:
            params['agent_name_hint'] = 'Finvestige'
        elif saved.get('email'):
            params['login_hint'] = saved['email']
        for table in (pending, tickets):
            for key, item in list(table.items()):
                if item['expires'] < time.time() or item['owner'] == user['id']:
                    table.pop(key)
        pending[state] = dict(owner=user['id'], csrf=user['csrf'], origin=origin, expires=time.time()+600,
                              nonce=nonce, verifier=verifier, callback=callback, client=saved.get('client_id'))
        return {'url': AUTH + '/api/accounts/authorize?' + urlencode(params)}


def callback(query):
    # 127.0.0.1 cannot read localhost cookies. Exchange only after a same-session POST.
    with lock:
        item = pending.pop(query.get('state', [''])[0], None)
        if not item or item['expires'] < time.time():
            raise AIError('만료되었거나 잘못된 로그인 요청입니다.')
        client = query.get('client_id', [item['client']])[0]
        if ('error' in query or not query.get('code') or not client or client == 'dynamic_agent_client'
                or item['client'] and client != item['client']):
            return item['origin'] + '/mypage#ai-denied'
        ticket = secrets.token_urlsafe(32)
        tickets[ticket] = dict(item, client=client, code=query['code'][0], expires=time.time()+90)
        return item['origin'] + '/mypage#ai-finish=' + ticket


def auth_request(url, form=None):
    from openai_ai import tls_context, NoRedirect
    if not url.startswith(AUTH + '/'):
        raise AIError('인증 주소를 확인하지 못했습니다.')
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                             urllib.request.HTTPSHandler(context=tls_context()))
        with opener.open(url, data=urlencode(form).encode() if form else None, timeout=15) as response:
            raw = response.read(500001)
            if len(raw) <= 500000:
                return json.loads(raw) if raw else {}
    except (OSError, ValueError):
        pass
    raise AIError('ChatGPT 인증 요청에 실패했습니다. 네트워크와 계정 권한을 확인하고 다시 연결하세요.')


def discovery():
    config = auth_request(AUTH + '/.well-known/openid-configuration')
    if config.get('issuer') != AUTH:
        raise AIError('ChatGPT 인증 발급자가 올바르지 않습니다.')
    return config


def validate(token, item):
    from google.auth import jwt, exceptions
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    def number(encoded):
        return int.from_bytes(base64.urlsafe_b64decode(encoded + '==='), 'big')

    try:
        header = jwt.decode_header(token)
        if header['alg'] != 'RS256' or not header['kid']:
            raise ValueError
        keys = auth_request(discovery()['jwks_uri'])['keys']
        key, = [k for k in keys if k.get('kid') == header['kid'] and k['kty'] == 'RSA'
                and k.get('use', 'sig') == 'sig' and k.get('alg', 'RS256') == 'RS256']
        public = rsa.RSAPublicNumbers(number(key['e']), number(key['n'])).public_key()
        pem = public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        claims = jwt.decode(token, certs={header['kid']: pem})
        audience = claims['aud']
        if isinstance(audience, list):
            if item['client'] not in audience or claims.get('azp') != item['client']:
                raise ValueError
        elif audience != item['client']:
            raise ValueError
        now = time.time()
        if (claims['iss'] == AUTH and claims['nonce'] == item['nonce']
                and isinstance(claims['sub'], str) and claims['sub']
                and claims.get('azp', item['client']) == item['client']
                and claims.get('nbf', 0) <= now < claims['exp']):
            return claims
    except (exceptions.GoogleAuthError, KeyError, TypeError, ValueError, AttributeError, OverflowError):
        pass
    raise AIError('ChatGPT 계정 검증에 실패했습니다.')


def grant(data, **form):
    result = auth_request(AUTH + '/api/accounts/oauth/token',
                          dict(client_id=data['client_id'], resource=RESOURCE, **form))
    scopes = result.get('scope', data.get('scope', ''))
    if not {'resource.invoke', 'chatgpt.tokens.use.direct'} <= set(scopes.split()):
        raise AIError('ChatGPT 구독 사용 권한이 없습니다. 권한을 승인하고 다시 연결하세요.')
    if not result.get('access_token') or result.get('token_type','').lower() != 'bearer':
        raise AIError('ChatGPT 토큰을 확인할 수 없습니다.')
    return dict(data, scope=scopes, access_token=result['access_token'],
                refresh_token=result.get('refresh_token') or data.get('refresh_token'),
                id_token=result.get('id_token'), expires=time.time()+int(result.get('expires_in',0)))


def finish(user, ticket):
    with lock:
        item = tickets.pop(ticket, None)
        if not item or item['owner'] != user['id'] or item['csrf'] != user['csrf'] or item['expires'] < time.time():
            raise AIError('연결을 시작한 계정에서 다시 시도하세요.')
        data = grant(dict(client_id=item['client']), grant_type='authorization_code',
                     code=item['code'], code_verifier=item['verifier'], redirect_uri=item['callback'])
        claims = validate(data.pop('id_token'), item)
        old = load(user['id'])
        if old.get('sub', claims['sub']) != claims['sub']:
            raise AIError('기존에 연결한 ChatGPT 계정과 다릅니다.')
        data.update(mode='plus', sub=claims['sub'], email=claims.get('email',''))
        write(path(user['id']), data)
        return dict(info(user['id']), first='sub' not in old)


def disconnect(owner):
    with lock:
        old = load(owner)
        if old.get('refresh_token'):
            auth_request(discovery()['revocation_endpoint'], dict(token=old['refresh_token'],
                         token_type_hint='refresh_token', client_id=old['client_id']))
        # Keep registration for reauthorization. Never silently revert to paid API.
        write(path(owner), {k:v for k,v in old.items() if k in ('mode','sub','client_id')})
        for table in (pending,tickets):
            for key,item in list(table.items()):
                if item['owner'] == owner:
                    table.pop(key)
        return info(owner)


def token():
    owner, mode = current.get()
    with lock:
        data = load(owner)
        if mode != 'plus' or not data.get('access_token'):
            raise AIError('마이페이지에서 ChatGPT를 연결하세요. 유료 API로 자동 전환하지 않습니다.')
        if data['expires'] < time.time()+90:
            if not data.get('refresh_token'):
                raise AIError('ChatGPT에 다시 로그인하세요.')
            data = grant(data, grant_type='refresh_token', refresh_token=data['refresh_token'])
            data.pop('id_token', None)
            write(path(owner), data)
        return data['access_token']


def completed(stream):
    total = 0
    for line in stream:
        total += len(line)
        if total > 8_000_000:
            raise AIError('ChatGPT 응답 크기 제한을 초과했습니다.')
        if line.startswith(b'data:'):
            raw = line[5:].strip()
            if raw == b'[DONE]':
                break
            event = json.loads(raw)
            if event.get('type') == 'response.completed' and isinstance(event.get('response'), dict):
                return event['response']
            if event.get('type') in ('error','response.failed','response.incomplete'):
                break
    raise AIError('ChatGPT 응답이 완료되지 않았습니다. 모델 권한과 사용량을 확인하세요.')
