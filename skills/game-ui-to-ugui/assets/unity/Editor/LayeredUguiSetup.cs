using System;
using UnityEditor;
using UnityEditor.PackageManager;
using UnityEditor.PackageManager.Requests;
using UnityEngine;

namespace LayeredUgui.Setup
{
    internal static class LayeredUguiSetup
    {
        private const string UnityUi = "com.unity.ugui";
        private const string TextMeshPro = "com.unity.textmeshpro";
        private static AddAndRemoveRequest install;

        [MenuItem("Tools/Game UI/Install Unity UI and TextMeshPro...")]
        private static void InstallUnityUi()
        {
            if (install != null) return;
            var ui = FindInstalled(UnityUi);
            bool bundled = ui != null && Version.TryParse(ui.version.Split('-')[0], out Version version) && version.Major >= 2;
#if UNITY_2023_2_OR_NEWER
            if (ui == null) bundled = true;
#endif
            bool needsTmp = !bundled && FindInstalled(TextMeshPro) == null;
            string[] packages = ui == null
                ? (needsTmp ? new[] { UnityUi, TextMeshPro } : new[] { UnityUi })
                : (needsTmp ? new[] { TextMeshPro } : Array.Empty<string>());
            if (packages.Length == 0)
            {
                EditorUtility.DisplayDialog("Game UI", "Unity UI and TextMeshPro are available. Use Tools > Game UI > Build UGUI From Manifest.", "OK");
                return;
            }
            if (!EditorUtility.DisplayDialog("Install Game UI dependencies",
                "Install the compatible versions of " + string.Join(", ", packages) + "?", "Install", "Cancel")) return;

            install = Client.AddAndRemove(packages);
            EditorApplication.update += CheckInstallation;
        }

        private static UnityEditor.PackageManager.PackageInfo FindInstalled(string name)
        {
            return UnityEditor.PackageManager.PackageInfo.FindForAssetPath("Packages/" + name + "/package.json");
        }

        private static void CheckInstallation()
        {
            if (!install.IsCompleted) return;
            EditorApplication.update -= CheckInstallation;
            var result = install;
            install = null;
            if (result.Status == StatusCode.Success)
                Debug.Log("Game UI dependencies installed. After compilation, use Tools > Game UI > Build UGUI From Manifest.");
            else
                Debug.LogError("Could not install Game UI dependencies. Check Window > Package Manager. " + result.Error?.message);
        }
    }
}
