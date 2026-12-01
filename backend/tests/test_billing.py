from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from io import BytesIO
import secrets

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from backend.app import create_app
from backend.pg_workflow import PgWorkflow
from backend.providers import OutcomeUnknown, Output, provider_request_id
from backend.tests.session import sign_in
from backend.tests.test_pg_worker import db_url
from backend.tests.test_s3 import storage
from backend.tests.test_w01 import Fixture, create, png
from backend.worker import work_once
from backend.workflow import Conflict


@pytest.fixture
def ledger(tmp_path, db_url, monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("GAMEUI_ADMIN_TOKEN", token)
    flow = PgWorkflow(tmp_path,None,db_url)
    with TestClient(create_app(tmp_path,database_url=db_url)) as api:
        owner = sign_in(api)
        yield flow, api, {"Authorization":"Bearer "+token}, owner


def budget(api, headers, old, new):
    email = api.get("/api/auth/session").json()["user"]["email"]
    return api.put("/api/admin/billing/quota",headers=headers,json={"email":email,"previousFen":old,"limitFen":new})


def new_run(flow, owner):
    project = flow.create_project("隔离测试项目",owner)
    return flow.create(project["id"],"测试界面","","professional",100,b"qa",[1,1])


def test_account_limit_serializes_different_projects_and_reconciles_once(ledger):
    flow, api, headers, owner = ledger
    runs = [new_run(flow,owner) for _ in range(2)]
    report = lambda: api.get("/api/account/billing").json()
    assert report()["availableFen"] == 0
    assert budget(api,headers,0,3).status_code == 200
    assert budget(api,headers,0,6).status_code == 409
    barrier = Barrier(2)
    calls = []
    def invoke(run):
        barrier.wait(timeout=10)
        try:
            flow.paid(run,"analysis",3,lambda: calls.append(run))
            return True
        except Conflict:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(invoke,runs)) == [False,True]
    assert len(calls)==1
    r = report()
    assert (r["heldFen"],r["spentFen"],r["availableFen"]) == (3,0,0)
    assert len(r["entries"]) == 1 and r["entries"][0]["actual_fen"] is None
    path = "/api/admin/billing/attempts/"+r["entries"][0]["attempt_id"]+"/settle"
    bill = {"actualFen":1,"billLine":"qa-statement/line1"}
    assert api.post(path,json=bill).status_code == 401
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _:api.post(path,headers=headers,json=bill).status_code,range(2))) == [200,200]
    assert api.post(path,headers=headers,json={**bill,"actualFen":2}).status_code == 409
    r = report()
    assert (r["heldFen"],r["spentFen"],r["availableFen"]) == (0,1,2)
    assert flow.get(calls[0])["reserved"] == 1
    assert sum("账单已核对" in e["message"] for e in flow.get(calls[0])["events"]) == 1
    flow.paid(runs[0],"review",2,lambda:None)
    item = report()["entries"][0]
    url = "/api/admin/billing/attempts/"+item["attempt_id"]+"/settle"
    assert api.post(url,headers=headers,json=bill).status_code == 409
    assert report()["heldFen"] == 2
    assert api.post(url,headers=headers,json={"billLine":"qa-statement/line2","actualFen":4}).status_code == 200
    assert report()["availableFen"] == -2
    with pytest.raises(Conflict):
        flow.paid(runs[1],"review",1,lambda:pytest.fail("No account credit"))


def test_unknown_retains_hold_and_provider_reference(ledger):
    flow, api, headers, owner = ledger
    run = new_run(flow,owner)
    budget(api,headers,0,5)
    def uncertain():
        row = api.get("/api/account/billing").json()["entries"][0]
        assert row["outcome"] == "submitted"
        path = "/api/admin/billing/attempts/"+row["attempt_id"]+"/settle"
        assert api.post(path,headers=headers,json={"actualFen":0,"billLine":"qa-void"}).status_code == 409
        provider_request_id.set("qa-provider-id")
        raise OutcomeUnknown("QA timeout")
    with pytest.raises(OutcomeUnknown):
        flow.paid(run,"generation",5,uncertain,asset="gem")
    r = api.get("/api/account/billing").json()
    row = r["entries"][0]
    assert row["outcome"] == "uncertain" and row["provider_request"] == "qa-provider-id" and r["heldFen"]==5
    path = "/api/admin/billing/attempts/"+row["attempt_id"]+"/settle"
    assert api.post(path,headers=headers,json={"actualFen":0,"billLine":"qa-void"}).status_code == 200
    assert api.get("/api/account/billing").json()["availableFen"] == 5
    assert flow.get(run)["attempts"][0]["state"] == "uncertain"


