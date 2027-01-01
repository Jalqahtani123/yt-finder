"""A forgotten password: the code in the data folder, and everything that must not work."""

from __future__ import annotations

import re
import sys
from datetime import timedelta

import pytest
from conftest import PASSWORD

from scoutos.core import recovery
from scoutos.core.clock import utcnow
from scoutos.db.models import AuditLog, SystemState, User

NEW = "a-brand-new-password"


@pytest.fixture
def lost(admin):
    """Signed out, with a second account, and a way to read the file."""
    admin.post("/api/auth/users", json={"username": "helper", "password": PASSWORD, "role": "REVIEWER"})
    admin.post("/api/auth/logout")
    admin.ctx = admin.app.state.ctx
    admin.file = admin.ctx.settings.data_dir / recovery.FILE
    admin.code = lambda: re.search(r"Reset code:\s+(\S+)", admin.file.read_text("utf-8"))[1]
    return admin


def ask(client, username=""):
    return client.post("/api/auth/reset/request", json={"username": username})


def use(client, code, password=NEW, username=""):
    return client.post("/api/auth/reset", json={"code": code, "password": password, "username": username})


def test_a_new_password_with_the_code_from_the_file(lost):
    answer = ask(lost, "owner")
    assert answer.status_code == 202 and answer.json()["file"] == "password-reset.txt"
    text, code = lost.file.read_text("utf-8"), lost.code()
    assert "owner" in text and "helper" in text and PASSWORD not in text and "scrypt" not in text
    assert code not in answer.text  # only the file has it
    if sys.platform != "win32":
        assert lost.file.stat().st_mode & 0o777 == 0o600
    with lost.ctx.db.session() as s:
        before = s.query(User).filter_by(username="owner").one().session_version
        assert code.replace("-", "") not in str(s.get(SystemState, recovery.KEY).value)

    assert use(lost, f"  {code.lower().replace('-', ' ')} ").status_code == 200  # however it was copied
    assert lost.get("/api/auth/state").json()["user"]["username"] == "owner"  # signed in again
    assert not lost.file.exists()
    assert use(lost, code).status_code == 400  # once only
    with lost.ctx.db.session() as s:
        assert s.query(User).filter_by(username="owner").one().session_version == before + 1
        assert {a.action for a in s.query(AuditLog)} >= {"auth.reset_requested", "auth.password_reset"}
    lost.post("/api/auth/logout")
    assert lost.post("/api/auth/login", json={"username": "owner", "password": PASSWORD}).status_code == 401
    assert lost.post("/api/auth/login", json={"username": "owner", "password": NEW}).status_code == 200


def test_nobody_learns_which_accounts_exist_and_a_waiting_code_is_kept(lost):
    first = ask(lost, "nobody")
    code = lost.code()
    assert "Account:     owner" in lost.file.read_text("utf-8")  # an unknown name leads to the administrator
    assert ask(lost, "helper").json() == first.json()
    assert lost.code() == code  # someone on the network cannot make it stop working
    lost.file.unlink()
    ask(lost)
    assert lost.code() != code and use(lost, code).status_code == 400


def test_another_account_can_be_named(lost):
    ask(lost)
    assert use(lost, lost.code(), username="ghost").status_code == 400  # the code still works after this
    assert use(lost, lost.code(), username="HELPER").json()["username"] == "helper"


def test_wrong_late_and_weak(lost):
    ask(lost)
    code = lost.code()
    assert use(lost, code, password="short").status_code == 422
    with lost.ctx.db.session() as s:
        row = s.get(SystemState, recovery.KEY)
        row.value = {**row.value, "expires_at": (utcnow() - timedelta(seconds=1)).isoformat()}
    assert "expired" in use(lost, code).json()["detail"]
    recovery.expire(lost.ctx)
    assert not lost.file.exists()
    for _ in range(4):
        assert use(lost, "AAAAA-AAAAA-AAAAA-AAAAA").status_code == 400
    ask(lost)
    assert use(lost, lost.code()).status_code == 429  # guessing is slowed down


def test_blocked_accounts_and_empty_servers_have_nothing_to_recover(client, settings):
    assert ask(client).status_code == 409 and not (settings.data_dir / recovery.FILE).exists()
    client.post("/api/auth/setup", json={"username": "owner", "password": PASSWORD})
    client.post("/api/auth/users", json={"username": "helper", "password": PASSWORD, "role": "REVIEWER"})
    helper = next(u["id"] for u in client.get("/api/auth/users").json() if u["username"] == "helper")
    client.patch(f"/api/auth/users/{helper}", json={"is_active": False})
    ask(client, "helper")
    text = (settings.data_dir / recovery.FILE).read_text("utf-8")
    assert "owner" in text and "helper" not in text
    code = re.search(r"Reset code:\s+(\S+)", text)[1]
    assert use(client, code, username="helper").status_code == 400
