from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.integration_setup import main as setup_integration
from backend.pg_workflow import PgWorkflow
from backend.tests.session import sign_in
from backend.tests.test_pg_worker import db_url
from backend.tests.test_w01 import Fixture, PHOTO, create
from backend.worker import work_once


def test_provisioning_preserves_project_identity_and_audits_quota(tmp_path, db_url, monkeypatch, capsys):
    flow = PgWorkflow(tmp_path, None, db_url)
    email, name = "partner@example.invalid", "Partner integration"
    monkeypatch.setenv("GAMEUI_DATABASE_URL", db_url)
    monkeypatch.setenv("GAMEUI_DATA_DIR", str(tmp_path))
    argv = ["integration_setup", "--email", email, "--project-name", name]
    monkeypatch.setattr("sys.argv", [*argv, "--quota-fen", "6000"])
    setup_integration()
    project = capsys.readouterr().out.strip()
    for flags in ([], ["--quota-fen", "9000"]):
        monkeypatch.setattr("sys.argv", [*argv, *flags])
        setup_integration()
        assert capsys.readouterr().out.strip() == project
    with flow.connect() as db:
        user = db.execute("SELECT id,quota_fen FROM gameui_users WHERE email=%s", (email,)).fetchone()
        assert user["quota_fen"] == 9000
        assert db.execute("SELECT old_fen,new_fen FROM gameui_quota_changes WHERE user_id=%s ORDER BY id",
                          (user["id"],)).fetchall() == [{"old_fen": 0, "new_fen": 6000}, {"old_fen": 6000, "new_fen": 9000}]


def test_external_agent_can_run_the_pipeline_with_safe_retries(tmp_path, db_url, monkeypatch):
    provider = Fixture()
    with TestClient(create_app(tmp_path, provider, database_url=db_url)) as studio:
        sign_in(studio)
        project = studio.post("/api/projects", json={"name": "Integration QA"}).json()["id"]
        browser_run = create(studio, project).json()["id"]
        worker = PgWorkflow(tmp_path, provider, db_url)
        assert work_once(worker, "studio-analysis")

    token = "test-token-for-the-isolated-integration-contract"
    monkeypatch.setenv("GAMEUI_INTEGRATION_TOKEN", token)
    monkeypatch.setenv("GAMEUI_INTEGRATION_PROJECT", project)
    root = "/integration/v1/runs"
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": "integration-demo-1"}
    with TestClient(create_app(tmp_path, provider, database_url=db_url, headless=True)) as api:
        upload = {"image": ("sample.png", PHOTO.read_bytes(), "image/png")}
        assert api.post(root, headers={"Idempotency-Key": "bad"}, data={"name": "Backpack"}, files=upload).status_code == 401
        assert api.get(root + "/" + browser_run, headers=headers).status_code == 404
        assert api.get("/api/projects", headers=headers).status_code == 404

        def submit(_):
            return api.post(root, headers=headers, data={"name": "Backpack"}, files=upload)

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(submit, range(2)))
        assert all(r.status_code == 202 for r in responses), [r.text for r in responses]
        first, retry = [r.json() for r in responses]
        run = first["runId"]
        assert retry == first
        href = root + "/" + run
        assert api.post(root, headers=headers, data={"name": "Changed"}, files=upload).status_code == 409

        assert work_once(worker, "agent-analysis")
        state = api.get(href, headers=headers).json()
        assert state["status"] == "awaiting_confirmation" and state["planVersion"] == 0
        assert provider.calls == 0
        body = {"planVersion": 0}
        for _ in range(2):
            response = api.post(href + "/approve", headers=headers, json=body)
            assert response.status_code == 202, response.text
        assert api.post(href + "/approve", headers=headers, json={"planVersion": 1}).status_code == 409
        assert work_once(worker, "agent-asset")
        assert not work_once(worker, "check-duplicates") and provider.calls == 1
        state = api.get(href, headers=headers).json()
        assert state["status"] == "completed" and state["progress"]["published"] == 1
        assert "master" not in state["assets"][0] and "generation" not in state["assets"][0]
        assert api.get(href + "/assets/gem.png", headers=headers).content.startswith(b"\x89PNG")
        delivery = api.get(href + "/delivery?revision=1&format=unity", headers=headers)
        assert delivery.status_code == 200
        assert delivery.headers["x-gameui-review-state"] == "draft"
        with ZipFile(BytesIO(delivery.content)) as archive:
            assert "manifest.json" in archive.namelist()
            assert "Unity/Assets/Editor/LayeredUgui/LayeredUiImporter.cs" in archive.namelist()
        assert api.post(href + "/review", headers=headers, json={"revision": 1}).status_code == 200
        assert api.get(href + "/delivery?revision=1&format=unity", headers=headers).headers["x-gameui-review-state"] == "reviewed"
        assert api.get("/integration/v1/openapi.json").json()["info"]["version"] == "1.0.0"
