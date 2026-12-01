using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace LayeredUgui
{
    internal static class HierarchyPlanner
    {
        private const float MeasuredTolerance = 1.001f;

        internal static void Build(UiPlan plan, List<PlannedLayer> layers, bool allowGroupingAcrossLayers)
        {
            var anchors = new List<(ScreenRect Bounds, string Name)>();
            SectionRun section = null;
            for (int index = 0; index < layers.Count; index++)
            {
                PlannedLayer layer = layers[index];
                string sectionName = SectionName(layer, anchors);
                if (section == null || section.Label != sectionName)
                {
                    section = new SectionRun { Label = sectionName, Bounds = layer.Bounds };
                    plan.Sections.Add(section);
                }
                else section.Bounds = ScreenRect.Union(section.Bounds, layer.Bounds);
                string kind = Kind(layer);
                if (kind == null && layer.Asset?.Category == "UI_Icon" && index + 1 < layers.Count &&
                    HasSideLabel(layer.Bounds, layers[index + 1]))
                    kind = "Entry";
                if (IsRegion(layer) || kind == "Button")
                    anchors.Add((layer.Bounds, sectionName));
                AddToSection(section, layer, kind, allowGroupingAcrossLayers);
            }

            var rootNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (SectionRun run in plan.Sections)
            {
                if (!plan.Options.fixedLayout) PlanLayouts(run.Components);
                run.Label = Unique(run.Label, rootNames);
                AssignPaths(run, plan.Options);
            }
        }

        private static string SectionName(PlannedLayer layer, List<(ScreenRect Bounds, string Name)> anchors)
        {
            if (IsSpecific(layer.Spec.section)) return ManifestCompiler.SafeName(layer.Spec.section, "Group");
            string category = layer.Asset?.Category;
            string id = layer.Asset?.Id;
            if (category == "Background") return "Background";
            if (category == "HUD") return "Hud_" + AssetName(id, "hud");
            if (category == "Panel" || category == "Popup")
                return (category == "Popup" ? "Popup_" : "Panel_") + AssetName(id, "panel", "popup");

            string owner = null;
            // Equal-sized regions prefer the most recent drawable below this layer.
            float smallest = float.MaxValue;
            foreach (var anchor in anchors)
            {
                float area = anchor.Bounds.Width * anchor.Bounds.Height;
                if (area <= smallest && Contains(anchor.Bounds, layer.Bounds))
                {
                    owner = anchor.Name;
                    smallest = area;
                }
            }
            if (owner != null) return owner;
            if (category == "Effect") return "Feedback_" + AssetName(id, "effect", "fx");
            if (category == "Decoration") return "Decoration_" + AssetName(id, "deco", "decoration");
            if (id != null && id.StartsWith("icon_nav_", StringComparison.Ordinal)) return "Navigation";
            if (id != null && id.StartsWith("button_menu", StringComparison.Ordinal)) return "Menu";
            if (Kind(layer) == "Button") return "Controls";
            string key = layer.Spec.key ?? "";
            int dot = key.IndexOf('.');
            if (dot > 0 && !key.StartsWith("instance_", StringComparison.Ordinal))
                return Pascal(key.Substring(0, dot));
            return Pascal(layer.Asset?.Group ?? "Labels");
        }

        private static bool IsRegion(PlannedLayer layer)
        {
            string category = layer.Asset?.Category;
            return category == "HUD" || category == "Panel" || category == "Popup" ||
                category == "Decoration" || category == "Effect";
        }

        private static void AddToSection(SectionRun section, PlannedLayer layer, string kind, bool allowReorder)
        {
            List<ComponentRun> parts = section.Components;
            string explicitName = IsSpecific(layer.Spec.component)
                ? ManifestCompiler.SafeName(layer.Spec.component, "Control") : LegacyComponent(layer.Spec);
            ComponentRun part = null;
            if (!string.IsNullOrEmpty(explicitName))
                part = parts.LastOrDefault(candidate => candidate.Name == explicitName);
            else if (kind == null || kind == "Item")
                part = parts.Where(candidate => candidate.Kind != null && Owns(candidate, layer))
                    .OrderBy(candidate => candidate.Reference.Width * candidate.Reference.Height).FirstOrDefault();

            if (part != null && part != parts.LastOrDefault() && (!allowReorder || CrossesOverlappingLayer(parts, part, layer)))
                part = null;
            if (part == null)
            {
                string name = explicitName ?? ComponentName(kind, layer, section);
                if (name == null && parts.Count > 0 && parts[parts.Count - 1].Name == null)
                    part = parts[parts.Count - 1];
                else
                {
                    part = new ComponentRun { Name = name, Kind = kind, Bounds = layer.Bounds, Reference = layer.Bounds };
                    parts.Add(part);
                }
            }
            if (part.Kind == null && kind != null)
            {
                part.Kind = kind;
                part.Reference = layer.Bounds;
            }
            part.Bounds = ScreenRect.Union(part.Bounds, layer.Bounds);
            layer.BuildsButton = ManifestCompiler.IsButton(layer.Spec) ||
                (layer.Asset?.Category == "Button" && part.Layers.Count == 0);
            part.Layers.Add(layer);
        }

        private static string LegacyComponent(LayerSpec spec)
        {
            if (spec.role == "inventorySlot" || spec.role == "inventoryArt" || spec.role == "inventoryCount" ||
                spec.role == "inventorySelection" || spec.role == "inventoryFx") return "Slot_Inventory_" + Index(spec.slot + 1);
            if (spec.role == "categoryBg" || spec.role == "categoryIcon" || spec.role == "categoryText")
                return "Tab_Category_" + Index(spec.slot + 1);
            return null;
        }

        private static bool Owns(ComponentRun part, PlannedLayer layer)
        {
            ScreenRect parent = part.Reference, child = layer.Bounds;
            if (part.Kind == "Entry")
                return part.Layers.Count == 1 && HasSideLabel(parent, layer);
            if (Contains(parent, child))
                return layer.Asset?.Category != "HUD" && layer.Asset?.Category != "Panel" && layer.Asset?.Category != "Popup";
            if (layer.Asset != null || string.IsNullOrEmpty(layer.Spec.key) || part.Kind == "Button") return false;
            float center = child.X + child.Width * .5f;
            return center >= parent.X && center <= parent.X + parent.Width && child.Y >= parent.Y &&
                child.Y <= parent.Y + parent.Height + Math.Min(24f, parent.Height * .4f);
        }

        private static bool HasSideLabel(ScreenRect icon, PlannedLayer label)
        {
            if (string.IsNullOrEmpty(label.Spec.key)) return false;
            ScreenRect box = label.Bounds;
            float gap = box.X - (icon.X + icon.Width);
            return gap >= 0 && gap <= Math.Min(24f, icon.Width * .45f) &&
                Math.Abs((box.Y + box.Height * .5f) - (icon.Y + icon.Height * .5f)) <= icon.Height * .25f;
        }

        private static bool CrossesOverlappingLayer(List<ComponentRun> parts, ComponentRun destination, PlannedLayer layer)
        {
            ScreenRect moved = DrawBounds(layer);
            for (int index = parts.Count - 1; parts[index] != destination; index--)
                foreach (PlannedLayer crossed in parts[index].Layers)
                    if (Overlaps(moved, DrawBounds(crossed))) return true;
            return false;
        }

        private static ScreenRect DrawBounds(PlannedLayer layer)
        {
            return layer.Spec.fit == "cover" || layer.Spec.mask == "circle"
                ? layer.Bounds : ScreenRect.Union(layer.Bounds, layer.VisualBounds);
        }

        private static bool Contains(ScreenRect parent, ScreenRect child)
        {
            return child.X >= parent.X - MeasuredTolerance && child.Y >= parent.Y - MeasuredTolerance &&
                child.X + child.Width <= parent.X + parent.Width + MeasuredTolerance &&
                child.Y + child.Height <= parent.Y + parent.Height + MeasuredTolerance;
        }

        private static bool Overlaps(ScreenRect a, ScreenRect b)
        {
            return a.X < b.X + b.Width && b.X < a.X + a.Width &&
                a.Y < b.Y + b.Height && b.Y < a.Y + a.Height;
        }

        private static string Kind(PlannedLayer layer)
        {
            string category = layer.Asset?.Category;
            if (category == "Slot" || layer.Spec.role == "inventorySlot") return "Slot";
            if (category == "Button" || category == "Tab" || ManifestCompiler.IsButton(layer.Spec)) return "Button";
            if (category == "Bar" && layer.Spec.role != "meterFill") return "Bar";
            if (category == "Item" || category == "Card") return "Item";
            return null;
        }

        private static string ComponentName(string kind, PlannedLayer layer, SectionRun section)
        {
            if (kind == null) return null;
            string id = layer.Asset?.Id ?? "control";
            string label = AssetName(id, "button", "btn", "slot", "bar", "item", "card", "tab", "icon");
            if (kind == "Bar" && label.EndsWith("Track", StringComparison.Ordinal))
                label = label.Substring(0, label.Length - "Track".Length);
            if (kind == "Slot") return "Slot_" + label + "_" + Index(section.Components.Count(part => part.Kind == kind) + 1);
            if (kind == "Button" && section.Label.EndsWith("DialogOption", StringComparison.Ordinal))
                return "Btn_Option_" + Index(section.Components.Count(part => part.Kind == kind) + 1);
            return (kind == "Button" ? "Btn" : kind) + "_" + (label.Length == 0 ? "Control" : label);
        }

        private static void PlanLayouts(List<ComponentRun> parts)
        {
            for (int first = 0; first < parts.Count;)
            {
                string kind = parts[first].Kind;
                int end = first + 1;
                if (kind == "Slot" || kind == "Button" || kind == "Item" || kind == "Entry")
                {
                    while (end < parts.Count && parts[end].Kind == kind) end++;
                    int count = end - first;
                    if (count >= 2)
                    {
                        var sequence = parts.GetRange(first, count);
                        LayoutRun layout = Measure(sequence, kind == "Entry");
                        if (layout != null) ApplyLayout(sequence, layout, kind);
                    }
                }
                first = end;
            }
        }

        private static LayoutRun Measure(List<ComponentRun> sequence, bool preferFullRowWidth)
        {
            ScreenRect first = sequence[0].Reference;
            int count = sequence.Count;
            if (sequence.Any(part => !Near(part.Reference.Height, first.Height)))
                return null;
            ScreenRect last = sequence[count - 1].Reference;
            int columns = sequence.TakeWhile(part => Near(part.Reference.Y, first.Y)).Count();
            if (columns == 1 && preferFullRowWidth)
            {
                float height = (last.Y - first.Y) / (count - 1);
                return MeasureGrid(sequence, 1, count, first.Width, height, "vertical");
            }
            if (sequence.Any(part => !Near(part.Reference.Width, first.Width))) return null;
            if (columns == count)
                return MeasureGrid(sequence, count, 1, (last.X - first.X) / (count - 1), first.Height, "horizontal");
            if (columns == 1)
                return MeasureGrid(sequence, 1, count, first.Width, (last.Y - first.Y) / (count - 1), "vertical");
            if (count % columns != 0 || count / columns < 2) return null;
            int rows = count / columns;
            return MeasureGrid(sequence, columns, rows, (last.X - first.X) / (columns - 1),
                (last.Y - first.Y) / (rows - 1), "grid");
        }

        private static LayoutRun MeasureGrid(List<ComponentRun> sequence, int columns, int rows, float dx, float dy, string mode)
        {
            ScreenRect first = sequence[0].Reference;
            if (sequence.Any(part => part.Bounds.X < part.Reference.X || part.Bounds.Y < part.Reference.Y))
                return null;
            float cellWidth = sequence.Max(part => part.Bounds.X + part.Bounds.Width - part.Reference.X);
            float cellHeight = sequence.Max(part => part.Bounds.Y + part.Bounds.Height - part.Reference.Y);
            if ((columns > 1 && dx < cellWidth) || (rows > 1 && dy < cellHeight)) return null;
            for (int index = 0; index < sequence.Count; index++)
            {
                ScreenRect item = sequence[index].Reference;
                if (!Near(item.X, first.X + index % columns * dx) || !Near(item.Y, first.Y + index / columns * dy))
                    return null;
            }
            return new LayoutRun
            {
                Mode = mode, Columns = columns, CellSize = new Point(cellWidth, cellHeight),
                Spacing = new Point(columns > 1 ? dx - cellWidth : 0, rows > 1 ? dy - cellHeight : 0),
                Bounds = new ScreenRect(first.X, first.Y, (columns - 1) * dx + cellWidth, (rows - 1) * dy + cellHeight)
            };
        }

        private static void ApplyLayout(List<ComponentRun> sequence, LayoutRun layout, string kind)
        {
            layout.Name = (kind == "Slot" ? "Slots" : kind == "Button" ? "Options" : kind == "Entry" ? "Entries" : "Items") +
                (layout.Mode == "horizontal" ? "Row" : layout.Mode == "vertical" ? "Column" : "Grid");
            for (int index = 0; index < sequence.Count; index++)
            {
                ComponentRun part = sequence[index];
                part.Layout = layout;
                float x = layout.Bounds.X + index % layout.Columns * (layout.CellSize.X + layout.Spacing.X);
                float y = layout.Bounds.Y + index / layout.Columns * (layout.CellSize.Y + layout.Spacing.Y);
                part.Bounds = new ScreenRect(x, y, layout.CellSize.X, layout.CellSize.Y);
            }
        }

        private static bool Near(float actual, float expected) => Math.Abs(actual - expected) <= MeasuredTolerance;

        private static void AssignPaths(SectionRun section, UguiImportOptions options)
        {
            var sectionNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var layoutNames = new Dictionary<LayoutRun, HashSet<string>>();
            foreach (ComponentRun part in section.Components)
            {
                string path = section.Label;
                HashSet<string> siblings = sectionNames;
                if (part.Layout != null)
                {
                    if (!layoutNames.TryGetValue(part.Layout, out siblings))
                    {
                        part.Layout.Name = Unique(part.Layout.Name, sectionNames);
                        layoutNames.Add(part.Layout, siblings = new HashSet<string>(StringComparer.OrdinalIgnoreCase));
                    }
                    path += "/" + part.Layout.Name;
                }
                if (part.Name != null)
                {
                    part.Name = Unique(part.Name, siblings);
                    path += "/" + part.Name;
                    siblings = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                }
                part.Path = path;
                bool firstText = true;
                foreach (PlannedLayer layer in part.Layers)
                {
                    string name = ManifestCompiler.SafeName(layer.Spec.name, "");
                    if (!IsSpecific(name))
                    {
                        name = LayerName(layer, part, firstText);
                        if (name.StartsWith("Img_", StringComparison.Ordinal))
                            name = ManifestCompiler.SafeName(options.imagePrefix, "Img") + name.Substring(3);
                        else if (name.StartsWith("Txt_", StringComparison.Ordinal))
                            name = ManifestCompiler.SafeName(options.textPrefix, "Txt") + name.Substring(3);
                    }
                    layer.Name = Unique(name, siblings);
                    layer.Path = path + "/" + layer.Name;
                    if (!string.IsNullOrEmpty(layer.Spec.key)) firstText = false;
                }
            }
        }

        private static string LayerName(PlannedLayer layer, ComponentRun part, bool firstText)
        {
            LayerSpec spec = layer.Spec;
            if (layer.Asset == null)
            {
                if (string.IsNullOrEmpty(spec.key)) return "Fx_" + Pascal(spec.rule);
                string key = spec.key.Split('.').Last();
                if (IsSpecific(key) && key != "text") return "Txt_" + Pascal(key);
                string text = spec.text ?? "";
                if (part.Kind == "Button" || part.Kind == "Item") return "Txt_Label";
                if (part.Kind == "Slot" && text.Length == 1 && text[0] >= 'A' && text[0] <= 'Z') return "Txt_Hotkey";
                if (part.Kind == "Bar" || text.Contains("/") && text.All(ch => char.IsDigit(ch) || ch == '/' || char.IsWhiteSpace(ch)))
                    return "Txt_Value";
                if (text.Length > 0 && text.All(char.IsDigit)) return "Txt_Count";
                if (part.Kind == "Entry") return "Txt_Label";
                if (text.Length > 24) return "Txt_Body";
                return firstText ? "Txt_Title" : "Txt_Label";
            }
            string id = layer.Asset.Id;
            switch (layer.Asset.Category)
            {
                case "Slot":
                case "Panel":
                case "Popup":
                case "HUD":
                case "Button":
                case "Background": return "Img_Background";
                case "Bar": return spec.role == "meterFill" ? "Img_Fill" : "Img_Track";
                case "Portrait": return "Img_Portrait";
                case "Avatar_Frame": return "Img_AvatarFrame";
                case "UI_Icon":
                case "Skill":
                case "Item": return "Icon_" + AssetName(id, "icon", "item");
                case "Effect": return "Fx_" + AssetName(id, "effect", "fx");
                default: return "Img_" + AssetName(id, "deco");
            }
        }

        private static bool IsSpecific(string name)
        {
            switch ((name ?? "").Trim().ToLowerInvariant())
            {
                case "": case "界面": case "内容": case "常规": case "未命名": case "ui": case "interface":
                case "content": case "common": case "graphics": case "default": case "layer": return false;
                default: return !name.StartsWith("instance_", StringComparison.OrdinalIgnoreCase);
            }
        }

        private static string AssetName(string id, params string[] prefixes)
        {
            var words = id.Split('_', '-').ToList();
            if (words.Count > 1 && prefixes.Contains(words[0])) words.RemoveAt(0);
            if (words.Count > 1 && words[words.Count - 1] == "panel") words.RemoveAt(words.Count - 1);
            return Pascal(string.Join("_", words));
        }

        private static string Pascal(string value)
        {
            string safe = ManifestCompiler.SafeName(value, "Group");
            return string.Concat(safe.Split(new[] { '_', '-' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(word => char.ToUpperInvariant(word[0]) + word.Substring(1)));
        }

        private static string Unique(string name, HashSet<string> used)
        {
            string result = name;
            for (int suffix = 2; !used.Add(result); suffix++) result = name + "_" + Index(suffix);
            return result;
        }

        private static string Index(int value) => value.ToString("D2", CultureInfo.InvariantCulture);
    }
}
