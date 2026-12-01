"""Versioned server-to-server interface for the screenshot production workflow."""
import hashlib
import hmac
import json
import os
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query, UploadFile
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .billing import check_available
from .contract import IMAGE_LIMIT, SCREEN_ASSET_LIMIT, SCREEN_LAYER_LIMIT, ScreenPlan, normalized_image

PREFIX = "/integration/v1"
VERSION = "1.0.0"
RunId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
AssetId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
Revision = Annotated[int, Query(ge=1)]
Format = Literal["png", "standard", "unity", "manifest", "preview"]
bearer = HTTPBearer(auto_error=False, scheme_name="IntegrationToken")
BINARY_FILE = {"schema": {"type": "string", "format": "binary"}}


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    detail: ErrorDetail


class Receipt(BaseModel):
    runId: RunId


class Approval(BaseModel):
    planVersion: int = Field(ge=0)
    excluded: list[AssetId] = Field(default_factory=list, max_length=SCREEN_ASSET_LIMIT)
    excludedLayers: list[AssetId] = Field(default_factory=list, max_length=SCREEN_LAYER_LIMIT)


class Review(BaseModel):
    revision: int = Field(ge=1)


class Progress(BaseModel):
    planned: int
    published: int


class AssetResult(BaseModel):
    id: AssetId
    label: str
    category: str
    version: int
    similarity: int | None = None
    downloadUrl: str


class RunResult(Receipt):
    status: str
    fixture: bool
    phase: str | None = None
    planVersion: int | None = None
    skillRevision: int = 0
    revision: int
    progress: Progress
    plan: ScreenPlan | None = None
    assets: list[AssetResult]
    assetPhases: dict[str, str]
    warnings: list[dict]
    failures: dict[str, str]
    issue: dict | None = None
    lastEvent: dict | None = None
    screenReview: dict | None = None
    unknownCalls: list[dict]
    reservedFen: int
    productionEstimateFen: int | None = None


def error(status, code, message):
    return HTTPException(status, detail={"code": code, "message": message})


def integration_schema(routes):
    return get_openapi(title="Game UI Split Integration", version=VERSION, routes=routes)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def run_view(state):
    root = f"{PREFIX}/runs/{state['id']}"
    assets = [AssetResult.model_validate({**item, "downloadUrl": f"{root}/assets/{key}.png"})
              for key, item in state["assets"].items()]
    review = state.get("screenReview")
    return {
        "runId": state["id"], "status": state["status"], "fixture": state["fixture"],
        "phase": state.get("analysisPhase") if state["status"] == "analyzing" else None,
        "planVersion": state.get("planVersion", 0) if state.get("plan") else None, "skillRevision": state.get("skillRevision", 0),
        "revision": state["revision"], "progress": {"planned": state["planned"], "published": len(assets)},
        "plan": state.get("plan"), "assets": assets, "assetPhases": state.get("assetPhases", {}),
        "warnings": state.get("analysisWarnings", []), "failures": state["failures"], "issue": state.get("analysisIssue"),
        "lastEvent": state["events"][-1] if state["events"] else None,
        "screenReview": {key: review[key] for key in ("status", "revision")} if review else None,
        "unknownCalls": [{key: call.get(key) for key in ("id", "kind", "asset", "requestId", "maxFen")}
                         for call in state["attempts"] if call["state"] == "uncertain"],
        "reservedFen": state["reserved"], "productionEstimateFen": state.get("estimated"),
    }


