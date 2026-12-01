"""Account-wide budgets and reconciliation of individual provider attempts (CNY fen)."""
from fastapi import HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .auth import EMAIL
from .workflow import Conflict, QuotaUnavailable


class Quota(BaseModel):
    email: EMAIL
    limitFen: int = Field(strict=True, ge=0, le=100_000_000)
    previousFen: int = Field(strict=True, ge=0, le=100_000_000)


class Settlement(BaseModel):
    actualFen: int = Field(strict=True, ge=0, le=100_000_000)
    billLine: str = Field(min_length=1, max_length=160)


JOINS = """FROM gameui_costs c JOIN gameui_runs r ON r.id=c.run_id
           JOIN gameui_projects p ON p.id=r.project_id"""


def totals(db, owner):
    return db.execute("""SELECT COALESCE(sum(c.max_fen) FILTER (WHERE c.actual_fen IS NULL),0)::bigint AS held,
                         COALESCE(sum(c.actual_fen),0)::bigint AS spent """ + JOINS +
                      " WHERE p.owner_id=%s AND NOT c.fixture", (owner,)).fetchone()


def check_available(db, user, amount):
    used = totals(db, user["id"])
    if used["held"] + used["spent"] + amount > user["quota_fen"]:
        raise QuotaUnavailable()


def check_project_available(db, state, amount):
    if state["fixture"]:
        return
    # Serialize all spending and reconciliation for this owner across runs.
    user = db.execute("""SELECT u.id,u.quota_fen FROM gameui_users u JOIN gameui_projects p ON p.owner_id=u.id
                         WHERE p.id=%s FOR UPDATE OF u""", (state["project"],)).fetchone()
    if not user:
        raise Conflict("请先由管理员确认项目归属，再发起付费请求。")
    check_available(db, user, amount)


def reserve(db, state, attempt, provider, review_buffer=0):
    check_project_available(db, state, attempt["maxFen"] + review_buffer)
    model_attr = "image_model" if attempt["kind"] == "generation" else "vision_model"
    db.execute("""INSERT INTO gameui_costs(attempt_id,run_id,kind,asset,fixture,max_fen,outcome,provider_name,model_name)
                  VALUES(%s,%s,%s,%s,%s,%s,'submitted',%s,%s)""",
               (attempt["id"],state["id"],attempt["kind"],attempt["asset"],state["fixture"],attempt["maxFen"],
                getattr(provider,"name",None),getattr(provider,model_attr,None)))


def account_report(flow, *, owner=None, email=None, before=None):
    with flow.connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if owner is None:
            user = db.execute("SELECT id,email,quota_fen FROM gameui_users WHERE email=%s",(email.lower(),)).fetchone()
        else:
            user = db.execute("SELECT id,email,quota_fen FROM gameui_users WHERE id=%s",(owner,)).fetchone()
        if not user:
            raise HTTPException(404, "未找到账号。")
        used = totals(db,user["id"])
        rows = db.execute("""SELECT c.seq,c.attempt_id,c.run_id,r.state->>'name' AS screen,c.kind,c.asset,
                             c.fixture,c.max_fen,c.outcome,c.created,c.actual_fen,c.provider_request,c.bill_line,c.settled,
                             c.provider_name,c.model_name """
                          + JOINS + """ WHERE p.owner_id=%s AND (%s::bigint IS NULL OR c.seq<%s)
                          ORDER BY c.seq DESC LIMIT 26""", (user["id"],before,before)).fetchall()
        return {"email":user["email"],"limitFen":user["quota_fen"],"heldFen":used["held"],
                "spentFen":used["spent"],"availableFen":user["quota_fen"]-used["held"]-used["spent"],
                "entries":rows[:25],"next":rows[24]["seq"] if len(rows)>25 else None}


def change_quota(flow, settings):
    with flow.connect() as db:
        user = db.execute("SELECT id,quota_fen FROM gameui_users WHERE email=%s FOR UPDATE",
                          (settings.email.lower(),)).fetchone()
        if not user:
            raise HTTPException(404,"未找到账号。")
        if user["quota_fen"] != settings.limitFen:
            if user["quota_fen"] != settings.previousFen:
                raise Conflict("账号额度已变更，请刷新后再保存。")
            db.execute("UPDATE gameui_users SET quota_fen=%s WHERE id=%s",(settings.limitFen,user["id"]))
            db.execute("INSERT INTO gameui_quota_changes(user_id,old_fen,new_fen) VALUES(%s,%s,%s)",
                       (user["id"],user["quota_fen"],settings.limitFen))
    return {"limitFen":settings.limitFen}


def reconcile(flow, attempt_id, settlement):
    line = settlement.billLine.strip()
    if not line:
        raise HTTPException(422, "请输入供应商账单行的唯一编号。")
    with flow.connect() as db:
        entry = db.execute("SELECT run_id FROM gameui_costs WHERE attempt_id=%s",(attempt_id,)).fetchone()
    if not entry:
        raise HTTPException(404, "未找到调用记录。")
    run = entry["run_id"]
    with flow.guard(run):
        db = flow.context.db
        state = flow.get(run)
        db.execute("""SELECT u.id FROM gameui_users u JOIN gameui_projects p ON p.owner_id=u.id
                      WHERE p.id=%s FOR UPDATE OF u""",(state["project"],))
        cost = db.execute("SELECT * FROM gameui_costs WHERE attempt_id=%s FOR UPDATE",(attempt_id,)).fetchone()
        if cost["fixture"] or cost["outcome"] == "submitted":
            raise Conflict("测试记录或执行中的调用无法结算。")
        if cost["actual_fen"] is not None:
            if cost["actual_fen"] != settlement.actualFen or cost["bill_line"] != line:
                raise Conflict("该调用已有不同的结算记录。")
            return {"actualFen":cost["actual_fen"]}
        try:
            db.execute("UPDATE gameui_costs SET actual_fen=%s,bill_line=%s,settled=now() WHERE attempt_id=%s",
                       (settlement.actualFen,line,attempt_id))
        except UniqueViolation as error:
            raise Conflict("该账单行已经用于其他调用。") from error
        state["reserved"] += settlement.actualFen - cost["max_fen"]
        # Notify open workspaces without re-dispatching this run or recomputing its model estimate.
        flow.append_event(state, f"供应商账单已核对，本次实际费用为 {settlement.actualFen} 分。")
        db.execute("UPDATE gameui_runs SET state=%s WHERE id=%s",(Jsonb(state),run))
        return {"actualFen":settlement.actualFen}
