"""The plugin system: manifests, installing, permissions, the locked-down process and runs."""

from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx
import pytest
from conftest import FakeLLM
from sqlalchemy import select

from scoutos.db.models import Creator, Entity, InstalledPlugin, PluginRun, PluginSetting, Workspace
from scoutos.plugins import broker as broker_module
from scoutos.plugins import runner
from scoutos.plugins.broker import Broker, Refused, Web
from scoutos.plugins.installer import Installer
from scoutos.plugins.manifest import ManifestError, check_values, load, parse
from scoutos.plugins.runner import PluginFailure

MANIFEST = {
    "id": "test-finder", "name": "Test Finder", "version": "1.0.0", "description": "Finds things.",
    "category": "source", "permissions": ["network", "secrets"], "network_hosts": ["api.shop.example"],
    "capabilities": ["search", "enrich"],
    "config_schema": {"type": "object", "required": ["key"], "properties": {
        "key": {"type": "string", "title": "API key", "secret": True}, "limit": {"type": "integer", "default": 3}}},
    "input_schema": {"type": "object", "properties": {"query": {"type": "string", "title": "Query"}}},
    "entity_schema": {"entity_type": "business", "fields": [{"key": "kind", "label": "Kind", "filter": True}]},
}  # fmt: skip
CODE = """
from scoutos_sdk import Entity, Plugin
class Finder(Plugin):
    def test(self):
        self.http.get("https://api.shop.example/ping", headers={"X-Key": self.config["key"]}).raise_for_status()
        return "Hello"
    def search(self, query):
        self.progress("Looking")
        for i, row in enumerate(self.http.get("https://api.shop.example/items", params=query).json()):
            yield Entity("business", i, row["name"], url=row.get("url", ""), attributes={"kind": "shop"})
    def enrich(self, entity):
        return {"contacts": {"email": "found@shop.example"}, "attributes": {"kind": "cafe"}}
"""


def write(folder: Path, code: str = CODE, **manifest) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "scoutos-plugin.json").write_text(json.dumps({**MANIFEST, **manifest}))
    (folder / "plugin.py").write_text(code)
    return folder


def fake_shop(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/ping":
        return httpx.Response(200 if request.headers.get("x-key") == "s3cret-value" else 401)
    if request.url.path == "/items":
        return httpx.Response(200, json=[{"name": "Alpha", "url": "https://alpha.example"}, {"name": "Beta"}])
    if request.url.path == "/away":
        return httpx.Response(302, headers={"location": "https://elsewhere.example/x"})
    if request.url.path == "/inside":
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})
    return httpx.Response(404)


@pytest.fixture
def web(monkeypatch):
    real = broker_module.resolve
    monkeypatch.setattr(broker_module, "resolve", lambda h: ["93.184.216.34"] if h.endswith(".example") else real(h))
    return Web(httpx.Client(transport=httpx.MockTransport(fake_shop)), pace=0)


def execute(folder, op="search", data=None, config=None, web=None, simulate=True, **kw):
    manifest = load(folder)
    config = {"key": "s3cret-value", "limit": 3} if config is None else config
    found: list = []
    broker = Broker(web, manifest, config, simulate) if web else None
    result = runner.run(folder, manifest, op, data or {}, config, broker, simulate=simulate, timeout=kw.pop("timeout", 20),
                        on_entity=found.append, **kw)  # fmt: skip
    return result, found


# Manifests -------------------------------------------------------------------------


def test_every_built_in_plugin_is_valid_and_complete():
    from scoutos.plugins.service import BUILTIN

    found = {f.name: load(f) for f in BUILTIN.iterdir() if (f / "scoutos-plugin.json").is_file()}
    assert {"youtube-scout", "map-places-scout", "web-domain-scout", "csv-import-enricher"} <= set(found)
    assert all(m.id == name and m.license == "MIT" for name, m in found.items())


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"id": "Bad Id"}, "id"),
        ({"permissions": ["network"]}, "secrets"),
        ({"permissions": ["network", "secrets", "root"]}, "permissions"),
        ({"capabilities": ["search", "geo_plot"]}, "geo_plot"),
        ({"config_schema": {"type": "object", "properties": {"a": {"type": "object"}}}}, "a needs a type"),
        ({"config_schema": {"type": "object", "properties": {"a": {"$ref": "http://x"}}}}, "$ref"),
        ({"network_hosts": ["http://x"]}, "host name"),
        ({"entity_schema": None}, "entity_schema"),
        ({"sdk": 99}, "Update ScoutOS"),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_manifest_problems_are_named(change, says):
    with pytest.raises(ManifestError, match=says.replace("$", r"\$")):
        parse(json.dumps({**MANIFEST, **change}))


