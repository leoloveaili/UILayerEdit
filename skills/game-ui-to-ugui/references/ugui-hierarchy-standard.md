# Unity UGUI 层级与自动布局标准

本项目按业务职责组织 Prefab。Unity 官方建议团队约定并记录命名规则，具体的 GameObject 前缀由项目选定。Canvas 的同级和后代顺序参与绘制，重分组时必须保住遮挡关系。 [Unity 项目组织](https://unity.com/how-to/organizing-your-project) · [Unity 绘制顺序说明](https://docs.unity3d.com/cn/2022.3/Manual/UIE-Transitioning-From-UGUI.html)

## 交付层级

~~~text
Screen_<ScreenId>
  Content
    Hud_PlayerInfo
      Img_Background
      Img_Portrait
      Bar_Hp
        Img_Track
        Img_Fill
        Txt_Value
    Hud_SkillBar
      Img_Background
      SlotsRow
        Slot_Skill_01
          Img_Background
          Icon_Skill1
          Txt_Count
          Txt_Hotkey
    Panel_DialogOption
      Img_Background
      OptionsColumn
        Btn_Option_01
          Img_Background
          Txt_Label
~~~

- `section` 表示业务区域，例如 `Hud_PlayerInfo`、`Panel_Quest`、`Popup_Settings`。`component` 表示可整体移动的控件，例如 `Btn_Confirm`、`Bar_Hp`、`Slot_Item_01`。它拥有自己的底图、图标、文字和状态层。普通图片和文字可直接挂在业务区域下。
- 图层名称用 `Img_`、`Icon_`、`Txt_`、`Fx_` 加职责。名称与文本内容解耦。同级重名才追加编号，重复槽位按实例编号。资源文件保持独立的资产 ID。同一个 PNG 可供多个节点复用。
- 点击由控件根的 `Button` 接收，底图是 `targetGraphic`，图标和文字默认关闭 `Raycast Target`。遮罩、裁切或图片偏移需要外框时，保留外框和 `Img_Artwork` 子节点。
- `instanceId` 表示原图层，`key` 表示文字绑定，`name` 可明确叶节点名。Prefab 内路径由 `Metadata/hierarchy-map.json` 给出。旧清单按容器、素材类型和位置推断分组，跨过遮挡关系时保留独立分段。

## 自动排列与编辑位置

| 场景 | Unity 设置 | 设计师编辑位置 |
| --- | --- | --- |
| 技能槽、同尺寸奖励项 | `HorizontalLayoutGroup` 按测量间距排列，`LayoutElement` 保留槽位尺寸，关闭强制铺满 | 在父级调整 Spacing，在槽位内改图标、角标和文字 |
| 对话选项、规则的条目 | `VerticalLayoutGroup` 管理顺序和间距，子项给出 Preferred Size | 在父级调整 Spacing 和 Padding，拖动同级项改变顺序 |
| 行列完整的背包格子 | `GridLayoutGroup` 配置 Cell Size、Spacing、左上起点和固定列数 | 在网格父级改列数和格子参数 |
| 固定 HUD、自由排版和叠层 | `RectTransform` 保留测量坐标，区域在参考画布内使用边缘或居中锚点 | 移动区域或修改控件自身的锚点与偏移 |

从截图推断时，槽位基准的尺寸与位置误差要在 1 个参考像素内。规则竖排的图文条目允许文案宽度不同。每个单元的尺寸覆盖自身子层，子层保留测量偏移。间距明显不规则、网格缺格、单元超出节距或会打乱遮挡时采用固定坐标。由布局组驱动的 RectTransform 应在父级或 LayoutElement 调整。内容大小适配器要有明确的内容伸缩需求，避免它与父级布局组同时控制同一个 RectTransform。当前以参考画布复原为基准，实际安全区、滚动行为和多分辨率断点由项目明确。 [Unity 自动布局](https://docs.unity3d.com/Packages/com.unity.ugui@2.0/manual/UIAutoLayout.html) · [Unity 网格布局](https://docs.unity3d.com/Packages/com.unity.ugui@2.0/manual/script-GridLayoutGroup.html) · [Unity 内容适配](https://docs.unity3d.com/Packages/com.unity.ugui@2.0/manual/HOWTO-UIFitContentSize.html) · [Unity UI 性能实践](https://unity.com/how-to/unity-ui-optimization-tips)

## 验收

在参考分辨率对比导入前后的画面，检查文本、遮罩、进度条和按钮。分别移动一个控件和调节一组间距，检查子图层是否一起移动。再检查重叠、缺格和自由排版场景，确保原有层序与坐标成立。通过 Prefab 的 Inspector 可直接查看布局组件的驱动参数。
