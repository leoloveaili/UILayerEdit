using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using TMPro;
using UnityEditor;
using UnityEngine;
using UnityEngine.UI;
using Object = UnityEngine.Object;

namespace LayeredUgui.Editor
{
    public sealed class LayeredUiWindow : EditorWindow
    {
        private string manifestFile = "";
        private Font font;
        private TMP_FontAsset tmpFont;
        private string screenId = "";
        private bool building;

        [MenuItem("Tools/Game UI/Build UGUI From Manifest...")]
        private static void Open()
        {
            var window = GetWindow<LayeredUiWindow>("Build UGUI");
            string path = AssetDatabase.GetAssetPath(Selection.activeObject);
            if (!string.IsNullOrEmpty(path) && Path.GetExtension(path).Equals(".json", StringComparison.OrdinalIgnoreCase))
                window.manifestFile = Path.GetFullPath(path);
            window.minSize = new Vector2(475, 185);
            window.Show();
        }

        [MenuItem("Assets/Game UI/Build UGUI From Manifest", false, 2100)]
        private static void OpenSelected() { Open(); }

        [MenuItem("Assets/Game UI/Build UGUI From Manifest", true)]
        private static bool IsJsonSelected()
        {
            return string.Equals(Path.GetExtension(AssetDatabase.GetAssetPath(Selection.activeObject)),
                ".json", StringComparison.OrdinalIgnoreCase);
        }

        private void OnGUI()
        {
            EditorGUILayout.LabelField("Layered PNG → UGUI prefab", EditorStyles.boldLabel);
            using (new EditorGUILayout.HorizontalScope())
            {
                manifestFile = EditorGUILayout.TextField("Manifest JSON", manifestFile);
                if (GUILayout.Button("Browse", GUILayout.Width(78)))
                {
                    string choice = EditorUtility.OpenFilePanel("Choose the layered UI manifest", "", "json");
                    if (!string.IsNullOrEmpty(choice)) manifestFile = choice;
                }
            }
            screenId = EditorGUILayout.TextField("Screen ID (optional)", screenId);
            tmpFont = (TMP_FontAsset)EditorGUILayout.ObjectField("TMP font (optional)", tmpFont, typeof(TMP_FontAsset), false);
            using (new EditorGUI.DisabledScope(tmpFont != null))
                font = (Font)EditorGUILayout.ObjectField("Source font (optional)", font, typeof(Font), false);
            EditorGUILayout.LabelField("Output", "Assets/GeneratedUI/<screen>/<revision>/Prefabs");
            using (new EditorGUI.DisabledScope(building || string.IsNullOrWhiteSpace(manifestFile)))
            {
                if (GUILayout.Button(building ? "Preparing UGUI Prefab…" : "Build UGUI Prefab"))
                {
                    building = true;
                    LayeredUiImporter.BuildWithResources(manifestFile, screenId, font, tmpFont, prefab => {
                        building = false;
                        Selection.activeObject = prefab;
                        EditorGUIUtility.PingObject(prefab);
                        Repaint();
                    }, error => {
                        building = false;
                        Debug.LogException(error);
                        EditorUtility.DisplayDialog("UGUI import failed", error.Message, "OK");
                        Repaint();
                    });
                }
            }
        }
    }

    public static class LayeredUiImporter
    {
        private const string OutputRoot = "Assets/GeneratedUI";
        private const string ImporterVersion = "2.2.0";

        [Serializable]
        private sealed class HierarchyMap
        {
            public HierarchyEntry[] layers;
        }

        [Serializable]
        private sealed class HierarchyEntry
        {
            public string instanceId, asset, key, path;
            public int sourceIndex;
        }

        internal static void BuildWithResources(string manifestFile, string id, Font font, TMP_FontAsset tmpFont,
            Action<GameObject> success, Action<Exception> failure)
        {
            if (LayeredUiText.ResourcesReady)
            {
                try { success(BuildPrefab(manifestFile, id, font, tmpFont)); }
                catch (Exception error) { failure(error); }
                return;
            }
            try
            {
                Manifest manifest = JsonUtility.FromJson<Manifest>(File.ReadAllText(manifestFile.Trim().Trim('"')));
                if (manifest?.layers?.Any(layer => layer != null && !string.IsNullOrEmpty(layer.key)) != true)
                {
                    success(BuildPrefab(manifestFile, id, font, tmpFont));
                    return;
                }
                if (Application.isBatchMode && Array.IndexOf(Environment.GetCommandLineArgs(), "-quit") >= 0)
                    throw new InvalidOperationException("Omit -quit on first import so Unity can finish installing TMP Essential Resources.");
                LayeredUiText.WithResources(() => success(BuildPrefab(manifestFile, id, font, tmpFont)), failure);
            }
            catch (Exception error) { failure(error); }
        }

