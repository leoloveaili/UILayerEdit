import os
import secrets

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import pytest

from backend.admin import runtime_flow
from backend.app import create_app
from backend.tests.session import sign_in
from backend.pg_workflow import PgWorkflow
from backend.tests.test_pg_worker import db_url
from backend.providers import ArkProvider
from backend.tests.test_w01 import Fixture, create
from backend.worker import work_once


@pytest.fixture
def console(tmp_path, db_url, monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("GAMEUI_ADMIN_TOKEN", token)
    monkeypatch.setenv("GAMEUI_ADMIN_BOOTSTRAP_PASSWORD", secrets.token_urlsafe(24))
    monkeypatch.setenv("GAMEUI_VAULT_KEY", Fernet.generate_key().decode())
    with TestClient(create_app(tmp_path, database_url=db_url)) as api:
        yield api, {"Authorization": "Bearer " + token}, PgWorkflow(tmp_path, None, db_url)


def test_admin_protects_reads_writes_and_secrets(console, monkeypatch):
    api, headers, flow = console
    assert api.get("/api/admin/overview").status_code == 401
    assert api.delete("/api/admin/provider").status_code == 401
    assert api.get("/api/admin/skill", headers={"Authorization":"Bearer wrong"}).status_code == 401
    secret = secrets.token_urlsafe(32)
    bad = api.put("/api/admin/provider", json={"key": secret}, headers=headers)
    assert bad.status_code == 422 and secret not in bad.text
    monkeypatch.delenv("GAMEUI_ADMIN_TOKEN")
    assert api.get("/api/admin/overview", headers=headers).status_code == 503


def test_fresh_install_has_no_default_admin_password(tmp_path, db_url, monkeypatch):
    monkeypatch.delenv("GAMEUI_ADMIN_BOOTSTRAP_PASSWORD", raising=False)
    flow = PgWorkflow(tmp_path, None, db_url)
    with TestClient(create_app(tmp_path, database_url=db_url)) as api:
        assert api.get("/api/admin/auth/session").json() == {"admin": None}
    with flow.connect() as db:
        assert db.execute("SELECT id FROM gameui_admin_account").fetchone() is None
    monkeypatch.setenv("GAMEUI_ADMIN_BOOTSTRAP_PASSWORD", "too-short")
    with pytest.raises(ValueError, match="12 to 256 characters"):
        create_app(tmp_path, database_url=db_url)


def test_admin_password_login_rotation_and_restart(console, monkeypatch):
    api, _, flow = console
    monkeypatch.delenv("GAMEUI_ADMIN_TOKEN")
    auth = "/api/admin/auth"
    overview = "/api/admin/overview"
    initial = {"username": "admin", "password": os.environ["GAMEUI_ADMIN_BOOTSTRAP_PASSWORD"]}
    assert api.get(auth + "/session").json() == {"admin": None}
    sign_in(api)
    assert api.get(overview).status_code == 401
    assert api.post(auth + "/login", json={**initial, "password": "incorrect"}).status_code == 401
    assert api.put(auth + "/credentials", json={
        "username": "operator", "currentPassword": initial["password"],
    }).status_code == 401
    logged_in = api.post(auth + "/login", json=initial)
    assert logged_in.json() == {"admin": {"username": "admin"}}
    cookie = logged_in.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api/admin" in cookie
    assert api.get(overview).status_code == 200
    stale = api.cookies.get("gameui_admin_session")
    with TestClient(create_app(flow.root, database_url=flow.dsn)) as second:
        assert second.post(auth + "/login", json=initial).status_code == 200
        assert api.put(auth + "/credentials", json={
            "username": "operator", "currentPassword": "wrong-password", "newPassword": "new-test-password",
        }).status_code == 403
        assert second.get(overview).status_code == 200
        assert api.put(auth + "/credentials", json={
            "username": "operator", "currentPassword": initial["password"], "newPassword": "new-test-password",
        }).json() == {"admin": {"username": "operator"}}
        assert api.cookies.get("gameui_admin_session") != stale
        assert second.get(overview).status_code == 401
    assert api.get(overview).status_code == 200
    assert api.post(auth + "/logout").status_code == 200
    assert api.get(overview).status_code == 401
    assert api.get("/api/auth/session").json()["user"] is not None
    with TestClient(create_app(flow.root, database_url=flow.dsn)) as restarted:
        assert restarted.post(auth + "/login", json=initial).status_code == 401
        assert restarted.post(auth + "/login", json={**initial, "username": "operator"}).status_code == 401
        assert restarted.post(auth + "/login", json={
            "username": "operator", "password": "new-test-password",
        }).status_code == 200
        assert restarted.put(auth + "/credentials", json={
            "username": "ops", "currentPassword": "new-test-password",
        }).json() == {"admin": {"username": "ops"}}
        assert restarted.get(overview).status_code == 200
    with flow.connect() as db:
        row = db.execute("SELECT password_hash FROM gameui_admin_account WHERE id=1").fetchone()
        assert "new-test-password" not in row["password_hash"]


def test_managed_provider_rotation_and_worker_snapshot(console):
    api, headers, flow = console
    key = secrets.token_urlsafe(32)
    settings = dict(vision="test-vision",image="test-image",analysis_cost=2,image_cost=3,review_cost=1)
    assert api.put("/api/admin/provider", headers=headers,json=settings).status_code == 422
    assert api.put("/api/admin/provider", headers=headers,json={**settings,"key":key}).status_code == 200
    overview = api.get("/api/admin/overview",headers=headers)
    assert overview.headers["cache-control"] == "no-store" and key not in overview.text and "cipher" not in overview.text
    assert api.get("/api/health").json()["analysisMaxFen"] == 2
    with flow.connect() as db:
        cipher = bytes(db.execute("SELECT cipher FROM gameui_provider").fetchone()["cipher"])
        assert key.encode() not in cipher
    with runtime_flow(flow) as scoped:
        assert scoped.provider.client.headers["Authorization"] == "Bearer " + key
        next_key = secrets.token_urlsafe(32)
        assert api.put("/api/admin/provider", headers=headers,json={**settings,"key":next_key}).status_code == 200
        assert scoped.provider.client.headers["Authorization"] == "Bearer " + key
    assert api.put("/api/admin/provider", headers=headers,json=settings).status_code == 200
    with runtime_flow(flow) as scoped:
        assert scoped.provider.client.headers["Authorization"] == "Bearer " + next_key
    assert api.delete("/api/admin/provider",headers=headers).status_code == 200
    assert api.get("/api/health").json()["provider"] is None
    with flow.connect() as db:
        assert db.execute("SELECT cipher FROM gameui_provider").fetchone()["cipher"] is None


def test_skill_publish_rollback_pins_existing_runs(console):
    api, headers, flow = console
    original = api.get("/api/admin/skill/0",headers=headers).json()
    def publish(base, rules):
        return api.post("/api/admin/skill",headers=headers,json={"base":base,"splitting":rules["splitting"],"generation":rules["generation"]})
    first = publish(0, dict(splitting="rule A", generation="rule B")).json()["revision"]
    sign_in(api)
    project = api.post("/api/projects",json={"name":"QA"}).json()["id"]
    run = create(api,project).json()["id"]
    assert "skillRules" not in api.get("/api/runs/"+run).json()
    assert flow.get(run)["skillRevision"] == first
    assert publish(0,original).status_code == 409
    assert publish(first,original).status_code == 201
    assert flow.get(run)["skillRules"]["splitting"] == "rule A"
    assert flow.get(create(api,project).json()["id"])["skillRules"]["generation"] == original["generation"]


def test_real_user_counts_and_project_records(console):
    api, headers, _ = console
    def overview():
        return api.get("/api/admin/overview",headers=headers).json()
    assert overview()["counts"] == dict(users=0,projects=0,runs=0,jobs=0)
    assert api.post("/api/admin/accounts",headers=headers,json={"email":"QA@example.test"}).status_code == 201
    assert api.post("/api/admin/accounts",headers=headers,json={"email":"qa@example.test"}).status_code == 409
    activation = api.post("/api/admin/accounts/recovery",headers=headers,json={"email":"qa@example.test"}).json()["code"]
    assert api.post("/api/auth/recover",json={"email":"qa@example.test","code":activation,"password":"qa-test-password"}).status_code == 200
    p = api.post("/api/projects",json={"name":"真实查询测试"}).json()["id"]
    create(api,p)
    data = overview()
    assert data["counts"] == dict(users=1,projects=1,runs=1,jobs=0)
    assert data["projects"] == [{"id":p,"name":"真实查询测试","owner":"qa@example.test","runs":1}]
    assert data["accounts"][0]["email"] == "qa@example.test"


def test_ugui_skill_updates_apply_to_the_next_export(console, tmp_path, db_url):
    from io import BytesIO
    import json
    from zipfile import ZipFile

    _, headers, _ = console
    provider = Fixture()
    with TestClient(create_app(tmp_path, provider, database_url=db_url)) as api:
        url = "/api/admin/skill"
        initial = api.get(url, headers=headers).json()
        assert set(initial["modules"]) == {"splitting", "structure", "export"}
        base = initial["active"]
        worker = PgWorkflow(tmp_path, provider, db_url)
        sign_in(api)
        project = api.post("/api/projects", json={"name": "Skill 导出验证"}).json()["id"]
        run = create(api, project, mode="quick").json()["id"]
        assert work_once(worker, "analysis") and work_once(worker, "asset")
        href = f"/api/runs/{run}/export?format=unity"
        first = api.get(href)
        with ZipFile(BytesIO(first.content)) as old:
            assert "preview.png" in old.namelist() and "ugui" not in json.loads(old.read("manifest.json"))
            master = old.read("assets/item/gem.png")

        settings = {"base": base["revision"], "splitting": base["splitting"], "generation": base["generation"],
                    "structure": {"fixedLayout": True, "fontScale": 0.9, "textPrefix": "Label", "canvasMode": "width"},
                    "export": {"includePreview": False, "includeGuides": False}}
        invalid = {**settings, "structure": {"projectTmpFont": "Assets/../Outside.asset"}}
        assert api.post(url, headers=headers, json=invalid).status_code == 422
        updated = api.post(url, headers=headers, json=settings)
        assert updated.status_code == 201, updated.text
        version = updated.json()["revision"]
        second = api.get(href)
        with ZipFile(BytesIO(second.content)) as new:
            manifest = json.loads(new.read("manifest.json"))
            assert manifest["ugui"]["fixedLayout"] and manifest["ugui"]["textPrefix"] == "Label"
            assert manifest["ugui"]["fontScale"] == 0.9 and manifest["ugui"]["canvasMode"] == "width"
            assert "preview.png" not in new.namelist() and "Unity/导入说明.md" not in new.namelist()
            assert "Unity/Assets/LayeredUgui/Fonts/OFL-NotoSerifSC.txt" in new.namelist()
            assert new.read("assets/item/gem.png") == master
        assert api.get(href).content == second.content and provider.calls == 1
        assert worker.get(run)["skillRevision"] == base["revision"]
        assert api.get(url + f"/{version}", headers=headers).json()["export"]["includePreview"] is False


def test_worker_uses_rotated_key_and_pinned_skill_on_queued_run(console, monkeypatch):
    api, headers, flow = console
    key = secrets.token_urlsafe(32)
    model = dict(vision="qa-vision", image="qa-image", analysis_cost=2, image_cost=3, review_cost=1)
    assert api.put("/api/admin/provider", headers=headers, json={**model, "key": key}).status_code == 200
    rules = {"base": 0, "splitting": "L0 POLICY_AT_SUBMIT", "generation": "ART_AT_SUBMIT"}
    revision = api.post("/api/admin/skill", headers=headers, json=rules).json()["revision"]
    sign_in(api)
    email = api.get("/api/auth/session").json()["user"]["email"]
    assert api.put("/api/admin/billing/quota",headers=headers,json={"email":email,"limitFen":12,"previousFen":0}).status_code == 200
    project = api.post("/api/projects", json={"name":"worker QA"}).json()["id"]
    run = create(api, project).json()["id"]
    assert api.post("/api/admin/skill", headers=headers, json={**rules, "base":revision,
                    "splitting":"NEW_PLAN", "generation":"NEW_ART"}).status_code == 201
    rotated = secrets.token_urlsafe(32)
    assert api.put("/api/admin/provider", headers=headers, json={**model, "key":rotated}).status_code == 200
    observed = []
    fixture = Fixture()

    def analyze(adapter, path, prompt):
        observed.append(("POLICY_AT_SUBMIT" in prompt, adapter.client.headers["Authorization"] == "Bearer " + rotated))
        return fixture.analyze(path, prompt)

    def generate(adapter, path, prompt, opaque):
        observed.append(("ART_AT_SUBMIT" in prompt, adapter.client.headers["Authorization"] == "Bearer " + rotated))
        return fixture.generate(path, prompt, opaque)

    monkeypatch.setattr(ArkProvider, "analyze_screen", analyze)
    monkeypatch.setattr(ArkProvider, "generate", generate)
    monkeypatch.setattr(ArkProvider, "review", lambda adapter, *args: fixture.review(*args))
    for stage in ("analysis", "asset"):
        with runtime_flow(flow) as scoped:
            assert work_once(scoped, "admin-integration")
        if stage == "analysis":
            assert api.post("/api/runs/"+run+"/approve",json={"budget":12}).status_code == 202
    assert observed == [(True, True), (True, True)]
    assert flow.get(run)["status"] == "completed"


def test_compatible_gateway_and_key_binding(console):
    api, headers, flow = console
    path = "/api/admin/provider"
    settings = dict(kind="compatible", base_url="https://example.test:8080/bridgex/v1/",
                    vision="team/vision", image="Doubao-Seedream-5-5", video="Doubao-Seedance-2.0-fast",
                    analysis_cost=2, image_cost=3, review_cost=1)
    assert api.put(path, headers=headers, json={**settings,"key":"*****"}).status_code == 422
    assert api.put(path, headers=headers, json={**settings,"key":"isolated-test"}).status_code == 200
    stored = api.get("/api/admin/overview", headers=headers).json()["provider"]
    assert stored["video"] == settings["video"] and stored["base_url"] == settings["base_url"].rstrip("/")
    assert "key" not in stored and stored["image_api"] == "edits"
    with runtime_flow(flow) as scoped:
        assert scoped.provider.name == "openai-compatible"
        assert str(scoped.provider.client.base_url) == settings["base_url"]
    assert api.put(path, headers=headers,json={**settings,"image_api":"seedream"}).status_code == 200
    assert api.put(path, headers=headers,json={**settings,"base_url":"https://other.test/v1"}).status_code == 422
    assert api.put(path, headers=headers,json={**settings,"kind":"ark"}).status_code == 422
    for url in ("http://example.test", "https://secret@example.test/v1", "https://example.test?key=secret"):
        assert api.put(path, headers=headers,json={**settings,"base_url":url,"key":"isolated-test"}).status_code == 422
