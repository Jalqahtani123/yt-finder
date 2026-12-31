"""Entry point of a plugin's own process: `python -I -S bootstrap.py <plugin folder> <module> [shared folder]`.

It reads one JSON request from standard input, runs the plugin, and writes JSON lines back. Started with no
environment, no network and read access to nothing but the plugin's folder.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    folder, module = sys.argv[1], sys.argv[2]
    shared = sys.argv[3:]
    # The protocol gets private descriptors, so a stray print() in a plugin cannot corrupt it.
    reader = os.fdopen(os.dup(0), "r", encoding="utf-8")
    writer = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)

    sys.path[:0] = [HERE]
    import sandbox

    request = json.loads(reader.readline())
    if folder != "-":
        sys.path.insert(0, folder)
    # Loaded before the lock, because they need files or calls that are refused afterwards.
    import html.parser  # noqa: F401
    import re  # noqa: F401
    import urllib.robotparser  # noqa: F401

    import scoutos_sdk as sdk

    level = sandbox.engage([p for p in (folder, HERE, *shared) if p != "-"], int(request.get("cpu_seconds", 120)))
    link = sdk._Link(reader, writer)
    if request["op"] == "probe":
        link.send({"t": "done", "result": {"landlock": level}})
        return 0
    try:
        spec = importlib.util.spec_from_file_location("scoutos_plugin", os.path.join(folder, module))
        assert spec and spec.loader
        code = importlib.util.module_from_spec(spec)
        sys.modules["scoutos_plugin"] = code
        spec.loader.exec_module(code)
        link.send({"t": "done", "result": sdk._dispatch(code, link, request, shared[0] if shared else "")})
    except sdk.PluginError as exc:
        link.send({"t": "error", "message": str(exc)[:500], "expected": True})
    except BaseException as exc:
        traceback.print_exc()
        link.send({"t": "error", "message": f"{type(exc).__name__}: {exc}"[:500], "expected": False})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
