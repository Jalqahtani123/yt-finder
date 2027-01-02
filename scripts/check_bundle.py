#!/usr/bin/env python3
"""Says how large the web app has become, and warns when something big slipped in. It never fails a build.

Run it after `npm run build`. "First load" is what the browser needs before it can show any page: the entry script and
the styles that index.html names. Everything else is loaded when a page asks for it.
"""

from __future__ import annotations

import gzip
import os
import re
import sys
from pathlib import Path

BUILT = Path(__file__).resolve().parent.parent / "backend" / "scoutos" / "static"
# Bytes at the start of the 2027 overhaul, and generous limits. Raise a limit only when you know what the bytes are for.
ROWS = {
    "All scripts": {"before": (1_241_499, 372_763), "limit": 600_000},
    "All styles": {"before": (73_599, 18_491), "limit": 40_000},
    "First load": {"before": (469_360, 142_067), "limit": 260_000},
}


def sizes(files: list[Path]) -> tuple[int, int]:
    blobs = [file.read_bytes() for file in files]
    return sum(map(len, blobs)), sum(len(gzip.compress(blob, 9, mtime=0)) for blob in blobs)


def main() -> int:
    page = BUILT / "index.html"
    if not page.is_file():
        print("The web app is not built. Run `npm run build` in frontend first", file=sys.stderr)
        return 1
    first = [BUILT / name for name in re.findall(r'(?:src|href)="/(assets/[^"]+\.(?:js|css))"', page.read_text("utf-8"))]
    now = {
        "All scripts": sizes(sorted(BUILT.glob("assets/*.js"))),
        "All styles": sizes(sorted(BUILT.glob("assets/*.css"))),
        "First load": sizes(first),
    }
    lines = ["| | Before | Now | Before, gzip | Now, gzip |", "|---|---:|---:|---:|---:|"]
    for name, (plain, packed) in now.items():
        was, was_packed = ROWS[name]["before"]
        lines.append(f"| {name} | {was:,} | {plain:,} | {was_packed:,} | {packed:,} |")
    print("\n".join(lines))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write("### Size of the web app in bytes\n\n" + "\n".join(lines) + "\n")
    for name, (_, packed) in now.items():
        if packed > (limit := ROWS[name]["limit"]):
            print(f"::warning title=The web app grew::{name}: {packed:,} bytes compressed, more than {limit:,}. See what was added")
    return 0


if __name__ == "__main__":
    sys.exit(main())
