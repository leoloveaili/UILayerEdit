param([string] $LegacyManifest = '', [string] $HierarchyManifest = '')
$ErrorActionPreference = 'Stop'
$editor = Join-Path $PSScriptRoot '../../assets/unity/Editor/LayeredUgui'
Add-Type -Path @((Join-Path $editor 'LayeredUiManifest.cs'), (Join-Path $editor 'LayeredUiHierarchy.cs'))

function Assert-Close([double] $actual, [double] $expected, [string] $label) {
    if ([Math]::Abs($actual - $expected) -gt 0.0001) {
        throw "$($label): expected $expected, got $actual"
    }
}

$a = [LayeredUgui.PlannedAsset]::new()
$a.Width = $a.Height = 100
$a.Trim = [LayeredUgui.PixelRect]::new(10, 20, 41, 41)
$layer = [LayeredUgui.LayerSpec]::new()
$layer.role = 'meterFill'
$layer.fraction = 0.3
$box = [LayeredUgui.ScreenRect]::new(15, 25, 100, 100)
[float] $fill = 0
$v2 = [LayeredUgui.ManifestCompiler]::MapImage($box, $a, $layer, 2, [ref] $fill)
Assert-Close $v2.X 25 'Off-centre X'
Assert-Close $v2.Y 45 'Off-centre Y'
Assert-Close $v2.Width 41 'Trim width'
Assert-Close $v2.Height 41 'Trim height'
Assert-Close $fill (20.0/41) 'Logical 30 percent fill in trimmed Sprite'
$before = [LayeredUgui.ManifestCompiler]::MapImage($box, $a, $layer, 1, [ref] $fill)
Assert-Close $before.X 15 'Legacy x'
Assert-Close $before.Width 100 'Legacy sprite space width'
Assert-Close $fill 0.3 'Legacy native fill'
$layer.boxSpace = 'sprite'
$tight = [LayeredUgui.ManifestCompiler]::MapImage($box, $a, $layer, 2, [ref] $fill)
Assert-Close $tight.Width 100 'Explicit v2 sprite space width'
$layer.boxSpace = 'canvas'
$a.Trim = [LayeredUgui.PixelRect]::new(30, 30, 40, 40)
$centered = [LayeredUgui.ManifestCompiler]::MapImage($box, $a, $layer, 2, [ref] $fill)
Assert-Close $centered.X 45 'Centered X'
Assert-Close $centered.Width 40 '40 pixels in a 100 pixel canvas'
Assert-Close $fill 0 'Fill ends at visible content start'
$layer.fraction = 1
$null = [LayeredUgui.ManifestCompiler]::MapImage($box, $a, $layer, 2, [ref] $fill)
Assert-Close $fill 1 'Full fill'
if ($LegacyManifest) {
    $legacy = (Resolve-Path -LiteralPath $LegacyManifest).Path
    $options = [System.Text.Json.JsonSerializerOptions]::new()
    $options.IncludeFields = $true
    $json = [IO.File]::ReadAllText($legacy)
    $m = [System.Text.Json.JsonSerializer]::Deserialize($json, [type][LayeredUgui.Manifest], $options)
    $plan = [LayeredUgui.ManifestCompiler]::Compile($m, $legacy)
    if ($plan.Assets.Count -ne $m.assets.Count -or $plan.LayerCount -ne $m.layers.Count) { throw 'Legacy count differs.' }
    $flattened = @($plan.Sections | ForEach-Object Components | ForEach-Object Layers)
    if (($flattened.SourceIndex -join ',') -ne ((0..($m.layers.Count - 1)) -join ',')) { throw 'Legacy painter order differs.' }
    Write-Output "PASS legacy: $($plan.Assets.Count) PNG, $($plan.LayerCount) placements"
    $fresh = [LayeredUgui.Manifest]::new()
    $fresh.schemaVersion = 2
    $fresh.sourceSize = @(900, 1600)
    $selected = $m.assets[0]
    $selected.category = 'Background'
    $selected.splitLevel = 'L0'
    $fresh.assets = @($selected)
    $base = [LayeredUgui.LayerSpec]::new()
    $base.asset = $selected.id
    $base.box = @(0, 0, 900, 1600)
    $base.instanceId = 'background_center'
    $extra = [LayeredUgui.LayerSpec]::new()
    $extra.asset = $selected.id
    $extra.box = @(20, 30, 40, 50)
    $extra.instanceId = 'background_badge'
    $fresh.layers = @($base, $extra)
    $newPlan = [LayeredUgui.ManifestCompiler]::Compile($fresh, $legacy)
    if ($newPlan.LayerCount -ne 2 -or $newPlan.Assets.Count -ne 1) { throw 'V2 reusable asset plan differs.' }
    $extra.instanceId = $base.instanceId
    try {
        [LayeredUgui.ManifestCompiler]::Compile($fresh, $legacy) | Out-Null
        throw 'Expected duplicate v2 instance to be rejected.'
    } catch {
        if (-not $_.Exception.ToString().Contains('duplicate instanceId')) { throw }
    }
    'PASS v2 manifest: 900x1600, asset reuse and duplicate instance rejection.'
}
'PASS C# layout geometry: canvas/sprite spaces, padding offsets, 0/30/100 fill and legacy defaults.'

