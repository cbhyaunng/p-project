"""Authentication/ownership integration tests using a mocked Google identity boundary."""
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import accounts as a
import data_service as data
import recommendations as rec
import server

CID='123-test.apps.googleusercontent.com'
class AccountTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        for obj,name,value in [(a,'DB',Path(self.temp.name)/'accounts.sqlite3'),(data,'DB',Path(self.temp.name)/'market.sqlite3')]:
            p=patch.object(obj,name,value);p.start();self.addCleanup(p.stop)
        p=patch.object(a,'client_id',return_value=CID);p.start();self.addCleanup(p.stop)
        p=patch.object(a,'google_ready',return_value=True);p.start();self.addCleanup(p.stop)
    def begin(self):
        status,cookies=a.status({})
        return status,{'Cookie':cookies[0].split(';')[0],'X-CSRF-Token':status['nonce']}
    def login(self,sub='google-A',email='same@example.test'):
        status,h=self.begin()
        with patch.object(a,'verify_google_credential',return_value={'sub':sub,'name':'Test User','email':email,'nonce':status['nonce']}):
            result,cookies=a.login(h,{'credential':'mock-google-token'})
        return result,{'Cookie':cookies[0].split(';')[0],'X-CSRF-Token':result['csrf']}
    def record(self,ident='risk-123',answers=None):
        return {'id':ident,'version':'1.0','createdAt':datetime.now(timezone.utc).isoformat(),'answers':answers or [3]*8+[2,2]}
    def call(self,path,headers=None,raw=None):
        h=object.__new__(server.Handler);h.path=path;h.headers={'Host':'localhost:8765','Origin':'http://localhost:8765','X-Folio-Token':server.TOKEN,**(headers or {})};out=[]
        h.json=lambda code,body:out.append((code,body))
        if raw is None:h.do_GET()
        else:
            payload=json.dumps(raw).encode();h.headers['Content-Length']=str(len(payload));h.rfile=io.BytesIO(payload);h.do_POST()
        return out[0]
    def test_login_status_cookie_properties(self):
        status,cookies=a.status({});self.assertTrue(status['configured']);self.assertIsNone(status['user'])
        for flag in ['HttpOnly','SameSite=Lax','Path=/','Max-Age=600']:self.assertIn(flag,cookies[0])
        self.assertNotIn('credential',status)
    def test_login_and_relogin_restore_same_user_and_records(self):
        u,h=self.login();a.logout(h)
        v,k=self.login();self.assertEqual(u['user']['id'],v['user']['id'])
    def test_email_is_not_the_account_identifier(self):
        u,_=self.login('A');v,_=self.login('B');self.assertNotEqual(u['user']['id'],v['user']['id'])
    def test_session_token_is_hashed_and_google_token_not_stored(self):
        u,h=self.login();token=h['Cookie'].split('=',1)[1]
        with a.connection() as con:
            row=con.execute('SELECT * FROM sessions').fetchone();dump='\n'.join(con.iterdump())
        self.assertEqual(row['token_hash'],a.digest(token));self.assertNotIn(token,dump);self.assertNotIn('mock-google-token',dump)
        self.assertNotIn('csrf',u['user'])
    def test_session_expiry_and_logout(self):
        _,h=self.login();self.assertIsNotNone(a.session(h));a.logout(h);self.assertIsNone(a.session(h))
        _,h=self.login()
        with a.connection() as con:con.execute('UPDATE sessions SET expires=?',(time.time()-1,))
        self.assertIsNone(a.session(h))
    def test_login_requires_csrf_and_matching_nonce(self):
        s,h=self.begin()
        with patch.object(a,'verify_google_credential') as verifier:
            with self.assertRaises(a.AccountError):a.login({'Cookie':h['Cookie']},{'credential':'x'})
            verifier.assert_not_called()
        with patch.object(a,'verify_google_credential',return_value={'sub':'A','nonce':'wrong'}):
            with self.assertRaises(a.AccountError):a.login(h,{'credential':'x'})
    def test_challenge_is_single_use(self):
        s,h=self.begin()
        with patch.object(a,'verify_google_credential',return_value={'sub':'A','nonce':s['nonce']}):
            a.login(h,{'credential':'x'})
            with self.assertRaises(a.AccountError):a.login(h,{'credential':'x'})
    def test_expired_challenge_is_rejected(self):
        _,h=self.begin()
        with a.connection() as con:con.execute('UPDATE login_challenges SET expires=0')
        with self.assertRaises(a.AccountError):a.login(h,{'credential':'x'})
    def test_bad_login_has_bounded_attempts(self):
        _,h=self.begin()
        with patch.object(a,'verify_google_credential',side_effect=a.AccountError('invalid',401)) as verifier:
            for _ in range(6):
                with self.assertRaises(a.AccountError):a.login(h,{'credential':'x'})
            self.assertEqual(verifier.call_count,5)
    def test_forged_or_missing_session_rejected(self):
        self.assertEqual(self.call('/api/account/risk')[0],404)
        self.assertEqual(self.call('/api/research/saved',{'Cookie':'folio_session='+'x'*43})[0],401)
    def test_csrf_from_account_a_cannot_write_into_account_b(self):
        u,h=self.login('A');v,k=self.login('B');k['X-CSRF-Token']=h['X-CSRF-Token']
        self.assertEqual(self.call('/api/auth/logout',k,{})[0],403)
    def test_origin_and_missing_csrf_rejected(self):
        _,h=self.login()
        for extra in [{'Origin':'http://attacker.test'},{'Origin':''},{'X-CSRF-Token':''},{'Host':'attacker.test','Origin':'http://attacker.test'}]:
            self.assertEqual(self.call('/api/auth/logout',{**h,**extra},{})[0],403)
    def test_analysis_legacy_migration_and_ownership(self):
        u,h=self.login('A');v,k=self.login('B');payload={'config':{'mode':'live'}}
        with data.connection() as con:
            con.execute('CREATE TABLE research_runs(id TEXT PRIMARY KEY,created TEXT,payload TEXT)')
            con.execute('INSERT INTO research_runs VALUES(?,?,?)',('legacy','2026',json.dumps(payload)))
        self.assertEqual(rec.saved(owner_id=u['user']['id']),[])
        with data.connection() as con:con.execute('INSERT INTO research_runs VALUES(?,?,?,?)',('owned','2026',json.dumps(payload),u['user']['id']))
        self.assertEqual(len(self.call('/api/research/saved',h)[1]['items']),1)
        self.assertEqual(self.call('/api/research/saved',k)[1]['items'],[])
        self.assertNotEqual(self.call('/api/research/saved/owned',k)[0],200)
        self.assertNotEqual(self.call('/api/research/saved/legacy',h)[0],200)
    def test_jobs_are_owner_scoped(self):
        u,h=self.login('A');v,k=self.login('B')
        with patch.dict(server.JOBS,{'job-x':{'id':'job-x','ownerId':u['user']['id'],'status':'done','result':{'secret':'A-only'}}}):
            self.assertEqual(self.call('/api/jobs/job-x',k)[0],404)
            result=self.call('/api/jobs/job-x',h);self.assertEqual(result[0],200);self.assertNotIn('ownerId',result[1])
    def test_recommend_requires_authenticated_owner(self):
        self.assertEqual(self.call('/api/recommend',raw={})[0],401)
        u,h=self.login()
        with patch.object(server,'start_research',return_value={'job':'x'}) as start:
            self.assertEqual(self.call('/api/recommend',h,{})[0],202)
            start.assert_called_once_with({},owner_id=u['user']['id'])
    def test_google_failure_never_creates_user(self):
        _,h=self.begin()
        with patch.object(a,'verify_google_credential',side_effect=a.AccountError('verification unavailable',503)):
            with self.assertRaises(a.AccountError):a.login(h,{'credential':'invalid'})
        with a.connection() as con:self.assertEqual(con.execute('SELECT COUNT(*) FROM users').fetchone()[0],0)


    def test_removed_questionnaire_routes(self):
        _,h=self.login()
        for path in ['/risk-test','/risk-result','/risk-model.js','/api/account/risk']:
            self.assertEqual(self.call(path,h)[0],404)
        self.assertEqual(self.call('/api/account/risk',h,{'record':self.record()})[0],404)

