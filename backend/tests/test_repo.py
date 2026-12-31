"""The secret check that runs before every commit and in CI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "scripts" / "check_secrets.py"


def check(repo: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), "--staged"], cwd=repo, capture_output=True, text=True)


def test_secret_check_blocks_keys_and_databases_without_printing_them(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    fake = "sk-ant-" + "x1" * 20  # built here so this file passes the check itself
    files = {
        "ok.py": "KEY = os.environ['ANTHROPIC_API_KEY']",
        "leak.py": f"KEY = '{fake}'",
        "data.db": "x",
        ".env": "A=1",
    }
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    subprocess.run(["git", "add", "-f", "ok.py"], cwd=tmp_path, check=True)
    assert check(tmp_path).returncode == 0
    subprocess.run(["git", "add", "-f", "."], cwd=tmp_path, check=True)
    result = check(tmp_path)
    assert result.returncode == 1 and fake not in result.stdout
    assert {line.split(":")[0] for line in result.stdout.splitlines()} == {"leak.py", "data.db", ".env"}
