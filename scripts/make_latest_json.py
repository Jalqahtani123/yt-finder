"""Write latest.json, which the desktop app reads to find and check an update.

usage: make_latest_json.py <folder with installers and .sig files> <tag> <owner/repository>
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

# The app asks for its own kind of installer first, then for the plain system name.
KINDS = {
    "-setup.exe": ("windows-x86_64-nsis", "windows-x86_64"),
    ".msi": ("windows-x86_64-msi",),
    ".AppImage": ("linux-x86_64-appimage", "linux-x86_64"),
    ".deb": ("linux-x86_64-deb",),
}


def manifest(folder: Path, tag: str, repository: str) -> dict:
    platforms = {}
    for file in sorted(folder.iterdir()):
        for ending, names in KINDS.items():
            if not file.name.endswith(ending):
                continue
            signature = file.with_name(f"{file.name}.sig")
            if not signature.is_file():
                raise SystemExit(f"{file.name} is not signed")
            if " " in file.name or any(name in platforms for name in names):
                raise SystemExit(f"{file.name} cannot be published under that name")
            url = f"https://github.com/{repository}/releases/download/{tag}/{file.name}"
            platforms |= {name: {"url": url, "signature": signature.read_text("utf-8").strip()} for name in names}
    missing = {name for names in KINDS.values() for name in names} - platforms.keys()
    if missing:
        raise SystemExit(f"No installer for {', '.join(sorted(missing))}")
    return {
        "version": tag.removeprefix("v"),
        "pub_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "notes": f"https://github.com/{repository}/releases/tag/{tag}",
        "platforms": platforms,
    }


if __name__ == "__main__":
    target = Path(sys.argv[1])
    (target / "latest.json").write_text(json.dumps(manifest(target, *sys.argv[2:4]), indent=2), "utf-8")