        public static GameObject BuildPrefab(string manifestFile, string requestedId = "", Font font = null,
            TMP_FontAsset tmpFont = null)
        {
            if (string.IsNullOrWhiteSpace(manifestFile)) throw new ArgumentException("Select a manifest JSON file.");
            if (!Application.isBatchMode && (EditorApplication.isPlayingOrWillChangePlaymode || EditorApplication.isCompiling))
                throw new InvalidOperationException("Build the prefab in Editor edit mode after scripts compile.");

            manifestFile = Path.GetFullPath(manifestFile.Trim().Trim('"'));
            byte[] manifestBytes = File.ReadAllBytes(manifestFile);
            Manifest manifest = JsonUtility.FromJson<Manifest>(Encoding.UTF8.GetString(manifestBytes).TrimStart('\ufeff'));
            UiPlan plan = ManifestCompiler.Compile(manifest, manifestFile);
            plan.ScreenId = ManifestCompiler.SafeName(requestedId, plan.ScreenId);
            var flatLayers = plan.Sections.SelectMany(area => area.Components).SelectMany(part => part.Layers).ToArray();
            bool hasText = flatLayers.Any(layer => !string.IsNullOrEmpty(layer.Spec.key));
            Object fontSource = null;
            if (hasText)
            {
                if (!LayeredUiText.ResourcesReady)
                    throw new InvalidOperationException("Import TMP Essential Resources first or use Tools > Game UI > Build UGUI From Manifest.");
                if (tmpFont == null && font == null && !string.IsNullOrEmpty(plan.Options.projectTmpFont))
                {
                    tmpFont = AssetDatabase.LoadAssetAtPath<TMP_FontAsset>(plan.Options.projectTmpFont);
                    if (tmpFont == null)
                        throw new InvalidOperationException("Configured TMP font asset missing: " + plan.Options.projectTmpFont);
                }
                font = font ?? AssetDatabase.LoadAssetAtPath<Font>(LayeredUiText.BundledFont);
                fontSource = tmpFont != null ? (Object)tmpFont : font;
                if (fontSource == null || !EditorUtility.IsPersistent(fontSource))
                    throw new InvalidOperationException("Copy the bundled font folder into Assets or select a project TMP font or source font.");
            }

            string output = EnsureFolder(EnsureFolder("Assets", "GeneratedUI"), plan.ScreenId);
            string revision = Revision(plan, manifestBytes, fontSource);
            string final = output + "/" + revision;
            string prefabName = "Screen_" + plan.ScreenId + ".prefab";
            string target = final + "/Prefabs/" + prefabName;
            GameObject existing = AssetDatabase.LoadAssetAtPath<GameObject>(target);
            if (existing != null)
            {
                Debug.Log("Layered UGUI: reused " + target, existing);
                return existing;
            }
            if (AssetDatabase.IsValidFolder(final) || Directory.Exists(ToAbsolute(final)))
                throw new IOException("Output already exists without its expected prefab: " + final);

            string staging = EnsureFolder(output, "__Building_" + Guid.NewGuid().ToString("N").Substring(0, 10));
            bool committed = false;
            GameObject root = null;
            try
            {
                string generated = EnsureFolder(staging, "Generated");
                if (hasText)
                {
                    if (tmpFont == null)
                        tmpFont = LayeredUiText.CreateFont(generated + "/Labels.asset", font, flatLayers);
                    else
                        LayeredUiText.CheckGlyphs(tmpFont, flatLayers);
                }
                string spriteFolder = EnsureFolder(staging, "Sprites");
                var folders = new System.Collections.Generic.Dictionary<string, string>(StringComparer.Ordinal);
                var sprites = new System.Collections.Generic.Dictionary<string, Sprite>(StringComparer.Ordinal);
                foreach (PlannedAsset asset in plan.Assets.Values.OrderBy(a => a.Id, StringComparer.Ordinal))
                {
                    if (!folders.TryGetValue(asset.Group, out string folder))
                        folders.Add(asset.Group, folder = EnsureFolder(spriteFolder, asset.Group));
                    sprites.Add(asset.Id, ImportSprite(folder + "/" + asset.Id + ".png", GetSpriteBytes(asset),
                        asset.Trim.Width, asset.Trim.Height, asset.Border, asset.Pivot));
                }

                Sprite disc = flatLayers.Any(layer => layer.Spec.mask == "circle" || layer.Spec.rule == "cooldown")
                    ? MakeShapeSprite(generated + "/Circle.png", false) : null;
                Sprite selection = flatLayers.Any(layer => layer.Spec.rule == "selection")
                    ? MakeShapeSprite(generated + "/Selection.png", true) : null;
                root = CreateCanvas(plan);
                var content = (RectTransform)root.transform.GetChild(0);
                BuildHierarchy(plan, content, sprites, disc, selection, tmpFont);
                LayoutRebuilder.ForceRebuildLayoutImmediate(content);
                string prefabFolder = EnsureFolder(staging, "Prefabs");
                var saved = PrefabUtility.SaveAsPrefabAsset(root, prefabFolder + "/" + prefabName, out bool success);
                if (!success || saved == null) throw new IOException("Unity failed to save the generated prefab.");
                VerifyPrefab(saved, plan);
                string metadata = EnsureFolder(staging, "Metadata");
                WriteMetadata(metadata + "/source-manifest.json", manifestBytes);
                var mapping = new HierarchyMap { layers = flatLayers.OrderBy(layer => layer.SourceIndex)
                    .Select(layer => new HierarchyEntry { sourceIndex = layer.SourceIndex, instanceId = layer.Spec.instanceId,
                        asset = layer.Spec.asset, key = layer.Spec.key, path = "Content/" + layer.Path }).ToArray() };
                WriteMetadata(metadata + "/hierarchy-map.json", Encoding.UTF8.GetBytes(JsonUtility.ToJson(mapping, true)));

                string error = AssetDatabase.MoveAsset(staging, final);
                if (!string.IsNullOrEmpty(error)) throw new IOException(error);
                committed = true;
                GameObject finalPrefab = AssetDatabase.LoadAssetAtPath<GameObject>(target);
                if (finalPrefab == null) throw new IOException("Saved prefab could not be loaded at " + target);
                Debug.Log($"Layered UGUI: {plan.Assets.Count} sprites, {plan.LayerCount} layers → {target}", finalPrefab);
                return finalPrefab;
            }
            finally
            {
                if (root != null) Object.DestroyImmediate(root);
                if (!committed && AssetDatabase.IsValidFolder(staging) && !AssetDatabase.DeleteAsset(staging))
                    Debug.LogWarning("Could not remove incomplete import folder " + staging);
            }
        }

