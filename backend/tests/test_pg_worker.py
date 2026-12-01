"""Real PostgreSQL queue tests. Each test owns a temporary schema."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import multiprocessing
import os
from uuid import uuid4
from zipfile import ZipFile

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import pytest

from backend.app import create_app
from backend.tests.session import sign_in
from backend.pg_workflow import LostLease, PgWorkflow
from backend.tests.test_w01 import Fixture, create
from backend.worker import work_once


@pytest.fixture
def db_url():
    base = os.environ.get("GAMEUI_TEST_PG_DSN")
    if not base:
        pytest.skip("Set GAMEUI_TEST_PG_DSN to exercise PostgreSQL")
    name = "gameui_test_" + uuid4().hex
    schema = sql.Identifier(name)
    with psycopg.connect(base) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    try:
        yield make_conninfo(base, options="-csearch_path=" + name)
    finally:
        with psycopg.connect(base) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def separate_worker(path, dsn):
    flow = PgWorkflow(path, Fixture(), dsn)
    assert work_once(flow, "child")


def expire(flow, job):
    with flow.connect() as db:
        db.execute("UPDATE gameui_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
                   (job["id"],))


def test_separate_worker_and_api_restart(tmp_path, db_url):
    with TestClient(create_app(tmp_path, Fixture(), database_url=db_url)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name": "PG 测试"}).json()["id"]
        run = create(api, project).json()["id"]
        assert api.get(f"/api/runs/{run}").json()["status"] == "analyzing"
    for stage in ("analysis","asset"):
        child = multiprocessing.get_context("spawn").Process(target=separate_worker, args=(tmp_path, db_url))
        child.start()
        child.join(30)
        assert child.exitcode == 0
        with TestClient(create_app(tmp_path, Fixture(), database_url=db_url)) as api:
            sign_in(api)
            state = api.get(f"/api/runs/{run}").json()
            if stage == "analysis":
                assert state["status"] == "awaiting_confirmation"
                assert api.post(f"/api/runs/{run}/approve", json={"budget": 12}).status_code == 202
                assert api.post(f"/api/runs/{run}/approve", json={"budget": 12}).status_code == 409
            else:
                assert state["status"] == "completed" and state["reserved"] == 6
                archive = api.get(f"/api/runs/{run}/export?format=unity")
                assert "manifest.json" in ZipFile(BytesIO(archive.content)).namelist()
                assert len(api.get(f"/api/projects/{project}/runs").json()) == 1
                assert api.post(f"/api/runs/{run}/assets/gem/regenerate", json={"notes":"测试"}).status_code == 202
                assert work_once(PgWorkflow(tmp_path, Fixture(), db_url), "redo")
                assert api.get(f"/api/runs/{run}").json()["assets"]["gem"]["version"] == 2


def test_claim_fence_and_heartbeat(tmp_path, db_url):
    provider = Fixture()
    flow = PgWorkflow(tmp_path, provider, db_url)
    project = flow.create_project("claim")
    run = flow.create(project["id"], "r", "", "professional", 12, b"unused", [1,1])
    with ThreadPoolExecutor(2) as threads:
        claims = list(threads.map(lambda owner:flow.claim(owner, 60), ("a","b")))
    assert sum(job is not None for job in claims) == 1
    first = next(job for job in claims if job)
    assert flow.heartbeat(first, 60)
    expire(flow, first)
    second = flow.claim("recovery", 60)
    assert second["id"] == first["id"] and second["fence"] > first["fence"]
    assert not flow.heartbeat(first, 60)
    flow.context.job = first
    with pytest.raises(LostLease):
        flow.finish(first,"failed","stale")
    flow.context.job = None
    assert flow.get(run)["status"] == "analyzing"


def test_crash_after_request_does_not_resend(tmp_path, db_url):
    provider = Fixture()
    flow = PgWorkflow(tmp_path, provider, db_url)
    with TestClient(create_app(tmp_path, provider, database_url=db_url)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name":"恢复"}).json()["id"]
        run = create(api,project, mode="quick").json()["id"]
        assert work_once(flow, "analyzer")
        job = flow.claim("crashed",60)
        flow.context.job = job
        def crash():
            raise SystemExit()
        with pytest.raises(SystemExit):
            flow.paid(run,"generation",3,crash,asset=job["asset"])
        flow.context.job = None
        expire(flow,job)
        assert work_once(flow,"recovery")
        state = flow.get(run)
        assert state["status"] == "uncertain" and state["reserved"] == 5
        assert state["attempts"][-1]["state"] == "uncertain" and provider.calls == 0
        attempts = api.get("/api/account/billing").json()["entries"]
        assert attempts[0]["outcome"] == "uncertain" and attempts[0]["actual_fen"] is None
        assert not work_once(flow,"recovery")
        assert api.post(f"/api/runs/{run}/assets/gem/regenerate",json={}).status_code == 409
        assert api.get(f"/api/runs/{run}").json()["unknownCalls"][0]["id"] == attempts[0]["attempt_id"]
        for _ in range(2):
            assert api.post(f"/api/runs/{run}/cancel").status_code == 202
        closed = api.get(f"/api/runs/{run}").json()
        assert closed["status"] == "cancelled" and closed["closedAfterUnknown"]
        assert closed["reserved"] == state["reserved"]
        assert not work_once(flow, "no-resend")
        assert api.get("/api/account/billing").json()["entries"] == attempts


def test_cancel_before_claim(tmp_path, db_url):
    with TestClient(create_app(tmp_path, Fixture(), database_url=db_url)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name":"取消"}).json()["id"]
        run = create(api,project).json()["id"]
        assert api.post(f"/api/runs/{run}/cancel").status_code == 202
        assert not work_once(PgWorkflow(tmp_path, Fixture(), db_url), "idle")
        state = api.get(f"/api/runs/{run}").json()
        assert state["status"] == "cancelled" and state["reserved"] == 0

def test_concurrent_attempts_do_not_require_a_task_cap(tmp_path, db_url):
    from threading import Barrier

    flow = PgWorkflow(tmp_path, Fixture(), db_url)
    project = flow.create_project("并发生成")
    run = flow.create(project["id"], "r", "", "professional", None, b"unused", [1, 1])
    gate = Barrier(2)

    def reserve(asset):
        gate.wait(timeout=5)
        flow.paid(run, "generation", 3, lambda: None, asset=asset)

    with ThreadPoolExecutor(2) as threads:
        list(threads.map(reserve, ("a", "b")))
    state = flow.get(run)
    assert state["reserved"] == 6 and len(state["attempts"]) == 2


def test_crash_before_paid_call_is_recovered(tmp_path, db_url):
    flow = PgWorkflow(tmp_path, Fixture(), db_url)
    with TestClient(create_app(tmp_path, Fixture(), database_url=db_url)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name":"安全接管"}).json()["id"]
        run = create(api, project).json()["id"]
        job = flow.claim("crashed-before-submission", 60)
        expire(flow,job)
        assert work_once(flow, "replacement")
        state = flow.get(run)
        assert state["status"] == "awaiting_confirmation" and state["reserved"] == 2
        assert len(state["attempts"]) == 1

def test_bookkeeping_failure_preserves_submitted_request_as_unknown(tmp_path, db_url):
    flow = PgWorkflow(tmp_path, Fixture(), db_url)
    project = flow.create_project("回写中断")
    run = flow.create(project["id"], "r", "", "professional", 3, b"unused", [1, 1])
    job = flow.claim("owner", 60)
    flow.context.job = job
    def crash():
        raise SystemExit()

    with pytest.raises(SystemExit):
        flow.paid(run, "analysis", 2, crash)
    flow.finish(job, "failed", "记账异常")
    flow.context.job = None
    state = flow.get(run)
    assert state["status"] == "uncertain" and state["attempts"][-1]["state"] == "uncertain"