def test_values_get_defaults_and_readable_errors():
    schema = parse(json.dumps(MANIFEST)).config_schema
    assert check_values(schema, {"key": "k", "unknown": 1, "limit": None}) == {"key": "k", "limit": 3}
    with pytest.raises(ManifestError, match="Fill in API key"):
        check_values(schema, {})


# The locked-down process -----------------------------------------------------------


def test_search_streams_results_through_the_broker(tmp_path, web):
    result, found = execute(write(tmp_path / "p"), web=web)
    assert result == {"count": 2} and [e["title"] for e in found] == ["Alpha", "Beta"]


@pytest.mark.parametrize(
    "body",
    [
        "open('/etc/passwd').read()",
        "open('stolen.txt', 'w')",
        "__import__('os').listdir('/home')",
        "__import__('socket').create_connection(('127.0.0.1', 8088), 1)",
        "__import__('subprocess').run(['id'])",
        "__import__('os').system('id')",
        "__import__('ctypes').CDLL(None).getpid()",
        "__import__('urllib.request').request.urlopen('http://127.0.0.1:8088')",
    ],
)
def test_plugin_cannot_reach_files_network_or_programs(tmp_path, body):
    code = f"from scoutos_sdk import Plugin\nclass P(Plugin):\n    def test(self):\n        {body}\n        return 'ESCAPED'\n"
    with pytest.raises(PluginFailure) as caught:
        execute(write(tmp_path / "p", code), "test")
    assert "ESCAPED" not in str(caught.value)


def test_plugin_gets_no_server_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("ENCRYPTION_KEY", "do-not-leak")
    code = "import os\nfrom scoutos_sdk import Plugin\nclass P(Plugin):\n    def test(self): return ','.join(sorted(os.environ))"
    result, _ = execute(write(tmp_path / "p", code), "test")
    needed_by_windows = {"SYSTEMROOT"} if sys.platform == "win32" else set()
    assert set(result.split(",")) <= {"LANG", "LC_CTYPE", "PATH"} | needed_by_windows


def test_the_kernel_enforces_the_lock_without_the_audit_hook(tmp_path):
    """Code that dodges Python's own checks still cannot read the key, start a program or connect anywhere."""
    level = runner.isolation()
    if not level:
        pytest.skip("This kernel has no Landlock")
    key = tmp_path / ".encryption_key"
    key.write_text("secret")
    listener = socket.create_server(("127.0.0.1", 0))
    attempts = {
        "read": f"open({str(key)!r}).read()",
        "write": f"open({str(tmp_path / 'new')!r}, 'w')",
        "run": "os.posix_spawn('/bin/true', ['true'], {})",
        "connect": f"socket.create_connection(('127.0.0.1', {listener.getsockname()[1]}), 2)",
    }
    code = f"""
import os, socket, sys
sys.path.insert(0, {str(runner.RUNTIME)!r})
import sandbox
sandbox.landlock([os.path.dirname(os.__file__), '/lib', '/usr/lib'])
for name, attempt in {attempts!r}.items():
    try:
        eval(attempt)
        print(name, 'ESCAPED')
    except PermissionError:
        print(name, 'refused')
"""
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout
    listener.close()
    expected = [f"{n} refused" for n in attempts if n != "connect" or level >= 4]
    assert [line for line in out.splitlines() if line in expected or "ESCAPED" in line] == expected


