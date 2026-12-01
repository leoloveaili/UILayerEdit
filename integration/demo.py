"""Start the real integration API and Worker with an offline test provider."""
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from uuid import uuid4

from PIL import Image, ImageDraw
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import uvicorn

from backend.app import create_app
from backend.integration_setup import provision
from backend.pg_workflow import PgWorkflow
from backend.providers import Output, VisualReview
from backend.worker import work_once


class OfflineFixture:
    fixture = True
    name = "integration-test-fixture"
    image_model = "offline-fixture"
    analysis_cost, image_cost, review_cost = 1, 1, 1

    def analyze(self, source, prompt):
        with Image.open(source) as image:
            width, height = image.size
        box = [0, 0, min(width, 100), min(height, 100)]
        item = {"id": "sample_icon", "label": "测试图标", "category": "UI_Icon", "splitLevel": "L2",
                "sourceRegion": box, "description": "离线流程测试素材"}
        return {"assets": [item], "layers": [{"asset": item["id"], "box": box, "section": "Fixture"}]}

    def generate(self, reference, prompt, opaque):
        icon = Image.new("RGBA", (80, 80))
        ImageDraw.Draw(icon).ellipse((10, 10, 70, 70), fill="#7768ce")
        output = BytesIO()
        icon.save(output, "PNG")
        return Output(output.getvalue(), "fixture/integration/icon")

    def review(self, *args):
        return VisualReview(80, "离线测试分数")


def main():
    base = os.environ["GAMEUI_DATABASE_URL"]
    if len(os.getenv("GAMEUI_INTEGRATION_TOKEN", "")) < 32:
        raise SystemExit("Set a temporary GAMEUI_INTEGRATION_TOKEN.")
    if os.getenv("GAMEUI_S3_BUCKET"):
        raise SystemExit("Run the offline demo with the bundled local storage.")
    schema = "gameui_demo_" + uuid4().hex
    with psycopg.connect(base) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            provider = OfflineFixture()
            dsn = make_conninfo(base, options="-csearch_path=" + schema)
            flow = PgWorkflow(root, provider, dsn)
            os.environ["GAMEUI_INTEGRATION_PROJECT"] = provision(flow, "fixture@example.invalid", "Integration demo")
            stop = Event()

            def consume():
                while not stop.is_set():
                    if not work_once(flow, "integration-fixture"):
                        stop.wait(0.2)

            worker = Thread(target=consume)
            worker.start()
            try:
                uvicorn.run(create_app(root, provider, database_url=dsn, headless=True), host="0.0.0.0", port=8000)
            finally:
                stop.set()
                worker.join()
    finally:
        with psycopg.connect(base) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


if __name__ == "__main__":
    main()
