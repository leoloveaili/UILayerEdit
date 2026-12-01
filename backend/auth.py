"""Personal workspaces and revocable, server-side browser sessions."""
import hashlib
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr


COOKIE = "gameui_session"
SESSION_SECONDS = 7 * 86400
ROUNDS = 600_000
EMAIL = Annotated[str, Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]


class Credentials(BaseModel):
    email: EMAIL
    password: SecretStr = Field(min_length=1, max_length=256)


class Recovery(Credentials):
    code: SecretStr = Field(min_length=1, max_length=128)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def encode_password(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), rounds).hex()


def hash_password(value):
    salt = secrets.token_hex(16)
    return f"{ROUNDS}:{salt}:{encode_password(value, salt, ROUNDS)}"


def password_matches(value, stored):
    rounds, salt, expected = (stored or f"{ROUNDS}:{'00'*16}:{'00'*32}").split(":")
    actual = encode_password(value, salt, int(rounds))
    return secrets.compare_digest(actual, expected) and stored is not None


def new_password(value):
    if len(value) < 10:
        raise HTTPException(422, "密码至少需要 10 个字符。")
    return hash_password(value)


def limit_auth(flow, request, *, prefix="", maximum=30):
    key = digest(prefix + (request.client.host if request.client else "local"))
    with flow.connect() as db:
        db.execute("DELETE FROM gameui_auth_limits WHERE until_at<=now()")
        row = db.execute("""INSERT INTO gameui_auth_limits VALUES(%s,1,now()+interval '1 minute')
                            ON CONFLICT(client_key) DO UPDATE SET attempts=gameui_auth_limits.attempts+1
                            RETURNING attempts""", (key,)).fetchone()
    if row["attempts"] > maximum:
        raise HTTPException(429, "操作频繁，请稍后重试。", headers={"Retry-After":"60"})


def session_user(flow, request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        return None
    with flow.connect() as db:
        return db.execute("""SELECT u.id,u.email FROM gameui_sessions s JOIN gameui_users u ON u.id=s.user_id
                             WHERE s.token_digest=%s AND s.expires>now()""", (digest(token),)).fetchone()


def project_access(flow, request):
    user = session_user(flow, request)
    if not user:
        raise HTTPException(401, "请先登录。")
    path = request.path_params
    with flow.connect() as db:
        if "run" in path:
            allowed = db.execute("""SELECT 1 FROM gameui_runs r JOIN gameui_projects p ON p.id=r.project_id
                                    WHERE r.id=%s AND p.owner_id=%s""", (path["run"], user["id"])).fetchone()
        elif "project" in path:
            allowed = db.execute("SELECT 1 FROM gameui_projects WHERE id=%s AND owner_id=%s",
                                 (path["project"], user["id"])).fetchone()
        else:
            return user
    if not allowed:
        raise HTTPException(404, "未找到该资源。")
    return user


def authorized_events(flow, run, request, cursor):
    # Read the replay window and validate the live session in the same snapshot.
    with flow.connect() as db:
        row = db.execute("""SELECT ARRAY(SELECT e.value FROM jsonb_array_elements(r.state->'events') AS e
                                         WHERE (e.value->>'id')::bigint>%s ORDER BY (e.value->>'id')::bigint) AS events
                            FROM gameui_runs r JOIN gameui_projects p ON p.id=r.project_id
                            JOIN gameui_sessions s ON s.user_id=p.owner_id
                            WHERE r.id=%s AND s.token_digest=%s AND s.expires>now()""",
                         (cursor, run, digest(request.cookies.get(COOKIE, "")))).fetchone()
        return row["events"] if row else None


def issue_session(db, request, response, user):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM gameui_sessions WHERE expires<=now() OR token_digest=%s",
               (digest(request.cookies.get(COOKIE, "")),))
    db.execute("""INSERT INTO gameui_sessions(token_digest,user_id,expires)
                  VALUES(%s,%s,now()+%s*interval '1 second')""", (digest(token), user["id"], SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/api")
    return {"id": user["id"], "email": user["email"]}


def auth_router(flow):
    router = APIRouter(prefix="/api/auth")

    def limit(request: Request):
        limit_auth(flow, request)

    guarded = [Depends(limit)]

    @router.get("/session")
    def session(request: Request):
        return {"required": True, "user": session_user(flow, request)}

    @router.post("/register", status_code=201, dependencies=guarded)
    def register(body: Credentials, request: Request, response: Response):
        password = new_password(body.password.get_secret_value())
        with flow.connect() as db:
            user = db.execute("""INSERT INTO gameui_users(email,password_hash) VALUES(%s,%s)
                                 ON CONFLICT DO NOTHING RETURNING id,email""", (body.email.lower(), password)).fetchone()
            if not user:
                raise HTTPException(409, "无法创建账号，请检查输入或联系管理员。")
            return issue_session(db, request, response, user)

    @router.post("/login", dependencies=guarded)
    def login(body: Credentials, request: Request, response: Response):
        with flow.connect() as db:
            row = db.execute("SELECT id,email,password_hash FROM gameui_users WHERE email=%s FOR UPDATE",
                             (body.email.lower(),)).fetchone()
            stored = row["password_hash"] if row else None
            if not password_matches(body.password.get_secret_value(), stored):
                raise HTTPException(401, "邮箱或密码有误。")
            return issue_session(db, request, response, row)

    @router.post("/recover", dependencies=guarded)
    def recover(body: Recovery, request: Request, response: Response):
        password = new_password(body.password.get_secret_value())
        with flow.connect() as db:
            user = db.execute("""UPDATE gameui_users SET password_hash=%s,recovery_digest=NULL,recovery_until=NULL
                                 WHERE email=%s AND recovery_digest=%s AND recovery_until>now() RETURNING id,email""",
                              (password, body.email.lower(), digest(body.code.get_secret_value()))).fetchone()
            if not user:
                raise HTTPException(400, "邮箱或一次性凭证无效。")
            db.execute("DELETE FROM gameui_sessions WHERE user_id=%s", (user["id"],))
            return issue_session(db, request, response, user)

    @router.post("/logout")
    def logout(request: Request, response: Response):
        with flow.connect() as db:
            db.execute("DELETE FROM gameui_sessions WHERE token_digest=%s", (digest(request.cookies.get(COOKIE, "")),))
        response.delete_cookie(COOKIE, path="/api", httponly=True, samesite="strict", secure=request.url.scheme=="https")
        return {"signedOut": True}

    return router
