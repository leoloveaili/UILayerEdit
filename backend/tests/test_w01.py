from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.app import create_app
from backend.providers import Output, OutcomeUnknown, VisualReview

ROOT = Path(__file__).resolve().parents[2]
PHOTO = ROOT / "backend/tests/fixtures/demo-inventory.png"

def png():
    buffer = BytesIO()
    image = Image.new("RGBA", (90, 90))
    ImageDraw.Draw(image).ellipse((13, 15, 75, 74), fill="#7261cf")
    image.save(buffer, format="PNG")
    return buffer.getvalue()

class Fixture:
    name = "test fixture"
    image_model = "fixture model"
    analysis_cost = 2
    image_cost = 3
    review_cost = 1
    fixture = True
    fail = False
    calls = 0

    def analyze(self, path, prompt):
        assert path.is_file() and "L0" in prompt
        return {"assets": [{
            "id": "gem", "label": "蓝色宝石", "category": "Item", "splitLevel": "L1",
            "sourceRegion": [900, 400, 80, 80], "description": "蓝色水晶", "opaque": False
        }], "layers": [
            {"instanceId": "gem_one", "asset": "gem", "box": [900, 400, 80, 80], "section": "道具栏"},
            {"instanceId": "gem_two", "asset": "gem", "box": [1000, 400, 80, 80], "section": "道具栏"},
            {"instanceId": "amount", "key": "gem.amount", "text": "3", "fontSize": 18,
             "box": [955, 454, 20, 20], "section": "道具栏"}
        ]}

    def generate(self, image, prompt, opaque):
        self.calls += 1
        if self.fail:
            raise OutcomeUnknown("test timeout")
        return Output(png(), f"fixture/{self.calls}")

    def review(self, reference, candidate, description, opaque):
        return VisualReview(78, "测试素材")

@pytest.fixture
def setup(tmp_path):
    provider = Fixture()
    with TestClient(create_app(tmp_path, provider, synchronous=True)) as client:
        project = client.post("/api/projects", json={"name": "背包验证"}).json()["id"]
        yield client, project, provider

def create(client, project, **kwargs):
    return client.post(f"/api/projects/{project}/runs", data={"name": "背包", "mode": "professional",
                       "budget": "12", **kwargs}, files={"image": ("sample.png", PHOTO.read_bytes(), "image/png")})

def test_pack_contract_and_single_asset_revision(setup):
    c, p, provider = setup
    r = create(c, p)
    assert r.status_code == 202
    run = r.json()["id"]
    state = c.get(f"/api/runs/{run}").json()
    assert state["status"] == "awaiting_confirmation" and provider.calls == 0
    assert state["fixture"] and state["planned"] == 1 and len(state["plan"]["layers"]) == 3
    original_review = provider.review

    def review(reference, candidate, description, opaque):
        assert "蓝色宝石" in description and "Item" in description
        return original_review(reference, candidate, description, opaque)

    provider.review = review
    assert c.post(f"/api/runs/{run}/approve", json={"budget": 12}).status_code == 202
    state = c.get(f"/api/runs/{run}").json()
    assert state["status"] == "completed" and state["completed"] == 1
    first = c.get(f"/api/runs/{run}/export?format=unity")
    with ZipFile(BytesIO(first.content)) as archive:
        doc = json.loads(archive.read("manifest.json"))
        assert doc["schemaVersion"] == 2 and len(doc["layers"]) == 3
        assert doc["assets"][0]["generation"]["provider"] == "test fixture"
        assert "Unity/Assets/Editor/LayeredUgui/LayeredUiImporter.cs" in archive.namelist()
        assert "Unity/Assets/Editor/LayeredUgui/LayeredUgui.Editor.asmdef" in archive.namelist()
        assert "Unity/Assets/Editor/LayeredUguiSetup.cs" in archive.namelist()
        asm = json.loads(archive.read("Unity/Assets/Editor/LayeredUgui/LayeredUgui.Editor.asmdef"))
        assert asm["defineConstraints"] == ["GAMEUI_HAS_UGUI", "GAMEUI_TMP_BUNDLED || GAMEUI_TMP_PACKAGE"]
        assert asm["references"] == ["UnityEngine.UI", "Unity.TextMeshPro"]
        assert archive.read("Unity/Assets/LayeredUgui/Fonts/NotoSerifSC-Regular.otf")[:4] == b"OTTO"
        assert "Unity/Assets/LayeredUgui/Fonts/OFL-NotoSerifSC.txt" in archive.namelist()
        assert doc["layoutProfile"] == "screen-measurements-v1"
        assert "source.png" in archive.namelist()
    assert c.post(f"/api/runs/{run}/assets/gem/regenerate", json={"notes": "晶面更清晰"}).status_code == 202
    assert c.get(f"/api/runs/{run}").json()["assets"]["gem"]["version"] == 2
    assert provider.calls == 2

@pytest.mark.parametrize("score", [49, 50])
def test_similarity_score_controls_publication_and_marks_unchanged_png(setup, score):
    from hashlib import sha256
    from backend.providers import VisualReview

    client, project, provider = setup
    provider.review = lambda *_: VisualReview(score, "保留了主要轮廓，材质有差异。")
    run = create(client, project).json()["id"]
    root = f"/api/runs/{run}"
    assert client.post(root + "/approve", json={}).status_code == 202
    state = client.get(root).json()
    if score == 50:
        assert state["completed"] == 1
        assert state["assets"]["gem"]["similarity"] == 50
        path = root + "/assets/gem.png?asset_version=1"
        manifest = client.get(root + "/export?format=manifest").json()
        row = manifest["assets"][0]
        assert row["quality"]["similarity"] == score
        assert row["sha256"] == sha256(png()).hexdigest()
    else:
        assert state["completed"] == 0
        assert "49%" in state["failures"]["gem"]
        candidate = state["reviewCandidates"]["gem"]
        assert candidate["similarity"] == 49 and "file" not in candidate
        path = root + "/assets/gem.png?candidate=" + candidate["id"]
    original = client.get(path)
    marked = client.get(path + "&marked=true&download=true")
    assert original.status_code == marked.status_code == 200
    assert original.content == png()
    assert marked.content != original.content
    with Image.open(BytesIO(marked.content)) as image, Image.open(BytesIO(original.content)) as unmarked:
        assert image.info["Similarity"] == str(score)
        assert image.getpixel((0, 0)) == unmarked.getpixel((0, 0))
        assert image.getpixel((78, 78)) != unmarked.getpixel((78, 78))