def test_private_ledger_fixture_and_cursor(ledger):
    flow, api, headers, owner = ledger
    flow.provider = Fixture()
    run = new_run(flow,owner)
    for _ in range(26):
        flow.paid(run,"review",1,lambda:None)
    r = api.get("/api/account/billing").json()
    assert r["heldFen"] == r["spentFen"] == 0 and len(r["entries"]) == 25
    last = api.get("/api/account/billing",params={"before":r["next"]}).json()
    assert len(last["entries"]) == 1 and last["next"] is None
    row = last["entries"][0]
    assert row["seq"]<r["next"] and row["fixture"]
    assert api.post("/api/admin/billing/attempts/"+row["attempt_id"]+"/settle",headers=headers,
                    json={"actualFen":1,"billLine":"qa-fixture"}).status_code==409
    api.post("/api/auth/logout")
    assert api.get("/api/account/billing").status_code==401
    assert api.post("/api/auth/register",json={"email":"second@example.test","password":"qa-user-password"}).status_code==201
    assert api.get("/api/account/billing",params={"owner":owner}).json()["entries"] == []


def test_previous_attempts_backfilled_once_without_invented_cost(ledger):
    flow, api, _, owner = ledger
    run = new_run(flow,owner)
    with flow.guard(run):
        state = flow.get(run)
        state["attempts"] = [{"id":"old-attempt","kind":"review","maxFen":3,"state":"failed"}]
        state["reserved"] = 3
        flow.put(state)
        flow.context.db.execute("DELETE FROM gameui_migrations WHERE name='attempt-ledger-v1'")
    for _ in range(2):
        PgWorkflow(flow.root,None,flow.dsn)
    r = api.get("/api/account/billing").json()
    assert r["heldFen"] == 3 and len(r["entries"]) == 1
    assert r["entries"][0]["created"] is None and r["entries"][0]["actual_fen"] is None


class QuotaBatch(Fixture):
    fixture = False

    def analyze(self, path, prompt):
        sample = super().analyze(path, prompt)
        return {
            "assets": [dict(sample["assets"][0], id=f"item_{i}", description=f"quota_target_{i}") for i in range(3)],
            "layers": [dict(sample["layers"][0], instanceId=f"place_{i}", asset=f"item_{i}") for i in range(3)],
        }

    def generate(self, path, prompt, opaque):
        result = super().generate(path, prompt, opaque)
        index = next(i for i in range(3) if f"quota_target_{i}" in prompt)
        with Image.open(BytesIO(result.data)) as candidate:
            candidate.putpixel((40, 40), (20 + index, 240, 120, 255))
            output = BytesIO()
            candidate.save(output, format="PNG")
        return Output(output.getvalue(), result.reference)


def test_quota_preflight_includes_review_before_starting_generation(tmp_path, db_url):
    provider = QuotaBatch()
    flow = PgWorkflow(tmp_path, provider, db_url)
    with TestClient(create_app(tmp_path, provider, database_url=db_url)) as api:
        owner = sign_in(api)
        with flow.connect() as db:
            db.execute("UPDATE gameui_users SET quota_fen=5 WHERE id=%s", (owner,))
        project = api.post("/api/projects", json={"name": "生图与审核额度"}).json()["id"]
        run = create(api, project, mode="quick").json()["id"]
        assert work_once(flow, "analysis") and work_once(flow, "preflight")
        state = api.get(f"/api/runs/{run}").json()
        assert state["status"] == "quota_paused"
        assert state["quotaPause"]["unsent"] == ["item_0", "item_1", "item_2"]
        assert provider.calls == 0 and not state["failures"]
        assert [row["kind"] for row in flow.get(run)["attempts"]] == ["analysis"]
        root = f"/api/runs/{run}"
        replacement = api.post(root + "/assets/item_1/replace", files={"image": ("manual.png", png(), "image/png")})
        assert replacement.status_code == 200
        state = api.get(root).json()
        assert state["completed"] == 1
        assert state["quotaPause"]["unsent"] == ["item_0", "item_2"]
        with flow.connect() as db:
            db.execute("UPDATE gameui_users SET quota_fen=10 WHERE id=%s", (owner,))
        assert api.post(root + "/resume").json() == {"resumed": 2}
        assert work_once(flow, "resume-1") and work_once(flow, "resume-2")
        state = api.get(root).json()
        assert state["status"] == "completed" and state["assets"]["item_1"]["provenance"] == "uploaded"
        assert provider.calls == 2


