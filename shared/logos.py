"""Team logos shrunk for a 32-pixel-tall LED board.

ESPN gives every team a 500x500 transparent PNG. We prefer the "dark" variant
(made for dark backgrounds, so black parts of a logo don't vanish on the LEDs),
trim the empty border, fit it in a small square on black and cache the result.

LogoCache.get() never blocks: on a miss it starts a background download and
returns None, so the board keeps scrolling and draws the logo next rebuild.
"""
from __future__ import annotations

import hashlib
import io
import threading
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageEnhance

ALLOWED_PREFIX = "https://a.espncdn.com/"
UA = "Mozilla/5.0 (X11; Linux) ScoreTime/0.1"
RETRY_AFTER = 3600  # seconds before retrying a logo that failed to download


def candidate_urls(url: str) -> list[str]:
    """Dark-background variant first, then the logo ESPN gave us."""
    out = []
    if "/500/" in url:
        out.append(url.replace("/500/", "/500-dark/", 1))
    out.append(url)
    return out


def download(url: str, timeout: float = 10.0) -> bytes | None:
    if not url.startswith(ALLOWED_PREFIX):
        return None
    for u in candidate_urls(url):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read(2_000_000)
            Image.open(io.BytesIO(data)).verify()
            return data
        except Exception:
            continue
    return None


def led_logo(data: bytes, size: int) -> Image.Image:
    """PNG bytes -> size x size RGB image on black, logo centered and trimmed."""
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    bbox = im.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()
    if bbox:
        im = im.crop(bbox)
    scale = size / max(im.width, im.height)
    w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    im = im.resize((w, h), Image.LANCZOS)
    out = Image.new("RGB", (size, size), (0, 0, 0))
    out.paste(im, ((size - w) // 2, (size - h) // 2), im)
    # LEDs wash colors out a little; a touch more saturation reads better.
    return ImageEnhance.Color(out).enhance(1.25)


class LogoCache:
    def __init__(self, cache_dir: str | Path | None = None):
        self.dir = Path(cache_dir) if cache_dir else None
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)
        self.raw: dict[str, bytes] = {}
        self.images: dict[tuple[str, int], Image.Image] = {}
        self.failed: dict[str, float] = {}
        self.pending: set[str] = set()
        self.lock = threading.Lock()
        self.version = 0  # bumps whenever a new logo arrives

    def _file(self, url: str) -> Path | None:
        if not self.dir:
            return None
        return self.dir / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".png")

    def _load(self, url: str) -> bytes | None:
        f = self._file(url)
        if f and f.exists():
            return f.read_bytes()
        data = download(url)
        if data and f:
            try:
                f.write_bytes(data)
            except OSError:
                pass
        return data

    def _fetch(self, url: str) -> None:
        data = self._load(url)
        with self.lock:
            self.pending.discard(url)
            if data:
                self.raw[url] = data
                self.version += 1
            else:
                self.failed[url] = time.time()

    def get(self, url: str, size: int, wait: bool = False) -> Image.Image | None:
        if not url or not url.startswith(ALLOWED_PREFIX):
            return None
        with self.lock:
            img = self.images.get((url, size))
            if img is not None:
                return img
            data = self.raw.get(url)
            if data is None:
                if time.time() - self.failed.get(url, 0) < RETRY_AFTER:
                    return None
                if not wait:
                    if url not in self.pending:
                        self.pending.add(url)
                        threading.Thread(target=self._fetch, args=(url,), daemon=True).start()
                    return None
        if data is None:
            self._fetch(url)
            with self.lock:
                data = self.raw.get(url)
            if data is None:
                return None
        try:
            img = led_logo(data, size)
        except Exception:
            return None
        with self.lock:
            self.images[(url, size)] = img
        return img
