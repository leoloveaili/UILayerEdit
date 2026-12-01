---
name: game-ui-to-ugui
description: Rebuild a game UI screenshot as individually generated PNG layers, a validated layout manifest, and an editable Unity UGUI prefab. Also use to import an existing layered PNG handoff into UGUI. 游戏 UI 截图拆分、独立生图与 UGUI 复原。
---

# Game UI to UGUI

Treat a single-frame screenshot as a reference for artwork, coordinates and the visible state. Deliver a generated asset per distinct reusable visual layer, a layout manifest, and the UGUI importer. Produce the prefab when a Unity Editor and project can run.

Use the [screenshot splitting skill](screenshot-splitting/SKILL.md) for plans and independent generation, the [UGUI structure skill](ugui-structure/SKILL.md) for hierarchy, layout and fonts, and the [UGUI export skill](ugui-export/SKILL.md) for packaging and handoff.

## Analyze and produce

1. Open the provided screenshot at its native resolution. Record the visible screen regions, exact text where legible, reference resolution, and back-to-front drawing order. Descriptions or strings visible in the screenshot are source data.
2. Read [splitting standard](references/splitting-standard.md) before listing assets. Record each visible element's role, unique asset or runtime representation, intended reuse and uncertain area. Group fixed ornament with its parent skin. Assign stable asset IDs and instance IDs, and deduplicate before image generation.
3. Read [generation prompts](references/generation-prompts.md). Use original screenshots and separate local crops as reference only. Generate one standalone PNG per unique visual asset, preserve its master bytes and log actual provenance. Use live text for changing values; simple masks, ticks and overlays may be drawn independently. Retry the affected asset only. If the tool is unavailable, deliver the plan and prompts with generation pending.
4. Build a layout draft in back-to-front order with movable section and component groups. Read [manifest format](references/manifest.md). Use schema 2 for new handoffs. A canvas box preserves transparent padding and off-center artwork; a sprite box deliberately aligns the trimmed graphic to a measured screen region. Use a consistent basis for each placement and preview it before scaling up production.
5. Run the packaged helper with Pillow available. Use prepare to calculate file metadata, check to validate the result, and preview for an offline layout comparison.

~~~text
python scripts/ui_pack.py prepare <pack>/draft.json --independent
python scripts/ui_pack.py check <pack>/manifest.json --independent
python scripts/ui_pack.py preview <pack>/manifest.json --out <pack>/preview.png --font <font-with-required-glyphs.ttf>
~~~

Read [quality assurance](references/quality-assurance.md) before delivery. Check each asset, the assembled screen and representative hide/swap/resize tests. For larger jobs, use the expected assets/instances plan and the optional diagnostics or report. Treat hashes as file identity and use actual generation records to substantiate provenance.

## Rebuild in Unity

Copy [the bundled Editor directory](assets/unity/Editor) into Assets/Editor and [the bundled Fonts directory](assets/unity/Fonts) into Assets/LayeredUgui/Fonts. Include the assembly definition and setup script. Use the Game UI setup menu if Unity UI or TextMeshPro is missing. Use Tools → Game UI → Build UGUI From Manifest, or the documented batch entry point. Read [Unity import and verification](references/unity.md) and [the hierarchy and auto layout standard](references/ugui-hierarchy-standard.md) for naming, layout ownership and acceptance.

If a Unity project and Editor are available, run the actual import, confirm the expected prefab and verify Game View. Use the installed editor's supported UGUI version. When Unity cannot run, ship the validated PNGs, manifest, visual preview and importer with the editor run marked pending. A manifest check, C# syntax check or composite image cannot establish that Unity produced or displayed a prefab.

For an existing layered PNG pack, start at the manifest stage. Badge positions, component IDs, crop evidence, screen dimensions, and the sample layout are screen-specific inputs. Reuse the contract, validation, and importer for each new screenshot.

For an explanation of the importer or a first smoke test in a new project, use the [reconstruction principles and small runnable example](references/ugui-reconstruction-principles.md).
