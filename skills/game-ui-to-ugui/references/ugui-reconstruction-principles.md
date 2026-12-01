# 从独立 PNG 到 Unity UGUI Prefab

这套工具把 UI 重建拆成两项工作。先从参考图确定**素材、布局和状态**，写入 manifest.json。再由导入器根据清单逐项创建 Unity 对象。只要 PNG 和清单齐全，离线预览与 Unity 导入就可以各自执行。

~~~mermaid
flowchart LR
    A["参考截图或现成的分层 PNG"] --> B["盘点资产和实例，测量位置与叠放"]
    B --> C["独立 PNG 与 manifest.json"]
    C --> D["Python 校验和全屏预览"]
    C --> E["C# 规划 Sprite、区域、部件和图层"]
    E --> F["Unity Editor 导入 Sprite 和创建 UGUI"]
    F --> G["保存可编辑 Prefab"]
~~~

## 一张图可复用，摆放实例各自独立

| 清单信息 | 交付内容 | 在 Unity 中的作用 |
| --- | --- | --- |
| sourceSize | 设计分辨率 | 设置 CanvasScaler 的参考分辨率 |
| assets | 每件独立资产的 ID、PNG 文件、尺寸、可见范围、Pivot、九宫格 | 每个 ID 导入一次 Sprite |
| layers | 从后往前排列的实例；包含位置、显示大小、分组和状态 | 重建 RectTransform、组件及前后遮挡 |
| 文字层 | 文本、字号、颜色、对齐 | 创建可在 Inspector 修改的 UGUI Text |
| 规则层 | 选中、冷却等可计算的视觉状态 | 创建原生 Image 或简易图形对象 |

原背包在 2048×1152 参考画布上记录了 99 个 PNG 和 197 个布局层。8 个格底实例共用一个 Sprite。以第一格为例，格底放在 (878, 369)，大小为 136×133。袈裟图标在 (883, 376) 的 125×120 摆放框内等比适配。数量「1」是文字层，最上面是可单独显隐的选中边。换图标时只改图标层的 Sprite 引用。

