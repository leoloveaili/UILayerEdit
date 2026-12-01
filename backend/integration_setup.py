"""Create a dedicated account and project for an integration installation."""
import argparse
import os
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .auth import EMAIL
from .pg_workflow import PgWorkflow


def provision(flow, email, name, quota_fen=None):
    with flow.guard(f"integration-setup:{email}"):
        db = flow.context.db
        user = db.execute("SELECT id,quota_fen FROM gameui_users WHERE email=%s FOR UPDATE", (email,)).fetchone()
        if user is None:
            user = db.execute("INSERT INTO gameui_users(email) VALUES(%s) RETURNING id,quota_fen", (email,)).fetchone()
        if quota_fen is not None and quota_fen != user["quota_fen"]:
            db.execute("UPDATE gameui_users SET quota_fen=%s WHERE id=%s", (quota_fen, user["id"]))
            db.execute("INSERT INTO gameui_quota_changes(user_id,old_fen,new_fen) VALUES(%s,%s,%s)",
                       (user["id"], user["quota_fen"], quota_fen))
        project = db.execute("""SELECT id FROM gameui_projects WHERE owner_id=%s AND name=%s
                                ORDER BY id LIMIT 1""", (user["id"], name)).fetchone()
        return project["id"] if project else flow.create_project(name, user["id"])["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--project-name", default="Game UI Integration")
    parser.add_argument("--quota-fen", type=int)
    args = parser.parse_args()
    email, name = args.email.strip().lower(), args.project_name.strip()
    try:
        TypeAdapter(EMAIL).validate_python(email)
    except ValidationError:
        parser.error("Provide a valid email.")
    if (not 1 <= len(name) <= 100
            or (args.quota_fen is not None and not 0 <= args.quota_fen <= 100_000_000)):
        parser.error("Provide a valid email, project name and quota in fen.")
    dsn = os.getenv("GAMEUI_DATABASE_URL")
    if not dsn:
        parser.error("Set GAMEUI_DATABASE_URL first.")
    flow = PgWorkflow(Path(os.getenv("GAMEUI_DATA_DIR", "storage-m2")), None, dsn)
    print(provision(flow, email, name, args.quota_fen))


if __name__ == "__main__":
    main()
