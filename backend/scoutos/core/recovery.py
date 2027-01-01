"""Forgotten passwords. Whoever can open the data folder may set a new one, which they could do by other means anyway.

Old passwords are never shown: only their hashes exist. The code is random, works once and for a short time, and only a
keyed hash of it is stored.
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import sys
import threading
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.models import SystemState, User
from .activity import audit
from .clock import utcnow
from .security import hash_password

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)
FILE = "password-reset.txt"
KEY = "password-reset"
MINUTES = 15
_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without I, O, 0 and 1, which are easy to confuse
_lock = threading.Lock()


class RecoveryError(RuntimeError):
    """Why a password cannot be reset. The message is safe to show."""


def _path(ctx: AppContext) -> Path:
    return ctx.settings.data_dir / FILE


def _digest(ctx: AppContext, code: str) -> str:
    return ctx.crypto.digest("reset:" + "".join(ch for ch in code.upper() if ch.isalnum()))


def _live(s: Session, now: datetime) -> SystemState | None:
    row = s.get(SystemState, KEY)
    return row if row and datetime.fromisoformat(row.value["expires_at"]) > now else None


def _accounts(s: Session, username: str = "") -> User | None:
    """The account with this name, or else the first administrator."""
    active = select(User).where(User.is_active.is_(True))
    named = s.scalar(active.where(func.lower(User.username) == username.strip().lower())) if username.strip() else None
    return named or s.scalar(active.order_by(User.role != "ADMIN", User.id))


def folder_hint(ctx: AppContext) -> str:
    """How to find the folder. The page shows it to anyone, so it never contains a real path of a person's computer."""
    if ctx.settings.desktop:
        return r"%APPDATA%\ScoutOS" if sys.platform == "win32" else "~/.local/share/scoutos"
    return "/data" if str(ctx.settings.data_dir) == "/data" else ""


def request(ctx: AppContext, s: Session, username: str = "", ip: str | None = None) -> None:
    """Write a code to the data folder. While one is waiting there it is left alone, so nobody can keep replacing it."""
    with _lock:
        now = utcnow()
        if _live(s, now) and _path(ctx).is_file():
            return
        user = _accounts(s, username)
        if not user:
            raise RecoveryError("There is no account to recover. Create the owner account instead")
        code = "-".join("".join(secrets.choice(_LETTERS) for _ in range(5)) for _ in range(4))
        expires = now + timedelta(minutes=MINUTES)
        others = [
            name for name in s.scalars(select(User.username).where(User.is_active.is_(True)).order_by(User.id))
            if name != user.username
        ]  # fmt: skip
        text = (
            "ScoutOS password reset\n\n"
            f"Account:     {user.username}\n"
            f"Reset code:  {code}\n"
            f"Works until: {expires:%Y-%m-%d %H:%M} UTC, once\n\n"
            'Enter the code under "Forgot password?" on the sign-in page and choose a new password.\n'
            + (f"To reset another account, type its name there: {', '.join(others)}\n" if others else "")
            + "ScoutOS deletes this file when the code has been used or has expired.\n"
            "If you did not ask for this, you can ignore it. Nothing has changed.\n"
        )
        try:
            _path(ctx).unlink(missing_ok=True)
            with os.fdopen(
                os.open(_path(ctx), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8"
            ) as f:
                f.write(text)
        except OSError as exc:
            log.warning("Could not write %s: %s", FILE, exc.strerror)
            raise RecoveryError(
                "The file could not be written. Check the free space and rights of the data folder"
            ) from exc
        value = {"hash": _digest(ctx, code), "user_id": user.id, "expires_at": expires.isoformat()}
        s.merge(SystemState(key=KEY, value=value))
        audit(s, None, "auth.reset_requested", "user", user.id, ip=ip)
        s.commit()
        log.info("A password reset code was written to %s in the data folder", FILE)


def reset(ctx: AppContext, s: Session, code: str, password: str, username: str = "", ip: str | None = None) -> User:
    """Use the code. It is gone afterwards, together with its file and every open session of the account."""
    with _lock:
        row = _live(s, utcnow())
        if not row or not hmac.compare_digest(row.value["hash"], _digest(ctx, code)):
            raise RecoveryError("That code is wrong, already used or has expired")
        user = _accounts(s, username) if username.strip() else s.get(User, row.value["user_id"])
        if not user or not user.is_active or (username.strip() and user.username.lower() != username.strip().lower()):
            raise RecoveryError("There is no active account with that name")
        user.password_hash = hash_password(password)
        user.session_version += 1
        user.last_login_at = utcnow()
        s.delete(row)
        audit(s, user, "auth.password_reset", "user", user.id, ip=ip)
        s.commit()
        _remove_file(ctx)
        return user


def _remove_file(ctx: AppContext) -> None:
    with suppress(OSError):
        _path(ctx).unlink(missing_ok=True)


def expire(ctx: AppContext) -> None:
    """Remove a file whose code no longer works."""
    if _path(ctx).is_file():
        with _lock, ctx.db.session() as s:
            if not _live(s, utcnow()):
                if row := s.get(SystemState, KEY):
                    s.delete(row)
                _remove_file(ctx)
