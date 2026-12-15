import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import base64
from google.auth import crypt, jwt
from cryptography.hazmat.primitives.asymmetric import rsa

import ai_connection as conn
import openai_ai as ai


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        setting = patch.object(conn, 'ROOT', Path(tmp.name) / 'plans')
        setting.start()
        self.addCleanup(setting.stop)
        self.addCleanup(conn.select, None)
        self.addCleanup(conn.pending.clear)
        self.addCleanup(conn.tickets.clear)
        self.user = dict(id='A', csrf='session1')
        self.origin = 'http://localhost:8765'
        conn.write(conn.path('A'), dict(mode='plus', access_token='test-plan',
                   expires=time.time()+600, refresh_token='test-refresh', client_id='issued',
                   scope=conn.SCOPES, sub='subA'))
        conn.select('A')

    def test_owner_and_mode(self):
        self.assertEqual(ai.credential(),'test-plan')
        self.assertNotIn('access_token',conn.info('A'))
        self.assertEqual(conn.path('A').stat().st_mode & 0o777, 0o600)
        conn.select('B')
        self.assertFalse(conn.plus())
        with self.assertRaises(conn.AIError):
            conn.save_mode('B','plus')
        conn.select('B','plus')
        with self.assertRaises(conn.AIError):
            ai.credential()
        with self.assertRaises(conn.AIError):
            conn.select('B','auto')

    def test_authentication(self):
        user=dict(id='B',csrf='session2')
        params=parse_qs(urlparse(conn.begin(user,self.origin)['url']).query)
        self.assertEqual(params['client_id'],['dynamic_agent_client'])
        self.assertEqual(params['redirect_uri'],['http://127.0.0.1:8765/auth/callback'])
        query=dict(state=params['state'],code=['test-code'],client_id=['issued-b'])
        target=conn.callback(query)
        with self.assertRaises(conn.AIError):
            conn.callback(query)
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        def encode_int(x):
            return base64.urlsafe_b64encode(x.to_bytes((x.bit_length()+7)//8, 'big')).decode().rstrip('=')
        numbers=key.public_key().public_numbers()
        jwk=dict(kty='RSA',n=encode_int(numbers.n),e=encode_int(numbers.e))
        jwk['kid']='test'
        claims=dict(sub='subB',aud='issued-b',nonce=params['nonce'][0],iss=conn.AUTH,exp=int(time.time())+300)
        claims['iat']=int(time.time())
        signer=crypt.RSASigner(key, 'test')
        token=jwt.encode(signer,claims).decode()
        other=crypt.RSASigner(rsa.generate_private_key(public_exponent=65537,key_size=2048),'test')
        invalid=[jwt.encode(other,claims)]
        for change in [dict(aud='wrong'),dict(iss='wrong'),dict(exp=1),dict(nonce='wrong')]:
            invalid.append(jwt.encode(signer,{**claims,**change}))
        for bad in invalid:
            with patch.object(conn,'discovery',return_value={'jwks_uri':'test'}), patch.object(
                    conn,'auth_request',return_value=dict(keys=[jwk])), self.assertRaises(conn.AIError):
                conn.validate(bad.decode(),dict(client='issued-b',nonce=claims['nonce']))
        with patch.object(conn,'auth_request',side_effect=[
                dict(access_token='B-token',token_type='Bearer',scope=conn.SCOPES,id_token=token,expires_in=3600),
                dict(issuer=conn.AUTH,jwks_uri=conn.AUTH+'/keys'),dict(keys=[jwk])]):
            result=conn.finish(user,target.split('=')[-1])
        self.assertTrue(result['first'])
        self.assertEqual(conn.load('B')['access_token'],'B-token')
        self.assertEqual(conn.load('A')['access_token'],'test-plan')
        again=parse_qs(urlparse(conn.begin(user,self.origin)['url']).query)
        self.assertEqual(again['client_id'],['issued-b'])
        self.assertEqual(again['ext_agent_host_id'],params['ext_agent_host_id'])

    def test_bad_session_scope_and_callback(self):
        with self.assertRaises(conn.AIError):
            conn.callback({'state':['bad']})
        params=parse_qs(urlparse(conn.begin(self.user,self.origin)['url']).query)
        ticket=conn.callback(dict(state=params['state'],code=['code'])).split('=')[-1]
        with self.assertRaises(conn.AIError):
            conn.finish(dict(id='A',csrf='other'),ticket)
        with patch.object(conn,'auth_request',return_value={'scope':'openid'}),self.assertRaises(conn.AIError):
            conn.grant(dict(client_id='issued'))

    def test_refresh_disconnect_and_no_fallback(self):
        conn.write(conn.path('A'),dict(conn.load('A'),expires=1))
        with patch.object(conn,'auth_request',return_value=dict(token_type='Bearer',access_token='new',
                          refresh_token='rotated',expires_in=3600)):
            self.assertEqual(conn.token(),'new')
        self.assertEqual(conn.load('A')['refresh_token'],'rotated')
        with patch.object(conn,'auth_request',side_effect=[dict(issuer=conn.AUTH,revocation_endpoint=conn.AUTH+'/revoke'),{}]):
            conn.disconnect('A')
        self.assertEqual(conn.info('A')['mode'],'plus')
        with patch.object(ai,'api_key') as api,self.assertRaises(conn.AIError):
            ai.credential()
        api.assert_not_called()

    def test_stream_and_catalog(self):
        opener=MagicMock()
        stream=opener.open.return_value.__enter__
        stream.side_effect=[io.BytesIO(b'{"models":[{"visibility":"list","slug":"gpt-5.4"}]}'),
                            io.BytesIO(b'data: {"type":"response.completed","response":{"status":"completed"}}\n\n')]
        with patch.object(ai.urllib.request,'build_opener',return_value=opener):
            self.assertTrue(ai.check_connection()['connected'])
            result=ai.call('/responses',dict(stream=False,max_output_tokens=12))
        self.assertEqual(result['status'],'completed')
        self.assertTrue(opener.open.call_args_list[0].args[0].full_url.endswith('/models'))
        req=opener.open.call_args.args[0]
        self.assertEqual(req.get_header('Authorization'),'Bearer test-plan')
        self.assertEqual(json.loads(req.data),dict(stream=True,store=False))
        with self.assertRaises(conn.AIError):
            conn.completed(io.BytesIO(b'data: [DONE]\n'))

    def test_limit_does_not_charge_api(self):
        opener=MagicMock()
        opener.open.side_effect=HTTPError('test',429,'limit',{},None)
        with patch.object(ai.urllib.request,'build_opener',return_value=opener),patch.object(ai,'api_key') as api:
            with self.assertRaisesRegex(conn.AIError,'ChatGPT 사용 한도'):
                ai.call('/responses',{})
            api.assert_not_called()
            self.assertEqual(opener.open.call_count,1)

    def test_server_requires_separate_permissions(self):
        import server
        handler=object.__new__(server.Handler)
        handler.path='/api/recommend'
        handler.headers={'Origin':self.origin,'Host':'localhost:8765','X-Folio-Token':server.TOKEN,
                         'Content-Length':'2','X-CSRF-Token':self.user['csrf']}
        handler.json=MagicMock()
        with patch.object(server.accounts,'session',return_value=self.user),patch.object(server,'start_research') as run:
            for mode,header in [('plus','X-Plan-Consent'),('api','X-API-Consent')]:
                handler.headers['X-AI-Mode']=mode
                handler.rfile=io.BytesIO(b'{}')
                handler.do_POST()
                self.assertEqual(handler.json.call_args.args[0],400)
                run.assert_not_called()
                handler.headers[header]='yes'
                handler.rfile=io.BytesIO(b'{}')
                handler.do_POST()
                self.assertEqual(handler.json.call_args.args[0],202)
                run.assert_called_once()
                run.reset_mock()
                del handler.headers[header]

    def test_background_job_keeps_original_owner_and_mode(self):
        import server
        import threading
        observed=[]
        gate=threading.Event()
        done=threading.Event()
        def run(*args,**kwargs):
            gate.wait(3)
            observed.append(conn.current.get())
            done.set()
            return {}
        with patch.object(server,'JOBS',{}),patch.object(server.stock_analysis,'validate'),patch.object(server.stock_analysis,'run',side_effect=run):
            server.start_research({'kind':'stock'},'A')
            conn.select('B','api')
            gate.set()
            self.assertTrue(done.wait(3))
            self.assertEqual(observed,[('A','plus')])
