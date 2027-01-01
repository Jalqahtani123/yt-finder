"""Finds a browser on this computer, or downloads the small one Playwright uses."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright._impl._driver import compute_driver_executable, get_driver_env

log = logging.getLogger(__name__)
NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge")
WINDOWS = (
    r"Google\Chrome\Application\chrome.exe",
    r"Chromium\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
)
TIMEOUT = 15 * 60


class DownloadFailed(RuntimeError):
    """The browser could not be downloaded. The message is safe to show."""


def on_this_computer() -> list[str]:
    """Installed Chrome, Chromium and Edge. Snap packages are left out: they cannot open Playwright's profile folder."""
    found = [path for name in NAMES if (path := shutil.which(name))]
    if sys.platform == "win32":
        bases = [os.environ.get(name, "") for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        found += [str(p) for tail in WINDOWS for base in bases if base and (p := Path(base) / tail).is_file()]
    return [path for path in found if "snap" not in Path(path).resolve().parts]


async def download() -> None:
    """Into PLAYWRIGHT_BROWSERS_PATH, which the desktop app points at its data folder."""
    command = [*compute_driver_executable(), "install", "--only-shell", "chromium"]
    log.info("Downloading the browser")
    process = await asyncio.create_subprocess_exec(
        *command,
        env=get_driver_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError as exc:
        raise DownloadFailed("The browser download took too long. Check the connection and try again") from exc
    finally:
        if process.returncode is None:
            process.kill()
    if process.returncode:
        log.warning("Browser download failed: %s", output.decode(errors="replace")[-1500:])
        raise DownloadFailed("The browser could not be downloaded. Check the connection, or install Google Chrome")
