"""Run the existing Chrome smoke suite against PostgreSQL and a fixture Worker."""
import multiprocessing
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import uvicorn

from backend.app import create_app
from backend.pg_workflow import PgWorkflow
from backend.tests.test_w01 import Fixture, ROOT
from backend.worker import work_once


class BrowserFixture(Fixture):
    def analyze(self, path, prompt):
        if "截图分析断流验证" in prompt:
            from backend.providers import OutcomeUnknown
            raise OutcomeUnknown("网关通信中断（RemoteProtocolError），已停止自动重发。")
        plan = super().analyze(path, prompt)
        if "绘制规则预检验证" in prompt:
            plan["layers"].append({"instanceId": "halo", "rule": "customGlow",
                                   "box": [950, 480, 45, 45], "section": "选中状态"})
            plan["assets"].append(dict(plan["assets"][0], id="missing_placement",
                                       label="待放置饰件", sourceRegion=[1000, 520, 40, 40]))
            plan["layers"][2]["fit"] = "contain"
            plan["layers"].append({"instanceId": "mixed_item", "asset": "gem", "text": "补充文字", "fontSize": 18,
                                   "box": [1000, 590, 80, 40], "section": "测试图层"})
            plan["layers"].append({"instanceId": "unclear_item", "box": [1020, 640, 36, 36]})
            plan["assets"].append(["pending_asset", "待分类挂件", "Decoration", [1180, 620, 40, 40], "银色挂件"])
            plan["layers"].append(["a", "pending_asset", [1180, 620, 40, 40]])
        return plan


def worker(root, dsn, stop):
    flow = PgWorkflow(root, BrowserFixture(), dsn)
    while not stop.is_set():
        if not work_once(flow, "chrome-fixture"):
            stop.wait(0.2)


def main():
    base = os.environ["GAMEUI_TEST_PG_DSN"]
    name = "gameui_browser_" + uuid4().hex
    schema = sql.Identifier(name)
    with psycopg.connect(base) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    dsn = make_conninfo(base, options="-csearch_path=" + name)
    try:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = uvicorn.Server(uvicorn.Config(create_app(root, BrowserFixture(), database_url=dsn),
                                                   port=18187, host="127.0.0.1", log_level="warning"))
            thread = threading.Thread(target=server.run)
            thread.start()
            context = multiprocessing.get_context("spawn")
            stop = context.Event()
            child = context.Process(target=worker, args=(root, dsn, stop))
            child.start()
            try:
                deadline = monotonic() + 15
                while not server.started and thread.is_alive() and monotonic() < deadline:
                    sleep(0.1)
                assert server.started
                env = dict(os.environ, GAMEUI_QA_PLAN_WARNINGS="1", GAMEUI_QA_FIXTURE="http://127.0.0.1:18187",
                           GAMEUI_QA_OUTPUT=os.environ.get("GAMEUI_QA_OUTPUT", str(ROOT / ".browser-qa" / "m2")))
                subprocess.run(["node", "frontend/tests/browser-m1.cjs"], env=env, cwd=ROOT, check=True, timeout=100)
            finally:
                server.should_exit = True
                stop.set()
                thread.join(10)
                child.join(10)
    finally:
        with psycopg.connect(base) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


if __name__ == "__main__":
    main()
