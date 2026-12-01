"""Versioned skill inputs shared by the operator console and the runtime."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .contract import SKILL


class UguiStructure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fixedLayout: bool = False
    imagePrefix: str = Field(default="Img", pattern=r"^[A-Za-z][A-Za-z0-9]{0,15}$")
    textPrefix: str = Field(default="Txt", pattern=r"^[A-Za-z][A-Za-z0-9]{0,15}$")
    canvasMode: Literal["expand", "width", "height"] = "expand"
    fontScale: float = Field(default=1, ge=0.75, le=1.25)
    projectTmpFont: str = Field(default="", max_length=240)

    @field_validator("projectTmpFont")
    @classmethod
    def unity_font_path(cls, value):
        if not value:
            return value
        parts = value.split("/")
        if (len(parts) < 2 or parts[0] != "Assets" or not value.endswith(".asset")
                or any(part.strip() != part or part in ("", ".", "..") for part in parts)
                or any(char in '\\:*?"<>|#' or ord(char) < 32 for char in value)):
            raise ValueError("请输入 Unity 项目内的 TMP Font Asset 路径，例如 Assets/Fonts/Labels.asset。")
        return value


class UguiExport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    includePreview: bool = True
    includeGuides: bool = True


def skill_documents():
    return {key: (SKILL / folder / "SKILL.md").read_text("utf-8").split("---", 2)[-1].strip()
            for key, folder in (("splitting", "screenshot-splitting"), ("structure", "ugui-structure"),
                                ("export", "ugui-export"))}


def expand_revision(row):
    return {**row, "structure": UguiStructure.model_validate(row.get("structure", {})).model_dump(),
            "export": UguiExport.model_validate(row.get("export", {})).model_dump()}


def default_skill():
    refs = SKILL / "references"
    return expand_revision({"revision": 0, "splitting": (refs / "splitting-standard.md").read_text("utf-8"),
                            "generation": (refs / "generation-prompts.md").read_text("utf-8")})


def active_skill(db):
    row = db.execute("""SELECT revision,splitting,generation,structure,ugui_export AS export
                         FROM gameui_skill_versions ORDER BY revision DESC LIMIT 1""").fetchone()
    return expand_revision(row) if row else default_skill()


def delivery_overrides(rules):
    return {key: rules[key] for key, baseline in (("structure", UguiStructure()), ("export", UguiExport()))
            if rules[key] != baseline.model_dump()}