def test_print_crash_and_timeout_are_handled(tmp_path):
    head = "from scoutos_sdk import Plugin, PluginError\nimport time\nclass P(Plugin):\n    def test(self):\n        "
    assert execute(write(tmp_path / "a", head + "print('noise'); return 'ok'"), "test")[0] == "ok"
    with pytest.raises(PluginFailure, match="Check your key"):
        execute(write(tmp_path / "b", head + "raise PluginError('Check your key')"), "test")
    with pytest.raises(PluginFailure, match="KeyError"):
        execute(write(tmp_path / "c", head + "return {}['x']"), "test")
    started = time.monotonic()
    with pytest.raises(PluginFailure, match="did not finish"):
        execute(write(tmp_path / "d", head + "time.sleep(60)"), "test", timeout=1)
    assert time.monotonic() - started < 6


def test_secrets_never_appear_in_messages(tmp_path):
    code = "from scoutos_sdk import Plugin\nclass P(Plugin):\n    def test(self): raise ValueError('key was ' + self.config['key'])"
    with pytest.raises(PluginFailure) as caught:
        execute(write(tmp_path / "p", code), "test")
    assert "s3cret-value" not in str(caught.value) and "••••" in str(caught.value)


# The broker ------------------------------------------------------------------------


def ask(web, url, simulate=False, method="GET", config=None, **manifest):
    m = parse(json.dumps({**MANIFEST, **manifest}))
    return Broker(web, m, config or {}, simulate).answer(
        "http", {"method": method, "url": url, "params": {}, "headers": {}}
    )


def test_broker_enforces_permissions(web):
    assert ask(web, "https://api.shop.example/items")["status"] == 200
    for url, says in (
        ("https://other.example/", "did not declare"),
        ("https://api.shop.example/away", "did not declare"),  # a redirect is checked like the first address
        ("file:///etc/passwd", "http"),
        ("https://user:pass@api.shop.example/", "plain http"),
    ):
        with pytest.raises(Refused, match=says):
            ask(web, url)
    with pytest.raises(Refused, match="private network"):
        ask(web, "https://api.shop.example/inside", network_hosts=["*"])
    for address in (
        "http://localhost/",
        "http://169.254.169.254/latest",
        "http://[::1]/",
        "http://[::ffff:10.0.0.1]/",
        "http://10.1.2.3/",
    ):
        with pytest.raises(Refused, match="private network"):
            ask(web, address, network_hosts=["*"])
    with pytest.raises(Refused, match="network permission"):
        ask(web, "https://api.shop.example/", permissions=["secrets"])


def test_dry_run_blocks_every_change(web):
    with pytest.raises(Refused, match="Dry run"):
        ask(web, "https://api.shop.example/items", simulate=True, method="POST")
    assert ask(web, "https://api.shop.example/items", simulate=False, method="POST")["status"] == 200


def test_an_address_the_admin_typed_may_be_local(web):
    schema = {"type": "object", "properties": {"server": {"type": "string", "format": "uri"}}}
    answer = ask(web, "http://10.0.0.5/items", config={"server": "http://10.0.0.5"}, config_schema=schema)
    assert answer["status"] == 200


def test_one_site_is_asked_at_a_steady_pace(monkeypatch):
    monkeypatch.setattr(broker_module, "resolve", lambda h: ["93.184.216.34"])
    web = Web(httpx.Client(transport=httpx.MockTransport(fake_shop)), pace=0.15)
    began = time.monotonic()
    for _ in range(3):
        ask(web, "https://api.shop.example/items")
    assert time.monotonic() - began >= 0.3


# Installing ------------------------------------------------------------------------


def zipped(files: dict[str, str], link: str = "") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
        if link:
            info = zipfile.ZipInfo(link)
            info.external_attr = 0o120777 << 16
            z.writestr(info, "/etc/passwd")
    return buffer.getvalue()


def test_zip_attacks_are_refused(tmp_path, web):
    installer = Installer(tmp_path, web)
    good = {"repo-main/scoutos-plugin.json": json.dumps(MANIFEST), "repo-main/plugin.py": CODE}
    assert installer.from_zip(zipped(good)).manifest.id == "test-finder"  # one folder deep, as GitHub makes them
    for bad, says in (
        (zipped({**good, "../../evil.py": "x"}), "outside"),
        (zipped(good, link="repo-main/link"), "link"),
        (b"not a zip", "not a ZIP"),
        (zipped({"readme.md": "x"}), "No scoutos-plugin.json"),
        (zipped({**good, **{f"repo-main/{i}.txt": "x" for i in range(500)}}), "more than"),
    ):
        with pytest.raises(ManifestError, match=says):
            installer.from_zip(bad)
    assert not (tmp_path.parent / "evil.py").exists()
    with pytest.raises(ManifestError, match="checksum"):
        installer.from_zip(zipped(good), sha256="0" * 64)


