---
name: game-ui-ugui-export
description: Package validated game UI masters, manifest and runtime-specific Unity UGUI editor resources for a versioned handoff.
---

# UGUI 导出规则

以已发布的资产与对应版本为输入，复用[清单格式](../references/manifest.md)和[交付验收](../references/quality-assurance.md)。

- Unity 包包含独立 PNG 母版、原图、Schema 2 清单、交付计划、来源报告、Editor 导入器及字体和许可。默认附带整屏预览和导入说明。后台可控制这两项附件，核心文件按同一契约交付。
- 导出时读取有效的 UGUI 结构与导出配置。缓存由交付版本、导入器和有效配置共同确定。同一交付版本可以按新的配置重新导出。
- 使用[导入说明](../references/unity.md)验收 Prefab、原生组件和字体。Unity Editor 实际导入结果单独记录。
