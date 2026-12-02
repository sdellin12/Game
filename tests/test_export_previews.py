import importlib.util
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
EXPORTER_PATH = ROOT / "design/cards/export_previews.py"


class FakeImage:
    def __init__(self):
        self.pastes = []
        self.saved_path = None

    def convert(self, mode):
        return self

    def resize(self, size):
        return self

    def paste(self, image, point):
        self.pastes.append((image, point))

    def save(self, path):
        self.saved_path = Path(path)
        self.saved_path.write_bytes(b"preview png")


class FakeImageModule:
    def __init__(self):
        self.opened = []
        self.sheets = []

    def open(self, stream):
        self.opened.append(stream.read())
        return FakeImage()

    def new(self, mode, size, color):
        sheet = FakeImage()
        sheet.size = size
        sheet.color = color
        self.sheets.append(sheet)
        return sheet


class ExportPreviewsTests(unittest.TestCase):
    def load_exporter(self, root):
        """Load the source against a temporary root so tests never touch checked-in output."""
        module_path = root / "export_previews.py"
        module_path.write_text(EXPORTER_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("tested_export_previews", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def write_pair(output_dir, card_id):
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / f"{card_id}-standard.svg").write_text("<svg/>", encoding="utf-8")
        (output_dir / f"{card_id}-full-art.svg").write_text("<svg/>", encoding="utf-8")

    def test_selects_only_complete_pairs_and_reports_missing_styles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = self.load_exporter(root)
            output_dir = root / "output"
            self.write_pair(output_dir, "ready")
            (output_dir / "partial-standard.svg").write_text("<svg/>", encoding="utf-8")

            pairs, skipped = module.select_available_pairs(
                output_dir, ["ready", "partial", "missing"]
            )

            self.assertEqual([(card_id, standard.name, full_art.name) for card_id, standard, full_art in pairs], [
                ("ready", "ready-standard.svg", "ready-full-art.svg")
            ])
            self.assertEqual(len(skipped), 2)
            self.assertIn("partial", " ".join(skipped))
            self.assertIn("missing", " ".join(skipped))

    def test_export_creates_a_sheet_for_each_available_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = self.load_exporter(root)
            output_dir = root / "output"
            destination_dir = root / "review"
            self.write_pair(output_dir, "ready")
            (output_dir / "partial-standard.svg").write_text("<svg/>", encoding="utf-8")
            image_module = FakeImageModule()
            renderer = types.SimpleNamespace(svg_to_bytes=lambda svg_string: b"rendered svg")

            exported = module.export_previews(
                output_dir=output_dir,
                destination_dir=destination_dir,
                card_ids=["ready", "partial"],
                renderer=renderer,
                image_module=image_module,
            )

            self.assertEqual(exported, [destination_dir / "preview-ready.png"])
            self.assertEqual(exported[0].read_bytes(), b"preview png")
            self.assertEqual(len(image_module.opened), 2)
            self.assertEqual(len(image_module.sheets[0].pastes), 2)

    def test_no_complete_pairs_fails_with_actionable_output_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = self.load_exporter(root)

            with self.assertRaisesRegex(FileNotFoundError, "complete.*standard/full-art.*pair"):
                module.export_previews(
                    output_dir=root / "output",
                    destination_dir=root / "review",
                    card_ids=["missing"],
                    renderer=types.SimpleNamespace(svg_to_bytes=lambda svg_string: b"unused"),
                    image_module=FakeImageModule(),
                )

    def test_missing_optional_renderer_dependency_has_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = self.load_exporter(root)
            output_dir = root / "output"
            self.write_pair(output_dir, "ready")
            real_import = __import__

            def missing_resvg(name, *args, **kwargs):
                if name == "resvg_py":
                    raise ModuleNotFoundError("No module named 'resvg_py'", name="resvg_py")
                return real_import(name, *args, **kwargs)

            with patch("builtins.__import__", side_effect=missing_resvg):
                with self.assertRaisesRegex(RuntimeError, "optional.*resvg_py"):
                    module.export_previews(
                        output_dir=output_dir,
                        destination_dir=root / "review",
                        card_ids=["ready"],
                    )

    def test_missing_optional_image_dependency_has_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = self.load_exporter(root)
            output_dir = root / "output"
            self.write_pair(output_dir, "ready")
            real_import = __import__

            def missing_pil(name, *args, **kwargs):
                if name == "resvg_py":
                    return types.SimpleNamespace(svg_to_bytes=lambda svg_string: b"rendered svg")
                if name == "PIL":
                    raise ModuleNotFoundError("No module named 'PIL'", name="PIL")
                return real_import(name, *args, **kwargs)

            with patch("builtins.__import__", side_effect=missing_pil):
                with self.assertRaisesRegex(RuntimeError, "optional Pillow"):
                    module.export_previews(
                        output_dir=output_dir,
                        destination_dir=root / "review",
                        card_ids=["ready"],
                    )


if __name__ == "__main__":
    unittest.main()