        // Unity -batchmode -projectPath <project> -executeMethod
        // LayeredUgui.Editor.LayeredUiImporter.ImportFromCommandLine -uiManifest <path> [-uiFont <Assets/...>] [-uiName <id>]
        public static void ImportFromCommandLine()
        {
            string manifestFile = ReadArgument("-uiManifest");
            if (string.IsNullOrEmpty(manifestFile)) throw new ArgumentException("Missing -uiManifest <path>.");
            string fontPath = ReadArgument("-uiFont");
            Font chosen = string.IsNullOrEmpty(fontPath) ? null : AssetDatabase.LoadAssetAtPath<Font>(fontPath);
            if (!string.IsNullOrEmpty(fontPath) && chosen == null) throw new ArgumentException("Font asset missing: " + fontPath);
            string tmpFontPath = ReadArgument("-uiTmpFont");
            TMP_FontAsset chosenTmp = string.IsNullOrEmpty(tmpFontPath) ? null : AssetDatabase.LoadAssetAtPath<TMP_FontAsset>(tmpFontPath);
            if (!string.IsNullOrEmpty(tmpFontPath) && chosenTmp == null)
                throw new ArgumentException("TMP font asset missing: " + tmpFontPath);
            BuildWithResources(manifestFile, ReadArgument("-uiName"), chosen, chosenTmp, prefab => {
                Manifest manifest = JsonUtility.FromJson<Manifest>(File.ReadAllText(manifestFile));
                VerifyPrefab(prefab, ManifestCompiler.Compile(manifest, manifestFile));
                Debug.Log("LAYERED_UGUI_VERIFIED " + AssetDatabase.GetAssetPath(prefab));
                if (Application.isBatchMode) EditorApplication.Exit(0);
            }, error => {
                Debug.LogException(error);
                if (Application.isBatchMode) EditorApplication.Exit(1);
            });
        }

        private static string ReadArgument(string name)
        {
            string[] args = Environment.GetCommandLineArgs();
            int index = Array.IndexOf(args, name);
            return index >= 0 && index + 1 < args.Length && !args[index + 1].StartsWith("-", StringComparison.Ordinal)
                ? args[index + 1] : "";
        }

