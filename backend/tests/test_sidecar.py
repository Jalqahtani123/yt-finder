"""The desktop app's server, run the way the window runs it, and the files that package and install ScoutOS."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing, contextmanager
from pathlib import Path

import pytest

import scoutos
import scoutos_sidecar as sidecar

ROOT = Path(__file__).parents[2]
WINDOWS = sys.platform == "win32"


@contextmanager
def running(home: Path):
    # SIDECAR runs the packaged program instead, once it has been built.
    program = [os.environ["SIDECAR"]] if os.environ.get("SIDECAR") else [sys.executable, sidecar.__file__]
    env = os.environ | {"APPDATA": str(home), "XDG_DATA_HOME": str(home), "UPDATE_CHECK": "false", "PORT": "1"}
    process = subprocess.Popen(
        program, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=home, text=True
    )
    try:
        yield process
    finally:
        process.stdin.close()
        try:
            process.wait(30)
        finally:
            process.kill()
            process.stdout.close()


def ask(url: str, body=None, **headers):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=10) as answer:
        return json.load(answer)


def wait_for_health(url: str):
    for _ in range(600):
        try:
            return ask(f"{url}/api/health")
        except (urllib.error.URLError, OSError):
            time.sleep(0.1)
    raise AssertionError("never became healthy")


def test_starts_serves_and_leaves_one_clean_file(tmp_path):
    (tmp_path / ".env").write_text("DRY_RUN=false\n")  # a stranger's file in the folder it was started from
    with running(tmp_path) as process:
        first = json.loads(process.stdout.readline())
        assert first["event"] == "listening" and re.fullmatch(r"http://127\.0\.0\.1:\d+", first["url"])
        assert wait_for_health(first["url"])["version"] == scoutos.__version__
        with pytest.raises(urllib.error.HTTPError, match="400"):  # another site's name pointed at this computer
            ask(f"{first['url']}/api/health", Host="evil.test")
        setup = {"username": "owner", "password": "correct-horse-battery"}
        assert ask(f"{first['url']}/api/auth/setup", setup)
        data = tmp_path / ("ScoutOS" if WINDOWS else "scoutos")
        assert (data / ".encryption_key").is_file() and (data / "scoutos.db-wal").exists()
        process.stdin.close()
        assert process.wait(30) == 0
    assert not (data / "scoutos.db-wal").exists()
    assert "WAL checkpoint complete" in (data / "logs" / "scoutos.log").read_text("utf-8")
    assert "dry run on" in (data / "logs" / "scoutos.log").read_text("utf-8")
    with closing(sqlite3.connect(data / "scoutos.db")) as db:
        assert db.execute("SELECT username FROM users").fetchall() == [("owner",)]


def test_a_window_that_closes_at_once_still_leaves_cleanly(tmp_path):
    with running(tmp_path) as process:
        json.loads(process.stdout.readline())
        process.stdin.close()  # long before it is ready
        assert process.wait(60) == 0
    assert not list(tmp_path.rglob("scoutos.db-wal"))


def test_a_port_in_use_is_skipped_and_only_this_computer_is_served():
    first, second = sidecar.listen(), sidecar.listen()
    try:
        assert first.getsockname()[0] == second.getsockname()[0] == "127.0.0.1"
        assert first.getsockname()[1] != second.getsockname()[1]
    finally:
        first.close()
        second.close()


def test_one_server_per_data_folder(tmp_path):
    held = sidecar.lock(tmp_path)
    with pytest.raises(sidecar.AlreadyRunning):
        sidecar.lock(tmp_path, wait=0)
    held.close()
    sidecar.lock(tmp_path, wait=0).close()


def test_settings_come_from_the_data_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("DATA_DIR", "/elsewhere")
    (tmp_path / ".env").write_text("BACKUP_RETENTION_DAYS=3\n")
    settings = sidecar.build_settings(tmp_path, 8090)
    assert (settings.host, settings.data_dir, settings.desktop) == ("127.0.0.1", tmp_path, True)
    assert settings.backup_retention_days == 3 and settings.public_base_url == "http://localhost:8090"
    (tmp_path / ".env").write_text("PUBLIC_BASE_URL=https://scout.example\n")
    assert sidecar.build_settings(tmp_path, 8090).public_base_url == "https://scout.example"


@pytest.mark.skipif(WINDOWS, reason="checks Linux paths")
def test_where_data_lives(monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", "/home/me")
    assert sidecar.data_dir() == Path("/home/me/.local/share/scoutos")
    monkeypatch.setattr(sidecar.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", "/Users/me/AppData/Roaming")
    assert sidecar.data_dir() == Path("/Users/me/AppData/Roaming/ScoutOS")


# Files ---------------------------------------------------------------------------------


def test_every_part_has_the_same_version():
    cargo = (ROOT / "desktop/src-tauri/Cargo.toml").read_text("utf-8")
    project = (ROOT / "backend/pyproject.toml").read_text("utf-8")
    web = json.loads((ROOT / "frontend/package.json").read_text("utf-8"))["version"]
    found = {re.search(r'^version = "(.+)"', text, re.M)[1] for text in (cargo, project)} | {web}
    assert found == {scoutos.__version__}


def test_zimaos_file_is_plain_and_matches_the_normal_one():
    """ZimaOS imports the file as it is, without filling in variables."""
    plain = (ROOT / "docker-compose.zimaos.yml").read_text("utf-8")
    normal = (ROOT / "docker-compose.yml").read_text("utf-8")
    assert "$" not in plain and "SCOUTOS_IMAGE" not in plain
    assert "- /DATA/AppData/scoutos/data:/data" in plain and 'PUID: "1000"' in plain and 'PGID: "1000"' in plain
    for shared in ("shm_size: 256m", "stop_grace_period: 30s", "init: true", "host.docker.internal:host-gateway"):
        assert shared in plain and shared in normal
    for setting in ("HOST: 0.0.0.0", 'PORT: "8088"', "DATA_DIR: /data"):
        assert setting in plain
    # The published image says by itself that it is one, and building it needs nothing from ghcr.io.
    publish = (ROOT / ".github/workflows/docker-publish.yml").read_text("utf-8")
    assert "build-args: SCOUTOS_IMAGE=" in publish and "workflow_dispatch:" in publish
    assert "from=ghcr.io" not in (ROOT / "Dockerfile").read_text("utf-8").lower()
    assert plain.split("\nx-casaos:")[1] == normal.split("\nx-casaos:")[1]


def test_update_list_needs_every_installer_signed(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    from make_latest_json import manifest

    files = ["S_2.0.0_x64-setup.exe", "S_2.0.0_x64_en-US.msi", "S_2.0.0_amd64.AppImage", "S_2.0.0_amd64.deb"]
    for name in files:
        (tmp_path / name).write_text("program")
        (tmp_path / f"{name}.sig").write_text(f"signature of {name}\n")
    made = manifest(tmp_path, "v2.0.0", "a/b")
    assert made["version"] == "2.0.0" and len(made["platforms"]) == 6
    assert made["platforms"]["linux-x86_64"] == {
        "url": "https://github.com/a/b/releases/download/v2.0.0/S_2.0.0_amd64.AppImage",
        "signature": "signature of S_2.0.0_amd64.AppImage",
    }
    (tmp_path / f"{files[1]}.sig").unlink()
    with pytest.raises(SystemExit, match="not signed"):
        manifest(tmp_path, "v2.0.0", "a/b")
    (tmp_path / files[1]).unlink()
    with pytest.raises(SystemExit, match="No installer for windows-x86_64-msi"):
        manifest(tmp_path, "v2.0.0", "a/b")


DOCKER = """#!/bin/sh
echo "$*" >> "$LOG"
case "$*" in
  *" ps "*) echo abc ;;
  *backup*) [ -z "$BACKUP_FAILS" ] || exit 1 ;;
