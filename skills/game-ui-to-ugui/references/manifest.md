# Layered UI manifest

Store draft.json, manifest.json and assets/ in one handoff directory. PNG asset paths are relative to it. Put screenshot and reference crops outside the Sprite set.

| Field | Contract |
| --- | --- |
| schemaVersion | Explicitly set 2 for new packs. Unversioned and version 1 packs keep their original defaults, including when prepared again. |
| screenId | Stable screen ID such as reward_claim. |
| sourceSize | Reference [width, height] in pixels; prepare may infer it from source. |
| source, sourceSha256 | Optional reference screenshot. prepare records its SHA-256; check and preview verify it. A legacy reference with no hash is reported as dimensions-only. Unity can import a Sprite pack without the reference screenshot. |
| assets | Unique assets with id, group, file, category and splitLevel. For v2 use [the standard taxonomy and levels](splitting-standard.md). group is the project-specific storage group. |
| layers | Ordered back to front. Each placement has one of asset, key or rule, and a unique instanceId in v2. Use section, component and optional name for the business region, editable widget and leaf node. The Unity [hierarchy standard](ugui-hierarchy-standard.md) details how the importer preserves overlapping layers. |

## Assets and traceability

- sourceRegion is [x, y, width, height] in the reference screenshot. displaySize is the intended Sprite display size and calibrates nine-slice border widths. pivot uses normalized Unity coordinates from the lower left of the effective Sprite.
- prepare adds decoded PNG size, SHA-256 and visibleBounds [left, top, right-exclusive, bottom-exclusive]. V2 defaults to the nonzero Alpha extent; keepCanvas true preserves the complete artwork canvas. Runtime and legacy source-pixel textures also retain the complete canvas. For soft effects use keepCanvas or an explicitly verified extent. Optional visibleBounds overrides are in the PNG's own pixels.
- Use productionBatch new, prior or runtime. A new/reused v2 asset checked with --independent needs generation.provider, jobId or outputRef, and outputSha256 for the delivered generation master. Newly generated assets include the actual prompt inline via prompt or generation.prompt, or a relative generation.promptFile. Optional model, referenceFiles, hiddenContentInferred and quality.status hold execution and review evidence. Game UI Studio records the vision model's integer similarity estimate from 0 to 100 as quality.similarity when one is available. The marked preview PNG is separate from the generation master and the Unity Sprite. Keep unavailable vendor IDs empty and use the actual returned output reference. Technical validation checks these records and hashes. Generation and visual review are separate evidence.
- opaque explicitly declares an opaque texture or expected transparent pixels. sliceInsetsPx is [left, top, right, bottom] relative to the effective imported Sprite. Review it on enlarged and reduced placements.

## Placement and trim

Each box is [x, y, width, height] in upper-left reference coordinates. V2 defaults to fit contain and boxSpace canvas. Canvas-space placement fits the full PNG into the box, then moves and scales the trimmed Sprite by the same transform. For a 100×100 canvas with a 40×40 center object in a 100×100 box, the rendered object stays 40×40. An off-center object's trim offset also stays visible. Unity and offline preview use this geometry independently.

Set boxSpace sprite when the box was measured around the effective Sprite rather than the generated PNG canvas. This intentionally fits the trimmed graphic into the specified box. Legacy boxSpace defaults to sprite and fit defaults to stretch. Keep the legacy schema for an existing layout unless the coordinates and visual defaults have been reviewed for migration.

- Image fit may be contain, cover or stretch. Choose stretch intentionally for authored stretchable skins and full-length fills. mask circle can be stretched by its host box into an oval. color is a hex tint. control button creates a Button shell; disabled is meaningful on buttons.
- A progress fill uses role meterFill and fraction in [0, 1]. The fraction measures the fitted placement's declared space. Unity adjusts the Sprite fill for transparent trim offsets. Use sprite space for a measured tight bar when the artist expects the fraction to apply to that whole visible strip.
- Text uses key, text, fontSize, optional align and style. color may override the style. Patterns printed on art are reviewed as art.
- Selection uses rule selection and active; cooldown uses fraction; xpTicks provides six legacy ticks. hidden keeps an inactive object. Use separately generated visuals for other effects. Repeated sections separated in draw order produce separate hierarchy runs.

## Example

~~~json
{
  "schemaVersion": 2,
  "screenId": "reward_claim",
  "sourceSize": [900, 1600],
  "assets": [
    {"id": "reward_xp", "file": "assets/hud/reward_xp.png", "group": "hud",
     "category": "Bar", "splitLevel": "L1", "productionBatch": "runtime"}
  ],
  "layers": [
    {"instanceId": "reward_xp_fill", "asset": "reward_xp",
     "section": "Reward", "component": "Progress", "box": [125, 1010, 650, 26],
     "boxSpace": "sprite", "fit": "stretch", "role": "meterFill", "fraction": 0.3},
    {"instanceId": "reward_caption", "key": "reward.caption", "text": "Reward", "fontSize": 31,
     "align": "center", "section": "Reward", "component": "Progress", "box": [125, 950, 650, 48]}
  ]
}
~~~

This minimal example uses a procedural fill to demonstrate geometry. For a generated fill describe the actual source and add its generation record. In a production progress bar include the separate track. The helper's prepare step fills file metadata from the actual PNG.