        private static string Revision(UiPlan plan, byte[] manifestBytes, Object font)
        {
            string parts = string.Join(";", plan.Assets.Values.OrderBy(a => a.Id, StringComparer.Ordinal)
                .Select(a => a.Id + "=" + a.Fingerprint));
            string fontId = "";
            if (font != null)
            {
                string path = AssetDatabase.GetAssetPath(font);
                AssetDatabase.TryGetGUIDAndLocalFileIdentifier(font, out string guid, out long localId);
                fontId = guid + ":" + localId + ":" + AssetDatabase.GetAssetDependencyHash(path);
            }
            string identity = ImporterVersion + ";" + ManifestCompiler.Digest(manifestBytes) + ";" + fontId + ";" + parts;
            return "r_" + ManifestCompiler.Digest(Encoding.UTF8.GetBytes(identity)).Substring(0, 12);
        }

        private static string EnsureFolder(string parent, string name)
        {
            string path = parent + "/" + name;
            if (AssetDatabase.IsValidFolder(path)) return path;
            string guid = AssetDatabase.CreateFolder(parent, name);
            if (string.IsNullOrEmpty(guid) || AssetDatabase.GUIDToAssetPath(guid) != path)
                throw new IOException("Could not create Unity folder " + path);
            return path;
        }

        private static string ToAbsolute(string assetPath)
        {
            return Path.Combine(Path.GetDirectoryName(Application.dataPath), assetPath.Replace('/', Path.DirectorySeparatorChar));
        }

        private static void WriteMetadata(string path, byte[] bytes)
        {
            File.WriteAllBytes(ToAbsolute(path), bytes);
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
        }

        private static byte[] GetSpriteBytes(PlannedAsset asset)
        {
            byte[] bytes = File.ReadAllBytes(asset.FullPath);
            if (ManifestCompiler.Digest(bytes) != asset.Fingerprint)
                throw new IOException("PNG changed during import: " + asset.Id);
            var input = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            Texture2D output = null;
            try
            {
                if (!ImageConversion.LoadImage(input, bytes, false) || input.width != asset.Width || input.height != asset.Height)
                    throw new InvalidDataException("Could not decode PNG " + asset.Id);
                PixelRect trim = asset.Trim;
                if (trim.Width == asset.Width && trim.Height == asset.Height) return bytes;
                // PNG bounds use a top-left origin. Unity texture rows use a bottom-left origin.
                int bottom = input.height - trim.Top - trim.Height;
                Color32[] raw = input.GetPixels32();
                Color32[] pixels = new Color32[checked(trim.Width * trim.Height)];
                for (int row = 0; row < trim.Height; row++)
                    Array.Copy(raw, (bottom + row) * input.width + trim.X, pixels, row * trim.Width, trim.Width);
                if (!Array.Exists(pixels, pixel => pixel.a != 0))
                    throw new InvalidDataException("visibleBounds contains no artwork: " + asset.Id);
                output = new Texture2D(trim.Width, trim.Height, TextureFormat.RGBA32, false);
                output.SetPixels32(pixels);
                output.Apply(false, false);
                return ImageConversion.EncodeToPNG(output);
            }
            finally
            {
                Object.DestroyImmediate(input);
                if (output != null) Object.DestroyImmediate(output);
            }
        }

        private static Sprite ImportSprite(string path, byte[] png, int width, int height, int[] border, Point pivot)
        {
            if (Mathf.Max(width, height) > 16384) throw new InvalidDataException("Sprite exceeds 16384 px: " + path);
            File.WriteAllBytes(ToAbsolute(path), png);
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceSynchronousImport);
            var importer = AssetImporter.GetAtPath(path) as TextureImporter;
            if (importer == null) throw new IOException("Missing Unity texture importer for " + path);
            importer.textureType = TextureImporterType.Sprite;
            importer.spriteImportMode = SpriteImportMode.Single;
            importer.npotScale = TextureImporterNPOTScale.None;
            importer.alphaSource = TextureImporterAlphaSource.FromInput;
            importer.alphaIsTransparency = true;
            importer.mipmapEnabled = false;
            importer.sRGBTexture = true;
            importer.wrapMode = TextureWrapMode.Clamp;
            importer.filterMode = FilterMode.Bilinear;
            importer.textureCompression = TextureImporterCompression.Uncompressed;
            importer.maxTextureSize = Mathf.Max(32, Mathf.NextPowerOfTwo(Mathf.Max(width, height)));
            importer.spritePixelsPerUnit = 100;
            var settings = new TextureImporterSettings();
            importer.ReadTextureSettings(settings);
            settings.spriteMeshType = SpriteMeshType.FullRect;
            settings.spriteAlignment = (int)SpriteAlignment.Custom;
            settings.spritePivot = new Vector2(pivot.X, pivot.Y);
            importer.SetTextureSettings(settings);
            importer.spriteBorder = new Vector4(border[0], border[3], border[2], border[1]);
            importer.SaveAndReimport();
            var sprite = AssetDatabase.LoadAssetAtPath<Sprite>(path);
            if (sprite == null || !Mathf.Approximately(sprite.rect.width, width) || !Mathf.Approximately(sprite.rect.height, height))
                throw new IOException("Unity did not import the expected Sprite dimensions for " + path);
            return sprite;
        }