def integration_router(workflow, active_flow):
    router = APIRouter(prefix=PREFIX, tags=["Game UI integration"],
                       responses={code: {"model": ErrorResponse} for code in (401, 404, 409, 413, 422, 503)})

    def project_access(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        token = os.getenv("GAMEUI_INTEGRATION_TOKEN", "")
        project = os.getenv("GAMEUI_INTEGRATION_PROJECT", "")
        if len(token) < 32 or not re.fullmatch(r"[a-f0-9]{32}", project):
            raise error(503, "integration_unavailable", "外部接入尚未配置。")
        if not credentials or not hmac.compare_digest(credentials.credentials.encode(), token.encode()):
            exc = error(401, "invalid_token", "请输入有效的服务端令牌。")
            exc.headers = {"WWW-Authenticate": "Bearer"}
            raise exc
        with workflow.connect() as db:
            account = db.execute("""SELECT p.id, u.id AS owner, u.quota_fen FROM gameui_projects p
                                     JOIN gameui_users u ON p.owner_id=u.id WHERE p.id=%s""", (project,)).fetchone()
        if not account:
            raise error(503, "project_unavailable", "接入项目或所属账号不存在。")
        return account

    def require_run(run, account, flow=workflow):
        with flow.connection() as db:
            row = db.execute("""SELECT run_id, approval_hash FROM gameui_integration_runs
                                WHERE project_id=%s AND run_id=%s""", (account["id"], run)).fetchone()
        if not row:
            raise error(404, "run_not_found", "未找到该接入任务。")
        return row

    @router.post("/runs", status_code=202, response_model=Receipt, operation_id="start_split")
    def submit(image: UploadFile, name: Annotated[str, Form(min_length=1, max_length=100)],
               key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_.:-]{1,128}$")],
               notes: Annotated[str, Form(max_length=200)] = "",
               account=Depends(project_access), flow=Depends(active_flow)):
        if not name.strip():
            raise error(422, "invalid_name", "请输入界面名称。")
        raw = image.file.read(IMAGE_LIMIT + 1)
        if len(raw) > IMAGE_LIMIT:
            raise error(413, "image_too_large", "图片超过 16 MB。")
        digest = fingerprint([name.strip(), notes, hashlib.sha256(raw).hexdigest()])
        project = account["id"]
        with flow.guard(f"integration:{project}:{key}"):
            db = flow.context.db
            row = db.execute("""SELECT run_id, request_hash FROM gameui_integration_runs
                                WHERE project_id=%s AND request_key=%s""", (project, key)).fetchone()
            if row:
                if row["request_hash"] != digest:
                    raise error(409, "idempotency_conflict", "该幂等键已用于另一份提交。")
                return {"runId": row["run_id"]}
            if not flow.provider:
                raise error(503, "provider_unavailable", "视觉模型尚未配置。")
            if not flow.provider.fixture:
                user = db.execute("SELECT id,quota_fen FROM gameui_users WHERE id=%s", (account["owner"],)).fetchone()
                check_available(db, user, flow.provider.analysis_cost)
            try:
                data, size = normalized_image(raw)
            except ValueError as exc:
                raise error(422, "invalid_image", str(exc)) from None
            run = flow.create(project, name.strip(), notes, "professional", None, data, size)
            db.execute("""INSERT INTO gameui_integration_runs(project_id, request_key, request_hash, run_id)
                          VALUES(%s,%s,%s,%s)""", (project, key, digest, run))
            return {"runId": run}

    @router.get("/runs/{run}", response_model=RunResult, response_model_exclude_none=True, operation_id="get_split")
    def status(run: RunId, account=Depends(project_access)):
        require_run(run, account)
        return run_view(workflow.get(run))

    @router.post("/runs/{run}/approve", status_code=202, response_model=Receipt, operation_id="approve_split")
    def approve(run: RunId, body: Approval, account=Depends(project_access), flow=Depends(active_flow)):
        exclusions, layers = sorted(set(body.excluded)), sorted(set(body.excludedLayers))
        digest = fingerprint([body.planVersion, exclusions, layers])
        with flow.guard(run):
            row = require_run(run, account, flow)
            if row["approval_hash"]:
                if row["approval_hash"] != digest:
                    raise error(409, "approval_conflict", "任务已按另一份计划确认。")
                return {"runId": run}
            if not flow.provider:
                raise error(503, "provider_unavailable", "生图模型尚未配置。")
            flow.approve(run, excluded=exclusions, excluded_layers=layers, plan_version=body.planVersion)
            flow.context.db.execute("UPDATE gameui_integration_runs SET approval_hash=%s WHERE run_id=%s", (digest, run))
        return {"runId": run}

    @router.post("/runs/{run}/review", response_model=Review, operation_id="review_split")
    def review(run: RunId, body: Review, account=Depends(project_access)):
        require_run(run, account)
        workflow.approve_screen(run, body.revision, account["owner"])
        return body

    @router.get("/runs/{run}/assets/{asset}.png", response_class=FileResponse, operation_id="download_asset",
                responses={200: {"content": {"image/png": BINARY_FILE}}})
    def asset_png(run: RunId, asset: AssetId, account=Depends(project_access)):
        require_run(run, account)
        item = workflow.get(run)["assets"].get(asset)
        if not item:
            raise error(404, "asset_not_published", "该素材尚未发布。")
        return FileResponse(workflow.artifact(run, item["master"]), filename=f"{asset}.png", media_type="image/png")

    @router.get("/runs/{run}/delivery", response_class=FileResponse, operation_id="download_split",
                responses={200: {"content": {"application/zip": BINARY_FILE, "image/png": BINARY_FILE,
                                             "application/json": {"schema": {"type": "object"}}},
                                 "headers": {"X-GameUI-Revision": {"schema": {"type": "integer"}},
                                             "X-GameUI-Review-State": {"schema": {"enum": ["draft", "reviewed"]}}}}})
    def delivery(run: RunId, revision: Revision, format: Format = "standard", account=Depends(project_access)):
        require_run(run, account)
        state = workflow.get(run)
        if revision > state["revision"]:
            raise error(404, "revision_not_found", "该交付版本尚未发布。")
        review = state.get("screenReview") or {}
        reviewed = (review.get("revision") == revision and review.get("status") == "approved"
                    or bool(state.get("versionHistory", {}).get(str(revision), {}).get("reviewedAt")))
        stage = "reviewed" if reviewed else "draft"
        if format == "preview":
            path, suffix, kind = workflow.preview_artifact(run, revision), "preview.png", "image/png"
        else:
            path = workflow.export(run, format, revision=revision)
            suffix, kind = ("manifest.json", "application/json") if format == "manifest" else (format + ".zip", "application/zip")
        label = "test-fixture" if state["fixture"] else "game-ui"
        return FileResponse(path, filename=f"{label}-{stage}-{run[:8]}-r{revision}-{suffix}", media_type=kind,
                            headers={"X-GameUI-Revision": str(revision), "X-GameUI-Review-State": stage})

    @router.get("/openapi.json", include_in_schema=False)
    def schema():
        return integration_schema(router.routes)

    return router
