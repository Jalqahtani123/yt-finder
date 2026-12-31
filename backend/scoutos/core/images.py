"""Fetch and normalise public images. Only known platform image hosts are contacted."""

from __future__ import annotations

import io
import logging
from urllib.parse import urlsplit

import httpx
from PIL import Image, UnidentifiedImageError

log = logging.getLogger(__name__)
HOSTS = (
    "ytimg.com",
    "ggpht.com",
    "googleusercontent.com",
    "jtvnw.net",
    "kick.com",
    "tiktokcdn.com",
    "tiktokcdn-us.com",
)
MAX_BYTES = 5_000_000
Image.MAX_IMAGE_PIXELS = 40_000_000


def fetch_image(http: httpx.Client, url: str) -> Image.Image | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not any(host == h or host.endswith(f".{h}") for h in HOSTS):
        return None
    try:
        with http.stream("GET", url, timeout=10) as response:
            if response.status_code != 200:
                return None
            data = bytearray()
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    return None
        return Image.open(io.BytesIO(bytes(data))).convert("RGB")
    except (httpx.HTTPError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        log.debug("Image skipped: %s", type(exc).__name__)
        return None


def jpeg(image: Image.Image, width: int = 512) -> bytes:
    image = image.copy()
    image.thumbnail((width, width))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return out.getvalue()


def dhash(image: Image.Image) -> str:
    """64-bit difference hash. Empty for flat images, which would match every default avatar."""
    small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = list(small.tobytes())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = bits << 1 | (px[row * 9 + col] > px[row * 9 + col + 1] + 2)
    return f"{bits:016x}" if 8 <= bits.bit_count() <= 56 else ""


def distance(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()