def test_git_addresses_must_be_public_https(tmp_path, web):
    installer = Installer(tmp_path, web)
    for url in (
        "http://git.example/x",
        "file:///etc",
        "ext::sh -c id",
        "https://localhost/x",
        "https://u:p@git.example/x",
    ):
        with pytest.raises(ManifestError):
            installer.from_git(url)
    with pytest.raises(ManifestError, match="branch or tag"):
        installer.from_git("https://git.example/x", "--upload-pack=touch")


def test_git_clone_stages_the_plugin(tmp_path, web, monkeypatch):
    repo = write(tmp_path / "repo")
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.example", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t.example"}  # fmt: skip
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=repo, check=True, env=env)
    real = subprocess.run

    def local(command, **kw):  # same command, but reading the local repository instead of the network
        command = [str(repo) if c == "https://git.example/x" else c for c in command]
        return real([c.replace("protocol.allow=never", "protocol.allow=always") for c in command], **kw)

    monkeypatch.setattr(subprocess, "run", local)
    staged = Installer(tmp_path / "data", web).from_git("https://git.example/x")
    assert staged.manifest.id == "test-finder" and not (staged.folder / ".git").exists()


# Through the app -------------------------------------------------------------------


@pytest.fixture
def app(admin, web):
    service = admin.app.state.ctx.services["plugins"]
    service.web = service.installer.web = web
    return admin


def add(app, folder: Path):
    staged = app.post("/api/plugins/inspect", json={"kind": "folder", "location": str(folder)})
    assert staged.status_code == 200, staged.text
    assert app.post("/api/plugins/install", json={"token": staged.json()["token"]}).status_code == 201
    return staged.json()


def item(app, plugin_id="test-finder"):
    return next(p for p in app.get("/api/plugins").json()["items"] if p["id"] == plugin_id)


def finish(app, response):
    assert response.status_code == 202, response.text
    for _ in range(200):
        run = next(r for r in app.get("/api/plugins/runs").json() if r["id"] == response.json()["id"])
        if run["status"] not in ("queued", "running"):
            return run
        time.sleep(0.05)
    raise AssertionError(f"still {run}")


def test_install_configure_test_run_and_remove(app, tmp_path):
    seen = add(app, write(tmp_path / "src"))
    assert seen["manifest"]["permissions"] == ["network", "secrets"] and seen["replaces"] is None
    assert item(app)["health"] == "needs_setup"
    assert "Set up Test Finder" in app.post("/api/plugins/test-finder/run", json={}).json()["detail"]
    assert app.put("/api/plugins/test-finder/config", json={"values": {"key": "s3cret-value"}}).status_code == 204
    plugin = item(app)
    assert plugin["values"] == {"limit": 3, "key": "••••••••alue"} and plugin["health"] == "ready"
    ctx = app.app.state.ctx
    with ctx.db.session() as s:
        row = s.scalars(select(PluginSetting).filter_by(plugin_id="test-finder")).one()
        assert "s3cret" not in json.dumps(row.config) and "s3cret" not in row.secrets_enc
    assert app.post("/api/plugins/test-finder/test").json()["message"] == "Hello"
    # Saving again without the key keeps it.
    assert app.put("/api/plugins/test-finder/config", json={"values": {"limit": 5, "key": ""}}).status_code == 204
    assert app.post("/api/plugins/test-finder/test").json()["ok"]

    run = finish(app, app.post("/api/plugins/test-finder/run", json={"values": {"query": "alpha"}}))
    assert (run["status"], run["found"], run["queued"]) == ("done", 2, 2)
    types = {t["type"]: t for t in app.get("/api/entities/types").json()}
    assert "kind" in {f["key"] for f in types["business"]["fields"]}
    entity = app.get("/api/entities?type=business").json()["items"][0]
    assert entity["title"] == "Alpha" and entity["run_id"] == run["id"]
    done = app.post("/api/plugins/test-finder/actions/enrich", json={"ref": entity["ref"]}).json()
    assert done["changed"]
    entity = app.get(f"/api/entities/{entity['id']}").json()
    assert entity["contacts"]["email"] == "found@shop.example" and entity["attributes"]["kind"] == "cafe"

    assert app.patch("/api/plugins/test-finder", json={"enabled": False}).status_code == 204
    assert app.post("/api/plugins/test-finder/run", json={}).status_code == 409
    assert app.delete("/api/plugins/test-finder").status_code == 204
    assert not (ctx.settings.data_dir / "plugins" / "test-finder").exists()
    assert app.get("/api/entities?type=business").json()["total"] == 2  # results stay