        private static Sprite MakeShapeSprite(string path, bool outline)
        {
            const int size = 64;
            Texture2D texture = new Texture2D(size, size, TextureFormat.RGBA32, false);
            try
            {
                var pixels = new Color32[size * size];
                for (int y = 0; y < size; y++)
                for (int x = 0; x < size; x++)
                {
                    var p = new Vector2(x + .5f - size / 2f, y + .5f - size / 2f);
                    float outer = outline ? RoundBox(p, 31, 12) : p.magnitude - 31.5f;
                    float opacity = Mathf.Clamp01(.5f - outer);
                    if (outline) opacity *= Mathf.Clamp01(.5f + RoundBox(p, 27.5f, 8.5f));
                    pixels[y * size + x] = new Color32(255, 255, 255, (byte)Mathf.RoundToInt(opacity * 255));
                }
                texture.SetPixels32(pixels);
                texture.Apply(false, false);
                return ImportSprite(path, ImageConversion.EncodeToPNG(texture), size, size,
                    outline ? new[] { 14, 14, 14, 14 } : new int[4], new Point(.5f, .5f));
            }
            finally { Object.DestroyImmediate(texture); }
        }

        private static float RoundBox(Vector2 p, float half, float radius)
        {
            var q = new Vector2(Mathf.Abs(p.x), Mathf.Abs(p.y)) - Vector2.one * (half - radius);
            return new Vector2(Mathf.Max(q.x, 0), Mathf.Max(q.y, 0)).magnitude
                + Mathf.Min(Mathf.Max(q.x, q.y), 0) - radius;
        }

        private static GameObject CreateCanvas(UiPlan plan)
        {
            var root = new GameObject("Screen_" + plan.ScreenId, typeof(RectTransform), typeof(Canvas), typeof(CanvasScaler), typeof(GraphicRaycaster));
            root.GetComponent<Canvas>().renderMode = RenderMode.ScreenSpaceOverlay;
            var scaler = root.GetComponent<CanvasScaler>();
            scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
            scaler.referenceResolution = new Vector2(plan.Width, plan.Height);
            scaler.screenMatchMode = CanvasScaler.ScreenMatchMode.Expand;
            if (plan.Options.canvasMode == "width" || plan.Options.canvasMode == "height")
            {
                scaler.screenMatchMode = CanvasScaler.ScreenMatchMode.MatchWidthOrHeight;
                scaler.matchWidthOrHeight = plan.Options.canvasMode == "height" ? 1f : 0f;
            }
            var rect = (RectTransform)new GameObject("Content", typeof(RectTransform)).transform;
            rect.SetParent(root.transform, false);
            rect.anchorMin = rect.anchorMax = rect.pivot = new Vector2(.5f, .5f);
            rect.sizeDelta = new Vector2(plan.Width, plan.Height);
            rect.anchoredPosition = Vector2.zero;
            return root;
        }

        private static RectTransform Place(string name, RectTransform parent, ScreenRect box, ScreenRect container, Point pivot)
        {
            var go = new GameObject(name, typeof(RectTransform));
            var rect = (RectTransform)go.transform;
            rect.SetParent(parent, false);
            rect.anchorMin = rect.anchorMax = new Vector2(0, 1);
            rect.pivot = new Vector2(pivot.X, pivot.Y);
            rect.sizeDelta = new Vector2(box.Width, box.Height);
            Point offset = ManifestCompiler.AnchoredTopLeft(box, container, pivot.X, pivot.Y);
            rect.anchoredPosition = new Vector2(offset.X, offset.Y);
            return rect;
        }