esac
"""


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """A clone that is one version behind, with a person's own files in it and a stand-in for Docker."""
    home, clone, tools = tmp_path / "home", tmp_path / "clone", tmp_path / "tools"
    home.mkdir()
    tools.mkdir()
    (tools / "docker").write_text(DOCKER)
    (tools / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("LOG", str(tmp_path / "log"))
    for name in ("SCOUTOS_IMAGE", "SCOUTOS_DATA", "SCOUTOS_PORT", "ENCRYPTION_KEY"):
        monkeypatch.delenv(name, raising=False)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "t")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "t@example.com")

    def git(*arguments, at=home):
        subprocess.run(["git", "-c", "commit.gpgsign=false", *arguments], cwd=at, check=True, capture_output=True)

    def publish(**files):
        for name, text in files.items():
            path = home / {"env": ".env", "ignore": ".gitignore"}.get(name, name)
            path.write_text(text)
        git("add", "-Af")
        git("commit", "-m", "x")

    git("init", "-b", "main")
    for name in ("install.sh", "update.sh"):
        shutil.copy(ROOT / name, home / name)
    publish(ignore=".env\ndata/\n", app="1\n", notes="1\n")
    git("clone", str(home), str(clone), at=tmp_path)
    (clone / ".env").write_text("SCOUTOS_PORT=9000\n")
    (clone / "data").mkdir()
    (clone / "data" / ".encryption_key").write_text("precious")

    def update(**env):
        done = subprocess.run(
            ["bash", "update.sh"], cwd=clone, capture_output=True, text=True, env=os.environ | env, check=False
        )
        log = tmp_path / "log"
        assert (clone / "data" / ".encryption_key").read_text() == "precious"
        return done, log.read_text().splitlines() if log.exists() else []

    return clone, publish, update