def test_update_must_agree_to_new_permissions(app, tmp_path):
    add(app, write(tmp_path / "v1"))
    newer = write(tmp_path / "v2", version="2.0.0", permissions=["network", "secrets", "browser"])
    seen = app.post("/api/plugins/inspect", json={"kind": "folder", "location": str(newer)}).json()
    assert seen["replaces"] == "1.0.0" and seen["new_permissions"] == ["browser"]
    # Changing the files behind ScoutOS's back does not add a permission.
    ctx = app.app.state.ctx
    write(ctx.settings.data_dir / "plugins" / "test-finder", permissions=["network", "secrets", "browser"])
    ctx.services["plugins"].reload()
    assert item(app)["health"] == "broken" and "browser" in item(app)["message"]


def test_built_in_ids_are_reserved_and_roles_apply(app, tmp_path):
    taken = write(tmp_path / "x", id="youtube-scout")
    assert app.post("/api/plugins/inspect", json={"kind": "folder", "location": str(taken)}).status_code == 409
    assert app.delete("/api/plugins/youtube-scout").status_code == 409
    user = {"username": "rev", "password": "another-long-one", "role": "REVIEWER"}
    assert app.post("/api/auth/users", json=user).status_code == 201
    app.post("/api/auth/logout")
    app.post("/api/auth/login", json={k: user[k] for k in ("username", "password")})
    body = {"kind": "folder", "location": str(taken)}
    assert app.post("/api/plugins/inspect", json=body).status_code == 403
    assert app.post("/api/plugins/upload", content=b"x").status_code == 403
    assert app.get("/api/plugins").status_code == 200


def test_bad_results_are_dropped_and_the_reason_is_shown(app, tmp_path):
    code = CODE.replace('yield Entity("business", i, row["name"]', 'yield Entity("planet", i, row["name"]')
    add(app, write(tmp_path / "p", code))
    app.put("/api/plugins/test-finder/config", json={"values": {"key": "k-k-k-k"}})
    run = finish(app, app.post("/api/plugins/test-finder/run", json={}))
    assert run["status"] == "failed" and "entity_type" in run["message"]
    assert item(app)["health"] == "error"


def test_creators_from_a_plugin_join_the_creator_queue(app, tmp_path):
    code = CODE.replace('yield Entity("business", i, row["name"], url=row.get("url", ""), attributes={"kind": "shop"})',
                        'yield Entity("creator", i, row["name"], url="https://pod.example/a", contacts={"email": f"a{i}@pod.example"},'
                        ' attributes={"platform": "podcast", "followers": 9000})')  # fmt: skip
    add(app, write(tmp_path / "p", code, entity_schema={"entity_type": "creator"}))
    app.put("/api/plugins/test-finder/config", json={"values": {"key": "k-k-k-k"}})
    run = finish(app, app.post("/api/plugins/test-finder/run", json={}))
    assert run["status"] == "done", run
    with app.app.state.ctx.db.session() as s:
        creators = s.scalars(select(Creator)).all()
        assert {(c.platform, c.subscribers) for c in creators} == {("podcast", 9000)} and creators[0].committee
        assert not s.scalars(select(Entity)).all()


