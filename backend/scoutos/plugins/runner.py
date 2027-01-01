"""Runs one plugin operation in its own locked-down process and relays its requests to the broker."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .broker import Broker, Refused, redact
from .manifest import Manifest

log = logging.getLogger(__name__)
RUNTIME = Path(__file__).parent / "runtime"
MAX_LINE = 12_000_000


class PluginFailure(RuntimeError):
    """The plugin stopped. The message is safe to show."""


WINDOWS = sys.platform == "win32"
FROZEN = getattr(sys, "frozen", False)  # one packaged program, which also starts plugins


def _environment() -> dict[str, str]:
    """Never the server's own environment, which can hold keys."""
    if WINDOWS:
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        env = {"SYSTEMROOT": root, "PATH": rf"{root}\System32"}
    else:
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
    # Without these the packaged program would unpack itself again for every plugin.
    return env | ({k: v for k, v in os.environ.items() if k.startswith("_PYI_")} if FROZEN else {})


def _spawn(folder: str, module: str, shared: Path | None) -> subprocess.Popen[str]:
    host = [sys.executable, "--plugin"] if FROZEN else [sys.executable, "-I", "-S", "-B", str(RUNTIME / "bootstrap.py")]
    command = [*host, folder, module]
    process = subprocess.Popen(
        [*command, str(shared)] if shared else command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=folder if folder != "-" else None,
        env=_environment(),
        start_new_session=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if WINDOWS:  # before it gets a request, so before any plugin code runs
        from . import winjob

        winjob.confine(process, alone=FROZEN)
    return process


def _kill(process: subprocess.Popen[str]) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        process.kill() if WINDOWS else os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(3)


def run(
    folder: Path | None,
    manifest: Manifest | None,
    op: str,
    data: dict[str, Any],
    config: dict[str, Any],
    broker: Broker | None,
    *,
    simulate: bool = True,
    shared: Path | None = None,
    timeout: float = 180,
    on_entity: Callable[[dict[str, Any]], None] = lambda e: None,
    on_progress: Callable[[str], None] = lambda t: None,
    should_stop: Callable[[], bool] = lambda: False,
) -> Any:
    name = manifest.name if manifest else "The plugin runner"
    secrets = [str(config[k]) for k in (manifest.secret_keys if manifest else []) if config.get(k)]
    process = _spawn(str(folder) if folder else "-", manifest.entry if manifest else "-", shared)
    assert process.stdin and process.stdout and process.stderr
    lines: queue.Queue[str | None] = queue.Queue(maxsize=200)
    errors: list[str] = []

    def pump_out() -> None:
        with contextlib.suppress(ValueError):
            while line := process.stdout.readline(MAX_LINE):  # type: ignore[union-attr]
                lines.put(line)
        lines.put(None)

    def pump_err() -> None:
        with contextlib.suppress(ValueError):
            for line in process.stderr:  # type: ignore[union-attr]
                errors.append(line[:500])
                del errors[:-40]

    for target in (pump_out, pump_err):
        threading.Thread(target=target, daemon=True, name=f"plugin-{target.__name__}").start()

    def send(message: dict[str, Any]) -> None:
        with contextlib.suppress(BrokenPipeError, ValueError):
            process.stdin.write(json.dumps(message, default=str) + "\n")  # type: ignore[union-attr]
            process.stdin.flush()  # type: ignore[union-attr]

    deadline = time.monotonic() + timeout
    if broker:
        broker.deadline = deadline
    try:
        send({"op": op, "input": data, "config": config, "meta": {"dry_run": simulate}, "cpu_seconds": int(timeout)})
        while True:
            if should_stop():
                raise PluginFailure("Stopped")
            if time.monotonic() > deadline:
                raise PluginFailure(f"{name} did not finish within {timeout:.0f} seconds")
            try:
                line = lines.get(timeout=0.25)
            except queue.Empty:
                continue
            if line is None:
                tail = redact("".join(errors[-6:]), secrets).strip()
                log.warning("Plugin %s ended early. %s", name, tail)
                last = tail.splitlines()[-1][:200] if tail else "no message"
                raise PluginFailure(f"{name} stopped unexpectedly: {last}")
            try:
                message = json.loads(line)
                kind = message["t"]
            except (ValueError, KeyError, TypeError) as exc:
                raise PluginFailure(f"{name} sent something ScoutOS cannot read") from exc
            if kind == "entity":
                on_entity(message["entity"])
            elif kind == "progress":
                on_progress(redact(str(message["text"]), secrets))
            elif kind == "log":
                log.info("Plugin %s: %s", name, redact(str(message["text"]), secrets))
            elif kind == "call":
                try:
                    if not broker:
                        raise Refused("Not available")
                    reply = {"ok": True, "value": broker.answer(str(message["name"]), dict(message["args"]))}
                except Refused as exc:
                    reply = {"ok": False, "error": str(exc)}
                except TypeError:
                    reply = {"ok": False, "error": "That request has the wrong arguments"}
                send({"id": message["id"], **reply})
            elif kind == "error":
                if not message.get("expected"):
                    log.warning("Plugin %s failed. %s", name, redact("".join(errors), secrets).strip())
                raise PluginFailure(redact(str(message["message"]), secrets))
            elif kind == "done":
                return message.get("result")
    finally:
        _kill(process)
        for stream in (process.stdin, process.stdout, process.stderr):
            with contextlib.suppress(OSError, ValueError):
                stream.close()


def isolation() -> int:
    """The Landlock version plugins run under. 0 means the kernel does not enforce file access here."""
    try:
        return int(run(None, None, "probe", {}, {}, None, timeout=15)["landlock"])
    except (PluginFailure, KeyError, TypeError):
        log.exception("Could not check plugin isolation")
        return 0
