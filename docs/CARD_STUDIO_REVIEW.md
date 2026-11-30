# Card Studio continuity and visual review
Verified 2026-11-30 against local source/data; owner handoff dated2026-11-30.

## What is present
- Active `design/cards/card_studio.py` includes inline standard/full-art SVG hosts,
  pan/zoom/flip controls, pointer drag/wheel listeners and single/batch API handlers.
  This verifies source presence, not a browser session or measured 60 FPS behavior.
- Active render.py already contains all 11 `SPARK_ICONS`, blank-template generation,
  image cover-cropping, shared framing fields, full-face art and translucent panels.
  No old icon patch or replacement renderer should be merged blindly.
- 14 fixture records; three referenced illustrations currently exist: Pebble Buddy,
  Aster and Atlas Assembly. Studio is untracked local work, alongside batch helper,
  presets and images. Current review does not publish those files as approved assets.
- Seven style presets select the named SDXL-Lightning checkpoint. Existence of the
  actual model file, server readiness and hardware timings were not independently
  checked. No ComfyUI job, download, deletion or server restart was performed.

## Visual observations
The three source PNGs and fresh standard/full-art renders from current render.py
were inspected. Review PNG pairs are local artifacts in `dist/card-art-review/`;
the existing design outputs/reference previews were not regenerated or replaced.
The older preview-*.png files are historical layout references, not the current
illustration/style target. Use the current art images and source-rendered cards.

| Card | Observed | Recommended correction |
| --- | --- | --- |
| Pebble Buddy | Clear bold cartoon face and cheerful silhouette; standard crop loses lower body | Useful default style reference; stage face higher for denser cards |
| Aster | Gold/navy armor and bright Core motif read clearly; stern face, weapon and large flame backdrop dominate | If continuing this identity, emphasize protective warmth/Core and reduce competing spectacle |
| Atlas Assembly | Low contrast; several faces/bodies read as a group | Generate one unified protector with explicit body count/component joins; verify checkpoint first |

These are art-direction findings, not owner approval/rejection of a character or
proof of why a model produced an image. Art instructions and crop acceptance are
in [CARD_ART_AI_INSTRUCTIONS.md](CARD_ART_AI_INSTRUCTIONS.md).

## Concrete gaps before a deck batch
1. **Checkpoint inconsistency.** Atlas has `art_checkpoint` set to
   `DreamShaper_8_pruned.safetensors`. Studio honors that override while borrowing
   the selected preset's six-step/CFG2 SDXL settings. CLI batch ignores the card
   override and uses the preset checkpoint. This is a plausible contributor to
   inconsistent results, not a reproduced GPU diagnosis. First clear an unintended
   override for a controlled Studio retry; next make effective-profile selection
   consistent across both paths with targeted tests.
2. **Ratio/framing precision.**768×1088 is not exact5:7; it is about 1.18% narrower
   relative to height. Cover-cropping prevents squashing but removes a little
   source content. Studio zoom ends at 2.2; renderer accepts 2.5. Shared geometry is
   present in both sources, but browser live-vs-saved drag parity is unverified.
3. **Prompt specificity.**"Two friendly robots joined into one protector" can
   still produce multiple figures. Describe one body and visible component joins.
   "Warm guardian" also needs an explicit expression, pose and essential Core prop.
4. **Reproducibility/overwrite.**Generation returns a seed but does not persist a
   complete prompt/model/settings manifest. Both generation paths overwrite the
   accepted filename. Preserve a candidate copy before experiments; add explicit
   versioned candidates/provenance before treating the pipeline as durable production.
5. **Stale tools/docs.**export_previews.py still expects `pup`, which is not a
   current base fixture. Gallery wording hardcodes 15 examples although there are 14.
   Correct those generators when doing the next Studio integration slice; avoid
   regenerating all design outputs merely for this documentation review.

## Continuation order
Use the art brief now. Next implement consistent effective model/profile handling
and generation provenance in an isolated, testable Studio change, preserving
fixtures/art with backup/rollback. Then verify live-vs-saved framing and try 2–3
single-card candidates before a missing-art batch. Model/device behavior should be
verified locally when that generation work is requested.

The handoff's proposed engine timing/draw/cleanup milestones are stale: those
covered local mechanics already exist. Current engine status and next app task
remain in PROJECT_STATE.md. Do not restart that implementation from the handoff.
