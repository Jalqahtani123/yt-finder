"""Looks for a newer version, and says how this installation is updated.

ScoutOS never replaces its own files. In the desktop app the window around it does that, after a backup. Everywhere
else a person runs one command, which is shown in Settings.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from .. import __version__
from ..context import AppContext
from ..core.clock import iso, utcnow
from .backup import create_backup

log = logging.getLogger(__name__)
SOURCE = Path(__file__).parents[1] / "repository.txt"  # written by the build: owner/name of where it came from
EVERY = 12 * 3600
RETRY = 15 * 60
BUSY = ("backing_up", "checking", "downloading", "installing")


class UpdateError(RuntimeError):
    """Why an update cannot start. The message is safe to show."""


def parse(version: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", version.strip())
    return tuple(int(part or 0) for part in m.groups()) if m else ()


def in_docker() -> bool:
    return Path("/.dockerenv").exists()


def newer(candidate: str, current: str) -> bool:
    return bool(parse(candidate)) and parse(candidate) > parse(current)


class Updates:
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self._lock = threading.Lock()
        self._found: dict[str, Any] = {"latest": "", "url": "", "published_at": None, "checked_at": None, "error": ""}
        self._next = 0.0
        self.progress: dict[str, Any] = {"state": "idle", "percent": None, "message": ""}

    @property
    def _shell(self) -> Callable[[], None] | None:
        """Asks the desktop app to install an update. Only there when it was built with a signing key."""
        return self.ctx.services.get("desktop_update")

    @property
    def repository(self) -> str:
        chosen = self.ctx.settings.update_repository or (SOURCE.read_text("utf-8").strip() if SOURCE.is_file() else "")
        return chosen if re.fullmatch(r"[\w.-]+/[\w.-]+", chosen) else ""

    @property
    def method(self) -> str:
        if self.ctx.settings.desktop:
            return "desktop"
        if not in_docker():
            return "source"
        return "image" if os.environ.get("SCOUTOS_IMAGE") else "docker"

    def status(self) -> dict[str, Any]:
        """What is known, refreshed when it is old."""
        if self.ctx.settings.update_check and time.monotonic() >= self._next:
            self.check()
        commands = {
            "desktop": [],
            "image": ["./update.sh", "docker compose pull && docker compose up -d"],
            "docker": ["./update.sh"],
            "source": ["git pull --ff-only"],
        }[self.method]
        return self._found | {
            "current": __version__,
            "available": newer(self._found["latest"], __version__),
            "method": self.method,
            "commands": commands,
            "can_install": bool(self._shell),
            "progress": self.progress,
        }

    def check(self) -> None:
        with self._lock:
            found = {**self._found, "checked_at": iso(utcnow()), "error": ""}
            self._next = time.monotonic() + RETRY
            try:
                found |= self._ask()
                self._next = time.monotonic() + EVERY
            except UpdateError as exc:
                found["error"] = str(exc)
            self._found = found

    def _ask(self) -> dict[str, Any]:
        if not self.repository:
            raise UpdateError("This copy does not know where it came from. Set UPDATE_REPOSITORY to owner/name")
        url = f"https://api.github.com/repos/{self.repository}/releases/latest"
        try:
            response = self.ctx.http.get(url, headers={"Accept": "application/vnd.github+json"}, timeout=8)
            if response.status_code in (301, 307, 308):  # the repository was renamed
                target = response.headers.get("location", "")
                if target.startswith("https://api.github.com/"):
                    response = self.ctx.http.get(target, timeout=8)
            if response.status_code == 404:
                return {"latest": "", "url": "", "published_at": None}  # nothing released yet
            response.raise_for_status()
            data = response.json()
            latest, page = str(data["tag_name"]).removeprefix("v"), str(data["html_url"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.info("Update check failed: %s", type(exc).__name__)
            raise UpdateError("GitHub did not answer. Try again later") from exc
        if not parse(latest) or not page.startswith("https://github.com/"):
            raise UpdateError("The newest release has no usable version number")
        return {"latest": latest, "url": page, "published_at": data.get("published_at")}

    def install(self) -> None:
        """Back up, then hand over to the desktop app. It stops this process before it changes any file."""
        if not self._shell:
            raise UpdateError("This installation is updated with a command")
        with self._lock:
            if self.progress["state"] in BUSY:
                raise UpdateError("An update is already running")
            self.report("backing_up")
        try:
            create_backup(self.ctx)
        except Exception as exc:
            log.exception("The backup before the update failed")
            self.report("failed", message="The backup failed, so nothing was changed")
            raise UpdateError("The backup failed, so nothing was changed. Check the free disk space") from exc
        self.report("checking")
        self._shell()

    def report(self, state: str, percent: int | None = None, message: str = "") -> None:
        self.progress = {"state": state, "percent": percent, "message": message[:300]}