        private static void BuildHierarchy(UiPlan plan, RectTransform content,
            System.Collections.Generic.Dictionary<string, Sprite> sprites, Sprite disc, Sprite selection, TMP_FontAsset font)
        {
            var screen = new ScreenRect(0, 0, plan.Width, plan.Height);
            var center = new Point(.5f, .5f);
            foreach (SectionRun section in plan.Sections)
            {
                var area = Place(section.Label, content, section.Bounds, screen, center);
                PinRegion(area, section.Bounds, screen);
                LayoutRun current = null;
                RectTransform layoutContainer = null;
                foreach (ComponentRun part in section.Components)
                {
                    if (part.Layout != current)
                    {
                        current = part.Layout;
                        layoutContainer = current == null ? null : Place(current.Name, area, current.Bounds, section.Bounds, center);
                        if (layoutContainer != null) AddLayout(layoutContainer, current);
                    }
                    RectTransform parent = layoutContainer ?? area;
                    ScreenRect parentBounds = current == null ? section.Bounds : current.Bounds;
                    RectTransform widget = part.Name == null ? parent : Place(part.Name, parent, part.Bounds, parentBounds, center);
                    ScreenRect widgetBounds = part.Name == null ? parentBounds : part.Bounds;
                    if (current != null && current.Mode != "grid")
                    {
                        var item = widget.gameObject.AddComponent<LayoutElement>();
                        item.minWidth = item.preferredWidth = current.CellSize.X;
                        item.minHeight = item.preferredHeight = current.CellSize.Y;
                        item.flexibleWidth = item.flexibleHeight = 0;
                    }
                    foreach (PlannedLayer layer in part.Layers)
                    {
                        Point pivot = DirectImage(layer) ? layer.Asset.Pivot : center;
                        var host = Place(layer.Name, widget, layer.Bounds, widgetBounds, pivot);
                        if (layer.Asset != null)
                            AddVisual(layer, host, part.Name == null ? null : widget, sprites[layer.Asset.Id], disc);
                        else if (!string.IsNullOrEmpty(layer.Spec.key))
                            AddText(host, layer.Spec, font, plan.Options.FontScale);
                        else
                            AddRule(host, layer, disc, selection);
                        if (layer.Spec.hidden) host.gameObject.SetActive(false);
                    }
                }
            }
        }

        private static void PinRegion(RectTransform region, ScreenRect bounds, ScreenRect screen)
        {
            float x = bounds.X + bounds.Width * .5f;
            float y = bounds.Y + bounds.Height * .5f;
            var anchor = new Vector2(x < screen.Width / 3 ? 0 : x > screen.Width * 2 / 3 ? 1 : .5f,
                y < screen.Height / 3 ? 1 : y > screen.Height * 2 / 3 ? 0 : .5f);
            region.anchorMin = region.anchorMax = anchor;
            region.anchoredPosition = new Vector2(x - screen.Width * anchor.x, screen.Height * (1 - anchor.y) - y);
        }

        private static void AddLayout(RectTransform parent, LayoutRun layout)
        {
            if (layout.Mode == "grid")
            {
                var grid = parent.gameObject.AddComponent<GridLayoutGroup>();
                grid.cellSize = new Vector2(layout.CellSize.X, layout.CellSize.Y);
                grid.spacing = new Vector2(layout.Spacing.X, layout.Spacing.Y);
                grid.startCorner = GridLayoutGroup.Corner.UpperLeft;
                grid.startAxis = GridLayoutGroup.Axis.Horizontal;
                grid.childAlignment = TextAnchor.UpperLeft;
                grid.constraint = GridLayoutGroup.Constraint.FixedColumnCount;
                grid.constraintCount = layout.Columns;
                return;
            }
            bool row = layout.Mode == "horizontal";
            HorizontalOrVerticalLayoutGroup group = row
                ? (HorizontalOrVerticalLayoutGroup)parent.gameObject.AddComponent<HorizontalLayoutGroup>()
                : parent.gameObject.AddComponent<VerticalLayoutGroup>();
            group.childAlignment = TextAnchor.UpperLeft;
            group.spacing = row ? layout.Spacing.X : layout.Spacing.Y;
            group.childControlWidth = group.childControlHeight = true;
            group.childForceExpandWidth = group.childForceExpandHeight = false;
        }

        private static bool DirectImage(PlannedLayer layer)
        {
            if (layer.Asset == null || layer.Spec.mask == "circle" || layer.Spec.fit == "cover") return false;
            ScreenRect art = layer.VisualBounds, box = layer.Bounds;
            return art.X == box.X && art.Y == box.Y && art.Width == box.Width && art.Height == box.Height;
        }

        private static void AddVisual(PlannedLayer layer, RectTransform host, RectTransform controlRoot, Sprite sprite, Sprite disc)
        {
            LayerSpec spec = layer.Spec;
            if (spec.mask == "circle")
            {
                Image maskImage = AddImage(host, disc);
                maskImage.color = Color.white;
                host.gameObject.AddComponent<Mask>().showMaskGraphic = false;
            }
            else if (spec.fit == "cover") host.gameObject.AddComponent<RectMask2D>();

            RectTransform child = DirectImage(layer) ? host :
                Place("Img_Artwork", host, layer.VisualBounds, layer.Bounds, layer.Asset.Pivot);
            Image image = AddImage(child, sprite);
            image.color = ReadColor(spec.color, Color.white);
            if (spec.role == "meterFill")
            {
                image.type = Image.Type.Filled;
                image.fillMethod = Image.FillMethod.Horizontal;
                image.fillOrigin = (int)Image.OriginHorizontal.Left;
                image.fillAmount = layer.SpriteFillAmount;
            }
            else if (sprite.border.sqrMagnitude > 0f)
            {
                image.type = Image.Type.Sliced;
                image.pixelsPerUnitMultiplier = Mathf.Max(.01f, Mathf.Min(sprite.rect.width / layer.Asset.DisplaySize.X,
                    sprite.rect.height / layer.Asset.DisplaySize.Y));
            }

            if (layer.BuildsButton)
            {
                GameObject owner = controlRoot != null && controlRoot.GetComponent<Button>() == null
                    ? controlRoot.gameObject : host.gameObject;
                var control = owner.AddComponent<Button>();
                control.targetGraphic = image;
                control.transition = Selectable.Transition.None;
                control.interactable = !spec.disabled;
                image.raycastTarget = true;
            }
        }

