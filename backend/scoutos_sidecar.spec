# Builds the desktop app's server as one file, named the way Tauri expects it:
#   uv run --group desktop pyinstaller --noconfirm --distpath ../desktop/src-tauri/binaries scoutos_sidecar.spec
# The web app must have been built first (npm run build in frontend).
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

HERE = Path(SPECPATH)
sys.path.insert(0, str(HERE))  # so that the collectors below can find scoutos
if not (HERE / "scoutos" / "static" / "index.html").is_file():
    raise SystemExit("Build the web app first: npm run build in frontend")

arch = {"AMD64": "x86_64", "arm64": "aarch64"}.get(platform.machine(), platform.machine())
system = {"win32": "pc-windows-msvc", "darwin": "apple-darwin"}.get(sys.platform, "unknown-linux-gnu")


def repository() -> str:
    """Where this copy comes from, so that it can look for updates there."""
    if name := os.environ.get("GITHUB_REPOSITORY"):
        return name
    asked = subprocess.run(["git", "remote", "get-url", "origin"], cwd=HERE, capture_output=True, text=True)
    found = re.search(r"([\w.-]+/[\w.-]+?)(?:\.git)?/?$", asked.stdout.strip())
    return found.group(1) if found else ""


note = Path(workpath) / "repository.txt"
note.parent.mkdir(parents=True, exist_ok=True)
note.write_text(repository(), encoding="utf-8")

# Migrations, plugins and their sandbox are read from disk as source. Everything else goes in compiled.
READ_AS_SOURCE = ("migrations", "builtin", "runtime")
files = [
    (source, folder)
    for source, folder in collect_data_files("scoutos", include_py_files=True, excludes=["repository.txt"])
    if not source.endswith(".py") or any(part in READ_AS_SOURCE for part in Path(source).parts)
]
for needed in ("migrations/env.py", "runtime/bootstrap.py", "static/index.html", "builtin/csv-import-enricher/plugin.py"):
    if not any(Path(source).as_posix().endswith(needed) for source, _ in files):
        raise SystemExit(f"{needed} was not collected")

# Parts of packages that ScoutOS never uses: reloading and YAML log settings in uvicorn, help texts, and Playwright's
# type declarations and trace viewer.
NOT_USED = ["watchfiles", "yaml", "pydoc_data", "tkinter", "pytest", "IPython", "setuptools", "pip"]
NOT_USED_FILES = ("playwright/driver/package/types/", "playwright/driver/package/lib/vite/")

analysis = Analysis(
    ["scoutos_sidecar.py"],
    pathex=[str(HERE)],
    datas=[
        *files,
        *copy_metadata("mcp"),
        (str(note), "scoutos"),
    ],
    hiddenimports=[*collect_submodules("scoutos"), "html.parser", "urllib.robotparser", "csv", "logging.config"],
    excludes=NOT_USED,
    noarchive=False,
)
analysis.datas = [d for d in analysis.datas if not d[0].replace("\\", "/").startswith(NOT_USED_FILES)]
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name=f"scoutos-sidecar-{arch}-{system}",
    icon="../desktop/src-tauri/icons/icon.ico" if sys.platform == "win32" else None,
    console=True,  # it needs standard input and output. The window starts it without showing a console.
    upx=False,
    strip=False,
)
