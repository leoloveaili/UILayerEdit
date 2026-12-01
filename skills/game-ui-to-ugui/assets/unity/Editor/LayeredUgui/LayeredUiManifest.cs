using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;

namespace LayeredUgui
{
    [Serializable]
    public sealed class Manifest
    {
        public int schemaVersion;
        public string screenId;
        public int[] sourceSize;
        public AssetSpec[] assets;
        public LayerSpec[] layers;
        public UguiImportOptions ugui;
    }

    [Serializable]
    public sealed class UguiImportOptions
    {
        public bool fixedLayout;
        public string imagePrefix, textPrefix, canvasMode, projectTmpFont;
        public float fontScale;

        internal float FontScale => fontScale >= .75f && fontScale <= 1.25f ? fontScale : 1f;
    }

    [Serializable]
    public sealed class AssetSpec
    {
        public string id, group, file, method, productionBatch, sha256;
        public string category, splitLevel;
        public int[] size, visibleBounds, sliceInsetsPx;
        public float[] displaySize, pivot;
        public bool keepCanvas;
    }

    [Serializable]
    public sealed class LayerSpec
    {
        public string asset, key, text, rule, role, meter, align, style, fit, mask;
        public string section, component, control, name, color;
        public string instanceId, boxSpace;
        public float[] box;
        public float fraction;
        public int fontSize, slot;
        public bool active, hidden, disabled;
    }

    public struct ScreenRect
    {
        public readonly float X, Y, Width, Height;
        public ScreenRect(float x, float y, float width, float height)
        {
            X = x; Y = y; Width = width; Height = height;
        }
        public static ScreenRect Union(ScreenRect a, ScreenRect b)
        {
            float left = Math.Min(a.X, b.X), top = Math.Min(a.Y, b.Y);
            return new ScreenRect(left, top, Math.Max(a.X + a.Width, b.X + b.Width) - left,
                Math.Max(a.Y + a.Height, b.Y + b.Height) - top);
        }
    }

    public struct Point
    {
        public readonly float X, Y;
        public Point(float x, float y) { X = x; Y = y; }
    }

    public struct PixelRect
    {
        public readonly int X, Top, Width, Height;
        public PixelRect(int x, int top, int width, int height)
        {
            X = x; Top = top; Width = width; Height = height;
        }
    }

    public sealed class PlannedAsset
    {
        public string Id, Group, Category, FullPath, Fingerprint;
        public int Width, Height;
        public PixelRect Trim;
        public int[] Border;
        public Point Pivot, DisplaySize;
    }

    public sealed class PlannedLayer
    {
        public int SourceIndex;
        public string Name, Path;
        public LayerSpec Spec;
        public ScreenRect Bounds;
        public ScreenRect VisualBounds;
        public float SpriteFillAmount;
        public bool BuildsButton;
        public PlannedAsset Asset;
    }

    public sealed class ComponentRun
    {
        public string Name, Kind, Path;
        public ScreenRect Bounds, Reference;
        public LayoutRun Layout;
        public readonly List<PlannedLayer> Layers = new List<PlannedLayer>();
    }

    public sealed class LayoutRun
    {
        public string Name, Mode;
        public ScreenRect Bounds;
        public Point CellSize, Spacing;
        public int Columns;
    }

    public sealed class SectionRun
    {
        public string Label;
        public ScreenRect Bounds;
        public readonly List<ComponentRun> Components = new List<ComponentRun>();
    }

    public sealed class UiPlan
    {
        public string ScreenId;
        public int Width, Height, LayerCount;
        public UguiImportOptions Options;
        public readonly Dictionary<string, PlannedAsset> Assets = new Dictionary<string, PlannedAsset>(StringComparer.Ordinal);
        public readonly List<SectionRun> Sections = new List<SectionRun>();
    }

    public static class ManifestCompiler
    {
        private static readonly HashSet<string> Categories = new HashSet<string>(StringComparer.Ordinal)
        {
            "Background", "Panel", "Button", "UI_Icon", "Item", "Skill", "Portrait", "Avatar_Frame",
            "Slot", "Bar", "Tab", "Popup", "Card", "Decoration", "Effect", "HUD"
        };

