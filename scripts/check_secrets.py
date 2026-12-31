#!/usr/bin/env python3
"""Fail if a tracked file (or, with --staged, a file about to be committed) holds a secret or private data."""

from __future__ import annotations

import re
import subprocess
import sys
from fnmatch import fnmatch

FORBIDDEN_FILES = (
    "*.db", "*.db-*", "*.sqlite*", "*.pem", "*.key", "*.p12", "*.pfx", ".env", "*/.env", ".env.*", "*/.env.*",
    "*.encryption_key", "*id_rsa*", "*id_ed25519*",
)  # fmt: skip
ALLOWED_FILES = (".env.example",)
PATTERNS = {
    "Anthropic key": r"sk-ant-[\w-]{20,}",
    "OpenAI or OpenRouter key": r"\bsk-(?:proj-|or-)?[A-Za-z0-9_-]{32,}",
    "Google API key": r"\bAIza[\w-]{35}",
    "Google OAuth secret": r"\bGOCSPX-[\w-]{20,}",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{40,})",
    "Slack token or webhook": r"\bxox[abprs]-[\w-]{10,}|hooks\.slack\.com/services/T\w{6,}/B\w{6,}/\w{16,}",
    "Discord webhook": r"discord(?:app)?\.com/api/webhooks/\d{15,}/[\w-]{40,}",
    "Discord bot token": r"\b[MNO][\w-]{23,27}\.[\w-]{6}\.[\w-]{27,}",
    "Telegram bot token": r"\b\d{8,10}:AA[\w-]{33}",
    "AWS key": r"\bAKIA[A-Z0-9]{16}\b",
    "Private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Fernet key": r"(?<![\w-])[\w-]{43}=(?![\w=])",
    "Filled-in secret": r"^(?:ENCRYPTION_KEY|\w+_API_KEY|\w+_(?:SECRET|TOKEN|PASSWORD))=[^\s#]+",
    "Personal mailbox": r"\b[\w.+-]+@(?:gmail|googlemail|outlook|hotmail|yahoo|icloud|proton|protonmail)\.\w+\b",
}
RULES = {name: re.compile(pattern, re.MULTILINE) for name, pattern in PATTERNS.items()}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def main() -> int:
    staged = "--staged" in sys.argv
    listing = ("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z") if staged else ("ls-files", "-z")
    problems = []
    for path in filter(None, git(*listing).decode().split("\0")):
        if path not in ALLOWED_FILES and any(fnmatch(path, p) for p in FORBIDDEN_FILES):
            problems.append(f"{path}: this kind of file must not be committed")
            continue
        data = git("show", f":{path}")
        if b"\0" in data[:8000]:
            continue
        text = data.decode("utf-8", "replace")
        for name, rule in RULES.items():
            for found in rule.finditer(text):
                line = text.count("\n", 0, found.start()) + 1
                if "secret-check: allow" not in text.splitlines()[line - 1]:
                    problems.append(f"{path}:{line}: looks like a {name}")  # never print the match
    print("\n".join(problems) or "No secrets or private databases found.")
    return bool(problems)


if __name__ == "__main__":
    raise SystemExit(main())