def test_unknown_keeps_active_and_prevents_blind_resend(setup):
    c, p, provider = setup
    run = create(c, p).json()["id"]
    c.post(f"/api/runs/{run}/approve", json={"budget": 12})
    provider.fail = True
    c.post(f"/api/runs/{run}/assets/gem/regenerate", json={"notes": "更冷的蓝色"})
    state = c.get(f"/api/runs/{run}").json()
    assert state["status"] == "uncertain" and state["assets"]["gem"]["version"] == 1
    assert c.post(f"/api/runs/{run}/assets/gem/regenerate", json={}).status_code == 409
    assert provider.calls == 2
    assert c.get(f"/api/runs/{run}/export").status_code == 200

def test_excluding_all_assets_is_rejected_and_bad_image_is_rejected(setup):
    c, p, provider = setup
    bad = c.post(f"/api/projects/{p}/runs", data={"name": "无效", "budget": "2"},
                 files={"image": ("bad.png", b"not an image", "image/png")})
    assert bad.status_code == 422
    run = create(c, p, budget="2").json()["id"]
    assert c.post(f"/api/runs/{run}/approve", json={"excluded": ["gem"]}).status_code == 409
    assert provider.calls == 0

def test_unconfigured_service_records_truth(tmp_path):
    with TestClient(create_app(tmp_path, None, synchronous=True)) as c:
        p = c.post("/api/projects", json={"name":"本地"}).json()["id"]
        run = create(c,p).json()["id"]
        state = c.get(f"/api/runs/{run}").json()
        assert state["status"] == "unavailable" and state["completed"] == 0
        assert c.get(f"/api/runs/{run}/source").status_code == 200
        assert c.get(f"/api/runs/{run}/export").status_code == 409

def test_replacement_is_not_claimed_as_generated(setup):
    c, p, provider = setup
    run = create(c, p).json()["id"]
    c.post(f"/api/runs/{run}/approve", json={"budget": 12})
    reference = c.get(f"/api/runs/{run}/assets/gem/reference")
    assert Image.open(BytesIO(reference.content)).size == (80, 80)
    invalid = c.post(f"/api/runs/{run}/assets/gem/replace", files={"image": ("bad.png", b"x", "image/png")})
    assert invalid.status_code == 422
    assert c.get(f"/api/runs/{run}").json()["assets"]["gem"]["version"] == 1
    valid = c.post(f"/api/runs/{run}/assets/gem/replace", files={"image": ("replacement.png", png(), "image/png")})
    assert valid.status_code == 200 and valid.json()["assets"]["gem"]["version"] == 2
    doc = c.get(f"/api/runs/{run}/export?format=manifest").json()
    assert doc["assets"][0]["productionBatch"] == "uploaded"
    assert "generation" not in doc["assets"][0]
    assert provider.calls == 1

def test_cross_site_may_not_start_a_project(setup):
    c, _, _ = setup
    assert c.post("/api/projects", json={"name":"other"}, headers={"Origin":"https://example.com"}).status_code == 403


def test_normalized_plan_coordinates_scale_to_native_canvas():
    from backend.contract import PlanProblem, ScreenPlan, prompt_for_plan

    result = Fixture().analyze(PHOTO, "L0")
    result["coordinateSpace"] = "normalized_corners_1000"
    result["assets"][0]["sourceRegion"] = [500, 250, 750, 500]
    result["layers"][0]["box"] = [0, 0, 1000, 1000]
    result["layers"][1]["box"] = [640, 125, 641, 126]
    result["layers"][2]["box"] = [489, 200, 544, 215]
    plan = ScreenPlan.model_validate(result)
    plan.scale_normalized_boxes((2048, 1152))
    assert plan.assets[0].sourceRegion == (1024, 288, 512, 288)
    assert plan.layers[0].box == (0, 0, 2048, 1152)
    assert plan.layers[1].box == (1310, 144, 3, 2)
    plan.check_bounds((2048,1152))
    prompt = prompt_for_plan((2048,1152), "", screen=True, normalized=True)
    assert "normalized_corners_1000" in prompt and "right, bottom" in prompt
    result["layers"][1]["box"] = [640, 125, 1001, 126]
    with pytest.raises(PlanProblem) as invalid:
        ScreenPlan.model_validate(result).scale_normalized_boxes((2048, 1152))
    assert invalid.value.code == "normalized_box_out_of_bounds"


def test_project_assets_list_and_version_checked_batch(setup):
    client, project, provider = setup
    run = create(client, project).json()["id"]
    assert client.post(f"/api/runs/{run}/approve", json={"budget": 12}).status_code == 202
    library = f"/api/projects/{project}/assets"
    result = client.get(library)
    assert result.status_code == 200
    row, = result.json()
    assert row["id"] == "gem" and row["run"] == run and row["version"] == 1
    assert row["instances"] == 2 and row["category"] == "Item"
    assert "master" not in row and "generation" not in row
    choice = {"run":run,"asset":"gem","version":1}
    response = client.post(library + "/export", json={"assets":[choice,choice]})
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as archive:
        filename, = archive.namelist()
        assert filename.endswith("/gem-v1.png") and archive.read(filename) == png()
    other = client.post("/api/projects", json={"name":"其他项目"}).json()["id"]
    assert client.post(f"/api/projects/{other}/assets/export", json={"assets":[choice]}).status_code == 404
    assert client.post(f"/api/runs/{run}/assets/gem/regenerate", json={}).status_code == 202
    assert client.post(library + "/export", json={"assets":[choice]}).status_code == 409
    assert client.get(f"/api/runs/{run}/assets/gem.png?asset_version=1").status_code == 409
    assert client.get(library).json()[0]["version"] == 2


