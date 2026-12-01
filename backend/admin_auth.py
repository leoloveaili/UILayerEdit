"""Password sign-in for the local operator console."""
import os
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from .auth import digest, hash_password, limit_auth, password_matches


COOKIE = "gameui_admin_session"
COOKIE_PATH = "/api/admin"
SESSION_SECONDS = 8 * 3600
USERNAME = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]


class AdminLogin(BaseModel):
    username: USERNAME
    password: SecretStr = Field(min_length=1, max_length=256)


class AdminChange(BaseModel):
    username: USERNAME
    currentPassword: SecretStr = Field(min_length=1, max_length=256)
    newPassword: SecretStr | None = Field(default=None, min_length=12, max_length=256)


def initialize_account(flow):
    password = os.getenv("GAMEUI_ADMIN_BOOTSTRAP_PASSWORD", "")
    if not password:
        return
    if not 12 <= len(password) <= 256:
        raise ValueError("GAMEUI_ADMIN_BOOTSTRAP_PASSWORD must be 12 to 256 characters.")
    with flow.connect() as db:
        if not db.execute("SELECT 1 FROM gameui_admin_account WHERE id=1").fetchone():
            db.execute("""INSERT INTO gameui_admin_account(id,username,password_hash) VALUES(1,%s,%s)
                          ON CONFLICT(id) DO NOTHING""", ("admin", hash_password(password)))


def session_account(db, request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        return None
    return db.execute("""SELECT a.username FROM gameui_admin_sessions s CROSS JOIN gameui_admin_account a
                         WHERE a.id=1 AND s.token_digest=%s AND s.expires>now()""", (digest(token),)).fetchone()


def admin_session(flow, request):
    if not request.cookies.get(COOKIE):
        return None
    with flow.connect() as db:
        return session_account(db, request)


def issue_session(db, request, response, username):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM gameui_admin_sessions WHERE expires<=now() OR token_digest=%s",
               (digest(request.cookies.get(COOKIE, "")),))
    db.execute("INSERT INTO gameui_admin_sessions VALUES(%s,now()+%s*interval '1 second')",
               (digest(token), SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                        secure=request.url.scheme=="https", path=COOKIE_PATH)
    return {"admin": {"username": username}}


def admin_auth_router(flow):
    initialize_account(flow)
    router = APIRouter(prefix="/api/admin/auth")

    def limit(request: Request):
        limit_auth(flow, request, prefix="admin:", maximum=12)

    @router.get("/session")
    def session(request: Request):
        return {"admin": admin_session(flow, request)}

    @router.post("/login", dependencies=[Depends(limit)])
    def login(body: AdminLogin, request: Request, response: Response):
        with flow.connect() as db:
            account = db.execute("SELECT username,password_hash FROM gameui_admin_account WHERE id=1 FOR SHARE").fetchone()
            valid = password_matches(body.password.get_secret_value(), account["password_hash"] if account else None)
            if not valid or account["username"] != body.username:
                raise HTTPException(401, "管理员账号或密码有误。")
            return issue_session(db, request, response, account["username"])

    @router.put("/credentials", dependencies=[Depends(limit)])
    def change(body: AdminChange, request: Request, response: Response):
        with flow.connect() as db:
            account = db.execute("SELECT password_hash FROM gameui_admin_account WHERE id=1 FOR UPDATE").fetchone()
            if not session_account(db, request):
                raise HTTPException(401, "请先登录管理员后台。")
            if not password_matches(body.currentPassword.get_secret_value(), account["password_hash"]):
                raise HTTPException(403, "当前密码有误。")
            password = (hash_password(body.newPassword.get_secret_value()) if body.newPassword is not None
                        else account["password_hash"])
            db.execute("UPDATE gameui_admin_account SET username=%s,password_hash=%s WHERE id=1",
                       (body.username, password))
            db.execute("DELETE FROM gameui_admin_sessions")
            return issue_session(db, request, response, body.username)

    @router.post("/logout")
    def logout(request: Request, response: Response):
        with flow.connect() as db:
            db.execute("DELETE FROM gameui_admin_sessions WHERE token_digest=%s",
                       (digest(request.cookies.get(COOKIE, "")),))
        response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict",
                               secure=request.url.scheme=="https")
        return {"signedOut": True}

    return router
