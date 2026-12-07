"""Verified HTTPS and allowlisted diagnostics: never log URLs or proxy values."""
import os
from pathlib import Path
import ssl
import sys
import urllib.error
import urllib.request
import certifi


# OpenSSL supplies these messages, but custom openers/exceptions may contain
# arbitrary text. Do not serialize an exception's str/repr/args or unknown text.
_VERIFY_MESSAGES = frozenset({
    'unable to get issuer certificate', 'unable to get local issuer certificate',
    'unable to verify the first certificate', 'certificate has expired',
    'certificate is not yet valid', 'self-signed certificate',
    'self-signed certificate in certificate chain', 'certificate signature failure',
    'certificate revoked', 'certificate rejected', 'certificate not trusted',
    'unsupported certificate purpose', 'unsuitable certificate purpose',
    'invalid CA certificate', 'path length constraint exceeded',
    'unhandled critical extension', 'Missing Authority Key Identifier',
    'Missing Subject Key Identifier', 'CA cert does not include key usage extension',
    'Basic Constraints of CA cert not marked critical',
    'key usage does not include certificate signing', 'certificate chain too long',
    'EE certificate key too weak', 'CA certificate key too weak',
    'CA signature digest algorithm too weak',
})


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verified_context():
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
    # Keep system/enterprise trust and supplement it with a shipped public root
    # bundle. Windows may populate public roots lazily; OpenSSL cannot perform
    # Windows' automatic root retrieval. No verification flags are relaxed.
    context.load_verify_locations(cafile=certifi.where())
    # urllib's default context advertises HTTP/1.1; preserve that with an
    # explicitly supplied context (no HTTP/2 support in http.client).
    context.set_alpn_protocols(['http/1.1'])
    return context


def trust_diagnostics(context=None):
    paths = ssl.get_default_verify_paths()
    return {
        'ca_source': ('certifi:Mozilla+windows:ROOT+CA+openssl:default_verify_paths'
                      if sys.platform == 'win32' else 'certifi:Mozilla+openssl:default_verify_paths'),
        'bundled_ca': True,
        'ca_bundle_exists': Path(certifi.where()).is_file(),
        'ca_bundle_version': certifi.__version__,
        'openssl': ssl.OPENSSL_VERSION,
        'ssl_cert_file_env_set': bool(os.environ.get(paths.openssl_cafile_env)),
        'ssl_cert_dir_env_set': bool(os.environ.get(paths.openssl_capath_env)),
        'default_cafile_exists': bool(paths.cafile),
        'default_capath_exists': bool(paths.capath),
        # Values may contain proxy credentials. Record presence only.
        'https_proxy_configured': bool(urllib.request.getproxies().get('https')),
        'proxy_source': 'urllib:environment_or_windows_internet_settings',
        'no_proxy_configured': bool(urllib.request.getproxies().get('no')),
        'check_hostname': context.check_hostname if context is not None else None,
        'verify_mode': int(context.verify_mode) if context is not None else None,
        'verify_flags': int(context.verify_flags) if context is not None else None,
        'certificate_store_stats': context.cert_store_stats() if context is not None else None,
    }


def error_diagnostics(exc, trust):
    reason = exc
    # URLError wraps the SSLCertVerificationError in reason. Other network
    # layers may wrap it via cause/context; never stringify any of them.
    seen = set()
    for _ in range(8):
        if id(reason) in seen or isinstance(reason, ssl.SSLError):
            break
        seen.add(id(reason))
        nested = (reason.reason if isinstance(reason, urllib.error.URLError)
                  else reason.__cause__ or reason.__context__)
        if not isinstance(nested, BaseException):
            break
        reason = nested
    code = getattr(reason, 'verify_code', None)
    message = getattr(reason, 'verify_message', None)
    return {
        **trust,
        'outer_exception_type': type(exc).__name__,
        'exception_type': type(reason).__name__,
        'verify_code': code if type(code) is int else None,
        'verify_message': (message if type(message) is str and message in _VERIFY_MESSAGES
                           else 'nonstandard verification message omitted' if message is not None else None),
    }


def probe():
    """Public HTTPS only. Does not read notification config or call Bot API."""
    context = None
    trust = trust_diagnostics()
    try:
        context = verified_context()
        trust = trust_diagnostics(context)
        # No bot token, recipient, payload, redirect, or HTTP response is needed
        # to confirm TLS. Use urllib for the same proxy path as delivery.
        request = urllib.request.Request('https://api.telegram.org/', method='HEAD')
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect())
        with opener.open(request, timeout=8) as response:
            return {'ok': True, 'trust': trust, 'http_status': response.status}
    except urllib.error.HTTPError as exc:
        # An HTTP error still proves that the TLS handshake verified.
        status = exc.code
        exc.close()
        return {'ok': True, 'trust': trust, 'http_status': status}
    except Exception as exc:
        return {'ok': False, 'diagnostics': error_diagnostics(exc, trust)}
