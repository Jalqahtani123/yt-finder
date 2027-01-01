"""Move everything to another version or computer: one ZIP with the database, key, settings, plugins and files.

Export copies the live database without holding anyone up. Import does all that can fail on a copy, while ScoutOS keeps
running: it checks every file, updates the copied database to this version and saves the current data as a bundle of its
own. What remains for the restart is renaming, which `finish` does before the database is opened, and undoes on failure.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import stat
import threading
import time
import zipfile
import zlib
from collections.abc import AsyncIterator, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import IO, Any

from alembic.script import ScriptDirectory
from cryptography.fernet import Fernet
from dotenv import set_key, unset_key
from pydantic import ValidationError

from .. import __version__
from ..config import Settings
from ..context import AppContext
from ..core.clock import iso, utcnow
from ..core.crypto import Crypto, DecryptionError
from ..core.recovery import KEY as RESET_KEY
from ..db import search_index
from ..db.migrate import MIGRATIONS, upgrade
from ..db.session import Database
from .backup import snapshot

log = logging.getLogger(__name__)
FORMAT = 1
DATABASE, SECRET, SETTINGS, MANIFEST = "scoutos.db", "encryption_key", "settings.json", "manifest.json"
FOLDERS = ("plugins", "plugin-files", "browser")
# What an import replaces. Backups, logs and the downloaded browser stay.
MANAGED = ("scoutos.db", "scoutos.db-wal", "scoutos.db-shm", ".encryption_key", ".env", *FOLDERS)
MAX_UPLOAD, MAX_TOTAL, MAX_FILES = 4 * 2**30, 10 * 2**30, 200_000
SPARE = 300 * 2**20  # always left free on the disk
KEEP_EXPORT = 3600
KEEP_SAFETY = 3
CHUNK = 2**20
# Settings that belong to one computer. DRY_RUN is among them on purpose: after a move there may be two copies, and both
# would write to the same people.
LOCAL = {"host", "port", "public_base_url", "cookie_secure", "log_level", "log_file", "data_dir", "desktop", "dry_run",
         "encryption_key", "seed_demo_data", "browser_executable_path", "update_repository"}  # fmt: skip
_busy = threading.Lock()
_uploading = threading.Lock()


class TransferError(RuntimeError):
    """Why an export or import is not possible. The message is safe to show."""


@dataclass
class Bundle:
    """An upload that passed every check and waits in the data folder for a person's yes."""

    token: str
    summary: dict[str, Any] = field(default_factory=dict)


def _work(settings: Settings) -> Path:
    return settings.data_dir / ".import"


def _exports(settings: Settings) -> Path:
    return settings.data_dir / ".exports"


def _portable(name: str) -> bool:
    """Whether a file name works on every system and stays inside its folder."""
    parts = PurePosixPath(name).parts
    return bool(parts) and not name.startswith("/") and not re.search(r'[\\:*?"<>|\x00-\x1f]', name) and all(
        part not in (".", "..") and part == part.rstrip(". ") for part in parts
    )  # fmt: skip


def _room(folder: Path, needed: int) -> None:
    if shutil.disk_usage(folder).free < needed + SPARE:
        raise TransferError(f"There is not enough free disk space. About {(needed + SPARE) // 2**20:,} MB is needed")


# Export ---------------------------------------------------------------------------------


def _files(settings: Settings) -> Iterator[tuple[str, Path]]:
    for top in FOLDERS:
        for path in sorted((settings.data_dir / top).rglob("*")):
            if path.is_file() and not path.is_symlink() and ".staging" not in path.parts:
                yield path.relative_to(settings.data_dir).as_posix(), path


def _counts(db: sqlite3.Connection) -> dict[str, int]:
    tables = {"accounts": "users", "workspaces": "workspaces", "creators": "creators", "results": "entities",
              "plugins": "plugins"}  # fmt: skip
    return {name: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for name, table in tables.items()}


