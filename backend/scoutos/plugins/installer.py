"""Get a plugin from a Git address, a ZIP file, a folder or a registry. Checked first, installed only on confirmation."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import re
import shutil
import stat
import subprocess
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from .broker import Refused, Web, resolve
from .manifest import FILENAME, Manifest, ManifestError, load

log = logging.getLogger(__name__)
MAX_FILES, MAX_TOTAL, MAX_ZIP = 400, 25_000_000, 10_000_000
STAGING_HOURS = 2
_REF = re.compile(r"[\w][\w./-]{0,99}")
_SKIP = {".git", ".github", "__pycache__", ".venv", "node_modules"}


@dataclass
class Staged:
    token: str
    folder: Path
    manifest: Manifest
    checksum: str
    files: int
    source: str


def _public(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ManifestError("Use an https:// address without a user name")
    try:
        resolve(parts.hostname)
    except Refused as exc:
        raise ManifestError(str(exc)) from exc
    except httpx.ConnectError:
        return  # a proxy may know it; otherwise the download reports the failure


def checksum(folder: Path) -> tuple[str, int]:
    digest, files = hashlib.sha256(), sorted(p for p in folder.rglob("*") if p.is_file())
    for path in files:
        digest.update(f"{path.relative_to(folder).as_posix()}\0{path.stat().st_size}\0".encode())
        digest.update(path.read_bytes())
    return digest.hexdigest(), len(files)


def _root(folder: Path) -> Path:
    """The folder with the manifest: the top, or the only sub-folder that has one."""
    if (folder / FILENAME).is_file():
        return folder
    found = [p.parent for depth in ("*", "*/*", "*/*/*") for p in folder.glob(f"{depth}/{FILENAME}")]
    if len(found) == 1:
        return found[0]
    raise ManifestError(
        f"There are {len(found)} plugins in there. Install one folder at a time."
        if found
        else f"No {FILENAME} was found"
    )


def _copy(source: Path, target: Path) -> None:
    """Regular files only: no links, devices or oversized trees."""
    count = total = 0
    target.mkdir(parents=True)
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if _SKIP & set(relative.parts):
            continue
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise ManifestError(f"{relative} is a link. Plugins can only contain regular files")
        if stat.S_ISDIR(mode):
            (target / relative).mkdir(exist_ok=True, parents=True)
            continue
        if not stat.S_ISREG(mode):
            raise ManifestError(f"{relative} is not a regular file")
        count, total = count + 1, total + path.stat().st_size
        if count > MAX_FILES or total > MAX_TOTAL:
            raise ManifestError(f"The plugin has more than {MAX_FILES} files or {MAX_TOTAL // 1_000_000} MB")
        (target / relative).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, target / relative)


def _unzip(data: bytes, target: Path) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ManifestError("That is not a ZIP file") from exc
    entries = [e for e in archive.infolist() if not e.is_dir()]
    if len(entries) > MAX_FILES or sum(e.file_size for e in entries) > MAX_TOTAL:
        raise ManifestError(f"The ZIP holds more than {MAX_FILES} files or {MAX_TOTAL // 1_000_000} MB")
    target.mkdir(parents=True)
    root, total = target.resolve(), 0
    for entry in entries:
        if stat.S_ISLNK(entry.external_attr >> 16):
            raise ManifestError(f"{entry.filename} is a link. Plugins can only contain regular files")
        path = (target / entry.filename).resolve()
        if not path.is_relative_to(root):
            raise ManifestError("The ZIP tries to write outside its folder")
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as source, path.open("wb") as out:
            while chunk := source.read(65536):  # the size in the header can be a lie
                total += len(chunk)
                if total > MAX_TOTAL:
                    raise ManifestError(f"The ZIP unpacks to more than {MAX_TOTAL // 1_000_000} MB")
                out.write(chunk)


class RegistryEntry(BaseModel):
    id: str = Field(max_length=50)
    name: str = Field(max_length=80)
    description: str = Field("", max_length=400)
    version: str = Field("", max_length=40)
    author: str = Field("", max_length=120)
    category: str = Field("", max_length=20)
    git: str = Field("", max_length=300)
    ref: str = Field("", max_length=100)
    zip: str = Field("", max_length=300)
    sha256: str = Field("", max_length=64)


class Registry(BaseModel):
    name: str = Field("", max_length=80)
    plugins: list[RegistryEntry] = Field(max_length=500)


def _remove(folder: Path, quietly: bool = False) -> None:
    """Git marks its files read-only, and Windows does not delete those until the mark is gone."""

    def retry(delete: Callable[[str], object], path: str, problem: BaseException) -> None:
        if isinstance(problem, PermissionError):
            with contextlib.suppress(OSError):
                Path(path).chmod(stat.S_IWRITE | stat.S_IREAD)
                delete(path)
                return
        if not quietly:
            raise problem

    shutil.rmtree(folder, onexc=retry)


class Installer:
    def __init__(self, data_dir: Path, web: Web) -> None:
        self.root, self.web = data_dir / "plugins", web
        self.staging = self.root / ".staging"

    def _new(self) -> tuple[str, Path]:
        self.clean()
        token = uuid.uuid4().hex
        folder = self.staging / token
        folder.mkdir(parents=True)
        return token, folder

    def clean(self, everything: bool = False) -> None:
        for old in self.staging.glob("*"):
            if everything or old.stat().st_mtime < time.time() - STAGING_HOURS * 3600:
                _remove(old, quietly=True)

    def _stage(self, token: str, raw: Path, source: str) -> Staged:
        try:
            _copy(_root(raw), raw.parent / "plugin")
            _remove(raw)
            return self.staged(token, source)
        except BaseException:
            _remove(self.staging / token, quietly=True)
            raise

    def staged(self, token: str, source: str = "") -> Staged:
        folder = self.staging / token / "plugin"
        if not re.fullmatch(r"[0-9a-f]{32}", token) or not folder.is_dir():
            raise ManifestError("That download has expired. Fetch the plugin again")
        note = folder.parent / "source"
        if source:
            note.write_text(source)
        digest, files = checksum(folder)
        return Staged(token, folder, load(folder), digest, files, note.read_text())

    # Sources ------------------------------------------------------------------------

    def from_git(self, url: str, ref: str = "") -> Staged:
        _public(url)
        if ref and (not _REF.fullmatch(ref) or ".." in ref):
            raise ManifestError("That branch or tag name is not valid")
        token, folder = self._new()
        safe = ["-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "core.hooksPath=/dev/null",
                "-c", "core.symlinks=false", "-c", "credential.helper=", "-c", "http.followRedirects=initial"]  # fmt: skip
        command = ["git", *safe, "clone", "--quiet", "--depth", "1", "--no-tags", "--single-branch"]
        command += ["--branch", ref] if ref else []
        try:
            subprocess.run(
                [*command, "--", url, str(folder / "raw")], check=True, stdin=subprocess.DEVNULL, capture_output=True, timeout=90,
                env=self._git_env(folder),
            )  # fmt: skip
        except FileNotFoundError as exc:
            raise ManifestError("Git is not installed on this server. Upload a ZIP file instead") from exc
        except subprocess.TimeoutExpired as exc:
            raise ManifestError("The download took too long") from exc
        except subprocess.CalledProcessError as exc:
            _remove(folder, quietly=True)
            detail = exc.stderr.decode(errors="replace").strip().splitlines()
            raise ManifestError(f"Git could not download that address. {detail[-1][:200] if detail else ''}") from exc
        return self._stage(token, folder / "raw", f"{url}{'#' + ref if ref else ''}")

    @staticmethod
    def _git_env(home: Path) -> dict[str, str]:
        import os

        keep = (
            "PATH",
            "SYSTEMROOT",
            "HTTPS_PROXY",
            "https_proxy",
            "NO_PROXY",
            "no_proxy",
            "SSL_CERT_FILE",
            "GIT_SSL_CAINFO",
        )
        env = {k: v for k, v in os.environ.items() if k in keep}
        return env | {"HOME": str(home), "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "LANG": "C.UTF-8"}

    def from_zip(self, data: bytes, source: str = "Uploaded ZIP", sha256: str = "") -> Staged:
        if len(data) > MAX_ZIP:
            raise ManifestError(f"The ZIP is larger than {MAX_ZIP // 1_000_000} MB")
        if sha256 and hashlib.sha256(data).hexdigest() != sha256.lower():
            raise ManifestError("The download does not match the registry's checksum")
        token, folder = self._new()
        _unzip(data, folder / "raw")
        return self._stage(token, folder / "raw", source)

    def _download(self, url: str) -> bytes:
        _public(url)
        try:
            response, body, _ = self.web.fetch("GET", url, lambda host: None, timeout=60)
        except (Refused, httpx.HTTPError) as exc:
            raise ManifestError(f"The download failed. {exc}") from exc
        if response.status_code != 200:
            raise ManifestError(f"{urlsplit(url).hostname} returned an error ({response.status_code})")
        return body

    def from_zip_url(self, url: str, sha256: str = "") -> Staged:
        return self.from_zip(self._download(url), url, sha256)

    def from_folder(self, path: str) -> Staged:
        folder = Path(path)
        if not folder.is_absolute() or not folder.is_dir():
            raise ManifestError("Enter the full path of a folder on the server")
        if not (folder / FILENAME).is_file():
            raise ManifestError(f"There is no {FILENAME} in that folder")
        token, stage = self._new()
        try:
            _copy(folder, stage / "raw")
        except OSError as exc:
            raise ManifestError(f"That folder cannot be read ({exc.strerror})") from exc
        return self._stage(token, stage / "raw", str(folder))

    def registry(self, url: str) -> dict[str, Any]:
        try:
            return Registry.model_validate(json.loads(self._download(url))).model_dump()
        except (ValueError, ValidationError) as exc:
            if isinstance(exc, ManifestError):
                raise
            raise ManifestError('That is not a registry. It should look like {"plugins": [...]}') from exc

    # Installing ---------------------------------------------------------------------

    def install(self, staged: Staged) -> Path:
        """Swap the new version in with two renames, so a failure leaves the old one working."""
        target, old = self.root / staged.manifest.id, self.staging / staged.token / "old"
        if target.exists():
            target.rename(old)
        try:
            staged.folder.rename(target)
        except OSError:
            if old.exists():
                old.rename(target)
            raise
        _remove(self.staging / staged.token, quietly=True)
        return target

    def remove(self, plugin_id: str) -> None:
        _remove(self.root / plugin_id, quietly=True)
