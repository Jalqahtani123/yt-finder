"""Run the web server, and start it afresh in the same process when an import asks for it.

Staying in one process works the same everywhere: a container does not depend on its restart policy, and the desktop
window does not see its server disappear.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable

import uvicorn
from fastapi import FastAPI


def run_once(app: FastAPI, sock: socket.socket | None = None, started: Callable[[uvicorn.Server], None] | None = None,
             **options) -> tuple[uvicorn.Server, bool]:  # fmt: skip
    """Serve until told to stop. Returns the server, and whether it stopped to be started again."""
    # Open event streams must not hold up the end for longer than this.
    server = uvicorn.Server(
        uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=5, **options)
    )
    again = threading.Event()

    def restart() -> None:
        again.set()
        server.should_exit = True

    app.state.restart = restart
    if started:
        started(server)
    server.run(sockets=[sock] if sock else None)
    return server, again.is_set()