def write_bundle(ctx: AppContext, target: Path) -> dict[str, Any]:
    """Pack everything into `target`. Returns what is inside."""
    settings = ctx.settings
    target.parent.mkdir(parents=True, exist_ok=True)
    found = [(name, path) for name, path in _files(settings) if _portable(name)]
    copy, partial = target.with_suffix(".db"), target.with_suffix(".partial")
    size = sum(path.stat().st_size for _, path in found)
    _room(target.parent, size + 2 * settings.database_path.stat().st_size)
    listed: dict[str, dict[str, Any]] = {}
    try:
        ctx.db.checkpoint(wait=False)
        snapshot(ctx, copy)
        with closing(sqlite3.connect(copy)) as db:
            db.execute("DELETE FROM system_state WHERE key = ?", (RESET_KEY,))
            db.commit()
            revision, counts = db.execute("SELECT version_num FROM alembic_version").fetchone()[0], _counts(db)
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as bundle:
            partial.chmod(0o600)

            def add(name: str, source: IO[bytes]) -> None:
                info = zipfile.ZipInfo(name, time.localtime()[:6])
                info.compress_type = (
                    zipfile.ZIP_STORED if name.endswith((".jpg", ".png", ".zip")) else zipfile.ZIP_DEFLATED
                )
                digest, length = hashlib.sha256(), 0
                with bundle.open(info, "w", force_zip64=True) as out:
                    while chunk := source.read(CHUNK):
                        digest.update(chunk)
                        length += len(chunk)
                        out.write(chunk)
                listed[name] = {"size": length, "sha256": digest.hexdigest()}

            with copy.open("rb") as source:
                add(DATABASE, source)
            key = settings.encryption_key or (settings.data_dir / ".encryption_key").read_text().strip()
            add(SECRET, io.BytesIO(key.encode()))
            values = settings.model_dump(mode="json", exclude=LOCAL, exclude_defaults=True)
            add(SETTINGS, io.BytesIO(json.dumps(values).encode()))
            for name, path in found:
                with suppress(FileNotFoundError), path.open("rb") as source:  # removed in the meantime
                    add(name, source)
            manifest = {
                "app": "scoutos", "format": FORMAT, "version": __version__, "revision": revision,
                "created_at": iso(utcnow()), "counts": counts, "files": listed,
            }  # fmt: skip
            bundle.writestr(MANIFEST, json.dumps(manifest, indent=1))
        partial.replace(target)
    finally:
        copy.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
    return manifest


def export(ctx: AppContext) -> dict[str, Any]:
    """Prepare a download. It is deleted after an hour."""
    if not _busy.acquire(blocking=False):
        raise TransferError("An export or import is already running")
    try:
        folder = _exports(ctx.settings)
        shutil.rmtree(folder, ignore_errors=True)
        token = secrets.token_urlsafe(24)
        name = f"scoutos-export-{utcnow():%Y%m%d-%H%M%S}.zip"
        path = folder / token / name
        write_bundle(ctx, path)
        return {"name": name, "size": path.stat().st_size, "token": token}
    finally:
        _busy.release()


def exported(settings: Settings, token: str) -> Path | None:
    if not re.fullmatch(r"[\w-]{32}", token):
        return None
    return next((_exports(settings) / token).glob("scoutos-export-*.zip"), None)


def expire(settings: Settings, everything: bool = False) -> None:
    folder = _exports(settings)
    if folder.is_dir() and (everything or folder.stat().st_mtime < time.time() - KEEP_EXPORT):
        shutil.rmtree(folder, ignore_errors=True)


# Import ---------------------------------------------------------------------------------


class Busy(TransferError):
    """Something else is running. Whatever it prepared is left alone."""


@contextmanager
def uploading() -> Iterator[None]:
    if _busy.locked() or not _uploading.acquire(blocking=False):
        raise Busy("An export or import is already running")
    try:
        yield
    finally:
        _uploading.release()


async def receive(ctx: AppContext, chunks: AsyncIterator[bytes]) -> Path:
    """Save an upload. Anything still waiting from an earlier one is dropped."""
    work = _work(ctx.settings)
    if (work / "ready.json").exists():
        raise TransferError("An import is waiting for a restart")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    path, size = work / "upload.zip", 0
    with path.open("wb") as out:
        async for chunk in chunks:
            size += len(chunk)
            if size > MAX_UPLOAD:
                raise TransferError(f"The file is larger than {MAX_UPLOAD // 2**30} GB")
            if size // (64 * CHUNK) != (size - len(chunk)) // (64 * CHUNK):
                _room(work, 0)
            out.write(chunk)
    return path


