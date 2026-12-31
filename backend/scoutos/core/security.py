"""Password hashing, session tokens and login throttling."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from base64 import b64decode, b64encode
from collections import defaultdict, deque
from enum import StrEnum

from .crypto import Crypto, DecryptionError

SESSION_COOKIE = "scoutos_session"
SESSION_TTL = 14 * 24 * 3600
_N, _R, _P = 2**14, 8, 1


class Role(StrEnum):
    ADMIN = "ADMIN"
    REVIEWER = "REVIEWER"
    READ_ONLY = "READ_ONLY"

    @property
    def rank(self) -> int:
        return {"READ_ONLY": 0, "REVIEWER": 1, "ADMIN": 2}[self.value]


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${b64encode(salt).decode()}${b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(password.encode(), salt=b64decode(salt), n=_N, r=_R, p=_P)
        return hmac.compare_digest(candidate, b64decode(digest))
    except ValueError:
        return False


def create_session_token(crypto: Crypto, user_id: int, version: int) -> str:
    return crypto.encrypt(json.dumps({"u": user_id, "v": version}))


def read_session_token(crypto: Crypto, token: str) -> tuple[int, int] | None:
    try:
        payload = json.loads(crypto.decrypt(token, ttl=SESSION_TTL))
        return int(payload["u"]), int(payload["v"])
    except (DecryptionError, KeyError, ValueError, TypeError):
        return None


class LoginThrottle:
    """Five failures in five minutes locks that address/username pair out for the remainder."""

    def __init__(self, limit: int = 5, window: float = 300.0) -> None:
        self.limit, self.window = limit, window
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str) -> deque[float]:
        entries = self._failures[key]
        cutoff = time.monotonic() - self.window
        while entries and entries[0] < cutoff:
            entries.popleft()
        return entries

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key)) >= self.limit

    def fail(self, key: str) -> None:
        with self._lock:
            self._prune(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