        public static UiPlan Compile(Manifest manifest, string manifestPath)
        {
            Require(manifest != null, "Manifest is empty.");
            int version = manifest.schemaVersion;
            Require(version >= 0 && version <= 2, "Unsupported manifest schemaVersion.");
            Require(manifest.sourceSize != null && manifest.sourceSize.Length == 2 &&
                manifest.sourceSize[0] > 0 && manifest.sourceSize[1] > 0, "sourceSize must be [width, height].");
            Require(manifest.assets != null && manifest.layers != null && manifest.layers.Length > 0,
                "Manifest requires assets and at least one layer.");

            string dir = Path.GetDirectoryName(Path.GetFullPath(manifestPath));
            var result = new UiPlan
            {
                Width = manifest.sourceSize[0], Height = manifest.sourceSize[1], LayerCount = manifest.layers.Length,
                Options = manifest.ugui ?? new UguiImportOptions(),
                ScreenId = SafeName(string.IsNullOrWhiteSpace(manifest.screenId) ? Path.GetFileName(dir) : manifest.screenId, "UiScreen")
            };
            var spritePaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (AssetSpec spec in manifest.assets)
            {
                PlannedAsset asset = ValidateAsset(spec, dir, version);
                Require(!result.Assets.ContainsKey(asset.Id), "Duplicate asset ID " + asset.Id);
                Require(spritePaths.Add(asset.Group + "/" + asset.Id), "Case-insensitive sprite path collision for " + asset.Id);
                result.Assets.Add(asset.Id, asset);
            }

            var layers = new List<PlannedLayer>();
            var instances = new HashSet<string>(StringComparer.Ordinal);
            for (int index = 0; index < manifest.layers.Length; index++)
            {
                LayerSpec layer = manifest.layers[index];
                PlannedAsset asset = ValidateLayer(layer, index, result.Assets);
                if (version >= 2 && !string.IsNullOrEmpty(layer.color))
                {
                    string color = layer.color[0] == '#' ? layer.color.Substring(1) : layer.color;
                    Require((color.Length == 6 || color.Length == 8) &&
                        Array.TrueForAll(color.ToCharArray(), Uri.IsHexDigit), "Invalid color at index " + index);
                }
                if (version >= 2 || !string.IsNullOrEmpty(layer.instanceId))
                    Require(!string.IsNullOrWhiteSpace(layer.instanceId) &&
                        layer.instanceId == SafeName(layer.instanceId, "") && instances.Add(layer.instanceId),
                        "Invalid or duplicate instanceId at index " + index);
                var rect = new ScreenRect(layer.box[0], layer.box[1], layer.box[2], layer.box[3]);
                float spriteFill = layer.fraction;
                ScreenRect visual = asset == null ? rect : MapImage(rect, asset, layer, version, out spriteFill);
                layers.Add(new PlannedLayer
                {
                    SourceIndex = index, Spec = layer, Asset = asset, Bounds = rect,
                    VisualBounds = visual, SpriteFillAmount = spriteFill
                });
            }
            HierarchyPlanner.Build(result, layers, version >= 2);
            return result;
        }

