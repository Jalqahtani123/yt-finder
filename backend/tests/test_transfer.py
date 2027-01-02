"""Export and import: everything arrives, nothing half-done stays, and a file that was tampered with is refused."""

from __future__ import annotations

import hashlib
import io
import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from contextlib import closing, contextmanager, suppress

import pytest
from alembic import command
from conftest import PASSWORD, make_settings
from fastapi.testclient import TestClient
from test_sidecar import ask, running, wait_for_health

import scoutos_sidecar
from scoutos.config import Settings
from scoutos.context import AppContext
from scoutos.db import search_index
from scoutos.db.migrate import alembic_config
from scoutos.db.models import User
from scoutos.main import create_app
from scoutos.ops import transfer

KEY = "sk-ant-" + "q7" * 16
WINDOWS = sys.platform == "win32"


@contextmanager
def app(folder, **options):
    settings = make_settings(folder, **{"encryption_key": "", **options})
    with TestClient(create_app(settings)) as client:
        client.ctx, client.data, client.restarts = client.app.state.ctx, settings.data_dir, []
        client.app.state.restart = lambda: client.restarts.append(1)
        yield client


def fill(client, title="Main"):
    """An account, a workspace, a saved key, a plugin, a plugin's file and a screenshot."""
    client.post("/api/auth/setup", json={"username": "owner", "password": PASSWORD})
    body = {"name": title, "preset": "indie_games", "product_name": "Lantern Hollow", "target_languages": ["en"]}
    assert client.post("/api/workspaces", json=body).status_code == 201
    with client.ctx.db.session() as s:
        workspace = s.query(User).one().workspace_id
        client.ctx.store.save(s, workspace, "anthropic", {"api_key": KEY})
    for name, text in (
        ("plugins/mine/plugin.py", "x = 1"),
        ("plugin-files/list.csv", "a,b"),
        ("browser/1/1.jpg", "jpg"),
    ):
        (client.data / name).parent.mkdir(parents=True, exist_ok=True)
        (client.data / name).write_text(text)


def export(client) -> bytes:
    made = client.post("/api/transfer/export", json={"password": PASSWORD})
    assert made.status_code == 200, made.text
    return client.get(f"/api/transfer/export/{made.json()['token']}").content


@pytest.fixture(scope="module")
def bundle(tmp_path_factory) -> bytes:
    with app(tmp_path_factory.mktemp("source"), llm_provider="anthropic", dry_run=False, port=9999) as client:
        fill(client)
        return export(client)