def test_screen_history_links_new_tasks_and_preserves_original_versions(setup):
    api, project, _ = setup
    root = f"/api/projects/{project}"
    first = create(api, project).json()["id"]
    namesake = create(api, project).json()["id"]
    linked = create(api, project, screen=first).json()["id"]
    assert api.post(f"/api/runs/{first}/approve", json={"budget":12}).status_code == 202
    export = f"/api/runs/{first}/versions/1/export?format=unity"
    old = api.get(export)
    assert old.status_code == 200
    assert api.post(f"/api/runs/{first}/assets/gem/regenerate",json={}).status_code == 202
    assert api.get(export).content == old.content
    versions = api.get(f"/api/runs/{first}/versions").json()
    assert [item["revision"] for item in versions] == [2,1]
    assert all(item["publishedAt"] and item["assets"] == 1 for item in versions)
    preview = api.get(f"/api/runs/{first}/versions/1/preview")
    assert preview.status_code == 200 and preview.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert api.get(f"/api/runs/{first}/versions/3/export").status_code == 404
    assert {s["id"] for s in api.get(root+"/screens").json()} == {first,namesake}
    records = api.get(root+"/screens/"+first).json()
    assert [row["id"] for row in records["runs"]] == [linked,first]
    assert records["originalRun"] == first and records["latest"]["id"] == linked
    assert api.post(f"/api/runs/{linked}/approve", json={"budget":12}).status_code == 202
    manifest = api.get(f"/api/runs/{linked}/versions/1/export?format=manifest").json()
    assert manifest["screenId"] == api.get(f"/api/runs/{first}/export?format=manifest").json()["screenId"]
    other = api.post("/api/projects", json={"name":"其他项目"}).json()["id"]
    assert create(api, other, screen=first).status_code == 404


def test_plan_merges_reused_art_and_splits_reference_regions_before_production(setup, monkeypatch):
    api, project, provider = setup
    analyze = provider.analyze
    def duplicate(path, prompt):
        data = analyze(path, prompt)
        data["assets"].append({**data["assets"][0], "id": "gem_copy", "label": "宝石重复项"})
        data["layers"][1]["asset"] = "gem_copy"
        return data
    monkeypatch.setattr(provider, "analyze", duplicate)

    run = create(api, project).json()["id"]
    path = f"/api/runs/{run}"
    edit = path + "/plan/edit"
    merge = {"version":0, "operation":"merge", "target":"gem", "sources":["gem_copy"]}
    merged = api.post(edit, json=merge)
    assert merged.status_code == 200
    state = merged.json()
    assert state["planVersion"] == 1 and state["estimated"] == 4
    assert [(row["asset"], row["box"]) for row in state["plan"]["layers"][:2]] == [
        ("gem",[900,400,80,80]), ("gem",[1000,400,80,80]),
    ]
    assert api.post(edit, json=merge).status_code == 409
    assert api.post(path+"/approve", json={"budget":12}).status_code == 409

    split = {"version":1, "operation":"split", "asset":"gem", "parts":[
        {"label":"左半宝石","sourceRegion":[900,400,40,80],"category":"Item","opaque":False},
        {"label":"右半高光","sourceRegion":[940,400,40,80],"category":"Effect","opaque":False},
    ]}
    invalid = {**split, "parts":[split["parts"][0], {**split["parts"][1], "sourceRegion":[960,400,100,80]}]}
    assert api.post(edit, json=invalid).status_code == 409
    changed = api.post(edit, json=split)
    assert changed.status_code == 200
    state = changed.json()
    assert state["planVersion"] == 2 and state["estimated"] == 8 and provider.calls == 0
    layers = state["plan"]["layers"]
    assert [row["box"] for row in layers[:4]] == [
        [900,400,40,80],[940,400,40,80],[1000,400,40,80],[1040,400,40,80],
    ]
    assert layers[-1]["key"] == "gem.amount"
    assert len({row["instanceId"] for row in layers}) == 5

    rejected = api.post(path+"/approve", json={"planVersion":2,"excluded":[asset["id"] for asset in state["plan"]["assets"]]})
    assert rejected.status_code == 409
    excluded = state["plan"]["assets"][1]["id"]
    approved = api.post(path+"/approve", json={"budget":6,"planVersion":2,"excluded":[excluded]})
    assert approved.status_code == 202 and provider.calls == 1
    manifest = api.get(path+"/export?format=manifest").json()
    assert len(manifest["assets"]) == 1 and len(manifest["layers"]) == 3
    assert manifest["assets"][0]["sourceRegion"] == [900,400,40,80]
    assert api.post(edit, json={**split,"version":2}).status_code == 409


def test_studio_recent_projects_uses_recent_task_activity(setup):
    api, first, _ = setup
    empty = api.post("/api/projects", json={"name":"A empty"}).json()["id"]
    later = api.post("/api/projects", json={"name":"Z newer"}).json()["id"]
    first_run = create(api, first).json()["id"]
    create(api, later)
    last_run = create(api, first).json()["id"]
    assert first_run != last_run
    rows = api.get("/api/studio/recent-projects").json()
    assert [row["id"] for row in rows] == [first, later, empty]
    assert rows[0]["sourceRun"] == last_run and rows[2]["sourceRun"] is None


@pytest.mark.parametrize(("width", "track_count", "expected_width"), [
    (350, 1, 478),
    (478, 1, 478),
    (350, 0, 350),
    (350, 2, 350),
])
def test_analyze_meter_fill_preserves_track_at_full_width(setup, width, track_count, expected_width):
    client, project, provider = setup
    reference = [401, 616, 350, 36]
    bar = {"category": "Bar", "splitLevel": "L1", "description": "HUD bar", "label": "能量条"}
    assets = [{**bar, "id": "fill", "sourceRegion": reference}]
    layers = []
    for index in range(track_count):
        track = f"track_{index}"
        assets.append({**bar, "id": track, "sourceRegion": [395, 612, 490, 44]})
        layers.append({"instanceId": track, "asset": track, "box": [395, 612, 490, 44]})
    layers.append({"instanceId": "energy_fill", "asset": "fill", "box": [401, 616, width, 36],
                   "role": "meterFill", "boxSpace": "sprite", "fraction": 0.72})
    provider.analyze = lambda path, prompt: {"assets": assets, "layers": layers}
    run = create(client, project).json()["id"]
    plan = client.get(f"/api/runs/{run}").json()["plan"]
    fill = plan["layers"][-1]
    assert fill["box"] == [401, 616, expected_width, 36]
    assert fill["fraction"] == 0.72
    if expected_width != width:
        assert fill["fit"] == "stretch"
    assert plan["assets"][0]["sourceRegion"] == reference


