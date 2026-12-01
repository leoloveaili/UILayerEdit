using System;
using System.IO;
using System.Linq;
using TMPro;
using UnityEditor;
using UnityEngine;
using UnityEngine.TextCore.LowLevel;
using PackageInfo = UnityEditor.PackageManager.PackageInfo;

namespace LayeredUgui.Editor
{
    internal static class LayeredUiText
    {
        internal const string BundledFont = "Assets/LayeredUgui/Fonts/NotoSerifSC-Regular.otf";
        private static bool importing;

        internal static bool ResourcesReady => Resources.Load<TMP_Settings>("TMP Settings") != null;

        internal static void WithResources(Action build, Action<Exception> failure)
        {
            if (ResourcesReady)
            {
                try { build(); }
                catch (Exception error) { failure(error); }
                return;
            }
            if (importing)
            {
                failure(new InvalidOperationException("TMP Essential Resources are already being imported."));
                return;
            }
            PackageInfo package = PackageInfo.FindForAssembly(typeof(TMP_FontAsset).Assembly);
            string essentials = package == null ? "" :
                Path.Combine(package.resolvedPath, "Package Resources", "TMP Essential Resources.unitypackage");
            if (!File.Exists(essentials))
            {
                failure(new InvalidOperationException("TMP Essential Resources are missing from the installed TextMeshPro package."));
                return;
            }

            importing = true;
            double deadline = EditorApplication.timeSinceStartup + 90;
            void StopWatching()
            {
                importing = false;
                AssetDatabase.importPackageFailed -= OnFailed;
                AssetDatabase.importPackageCancelled -= OnCancelled;
                EditorApplication.update -= Watch;
            }
            void Fail(string message)
            {
                StopWatching();
                failure(new InvalidOperationException(message));
            }
            bool IsEssentials(string name) =>
                string.Equals(Path.GetFileNameWithoutExtension(name), "TMP Essential Resources", StringComparison.OrdinalIgnoreCase);
            void OnFailed(string name, string message)
            {
                if (IsEssentials(name)) Fail("Could not import TMP Essential Resources: " + message);
            }
            void OnCancelled(string name)
            {
                if (IsEssentials(name)) Fail("TMP Essential Resources import was cancelled.");
            }
            void Watch()
            {
                if (ResourcesReady && !EditorApplication.isUpdating && !EditorApplication.isCompiling)
                {
                    StopWatching();
                    try { build(); }
                    catch (Exception error) { failure(error); }
                }
                else if (EditorApplication.timeSinceStartup >= deadline)
                    Fail("TMP Essential Resources did not finish importing. Check Unity's Console.");
            }
            AssetDatabase.importPackageFailed += OnFailed;
            AssetDatabase.importPackageCancelled += OnCancelled;
            EditorApplication.update += Watch;
            try
            {
#if UNITY_6000_6_OR_NEWER
                UnityEditor.AssetPackage.Package.Import(essentials, false);
#else
                AssetDatabase.ImportPackage(essentials, false);
#endif
            }
            catch (Exception error)
            {
                StopWatching();
                failure(error);
            }
        }

        internal static TMP_FontAsset CreateFont(string path, Font source, PlannedLayer[] layers)
        {
            if (Shader.Find("TextMeshPro/Mobile/Distance Field") == null)
                throw new InvalidOperationException("The TextMeshPro distance field shader is unavailable. Check TMP Essential Resources.");
            TMP_FontAsset font = TMP_FontAsset.CreateFontAsset(source, 48, 6, GlyphRenderMode.SDFAA,
                2048, 2048, AtlasPopulationMode.Dynamic, true);
            if (font == null || font.material == null)
                throw new InvalidOperationException("TextMeshPro could not create a font from " + source.name);
            font.name = "Labels";
            AssetDatabase.CreateAsset(font, path);
            CheckGlyphs(font, layers);
            AssetDatabase.AddObjectToAsset(font.material, font);
            for (int index = 0; index < font.atlasTextureCount; index++)
            {
                Texture2D texture = font.atlasTextures[index];
                texture.name = "Labels Atlas " + index;
                AssetDatabase.AddObjectToAsset(texture, font);
            }
            EditorUtility.SetDirty(font);
            AssetDatabase.SaveAssets();
            return font;
        }

        internal static void CheckGlyphs(TMP_FontAsset font, PlannedLayer[] layers)
        {
            string characters = string.Concat(layers.Where(layer => !string.IsNullOrEmpty(layer.Spec.key))
                .Select(layer => layer.Spec.text ?? ""));
            if (!font.HasCharacters(characters.Replace("\n", "").Replace("\r", "").Replace("\t", ""),
                out uint[] missing, true, true))
            {
                string examples = missing == null ? "font lookup unavailable" :
                    string.Join(", ", missing.Distinct().Take(8).Select(code => "U+" + code.ToString("X4")));
                Debug.LogWarning("Layered UGUI: some label glyphs are missing from the TMP font and its fallbacks (" + examples + ").");
            }
        }
    }
}