def _read_manifest(bundle: zipfile.ZipFile) -> dict[str, Any]:
    wrong = TransferError("This is not a ScoutOS export")
    infos = bundle.infolist()
    names = [info.filename for info in infos]
    if MANIFEST not in names or len(names) > MAX_FILES or bundle.getinfo(MANIFEST).file_size > 64 * 2**20:
        raise wrong
    try:
        manifest = json.loads(bundle.read(MANIFEST))
        files = manifest["files"]
        if manifest["app"] != "scoutos" or not isinstance(files, dict):
            raise wrong
        if int(manifest["format"]) > FORMAT:
            raise TransferError("This export was made by a newer version of ScoutOS. Update this one first")
        sizes = {name: int(entry["size"]) for name, entry in files.items()}
    except (ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        raise exc if isinstance(exc, TransferError) else wrong from exc
    if sorted(names) != sorted([*files, MANIFEST]) or not {DATABASE, SECRET, SETTINGS} <= files.keys():
        raise TransferError("Files are missing from this export, or were added to it")
    if len({name.lower() for name in names}) != len(names) or sum(sizes.values()) > MAX_TOTAL:
        raise wrong
    for info in infos:
        name, kind = info.filename, stat.S_IFMT(info.external_attr >> 16)
        known = name in (DATABASE, SECRET, SETTINGS, MANIFEST) or name.startswith(tuple(f"{top}/" for top in FOLDERS))
        if not known or not _portable(name) or info.is_dir() or kind not in (0, stat.S_IFREG) or info.flag_bits & 1:
            raise TransferError("This export contains a file that does not belong in it")
        if name != MANIFEST and info.file_size != sizes[name]:
            raise TransferError("This export is damaged")
    return manifest


def _unpack(bundle: zipfile.ZipFile, manifest: dict[str, Any], target: Path) -> None:
    for name, entry in manifest["files"].items():
        path = target / name
        if not path.resolve().is_relative_to(target.resolve()):
            raise TransferError("This export contains a file that does not belong in it")
        path.parent.mkdir(parents=True, exist_ok=True)
        digest, left = hashlib.sha256(), int(entry["size"])
        with bundle.open(name) as source, path.open("wb") as out:
            while chunk := source.read(CHUNK):
                left -= len(chunk)
                if left < 0:
                    break
                digest.update(chunk)
                out.write(chunk)
        if left or digest.hexdigest() != entry["sha256"]:
            raise TransferError("This export is damaged")


def _drop_what_runs(db: sqlite3.Connection) -> None:
    """Triggers, views and virtual tables can act on their own. Only ours may be there, and those of the search index
    are taken out without being used: they are made again from the rows, so nothing in them has to be trusted."""
    ours = {"view": {"directory"}, "trigger": set(search_index.triggers()), "table": set(search_index.tables())}
    found = db.execute(
        "SELECT type, name FROM sqlite_master WHERE type IN ('view', 'trigger')"
        " OR (type = 'table' AND (rootpage = 0 OR sql LIKE '%virtual%table%'))"
    ).fetchall()
    if any(name not in ours[kind] for kind, name in found):
        raise TransferError("The database in this export was changed by something else")
    for kind in ("trigger", "table"):
        for name in [name for what, name in found if what == kind]:
            db.execute(f"DROP {kind} {name}")
    db.commit()


def _check_database(path: Path, crypto: Crypto) -> tuple[dict[str, int], bool]:
    """It must be a whole ScoutOS database, no newer than this version, that someone can sign in to."""
    known = {script.revision for script in ScriptDirectory(str(MIGRATIONS)).walk_revisions()}
    try:
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise TransferError("The database in this export is damaged")
            if not {row[0] for row in db.execute("SELECT version_num FROM alembic_version")} <= known:
                raise TransferError("This export was made by a newer version of ScoutOS. Update this one first")
            _drop_what_runs(db)
            if not db.execute("SELECT 1 FROM users WHERE role = 'ADMIN' AND is_active").fetchone():
                raise TransferError("Nobody could sign in with this export, because it has no administrator")
            saved = [row[0] for row in db.execute("SELECT secrets_enc FROM integrations WHERE secrets_enc IS NOT NULL")]
    except sqlite3.Error as exc:
        raise TransferError("The database in this export is damaged and cannot be read") from exc
    try:
        for value in saved:
            crypto.decrypt(value)
        readable = True
    except DecryptionError:
        readable = False
    db = Database(path)
    try:
        upgrade(db)
    except Exception as exc:
        log.exception("The database in an import could not be updated")
        raise TransferError("The database in this export could not be updated to this version") from exc
    finally:
        db.close()
    with closing(sqlite3.connect(path)) as raw:
        counts = _counts(raw)
    for left in ("-wal", "-shm"):
        path.with_name(path.name + left).unlink(missing_ok=True)
    return counts, readable


def _write_settings(settings: Settings, values: dict[str, Any], target: Path) -> None:
    """This computer's own .env, with the imported settings in place of its own."""
    allowed = {name for name in Settings.model_fields if name not in LOCAL}
    try:
        clean = {name: value for name, value in values.items() if name in allowed}
        Settings(_env_file=None, **clean)
    except (ValidationError, AttributeError, TypeError) as exc:
        raise TransferError("The settings in this export are not valid") from exc
    own = settings.data_dir / ".env"
    target.write_text(own.read_text("utf-8") if own.is_file() else "", "utf-8")
    target.chmod(0o600)
    present = {line.partition("=")[0].strip().lower() for line in target.read_text("utf-8").splitlines()}
    for name in sorted(present & allowed):
        unset_key(target, name.upper())
    for name, value in clean.items():
        set_key(target, name.upper(), str(value))
    target.chmod(0o600)


def check(ctx: AppContext, upload: Path) -> Bundle:
    """Unpack into a folder of its own, verify everything and bring the database up to date there."""
    if not _busy.acquire(blocking=False):
        raise TransferError("An export or import is already running")
    settings, work = ctx.settings, _work(ctx.settings)
    raw, ready = work / "raw", work / "ready"
    try:
        with zipfile.ZipFile(upload) as bundle:
            manifest = _read_manifest(bundle)
            _room(work, sum(int(entry["size"]) for entry in manifest["files"].values()))
            _unpack(bundle, manifest, raw)
        upload.unlink()
        key = (raw / SECRET).read_text("utf-8", "replace").strip()
        try:
            Fernet(key.encode())
        except ValueError as exc:
            raise TransferError("The encryption key in this export is not valid") from exc
        if settings.encryption_key and settings.encryption_key != key:
            raise TransferError(
                "This server has its own ENCRYPTION_KEY setting, and the export needs a different key. Remove "
                "ENCRYPTION_KEY from the settings of this server, restart it and import again"
            )
        counts, readable = _check_database(raw / DATABASE, Crypto(key))
        ready.mkdir()
        (raw / DATABASE).rename(ready / "scoutos.db")
        fd = os.open(ready / ".encryption_key", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(key)
        _write_settings(settings, json.loads((raw / SETTINGS).read_text("utf-8")), ready / ".env")
        for top in FOLDERS:
            if (raw / top).is_dir():
                (raw / top).rename(ready / top)
        shutil.rmtree(raw)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, UnicodeError, json.JSONDecodeError) as exc:
        discard(settings)
        raise TransferError("This is not a ScoutOS export, or the file is damaged") from exc
    except BaseException:
        discard(settings)
        raise
    finally:
        _busy.release()
    summary = {k: manifest.get(k) for k in ("version", "created_at")} | {
        "counts": counts, "secrets_readable": readable, "updated": manifest.get("version") != __version__,
    }  # fmt: skip
    waiting = Bundle(secrets.token_urlsafe(16), summary)
    ctx.services["import"] = waiting
    return waiting


def discard(settings: Settings) -> None:
    if not (_work(settings) / "ready.json").exists():
        shutil.rmtree(_work(settings), ignore_errors=True)


def apply(ctx: AppContext, token: str, occupied: bool) -> str:
    """Save the current data as a bundle and mark the import as decided. Returns the name of that bundle."""
    waiting: Bundle | None = ctx.services.get("import")
    if not waiting or not secrets.compare_digest(waiting.token, token) or not (_work(ctx.settings) / "ready").is_dir():
        raise TransferError("That upload is gone. Choose the file again")
    if not _busy.acquire(blocking=False):
        raise TransferError("An export or import is already running")
    try:
        name = ""
        if occupied:
            name = f"before-import-{utcnow():%Y%m%d-%H%M%S}.zip"
            write_bundle(ctx, ctx.settings.backup_dir / name)
            for old in sorted(ctx.settings.backup_dir.glob("before-import-*.zip"))[:-KEEP_SAFETY]:
                old.unlink(missing_ok=True)
        _mark(ctx.settings, step="take out", saved=name)
        ctx.services.pop("import", None)
        return name
    finally:
        _busy.release()


def _mark(settings: Settings, **state: Any) -> None:
    path = _work(settings) / "ready.json"
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(state), "utf-8")
    partial.replace(path)


