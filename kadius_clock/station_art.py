"""Small, bounded gallery cache. Downloads and image decoding never run in Pygame."""
import io
import threading
import time
from collections import OrderedDict

from PIL import Image, ImageOps

from .net import fetch_cover

MAX_LOGOS = 24
LOGO_SIZE = 64
MAX_BYTES = 1024 * 1024
MAX_PIXELS = 4_000_000
RETRY_SECONDS = 60


def load_logo(url):
    raw = fetch_cover(url, limit=MAX_BYTES)
    with Image.open(io.BytesIO(raw)) as source:
        if source.width * source.height > MAX_PIXELS:
            raise ValueError("Logo dimensions too large")
        thumbnail = ImageOps.contain(source.convert("RGBA"), (LOGO_SIZE, LOGO_SIZE))
        return thumbnail.size, thumbnail.tobytes()


class LogoCache:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.condition = threading.Condition()
        self.entries = OrderedDict()
        self.wanted = ()
        self.closed = False
        self.worker = None

    def request(self, urls):
        """Replace pending work with the visible page, never queue the full catalog."""
        if not self.enabled:
            return
        wanted = tuple(dict.fromkeys(url for url in urls if url))[:12]
        with self.condition:
            if self.closed:
                return
            if wanted == self.wanted:
                return
            self.wanted = wanted
            if self.worker is None and wanted:
                self.worker = threading.Thread(target=self._run, name="station-logos", daemon=True)
                self.worker.start()
            self.condition.notify()

    def get(self, url):
        with self.condition:
            entry = self.entries.get(url)
            if entry is None:
                return None
            self.entries.move_to_end(url)
            return entry[0]

    def _run(self):
        while True:
            with self.condition:
                if self.closed:
                    return
                now = time.monotonic()
                url = next((url for url in self.wanted if url not in self.entries
                            or (self.entries[url][0] is None and self.entries[url][1] <= now)), None)
                if url is None:
                    self.condition.wait(timeout=1)
                    continue
            try:
                result = load_logo(url)
            except Exception:
                # Untrusted or unavailable artwork must not affect station selection.
                result = None
            with self.condition:
                if self.closed:
                    return
                if url in self.wanted:
                    self.entries[url] = (result, time.monotonic() + RETRY_SECONDS)
                    self.entries.move_to_end(url)
                    while len(self.entries) > MAX_LOGOS:
                        self.entries.popitem(last=False)

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify()
