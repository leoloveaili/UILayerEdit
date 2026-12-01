from math import ceil

from PIL import Image

from .contract import ui_pack


LAYOUT_PROFILE = "screen-measurements-v1"
FRAME_CATEGORIES = frozenset({"Panel", "Button", "Avatar_Frame", "Slot", "Bar", "Tab", "Popup", "Card", "HUD"})
TRIMMABLE = FRAME_CATEGORIES | {"UI_Icon", "Item", "Skill", "Portrait"}


def measured_visible_bounds(asset, path):
    """Ignore faint, distant alpha residue when sizing a functional sprite."""
    if (asset["category"] not in TRIMMABLE or asset.get("opaque") or asset.get("sliceInsetsPx")
            or ui_pack.keep_canvas(asset)):
        return None
    with Image.open(path) as image:
        alpha = image.convert("RGBA").getchannel("A")
    full = alpha.getbbox()
    if not full or (asset.get("visibleBounds") and tuple(asset["visibleBounds"]) != full):
        return None
    core = alpha.point([0] * 16 + [255] * 240).getbbox()
    fringe = max(8, ceil(max(alpha.size) * .04))
    if not core or max(abs(a - b) for a, b in zip(full, core)) < fringe:
        return None
    padding = max(2, ceil(max(alpha.size) * .006))
    return [max(full[0], core[0] - padding), max(full[1], core[1] - padding),
            min(full[2], core[2] + padding), min(full[3], core[3] + padding)]


def apply_delivery_layout(manifest, source=None):
    if manifest.get("layoutProfile") == LAYOUT_PROFILE:
        return False
    assets = {asset["id"]: asset for asset in manifest["assets"]}
    full_screen = [0, 0, *manifest["sourceSize"]]
    changed = False
    for layer in manifest["layers"]:
        asset = assets.get(layer.get("asset"))
        if not asset or layer.get("boxSpace") == "canvas" or ui_pack.keep_canvas(asset):
            continue
        if not layer.get("boxSpace"):
            layer["boxSpace"] = "sprite"
            changed = True
        if layer.get("fit"):
            continue
        category = asset["category"]
        if category == "Background" and asset.get("opaque") and layer["box"] == full_screen:
            layer["fit"] = "cover"
        elif category in FRAME_CATEGORIES:
            layer["fit"] = "stretch"
        else:
            layer["fit"] = "contain"
        changed = True
    if source is not None:
        changed = recover_ink_style(manifest, assets, source) or changed
    manifest["layoutProfile"] = LAYOUT_PROFILE
    return changed


def recover_ink_style(manifest, assets, source):
    """Recover dark label contrast on clearly light panels in older, unstyled plans."""
    panels = []
    gray = None
    changed = False
    for layer in manifest["layers"]:
        asset = assets.get(layer.get("asset"))
        if not layer.get("hidden") and asset and asset["category"] in {"Panel", "Popup", "Card", "Button", "Tab", "HUD"}:
            panels.append(layer["box"])
        if not layer.get("text") or layer.get("color") or layer.get("style"):
            continue
        x, y, w, h = layer["box"]
        if not any(px <= x and py <= y and x+w <= px+pw and y+h <= py+ph for px, py, pw, ph in panels):
            continue
        if gray is None:
            with Image.open(source) as image:
                gray = image.convert("L")
        histogram = gray.crop((round(x), round(y), round(x+w), round(y+h))).histogram()
        total = sum(histogram)
        if total and sum(histogram[150:]) >= total * .72 and sum(histogram[:108]) >= total * .02:
            layer["style"] = "ink"
            changed = True
    return changed


def uses_measured_box(layers, asset_id):
    return not any(layer.get("asset") == asset_id and layer.get("boxSpace") == "canvas" for layer in layers)