def test_scorer_plugin_decides_the_score(app, tmp_path):
    add(app, write(tmp_path / "p"))
    app.put("/api/plugins/test-finder/config", json={"values": {"key": "k-k-k-k"}})
    scorer = ("from scoutos_sdk import Plugin\nclass S(Plugin):\n    def score(self, entities, goal):\n"
              "        return [{'score': 77, 'reason': goal} for e in entities]\n")  # fmt: skip
    add(app, write(tmp_path / "s", scorer, id="my-scorer", name="My Scorer", category="scorer", capabilities=["score"],
                   permissions=[], config_schema={}, input_schema={}, entity_schema=None))  # fmt: skip
    finish(app, app.post("/api/plugins/test-finder/run", json={"values": {"query": "tea"}}))
    items = app.get("/api/entities?type=business").json()["items"]
    assert {(i["ai_score"], i["scored_by"], i["ai_reason"]) for i in items} == {(77, "My Scorer", "tea")}


def test_youtube_scout_wraps_the_original_scouting(app):
    from helpers import FakeSource, FakeTranscripts, channel

    ctx = app.app.state.ctx
    source = FakeSource([channel(1), channel(2)])
    ctx.source_factory = lambda *_: source
    ctx.transcript_factory = lambda *_: FakeTranscripts()
    run = finish(app, app.post("/api/plugins/youtube-scout/run", json={"values": {"query": "lighthouse game"}}))
    assert (run["status"], run["queued"]) == ("done", 2) and source.searches == ["lighthouse game"]
    assert app.get("/api/creators").json()["total"] == 2
    assert app.patch("/api/plugins/youtube-scout", json={"enabled": False}).status_code == 204
    assert "Turn it on in Plugins" in app.post("/api/engine/run-once").json()["detail"]
    # Twitch, Kick and TikTok share their switch with Settings, Features.
    app.patch("/api/plugins/twitch-scout", json={"enabled": True})
    with ctx.db.session() as s:
        assert s.scalars(select(Workspace)).one().settings["connectors"] == {"twitch": True}
    assert item(app, "twitch-scout")["health"] == "needs_setup"


def test_runs_cut_off_by_a_restart_are_closed(ctx, workspace):
    from scoutos.plugins.service import PluginService

    with ctx.db.session() as s:
        s.add(PluginRun(workspace_id=workspace.id, plugin_id="x", status="running"))
        s.add(InstalledPlugin(id="gone", version="1.0.0"))
    service = PluginService(ctx, Web(httpx.Client()))
    service.recover()
    with ctx.db.session() as s:
        assert s.scalars(select(PluginRun)).one().status == "stopped"
    assert "gone" in service.broken  # a missing folder is reported, not a crash
    service.shutdown()


# Starter plugins -------------------------------------------------------------------

OSM = {"elements": [
    {"type": "node", "id": 7, "lat": 38.71, "lon": -9.14, "tags": {"name": "Fern Cafe", "amenity": "cafe",
     "addr:street": "Rua A", "addr:housenumber": "5", "website": "https://fern.example", "contact:email": "hi@fern.example",
     "phone": "+351 210 000 000;+351 1", "cuisine": "coffee_shop;cake", "contact:instagram": "ferncafe"}},
    {"type": "way", "id": 8, "center": {"lat": 38.72, "lon": -9.15}, "tags": {"name": "Dock", "amenity": "cafe", "addr:city": "Almada"}},
    {"type": "node", "id": 9, "lat": 1, "lon": 1, "tags": {"amenity": "cafe"}},
]}  # fmt: skip


