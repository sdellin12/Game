import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys

from crucible_content import practice
from crucible_content.practice import discard_draw_pack, pack_hash


class WindowsBundleTests(unittest.TestCase):
    def test_discard_draw_pack_resolves_from_frozen_data_directory(self):
        expected_hash = "604151cfb5f1045de6fb9cf708d53c6bce0891c12f0ca8d669d50de7ff993b09"
        self.assertEqual(pack_hash(discard_draw_pack()), expected_hash)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_checkout = root / "checkout"
            fake_module = fake_checkout / "src" / "crucible_content" / "practice.py"
            frozen_root = root / "bundle" / "_internal"
            data_path = frozen_root / "design" / "packages" / "discard_draw.json"
            fake_module.parent.mkdir(parents=True)
            data_path.parent.mkdir(parents=True)
            source_data = Path(__file__).resolve().parents[1] / "design" / "packages" / "discard_draw.json"
            data_path.write_bytes(source_data.read_bytes())

            with patch.object(practice, "__file__", str(fake_module)), patch.object(
                sys, "_MEIPASS", str(frozen_root), create=True
            ):
                self.assertEqual(pack_hash(discard_draw_pack()), expected_hash)

    def test_build_arguments_collect_full_match_modules_and_data(self):
        from scripts.build_windows import build_pyinstaller_args

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = build_pyinstaller_args(root)

        option_pairs = [args[i:i + 2] for i, value in enumerate(args[:-1]) if value in ("--collect-submodules", "--add-data")]
        for module in ("crucible_core", "crucible_content", "crucible_play"):
            self.assertIn(["--collect-submodules", module], option_pairs)

        add_data_values = [args[i + 1] for i, value in enumerate(args[:-1]) if value == "--add-data"]
        self.assertIn(f"{root / 'src' / 'crucible_content' / 'profiles.json'}{os.pathsep}crucible_content", add_data_values)
        self.assertIn(f"{root / 'design' / 'packages' / 'discard_draw.json'}{os.pathsep}design/packages", add_data_values)
        self.assertNotIn("references", " ".join(args).lower())


if __name__ == "__main__":
    unittest.main()
