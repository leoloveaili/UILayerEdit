---
name: game-ui-split-agent
description: Submit game UI screenshots to the Game UI Split Integration API, present a versioned asset plan, and retrieve layered PNG or Unity delivery.
---

# 游戏 UI 拆分接入

按 [OpenAPI](../../../contracts/openapi.json) 接入服务。现有产品的 Agent 可调用这些接口，前端可以使用自己的布局。

1. 调用 `start_split` 提交图片，保存 `runId` 与幂等键。仅为同一份提交重用该键。
2. 调用 `get_split` 查询状态。展示已发布数量、原图坐标、唯一资产和待核对提示。分析完成时，将 `planVersion`、资产排除项和补充图层排除项交给用户核对。
3. 用户确认后调用 `approve_split`。待核实的调用保留编号并引导用户核对，查询进度使用原任务 ID。
4. 按 `revision` 调用 `download_split`。有缺件时展示 `failures` 和交付状态。完成整屏人工确认后，调用 `review_split` 留存对应版本的复核记录。

读取[拆分与交付主 Skill](../../../skills/game-ui-to-ugui/SKILL.md)了解 PNG 来源、图层坐标和 UGUI 规则。服务端返回的计划和交付文件是前端的结果来源。
