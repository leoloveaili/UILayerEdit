"""Edits to the asset plan before it is dispatched to production."""
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .contract import ID, SCREEN_ASSET_LIMIT


AssetId = Annotated[str, Field(pattern=ID)]


class MergeAssets(BaseModel):
    version: int = Field(ge=0)
    operation: Literal["merge"]
    target: AssetId
    sources: list[AssetId] = Field(min_length=1, max_length=SCREEN_ASSET_LIMIT)


class SplitPart(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    category: str = Field(min_length=1, max_length=40)
    sourceRegion: tuple[int, int, int, int]
    opaque: bool = False


class SplitAsset(BaseModel):
    version: int = Field(ge=0)
    operation: Literal["split"]
    asset: AssetId
    parts: tuple[SplitPart, SplitPart]


PlanEdit = Annotated[MergeAssets | SplitAsset, Field(discriminator="operation")]


def merge_assets(plan, edit):
    ids = {asset["id"] for asset in plan["assets"]}
    removed = set(edit.sources)
    if edit.target in removed or not (removed | {edit.target}) <= ids:
        raise ValueError("请选择计划中不同的保留资产和重复资产。")
    assets = [asset for asset in plan["assets"] if asset["id"] not in removed]
    layers = [{**layer, "asset": edit.target} if layer.get("asset") in removed else layer for layer in plan["layers"]]
    return {"assets": assets, "layers": layers}


def project_box(box, original, region):
    x, y, width, height = box
    ox, oy, ow, oh = original
    rx, ry, rw, rh = region
    left = (rx - ox) * width // ow
    top = (ry - oy) * height // oh
    right = ((rx + rw - ox) * width + ow - 1) // ow
    bottom = ((ry + rh - oy) * height + oh - 1) // oh
    return [x + left, y + top, right - left, bottom - top]


def split_asset(plan, edit):
    original = next((asset for asset in plan["assets"] if asset["id"] == edit.asset), None)
    if not original:
        raise ValueError("所选资产已不在计划中。")
    source = tuple(original["sourceRegion"])
    layers = [layer for layer in plan["layers"] if layer.get("asset") == edit.asset]
    interactive = ("control", "mask", "role", "fraction")
    if original.get("sliceInsetsPx") or any(any(layer.get(k) is not None for k in interactive) for layer in layers):
        if edit.parts[0].sourceRegion != source:
            raise ValueError("资产含按键、遮罩、状态或九宫格。请让第一个子资产保留完整区域，以保留原交互尺寸。")

    replacements = []
    x, y, width, height = source
    for index, part in enumerate(edit.parts):
        rx, ry, rw, rh = part.sourceRegion
        if not (x <= rx < rx + rw <= x + width and y <= ry < ry + rh <= y + height):
            raise ValueError("子资产参考区域必须位于原资产区域内，且宽高必须大于零。")
        label = part.label.strip()
        if not label:
            raise ValueError("请输入每个子资产的名称。")
        asset = {**original, **part.model_dump(mode="json"), "id": "part_" + uuid4().hex,
                 "label": label, "description": part.description.strip() or label}
        if index:
            asset.pop("sliceInsetsPx", None)
        replacements.append(asset)

    assets = [part for asset in plan["assets"] for part in
              (replacements if asset["id"] == edit.asset else [asset])]
    new_layers = []
    for layer in plan["layers"]:
        if layer.get("asset") != edit.asset:
            new_layers.append(layer)
            continue
        for index, part in enumerate(replacements):
            placement = {**layer, "asset": part["id"], "box": project_box(layer["box"], source, part["sourceRegion"])}
            if tuple(part["sourceRegion"]) != source:
                placement["boxSpace"] = "sprite"
            if index:
                placement["instanceId"] = "layer_" + uuid4().hex
                for field in interactive:
                    placement.pop(field, None)
            new_layers.append(placement)
    return {"assets": assets, "layers": new_layers}