def finish(settings: Settings) -> dict[str, Any] | None:
    """Swap the data, before anything opens it. Safe to repeat if the computer stops in the middle."""
    expire(settings, everything=True)
    work, data = _work(settings), settings.data_dir
    ready, previous = work / "ready", work / "previous"
    try:
        state = json.loads((work / "ready.json").read_text("utf-8"))
    except (OSError, ValueError):
        shutil.rmtree(work, ignore_errors=True)  # an upload nobody confirmed
        return None
    saved = state.get("saved", "")
    try:
        previous.mkdir(exist_ok=True)
        if state["step"] == "take out":
            _move(data, previous)
            state["step"] = "put in"
            _mark(settings, step="put in", saved=saved)
        _move(ready, data)
    except OSError as exc:
        log.exception("The import could not be finished, so the earlier data is put back")
        if state["step"] == "put in":  # all of the earlier data was taken out, so whatever is there now is new
            for name in MANAGED:
                _delete(data / name)
        _move(previous, data)
        shutil.rmtree(work, ignore_errors=True)
        return {"ok": False, "message": f"The import did not work ({exc.strerror}). Your earlier data is back in place"}
    shutil.rmtree(work, ignore_errors=True)
    log.info("The import is in place%s", f". The earlier data is in backups/{saved}" if saved else "")
    return {"ok": True, "message": "", "saved": saved}


def _move(source: Path, target: Path) -> None:
    for name in MANAGED:
        if (source / name).exists() and not (target / name).exists():
            (source / name).rename(target / name)


def _delete(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
