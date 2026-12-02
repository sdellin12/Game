import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CARDS_DIR = ROOT / "design/cards"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


batch_art = _load_module("card_batch_art", CARDS_DIR / "batch_art.py")
card_studio = _load_module("card_studio_mod", CARDS_DIR / "card_studio.py")


class CardStudioPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.presets = json.loads((CARDS_DIR / "style_presets.json").read_text(encoding="utf-8"))
        cls.fixtures = json.loads((CARDS_DIR / "fixtures.json").read_text(encoding="utf-8"))["cards"]

    def test_resolve_profile_fail_closed_on_mismatched_checkpoint_or_unknown_style(self):
        card = {"id": "pebble", "art": "A smiling round stone companion.", "art_style": "saturday_cartoon"}
        style_id, preset = batch_art.resolve_profile(card, self.presets)
        self.assertEqual(style_id, "saturday_cartoon")
        self.assertEqual(preset["checkpoint"], "DreamShaperXL_Lightning-SFW.safetensors")

        # Style override respected
        ov_style, _ = batch_art.resolve_profile(card, self.presets, style_override="painted_tcg")
        self.assertEqual(ov_style, "painted_tcg")

        # Mismatched checkpoint override rejects fail-closed (the Atlas regression)
        bad_ckpt = dict(card, art_checkpoint="DreamShaper_8_pruned.safetensors")
        with self.assertRaises(ValueError):
            batch_art.resolve_profile(bad_ckpt, self.presets)

        # Unknown style rejects
        with self.assertRaises(ValueError):
            batch_art.resolve_profile(dict(card, art_style="unknown_style"), self.presets)

    def test_build_prompt_uses_art_direction_only_when_source_art_matches(self):
        preset = self.presets["styles"]["saturday_cartoon"]
        shared_neg = self.presets["shared_negative"]

        pebble = {"id": "pebble", "type": "Creature", "color": "Generic", "art": "A smiling round stone companion."}
        pos_matched, _ = batch_art.build_prompt(pebble, preset, shared_neg)
        self.assertIn("natural rock chips", pos_matched)

        edited = dict(pebble, art="A mossy glowing boulder with tiny feet.")
        pos_edited, _ = batch_art.build_prompt(edited, preset, shared_neg)
        self.assertIn("mossy glowing boulder", pos_edited)
        self.assertNotIn("natural rock chips", pos_edited)

        with self.assertRaises(ValueError):
            batch_art.build_prompt({"id": "blank", "art": "   "}, preset, shared_neg)

    def test_describe_generation_honors_style_override(self):
        card = {"id": "pebble", "type": "Creature", "color": "Generic", "art": "A smiling round stone companion."}
        plan = batch_art.describe_generation(card, self.presets, seed=12345, style_override="3d_toy")
        self.assertEqual(plan["style"], "3d_toy")
        self.assertEqual(plan["seed"], 12345)
        self.assertEqual(plan["checkpoint"], "DreamShaperXL_Lightning-SFW.safetensors")
        self.assertEqual(plan["sampling"]["steps"], 6)

    def test_save_art_with_provenance_preserves_backups_and_logs_jsonl(self):
        card = {"id": "pebble", "type": "Creature", "color": "Generic", "art": "A smiling round stone companion."}
        plan1 = batch_art.describe_generation(card, self.presets, seed=1001)
        plan2 = batch_art.describe_generation(card, self.presets, seed=1002, style_override="painted_tcg")

        with tempfile.TemporaryDirectory() as tmp:
            art_dir = Path(tmp) / "art"
            img1 = b"\x89PNG\r\n\x1a\nfirst-candidate"
            img2 = b"\x89PNG\r\n\x1a\nsecond-candidate"

            rec1 = batch_art.save_art_with_provenance("pebble", img1, plan1, art_dir=art_dir, source_tool="card_studio")
            self.assertIsNone(rec1["previous_backup"])
            self.assertEqual(rec1["output_sha256"], hashlib.sha256(img1).hexdigest())
            self.assertEqual((art_dir / "pebble.png").read_bytes(), img1)

            # Second save must preserve img1 in history/ before replacing pebble.png
            rec2 = batch_art.save_art_with_provenance("pebble", img2, plan2, art_dir=art_dir, source_tool="batch_art")
            self.assertIsNotNone(rec2["previous_backup"])
            backup_path = art_dir / rec2["previous_backup"]
            self.assertTrue(backup_path.is_file())
            self.assertEqual(backup_path.read_bytes(), img1)
            self.assertEqual((art_dir / "pebble.png").read_bytes(), img2)

            # Provenance JSONL contains both immutable records
            prov_lines = (art_dir / "provenance" / "pebble.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(prov_lines), 2)
            p1, p2 = json.loads(prov_lines[0]), json.loads(prov_lines[1])
            self.assertEqual((p1["seed"], p1["source_tool"]), (1001, "card_studio"))
            self.assertEqual((p2["seed"], p2["style"], p2["source_tool"]), (1002, "painted_tcg", "batch_art"))

            # Reject path-traversal card_id and empty image bytes
            with self.assertRaises(ValueError):
                batch_art.save_art_with_provenance("../escape", img1, plan1, art_dir=art_dir)
            with self.assertRaises(ValueError):
                batch_art.save_art_with_provenance("pebble", b"", plan1, art_dir=art_dir)

    def test_studio_zoom_ceiling_matches_renderer(self):
        self.assertIn('id="fZoom" type="range" min="1.0" max="2.5"', card_studio.HTML_PAGE)
        self.assertIn('const MAX_ZOOM = 2.5;', card_studio.HTML_PAGE)
        self.assertIn('Math.min(MAX_ZOOM,', card_studio.HTML_PAGE)
        self.assertIn('function ensureSelectOption(', card_studio.HTML_PAGE)
        self.assertIn('if (existing.abilities && abilityText === loadedAbilityText)', card_studio.HTML_PAGE)

    def test_provenance_write_failure_preserves_prior_png(self):
        card = {"id": "pebble", "type": "Creature", "color": "Generic", "art": "A smiling round stone companion."}
        plan = batch_art.describe_generation(card, self.presets, seed=555)
        with tempfile.TemporaryDirectory() as tmp:
            art_dir = Path(tmp) / "art"
            art_dir.mkdir(parents=True)
            original = b"\x89PNG\r\n\x1a\noriginal-good-image"
            (art_dir / "pebble.png").write_bytes(original)
            # Block provenance directory by placing a regular file at art/provenance
            (art_dir / "provenance").write_text("blocker", encoding="utf-8")
            with self.assertRaises(OSError):
                batch_art.save_art_with_provenance("pebble", b"\x89PNG\r\n\x1a\nnew-image", plan, art_dir=art_dir)
            # Prior active PNG must remain untouched
            self.assertEqual((art_dir / "pebble.png").read_bytes(), original)

    def test_render_applies_saved_framing_and_flip(self):
        renderer = _load_module("card_render_framing", CARDS_DIR / "render.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            art_dir = tmp_root / "art"
            art_dir.mkdir()
            (art_dir / "framed.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
            orig_root = renderer.ROOT
            try:
                renderer.ROOT = tmp_root
                card = dict(
                    self.fixtures[0],
                    art_image="art/framed.png",
                    art_focus_x=0.25,
                    art_focus_y=0.5,
                    art_zoom=2.0,
                    art_flip_x=True,
                )
                svg = renderer.render(card, "standard")
                self.assertIn('width="1500.00" height="2100.00"', svg)
                self.assertIn('x="-187.50" y="-525.00"', svg)
                self.assertIn('scale(-1 1)', svg)
            finally:
                renderer.ROOT = orig_root

    def test_replace_failure_rolls_back_provenance_log(self):
        from unittest.mock import patch
        card = {"id": "pebble", "type": "Creature", "color": "Generic", "art": "A smiling round stone companion."}
        plan = batch_art.describe_generation(card, self.presets, seed=777)
        with tempfile.TemporaryDirectory() as tmp:
            art_dir = Path(tmp) / "art"
            art_dir.mkdir(parents=True)
            original = b"\x89PNG\r\n\x1a\noriginal-image"
            (art_dir / "pebble.png").write_bytes(original)
            with patch.object(Path, "replace", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    batch_art.save_art_with_provenance("pebble", b"\x89PNG\r\n\x1a\nnew", plan, art_dir=art_dir)
            self.assertEqual((art_dir / "pebble.png").read_bytes(), original)
            self.assertFalse((art_dir / "provenance" / "pebble.jsonl").exists())

    def test_upsert_validates_before_persisting_and_batch_merges_concurrent_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "fixtures.json"
            fp.write_text(json.dumps({"cards": [dict(self.fixtures[0])]}, indent=2), encoding="utf-8")
            before_text = fp.read_text(encoding="utf-8")

            # Invalid unbroken 29-char name must reject BEFORE modifying fixtures.json
            bad_card = dict(self.fixtures[0], name="A" * 29)
            with self.assertRaises(ValueError):
                card_studio.upsert_card(bad_card, fixtures_path=fp)
            self.assertEqual(fp.read_text(encoding="utf-8"), before_text)

            # Concurrent edit to card name preserved when batch updates only art_image/art_style
            edited = json.loads(fp.read_text(encoding="utf-8"))
            edited["cards"][0]["name"] = "Concurrent Rename"
            fp.write_text(json.dumps(edited, indent=2), encoding="utf-8")
            self.assertTrue(batch_art.update_fixture_art(fp, self.fixtures[0]["id"], "art/x.png", "painted_tcg"))
            after = json.loads(fp.read_text(encoding="utf-8"))["cards"][0]
            self.assertEqual(after["name"], "Concurrent Rename")
            self.assertEqual(after["art_image"], "art/x.png")
            self.assertEqual(after["art_style"], "painted_tcg")


if __name__ == "__main__":
    unittest.main()
