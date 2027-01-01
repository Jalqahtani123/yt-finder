"""Use a fresh ScoutOS the way a person would: create an account, export, import, forget the password and reset it.

usage: test_container.py <address> <command that prints password-reset.txt>
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.request
from http.cookiejar import CookieJar

address, show_file = sys.argv[1:3]
browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def call(path: str, body=None, raw: bytes | None = None) -> bytes:
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f"{address}/api{path}", data, {"Content-Type": "application/json"})
    with browser.open(request, timeout=60) as answer:
        return answer.read()


def ask(path: str, body=None, raw: bytes | None = None):
    return json.loads(call(path, body, raw))


first, second = "correct-horse-battery", "a-brand-new-password"
ask("/auth/setup", {"username": "owner", "password": first})
ask("/onboarding/demo", {})
made = ask("/transfer/export", {"password": first})
bundle = call(f"/transfer/export/{made['token']}")
print(made["name"], f"{len(bundle) / 1e6:.1f} MB")

done = ask("/transfer/import/apply", {"token": ask("/transfer/import", raw=bundle)["token"]})
for _ in range(120):
    time.sleep(0.5)
    try:
        now = ask("/transfer/status")
    except OSError:
        continue
    if now["instance"] != done["instance"]:
        break
assert now["last_import"] == {"ok": True, "message": "", "saved": done["saved"]}, now

ask("/auth/reset/request", {"username": "owner"})
text = subprocess.run(show_file.split(), capture_output=True, text=True, check=True).stdout
code = re.search(r"Reset code:\s+(\S+)", text)[1]
assert ask("/auth/reset", {"code": code, "password": second})["username"] == "owner"
assert ask("/auth/login", {"username": "owner", "password": second})["username"] == "owner"
assert subprocess.run(show_file.split(), capture_output=True).returncode != 0, "the file is still there"
print("all good")
