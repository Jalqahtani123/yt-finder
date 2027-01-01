"""Windows limits for a plugin's process. The counterpart of the resource limits in runtime/sandbox.py.

A job object caps its memory, stops it starting other programs, and ends it when ScoutOS ends, however that happens.
"""

from __future__ import annotations

import ctypes
import logging
import subprocess
from ctypes import wintypes

log = logging.getLogger(__name__)
MEMORY = 1 << 30
_ACTIVE_PROCESS, _PROCESS_MEMORY, _KILL_ON_CLOSE = 0x8, 0x100, 0x2000
_EXTENDED_LIMITS = 9


class _Basic(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
        ("min_set", ctypes.c_size_t), ("max_set", ctypes.c_size_t), ("active", wintypes.DWORD),
        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
    ]  # fmt: skip


class _Extended(ctypes.Structure):
    _fields_ = [
        ("basic", _Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
        ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t),
    ]  # fmt: skip


def confine(process: subprocess.Popen, alone: bool) -> None:
    """`alone` forbids child processes. A development install needs one, because its python.exe starts the real one."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    limits = _Extended()
    limits.basic.flags = _PROCESS_MEMORY | _KILL_ON_CLOSE | (_ACTIVE_PROCESS if alone else 0)
    limits.basic.active = 1
    limits.process_memory = MEMORY
    job = kernel.CreateJobObjectW(None, None)
    if not (
        job
        and kernel.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
        and kernel.AssignProcessToJobObject(job, int(process._handle))  # type: ignore[attr-defined]
    ):
        process.kill()
        raise OSError(ctypes.get_last_error(), "The plugin could not be confined")  # type: ignore[attr-defined]
    process._scoutos_job = subprocess.Handle(job)  # type: ignore[attr-defined]  # closed, and so ended, with the process
