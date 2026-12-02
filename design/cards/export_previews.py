"""Export paired standard/full-art SVG previews to local PNG contact sheets.

The SVGs are generated separately by ``render.py``. This optional script only
reads existing files and writes ``preview-<card-id>.png`` review artifacts.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
import sys
from typing import Iterable

ROOT = Path(__file__).resolve().parent
DEFAULT_CARD_IDS = ("pup", "leader", "combined", "pup-live", "leader-live")
_CARD_ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def select_available_pairs(
    output_dir: Path | str,
    card_ids: Iterable[str] = DEFAULT_CARD_IDS,
) -> tuple[list[tuple[str, Path, Path]], list[str]]:
    """Return existing standard/full-art pairs and a message for each skipped ID."""
    output_dir = Path(output_dir)
    pairs: list[tuple[str, Path, Path]] = []
    skipped: list[str] = []
    seen: set[str] = set()

    for card_id in card_ids:
        if not isinstance(card_id, str) or not _CARD_ID_RE.fullmatch(card_id):
            skipped.append(f"invalid card ID {card_id!r}")
            continue
        if card_id in seen:
            skipped.append(f"{card_id}: duplicate card ID")
            continue
        seen.add(card_id)
        standard = output_dir / f"{card_id}-standard.svg"
        full_art = output_dir / f"{card_id}-full-art.svg"
        missing = [path.name for path in (standard, full_art) if not path.is_file()]
        if missing:
            skipped.append(f"{card_id}: missing {', '.join(missing)}")
            continue
        pairs.append((card_id, standard, full_art))
    return pairs, skipped


def _load_resvg():
    try:
        import resvg_py
    except ImportError as exc:
        raise RuntimeError(
            "PNG preview export requires the optional 'resvg_py' package. "
            "Install resvg-py to render SVG files."
        ) from exc
    return resvg_py


def _load_image_module():
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "PNG preview export requires the optional Pillow package. "
            "Install Pillow to compose preview images."
        ) from exc
    return Image


def export_previews(
    output_dir: Path | str = ROOT / "output",
    destination_dir: Path | str = ROOT,
    card_ids: Iterable[str] = DEFAULT_CARD_IDS,
    *,
    renderer=None,
    image_module=None,
) -> list[Path]:
    """Render only complete existing SVG pairs and save one PNG sheet per card.

    Optional dependency objects can be supplied by callers that provide their
    own compatible renderer/image adapter; the default path loads resvg-py and
    Pillow lazily so importing this module does not require either package.
    """
    output_dir = Path(output_dir)
    destination_dir = Path(destination_dir)
    pairs, skipped = select_available_pairs(output_dir, card_ids)
    for message in skipped:
        print(f"Skipping preview pair: {message}", file=sys.stderr)
    if not pairs:
        raise FileNotFoundError(
            "No complete standard/full-art SVG pair is available in "
            f"'{output_dir}'. Render card templates first; this exporter does not regenerate SVGs."
        )

    renderer = renderer if renderer is not None else _load_resvg()
    image_module = image_module if image_module is not None else _load_image_module()
    destination_dir.mkdir(parents=True, exist_ok=True)
    exported: list[Path] = []

    for card_id, standard_path, full_art_path in pairs:
        images = []
        for style, svg_path in (("standard", standard_path), ("full-art", full_art_path)):
            try:
                svg = svg_path.read_text(encoding="utf-8")
                rendered = renderer.svg_to_bytes(svg_string=svg)
                image = image_module.open(BytesIO(rendered)).convert("RGB").resize((600, 840))
            except Exception as exc:
                raise RuntimeError(f"Could not render {style} preview for '{card_id}' from {svg_path}: {exc}") from exc
            images.append(image)

        sheet = image_module.new("RGB", (1230, 860), "#102631")
        sheet.paste(images[0], (10, 10))
        sheet.paste(images[1], (620, 10))
        output_path = destination_dir / f"preview-{card_id}.png"
        try:
            sheet.save(output_path)
        except Exception as exc:
            raise RuntimeError(f"Could not save preview image '{output_path}': {exc}") from exc
        exported.append(output_path)
    return exported


def main() -> int:
    try:
        exported = export_previews()
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        print(f"Preview export failed: {exc}", file=sys.stderr)
        return 1
    print(f"Exported {len(exported)} local PNG review pair(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
