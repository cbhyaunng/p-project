import io
import json
import os
import ssl
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError, URLError
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openai_ai as ai
import server


class OpenAIClient(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret-not-a-real-key'})
        self.env.start()
        ai.begin_run()

    def tearDown(self):
        self.env.stop()

    def response(self, **extra):
        return dict({'id': 'resp_test', 'status': 'completed', 'model': ai.MODEL,
                     'output': [{'type': 'reasoning', 'summary': []},
                                {'type': 'message', 'content': [{'type': 'output_text', 'text': '{"ok":true}'}]}],
                     'usage': {'input_tokens': 120, 'output_tokens': 45,
                               'input_tokens_details': {'cached_tokens': 20},
                               'output_tokens_details': {'reasoning_tokens': 30}}}, **extra)

    def test_responses_contract_and_usage(self):
        with patch.object(ai, 'call', return_value=self.response()) as call:
            self.assertEqual(ai.chat(ai.MODEL, {'type': 'object'}, {'risk': 3}, 'Choose.'), {'ok': True})
        path, body = call.call_args.args
        self.assertEqual(path, '/responses')
        self.assertEqual(body['model'], 'gpt-5.4')
        self.assertEqual(body['reasoning'], {'effort': 'low'})
        self.assertFalse(body['store'])
        self.assertTrue(body['text']['format']['strict'])
        self.assertEqual(body['max_output_tokens'], 2048)
        self.assertNotIn('temperature', body)
        self.assertNotIn('seed', body)
        self.assertNotIn('test-secret', json.dumps(body))
        self.assertEqual(ai.usage()['inputTokens'], 120)
        self.assertEqual(ai.usage()['outputTokens'], 45)
        self.assertEqual(ai.usage()['reasoningTokens'], 30)

    def test_incomplete_refusal_invalid_and_empty_output(self):
        cases = [self.response(status='incomplete'),
                 self.response(output=[{'type': 'message', 'content': [{'type': 'refusal'}]}]),
                 self.response(output=[{'type': 'message', 'content': [{'type': 'output_text', 'text': 'not json'}]}]),
                 self.response(output=[])]
        for response in cases:
            with self.subTest(response=response), patch.object(ai, 'call', return_value=response):
                with self.assertRaises(ai.AIError):
                    ai.chat(ai.MODEL, {}, {}, '')
        self.assertEqual(ai.usage()['calls'], 4)  # Failed generations can still be billed.

    def test_auth_header_fixed_endpoint_and_timeout(self):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(self.response()).encode()
        with patch.object(ai.urllib.request, 'build_opener', return_value=opener):
            ai.call('/responses', {'model': ai.MODEL})
        req = opener.open.call_args.args[0]
        self.assertEqual(req.full_url, 'https://api.openai.com/v1/responses')
        self.assertEqual(req.get_header('Authorization'), 'Bearer test-secret-not-a-real-key')
        self.assertEqual(opener.open.call_args.kwargs['timeout'], 90)
        with self.assertRaises(ai.AIError):
            ai.call('https://untrusted.invalid/')

    def test_http_errors_are_redacted_without_retry(self):
        for code in [400, 401, 403, 404, 429, 500]:
            opener = MagicMock()
            opener.open.side_effect = HTTPError(ai.BASE, code, 'test-secret-not-a-real-key', {}, io.BytesIO(b'secret'))
            with self.subTest(code=code), patch.object(ai.urllib.request, 'build_opener', return_value=opener):
                with self.assertRaises(ai.AIError) as error:
                    ai.call('/responses', {})
                self.assertNotIn('test-secret', str(error.exception))
                self.assertEqual(opener.open.call_count, 1)

    def test_timeout_without_retry(self):
        opener = MagicMock()
        opener.open.side_effect = URLError('test-secret-not-a-real-key')
        with patch.object(ai.urllib.request, 'build_opener', return_value=opener):
            with self.assertRaises(ai.AIError) as error:
                ai.call('/responses', {})
        self.assertNotIn('test-secret', str(error.exception))
        self.assertEqual(opener.open.call_count, 1)

    def test_tls_context_loads_bundle_and_preserves_verification(self):
        import certifi
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        # Some runtimes preload a local CA even on a fresh client context.
        initial = context.cert_store_stats()['x509_ca']
        with patch.object(ai.ssl, 'create_default_context', return_value=context):
            self.assertIs(ai.tls_context(), context)
        self.assertGreater(context.cert_store_stats()['x509_ca'], initial)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_tls_and_timeout_errors_are_distinct_and_redacted(self):
        cases = [(ssl.SSLCertVerificationError(1, 'test-secret'), '인증서'),
                 (TimeoutError('test-secret'), '시간이 초과'),
                 (OSError('test-secret'), '네트워크')]
        for reason, message in cases:
            for error in (reason, URLError(reason)):
                with self.subTest(error=type(error).__name__, reason=type(reason).__name__):
                    opener = MagicMock()
                    opener.open.side_effect = error
                    with patch.object(ai.urllib.request, 'build_opener', return_value=opener):
                        with self.assertRaises(ai.AIError) as caught:
                            ai.call('/responses', {})
                    self.assertIn(message, str(caught.exception))
                    self.assertNotIn('test-secret', str(caught.exception))
                    self.assertEqual(opener.open.call_count, 1)

    def test_env_file_and_environment_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.env'
            path.write_text('# comment\nUNRELATED=ignored\nOPENAI_API_KEY="file-key"\n')
            with patch.object(ai, 'ENV_FILE', path):
                self.assertEqual(ai.api_key(), 'test-secret-not-a-real-key')
                with patch.dict(os.environ, {'OPENAI_API_KEY': ''}):
                    self.assertEqual(ai.api_key(), 'file-key')
                    path.write_text('OPENAI_API_KEY=\n')
                    self.assertFalse(ai.status()['configured'])
                    path.write_text('OPENAI_API_KEY=bad key\n')
                    with self.assertRaises(ai.AIError):
                        ai.api_key()

    def test_configured_is_not_connected_and_no_generation_check(self):
        with patch.object(ai, 'call', return_value={'id': ai.MODEL}) as call:
            status = ai.status()
            self.assertTrue(status['configured'])
            self.assertFalse(status['connected'])
            call.assert_not_called()
            self.assertTrue(ai.check_connection()['connected'])
            call.assert_called_once_with('/models/' + ai.MODEL, timeout=15)
        self.assertNotIn('test-secret', json.dumps(status))
        self.assertEqual(ai.usage()['calls'], 0)

    def test_other_model_rejected(self):
        with self.assertRaises(ai.AIError):
            ai.model_info('another-model')

    def test_usage_isolated_per_worker_and_reset(self):
        ai.record_usage(self.response())
        values = []
        def worker():
            ai.begin_run()
            values.append(ai.usage()['calls'])
            ai.record_usage(self.response())
            ai.record_usage(self.response())
            values.append(ai.usage()['calls'])
        thread = threading.Thread(target=worker)
        thread.start(); thread.join()
        self.assertEqual(values, [0, 2])
        self.assertEqual(ai.usage()['calls'], 1)
        ai.begin_run()
        self.assertEqual(ai.usage()['calls'], 0)

    def test_check_endpoint_requires_local_token(self):
        h = object.__new__(server.Handler)
        h.path = '/api/ai/check'
        h.headers = {'Content-Length': '2'}
        h.rfile = io.BytesIO(b'{}')
        result = []
        h.json = lambda code, body: result.append((code, body))
        with patch.object(ai, 'check_connection') as check:
            h.do_POST()
            check.assert_not_called()
        self.assertEqual(result[0][0], 403)
        h.headers['X-Folio-Token'] = server.TOKEN
        with patch.object(ai, 'check_connection', return_value={'connected': True}):
            h.do_POST()
        self.assertEqual(result[-1], (200, {'connected': True}))


if __name__ == '__main__':
    unittest.main()
