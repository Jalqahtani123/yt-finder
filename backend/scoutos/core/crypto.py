"""Fernet encryption for credentials at rest, plus masking and keyed hashes."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger(__name__)


class DecryptionError(RuntimeError):
    """The stored ciphertext was written with a different ENCRYPTION_KEY."""


class Crypto:
    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode())
        except ValueError as exc:
            raise ValueError(
                "ENCRYPTION_KEY is not a valid Fernet key. Generate one with `scoutos generate-key`."
            ) from exc
        self._mac_key = hashlib.sha256(b"scoutos-mac:" + key.encode()).digest()

    @classmethod
    def from_settings(cls, key: str, data_dir: Path) -> Crypto:
        """Use ENCRYPTION_KEY, or create a key file on first boot so a bare `docker run` works."""
        if key:
            return cls(key)
        path = data_dir / ".encryption_key"
        if not path.exists():
            data_dir.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(Fernet.generate_key())
            log.warning("ENCRYPTION_KEY is not set; generated %s. Back this file up with your data.", path)
        return cls(path.read_text().strip())

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, token: str, ttl: int | None = None) -> str:
        try:
            return self._fernet.decrypt(token.encode(), ttl=ttl).decode()
        except InvalidToken as exc:
            raise DecryptionError("Stored credentials cannot be decrypted with this ENCRYPTION_KEY.") from exc

    def encrypt_json(self, value: dict[str, Any]) -> str:
        return self.encrypt(json.dumps(value, separators=(",", ":")))

    def decrypt_json(self, token: str | None) -> dict[str, Any]:
        return json.loads(self.decrypt(token)) if token else {}

    def digest(self, value: str) -> str:
        """Keyed one-way hash: lets us look up tokens and count unique users without storing them."""
        return hmac.new(self._mac_key, value.encode(), hashlib.sha256).hexdigest()


def mask(value: str | None) -> str:
    if not value:
        return ""
    return "••••••••" if len(value) < 12 else f"••••••••{value[-4:]}"