@pytest.mark.parametrize("missing", [False, True])
def test_analysis_response_recovers_plan_envelope_or_explains_missing_assets(setup, missing):
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    provider.analyze = lambda *_: {"summary": "only commentary"} if missing else {"plan": plan}
    run = create(client, project).json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert provider.calls == 0 and state["reserved"] == provider.analysis_cost
    assert state["events"][1]["message"] == "已发起截图分析，等待模型输出。"
    assert "正在校验资产计划" in state["events"][2]["message"]
    if missing:
        assert state["status"] == "failed" and state["plan"] is None
        assert "未返回完整的资产和图层清单" in state["events"][-1]["message"]
        assert client.get(f"/api/runs/{run}/source").status_code == 200
    else:
        assert state["status"] == "awaiting_confirmation" and state["planned"] == 1
        assert "1 项资产、3 条图层" in state["events"][-1]["message"]


def test_asset_steps_are_persisted_before_publication(setup):
    client, project, provider = setup
    run = create(client, project).json()["id"]
    review = provider.review

    def inspect_in_flight(*args):
        state = client.get(f"/api/runs/{run}").json()
        assert state["assetPhases"]["gem"] == "reviewing"
        assert not state["assets"]
        assert any("正在检查 PNG" in row["message"] for row in state["events"])
        return review(*args)

    provider.review = inspect_in_flight
    assert client.post(f"/api/runs/{run}/approve", json={"budget": 12}).status_code == 202
    state = client.get(f"/api/runs/{run}").json()
    assert state["completed"] == 1 and "gem" in state["assets"]
    assert "gem" not in state["assetPhases"]
    messages = [row["message"] for row in state["events"]]
    assert next(i for i, msg in enumerate(messages) if "已通过视觉审核" in msg) < next(
        i for i, msg in enumerate(messages) if "已发布" in msg
    )


def test_compact_screen_plan_preserves_art_text_rule_and_layout(setup):
    from backend.contract import plan_response_shape, prompt_for_plan

    client, project, provider = setup
    provider.uses_normalized_grounding = True
    compact = {
        "format": "compact-v1", "coordinateSpace": "normalized_corners_1000",
        "assets": [["gem", "蓝色水晶按钮", "Button", "L1", [100, 100, 200, 200], "蓝色水晶，金边",
                    {"h": True, "i": [4, 4, 4, 4]}]],
        "layers": [
            ["a", "gem", [100, 100, 200, 200], {"s": "HUD", "c": "Btn_Gem", "f": "stretch", "b": "button"}],
            ["r", "cooldown", [100, 100, 200, 200], {"s": "HUD", "c": "Btn_Gem", "p": 0.4}],
            ["t", "法力 80", [100, 150, 200, 200], 16,
             {"s": "HUD", "c": "Btn_Gem", "a": "center", "x": "ink", "g": "#52372a"}],
        ],
    }
    provider.analyze = lambda *_: {"plan": compact}
    run = create(client, project).json()["id"]
    root = f"/api/runs/{run}"
    state = client.get(root).json()
    assert state["status"] == "awaiting_confirmation", state.get("analysisIssue")
    art, rule, caption = state["plan"]["layers"]
    assert art["asset"] == "gem" and art["control"] == "button" and art["fit"] == "stretch"
    assert rule["rule"] == "cooldown" and rule["fraction"] == 0.4
    assert (caption["text"], caption["fontSize"], caption["style"]) == ("法力 80", 16, "ink")
    assert caption["color"] == "#52372a" and caption["box"] == [204, 172, 206, 59]
    assert all(layer["component"] == "Btn_Gem" and layer["section"] == "HUD" for layer in (art, rule, caption))
    assert state["plan"]["assets"][0]["sliceInsetsPx"] == [4, 4, 4, 4]
    assert state["plan"]["assets"][0]["hiddenContentInferred"]
    assert plan_response_shape({"plan": compact})["format"] == "compact-v1"
    prompt = prompt_for_plan((2048, 1152), "", screen=True, normalized=True)
    assert '"format":"compact-v1"' in prompt and "entire screenshot" in prompt
    assert provider.calls == 0
    assert client.post(root + "/approve", json={}).status_code == 202
    assert client.get(root + "/export?format=unity").status_code == 200


def test_length_limit_keeps_source_and_does_not_retry_or_generate(setup, monkeypatch):
    import httpx
    from backend.providers import CompatibleProvider

    endpoint = "https://gateway.example.invalid/v1"
    monkeypatch.setenv("GAMEUI_STREAMING_GATEWAY_URL", endpoint)
    monkeypatch.setenv("GAMEUI_NORMALIZED_GROUNDING_MODEL", "fixture-normalized-vision")

    client, project, provider = setup
    gateway = CompatibleProvider("test", "fixture-normalized-vision", "image", 2, 3, 1,
                                 base_url=endpoint, image_api="seedream")
    requests = []

    def truncate(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"assets":['},
                                                    "finish_reason": "length"}],
                                        "usage": {"completion_tokens": 16384}})

    gateway.client.close()
    with httpx.Client(base_url=endpoint, transport=httpx.MockTransport(truncate)) as gateway.client:
        provider.analyze = gateway.analyze_screen
        run = create(client, project, mode="quick").json()["id"]
    root = f"/api/runs/{run}"
    state = client.get(root).json()
    assert state["status"] == "failed" and state["plan"] is None and provider.calls == 0
    assert state["analysisIssue"]["code"] == "analysis_output_limit"
    assert "使用原图重新分析" in state["analysisIssue"]["message"]
    assert client.get(root + "/source").status_code == 200
    assert len(requests) == 1