@pytest.fixture
def internet(app, web):
    calls: list[httpx.Request] = []
    pages = {
        "https://fern.example/robots.txt": "User-agent: *\nDisallow: /private",
        "https://fern.example/": "<html lang='pt'><title>Fern | Coffee</title><meta name=description content='Coffee &amp; cake'>"
        "<script>var x='no@script.example'</script><a href='/contact'>Contact</a><a href='/private/about'>x</a></html>",
        "https://fern.example/contact": "<a href='mailto:hello@fern.example'>Write</a><a href='tel:+351210000000'>Call</a>",
        "https://closed.example/robots.txt": "User-agent: *\nDisallow: /",
        "https://list.example/robots.txt": "",
        "https://list.example/best": "<a href='https://fern.example/x?utm=1'>1</a><a href='https://facebook.com/x'>2</a>",
    }

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        host = request.url.host
        if host == "nominatim.openstreetmap.org":
            place = {"lat": "38.7", "lon": "-9.1", "address": {"city": "Lisbon", "country_code": "pt"}}
            return httpx.Response(200, json=place if "reverse" in request.url.path else [place])
        if host == "overpass.private.coffee":
            return httpx.Response(200, json=OSM)
        page = pages.get(str(request.url).split("?")[0])
        return httpx.Response(200, text=page, headers={"content-type": "text/html" if "<" in page else "text/plain"}) if page is not None else httpx.Response(404)  # fmt: skip

    web.client = httpx.Client(transport=httpx.MockTransport(answer))
    real = broker_module.resolve
    broker_module.resolve = lambda h: ["93.184.216.34"]
    yield app, calls
    broker_module.resolve = real


def test_map_places_scout(internet):
    app, calls = internet
    body = {"values": {"category": "cafe", "location": "Lisbon", "radius_m": 9000}, "trigger": "map"}
    run = finish(app, app.post("/api/plugins/map-places-scout/run", json=body))
    assert (run["status"], run["queued"]) == ("done", 2), run
    found = {e["title"]: e for e in app.get("/api/entities?type=place").json()["items"]}
    fern = found["Fern Cafe"]
    assert (fern["city"], fern["country"], fern["lat"]) == ("Lisbon", "PT", 38.71)
    assert fern["contacts"] == {"email": "hi@fern.example", "phone": "+351 210 000 000", "discord": "", "socials": {"instagram": "ferncafe"}}  # fmt: skip
    assert fern["attributes"]["cuisine"] == ["coffee shop", "cake"] and fern["attributes"]["address"] == "Rua A 5"
    assert found["Dock"]["city"] == "Almada"
    assert all(c.method == "GET" for c in calls)  # so it also works in a dry run
    finish(app, app.post("/api/plugins/map-places-scout/run", json=body))
    assert sum(c.url.host.startswith("nominatim") for c in calls) == 1  # the town is looked up once
    area = {"category": "cafe", "lat": 38.7, "lng": -9.1, "radius_m": 6000}
    run = finish(app, app.post("/api/plugins/map-places-scout/run", json={"values": area}))
    assert run["area"] == {"lat": 38.7, "lng": -9.1, "radius_m": 6000} and run["duplicates"] == 2


def test_map_query_cannot_be_broken_out_of():
    import importlib.util
    import sys

    from scoutos.plugins.service import BUILTIN

    sys.path.insert(0, str(runner.RUNTIME))
    try:
        spec = importlib.util.spec_from_file_location("osm", BUILTIN / "map-places-scout" / "plugin.py")
        osm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(osm)
    finally:
        sys.path.pop(0)
    text = osm.build_query("books", 'a"];node(1);out;["x', 1, 2, 300, 5)
    assert text.count('"') == 8 and "node(1)" not in text
    assert all(osm.build_query(c, "", 0, 0, 100, 1) for c in load(BUILTIN / "map-places-scout").input_schema["properties"]["category"]["enum"])  # fmt: skip


def test_web_domain_scout_reads_contacts_and_respects_robots(internet):
    app, calls = internet
    run = finish(app, app.post("/api/plugins/web-domain-scout/run", json={"values": {"domains": ["fern.example", "https://closed.example"]}}))  # fmt: skip
    assert (run["status"], run["queued"]) == ("done", 1), run
    site = app.get("/api/entities?type=domain").json()["items"][0]
    assert (site["title"], site["external_id"]) == ("Fern", "fern.example")
    assert (site["contacts"]["email"], site["contacts"]["phone"]) == ("hello@fern.example", "+351210000000")
    assert site["attributes"]["language"] == "pt" and site["attributes"]["description"] == "Coffee & cake"
    asked = {str(c.url) for c in calls}
    assert "https://fern.example/private/about" not in asked and "https://closed.example/" not in asked
    run = finish(app, app.post("/api/plugins/web-domain-scout/run", json={"values": {"directory_url": "https://list.example/best"}}))  # fmt: skip
    assert run["duplicates"] == 1  # the same shop, found again through a directory