def entries(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def pack(files: dict[str, bytes], fix=True, **manifest) -> bytes:
    """A ZIP with these files. With `fix` its list matches them, as someone who knows the format would make it."""
    listed = json.loads(files["manifest.json"]) | manifest
    if fix:
        listed["files"] = {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in files.items()
                           if n != "manifest.json"}  # fmt: skip
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in {**files, "manifest.json": json.dumps(listed).encode()}.items():
            z.writestr(name, content)
    return out.getvalue()


def database(data: bytes, tmp_path, *statements: str) -> bytes:
    path = tmp_path / "edit.db"
    path.write_bytes(entries(data)["scoutos.db"])
    with closing(sqlite3.connect(path)) as db:
        for statement in statements:
            db.execute(statement)
        db.commit()
    return path.read_bytes()


# Export ---------------------------------------------------------------------------------


def test_what_is_in_an_export(bundle):
    files = entries(bundle)
    manifest = json.loads(files["manifest.json"])
    assert {"scoutos.db", "encryption_key", "settings.json", "plugins/mine/plugin.py", "plugin-files/list.csv",
            "browser/1/1.jpg"} <= files.keys()  # fmt: skip
    assert manifest["counts"]["accounts"] == 1 and manifest["format"] == 1
    # The rest belongs to one computer. Dry run stays on after a move until someone turns it off there.
    assert json.loads(files["settings.json"]) == {"llm_provider": "anthropic", "scheduler_enabled": False}


def test_export_asks_for_the_password_and_expires(tmp_path):
    with app(tmp_path) as client:
        fill(client)
        assert client.post("/api/transfer/export", json={"password": "not-my-password"}).status_code == 400
        made = client.post("/api/transfer/export", json={"password": PASSWORD}).json()
        link = f"/api/transfer/export/{made['token']}"
        assert made["name"].startswith("scoutos-export-") and client.get(link).headers["cache-control"] == "no-store"
        assert client.get("/api/transfer/export/" + "x" * 32).status_code == 404
        transfer.expire(client.ctx.settings)
        assert client.get(link).status_code == 200
        old = time.time() - 2 * transfer.KEEP_EXPORT
        os.utime(client.data / ".exports", (old, old))
        transfer.expire(client.ctx.settings)
        assert client.get(link).status_code == 404 and not (client.data / ".exports").exists()
        client.post("/api/auth/logout")
        assert client.post("/api/transfer/export", json={"password": PASSWORD}).status_code == 401
        assert client.post("/api/transfer/import", content=b"x").status_code == 401


def test_export_while_others_write(tmp_path):
    with app(tmp_path) as client:
        fill(client)
        stop, slowest = threading.Event(), [0.0]

        def write():
            while not stop.is_set():
                began = time.monotonic()
                with client.ctx.db.session() as s:
                    s.query(User).one().session_version += 0
                    s.execute(transfer_probe)
                slowest[0] = max(slowest[0], time.monotonic() - began)

        from sqlalchemy import text

        transfer_probe = text(
            "INSERT OR REPLACE INTO system_state (key, value, updated_at) VALUES ('probe', '{}', '2026-01-01')"
        )
        thread = threading.Thread(target=write)
        thread.start()
        try:
            files = entries(export(client))
        finally:
            stop.set()
            thread.join()
        assert files["scoutos.db"].startswith(b"SQLite format 3") and slowest[0] < 3


# Import ---------------------------------------------------------------------------------


def send(client, data: bytes):
    return client.post("/api/transfer/import", content=data)


def test_import_on_a_new_computer(tmp_path, bundle):
    with app(tmp_path) as client:  # nobody has an account yet
        preview = send(client, bundle)
        assert preview.status_code == 200, preview.text
        seen = preview.json()
        assert seen["counts"]["accounts"] == 1 and seen["secrets_readable"] and not seen["updated"] and seen["dry_run"]
        assert client.get("/api/auth/state").json()["needs_setup"]  # nothing has changed
        done = client.post("/api/transfer/import/apply", json={"token": seen["token"]}).json()
        assert done == {"saved": "", "instance": client.ctx.instance, "restarting": True} and client.restarts == [1]
    with app(tmp_path) as client:
        assert client.get("/api/transfer/status").json()["last_import"]["ok"]
        assert client.ctx.instance != done["instance"]
        assert client.post("/api/auth/login", json={"username": "owner", "password": PASSWORD}).status_code == 200
        with client.ctx.db.session() as s:
            assert client.ctx.store.credentials(s, 1, "anthropic")["api_key"] == KEY
        assert (client.data / "plugins/mine/plugin.py").read_text() == "x = 1"
        assert (client.data / "plugin-files/list.csv").read_text() == "a,b"
        assert (client.data / "browser/1/1.jpg").read_text() == "jpg"
        assert Settings(_env_file=client.data / ".env").llm_provider == "anthropic"
        assert not (client.data / ".import").exists()


def test_import_replaces_everything_and_can_be_undone(tmp_path, bundle):
    with app(tmp_path) as client:
        fill(client, "Before")
        (client.data / ".env").write_text("# mine\nDRY_RUN=true\nLLM_PROVIDER=openai\n")
        (client.data / "plugin-files/only-here.txt").write_text("old")
        token = send(client, bundle).json()["token"]
        assert client.post("/api/transfer/import/apply", json={"token": "wrong"}).status_code == 409
        saved = client.post("/api/transfer/import/apply", json={"token": token}).json()["saved"]
        assert send(client, bundle).status_code == 422  # waiting for the restart
        undo = (client.data / "backups" / saved).read_bytes()
    with app(tmp_path) as client:
        client.post("/api/auth/login", json={"username": "owner", "password": PASSWORD})
        assert [w["name"] for w in client.get("/api/workspaces").json()["items"]] == ["Main"]
        assert not (client.data / "plugin-files/only-here.txt").exists()
        text = (client.data / ".env").read_text()
        assert "# mine" in text and "DRY_RUN=true" in text and "openai" not in text  # this computer's own lines stay
        client.post("/api/transfer/import/apply", json={"token": send(client, undo).json()["token"]})
    with app(tmp_path) as client:
        client.post("/api/auth/login", json={"username": "owner", "password": PASSWORD})
        assert [w["name"] for w in client.get("/api/workspaces").json()["items"]] == ["Before"]
        assert (client.data / "plugin-files/only-here.txt").read_text() == "old"


def test_an_older_database_is_brought_up_to_date_before_anything_changes(tmp_path, bundle):
    old = tmp_path / "old"
    ctx = AppContext.build(make_settings(old))
    with ctx.db.engine.begin() as connection:
        config = alembic_config(str(ctx.db.engine.url))
        config.attributes["connection"] = connection
        command.upgrade(config, "0002")
        connection.exec_driver_sql(
            "INSERT INTO users (username, password_hash, role, is_active, session_version, created_at)"
            " VALUES ('elder', 'x', 'ADMIN', 1, 1, '2026-01-01')"
        )
    ctx.close()
    files = entries(bundle) | {"scoutos.db": (old / "data/scoutos.db").read_bytes()}
    with app(tmp_path / "new") as client:
        seen = send(client, pack(files, version="1.0.0", revision="0002")).json()
        assert seen["updated"] and seen["counts"] == {
            "accounts": 1,
            "workspaces": 0,
            "creators": 0,
            "results": 0,
            "plugins": 0,
        }
        client.post("/api/transfer/import/apply", json={"token": seen["token"]})
    with app(tmp_path / "new") as client:
        assert client.get("/api/health").json()["status"] in ("ok", "degraded")
        with client.ctx.db.session() as s:
            assert s.query(User).one().username == "elder"
        assert not list((client.data).glob("backups/scoutos-*.db"))  # it was already up to date when it came in


def test_files_that_are_refused(tmp_path, bundle):
    good = entries(bundle)
    lines = {
        "not a ScoutOS export": [b"", b"PK nonsense", bundle[:-200], pack(good, app="other"), pack({"manifest.json": b"{}"}, app="scoutos")],
        "newer version": [pack(good, format=2), pack(good | {"scoutos.db": database(bundle, tmp_path, "UPDATE alembic_version SET version_num = '9999'")})],
        "missing from this export, or were added": [pack(good | {"plugins/extra.py": b"x"}, fix=False), pack({k: v for k, v in good.items() if k != "settings.json"})],
        "does not belong": [pack(good | {name: b"x"}) for name in ("../evil", "plugins/../../evil", "/etc/evil", "plugins/a:b", ".env", "scoutos.db-wal", "logs/x")],
        "damaged": [pack({**good, "plugin-files/list.csv": b"x,y"}, fix=False), pack(good | {"scoutos.db": good["scoutos.db"][:5000] + b"\0" * 40000 + good["scoutos.db"][45000:]})],
        "cannot be read": [pack(good | {"scoutos.db": b"no database at all" * 100})],
        "no administrator": [pack(good | {"scoutos.db": database(bundle, tmp_path, "UPDATE users SET role = 'REVIEWER'")})],
        "changed by something else": [pack(good | {"scoutos.db": database(bundle, tmp_path, sql)}) for sql in (
            "CREATE TRIGGER t AFTER INSERT ON users BEGIN DELETE FROM users; END", "CREATE VIEW v AS SELECT 1", "CREATE VIRTUAL TABLE x USING fts5(y)")],
        "encryption key": [pack(good | {"encryption_key": b"nonsense"})],
        "settings in this export": [pack(good | {"settings.json": b'{"yt_search_daily_limit": "many"}'})],
    }  # fmt: skip
    with app(tmp_path) as client:
        for words, cases in lines.items():
            for number, data in enumerate(cases):
                answer = send(client, data)
                assert answer.status_code == 422, (words, number, answer.text)
                assert words in answer.json()["detail"] or "damaged" in answer.json()["detail"], (
                    words,
                    number,
                    answer.text,
                )
                assert not (client.data / ".import").exists(), (words, number)
        # Python for Windows turns the backslashes into slashes as it reads the ZIP, so the reason differs there.
        assert send(client, pack(good | {"plugins\\..\\..\\evil": b"x"})).status_code == 422
        assert not list(tmp_path.rglob("evil")) and client.get("/api/auth/state").json()["needs_setup"]


# Looking before importing ----------------------------------------------------------------


def look(client, data: bytes, status: int = 200) -> dict:
    answer = client.post("/api/transfer/inspect", files={"file": ("backup.zip", data, "application/zip")})
    assert answer.status_code == status, answer.text
    return answer.json()


def everything(client) -> dict[str, str]:
    """Every file of this ScoutOS, and every row of its database."""
    client.ctx.db.checkpoint()
    files = {str(p.relative_to(client.data)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in client.data.rglob("*") if p.is_file() and not p.name.startswith("scoutos.db")}  # fmt: skip
    with closing(sqlite3.connect(client.data / "scoutos.db")) as db:
        return files | {"rows": hashlib.sha256("\n".join(db.iterdump()).encode()).hexdigest()}


def test_looking_into_an_export_changes_nothing(tmp_path, bundle, monkeypatch):
    temporary = tmp_path / "tmp"
    temporary.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(temporary))
    with app(tmp_path / "here") as client:
        fill(client, "Here")
        before = everything(client)
        found = look(client, bundle)
        assert found["valid"] and found["compatible"] and found["encryption_key_included"]
        assert (found["warnings"], found["blockers"]) == ([], [])
        assert found["app_version"] == found["current_version"] and found["schema_revision"]
        assert found["backup_created_at"].startswith("20") and found["settings_env_included"]
        assert found["archive_size_bytes"] == len(bundle) < found["uncompressed_size_bytes"]
        assert found["file_count"] == len(entries(bundle))
        with closing(sqlite3.connect(tmp_path / "count.db")) as db:
            db.deserialize(entries(bundle)["scoutos.db"])
            tables = transfer.RECORDS.items()
            assert found["record_counts"] == {
                n: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for n, t in tables
            }
        assert found["record_counts"]["workspaces"] == 1 and found["record_counts"]["audit_logs"] > 0
        assert "stays on" in found["dry_run_note"]
        assert everything(client) == before and not client.restarts
        assert list(temporary.iterdir()) == []  # nothing is left behind either
        assert KEY not in json.dumps(found) and entries(bundle)["encryption_key"].decode() not in json.dumps(found)


def test_an_export_without_its_key_is_allowed_and_says_what_that_means(tmp_path, bundle):
    good = entries(bundle)
    keyless = pack({k: v for k, v in good.items() if k != "encryption_key"})
    with app(tmp_path) as client:
        own = (client.data / ".encryption_key").read_text()
        found = look(client, keyless)
        assert found["valid"] and not found["encryption_key_included"]
        assert len(found["warnings"]) == 1 and "no encryption key" in found["warnings"][0]
        waiting = send(client, keyless).json()
        assert waiting["secrets_readable"] is False
        assert (client.data / ".import" / "ready" / ".encryption_key").read_text() == own  # this computer keeps its own
        client.delete("/api/transfer/import")
    same = make_settings(tmp_path / "same", encryption_key="")
    same.data_dir.mkdir(parents=True)
    (same.data_dir / ".encryption_key").write_bytes(good["encryption_key"])
    with TestClient(create_app(same)) as client:  # the same key is here already, so everything can be read
        assert send(client, keyless).json()["secrets_readable"] is True


def test_a_dangerous_or_newer_export_is_explained_and_not_opened(tmp_path, bundle, monkeypatch):
    good = entries(bundle)
    newer = database(bundle, tmp_path, "UPDATE alembic_version SET version_num = '9999_later'")
    zeros = io.BytesIO()
    with zipfile.ZipFile(zeros, "w", zipfile.ZIP_DEFLATED) as z:
        big = b"\0" * (60 * 2**20)
        names = {**good, "plugin-files/zeros.bin": big}
        listed = json.loads(good["manifest.json"])
        listed["files"] = {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in names.items() if n != "manifest.json"}  # fmt: skip
        for name, content in {**names, "manifest.json": json.dumps(listed).encode()}.items():
            z.writestr(name, content)
    cases = {
        "does not belong": [pack(good | {name: b"x"}) for name in ("../evil", "plugins/../../evil", "/etc/evil", "C:/evil", "plugins/a:b")],
        "newer version of ScoutOS": [pack(good | {"scoutos.db": newer}), pack(good, format=99)],
        "unpack to far more": [zeros.getvalue()],
        "cannot be read": [pack(good | {"scoutos.db": b"no database at all" * 100})],
        "damaged": [pack({**good, "plugin-files/list.csv": b"x,y"}, fix=False)],
        "no administrator": [pack(good | {"scoutos.db": database(bundle, tmp_path, "UPDATE users SET role = 'REVIEWER'")})],
        "changed by something else": [pack(good | {"scoutos.db": database(bundle, tmp_path, "CREATE VIEW v AS SELECT 1")})],
    }  # fmt: skip
    with app(tmp_path / "here") as client:
        for words, files in cases.items():
            for number, data in enumerate(files):
                found = look(client, data)
                assert not found["valid"] and words in " ".join(found["blockers"]), (words, number, found)
                assert send(client, data).status_code == 422  # the import itself refuses them just the same
        for name in ("C:\\evil", "plugins\\..\\evil", "..\\evil"):
            # On Windows, Python writes these with a slash, so there the list of files is what does not match.
            data = pack(good | {name: b"x"})
            reason = " ".join(look(client, data)["blockers"])
            assert "does not belong" in reason or "were added to it" in reason, (name, reason)
            assert send(client, data).status_code == 422
        assert not (tmp_path / "evil").exists() and not (client.data / "evil").exists()
        assert "not a ScoutOS export" in look(client, b"no zip", 400)["detail"]
        assert "not a ScoutOS export" in look(client, pack_only({"a.txt": b"x"}), 400)["detail"]
        plain = client.post("/api/transfer/inspect", content=bundle)
        assert plain.status_code == 400 and "as a form" in plain.json()["detail"]
        assert client.post("/api/transfer/inspect", files={}, data={"file": "text"}).status_code == 400
        client.ctx.settings.import_max_mb = 0
        assert "larger than" in look(client, bundle + b"\0" * 2**21, 413)["detail"]
        assert "IMPORT_MAX_MB" in " ".join(look(client, bundle)["blockers"])


def pack_only(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def test_who_may_look_into_an_export(tmp_path, bundle):
    with app(tmp_path) as client:
        assert look(client, bundle)["valid"]  # nobody has an account yet, so this is the setup page
        fill(client)
        assert look(client, bundle)["valid"]
        user = {"username": "sam", "password": PASSWORD, "role": "REVIEWER"}
        assert client.post("/api/auth/users", json=user).status_code in (200, 201)
        client.post("/api/auth/logout")
        look(client, bundle, 401)
        client.post("/api/auth/login", json={"username": "sam", "password": PASSWORD})
        look(client, bundle, 403)


def test_the_search_index_is_made_again_instead_of_trusted(tmp_path, bundle):
    """Its triggers run on every change, so one with a familiar name but other contents must never be used."""
    name = "creators_fts_ai"
    bad = database(
        bundle,
        tmp_path,
        f"DROP TRIGGER {name}",
        f"CREATE TRIGGER {name} AFTER INSERT ON creators BEGIN DELETE FROM users; END",
        "INSERT INTO lead_notes_fts (rowid, body) VALUES (77, 'never written')",
    )
    with app(tmp_path) as client:
        assert send(client, pack(entries(bundle) | {"scoutos.db": bad})).status_code == 200
        with closing(sqlite3.connect(client.data / ".import/ready/scoutos.db")) as db:
            made = db.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
            assert made == search_index.triggers()[name]
            assert not db.execute("SELECT rowid FROM lead_notes_fts WHERE lead_notes_fts MATCH 'never'").fetchall()


def test_links_and_lies_about_size_are_refused(tmp_path, bundle):
    good = entries(bundle)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in good.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o120777 if name == "plugin-files/list.csv" else 0o100600) << 16
            z.writestr(info, content)
    bomb = json.loads(good["manifest.json"])
    bomb["files"]["plugin-files/list.csv"]["size"] = 3 * 2**30
    lie = pack(good | {"manifest.json": json.dumps(bomb).encode()}, fix=False)
    with app(tmp_path) as client:
        assert "does not belong" in send(client, out.getvalue()).json()["detail"]
        assert "does not belong" in " ".join(look(client, out.getvalue())["blockers"])
        answer = send(client, lie)
        assert answer.status_code == 422 and "larger than 2,048 MB" in answer.json()["detail"]
        assert "larger than 2,048 MB" in " ".join(look(client, lie)["blockers"])


def test_a_server_with_its_own_key_setting_explains_what_to_do(tmp_path, bundle):
    from cryptography.fernet import Fernet

    with app(tmp_path, encryption_key=Fernet.generate_key().decode()) as client:
        assert "Remove ENCRYPTION_KEY" in send(client, bundle).json()["detail"]
    with app(tmp_path / "same", encryption_key=entries(bundle)["encryption_key"].decode()) as client:
        assert send(client, bundle).status_code == 200


def test_one_upload_at_a_time(tmp_path, bundle, monkeypatch):
    with app(tmp_path) as client:
        token = send(client, bundle).json()["token"]
        with transfer.uploading():
            assert send(client, bundle).status_code == 409
        with transfer._busy:  # an export is being made
            assert send(client, bundle).status_code == 409
        # Neither of them took away the upload that was waiting.
        assert client.post("/api/transfer/import/apply", json={"token": token}).status_code == 202


def test_cancelling_and_a_restart_forget_an_upload(tmp_path, bundle):
    with app(tmp_path) as client:
        token = send(client, bundle).json()["token"]
        assert client.delete("/api/transfer/import").status_code == 204
        assert client.post("/api/transfer/import/apply", json={"token": token}).status_code == 409
        send(client, bundle)
    with app(tmp_path) as client:
        assert client.get("/api/transfer/status").json()["last_import"] is None
        assert client.get("/api/auth/state").json()["needs_setup"] and not (client.data / ".import").exists()


@pytest.mark.parametrize("fail_at", range(1, 15))
def test_a_failure_while_swapping_puts_everything_back(tmp_path, bundle, monkeypatch, fail_at):
    """Whatever rename fails, or wherever the power goes out, there is one complete set of data afterwards."""
    with app(tmp_path) as client:
        fill(client, "Before")
        token = send(client, bundle).json()["token"]
        client.post("/api/transfer/import/apply", json={"token": token})
        settings = client.ctx.settings
    move, done = transfer.Path.rename, [0]

    def rename(self, target):
        done[0] += 1
        if done[0] == fail_at:
            raise OSError(28, "No space left on device")
        return move(self, target)

    monkeypatch.setattr(transfer.Path, "rename", rename)
    result = transfer.finish(settings)
    monkeypatch.undo()
    with app(tmp_path) as client:
        client.post("/api/auth/login", json={"username": "owner", "password": PASSWORD})
        names = [w["name"] for w in client.get("/api/workspaces").json()["items"]]
        assert names == (["Main"] if result["ok"] else ["Before"])
        with client.ctx.db.session() as s:
            assert client.ctx.store.credentials(s, 1, "anthropic")["api_key"] == KEY
        assert (client.data / "plugin-files/list.csv").exists() and not (client.data / ".import").exists()


@pytest.mark.parametrize("stop_at", range(1, 15))
def test_losing_power_while_swapping_is_finished_at_the_next_start(tmp_path, bundle, monkeypatch, stop_at):
    with app(tmp_path) as client:
        fill(client, "Before")
        client.post("/api/transfer/import/apply", json={"token": send(client, bundle).json()["token"]})
        settings = client.ctx.settings

    class PowerCut(BaseException):
        pass

    move, done = transfer.Path.rename, [0]

    def rename(self, target):
        done[0] += 1
        if done[0] == stop_at:
            raise PowerCut
        return move(self, target)

    monkeypatch.setattr(transfer.Path, "rename", rename)
    with suppress(PowerCut):
        transfer.finish(settings)
    monkeypatch.undo()
    with app(tmp_path) as client:
        client.post("/api/auth/login", json={"username": "owner", "password": PASSWORD})
        assert [w["name"] for w in client.get("/api/workspaces").json()["items"]] == ["Main"]
        assert not (client.data / ".import").exists()


# The real thing ------------------------------------------------------------------------


def upload(url: str, data: bytes, path="/api/transfer/import"):
    import urllib.request

    with urllib.request.urlopen(urllib.request.Request(url + path, data, method="POST"), timeout=60) as answer:
        return json.load(answer)


def wait_for_restart(url: str, before: str):
    for _ in range(400):
        try:
            now = ask(f"{url}/api/transfer/status")
            if now["instance"] != before:
                return now["last_import"]
        except OSError:
            pass
        time.sleep(0.1)
    raise AssertionError("it never came back")


def test_import_into_the_desktop_app(tmp_path, bundle):
    """The same program keeps running at the same address, and still leaves a clean database when the window closes."""
    with running(tmp_path) as process:
        url = json.loads(process.stdout.readline())["url"]
        wait_for_health(url)
        done = ask(f"{url}/api/transfer/import/apply", {"token": upload(url, bundle)["token"]})
        assert done["restarting"] and wait_for_restart(url, done["instance"])["ok"]
        assert json.loads(process.stdout.readline()) == {"event": "listening", "url": url}  # the window loads again
        assert ask(f"{url}/api/auth/login", {"username": "owner", "password": PASSWORD})["username"] == "owner"
        assert process.poll() is None
        process.stdin.close()
        assert process.wait(30) == 0
    data = tmp_path / ("ScoutOS" if WINDOWS else "scoutos")
    assert not (data / "scoutos.db-wal").exists() and "LLM_PROVIDER='anthropic'" in (data / ".env").read_text("utf-8")


@pytest.mark.skipif(WINDOWS, reason="this is how the container runs")
def test_import_into_a_container(tmp_path, bundle):
    with closing(socket.socket()) as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = os.environ | {
        "DATA_DIR": str(tmp_path / "data"),
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "UPDATE_CHECK": "false",
    }
    env.pop("ENCRYPTION_KEY", None)
    folder = os.path.dirname(scoutos_sidecar.__file__)  # noqa: PTH120
    process = subprocess.Popen([sys.executable, "-m", "scoutos.cli", "serve"], env=env | {"PYTHONPATH": folder},
                               cwd=tmp_path, stderr=subprocess.DEVNULL)  # fmt: skip
    try:
        url = f"http://127.0.0.1:{port}"
        wait_for_health(url)
        done = ask(f"{url}/api/transfer/import/apply", {"token": upload(url, bundle)["token"]})
        assert wait_for_restart(url, done["instance"])["ok"] and process.poll() is None
        assert ask(f"{url}/api/auth/login", {"username": "owner", "password": PASSWORD})["username"] == "owner"
        process.send_signal(signal.SIGTERM)  # docker stop
        process.wait(30)
        assert not (tmp_path / "data/scoutos.db-wal").exists()
    finally:
        process.kill()
