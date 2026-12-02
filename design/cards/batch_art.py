"""Batch card-art generator for The Crucible using a local ComfyUI server.

Reads design/cards/fixtures.json and design/cards/style_presets.json, queues
missing card artwork one at a time grouped by checkpoint, saves PNGs to
design/cards/art/<id>.png, updates fixtures.json, and re-runs render.py
incrementally after each completed card. Uses Python stdlib only.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROVENANCE_SCHEMA_VERSION = 1
_CARD_ID_RE = re.compile(r"[a-z][a-z0-9-]*")


def resolve_profile(card: dict, presets_doc: dict, style_override=None):
    """Shared fail-closed selection; never infer model compatibility from a name."""
    style_id = style_override or card.get('art_style') or presets_doc['default_style']
    if style_id not in presets_doc['styles']:
        raise ValueError(f"Unknown style '{style_id}' on card '{card.get('id', '?')}'")
    preset = dict(presets_doc['styles'][style_id])
    checkpoint = card.get('art_checkpoint') or preset['checkpoint']
    if checkpoint != preset['checkpoint']:
        raise ValueError(
            f"Card '{card.get('id', '?')}': checkpoint override '{checkpoint}' does not "
            f"match style '{style_id}' checkpoint '{preset['checkpoint']}'. "
            "Clear the override or select a preset configured for that checkpoint; "
            "its sampling settings/workflow have not been verified for this override.")
    return style_id, preset


def build_prompt(card: dict, preset: dict, shared_negative: str) -> tuple[str, str]:
    """One subject-first art brief; no names/rules/UI text for the model to draw."""
    subject = str(card.get('art') or '').strip().rstrip('.')
    if not subject:
        raise ValueError(f"Card '{card.get('id', '?')}' needs a literal Art description before generation.")
    plans_path = ROOT/'art_direction.json'
    plans = json.loads(plans_path.read_text(encoding='utf-8')) if plans_path.exists() else {}
    plan = plans.get('cards', {}).get(card.get('id'), {})
    # Never let a stored brief silently override a newly edited subject.
    if plan.get('source_art') == card.get('art'):
        subject = plan['brief']
    scene = any(kind in card.get('type', '').lower() for kind in ('action', 'reaction', 'upgrade'))
    composition = ('one clear focal event or object' if scene else 'one clear focal subject')
    composition += ', main recognition feature high in the upper quarter, essential objects close to it, side breathing room, calm low-detail lower background'
    color = card.get("color", "Generic")
    parts = [f'({subject}:1.15)', composition]
    if color and color != "Generic":
        parts.append(f"{color.lower()} accents with contrasting natural material colors")
    # Separate medium/style from the old universal hero/framing directions.
    style = ', '.join(part.strip() for part in preset['positive_prefix'].split(',')
        if not any(term in part.lower() for term in ('single centered', 'subject framed', 'open space at bottom')))
    parts.extend([style, 'family-friendly, clear silhouette, strong light-dark separation, illustration only'])
    positive = ", ".join(parts)
    negatives = [shared_negative, preset.get('negative_extra', ''), 'letters, numerals, rules box, stats, UI, duplicate focal subjects, muddy contrast']
    if scene:
        negatives = [n.replace('multiple characters', '') for n in negatives]
    negative = ', '.join(dict.fromkeys(term.strip() for n in negatives for term in n.split(',') if term.strip()))
    return positive, negative


def describe_generation(card, presets_doc, seed=None, style_override=None):
    style_id, preset = resolve_profile(card, presets_doc, style_override=style_override)
    positive, negative = build_prompt(card, preset, presets_doc['shared_negative'])
    return {'prompt_version': 2, 'card_id': card.get('id'), 'style': style_id,
            'checkpoint': preset['checkpoint'], 'seed': seed,
            'dimensions': dict(presets_doc['dimensions']),
            'sampling': {key:preset[key] for key in ('steps','cfg','sampler_name','scheduler')},
            'positive': positive, 'negative': negative,
            'note': 'Prompt placement is guidance, not a guaranteed crop. Review both rendered layouts.'}


def build_api_workflow(
    checkpoint: str,
    positive: str,
    negative: str,
    width: int,
    height: int,
    seed: int,
    preset: dict,
    prefix: str,
) -> dict:
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["4", 1]}},
        "3": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": preset["steps"],
                "cfg": preset["cfg"],
                "sampler_name": preset["sampler_name"],
                "scheduler": preset["scheduler"],
                "denoise": 1.0,
                "model": ["4", 0],
                "positive": ["6", 0],
                "negative": ["7", 0],
                "latent_image": ["5", 0],
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["8", 0]}},
    }


def api_json(url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_for_image(server: str, prompt_id: str, timeout_sec: int = 300) -> dict:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        history = api_json(f"{server}/history/{prompt_id}")
        if prompt_id in history:
            outputs = history[prompt_id].get("outputs", {})
            for node_out in outputs.values():
                images = node_out.get("images") or []
                if images:
                    return images[0]
            raise RuntimeError(f"ComfyUI job {prompt_id} finished without an output image.")
        time.sleep(1.0)
    raise TimeoutError(f"Timed out waiting for ComfyUI job {prompt_id}.")


def fetch_image_bytes(server: str, image_meta: dict) -> bytes:
    qs = urllib.parse.urlencode({
        "filename": image_meta["filename"],
        "subfolder": image_meta.get("subfolder", ""),
        "type": image_meta.get("type", "output"),
    })
    with urllib.request.urlopen(f"{server}/view?{qs}", timeout=30) as resp:
        return resp.read()


def download_image(server: str, image_meta: dict, dest: Path) -> None:
    dest.write_bytes(fetch_image_bytes(server, image_meta))


def save_art_with_provenance(
    card_id: str,
    image_bytes: bytes,
    plan: dict,
    art_dir: Path | None = None,
    *,
    source_tool: str = "batch_art",
) -> dict:
    """Save generated art non-destructively (backing up prior PNG) and append provenance."""
    if not isinstance(card_id, str) or not _CARD_ID_RE.fullmatch(card_id):
        raise ValueError(f"Invalid card_id for art save: {card_id!r}")
    if not isinstance(image_bytes, (bytes, bytearray)) or not image_bytes:
        raise ValueError("image_bytes must be nonempty bytes")
    target_dir = (ROOT / "art") if art_dir is None else Path(art_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / f"{card_id}.png"

    now = datetime.now(timezone.utc)
    ts_iso = now.isoformat()
    ts_slug = now.strftime("%Y%m%dT%H%M%S%fZ")
    previous_backup = None
    if dest.exists():
        old_bytes = dest.read_bytes()
        old_sha8 = hashlib.sha256(old_bytes).hexdigest()[:8]
        history_dir = target_dir / "history"
        history_dir.mkdir(parents=True, exist_ok=True)
        backup_name = f"{card_id}-{ts_slug}-{old_sha8}.png"
        backup_path = history_dir / backup_name
        backup_path.write_bytes(old_bytes)
        previous_backup = f"history/{backup_name}"

    tmp_path = target_dir / f".{card_id}.{uuid.uuid4().hex}.tmp"
    output_sha256 = hashlib.sha256(image_bytes).hexdigest()
    record = {
        "schema_version": PROVENANCE_SCHEMA_VERSION,
        "card_id": card_id,
        "timestamp_utc": ts_iso,
        "source_tool": source_tool,
        "prompt_version": plan.get("prompt_version"),
        "style": plan.get("style"),
        "checkpoint": plan.get("checkpoint"),
        "seed": plan.get("seed"),
        "dimensions": plan.get("dimensions"),
        "sampling": plan.get("sampling"),
        "positive": plan.get("positive"),
        "negative": plan.get("negative"),
        "output_file": f"art/{card_id}.png",
        "output_sha256": output_sha256,
        "previous_backup": previous_backup,
    }
    prov_dir = target_dir / "provenance"
    prov_path = prov_dir / f"{card_id}.jsonl"
    prov_existed = prov_path.exists()
    prov_size_before = prov_path.stat().st_size if prov_existed else 0
    prov_written = False
    try:
        tmp_path.write_bytes(image_bytes)
        prov_dir.mkdir(parents=True, exist_ok=True)
        with prov_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True, ensure_ascii=True) + "\n")
            fh.flush()
        prov_written = True
        tmp_path.replace(dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        if prov_written:
            if prov_existed:
                with prov_path.open("r+b") as fh:
                    fh.truncate(prov_size_before)
            else:
                prov_path.unlink(missing_ok=True)
        raise
    return record


def update_fixture_art(fixtures_path: Path, card_id: str, art_image: str, art_style: str) -> bool:
    """Reload current fixtures.json and merge only art_image/art_style for card_id."""
    current = json.loads(fixtures_path.read_text(encoding="utf-8"))
    updated = False
    for item in current.get("cards", []):
        if item.get("id") == card_id:
            item["art_image"] = art_image
            item["art_style"] = art_style
            updated = True
            break
    if not updated:
        return False
    tmp = fixtures_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    tmp.replace(fixtures_path)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch-generate Crucible card art via ComfyUI.")
    parser.add_argument("--server", default="http://127.0.0.1:8188", help="ComfyUI server URL")
    parser.add_argument("--style", default=None, help="Style preset ID from style_presets.json")
    parser.add_argument("--card", default=None, help="Generate only a single card ID")
    parser.add_argument("--all", action="store_true", help="Regenerate even if art_image already exists")
    parser.add_argument("--seed", type=int, default=42000, help="Base deterministic seed")
    parser.add_argument("--dry-run", action="store_true", help="Print queued prompts without calling ComfyUI")
    args = parser.parse_args()

    fixtures_path = ROOT / "fixtures.json"
    presets_path = ROOT / "style_presets.json"
    art_dir = ROOT / "art"

    fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
    presets_doc = json.loads(presets_path.read_text(encoding="utf-8"))
    width = presets_doc["dimensions"]["width"]
    height = presets_doc["dimensions"]["height"]
    shared_negative = presets_doc["shared_negative"]

    queue: list[tuple[int, dict, str, dict]] = []
    for idx, card in enumerate(fixtures["cards"]):
        if args.card and card["id"] != args.card:
            continue
        if not args.all and card.get("art_image") and (ROOT / card["art_image"]).exists():
            continue
        style_id, preset = resolve_profile(card, presets_doc, args.style)
        build_prompt(card, preset, shared_negative)  # Preflight missing descriptions too.
        queue.append((idx, card, style_id, preset))

    if not queue:
        print("All matching cards already have artwork. Use --all to regenerate.")
        return 0

    # Group by checkpoint so ComfyUI loads each model once per batch
    queue.sort(key=lambda item: item[3]["checkpoint"])
    if not args.dry_run:
        art_dir.mkdir(exist_ok=True)
    client_id = str(uuid.uuid4())
    server = args.server.rstrip("/")

    print(f"Queued {len(queue)} card(s):")
    for idx, card, style_id, preset in queue:
        seed = args.seed + idx
        plan = describe_generation(card, presets_doc, seed=seed, style_override=args.style)
        if args.dry_run:
            print(f"  [{card['id']}] style={plan['style']} ckpt={plan['checkpoint']} seed={seed}")
            print(f"    + {plan['positive']}")
            print(f"    - {plan['negative']}")
            print(f"    {width}x{height}; steps={plan['sampling']['steps']}; cfg={plan['sampling']['cfg']}; sampler={plan['sampling']['sampler_name']}; scheduler={plan['sampling']['scheduler']}")
            continue

        workflow = build_api_workflow(
            checkpoint=plan["checkpoint"],
            positive=plan["positive"],
            negative=plan["negative"],
            width=plan["dimensions"]["width"],
            height=plan["dimensions"]["height"],
            seed=seed,
            preset=plan["sampling"],
            prefix=f"crucible_{card['id']}",
        )
        res = api_json(f"{server}/prompt", {"prompt": workflow, "client_id": client_id})
        prompt_id = res["prompt_id"]
        print(f"Generating [{card['id']}] ({preset['label']}) -> job {prompt_id}...")
        image_meta = wait_for_image(server, prompt_id)
        image_bytes = fetch_image_bytes(server, image_meta)
        prov = save_art_with_provenance(card["id"], image_bytes, plan, art_dir=art_dir, source_tool="batch_art")
        update_fixture_art(fixtures_path, card["id"], prov["output_file"], style_id)
        subprocess.run([sys.executable, str(ROOT / "render.py")], check=True)
        print(f"  Saved {art_dir / (card['id'] + '.png')} (sha256={prov['output_sha256'][:12]}) and updated preview.html")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
