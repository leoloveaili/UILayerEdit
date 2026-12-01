from fastapi.testclient import TestClient
import pytest

from backend.app import create_app
from backend.auth import COOKIE, digest
from backend.pg_workflow import PgWorkflow
from backend.tests.test_pg_worker import db_url
from backend.tests.test_w01 import create, png


def test_two_accounts_are_isolated(tmp_path, db_url):
    app = create_app(tmp_path, database_url=db_url)
    with TestClient(app) as alice, TestClient(app) as bob, TestClient(app) as visitor:
        for api, email in ((alice,"alice@example.test"),(bob,"bob@example.test")):
            signed = api.post("/api/auth/register",json={"email":email,"password":"user-test-passphrase"})
            assert signed.status_code == 201
            assert "HttpOnly" in signed.headers["set-cookie"] and "SameSite=strict" in signed.headers["set-cookie"]
        project = alice.post("/api/projects",json={"name":"A 的项目","owner_id":999}).json()["id"]
        run = create(alice, project).json()["id"]
        assert bob.get("/api/projects").json() == []
        assert bob.get("/api/studio/recent-projects").json() == []
        assert visitor.get("/api/studio/recent-projects").status_code == 401
        assert alice.get("/api/studio/recent-projects").json() == [
            {"id":project,"name":"A 的项目","sourceRun":run},
        ]
        assert alice.get(f"/api/runs/{run}/source").status_code == 200
        for api, status in ((bob,404),(visitor,401)):
            for path in (f"/projects/{project}",f"/projects/{project}/runs",f"/projects/{project}/assets", f"/projects/{project}/screens",
                         f"/projects/{project}/screens/{run}",
                         *(f"/runs/{run}{suffix}" for suffix in ("","/events","/source","/preview",
                           "/assets/gem.png","/assets/gem/reference","/export?format=unity",
                           "/versions","/versions/1/preview","/versions/1/export"))):
                assert api.get("/api"+path).status_code == status, path
            assert api.post(f"/api/projects/{project}/assets/export",
                            json={"assets":[{"run":run,"asset":"gem","version":1}]}).status_code == status
            assert create(api,project).status_code == status
            for suffix, body in (("/approve",{"budget":12}),("/plan/edit",{"operation":"merge","version":0,"target":"gem","sources":["other"]}),("/cancel",{}),("/resume",{}),("/assets/gem/regenerate",{})):
                assert api.post(f"/api/runs/{run}"+suffix,json=body).status_code == status
            assert api.post(f"/api/runs/{run}/assets/gem/replace",files={"image":("x.png",png())}).status_code == status
        assert visitor.get("/api/projects").status_code == 401
        assert alice.get(f"/api/runs/{run}").json()["status"] == "unavailable"


def test_login_recovery_expiration_and_revocation(tmp_path, db_url, monkeypatch):
    token = "operator-test-token-for-isolated-schema"
    monkeypatch.setenv("GAMEUI_ADMIN_TOKEN",token)
    app = create_app(tmp_path, database_url=db_url)
    headers = {"Authorization":"Bearer "+token}
    body = {"email":"invite@example.test","password":"first-qa-password"}
    with TestClient(app) as api, TestClient(app) as second:
        assert api.post("/api/admin/accounts",headers=headers,json={"email":body["email"]}).status_code == 201
        assert api.post("/api/auth/register",json=body).status_code == 409
        def code():
            return api.post("/api/admin/accounts/recovery",headers=headers,json={"email":body["email"]}).json()["code"]
        obsolete, valid = code(), code()
        assert api.post("/api/auth/recover",json={**body,"code":obsolete}).status_code == 400
        assert api.post("/api/auth/recover",json={**body,"code":valid}).status_code == 200
        assert api.post("/api/auth/recover",json={**body,"code":valid}).status_code == 400
        assert second.post("/api/auth/login",json={**body,"email":body["email"].upper()}).status_code == 200
        assert second.post("/api/auth/recover",json={**body,"password":"updated-qa-password","code":code()}).status_code == 200
        assert api.get("/api/auth/session").json()["user"] is None
        assert api.post("/api/auth/login",json=body).status_code == 401
        invalid = api.post("/api/auth/register",json={**body,"password":"x"*300})
        assert invalid.status_code == 422 and "xxxx" not in invalid.text
        cookie = second.cookies.get(COOKIE)
        assert second.post("/api/auth/logout").status_code == 200
        assert api.get("/api/projects",headers={"Cookie":f"{COOKIE}={cookie}"}).status_code == 401
        assert api.post("/api/auth/login",json={**body,"password":"updated-qa-password"}).status_code == 200
        flow = PgWorkflow(tmp_path,None,db_url)
        with flow.connect() as db:
            db.execute("UPDATE gameui_sessions SET expires=now() WHERE token_digest=%s",(digest(api.cookies.get(COOKIE)),))
        assert api.get("/api/projects").status_code == 401


def test_legacy_project_needs_explicit_owner(tmp_path, db_url, monkeypatch):
    token = "local-operator-token-for-project-tests"
    monkeypatch.setenv("GAMEUI_ADMIN_TOKEN",token)
    flow = PgWorkflow(tmp_path,None,db_url)
    project = flow.create_project("历史项目")["id"]
    with TestClient(create_app(tmp_path,database_url=db_url)) as api:
        email = "owner@example.test"
        api.post("/api/auth/register",json={"email":email,"password":"owner-test-password"})
        assert api.get("/api/projects").json() == []
        url = f"/api/admin/projects/{project}/assign"
        assert api.post(url,json={"email":email}).status_code == 401
        headers = {"Authorization":"Bearer "+token}
        assert api.post(url,json={"email":email},headers=headers).status_code == 200
        assert api.post(url,json={"email":email},headers=headers).status_code == 409
        assert api.get(f"/api/projects/{project}").status_code == 200