@unittest.skipUnless(a.google_ready(),'google-auth[requests] installation required for signature tests')
class SignedTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization
        from google.auth import crypt
        private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        pem=private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        cls.public=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        cls.signer=crypt.RSASigner.from_string(pem,key_id='local-test-key')
    def token(self,**changes):
        from google.auth import jwt
        claims={'iss':'https://accounts.google.com','aud':CID,'sub':'123456','iat':int(time.time())-10,'exp':int(time.time())+300,'nonce':'test-nonce'}
        claims.update(changes);return jwt.encode(self.signer,claims).decode()
    def verify(self,token):
        from google.oauth2 import id_token
        with patch.object(id_token,'_fetch_certs',return_value={'local-test-key':self.public}):return a.verify_google_credential(token,CID)
    def test_real_signature_verification(self):self.assertEqual(self.verify(self.token())['sub'],'123456')
    def test_wrong_audience(self):
        with self.assertRaises(a.AccountError):self.verify(self.token(aud='another-client'))
    def test_wrong_issuer(self):
        with self.assertRaises(a.AccountError):self.verify(self.token(iss='https://attacker.test'))
    def test_expired_token(self):
        with self.assertRaises(a.AccountError):self.verify(self.token(iat=int(time.time())-600,exp=int(time.time())-300))
    def test_missing_subject(self):
        with self.assertRaises(a.AccountError):self.verify(self.token(sub=None))
    def test_tampered_signature(self):
        token=self.token();parts=token.split('.');parts[2]=('A' if parts[2][0]!='A' else 'B')+parts[2][1:]
        with self.assertRaises(a.AccountError):self.verify('.'.join(parts))
    def test_certificate_network_error_is_not_login(self):
        from google.oauth2 import id_token
        with patch.object(id_token,'_fetch_certs',side_effect=TimeoutError()):
            with self.assertRaises(a.AccountError) as ctx:a.verify_google_credential(self.token(),CID)
        self.assertEqual(ctx.exception.status,503)
