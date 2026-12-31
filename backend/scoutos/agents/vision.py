"""Optional thumbnail check: fetches a few recent thumbnails for the Scout to look at."""

from __future__ import annotations

import httpx

from ..core.images import fetch_image, jpeg
from ..discovery.source import VideoData

LIMIT = 4


def thumbnails(http: httpx.Client, videos: list[VideoData], limit: int = LIMIT) -> list[bytes]:
    images = []
    for video in videos:
        if len(images) == limit:
            break
        image = fetch_image(http, video.thumbnail_url) if video.thumbnail_url else None
        if image:
            images.append(jpeg(image))
    return images