导入器按 Canvas → Content → Area → Part → Layer 建立可编辑层级。Area 和 Part 的矩形来自各子层的包围范围。对同名却出现在不同绘制位置的分组，工具建立独立的连续组，保住跨组遮挡。UGUI 按其 Canvas 子对象的层级顺序绘制。 [Unity Canvas](https://docs.unity3d.com/2022.3/Documentation/Manual/UICanvas.html)

## 截图坐标如何转换为 RectTransform

截图坐标从左上向下增长。导入器把子层锚定到父层左上，再将截图中的绝对坐标换算为相对于父层的 anchoredPosition。Unity 的锚点位置以该矩形的 Pivot 为基准，Pivot 从左下归一化。 [Unity RectTransform.anchoredPosition](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/RectTransform-anchoredPosition.html)

~~~text
anchoredX = 子层左边 - 父层左边 + 子层宽度 × pivotX
anchoredY = -(子层上边 - 父层上边 + 子层高度 × (1 - pivotY))
sizeDelta = (子层宽度, 子层高度)
~~~

例如父层左上角为 (100, 50)，80×40 的子层左上角为 (140, 90)，居中 Pivot 为 (0.5, 0.5)。转换结果是 anchoredPosition (80, -60)。这一步用在分区、部件、图层与 Sprite 节点上。根 Canvas 按参考分辨率和窗口尺寸缩放，Content 保留原设计尺寸并居中。Safe Area、重排和其他分辨率适配按项目设计追加。 [Unity Canvas Scaler](https://docs.unity3d.com/2022.3/Documentation/Manual/script-CanvasScaler.html)

## 透明留白、裁切与满长填充

PNG 原画布、实际可见范围和屏幕摆放框可能各有不同。V2 用 boxSpace 记录摆放框的测量依据。

- canvas。先用 PNG 原画布计算适配比例，再把相同的缩放应用到可见范围的尺寸和偏移。100×100 的 PNG 中有一块 40×40 的图案，整体以 1 倍放入 100×100 框，图案显示为 40×40，偏心位置也保留。
- sprite。当测量的是紧边界对象在屏幕中的范围，例如道具格本体或条形填充，请用有效 Sprite 适配该框。PNG 设为保留画布时，有效 Sprite 也包含其留白。未标版本的旧背包清单继续采用原来的 Sprite 语义。

若有效范围被裁成项目用 Sprite，导入器从 PNG 顶部坐标换算到 Unity 纹理读取的底部坐标。它在 Unity 项目内写入导入衍生图，外部 PNG 母版可以和清单一同归档。适配方式可选 contain 等比容纳、cover 等比覆盖并裁切、stretch 按框拉伸。

假设已经计算出全画布的适配后原点 (X, Y) 与缩放 (sx, sy)，PNG 有效边界从 (L, T) 开始，宽高为 (w, h)。裁切后的图在屏幕上需要以下位置与尺寸。

~~~text
visibleRect = (X + L × sx, Y + T × sy, w × sx, h × sy)
textureBottom = PNG 原始高度 - T - h
~~~

进度条使用独立轨道与**满长填充**。在紧边界 Sprite 模式，30% 直接写给横向 Image.fillAmount。在 canvas 模式，30% 指整张画布的宽度。如果 Sprite 的可见范围从原画布第 10 像素开始、宽 40，画布宽 100，则图案内的填充比例为 (100×0.30−10)÷40，即 50%。屏幕上的填充终点仍在原画布的 30% 处。满长条形资源适合用 sprite 模式，方便后续业务直接更新 fillAmount。 [Unity UGUI Image](https://docs.unity3d.com/Packages/com.unity.ugui@1.0/api/UnityEngine.UI.Image.html)

## 导入器如何生成和验证 Prefab

1. 读取清单并校验结构、文件哈希、图片尺寸、摆放框、Sprite 复用和图层索引。
2. 将每个 PNG 导入为 Sprite，按图层数据创建 UGUI Image、九宫格、横向填充、圆形遮罩、文字和 Button。选中与冷却可由规则层定义。带圆形裁切的遮罩放在图像父层。
3. 将生成的层级保存为项目中的 Prefab，记录源清单。导入内容相同时复用同一修订；清单、素材内容、导入器版本或所选字体标识变化时会生成新修订。
4. 批处理检查保存后的布局数量、顺序、Sprite 位置、遮罩、文字和按钮。通过时输出 LAYERED_UGUI_VERIFIED。Game View 用于另外核对字体、色彩、采样和真实画面。 [Unity PrefabUtility.SaveAsPrefabAsset](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/PrefabUtility.SaveAsPrefabAsset.html)

生成物是可编辑的视觉层级和控件。截图给出的当前数值和可见状态可以还原；点击后的逻辑、运行时数据、动画和未显示状态需要项目提供。

## 包内小样与新界面复用

[打开小样预览](../assets/example-backpack/preview.png)。小样包含 5 张确定性绘制的 PNG 和 9 个布局层。有两个共用 Sprite 的物品槽、独立道具和数量、可拉伸面板及 30% 进度条。宝石的 100×100 画布里有 40×40 的偏心图案，其左上角在画布内 (19, 22)。实例画布左上角为 (28, 52)，重建后的宝石左上角为 (47, 74)。 [小样清单](../assets/example-backpack/manifest.json)

在技能根目录用 Python 和 Pillow 运行：

~~~powershell
python scripts/ui_pack.py check assets/example-backpack/manifest.json --independent
python scripts/ui_pack.py preview assets/example-backpack/manifest.json --out assets/example-backpack/example-hidden.png --hide slot_one_item --fraction xp_fill=0.7
~~~

第一条核对 PNG、尺寸、哈希和布局引用。第二条在预览中隐藏宝石并将填充变为 70%；观察空槽底和其他层。源 PNG 和清单可以继续直接导入。

将[两份 Editor 脚本](../assets/unity/Editor/LayeredUgui)复制到 Unity 项目的 Assets/Editor/LayeredUgui。打开 Tools → Game UI → Build UGUI From Manifest，选择小样或新界面的 manifest.json，点击 Build UGUI Prefab。关于字体、批处理命令和输出目录，参见 [Unity 导入说明](unity.md)。

换界面时重新测量参考画布和图层顺序，为新素材编辑 draft.json，然后用 prepare 写出 manifest.json，接着 check、preview、导入。现成分层 PNG 可直接从清单开始；只有截图时先盘点、去重、逐件生成资产，再执行相同导入链路。 [清单字段与摆放规则](manifest.md) · [资产粒度标准](splitting-standard.md)

## 实际验证记录

在 Unity Editor 6000.6.10f1、UGUI 2.6.0 的临时项目中使用批处理入口。以下两次首次导入均保存了实际 Prefab，返回码为 0，日志包含 LAYERED_UGUI_VERIFIED。

| 输入 | 结果 |
| --- | --- |
| 包内示例 | 5 张 Sprite、9 个布局层。相同输入重复导入时复用了同一 Prefab。 |
| 原背包分层包 | 99 张 Sprite、197 个布局层，使用项目内的中文字体。 |

14 项 Python 回归测试和 C# 布局测试也已通过。小样的离线预览检查了 40×40 偏心图案、独立隐藏和 30%／70% 填充变化。Unity 批处理以结构验收为准，Game View 观感和项目交互仍需在目标项目检查。