@pytest.mark.parametrize("complete", [True, False])
def test_analysis_json_boundary_preserves_plan_or_source_with_one_request(setup, complete):
    from backend.providers import ArkProvider

    client, project, provider = setup
    raw = json.dumps(provider.analyze(PHOTO, "L0"), ensure_ascii=False)
    body = raw[:-1] + ",}" if complete else raw[:-1]
    adapter = ArkProvider("test", "vision", "image", 1, 1, 1)
    requested = []

    def choice(*args, **kwargs):
        requested.append(True)
        return {"finish_reason": "stop", "message": {"content": body}}

    try:
        adapter.vision_choice = choice
        provider.analyze = adapter.analyze
        root = "/api/runs/" + create(client, project, mode="professional" if complete else "quick").json()["id"]
    finally:
        adapter.client.close()
    state = client.get(root).json()
    assert requested == [True] and provider.calls == 0
    if complete:
        assert state["status"] == "awaiting_confirmation"
        assert state["plan"]["assets"][0]["label"] == "蓝色宝石"
        assert any(event["message"] == "已整理模型返回的清单格式。" for event in state["events"])
        assert client.post(root + "/approve", json={}).status_code == 202
        assert client.get(root + "/export?format=unity").status_code == 200
    else:
        assert state["status"] == "failed" and state["plan"] is None
        assert state["analysisIssue"]["code"] == "analysis_json_invalid"
        assert "使用原图重新分析" in state["analysisIssue"]["message"]
        assert client.get(root + "/source").status_code == 200


def test_compact_keyed_assets_and_optional_tuple_fields_preserve_the_plan(setup):
    client, project, provider = setup
    provider.analyze = lambda *_: {
        "format": "compact-v1",
        "assets": [
            {"id": "track", "l": "血条槽底", "c": "Bar", "s": "L1", "r": [32, 48, 60, 12], "d": "黑金槽底"},
            ["gem", "蓝色宝石", "Item", "L1", [50, 90, 40, 40], {"o": False, "extra": "metadata"}, None],
        ],
        "layers": [
            ["a", "track", [32, 48, 60, 12], {"f": "stretch"}],
            ["a", "gem", [50, 90, 40, 40], {"b": True, "m": "circle"}],
            ["a", "gem", [90, 90, 40, 40], {"b": False}],
        ],
    }
    root = "/api/runs/" + create(client, project).json()["id"]
    state = client.get(root).json()
    assert state["status"] == "awaiting_confirmation", state.get("analysisIssue")
    track, gem = state["plan"]["assets"]
    assert track["sourceRegion"] == [32, 48, 60, 12] and track["description"] == "黑金槽底"
    assert gem["description"] == gem["label"] and gem["opaque"] is False
    assert state["plan"]["layers"][1]["control"] == "button"
    assert "control" not in state["plan"]["layers"][2]
    assert state["plan"]["layers"][1]["mask"] == "circle"
    assert len(state["plan"]["layers"]) == 3 and not state.get("analysisWarnings")
    assert provider.calls == 0


@pytest.mark.parametrize(("size", "layers_count", "problem_index"), [(59, 129, 28), (56, 133, 38)])
def test_compact_asset_without_level_pauses_only_for_confirmation(size, layers_count, problem_index):
    from backend.contract import ScreenPlan, prepare_model_plan

    assets = [[f"asset_{i}", f"道具 {i}", "Item", "L1", [20, 20, 60, 60], "金边"] for i in range(1, size + 1)]
    layers = [["a", f"asset_{i % size + 1}", [20, 20, 60, 60]] for i in range(layers_count)]
    assets[problem_index - 1].pop(3)
    result, repairs, warnings = prepare_model_plan({"assets": assets, "layers": layers, "format": "compact-v1"})
    plan = ScreenPlan.model_validate(result)
    plan.check_bounds((2048, 1152))
    plan.check_delivery_layout()
    assert len(plan.assets) == size and len(plan.layers) == layers_count
    assert repairs["compactAssetRows"] == 1
    pending, = warnings
    assert pending["code"] == "unclear_asset" and pending["assetId"] == f"asset_{problem_index}"
    assert pending["assetIndex"] == problem_index and pending["excludeByDefault"] is True
    assert any(layer.instanceId == pending["instanceId"] and layer.asset == pending["assetId"] for layer in plan.layers)


def test_invalid_compact_plan_is_localized_without_guessing_fields(setup):
    client, project, provider = setup
    provider.analyze = lambda *_: {
        "format": "compact-v1",
        "assets": [["gem", "蓝色宝石", "Item", "L1", [100, 100, 40, 40], "蓝色水晶"]],
        "layers": [["t", "80", [100, 100, 25, 25]]],
    }
    run = create(client, project, mode="quick").json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "failed" and provider.calls == 0
    assert state["analysisIssue"]["code"] == "invalid_compact_plan"
    assert "第 1 条图层" in state["analysisIssue"]["message"]


@pytest.mark.parametrize(("problem", "expected_code"), [
    ("fit", "manifest_layout"),
    ("unknown", "unknown_asset_reference"),
])
def test_invalid_delivery_plan_stops_before_paid_generation(setup, problem, expected_code):
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    if problem == "fit":
        plan["layers"][0]["fit"] = "scale-to-fit"
    else:
        plan["layers"][0]["asset"] = "unlisted_gem"
    provider.analyze = lambda *_: plan
    run = create(client, project, mode="quick").json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "failed"
    assert state["analysisIssue"]["code"] == expected_code
    assert "scale-to-fit" not in str(state["analysisIssue"])
    assert state["reserved"] == provider.analysis_cost and provider.calls == 0