        private static PlannedAsset ValidateAsset(AssetSpec spec, string dir, int version)
        {
            Require(spec != null && !string.IsNullOrWhiteSpace(spec.id) && spec.id == SafeName(spec.id, ""),
                "Asset ID must consist of letters, digits, hyphens, or underscores.");
            string group = string.IsNullOrEmpty(spec.group) ? "common" : spec.group;
            Require(group == SafeName(group, ""), "Invalid asset group for " + spec.id);
            Require(version < 2 || Categories.Contains(spec.category),
                "Invalid category for " + spec.id);
            Require(version < 2 ||
                spec.splitLevel == "L0" || spec.splitLevel == "L1" || spec.splitLevel == "L2",
                "Invalid splitLevel for " + spec.id);
            string file = ResolvePng(dir, spec.file);
            byte[] bytes = File.ReadAllBytes(file);
            int width = ReadBigEndian(bytes, 16), height = ReadBigEndian(bytes, 20);
            Require(width > 0 && height > 0 && bytes.Length >= 33 &&
                bytes[0] == 137 && bytes[1] == 80 && bytes[2] == 78 && bytes[3] == 71 &&
                bytes[4] == 13 && bytes[5] == 10 && bytes[6] == 26 && bytes[7] == 10 &&
                bytes[12] == 73 && bytes[13] == 72 && bytes[14] == 68 && bytes[15] == 82,
                "Invalid PNG header " + spec.id);
            if (spec.size != null && spec.size.Length != 0)
                Require(spec.size.Length == 2 && spec.size[0] == width && spec.size[1] == height, "PNG dimensions changed for " + spec.id);
            string fingerprint = Digest(bytes);
            if (!string.IsNullOrEmpty(spec.sha256))
                Require(string.Equals(spec.sha256, fingerprint, StringComparison.OrdinalIgnoreCase), "SHA-256 mismatch for " + spec.id);

            bool preserveCanvas = spec.keepCanvas || spec.productionBatch == "runtime" ||
                (!string.IsNullOrEmpty(spec.method) && (spec.method.StartsWith("运行时", StringComparison.Ordinal) ||
                spec.method.StartsWith("原像素", StringComparison.Ordinal)));
            var trim = new PixelRect(0, 0, width, height);
            int[] b = spec.visibleBounds;
            if (b != null && b.Length != 0)
            {
                Require(b.Length == 4 && b[0] >= 0 && b[1] >= 0 && b[2] <= width && b[3] <= height &&
                    b[2] > b[0] && b[3] > b[1], "Invalid visibleBounds for " + spec.id);
                if (!preserveCanvas) trim = new PixelRect(b[0], b[1], b[2] - b[0], b[3] - b[1]);
            }
            int[] border = spec.sliceInsetsPx;
            if (border == null || border.Length == 0) border = new int[4];
            Require(border.Length == 4 && Array.TrueForAll(border, x => x >= 0) &&
                (long)border[0] + border[2] < trim.Width && (long)border[1] + border[3] < trim.Height,
                "Invalid sliceInsetsPx for " + spec.id);
            Point pivot = ReadPoint(spec.pivot, new Point(.5f, .5f), "pivot", spec.id, true);
            Point display = ReadPoint(spec.displaySize, new Point(trim.Width, trim.Height), "displaySize", spec.id, false);
            return new PlannedAsset { Id = spec.id, Group = group, Category = spec.category, FullPath = file, Fingerprint = fingerprint, Width = width,
                Height = height, Trim = trim, Border = border, Pivot = pivot, DisplaySize = display };
        }

        private static Point ReadPoint(float[] values, Point fallback, string field, string id, bool normalized)
        {
            if (values == null || values.Length == 0) return fallback;
            Require(values.Length == 2 && Array.TrueForAll(values, Finite) &&
                (normalized ? values[0] >= 0 && values[1] >= 0 && values[0] <= 1 && values[1] <= 1 :
                values[0] > 0 && values[1] > 0), "Invalid " + field + " for " + id);
            return new Point(values[0], values[1]);
        }

        private static PlannedAsset ValidateLayer(LayerSpec layer, int index, Dictionary<string, PlannedAsset> assets)
        {
            Require(layer != null && layer.box != null && layer.box.Length == 4 && Array.TrueForAll(layer.box, Finite) &&
                layer.box[2] > 0 && layer.box[3] > 0, "Invalid layer box at index " + index);
            bool art = !string.IsNullOrWhiteSpace(layer.asset), text = !string.IsNullOrWhiteSpace(layer.key),
                 drawable = !string.IsNullOrWhiteSpace(layer.rule);
            Require((art ? 1 : 0) + (text ? 1 : 0) + (drawable ? 1 : 0) == 1, "Layer needs one of asset, key, or rule at " + index);
            Require(string.IsNullOrEmpty(layer.fit) || (art && (layer.fit == "contain" || layer.fit == "cover" || layer.fit == "stretch")),
                "Unknown fit at " + index);
            Require(string.IsNullOrEmpty(layer.boxSpace) || (art && (layer.boxSpace == "canvas" || layer.boxSpace == "sprite")),
                "Unknown boxSpace at " + index);
            Require(string.IsNullOrEmpty(layer.mask) || (art && layer.mask == "circle"), "Unknown mask at " + index);
            Require(string.IsNullOrEmpty(layer.control) || (art && layer.control == "button"), "Unsupported control at " + index);
            Require(!layer.disabled || (art && IsButton(layer)), "Disabled must be attached to a button at " + index);
            if (text) Require(layer.fontSize > 0, "Text fontSize must be positive for " + layer.key);
            if (drawable) Require(layer.rule == "selection" || layer.rule == "cooldown" || layer.rule == "xpTicks",
                "Unknown drawing rule " + layer.rule);
            if (layer.role == "meterFill" || layer.rule == "cooldown")
                Require(Finite(layer.fraction) && layer.fraction >= 0 && layer.fraction <= 1, "Invalid fraction at " + index);
            PlannedAsset asset = null;
            if (art)
                Require(assets.TryGetValue(layer.asset, out asset), "Unknown asset " + layer.asset + " at " + index);
            return asset;
        }

