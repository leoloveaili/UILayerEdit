import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

SCRIPT = Path(__file__).resolve().parents[1] / "ui_pack.py"


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest = self.root / "manifest.json"
        self.draft = self.root / "draft.json"
        self.preview = self.root / "preview.png"
        img = Image.new("RGBA", (100, 100))
        ImageDraw.Draw(img).rectangle((10, 20, 49, 59), fill=(252, 125, 32, 255))
        img.putpixel((50, 60), (252, 125, 32, 7))
        img.save(self.root / "flask.png")
        Image.new("RGB", (200, 200), (20, 20, 20)).save(self.root / "source.png")
        self.data = {
            "schemaVersion": 2, "sourceSize": [200, 200], "source": "source.png",
            "assets": [{
                "id": "flask", "group": "items", "file": "flask.png", "category": "Item", "splitLevel": "L1",
                "productionBatch": "new", "opaque": False, "prompt": "An isolated jade flask",
                "generation": {"provider": "test fixture", "outputRef": "fixture/flask",
                               "outputSha256": self.digest("flask.png")}
            }],
            "layers": [{"instanceId": "flask_a", "asset": "flask", "box": [15, 25, 100, 100]}]
        }

    def digest(self, name):
        return hashlib.sha256((self.root / name).read_bytes()).hexdigest()

    def run_cli(self, *args, error=None):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)],
                                text=True, encoding="utf-8", errors="replace", capture_output=True)
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(error, result.stderr)
        return result

    def prepare(self, error=None):
        self.draft.write_text(json.dumps(self.data), encoding="utf-8")
        self.run_cli("prepare", self.draft, "--independent", error=error)

    def render(self, *args):
        self.run_cli("preview", self.manifest, "--out", self.preview, *args)
        with Image.open(self.preview) as image:
            return image.copy()

    def test_canvas_preserves_non_centered_art_and_faint_pixels(self):
        self.prepare()
        self.assertEqual(json.loads(self.manifest.read_text(encoding="utf-8"))["assets"][0]["visibleBounds"], [10, 20, 51, 61])
        image = self.render()
        self.assertEqual(image.getbbox(), (25, 45, 66, 86))
        self.assertEqual(image.getpixel((65, 85))[3], 7)
        self.assertEqual(image.getpixel((15, 25))[3], 0)

    def test_centered_art_keeps_forty_pixels_in_hundred_pixel_canvas(self):
        image = Image.new("RGBA", (100, 100))
        ImageDraw.Draw(image).rectangle((30, 30, 69, 69), fill=(252, 125, 32, 255))
        image.save(self.root / "flask.png")
        self.data["assets"][0]["generation"]["outputSha256"] = self.digest("flask.png")
        self.prepare()
        self.assertEqual(self.render().getbbox(), (45, 55, 85, 95))

    def test_explicit_sprite_space_and_legacy_are_compatible(self):
        layer = self.data["layers"][0]
        layer["boxSpace"] = "sprite"
        self.prepare()
        self.assertEqual(self.render().getbbox(), (15, 25, 115, 125))
        layer.pop("boxSpace")
        self.data["schemaVersion"] = 1
        self.prepare()
        self.assertEqual(self.render().getbbox(), (15, 25, 115, 125))

    def test_reference_hash_detects_same_size_replacement(self):
        self.prepare()
        Image.new("RGB", (200, 200), (21, 20, 20)).save(self.root / "source.png")
        self.run_cli("check", self.manifest, error="Source SHA-256 mismatch")

    def test_independent_check_rejects_source_even_with_uppercase_or_legacy_hash(self):
        self.prepare()
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        digest = self.digest("source.png")
        manifest["sourceSha256"] = digest.upper()
        asset = manifest["assets"][0]
        asset.update(file="source.png", opaque=True, size=[200, 200],
                     visibleBounds=[0, 0, 200, 200], sha256=digest)
        asset["generation"]["outputSha256"] = digest
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        self.run_cli("check", self.manifest, "--independent", error="Screenshot used as a sprite")
        manifest["schemaVersion"] = 1
        manifest.pop("sourceSha256")
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        self.run_cli("check", self.manifest, "--independent", error="Screenshot used as a sprite")

    def test_unknown_category_and_missing_generation_record(self):
        asset = self.data["assets"][0]
        asset["category"] = "Nonsense"
        self.prepare(error="Invalid category")
        asset["category"] = "Item"
        asset.pop("generation")
        self.prepare(error="Missing generation record")

    def test_reuse_and_layer_hide_keep_the_slot(self):
        Image.new("RGBA", (10, 10), (11, 22, 33, 255)).save(self.root / "slot.png")
        self.data["assets"].append({"id": "slot", "file": "slot.png", "category": "Slot",
                                    "splitLevel": "L1", "productionBatch": "runtime"})
        slot = {"instanceId": "slot_a", "asset": "slot", "box": [15, 25, 100, 100]}
        self.data["layers"] = [slot, self.data["layers"][0],
                               dict(self.data["layers"][0], instanceId="flask_b", box=[115, 25, 100, 100])]
        self.prepare()
        image = self.render("--hide", "flask_a")
        self.assertEqual(image.getpixel((30, 50)), (11, 22, 33, 255))
        self.assertEqual(image.getpixel((130, 50)), (252, 125, 32, 255))
        swapped = self.render("--swap", "flask_a=slot")
        self.assertEqual(swapped.getpixel((30, 50)), (11, 22, 33, 255))
        self.assertEqual(swapped.getpixel((130, 50)), (252, 125, 32, 255))

    def test_fraction_uses_canvas_box_before_trim(self):
        layer = self.data["layers"][0]
        layer.update(role="meterFill", fraction=.3)
        self.prepare()
        self.assertEqual(self.render().getbbox(), (25, 45, 45, 85))
        self.assertIsNone(self.render("--fraction", "flask_a=0").getbbox())
        self.assertEqual(self.render("--fraction", "flask_a=1").getbbox(), (25, 45, 66, 86))

    def test_plan_reports_missing_asset(self):
        self.prepare()
        plan = self.root / "plan.json"
        plan.write_text(json.dumps({"expectedAssets": ["flask", "skill"]}), encoding="utf-8")
        self.run_cli("check", self.manifest, "--plan", plan, error="skill")

    def test_comparison_report_distinguishes_pending_reviews(self):
        self.prepare()
        diagnostics = self.root / "diagnostics"
        report = self.root / "report.json"
        self.render("--compare", diagnostics, "--report", report)
        with Image.open(diagnostics / "comparison.png") as comparison:
            self.assertEqual(comparison.size, (400, 200))
        self.assertTrue((diagnostics / "difference.png").is_file())
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["sourceVerification"], "verified")
        self.assertGreater(data["meanAbsoluteRgbDifference"], 0)
        for field in ("artReview", "layoutReview", "editabilityReview", "unityEditor"):
            self.assertEqual(data[field], "pending")

    def test_resized_nine_slice_preserves_two_pixel_corner_and_tint(self):
        img = Image.new("RGBA", (10, 10), (40, 50, 60, 255))
        ImageDraw.Draw(img).rectangle((0, 0, 1, 1), fill=(254, 0, 0, 255))
        img.save(self.root / "panel.png")
        self.data["assets"] = [{"id": "panel", "file": "panel.png", "category": "Panel",
                                "splitLevel": "L1", "productionBatch": "runtime",
                                "sliceInsetsPx": [2, 2, 2, 2]}]
        self.data["layers"] = [{"instanceId": "panel_a", "asset": "panel", "box": [0, 0, 40, 20],
                                "fit": "stretch", "color": "#80ffffff"}]
        self.prepare()
        image = self.render()
        self.assertEqual(image.getpixel((1, 1)), (127, 0, 0, 255))
        self.assertEqual(image.getpixel((2, 1)), (20, 50, 60, 255))
        self.data["assets"][0]["displaySize"] = [10, 20]
        self.prepare()
        image = self.render()
        self.assertEqual(image.getpixel((3, 3)), (127, 0, 0, 255))
        self.assertEqual(image.getpixel((4, 3)), (20, 50, 60, 255))

    def test_unversioned_draft_still_prepares_in_legacy_space(self):
        self.data.pop("schemaVersion")
        asset = self.data["assets"][0]
        asset.pop("category")
        asset.pop("splitLevel")
        self.data["layers"][0].pop("instanceId")
        self.prepare()
        self.assertEqual(json.loads(self.manifest.read_text(encoding="utf-8"))["schemaVersion"], 1)
        self.assertEqual(self.render().getbbox(), (15, 25, 115, 125))

    def test_explicit_bounds_cannot_exclude_the_entire_sprite(self):
        self.data["assets"][0]["visibleBounds"] = [0, 0, 5, 5]
        self.prepare(error="visibleBounds contains no artwork")

    def test_bad_tint_fails_before_render(self):
        self.data["layers"][0]["color"] = "not a shade"
        self.prepare(error="Invalid color")


if __name__ == "__main__":
    unittest.main()
