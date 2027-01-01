"""Locks down the current process before any plugin code is imported. Standard library only.

Three layers:
* Resource limits: no files can be written, memory and CPU time are capped.
* Landlock (Linux 5.13+): the kernel itself refuses to open files outside the plugin's folder and Python's own, to run
  other programs, and (6.7+) to make TCP connections. This holds for native code too.
* A Python audit hook that refuses sockets, new processes, native libraries and writes with a readable message. It
  covers systems without Landlock, but a determined author could get around it there.
"""

from __future__ import annotations

import ctypes
import os
import sys

try:
    import resource
except ImportError:  # Windows, where the runner sets limits from outside
    resource = None

FS_READ = (1 << 2) | (1 << 3)  # read files, list folders
FILE_READ = 1 << 2
_CREATE, _ADD, _RESTRICT = 444, 445, 446  # the same numbers on every architecture

_BLOCKED = (
    "socket.", "subprocess.", "ctypes.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "pty.",
    "os.kill", "os.killpg", "os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.link", "os.symlink", "os.truncate",
    "os.chmod", "os.chown", "os.utime", "os.setxattr", "shutil.", "tempfile.", "mmap.", "sqlite3.", "ftplib.",
    "http.client.", "urllib.Request", "smtplib.", "telnetlib.", "webbrowser.", "code.__new__", "sys.addaudithook",
)  # fmt: skip


def limits(cpu_seconds: int) -> None:
    if resource is None:
        return
    for name, value in (
        ("RLIMIT_CORE", 0),
        ("RLIMIT_FSIZE", 0),
        ("RLIMIT_NOFILE", 64),
        ("RLIMIT_CPU", cpu_seconds),
        ("RLIMIT_AS", 1 << 30),
        ("RLIMIT_NPROC", 0),
    ):
        try:
            hard = resource.getrlimit(getattr(resource, name))[1]
            capped = value if hard == resource.RLIM_INFINITY else min(value, hard)
            resource.setrlimit(getattr(resource, name), (capped, capped))
        except (AttributeError, OSError, ValueError):
            continue


class _Ruleset(ctypes.Structure):
    _fields_ = [("fs", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scoped", ctypes.c_uint64)]


class _PathRule(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("access", ctypes.c_uint64), ("fd", ctypes.c_int32)]


def landlock(readable: list[str]) -> int:
    """Allow reading below `readable` and nothing else. Returns the kernel's Landlock version, 0 if unavailable."""
    if not sys.platform.startswith("linux"):
        return 0
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        version = libc.syscall(_CREATE, None, ctypes.c_size_t(0), ctypes.c_uint32(1))
    except (OSError, AttributeError):
        return 0
    if version < 1:
        return 0
    handled = (1 << 13) - 1  # execute, write, read, list, remove, create
    if version >= 2:
        handled |= 1 << 13  # move between folders
    if version >= 3:
        handled |= 1 << 14  # truncate
    rules = _Ruleset(handled, 3 if version >= 4 else 0, 3 if version >= 6 else 0)
    size = 24 if version >= 6 else 16 if version >= 4 else 8
    ruleset = libc.syscall(_CREATE, ctypes.byref(rules), ctypes.c_size_t(size), ctypes.c_uint32(0))
    if ruleset < 0:
        return 0
    for path in readable:
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            continue
        rule = _PathRule(FS_READ if os.path.isdir(path) else FILE_READ, fd)
        libc.syscall(_ADD, ctypes.c_int(ruleset), ctypes.c_int(1), ctypes.byref(rule), ctypes.c_uint32(0))
        os.close(fd)
    if libc.prctl(38, 1, 0, 0, 0) or libc.syscall(_RESTRICT, ctypes.c_int(ruleset), ctypes.c_uint32(0)):
        os.close(ruleset)
        return 0
    os.close(ruleset)
    return version


def audit(readable: list[str]) -> None:
    real_path = lambda p: os.path.normcase(os.path.realpath(p))  # noqa: E731
    roots = tuple(real_path(p) for p in readable)

    def hook(event: str, args: tuple) -> None:
        if event == "open":
            path, mode, flags = (*args, None, None)[:3]
            writes = isinstance(mode, str) and set(mode) & set("wax+")
            if writes or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
                raise PermissionError("Plugins cannot write files")
            if isinstance(path, bytes):
                path = os.fsdecode(path)
            if isinstance(path, str):
                real = real_path(path)
                if not any(real == root or real.startswith(root + os.sep) for root in roots):
                    raise PermissionError("Plugins can only read their own folder")
        elif event.startswith(_BLOCKED):
            raise PermissionError(f"Plugins cannot use {event.split('.')[0]}. Use the SDK instead.")

    sys.addaudithook(hook)


def engage(folders: list[str], cpu_seconds: int) -> int:
    system = [p for p in (os.path.dirname(os.__file__), "/lib", "/lib64", "/usr/lib", "/usr/lib64", "/usr/share/zoneinfo",
                          "/etc/localtime", "/dev/null", "/dev/urandom", "/etc/ld.so.cache") if os.path.exists(p)]  # fmt: skip
    if getattr(sys, "frozen", False):  # the packaged program reads its own modules from these. They hold no user data.
        system += [sys._MEIPASS, sys.executable]
    elif sys.platform == "win32":
        system.append(sys.base_prefix)
    limits(cpu_seconds)
    level = landlock([*folders, *system])
    audit([*folders, *system])
    return level
