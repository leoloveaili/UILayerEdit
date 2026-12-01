---
name: game-ui-screenshot-splitting
description: Inventory screenshot UI, separate reusable masters from layer instances and produce individual PNGs for editable reconstruction.
---

# 截图拆分标准

依据原图分辨率和从后到前的层序记录唯一资产与图层实例。先读[拆分标准](../references/splitting-standard.md)，生成单件资产前读[独立生图提示](../references/generation-prompts.md)。二者在 SaaS 后台属于同一模块，由新任务在创建时读取。

- 母版的边界按可独立替换、复用和控制的最小单位划分。固定装饰可与所属底图合并，可编辑文字和可程序绘制的状态沿用独立语义。
- 每一个可见摆放保留坐标和所属控件。只有视觉完全可复用的摆放才共享资产。原图局部可用于生成和质检对照。
- 使用原有计划校验、透明 PNG 校验和视觉审核。计划存疑时，进入工作台核对后生产。已发布资产保留实际来源和审核记录。
