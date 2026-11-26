"""Bounded logo downloads, worker lifecycle and a real dripfeed regression check."""
import http.client
import io
import socket
import threading
import time
import unittest
from unittest.mock import patch
from urllib.request import Request
from PIL import Image
from kadius_clock import station_art as art

URL = 'https://example.com/logo'
RESULT = ((1, 1), b'\xff' * 4)

def png(size):
    output = io.BytesIO()
    Image.new('L', size).save(output, format='PNG')
    return output.getvalue()

class Response(io.BytesIO):
    read1 = io.BytesIO.read

class Opener:
    def __init__(self, raw):
        self.raw = raw
    def open(self, *args, **kwargs):
        return Response(self.raw)

def load(raw):
    with patch.object(art, 'build_opener', return_value=Opener(raw)):
        return art.load_logo(URL)

def wait_for(predicate):
    deadline = time.monotonic() + 2
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError('Worker failed to reach expected state')
        time.sleep(.005)

class StationArtTests(unittest.TestCase):
    def test_disabled_cache_never_starts_network_worker(self):
        cache = art.LogoCache(enabled=False)
        with patch.object(art, 'load_logo') as fetch:
            cache.request([URL])
            self.assertIsNone(cache.worker)
            self.assertEqual(cache.wanted, ())
            fetch.assert_not_called()
        cache.close()

    def test_download_size_boundary(self):
        raw = png((4, 2))
        exact = raw + b'\0' * (art.MAX_BYTES - len(raw))
        self.assertEqual(load(exact)[0], (64, 32))
        with self.assertRaisesRegex(ValueError, 'file too large'):
            load(exact + b'\0')

    def test_pixels_and_aspect_ratio(self):
        size, pixels = load(png((160, 80)))
        self.assertEqual(size, (64, 32))
        self.assertEqual(len(pixels), 64 * 32 * 4)
        self.assertEqual(load(png((2000, 2000)))[0], (64, 64))
        with self.assertRaisesRegex(ValueError, 'dimensions too large'):
            load(png((2001, 2000)))

    def test_https_and_redirects(self):
        for url in ('http://example.com/logo', 'file:///tmp/logo', 'https://user:pass@example.com/x'):
            with self.subTest(url=url), patch.object(art, 'build_opener') as opener:
                with self.assertRaises(ValueError):
                    art.load_logo(url)
                opener.assert_not_called()
        handler = art.LogoRedirect()
        request = Request(URL)
        for url in ('http://example.com/x', 'file:///tmp/x', 'https://user:pass@example.com/x'):
            with self.subTest(redirect=url), self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, 'Found', {}, url)
        redirected = handler.redirect_request(request, None, 302, 'Found', {}, URL + '2')
        self.assertEqual(redirected.full_url, URL + '2')

    def test_visible_work_and_cache_limits(self):
        cache = art.LogoCache()
        try:
            with patch.object(art, 'load_logo', return_value=RESULT):
                cache.request([f'https://example.com/{i}' for i in range(100)])
                self.assertEqual(len(cache.wanted), 12)
                wait_for(lambda: len(cache.entries) == 12)
                for page in (1, 2):
                    urls = [f'https://example.com/{i}' for i in range(page * 12, (page + 1) * 12)]
                    cache.request(urls)
                    wait_for(lambda: all(cache.get(url) is not None for url in urls))
                    self.assertLessEqual(len(cache.entries), 24)
                self.assertEqual(len(cache.entries), 24)
                self.assertIsNone(cache.get('https://example.com/0'))
        finally:
            cache.close()
            if cache.worker:
                cache.worker.join(2)

    def test_failure_cooldown_without_hot_retry(self):
        cache = art.LogoCache()
        try:
            with patch.object(art, 'load_logo', side_effect=OSError('offline')) as fetch:
                cache.request([URL])
                wait_for(lambda: URL in cache.entries)
                for _ in range(20):
                    cache.request([URL])
                    cache.get(URL)
                time.sleep(.1)
                self.assertEqual(fetch.call_count, 1)
                with cache.condition:
                    cache.entries[URL] = (None, time.monotonic() - 1)
                    cache.condition.notify()
                wait_for(lambda: fetch.call_count == 2)
        finally:
            cache.close()
            if cache.worker:
                cache.worker.join(2)

    def test_stale_page_and_close_discard_results(self):
        for close in (False, True):
            started, release = threading.Event(), threading.Event()
            cache = art.LogoCache()
            def slow(url):
                if url == URL:
                    started.set()
                    release.wait(2)
                return RESULT
            with patch.object(art, 'load_logo', side_effect=slow):
                try:
                    cache.request([URL])
                    self.assertTrue(started.wait(1))
                    if close:
                        cache.close()
                    else:
                        cache.request([URL + '2'])
                    release.set()
                    if close:
                        cache.worker.join(2)
                        self.assertFalse(cache.worker.is_alive())
                        self.assertEqual(cache.entries, {})
                    else:
                        wait_for(lambda: cache.get(URL + '2') is not None)
                        self.assertNotIn(URL, cache.entries)
                finally:
                    cache.close()
                    release.set()
                    cache.worker.join(2)

    def test_dripfeed_respects_body_deadline(self):
        left, right = socket.socketpair()
        left.settimeout(.2)
        def drip():
            try:
                right.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 30\r\n\r\n')
                for _ in range(30):
                    time.sleep(.03)
                    right.sendall(b'x')
            except OSError:
                pass
            finally:
                right.close()
        sender = threading.Thread(target=drip, daemon=True)
        sender.start()
        response = http.client.HTTPResponse(left)
        response.begin()
        opener = Opener(b'')
        opener.open = lambda *args, **kwargs: response
        real_clock = time.monotonic
        started = real_clock()
        try:
            # Six logical seconds = 0.3s real; socket data arrives every 0.03s.
            with patch.object(art, 'build_opener', return_value=opener), patch.object(art.time, 'monotonic', side_effect=lambda: real_clock() * 20):
                with self.assertRaises(TimeoutError):
                    art.load_logo(URL)
            elapsed = real_clock() - started
            self.assertLess(elapsed, .65, f'Deadline was blocked inside read: {elapsed:.3f}s')
        finally:
            response.close()
            left.close()
            sender.join(2)

if __name__ == '__main__':
    unittest.main(verbosity=2)
