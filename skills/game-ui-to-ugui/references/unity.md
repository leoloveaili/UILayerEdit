# Unity import and verification

## 安装和生成 Prefab

1. 将导出包里的 `Unity/Assets` 内容合并到 Unity 项目的 `Assets`。保留 `Assets/Editor/LayeredUguiSetup.cs`、`Assets/Editor/LayeredUgui/` 和 `Assets/LayeredUgui/Fonts/`。如果已复制过旧版，按相同路径覆盖。
2. 项目缺少 Unity UI 或 TextMeshPro 时，选择 **Tools → Game UI → Install Unity UI and TextMeshPro...**。Unity 会选择兼容的包。Unity UI 2.x 已包含 TextMeshPro。使用 Unity UI 1.x 的项目需要另外安装 `com.unity.textmeshpro`。
3. 等 Unity 完成编译后，选择 **Tools → Game UI → Build UGUI From Manifest...**，打开资源包根目录的 `manifest.json`，点击 **Build UGUI Prefab**。导入器会使用项目已有的 TMP Essential Resources，首次使用时会从 Unity 包导入。文字默认用随包的 Noto Serif SC 创建可编辑的 TextMeshProUGUI。已有项目字体时，可指定 TMP Font Asset 或源字体。
4. 把生成的 Prefab 放到场景，在 Game View 使用参考分辨率核对。

The importer targets Unity 2022.3 LTS and newer projects with Unity UI. The Editor-only importer assembly is enabled when the package is available. The standalone setup script can compile before the package is installed. PNG masters remain in the handoff folder.

The prefab uses Canvas and CanvasScaler with a centered reference content area, ordered RectTransforms, native Image, editable TextMeshProUGUI, horizontal filled Image, sliced Image, Button and masks. The importer materializes transparent-padding bounds in project Sprite derivatives. In V2 canvas space it transforms the trim offset along with the full PNG fit, including adjustment of the native fill fraction. Explicit sprite space fits the effective Sprite to the measured box. A cover layer clips to its placement. See the [UGUI hierarchy and auto layout standard](ugui-hierarchy-standard.md) for naming, reference anchoring and the conditions for editable layout groups.

Unity output lives under Assets/GeneratedUI/<screen-id>/r_<revision>/ with Sprites, Prefabs, Generated and Metadata. Metadata/hierarchy-map.json maps original instance IDs and text keys to generated Transform paths. Importing the same manifest, PNG bytes and font with the same importer selects the existing revision. Changing the data or importer version creates a new revision. Events, data bindings, design variants and the target scene EventSystem are integrated by the project.

## Batch execution

~~~text
<Unity editor executable> -batchmode -projectPath <Unity project> -executeMethod LayeredUgui.Editor.LayeredUiImporter.ImportFromCommandLine -uiManifest <manifest.json> -uiName <screen_id> -uiFont <Assets/Fonts/Font.ttf> -logFile <log_file>
~~~

Omit optional uiName and uiFont arguments when there is no override. Use `-uiTmpFont <Assets/.../Font.asset>` to use an existing TMP Font Asset. The import command exits after the prefab is saved or an error is reported. Leave out `-quit` when TMP Essential Resources still need to be installed. Use a ready, activated Unity Editor and compiled project. Check the process exit status, the LAYERED_UGUI_VERIFIED record and the prefab path. Inspect Game View and compare at the reference resolution. Check off-center pivots, stack overlap, fill at 0%, partial and 100%, slicing, masks, label glyphs and resizing across target screen ratios.

The offline preview helper approximates UGUI with image order, fit, masks, fill, tint and nine-slice. Text metrics, texture sampling and project color space are checked in the Editor. The standalone Windows PowerShell compiler test checks geometry and can accept a legacy manifest path. A valid PNG pack and planned hierarchy are separate from a verified Prefab import. If the Editor or project is missing, leave that step pending and provide the input and command.

The [reconstruction principles](ugui-reconstruction-principles.md) include the minimal example and actual batch import results for Unity Editor 6000.6.10f1 with UGUI 2.6.0.

Relevant APIs [Unity PrefabUtility](https://docs.unity3d.com/2022.3/Documentation/ScriptReference/PrefabUtility.SaveAsPrefabAsset.html) · [UGUI Image](https://docs.unity3d.com/Packages/com.unity.ugui@1.0/api/UnityEngine.UI.Image.html) · [UGUI Mask](https://docs.unity3d.com/Packages/com.unity.ugui@1.0/api/UnityEngine.UI.Mask.html)