@pytest.mark.parametrize("payload", ["text", "rule"])
def test_image_options_are_removed_from_non_image_model_layer_at_index_six(setup, payload):
    from backend.contract import plan_response_shape

    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    for index in range(3):
        plan["layers"].append(dict(plan["layers"][2], instanceId=f"text_{index}"))
    core = ({"text": "剩余 3 次", "fontSize": 16, "align": "right"} if payload == "text"
            else {"rule": "cooldown", "fraction": .35})
    target = {"instanceId": "affected_layer", "section": "SkillBar", "box": [48, 62, 82, 28], **core}
    options = {"boxSpace": "sprite", "fit": "contain", "mask": "circle", "control": "button"}
    plan["layers"].append({**target, **options})
    plan["layers"][0].update(boxSpace="sprite", fit="contain")
    provider.analyze = lambda *_: plan
    run = create(client, project).json()["id"]
    root = f"/api/runs/{run}"
    state = client.get(root).json()
    assert state["status"] == "awaiting_confirmation", state.get("analysisIssue")
    assert len(state["plan"]["layers"]) == 7
    fixed = state["plan"]["layers"][6]
    assert all(fixed[key] == value for key, value in target.items())
    assert not set(options) & fixed.keys()
    assert state["plan"]["layers"][0]["boxSpace"] == "sprite"
    assert state["analysisRepairs"]["nonImageOptionLayers"] == 1
    assert any("多余图片参数" in event["message"] for event in state["events"])
    summary = plan_response_shape(plan)["imageOptionsOnNonImageLayers"]
    assert summary == {"total": 1, "sample": [{"layer": 7, "fields": ["fit", "boxSpace", "mask", "control"]}]}
    assert provider.calls == 0
    assert client.post(root + "/approve", json={}).status_code == 202
    assert client.get(root).json()["status"] == "completed"
    assert client.get(root + "/export?format=unity").status_code == 200