@pytest.mark.parametrize("historical", [False, True])
def test_quota_pause_preserves_in_flight_asset_and_resumes_only_unsent(tmp_path, db_url, historical):
    provider = QuotaBatch()
    started, release = Event(), Event()
    generate = provider.generate

    def gated(*args):
        if "quota_target_0" in args[1]:
            started.set()
            assert release.wait(30)
        return generate(*args)

    provider.generate = gated
    flow = PgWorkflow(tmp_path, provider, db_url)
    with TestClient(create_app(tmp_path, provider, database_url=db_url)) as api:
        owner = sign_in(api)
        with flow.connect() as db:
            db.execute("UPDATE gameui_users SET quota_fen=6 WHERE id=%s", (owner,))
        project = api.post("/api/projects", json={"name": "额度并发"}).json()["id"]
        run = create(api, project, mode="quick").json()["id"]
        root = f"/api/runs/{run}"
        assert work_once(flow, "analysis")
        with ThreadPoolExecutor(2) as pool:
            active = pool.submit(work_once, flow, "active")
            try:
                assert started.wait(12)
                assert pool.submit(work_once, flow, "blocked").result(timeout=15)
                assert not work_once(flow, "queued")
                state = api.get(root).json()
                assert state["status"] == "quota_paused"
                assert state["quotaPause"] == {"unsent": ["item_1", "item_2"], "reviewPending": [], "canResume": False}
            finally:
                release.set()
                assert active.result(timeout=25)
        if historical:
            with flow.guard(run):
                state = flow.get(run)
                state["status"] = "partial"
                state["failures"].update((key, "账号可用额度不足，请在个人中心查看额度或联系管理员。")
                                         for key in ("item_1", "item_2"))
                flow.context.db.execute("UPDATE gameui_jobs SET status='failed' WHERE run_id=%s AND status='quota_paused'", (run,))
                flow.put(state)
        state = api.get(root).json()
        assert state["status"] == "quota_paused" and state["completed"] == 1
        assert not state["failures"] and state["quotaPause"]["canResume"]
        assert sum("已暂停派发" in row["message"] for row in state["events"]) == 1
        assert api.get(root + "/export?format=unity").status_code == 200
        assert api.post(root + "/resume").status_code == 409
        with flow.connect() as db:
            db.execute("UPDATE gameui_users SET quota_fen=14 WHERE id=%s", (owner,))
        assert api.post(root + "/resume").json() == {"resumed": 2}
        assert api.post(root + "/resume").status_code == 409
        assert work_once(flow, "continue-1") and work_once(flow, "continue-2")
        final = flow.get(run)
        assert final["status"] == "completed" and len(final["assets"]) == 3
        assert provider.calls == 3


@pytest.mark.parametrize("remote", [False, True])
def test_quota_paused_candidate_continues_from_review(tmp_path, db_url, remote, request):
    if remote:
        request.getfixturevalue("storage")
    generation_root = tmp_path / "worker" if remote else tmp_path
    resumed_root = tmp_path / "resumed" if remote else tmp_path
    provider = QuotaBatch()
    flow = PgWorkflow(tmp_path, provider, db_url)
    with TestClient(create_app(tmp_path, provider, database_url=db_url)) as api:
        owner = sign_in(api)
        with flow.connect() as db:
            db.execute("UPDATE gameui_users SET quota_fen=6 WHERE id=%s", (owner,))
        original = provider.generate

        def generate_and_other_run_consumes_review(path, prompt, opaque):
            result = original(path, prompt, opaque)
            if "quota_target_0" in prompt:
                unrelated = new_run(PgWorkflow(tmp_path, None, db_url), owner)
                flow.paid(unrelated, "analysis", 1, lambda: None)
            return result

        worker = PgWorkflow(generation_root, provider, db_url)
        provider.generate = generate_and_other_run_consumes_review
        project = api.post("/api/projects", json={"name": "审核续跑"}).json()["id"]
        run = create(api, project).json()["id"]
        root = f"/api/runs/{run}"
        assert work_once(worker, "analysis")
        assert api.post(root + "/approve", json={"excluded": ["item_1", "item_2"]}).status_code == 202
        assert work_once(worker, "generate")
        state = api.get(root).json()
        assert state["status"] == "quota_paused"
        assert state["quotaPause"] == {"unsent": [], "reviewPending": ["item_0"], "canResume": True}
        assert provider.calls == 1 and "item_0" in state["reviewCandidates"]
        with flow.connect() as db:
            db.execute("UPDATE gameui_users SET quota_fen=7 WHERE id=%s", (owner,))
        assert api.post(root + "/resume").json() == {"resumed": 1}
        restarted = PgWorkflow(resumed_root, provider, db_url)
        assert work_once(restarted, "review")
        final = restarted.get(run)
        assert provider.calls == 1 and final["completed"] == 1 and final["status"] == "completed"
        assert [a["kind"] for a in final["attempts"]] == ["analysis", "generation", "review"]