        private static Image AddImage(RectTransform rect, Sprite sprite)
        {
            var image = rect.gameObject.AddComponent<Image>();
            image.sprite = sprite;
            image.raycastTarget = false;
            image.useSpriteMesh = false;
            return image;
        }

        private static Color ReadColor(string value, Color fallback)
        {
            if (string.IsNullOrWhiteSpace(value)) return fallback;
            if (!value.StartsWith("#", StringComparison.Ordinal)) value = "#" + value;
            return ColorUtility.TryParseHtmlString(value, out Color color) ? color : fallback;
        }

        private static void AddText(RectTransform rect, LayerSpec spec, TMP_FontAsset font, float scale)
        {
            var label = rect.gameObject.AddComponent<TextMeshProUGUI>();
            label.font = font;
            label.text = spec.text ?? "";
            label.fontSize = spec.fontSize * scale;
            label.raycastTarget = false;
            label.richText = false;
            label.alignment = spec.align == "center" ? TextAlignmentOptions.Midline :
                spec.align == "right" ? TextAlignmentOptions.MidlineRight : TextAlignmentOptions.MidlineLeft;
            label.color = ReadColor(spec.color, spec.style == "ink" ? new Color32(89, 56, 33, 255) :
                spec.style == "count" ? new Color32(255, 248, 230, 255) : new Color32(255, 226, 165, 255));
            label.enableAutoSizing = true;
            label.fontSizeMin = Mathf.Max(1, spec.fontSize * scale * .6f);
            label.fontSizeMax = spec.fontSize * scale;
            label.overflowMode = TextOverflowModes.Truncate;
#if GAMEUI_TMP_BUNDLED
            label.textWrappingMode = TextWrappingModes.Normal;
#else
            label.enableWordWrapping = true;
#endif
        }

        private static void AddRule(RectTransform host, PlannedLayer layer, Sprite disc, Sprite selection)
        {
            LayerSpec spec = layer.Spec;
            switch (spec.rule)
            {
                case "selection":
                    Image rim = AddImage(host, selection);
                    rim.type = Image.Type.Sliced;
                    rim.color = ReadColor(spec.color, new Color32(255, 220, 141, 255));
                    host.gameObject.SetActive(spec.active);
                    break;
                case "cooldown":
                    Image veil = AddImage(host, disc);
                    veil.type = Image.Type.Filled;
                    veil.fillMethod = Image.FillMethod.Radial360;
                    veil.fillOrigin = (int)Image.Origin360.Top;
                    veil.fillAmount = spec.fraction;
                    veil.color = ReadColor(spec.color, new Color32(11, 13, 20, 171));
                    break;
                case "xpTicks":
                    ScreenRect box = layer.Bounds;
                    for (int tick = 1; tick < 7; tick++)
                    {
                        var mark = new ScreenRect(box.X + box.Width * tick / 7, box.Y, Mathf.Min(4, box.Width / 20), box.Height);
                        Image line = AddImage(Place("Tick_" + tick, host, mark, box, new Point(.5f, .5f)), null);
                        line.color = ReadColor(spec.color, new Color32(66, 59, 48, 255));
                    }
                    break;
            }
        }