@pytest.mark.parametrize("payload", ["text", "rule", "missing"])
def test_unclear_layer_46_enters_confirmation_without_starting_production(setup, payload):
    from backend.contract import plan_response_shape

    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    for index in range(42):
        plan["layers"].append(dict(plan["layers"][2], instanceId=f"text_{index}"))
    target = {"instanceId": "affected_layer", "box": [48, 62, 82, 28], "section": "SkillBar"}
    if payload == "text":
        target.update(asset="gem", key={"text": "2 次", "fontSize": 16, "color": "#412309"}, fit="contain")
    elif payload == "rule":
        target.update(asset="gem", rule="cooldown", fraction=.35)
    else:
        target.update(key="no_content")
    plan["layers"].append(target)
    provider.analyze = lambda *_: plan
    run = create(client, project, mode="quick").json()["id"]
    root = f"/api/runs/{run}"
    state = client.get(root).json()
    assert state["status"] == "awaiting_confirmation", state.get("analysisIssue")
    assert state["reserved"] == provider.analysis_cost and provider.calls == 0
    assert "46 条图层" in state["events"][-1]["message"] or "47 条图层" in state["events"][-1]["message"]
    warning, = state["analysisWarnings"]
    assert warning["layer"] == 46 and warning["instanceId"] == "affected_layer"
    layers = state["plan"]["layers"]
    assert layers[45]["instanceId"] == "affected_layer" and layers[45]["box"] == target["box"]
    summary = plan_response_shape(plan)["layerPayloadConflicts"]
    types = [] if payload == "missing" else ["asset", payload]
    assert summary == {"total": 1, "sample": [{"layer": 46, "types": types}]}
    assert client.post(root + "/approve", json={"excludedLayers": ["amount"]}).status_code == 409
    if payload == "missing":
        asset_id = layers[45]["asset"]
        assert len(layers) == 46 and warning["code"] == "unclear_layer"
        assert warning["assetId"] == asset_id
        assert state["plan"]["assets"][-1]["sourceRegion"] == target["box"]
        approval = {"excluded": [asset_id]}
    else:
        assert len(layers) == 47 and warning["code"] == "mixed_layer"
        extra = layers[46]
        assert layers[45]["asset"] == "gem" and extra["box"] == target["box"]
        assert not extra.get("asset") and "fit" not in extra
        assert warning["reviewLayers"] == [extra["instanceId"]]
        if payload == "text":
            assert layers[45]["fit"] == "contain"
            assert (extra["text"], extra["fontSize"], extra["color"]) == ("2 次", 16, "#412309")
            approval = {}
        else:
            assert (extra["rule"], extra["fraction"]) == ("cooldown", .35)
            approval = {"excludedLayers": [extra["instanceId"]]}

    assert client.post(root + "/approve", json=approval).status_code == 202
    assert client.get(root).json()["status"] == "completed" and provider.calls == 1
    package = client.get(root + "/export?format=unity")
    assert package.status_code == 200
    with ZipFile(BytesIO(package.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert len(manifest["layers"]) == {"missing": 45, "rule": 46, "text": 47}[payload]


def test_unsupported_drawing_rule_keeps_full_plan_and_waits_for_review(setup):
    client, project, provider = setup
    provider.uses_normalized_grounding = True
    plan = provider.analyze(PHOTO, "L0")
    plan["coordinateSpace"] = "normalized_corners_1000"
    plan["assets"][0]["sourceRegion"] = [100, 100, 200, 200]
    for layer in plan["layers"]:
        layer["box"] = [100, 100, 200, 200]
    for i in range(17):
        plan["layers"].append(dict(plan["layers"][2], instanceId=f"text_{i}"))
    plan["layers"].append({"instanceId": "halo", "box": [250, 250, 500, 500], "rule": "customGlow", "section": "技能"})
    provider.analyze = lambda *_: plan
    run = create(client, project, mode="quick").json()["id"]
    root = f"/api/runs/{run}"
    state = client.get(root).json()
    assert state["status"] == "awaiting_confirmation", state.get("analysisIssue")
    assert state["planned"] == 2 and len(state["plan"]["layers"]) == 21
    assert state["reserved"] == provider.analysis_cost and provider.calls == 0
    repaired = state["plan"]["layers"][20]
    assert repaired["instanceId"] == "halo" and repaired["box"] == [512, 288, 512, 288]
    assert repaired["section"] == "技能" and not repaired.get("rule")
    asset = next(row for row in state["plan"]["assets"] if row["id"] == repaired["asset"])
    assert asset["sourceRegion"] == repaired["box"]
    assert asset["category"] == "Effect" and asset["splitLevel"] == "L2"
    warning = state["analysisWarnings"][0]
    assert warning["layer"] == 21 and warning["instanceId"] == "halo" and warning["rule"] == "customGlow"
    assert client.post(root + "/approve", json={"excluded": [asset["id"]]}).status_code == 202
    final = client.get(root).json()
    assert final["status"] == "completed" and provider.calls == 1
    assert client.get(root + "/export?format=unity").status_code == 200


def test_drawing_rule_alias_uses_existing_runtime_primitive(setup):
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    plan["layers"][0]["key"] = "gem.sprite"
    plan["layers"].append({"instanceId": "meters", "box": [66, 100, 66, 18], "rule": "xp_ticks", "key": "meter.ticks"})
    provider.analyze = lambda *_: plan
    run = create(client, project, mode="quick").json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "completed", state.get("analysisIssue")
    assert state["plan"]["layers"][-1]["rule"] == "xpTicks"
    assert not state["plan"]["layers"][0].get("key") and not state["plan"]["layers"][-1].get("key")
    assert state["analysisRepairs"]["redundantTextKeys"] == 2
    assert not state.get("analysisWarnings") and provider.calls == 1


def test_unused_asset_is_preserved_for_plan_confirmation(setup):
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    plan["assets"].append(dict(plan["assets"][0], id="other_item", sourceRegion=[20, 30, 40, 50]))
    provider.analyze = lambda *_: plan
    run = create(client, project, mode="quick").json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "awaiting_confirmation", state.get("analysisIssue")
    assert state["planned"] == 2 and provider.calls == 0
    new = state["plan"]["layers"][-1]
    assert new["asset"] == "other_item" and new["box"] == [20, 30, 40, 50]
    assert state["analysisWarnings"][0]["code"] == "unplaced_asset"


def test_normalized_plan_uses_outer_coordinate_marker_and_preserves_all_placements(setup):
    client, project, provider = setup
    provider.uses_normalized_grounding = True
    plan = provider.analyze(PHOTO, "L0")
    plan["assets"][0]["sourceRegion"] = [100, 200, 200, 300]
    plan["assets"].append(dict(plan["assets"][0]))
    for layer in plan["layers"]:
        layer["box"] = [100, 200, 200, 300]
    plan["layers"][1]["instanceId"] = plan["layers"][0]["instanceId"]
    plan["layers"][2].pop("instanceId")
    provider.analyze = lambda *_: {"plan": plan, "coordinateSpace": "normalized_corners_1000"}
    run = create(client, project).json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "awaiting_confirmation"
    assert state["planned"] == 1 and len(state["plan"]["layers"]) == 3
    assert len({layer["instanceId"] for layer in state["plan"]["layers"]}) == 3
    assert state["plan"]["assets"][0]["sourceRegion"] == [204, 230, 206, 116]
    assert state["analysisRepairs"] == {"instanceIds": 2, "identicalAssetRows": 1}


def test_different_assets_with_the_same_id_are_not_guessed(setup):
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    plan["assets"].append(dict(plan["assets"][0], description="something else"))
    provider.analyze = lambda *_: plan
    run = create(client, project).json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "failed"
    assert state["analysisIssue"]["code"] == "duplicate_asset_id"
    assert provider.calls == 0


@pytest.mark.parametrize("shape", ["missing", "number", "nested"])
def test_analysis_builds_text_key_from_real_editable_text(setup, shape):
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    layer = plan["layers"][-1]
    if shape == "missing":
        layer.pop("key")
    elif shape == "number":
        layer["key"] = 1
    else:
        layer["key"] = {"text": layer.pop("text"), "fontSize": layer.pop("fontSize")}
    provider.analyze = lambda *_: plan
    run = create(client, project).json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    assert state["status"] == "awaiting_confirmation"
    text = state["plan"]["layers"][-1]
    assert text["instanceId"] == "amount" and text["key"] == "amount.text"
    assert text["text"] == "3" and text["fontSize"] == 18
    assert state["analysisRepairs"]["textKeys"] == 1


def test_create_approve_and_regenerate_without_task_budget(setup):
    client, project, provider = setup
    response = client.post(f"/api/projects/{project}/runs", data={"name": "零输入", "mode": "professional"},
                           files={"image": ("sample.png", PHOTO.read_bytes(), "image/png")})
    assert response.status_code == 202
    path = "/api/runs/" + response.json()["id"]
    assert client.post(path + "/approve", json={}).status_code == 202
    assert client.post(path + "/assets/gem/regenerate", json={}).status_code == 202
    state = client.get(path).json()
    assert state["completed"] == 1 and provider.calls == 2 and "budget" not in state


def test_planned_fill_is_full_width_art_and_excludes_separate_slot(setup):
    from PIL import Image
    client, project, provider = setup
    plan = provider.analyze(PHOTO, "L0")
    plan["assets"] = [
        dict(plan["assets"][0], id="exp_track", label="经验条槽底", category="Bar",
             sourceRegion=[100, 200, 240, 30]),
        dict(plan["assets"][0], id="exp_fill", label="经验填充", category="Bar",
             sourceRegion=[100, 200, 240, 30], description="金色填充，截图显示 65%"),
    ]
    plan["layers"] = [
        {"instanceId":"track","asset":"exp_track","box":[100,200,240,30]},
        {"instanceId":"fill","asset":"exp_fill","box":[100,200,240,30],"fraction":0.65},
    ]
    provider.analyze = lambda *_: plan
    create_candidate, review_candidate = provider.generate, provider.review
    def generate(image, prompt, opaque):
        assert "100% 满长" in prompt and "经验条槽底" in prompt
        return create_candidate(image, prompt, opaque)
    def review(reference, candidate, description, opaque):
        assert "100% 满长" in description and "经验条槽底" in description
        with Image.open(candidate) as png:
            assert png.size == (79, 76)
        return review_candidate(reference, candidate, description, opaque)
    provider.generate = generate
    provider.review = review
    run = create(client, project).json()["id"]
    state = client.get(f"/api/runs/{run}").json()
    fill = state["plan"]["layers"][1]
    assert fill["role"] == "meterFill" and fill["fraction"] == 0.65
    assert client.post(f"/api/runs/{run}/approve", json={"excluded":["exp_track"]}).status_code == 202
    state = client.get(f"/api/runs/{run}").json()
    assert state["completed"] == 1
    manifest = client.get(f"/api/runs/{run}/export?format=manifest").json()
    assert manifest["assets"][0]["size"] == [90, 90]


def test_shared_background_lists_overlapping_separate_assets_and_runtime_text():
    from backend.contract import asset_delivery_scope
    panel = {"id":"holder","category":"HUD","label":"技能底座","description":"雕花底座",
             "sourceRegion":[100,200,400,100]}
    slot = {"id":"skill_slot","category":"Slot","label":"技能空槽"}
    far = {"id":"other","category":"Button","label":"画面另一侧按钮"}
    plan = {"assets":[panel,slot,far], "layers":[
        {"asset":"holder","box":[100,200,400,100]},
        {"asset":"skill_slot","box":[120,220,40,40]},
        {"asset":"other","box":[700,200,40,40]},
        {"key":"title","text":"敏感测试文字","box":[140,230,100,20]},
    ]}
    scope = asset_delivery_scope(panel, plan)
    assert "技能空槽" in scope and "画面另一侧按钮" not in scope and "敏感测试文字" not in scope
    assert "可编辑文字" in scope


def test_old_unity_zip_is_regenerated_on_same_asset_revision(tmp_path):
    from backend.workflow import Workflow

    flow = Workflow(tmp_path, Fixture())
    project = flow.create_project("Unity old cache")
    from backend.contract import normalized_image
    raw, size = normalized_image(PHOTO.read_bytes())
    run = flow.create(project["id"], "旧缓存", "", "quick", None, raw, size)
    flow.analyze(run)
    directory = flow.revision_directory(run, 1)
    (directory / "unity.zip").write_bytes(b"old installer bundle")
    first = flow.export(run, "unity", 1)
    assert first != directory / "unity.zip"
    with ZipFile(first) as archive:
        assert "Unity/Assets/Editor/LayeredUguiSetup.cs" in archive.namelist()
        assert archive.read("manifest.json") == (directory / "manifest.json").read_bytes()
    assert flow.export(run, "unity", 1) == first


def test_saas_delivery_fits_measured_layers_and_ignores_faint_border_noise(tmp_path):
    from backend.delivery_layout import apply_delivery_layout, measured_visible_bounds
    from backend.contract import ui_pack

    png_path = tmp_path / "panel.png"
    panel = Image.new("RGBA", (200, 200))
    ImageDraw.Draw(panel).rectangle((60, 15, 139, 184), fill="#e9d4a4")
    panel.putpixel((199, 199), (255, 255, 255, 1))
    panel.save(png_path)
    layer = {"asset": "panel", "box": [12, 25, 50, 90]}
    canvas = {"asset": "icon", "box": [12, 25, 50, 90], "boxSpace": "canvas"}
    background = {"asset": "bg", "box": [0, 0, 320, 180]}
    fill = {"asset": "fill", "box": [15, 20, 200, 20], "fit": "stretch", "fraction": .4}
    manifest = {"sourceSize": [320, 180], "assets": [
        {"id": "bg", "category": "Background", "opaque": True, "size": [200, 200]},
        {"id": "panel", "category": "Panel", "size": [200, 200]},
        {"id": "icon", "category": "UI_Icon"}, {"id": "fill", "category": "Bar"},
    ], "layers": [background, layer, canvas, fill]}

    assert apply_delivery_layout(manifest)
    assert not apply_delivery_layout(manifest)
    assert (background["boxSpace"], background["fit"]) == ("sprite", "cover")
    assert ui_pack.image_geometry(manifest["assets"][0], background, 2)[1] == (0, -70, 320, 320)
    assert canvas == {"asset": "icon", "box": [12, 25, 50, 90], "boxSpace": "canvas"}
    assert fill["fraction"] == .4
    assert (layer["boxSpace"], layer["fit"]) == ("sprite", "stretch")
    bounds = measured_visible_bounds(manifest["assets"][1], png_path)
    assert bounds == [60, 15, 142, 187]
    manifest["assets"][1]["visibleBounds"] = bounds
    assert ui_pack.image_geometry(manifest["assets"][1], layer, 2)[1] == (0, 0, 50, 90)
    assert measured_visible_bounds({"category": "Effect"}, png_path) is None
    assert measured_visible_bounds({"category": "Panel", "visibleBounds": [61, 15, 138, 184]}, png_path) is None


def test_group_reference_uses_a_single_confirmed_reusable_placement():
    from backend.contract import asset_delivery_scope, asset_reference_region

    asset = {"id":"slot","category":"Slot","label":"头像槽","description":"四个可复用，空槽",
             "sourceRegion":[10,20,160,40]}
    other = {"id":"near_icon","category":"Portrait","label":"第一格头像"}
    plan = {"assets":[asset,other], "layers":[
        {"asset":"slot","box":[10,20,35,40]},
        {"asset":"slot","box":[50,20,35,40]},
        {"asset":"slot","box":[90,20,35,40]},
        {"asset":"near_icon","box":[10,20,35,40]},
    ]}
    assert asset_reference_region(asset, plan) == [10,20,35,40]
    assert asset["sourceRegion"] == [10,20,160,40]
    scope = asset_delivery_scope(asset, plan)
    assert "只交付单件" in scope and "展示板" in scope and "第一格头像" in scope
    plan["layers"] = [{"asset":"slot","box":[10,20,160,40]}]
    assert asset_reference_region(asset, plan) == asset["sourceRegion"]


def test_effect_review_uses_visible_screen_projection():
    from backend.contract import asset_delivery_scope
    asset = {"id":"ring","category":"Effect","label":"金色光环","description":"英雄脚下的圆形光环",
             "sourceRegion":[40,50,150,60]}
    plan = {"assets":[asset], "layers":[{"asset":"ring","box":[40,50,150,60]}]}
    scope = asset_delivery_scope(asset, plan)
    assert "屏幕投影" in scope and "透视椭圆" in scope