posix_only = pytest.mark.skipif(WINDOWS, reason="update.ps1 is for Windows")


@posix_only
def test_update_gets_the_code_backs_up_and_then_restarts(copy):
    clone, publish, update = copy
    publish(app="2\n")
    (clone / "notes").write_text("mine\n")  # a local change the update has nothing to do with
    done, log = update()
    assert done.returncode == 0, done.stderr
    assert (clone / "app").read_text() == "2\n" and (clone / "notes").read_text() == "mine\n"
    assert (clone / ".env").read_text() == "SCOUTOS_PORT=9000\n"
    build, backup, up = (next(i for i, line in enumerate(log) if word in line) for word in ("build", "backup", "up -d"))
    assert build < backup < up and "localhost:9000" in done.stdout and "data/.encryption_key" in done.stdout


@posix_only
@pytest.mark.parametrize("file", ["app", "env"])
def test_update_never_replaces_a_persons_file(copy, file):
    """`app` was edited here. `.env` is ignored by Git, which plain `git pull` would overwrite without a word."""
    clone, publish, update = copy
    mine = clone / (".env" if file == "env" else file)
    mine.write_text("mine\n")
    publish(**{file: "theirs\n"})
    done, log = update()
    assert done.returncode == 1 and "Nothing was updated" in done.stderr
    assert mine.read_text() == "mine\n" and not any("up -d" in line for line in log)


@posix_only
def test_update_stops_if_the_backup_fails(copy):
    done, log = copy[2](BACKUP_FAILS="1")
    assert done.returncode == 1 and "backup failed" in done.stderr and not any("up -d" in line for line in log)


@posix_only
def test_update_with_a_published_image_leaves_the_folder_alone(copy):
    clone, publish, update = copy
    publish(app="2\n")
    (clone / ".env").write_text('SCOUTOS_IMAGE="ghcr.io/x/scoutos:latest"\n')
    done, log = update()
    assert done.returncode == 0, done.stderr
    assert (clone / "app").read_text() == "1\n" and "compose pull" in log and "compose up -d" in log
    assert not any("build" in line for line in log)