        public static Point AnchoredTopLeft(ScreenRect child, ScreenRect parent, float pivotX, float pivotY)
        {
            return new Point(child.X - parent.X + child.Width * pivotX,
                -(child.Y - parent.Y + child.Height * (1f - pivotY)));
        }

        public static ScreenRect Fit(ScreenRect box, int width, int height, string mode)
        {
            if (mode != "contain" && mode != "cover") return box;
            float sx = box.Width / width, sy = box.Height / height;
            float scale = mode == "contain" ? Math.Min(sx, sy) : Math.Max(sx, sy);
            float w = width * scale, h = height * scale;
            return new ScreenRect(box.X + (box.Width - w) / 2, box.Y + (box.Height - h) / 2, w, h);
        }

        public static ScreenRect MapImage(ScreenRect box, PlannedAsset asset, LayerSpec layer, int version, out float spriteFill)
        {
            bool canvas = string.IsNullOrEmpty(layer.boxSpace) ? version >= 2 : layer.boxSpace == "canvas";
            string fit = string.IsNullOrEmpty(layer.fit) ? (version >= 2 ? "contain" : "stretch") : layer.fit;
            PixelRect trim = asset.Trim;
            spriteFill = layer.fraction;
            if (!canvas) return Fit(box, trim.Width, trim.Height, fit);

            ScreenRect fittedCanvas = Fit(box, asset.Width, asset.Height, fit);
            float sx = fittedCanvas.Width / asset.Width;
            float sy = fittedCanvas.Height / asset.Height;
            if (layer.role == "meterFill")
                spriteFill = Math.Max(0f, Math.Min(1f, (asset.Width * layer.fraction - trim.X) / trim.Width));
            return new ScreenRect(fittedCanvas.X + trim.X * sx, fittedCanvas.Y + trim.Top * sy,
                trim.Width * sx, trim.Height * sy);
        }

        public static bool IsButton(LayerSpec spec)
        {
            return spec.control == "button" || spec.role == "inventorySlot" || spec.role == "categoryBg" || spec.role == "actionBg";
        }

        public static string SafeName(string value, string fallback)
        {
            if (string.IsNullOrWhiteSpace(value)) return fallback;
            var builder = new System.Text.StringBuilder();
            foreach (char ch in value.Trim())
            {
                builder.Append(char.IsLetterOrDigit(ch) || ch == '-' || ch == '_' ? ch : '_');
                if (builder.Length == 80) break;
            }
            string result = builder.ToString().Trim('_', '-');
            return result.Length == 0 ? fallback : result;
        }

        private static string ResolvePng(string dir, string relative)
        {
            Require(!string.IsNullOrWhiteSpace(relative) && !Path.IsPathRooted(relative) && !relative.Contains(":"),
                "Unsafe PNG path " + relative);
            string normalized = relative.Replace('\\', '/');
            Require(Array.TrueForAll(normalized.Split('/'), part => part.Length != 0 && part != ".." && part != ".") &&
                string.Equals(Path.GetExtension(normalized), ".png", StringComparison.OrdinalIgnoreCase),
                "Unsafe PNG path " + relative);
            string file = Path.GetFullPath(Path.Combine(dir, normalized));
            string prefix = dir.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;
            Require(file.StartsWith(prefix, Path.DirectorySeparatorChar == '\\' ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal),
                "Unsafe PNG path " + relative);
            Require(File.Exists(file), "Missing PNG " + relative);
            return file;
        }

        private static int ReadBigEndian(byte[] bytes, int index)
        {
            if (bytes.Length < index + 4) return 0;
            return (bytes[index] << 24) | (bytes[index + 1] << 16) | (bytes[index + 2] << 8) | bytes[index + 3];
        }

        public static string Digest(byte[] bytes)
        {
            using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
        }

        private static bool Finite(float f) { return !float.IsNaN(f) && !float.IsInfinity(f); }
        private static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidDataException(message);
        }
    }
}
