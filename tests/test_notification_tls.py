import io
import json
import os
import ssl
import unittest
import urllib.error
from unittest.mock import patch

from event_monitor import tls
from event_monitor.notifications import TelegramError, telegram_call


class NotificationTLSTests(unittest.TestCase):
    def test_context_enforces_chain_and_hostname_verification(self):
        context = tls.verified_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertGreater(context.cert_store_stats()['x509_ca'], 50)
        self.assertTrue(context.verify_flags & ssl.VERIFY_X509_STRICT)

    def test_bundle_loads_even_without_system_roots(self):
        with patch.object(ssl.SSLContext, 'load_default_certs'):
            context = tls.verified_context()
        self.assertGreater(context.cert_store_stats()['x509_ca'], 50)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_system_roots_are_still_loaded_for_enterprise_proxy(self):
        with patch.object(ssl.SSLContext, 'load_default_certs', autospec=True) as load:
            tls.verified_context()
        load.assert_called_once()

    def test_proxy_and_ca_environment_values_are_not_logged(self):
        with patch.dict(os.environ, {'HTTPS_PROXY': 'http://privateuser:secret@host:1234',
                                     'SSL_CERT_FILE': 'C:/private/secret.pem'}):
            details = tls.trust_diagnostics()
        self.assertTrue(details['https_proxy_configured'])
        self.assertTrue(details['ssl_cert_file_env_set'])
        serialized = json.dumps(details)
        for value in ('privateuser', 'secret', '1234'):
            self.assertNotIn(value, serialized)

    def test_original_verify_fields_are_retained_without_url_or_token(self):
        error = ssl.SSLCertVerificationError(1, 'https://host/bot123:secret recipient 987654')
        error.verify_code = 20
        error.verify_message = 'unable to get local issuer certificate'
        def fail(*args, **kwargs):
            raise urllib.error.URLError(error)
        with self.assertRaises(TelegramError) as caught:
            telegram_call('123:secret', 'sendMessage', {'chat_id': '987654'}, opener=fail)
        diagnostic = caught.exception.diagnostics
        self.assertEqual(diagnostic['exception_type'], 'SSLCertVerificationError')
        self.assertEqual(diagnostic['outer_exception_type'], 'URLError')
        self.assertEqual(diagnostic['verify_code'], 20)
        self.assertEqual(diagnostic['verify_message'], error.verify_message)
        rendered = str(caught.exception) + json.dumps(diagnostic)
        for private in ('123:secret', '987654', 'https://host'):
            self.assertNotIn(private, rendered)

    def test_nonstandard_verify_message_is_not_reflected(self):
        error = ssl.SSLCertVerificationError(1, 'secret')
        error.verify_code = 62
        error.verify_message = 'Hostname mismatch, certificate not valid for 123:secret recipient 987654'
        diagnostic = tls.error_diagnostics(error, {})
        self.assertEqual(diagnostic['verify_code'], 62)
        self.assertNotIn('secret', json.dumps(diagnostic))
        self.assertNotIn('987654', json.dumps(diagnostic))

    def test_real_delivery_passes_explicit_verified_context(self):
        with patch('urllib.request.urlopen', return_value=io.BytesIO(b'{"ok":true,"result":{}}')) as opener:
            telegram_call('123:secret', 'getMe', {})
        context = opener.call_args.kwargs['context']
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_probe_does_not_read_credentials_or_call_bot_api(self):
        response = io.BytesIO(b'')
        response.status = 200
        with patch('urllib.request.OpenerDirector.open', return_value=response) as opener:
            result = tls.probe()
        self.assertTrue(result['ok'])
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.telegram.org/')
        self.assertEqual(request.method, 'HEAD')
        self.assertIsNone(request.data)

    def test_probe_verification_failure_is_not_success(self):
        error = ssl.SSLCertVerificationError(1, 'private data')
        error.verify_code = 10
        error.verify_message = 'certificate has expired'
        with patch('urllib.request.OpenerDirector.open', side_effect=urllib.error.URLError(error)):
            result = tls.probe()
        self.assertFalse(result['ok'])
        self.assertEqual(result['diagnostics']['verify_code'], 10)
        self.assertNotIn('private data', json.dumps(result))
