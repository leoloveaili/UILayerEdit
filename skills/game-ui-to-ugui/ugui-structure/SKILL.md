---
name: game-ui-ugui-structure
description: Apply semantic Unity UGUI hierarchy, component placement, layout parameters and TextMeshPro font settings to a layered game UI manifest.
---

# UGUI 命名与逻辑结构

按[层级和自动布局标准](../references/ugui-hierarchy-standard.md)设计区域、控件与叶节点。[计划字段规则](plan-fields.md)用于视觉分析。按[导入说明](../references/unity.md)处理 Canvas、Sprite 与 TextMeshPro。

- 保留业务区域和控件的父子关系、原图层序及实例映射。图片和文字的默认前缀为 Img 和 Txt。显式命名、图标及特效沿用各自语义。
- 规则排列使用原生横向、纵向或网格布局，间距和单元尺寸来自图层测量。遮挡和不规则排列保留固定坐标。按钮挂在控件根，文字与装饰默认关闭射线。
- Canvas 默认保持参考比例并使用 Expand。文字用可编辑 TextMeshProUGUI，按清单字号创建，默认使用随包 Noto Serif SC 并校验字形。
- 后台可维护固定坐标开关、默认图片与文字前缀、画布匹配策略、字号倍率及 Unity 项目内的 TMP 字体路径。导入时显式选用的字体优先。下载的 Unity 清单在导入时应用这些参数。
