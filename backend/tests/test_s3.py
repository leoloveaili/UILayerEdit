"""Integration with a private S3 endpoint and a disposable PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
import multiprocessing
from zipfile import ZipFile

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.tests.session import sign_in
from backend.artifacts import ArtifactUnavailable, S3Artifacts
from backend.pg_workflow import LostLease, PgWorkflow
from backend.tests.test_pg_worker import db_url, expire, separate_worker
from backend.tests.test_w01 import Fixture, create, png


@pytest.fixture
def storage(monkeypatch):
    bucket = os.getenv("GAMEUI_TEST_S3_BUCKET")
    if not bucket:
        pytest.skip("Set GAMEUI_TEST_S3_BUCKET and test S3 connection settings")
    for suffix in ("BUCKET", "ENDPOINT", "ACCESS_KEY", "SECRET_KEY"):
        monkeypatch.setenv("GAMEUI_S3_" + suffix, os.environ["GAMEUI_TEST_S3_" + suffix])
    return S3Artifacts.from_env()


def child_worker(root, dsn):
    process = multiprocessing.get_context("spawn").Process(target=separate_worker, args=(root, dsn))
    process.start()
    process.join(40)
    if process.is_alive():
        process.terminate()
        process.join()
        pytest.fail("Isolated test worker timed out")
    assert process.exitcode == 0


def completed(tmp_path, dsn):
    with TestClient(create_app(tmp_path / "intake", Fixture(), database_url=dsn)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name": "S3 QA"}).json()["id"]
        response = create(api, project)
        assert response.status_code == 202, response.text
        run = response.json()["id"]
    child_worker(tmp_path / "analysis", dsn)
    with TestClient(create_app(tmp_path / "approval", Fixture(), database_url=dsn)) as api:
        sign_in(api)
        assert api.post(f"/api/runs/{run}/approve", json={"budget": 15}).status_code == 202
    child_worker(tmp_path / "generation", dsn)
    return run


def test_s3_separate_disks_and_cold_download(storage, db_url, tmp_path):
    run = completed(tmp_path, db_url)
    url = f"/api/runs/{run}"
    with TestClient(create_app(tmp_path / "delivery", Fixture(), database_url=db_url)) as api:
        sign_in(api)
        assert api.get(url).json()["status"] == "completed"
        for path in ("/source", "/assets/gem/reference", "/assets/gem.png", "/preview",
                     "/preview?hide=gem_one"):
            result = api.get(url + path)
            assert result.status_code == 200 and result.content.startswith(b"\x89PNG")
        for kind in ("png", "standard", "unity"):
            response = api.get(url + "/export", params={"format": kind})
            assert response.status_code == 200 and ZipFile(BytesIO(response.content)).testzip() is None
        unity = response.content
        assert api.post(url + "/screen-review", json={"revision":1}).status_code == 200
        assert api.get(url + "/export?format=manifest").json()["schemaVersion"] == 2
    with TestClient(create_app(tmp_path / "again", Fixture(), database_url=db_url)) as api:
        sign_in(api)
        assert api.get(url + "/export?format=unity").content == unity
        assert not (tmp_path / "again" / "runs" / run).exists()
        assert api.post(url + "/assets/gem/regenerate", json={}).status_code == 202
    separate_worker(tmp_path / "redo", db_url)
    dbflow = PgWorkflow(tmp_path / "audit", None, db_url)
    assert dbflow.get(run)["revision"] == 2
    with TestClient(create_app(tmp_path / "cold-history", Fixture(), database_url=db_url)) as api:
        sign_in(api)
        revisions = api.get(url + "/versions").json()
        assert [row["revision"] for row in revisions] == [2,1]
        assert revisions[1]["reviewedAt"] and revisions[0]["reviewedAt"] is None
        archive = api.get(url + "/versions/1/export?format=unity")
        assert archive.content == unity and "reviewed" in archive.headers["content-disposition"]
        assert api.get(url + "/versions/1/preview").content.startswith(b"\x89PNG")
    with dbflow.connect() as db:
        row = db.execute("SELECT object_key FROM gameui_artifacts WHERE run_id=%s AND path='source.png'",
                         (run,)).fetchone()
    endpoint = os.environ["GAMEUI_TEST_S3_ENDPOINT"]
    assert httpx.get(f"{endpoint}/{storage.bucket}/{row['object_key']}").status_code == 403


def test_s3_rejected_candidate_score_and_png_survive_a_cold_api(storage, tmp_path, db_url):
    from PIL import Image
    from backend.providers import VisualReview
    from backend.worker import work_once

    class Rejected(Fixture):
        def review(self, *args):
            return VisualReview(44, "主要形状不同。")

    provider = Rejected()
    with TestClient(create_app(tmp_path / "intake", provider, database_url=db_url)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name": "候选持久化"}).json()["id"]
        run = create(api, project).json()["id"]
        root = f"/api/runs/{run}"
        worker = PgWorkflow(tmp_path / "worker", provider, db_url)
        assert work_once(worker, "analysis")
        assert api.post(root + "/approve", json={}).status_code == 202
        assert work_once(worker, "generation")

    with TestClient(create_app(tmp_path / "cold-api", provider, database_url=db_url)) as api:
        sign_in(api)
        state = api.get(root).json()
        assert state["revision"] == 0 and state["status"] == "failed"
        candidate = state["reviewCandidates"]["gem"]
        assert candidate["similarity"] == 44
        assert api.get(root + "/assets/gem.png").status_code == 404
        path = root + "/assets/gem.png?candidate=" + candidate["id"]
        assert api.get(path).content == png()
        marked = api.get(path + "&marked=true")
        assert marked.status_code == 200
        with Image.open(BytesIO(marked.content)) as image:
            assert image.info["Similarity"] == "44"


def test_s3_publishes_assets_before_building_draft_and_final_snapshots(storage, tmp_path, db_url, monkeypatch):
    from PIL import Image
    from backend.providers import Output
    from backend.worker import work_once
    from backend.workflow import Workflow

    class FiveAssets(Fixture):
        def analyze(self, path, prompt):
            sample = super().analyze(path, prompt)
            return {"assets": [dict(sample["assets"][0], id=f"item_{index}", description=f"token_{index}")
                               for index in range(5)],
                    "layers": [dict(sample["layers"][0], instanceId=f"place_{index}", asset=f"item_{index}")
                               for index in range(5)]}

        def generate(self, image, prompt, opaque):
            index = next(index for index in range(5) if f"token_{index}" in prompt)
            with Image.open(BytesIO(png())) as asset:
                asset.putpixel((40, 40), (index * 20, 255, 0, 255))
                output = BytesIO()
                asset.save(output, format="PNG")
            return Output(output.getvalue(), f"fixture/{index}")

    built = []
    build = Workflow.build_revision

    def observe_build(self, state, assets, revision, staging, candidate=None):
        built.append((revision, len(assets)))
        return build(self, state, assets, revision, staging, candidate)

    monkeypatch.setattr(Workflow, "build_revision", observe_build)
    provider = FiveAssets()
    worker = PgWorkflow(tmp_path / "worker", provider, db_url)
    with TestClient(create_app(tmp_path / "api", provider, database_url=db_url)) as api:
        sign_in(api)
        project = api.post("/api/projects", json={"name": "逐张发布"}).json()["id"]
        response = create(api, project)
        assert response.status_code == 202, response.text
        run = response.json()["id"]
        root = f"/api/runs/{run}"
        assert work_once(worker, "analysis")
        assert api.post(root + "/approve", json={}).status_code == 202
        with ThreadPoolExecutor(2) as pool:
            assert all(pool.map(lambda owner: work_once(worker, owner), ("left", "right")))

        state = api.get(root).json()
        assert state["completed"] == 2 and state["status"] == "producing"
        assert built == []
        for key in state["assets"]:
            assert api.get(root + f"/assets/{key}.png").content.startswith(b"\x89PNG")
        first = api.get(root + "/preview?revision=1")
        assert first.status_code == 200 and first.content.startswith(b"\x89PNG")
        assert api.get(root + "/versions/1/preview").content == first.content
        draft = api.get(root + "/versions/1/export?format=manifest").json()
        assert len(draft["assets"]) == 1 and built == [(1, 1)]
        assert api.get(root + "/preview?revision=3").status_code == 404

        with ThreadPoolExecutor(2) as pool:
            assert all(pool.map(lambda owner: work_once(worker, owner), ("left", "right")))
        assert work_once(worker, "last")
        final = api.get(root).json()
        assert final["status"] == "completed" and final["completed"] == 5
        assert final["screenReview"] == {"revision": 5, "status": "pending"}
        assert built == [(1, 1), (5, 5)]
        assert api.post(root + "/screen-review", json={"revision": 5}).status_code == 200
        package = api.get(root + "/export?format=unity&reviewed=5")
        assert package.status_code == 200
        assert ZipFile(BytesIO(package.content)).testzip() is None
        assert built == [(1, 1), (5, 5)]
        assert [row["revision"] for row in api.get(root + "/versions").json()] == [5, 4, 3, 2, 1]


def test_s3_failed_publication_keeps_previous_revision(storage, db_url, tmp_path, monkeypatch):
    run = completed(tmp_path, db_url)
    flow = PgWorkflow(tmp_path / "replace", None, db_url)
    old = flow.get(run)
    upload = flow.store.upload

    def fail_report(project, task, path, sha):
        assert getattr(flow.context, "db", None) is None
        if path.name == "report.json":
            raise ArtifactUnavailable("测试中断")
        return upload(project, task, path, sha)

    monkeypatch.setattr(flow.store, "upload", fail_report)
    with pytest.raises(ArtifactUnavailable):
        flow.replace(run, "gem", png())
    assert flow.get(run)["assets"] == old["assets"]
    with flow.connect() as db:
        assert db.execute("""SELECT count(*) AS n FROM gameui_artifacts WHERE run_id=%s
                              AND starts_with(path,'revisions/2/')""", (run,)).fetchone()["n"] == 0
    monkeypatch.setattr(flow.store, "upload", upload)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: flow.replace(run, "gem", png()), range(2)))
    assert flow.get(run)["revision"] == 3
    assert flow.get(run)["assets"]["gem"]["version"] == 3


def test_s3_corruption_and_legacy_read(storage, db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("GAMEUI_S3_WORK_DIR", str(tmp_path / "scratch"))
    with monkeypatch.context() as local:
        local.delenv("GAMEUI_S3_BUCKET")
        legacy = PgWorkflow(tmp_path / "mixed", None, db_url)
        with TestClient(create_app(tmp_path / "mixed", database_url=db_url)) as owner:
            project = legacy.create_project("legacy", sign_in(owner))["id"]
        old = legacy.create(project, "old", "", "professional", 0, b"legacy", [1, 1])
    flow = PgWorkflow(tmp_path / "mixed", None, db_url)
    assert flow.artifact(old, "source.png").read_bytes() == b"legacy"
    new = flow.create(project, "new", "", "professional", 0, b"source", [1, 1])
    assert not (tmp_path / "mixed" / "runs" / new).exists()
    path = flow.artifact(new, "source.png")
    path.write_bytes(b"broken")
    assert flow.artifact(new, "source.png").read_bytes() == b"source"
    with flow.connect() as db:
        key = db.execute("SELECT object_key FROM gameui_artifacts WHERE run_id=%s", (new,)).fetchone()["object_key"]
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"broken")
    monkeypatch.setenv("GAMEUI_S3_WORK_DIR", str(tmp_path / "new-scratch"))
    with TestClient(create_app(tmp_path / "cold", database_url=db_url)) as api:
        sign_in(api)
        assert api.get(f"/api/runs/{new}/source").status_code == 503
    with monkeypatch.context() as local:
        local.delenv("GAMEUI_S3_BUCKET")
        with TestClient(create_app(tmp_path / "mixed", database_url=db_url)) as api:
            sign_in(api)
            assert api.get(f"/api/runs/{new}/source").status_code == 503


def test_s3_expired_worker_cannot_switch_pointer(storage, db_url, tmp_path, monkeypatch):
    run = completed(tmp_path, db_url)
    flow = PgWorkflow(tmp_path / "late", Fixture(), db_url)
    flow.begin_regenerate(run, "gem")
    job = flow.claim("late", 60)
    flow.context.job = job
    upload = flow.store.upload

    def expire_after_upload(project, task, path, sha):
        result = upload(project, task, path, sha)
        if path.name == "report.json":
            expire(flow, job)
        return result

    monkeypatch.setattr(flow.store, "upload", expire_after_upload)
    asset = flow.get(run)["plan"]["assets"][0]
    with pytest.raises(LostLease):
        flow.make_asset(run, asset, "")
    assert flow.get(run)["revision"] == 1
    with flow.connect() as db:
        assert not db.execute("""SELECT 1 FROM gameui_artifacts WHERE run_id=%s
                                 AND starts_with(path,'revisions/2/')""", (run,)).fetchone()


def test_materialize_reuses_verified_copy_when_other_process_wins(tmp_path, monkeypatch):
    import hashlib
    from backend import artifacts

    data = b"immutable object"
    class Storage:
        def download_fileobj(self, bucket, key, output):
            output.write(data)

    destination = tmp_path / "asset.png"
    def windows_locked(source, target):
        # Another reader installs verified bytes before this process attempts its rename.
        destination.write_bytes(data)
        raise PermissionError("destination open in another Windows process")
    monkeypatch.setattr(artifacts.os, "replace", windows_locked)
    record = {"sha256":hashlib.sha256(data).hexdigest(), "size_bytes":len(data), "object_key":"object"}
    result = artifacts.S3Artifacts(Storage(), "test").materialize(record, destination)
    assert result.read_bytes() == data and list(tmp_path.iterdir()) == [destination]
