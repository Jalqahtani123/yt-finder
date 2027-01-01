"""The desktop app's server: the same ScoutOS as in Docker, as one program without a window.

The window (desktop/src-tauri) starts it and talks to it over standard input and output, one JSON object per line:
  out  {"event": "listening", "url": ...}   {"event": "error", "message": ...}   {"event": "install_update"}
  in   {"event": "update", "state": ..., "percent": ..., "message": ...}
When standard input closes, for whatever reason, the server finishes its work, tidies the database and exits. So it can
never be left running without its window.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, TextIO

PORTS = range(8088, 8098)  # a steady address keeps browser bookmarks and sign-in redirects working
WAIT_FOR_LOCK = 20
NOTE = """\
# Settings for the ScoutOS desktop app. Remove the # from a line to use it, then start ScoutOS again.
# Every setting is listed in the README.
# DRY_RUN=false
# OUTREACH_ENABLED=true
# BACKUP_RETENTION_DAYS=14
"""


def data_dir() -> Path:
    """Where everything a person would want to keep is stored. Installers and updates never touch it."""
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "ScoutOS"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ScoutOS"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "scoutos"


class AlreadyRunning(RuntimeError):
    pass


def lock(folder: Path, wait: float = WAIT_FOR_LOCK) -> TextIO:
    """One server per data folder. The system releases it even after a crash."""
    handle = (folder / ".lock").open("a+")
    deadline = time.monotonic() + wait
    while True:
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if time.monotonic() > deadline:
                handle.close()
                raise AlreadyRunning from None
            time.sleep(0.25)


def listen(wanted: int | None = None):
    """A socket only this computer can reach: on `wanted` again after an import, else on the usual port if it is free."""
    import socket

    for port in (*([wanted] * 20 if wanted else []), *PORTS, 0):
        if port:
            with socket.socket() as probe:  # Windows lets two programs share a port, so ask before taking it
                probe.settimeout(0.3)
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    continue
        sock = socket.socket()
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            sock.listen(128)
            return sock
        except OSError:
            sock.close()
            if port == wanted:
                time.sleep(0.25)  # the system may take a moment to let go of it
    raise RuntimeError("No free port")


def own_streams() -> tuple[TextIO, TextIO]:
    """Keep the two pipes to the window private, so that programs started later cannot read, write or block them."""
    incoming = os.fdopen(os.dup(0), "r", encoding="utf-8", errors="replace")
    outgoing = os.fdopen(os.dup(1), "w", encoding="utf-8")
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.dup2(null, 1)
    os.close(null)
    return incoming, outgoing


def clean_environment(data: Path) -> None:
    # The packaged program loads its own libraries. A browser or Git started from here needs the system's.
    for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = os.environ.pop(f"{name}_ORIG", None)
        if getattr(sys, "frozen", False):
            os.environ.pop(name, None)
            if original:
                os.environ[name] = original
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(data / "browsers")


def build_settings(data: Path, port: int):
    from scoutos.config import Settings

    file = data / ".env"
    fixed: dict[str, Any] = {
        "host": "127.0.0.1", "port": port, "data_dir": data, "desktop": True, "log_file": data / "logs" / "scoutos.log",
    }  # fmt: skip
    if "public_base_url" not in Settings(_env_file=file).model_fields_set:
        fixed["public_base_url"] = f"http://localhost:{port}"
    return Settings(_env_file=file, **fixed)


def serve(incoming: TextIO, outgoing: TextIO) -> int:
    def tell(**message: Any) -> None:
        with contextlib.suppress(OSError, ValueError):
            outgoing.write(json.dumps(message) + "\n")
            outgoing.flush()

    data = data_dir()
    try:
        data.mkdir(parents=True, exist_ok=True)
        if sys.platform != "win32":
            data.chmod(0o700)
        held = lock(data)
    except AlreadyRunning:
        tell(event="error", message="ScoutOS is already running. Close the other one first.")
        return 3
    except OSError as exc:
        tell(event="error", message=f"ScoutOS cannot write to {data} ({exc.strerror}).")
        return 4
    log_file = data / "logs" / "scoutos.log"
    now = SimpleNamespace(server=None, context=None, closing=False)
    finished = threading.Event()

    def follow() -> None:
        with contextlib.suppress(OSError, ValueError):
            for line in incoming:
                with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):
                    message = json.loads(line)
                    if message["event"] == "update" and "updates" in now.context.services:
                        now.context.services["updates"].report(
                            str(message["state"]), message.get("percent"), str(message.get("message") or "")
                        )
        now.closing = True
        # A server that is still starting has nothing to shut down yet, and uvicorn would skip tidying the database.
        while not finished.wait(0.05):
            if now.server and now.server.started:
                now.server.should_exit = True

    def begin(server: Any) -> None:
        now.server = server

    def started_from(port: int | None) -> tuple[int, bool]:
        """Run the server until it stops. Returns its port and whether an import wants it to start again."""
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        from scoutos.context import AppContext
        from scoutos.main import create_app
        from scoutos.ops import transfer
        from scoutos.serving import run_once

        sock = listen(port)
        port = sock.getsockname()[1]
        settings = build_settings(data, port)
        imported = transfer.finish(settings)
        if imported:
            settings = build_settings(data, port)
        context = now.context = AppContext.build(settings)
        context.services["last_import"] = imported
        if os.environ.get("SCOUTOS_UPDATER") == "1":
            context.services["desktop_update"] = lambda: tell(event="install_update")
        app = create_app(settings, context)
        # A web page cannot point its own domain at this computer and talk to ScoutOS as if it were that site.
        names = {"127.0.0.1", "localhost", settings.public_base_url.split("://")[-1].split("/")[0].split(":")[0]}
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=sorted(names))
        # After an import this makes the window load the page again.
        tell(event="listening", url=f"http://127.0.0.1:{port}")
        server, again = run_once(app, sock, begin)
        if not server.started:
            raise RuntimeError("The server did not start")
        return port, again

    threading.Thread(target=follow, daemon=True, name="window").start()
    try:
        if not (data / ".env").exists():
            (data / ".env").write_text(NOTE, encoding="utf-8")
        clean_environment(data)
        port, again = started_from(None)
        while again and not now.closing:
            port, again = started_from(port)
    except (Exception, SystemExit) as exc:
        _note_crash(log_file)
        tell(event="error", message=f"ScoutOS could not start ({type(exc).__name__}). Details are in {log_file}")
        return 1
    finally:
        finished.set()
    held.close()
    return 0


def _note_crash(log_file: Path) -> None:
    import logging

    from scoutos.logging_setup import configure_logging

    configure_logging("INFO", log_file)
    logging.getLogger("scoutos.desktop").exception("ScoutOS could not start")


def run_plugin(arguments: list[str]) -> int:
    """This program is also the Python that plugins run in, each in a process of its own."""
    runtime = Path(__file__).resolve().parent / "scoutos" / "plugins" / "runtime"
    sys.argv = [str(runtime / "bootstrap.py"), *arguments]
    sys.path.insert(0, str(runtime))
    import bootstrap  # type: ignore[import-not-found]

    return bootstrap.main()


def main() -> int:
    if sys.argv[1:2] == ["--plugin"]:
        return run_plugin(sys.argv[2:])
    if sys.argv[1:2] == ["--version"]:
        from scoutos import __version__

        print(__version__)
        return 0
    return serve(*own_streams())


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    import logging

    logging.shutdown()
    os._exit(code)  # the database is closed by now. A web request still waiting for an answer must not delay this.