if ($HierarchyManifest) {
    $manifestPath = (Resolve-Path -LiteralPath $HierarchyManifest).Path
    $options = [System.Text.Json.JsonSerializerOptions]::new()
    $options.IncludeFields = $true
    $data = [System.Text.Json.JsonSerializer]::Deserialize([IO.File]::ReadAllText($manifestPath), [type][LayeredUgui.Manifest], $options)
    $plan = [LayeredUgui.ManifestCompiler]::Compile($data, $manifestPath)
    $skillBar = @($plan.Sections | Where-Object Label -eq 'Hud_SkillBar')
    $dialog = @($plan.Sections | Where-Object Label -eq 'Panel_DialogOption')
    if ($skillBar.Count -ne 1 -or $dialog.Count -ne 1) { throw 'Missing semantic skill bar or dialog panel.' }
    $slots = @($skillBar[0].Components | Where-Object Name -Like 'Slot_Skill_*')
    $buttons = @($dialog[0].Components | Where-Object Name -Like 'Btn_Option_*')
    if ($slots.Count -ne 10 -or $buttons.Count -ne 3) { throw 'Wrong skill slot or dialog option hierarchy.' }
    if ($slots[0].Layout.Mode -ne 'horizontal' -or $buttons[0].Layout.Mode -ne 'vertical') { throw 'Expected measured row and column layouts.' }
    if ($slots[0].Layout.CellSize.Y -ne 91) { throw 'Skill cell does not include the hotkey area.' }
    if ($slots[0].Layers.Name -notcontains 'Txt_Hotkey' -or $buttons[0].Layers.Name -notcontains 'Txt_Label') { throw 'Missing item-owned label.' }
    'PASS R45: semantic regions, ten slots with hotkeys and three options with labels.'

    $sample = [LayeredUgui.Manifest]::new()
    $sample.schemaVersion = 2
    $sample.sourceSize = @(320, 180)
    $sample.assets = @($data.assets | Where-Object id -eq 'slot_skill')
    $sample.layers = @(0..3 | ForEach-Object {
        $item = [LayeredUgui.LayerSpec]::new()
        $item.asset = 'slot_skill'
        $item.section = 'Panel_Inventory'
        $item.instanceId = "slot_$_"
        $item.boxSpace = 'sprite'
        $item.fit = 'stretch'
        $item.box = @((20 + ($_ % 2) * 56), (10 + [Math]::Floor($_ / 2) * 58), 48, 48)
        $item
    })
    $grid = [LayeredUgui.ManifestCompiler]::Compile($sample, $manifestPath).Sections[0].Components[0].Layout
    if ($grid.Mode -ne 'grid' -or $grid.Columns -ne 2 -or $grid.Spacing.X -ne 8 -or $grid.Spacing.Y -ne 10) { throw 'Wrong grid configuration.' }
    $sample.layers[3].box[0] += 7
    $irregular = [LayeredUgui.ManifestCompiler]::Compile($sample, $manifestPath)
    if (@($irregular.Sections[0].Components | Where-Object Layout).Count) { throw 'Irregular grid changed to auto layout.' }
    $first, $second, $third = $sample.layers[0..2]
    $first.component = 'Slot_A'
    $second.component = 'Slot_B'
    $third.component = 'Slot_A'
    $third.box = @(70, 15, 48, 48)
    $sample.layers = @($first, $second, $third)
    $overlap = [LayeredUgui.ManifestCompiler]::Compile($sample, $manifestPath)
    $paintOrder = @($overlap.Sections | ForEach-Object Components | ForEach-Object Layers)
    if (($paintOrder.SourceIndex -join ',') -ne '0,1,2') { throw 'Overlapping layer was reordered.' }
    'PASS grid detection, irregular fallback and overlapping paint order.'
}