        private static void VerifyPrefab(GameObject root, UiPlan plan)
        {
            CanvasScaler scaler = root.GetComponent<CanvasScaler>();
            if (root.GetComponent<Canvas>() == null || scaler == null ||
                scaler.referenceResolution != new Vector2(plan.Width, plan.Height))
                throw new InvalidDataException("Saved prefab has an incorrect Canvas or reference resolution.");
            Transform content = root.transform.Find("Content");
            if (content == null) throw new InvalidDataException("Saved prefab has no Content.");
            var components = plan.Sections.SelectMany(section => section.Components).ToArray();
            foreach (ComponentRun part in components.Where(part => part.Layout != null))
            {
                Transform cell = content.Find(part.Path);
                if (cell == null || UseLayout(cell.parent) != part.Layout.Mode ||
                    part.Layout.Mode != "grid" && cell.GetComponent<LayoutElement>() == null)
                    throw new InvalidDataException("Saved prefab has incorrect automatic layout for " + part.Path);
            }
            var expected = components.SelectMany(part => part.Layers).ToArray();
            if (expected.Length != plan.LayerCount) throw new InvalidDataException("Planned layer count differs from manifest.");
            var expectedByNode = new System.Collections.Generic.Dictionary<RectTransform, int>();
            for (int i = 0; i < expected.Length; i++)
            {
                PlannedLayer layer = expected[i];
                var actual = content.Find(layer.Path) as RectTransform;
                if (actual == null) throw new InvalidDataException("Saved prefab is missing " + layer.Path);
                expectedByNode.Add(actual, i);
                if (actual.sizeDelta != new Vector2(layer.Bounds.Width, layer.Bounds.Height))
                    throw new InvalidDataException("Saved prefab layer size differs at index " + i);
                if (layer.Asset != null)
                {
                    Transform child = DirectImage(layer) ? actual : actual.Find("Img_Artwork");
                    Image image = child == null ? null : child.GetComponent<Image>();
                    if (image == null || image.sprite == null || !EditorUtility.IsPersistent(image.sprite))
                        throw new InvalidDataException("Saved prefab has no persistent Sprite for " + layer.Asset.Id);
                    RectTransform visual = image.rectTransform;
                    ScreenRect bounds = layer.VisualBounds;
                    Point pivot = layer.Asset.Pivot;
                    Point offset = ManifestCompiler.AnchoredTopLeft(bounds, layer.Bounds, pivot.X, pivot.Y);
                    if (visual.sizeDelta != new Vector2(bounds.Width, bounds.Height) ||
                        visual.pivot != new Vector2(pivot.X, pivot.Y) ||
                        !DirectImage(layer) && visual.anchoredPosition != new Vector2(offset.X, offset.Y))
                        throw new InvalidDataException("Saved Sprite placement differs at index " + i);
                    if (layer.Spec.role == "meterFill" && (image.type != Image.Type.Filled ||
                        image.fillMethod != Image.FillMethod.Horizontal ||
                        image.fillOrigin != (int)Image.OriginHorizontal.Left ||
                        !Mathf.Approximately(image.fillAmount, layer.SpriteFillAmount)))
                        throw new InvalidDataException("Saved prefab has wrong progress fill for " + layer.Asset.Id);
                    if (layer.Spec.role != "meterFill" && image.sprite.border.sqrMagnitude > 0 &&
                        image.type != Image.Type.Sliced)
                        throw new InvalidDataException("Saved prefab has a missing sliced image for " + layer.Asset.Id);
                    if (layer.Spec.mask == "circle" && actual.GetComponent<Mask>() == null)
                        throw new InvalidDataException("Saved prefab has a missing circle mask at index " + i);
                    if (layer.Spec.fit == "cover" && layer.Spec.mask != "circle" &&
                        actual.GetComponent<RectMask2D>() == null)
                        throw new InvalidDataException("Saved prefab has a missing cover clip at index " + i);
                    if (layer.BuildsButton)
                    {
                        Button button = actual.GetComponent<Button>() ?? actual.parent.GetComponent<Button>();
                        if (button == null || button.targetGraphic != image || button.interactable == layer.Spec.disabled)
                            throw new InvalidDataException("Saved prefab has an invalid Button or disabled state at index " + i);
                    }
                }
                else if (!string.IsNullOrEmpty(layer.Spec.key))
                {
                    var label = actual.GetComponent<TextMeshProUGUI>();
                    if (label == null || label.font == null || !EditorUtility.IsPersistent(label.font) ||
                        label.text != (layer.Spec.text ?? ""))
                        throw new InvalidDataException("Saved prefab has an invalid text layer for " + layer.Spec.key);
                }
            }
            var drawOrder = content.GetComponentsInChildren<RectTransform>(true).Where(expectedByNode.ContainsKey)
                .Select(node => expectedByNode[node]);
            if (!drawOrder.SequenceEqual(Enumerable.Range(0, expected.Length)))
                throw new InvalidDataException("Saved prefab drawing order differs from its hierarchy plan.");
        }

        private static string UseLayout(Transform container)
        {
            if (container.GetComponent<HorizontalLayoutGroup>() != null) return "horizontal";
            if (container.GetComponent<VerticalLayoutGroup>() != null) return "vertical";
            if (container.GetComponent<GridLayoutGroup>() != null) return "grid";
            return "";
        }
    }
}
