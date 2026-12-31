"""What a creator actually says: spoken language, style, safety flags and sponsor mentions.

Uses public captions, which cost no API quota. Auto-generated captions are preferred because their
language code comes from speech recognition, not from what the uploader declared.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from langdetect import DetectorFactory, LangDetectException, detect_langs

from ..discovery.source import VideoData

log = logging.getLogger(__name__)
DetectorFactory.seed = 0
MAX_VIDEOS = 4
BLOCK_SECONDS = 6 * 3600

_FLAGS = {
    "gambling": r"casino|roulette|slot machine|online slots|sports ?bet(?:ting)?|case opening|crash game|stake dot com",
    "hack_clients": r"hacked client|cheat client|aim ?bot|wall ?hacks?|kill ?aura|x-?ray hack|dupe glitch|free cheats",
    "toxicity": r"\[\s*__\s*\]|\bfuck\w*|\bshit\w*|\bbitch\w*|\basshole\w*|\bkill yourself\b|\bkys\b",
}
_FLAG_PATTERNS = {name: re.compile(pattern, re.I) for name, pattern in _FLAGS.items()}
_TOXIC_PER_1000 = 4.0
_SPONSORS = [
    re.compile(
        r"sponsored by ([a-z0-9][\w.' -]{1,30}?)(?= (?:and|so|which|they|if|for|the|who|because|it|this|go|with|you)\b|[,.!?]|$)",
        re.I,
    ),
    re.compile(r"thank(?:s| you) to ([a-z0-9][\w.' -]{1,30}?) for sponsoring", re.I),
    re.compile(r"use (?:my )?code ([a-z0-9]{3,20})\b", re.I),
]


@dataclass
class Transcript:
    text: str
    language: str
    generated: bool
    duration: float = 0.0


class TranscriptsBlocked(RuntimeError):
    """YouTube is refusing caption requests from this address."""


class TranscriptFetcher(Protocol):
    def fetch(self, video_id: str) -> Transcript | None: ...


class YouTubeTranscripts:
    """Thin wrapper that treats 'no captions' as normal and backs off when blocked."""

    def __init__(self, api: Any = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._api, self._clock = api, clock
        self._blocked_until = 0.0
        self._lock = threading.Lock()

    def fetch(self, video_id: str) -> Transcript | None:
        import youtube_transcript_api as yta

        with self._lock:
            if self._clock() < self._blocked_until:
                raise TranscriptsBlocked("YouTube is refusing caption requests from this server")
            self._api = self._api or yta.YouTubeTranscriptApi()
        try:
            available = list(self._api.list(video_id))
            if not available:
                return None
            chosen = next((t for t in available if t.is_generated), available[0])
            fetched = chosen.fetch()
        except (yta.IpBlocked, yta.RequestBlocked, yta.PoTokenRequired) as exc:
            with self._lock:
                self._blocked_until = self._clock() + BLOCK_SECONDS
            raise TranscriptsBlocked("YouTube is refusing caption requests from this server") from exc
        except yta.CouldNotRetrieveTranscript:
            return None
        except Exception as exc:  # network trouble must not end a scouting cycle
            log.warning("Captions for %s failed: %s", video_id, type(exc).__name__)
            return None
        snippets = list(fetched)
        duration = snippets[-1].start + snippets[-1].duration if snippets else 0.0
        return Transcript(
            " ".join(x.text for x in snippets), chosen.language_code.split("-")[0], chosen.is_generated, duration
        )


def detect_language(text: str) -> tuple[str, float]:
    try:
        best = detect_langs(text[:5000])[0]
    except LangDetectException:
        return "", 0.0
    return best.lang.split("-")[0], float(best.prob)


def safety_flags(text: str) -> list[str]:
    words = max(1, len(text.split()))
    flags = []
    for name, pattern in _FLAG_PATTERNS.items():
        hits = len(pattern.findall(text))
        if name == "toxicity":
            if hits >= 3 and hits * 1000 / words >= _TOXIC_PER_1000:
                flags.append(name)
        elif hits >= 2:
            flags.append(name)
    return flags


def sponsor_mentions(text: str) -> list[str]:
    found: dict[str, None] = {}
    for pattern in _SPONSORS:
        for match in pattern.finditer(text):
            found.setdefault(
                match.group(1).strip().title() if "code" not in pattern.pattern else f"Code {match.group(1).upper()}",
                None,
            )
    return list(found)[:5]


def pick_moment(text: str, title: str) -> str:
    """A short quotable stretch near the middle that relates to the video's title."""
    words = re.sub(r"\[[^\]]*\]", " ", text).split()
    if len(words) < 60:
        return ""
    keywords = {w.lower().strip(".,!?") for w in title.split() if len(w) > 3}
    size = 13
    start, stop = len(words) // 5, len(words) * 4 // 5
    windows = range(start, max(start + 1, stop - size), 7)
    best = max(windows, key=lambda i: sum(w.lower().strip(".,!?") in keywords for w in words[i : i + size]))
    return " ".join(words[best : best + size]).strip(" ,.-")


def analyze(videos: list[VideoData], fetcher: TranscriptFetcher) -> dict[str, Any]:
    """Empty dict when no captions exist, so callers can tell 'unknown' from a real result."""
    long_form = [v for v in videos if not v.is_short][:MAX_VIDEOS]
    samples: list[tuple[VideoData, Transcript]] = []
    for video in long_form:
        transcript = fetcher.fetch(video.video_id)
        if transcript and len(transcript.text.split()) >= 20:
            samples.append((video, transcript))
    if not samples:
        return {}
    votes: Counter = Counter()
    excerpts: dict[str, dict[str, str]] = {}
    for video, transcript in samples:
        detected, probability = detect_language(transcript.text)
        votes[transcript.language] += 1.0 if transcript.generated else 0.4
        if detected:
            votes[detected] += probability
        excerpts[video.video_id] = {"language": transcript.language, "text": transcript.text[:1200]}
    language, weight = votes.most_common(1)[0]
    # One video cannot give full certainty: shrink toward doubt with small samples.
    confidence = weight / sum(votes.values()) * (len(samples) / (len(samples) + 0.15))
    text = " ".join(t.text for _, t in samples)
    minutes = sum(t.duration for _, t in samples) / 60
    pace = round(len(text.split()) / minutes) if minutes else 0
    energy = "high" if pace >= 170 else "lively" if pace >= 125 else "calm" if pace else "unknown"
    first_video, first = samples[0]
    quote = pick_moment(first.text, first_video.title)
    return {
        "language": language,
        "confidence": round(min(0.99, confidence), 2),
        "samples": len(samples),
        "words_per_minute": pace,
        "energy": energy,
        "flags": safety_flags(text),
        "sponsors": sponsor_mentions(text),
        "moment": {"title": first_video.title, "quote": quote} if quote else None,
        "excerpts": excerpts,
    }
