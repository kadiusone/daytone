import asyncio
import ipaddress
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kadius_clock import net

URL = 'https://covers.example/first'


def response(status=200, location=None, length=None, chunks=(), delay=0):
    async def iter_chunked(_):
        for chunk in chunks:
            if delay:
                await asyncio.sleep(delay)
            yield chunk

    def raise_for_status():
        if status >= 400:
            raise OSError('HTTP error')

    return SimpleNamespace(status=status, headers={'Location': location} if location else {},
                           content_length=length, content=SimpleNamespace(iter_chunked=iter_chunked),
                           raise_for_status=raise_for_status)


class CoverDownloadTests(unittest.TestCase):
    def setUp(self):
        self.requests = []

    def transport(self, responses, delay=0):
        replies = iter(responses)

        @asynccontextmanager
        async def get(url, **kwargs):
            self.requests.append(str(url))
            self.assertFalse(kwargs['allow_redirects'])
            if delay:
                await asyncio.sleep(delay)
            yield next(replies)

        return patch('aiohttp.ClientSession.get', side_effect=get)

    def test_refuses_downgrade_and_internal_redirect_before_next_request(self):
        for location in ('http://covers.example/next', 'file:///tmp/cover',
                         'https://user:pass@covers.example/next', 'https://127.0.0.1/next',
                         '//[::1]/next', 'https://[::ffff:10.0.0.1]/next'):
            with self.subTest(location=location), self.transport([response(302, location)]):
                self.requests.clear()
                with self.assertRaises((ValueError, OSError)):
                    net.fetch_cover(URL, limit=8)
                self.assertEqual(self.requests, [URL])

    def test_rejects_nonpublic_initial_ip_without_sending_request(self):
        for host in ('10.0.0.1', '169.254.169.254', '100.64.0.1', '224.0.0.1', '[fc00::1]'):
            with self.subTest(host=host), self.transport([]):
                with self.assertRaises((ValueError, OSError)):
                    net.fetch_cover(f'https://{host}/first', limit=8)
                self.assertEqual(self.requests, [])

    def test_resolver_rejects_any_nonpublic_address_in_dns_answer(self):
        ips = ['93.184.216.34', '192.168.1.1']
        rows = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, 443)) for ip in ips]
        with patch.object(socket, 'getaddrinfo', return_value=rows) as resolve:
            with self.assertRaisesRegex((ValueError, OSError), 'public'):
                net.fetch_cover(URL, limit=8)
        resolve.assert_called_once()

    def test_resolver_returns_only_validated_numeric_endpoints_to_connector(self):
        ip = ipaddress.IPv6Address('2606:4700::1111').compressed
        row = (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, 443, 0, 0))
        with patch.object(socket, 'getaddrinfo', return_value=[row]):
            (result,) = asyncio.run(net._CoverResolver().resolve('covers.example', 443))
        self.assertEqual((result['hostname'], result['host'], result['port']), ('covers.example', ip, 443))
        self.assertTrue(result['flags'] & socket.AI_NUMERICHOST)

    def test_follows_relative_https_redirect_and_accepts_exact_size(self):
        with self.transport([response(302, '/next'), response(chunks=[b'ab', b'cd'])]):
            self.assertEqual(net.fetch_cover(URL, limit=4), b'abcd')
        self.assertEqual(self.requests, [URL, 'https://covers.example/next'])

    def test_rejects_advertised_or_streamed_body_over_limit(self):
        for reply in (response(length=5), response(chunks=[b'abcd', b'e'])):
            with self.subTest(reply=reply), self.transport([reply]):
                with self.assertRaisesRegex(ValueError, 'limit'):
                    net.fetch_cover(URL, limit=4)

    def test_redirect_count_is_bounded(self):
        with self.transport([response(302, URL)] * 8):
            with self.assertRaisesRegex(ValueError, 'redirect'):
                net.fetch_cover(URL, limit=4)
        self.assertEqual(len(self.requests), 6)

    def test_single_deadline_spans_response_headers_across_hops_and_slow_body(self):
        replies = [response(302, '/next'), response(chunks=[b'x'] * 6, delay=.03)]
        with self.transport(replies, delay=.06):
            with self.assertRaises(TimeoutError):
                net.fetch_cover(URL, limit=8, timeout=.23)
        self.assertEqual(self.requests, [URL, 'https://covers.example/next'])

    def test_deadline_does_not_wait_for_system_dns_to_finish(self):
        release = threading.Event()
        started = threading.Event()

        def resolve(*args, **kwargs):
            started.set()
            release.wait(2)
            return []

        before = time.monotonic()
        try:
            with patch.object(socket, 'getaddrinfo', side_effect=resolve):
                with self.assertRaises(TimeoutError):
                    net.fetch_cover(URL, limit=8, timeout=.1)
            self.assertTrue(started.is_set())
            self.assertLess(time.monotonic() - before, 1)
        finally:
            release.set()

    @unittest.skipUnless(shutil.which('openssl'), 'OpenSSL CLI required to generate a test certificate')
    def test_deadline_interrupts_a_real_drip_feed_over_verified_tls(self):
        body_started = threading.Event()
        release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', '30')
                self.end_headers()
                try:
                    for _ in range(30):
                        self.wfile.write(b'x')
                        body_started.set()
                        if release.wait(.1):
                            break
                except OSError:
                    pass

            def log_message(self, format, *args):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            cert, key = Path(tmp) / 'cert.pem', Path(tmp) / 'key.pem'
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                            '-subj', '/CN=covers.example', '-addext', 'subjectAltName=DNS:covers.example',
                            '-out', cert, '-keyout', key], check=True, capture_output=True, timeout=10)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            trusted = ssl.create_default_context(cafile=str(cert))
            connector = net._CoverConnector
            with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
                server.socket = tls.wrap_socket(server.socket, server_side=True)
                worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02})
                worker.start()
                port = server.server_port
                endpoint = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', ('127.0.0.1', port))
                try:
                    # Permit this isolated test address only, with the original TLS host verified.
                    with patch.object(socket, 'getaddrinfo', return_value=[endpoint]), \
                            patch.object(net, '_require_public_ip'), \
                            patch.object(net, '_CoverConnector', side_effect=lambda: connector(ssl=trusted)):
                        before = time.monotonic()
                        with self.assertRaises(TimeoutError):
                            net.fetch_cover(f'https://covers.example:{port}/slow', limit=30, timeout=.5)
                        self.assertTrue(body_started.is_set())
                        self.assertLess(time.monotonic() - before, 2)
                finally:
                    release.set()
                    server.shutdown()
                    worker.join()