def test_csv_import_enriches_scores_and_exports(internet):
    app, _ = internet
    text = "\ufeffName;Website;City;Country;Lat;Lng;Team size\nFern;fern.example;Lisbon;PT;38,7;-9,1;4\n=cmd();;Porto;PT;;;\n;;;;;;\n"
    run = finish(app, app.post("/api/plugins/csv-import-enricher/run", json={"values": {"csv": text, "entity_type": "business"}}))  # fmt: skip
    assert (run["status"], run["queued"]) == ("done", 2), run
    fern = app.get("/api/entities?type=business&search=fern").json()["items"][0]
    assert fern["attributes"] == {"team_size": "4"} and (fern["lat"], fern["lng"]) == (38.7, -9.1)
    assert fern["contacts"]["phone"] == "" or fern["contacts"]["email"] == ""  # only the home page is read
    out = app.get("/api/plugins/csv-import-enricher/export?type=business&status=pending")
    assert out.headers["content-disposition"] == 'attachment; filename="scoutos-export.csv"'
    assert "'=cmd()" in out.text and "team_size" in out.text


def test_ai_is_used_for_plugin_results(app, tmp_path):
    verdict = {"items": [{"id": 1, "score": 91, "reason": "Good"}, {"id": 2, "score": 12, "reason": "No"}]}
    app.app.state.ctx.llm_factory = lambda *_: FakeLLM(lambda _: json.dumps(verdict))
    add(app, write(tmp_path / "p"))
    app.put("/api/plugins/test-finder/config", json={"values": {"key": "k-k-k-k"}})
    run = finish(app, app.post("/api/plugins/test-finder/run", json={}))
    assert (run["queued"], run["filtered"]) == (1, 1)


def test_the_example_plugin_works(app, web, monkeypatch):
    repo = {"id": 5, "name": "tiny-stats", "description": "Self-hosted stats", "homepage": "", "topics": ["analytics"],
            "html_url": "https://github.com/x/tiny-stats", "stargazers_count": 900, "language": "Go"}  # fmt: skip
    web.client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"items": [repo]})))
    monkeypatch.setattr(broker_module, "resolve", lambda h: ["93.184.216.34"])
    add(app, Path(__file__).parents[2] / "examples" / "plugins" / "repo-finder")
    run = finish(app, app.post("/api/plugins/repo-finder/run", json={"values": {"query": "stats"}}))
    assert run["queued"] == 1, run
    assert app.get("/api/entities?type=product&attribute=language&value=go").json()["total"] == 1


def test_the_guide_describes_every_manifest_field():
    from scoutos.plugins.manifest import Manifest

    guide = (Path(__file__).parents[2] / "docs" / "PLUGIN_SDK.md").read_text("utf-8")
    assert [f for f in Manifest.model_fields if f"`{f}`" not in guide] == []


def test_a_zip_can_be_uploaded(app):
    data = zipped({"p/scoutos-plugin.json": json.dumps(MANIFEST), "p/plugin.py": CODE})
    seen = app.post("/api/plugins/upload", content=data)
    assert seen.status_code == 200 and seen.json()["manifest"]["id"] == "test-finder"
    assert app.post("/api/plugins/upload", content=b"nope").status_code == 422


def test_a_registry_lists_plugins_and_checks_downloads(app, web):
    data = zipped({"scoutos-plugin.json": json.dumps(MANIFEST), "plugin.py": CODE})
    listing = {"plugins": [{"id": "test-finder", "name": "Test Finder", "zip": "https://host.example/p.zip"}]}
    answers = {"/list.json": httpx.Response(200, json=listing), "/p.zip": httpx.Response(200, content=data)}
    web.client = httpx.Client(transport=httpx.MockTransport(lambda r: answers[r.url.path]))
    assert (
        app.get("/api/plugins/registry?url=https://host.example/list.json").json()["plugins"][0]["id"] == "test-finder"
    )
    assert app.get("/api/plugins/registry?url=http://127.0.0.1/list.json").status_code == 422
    body = {"kind": "zip", "location": "https://host.example/p.zip", "sha256": "0" * 64}
    assert "checksum" in app.post("/api/plugins/inspect", json=body).json()["detail"]
