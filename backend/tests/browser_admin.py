"""Exercise /admin in Chrome with its own PostgreSQL schema and no paid worker."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

from cryptography.fernet import Fernet
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import uvicorn

from backend.app import create_app
from backend.contract import ROOT
from fastapi.testclient import TestClient
from backend.pg_workflow import PgWorkflow
from backend.tests.test_w01 import Fixture, create
from backend.worker import work_once


def prepare_statement(directory, dsn):
    # Exercise the paid accounting branch only in this disposable QA schema.
    class OfflineProvider(Fixture):
        fixture = False

    provider = OfflineProvider()
    with TestClient(create_app(directory,provider,database_url=dsn)) as api:
        email = "billing-ui@example.test"
        assert api.post("/api/auth/register",json={"email":email,"password":"qa-ledger-passphrase"}).status_code == 201
        assert api.put("/api/admin/billing/quota",headers={"Authorization":"Bearer "+os.environ["GAMEUI_ADMIN_TOKEN"]},
                       json={"email":email,"limitFen":10,"previousFen":0}).status_code == 200
        project = api.post("/api/projects",json={"name":"费用验收"}).json()["id"]
        # The deployment has no Ark credentials. This in-process adapter performs no HTTP requests.
        assert create(api,project).status_code == 202
        assert work_once(PgWorkflow(directory,provider,dsn),"qa-statement")


def main():
    base = os.environ["GAMEUI_TEST_PG_DSN"]
    name = "gameui_admin_qa_" + uuid4().hex
    schema = sql.Identifier(name)
    with psycopg.connect(base) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    try:
        os.environ["GAMEUI_ADMIN_TOKEN"] = secrets.token_urlsafe(32)
        os.environ["GAMEUI_ADMIN_BOOTSTRAP_PASSWORD"] = secrets.token_urlsafe(24)
        os.environ["GAMEUI_VAULT_KEY"] = Fernet.generate_key().decode()
        dsn = make_conninfo(base, options="-csearch_path=" + name)
        with tempfile.TemporaryDirectory() as directory, socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            prepare_statement(Path(directory),dsn)
            app = create_app(Path(directory), database_url=dsn)
            server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
            thread = Thread(target=server.run, kwargs={"sockets":[listener]})
            thread.start()
            try:
                end = monotonic() + 10
                while not server.started and thread.is_alive() and monotonic() < end:
                    sleep(0.05)
                assert server.started
                env = dict(os.environ, GAMEUI_QA_ISOLATED="1",
                           GAMEUI_QA_ADMIN_URL=f"http://127.0.0.1:{listener.getsockname()[1]}")
                subprocess.run(["node", "frontend/tests/browser-admin.cjs"], env=env, cwd=ROOT, check=True, timeout=100)
            finally:
                server.should_exit = True
                thread.join(10)
    finally:
        with psycopg.connect(base) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


if __name__ == "__main__":
    main()
