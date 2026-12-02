# Card Studio continuity and visual review
Updated 2026-12-02 after PR #13 merged. The visual observations below are from the 2026-11-30 source-art review and remain historical art-direction notes.

## Current implementation
- Card Studio tools, presets, art direction and tests are tracked in `design/cards/`.
- CLI and Studio use the same fail-closed profile resolver. Unknown styles and a checkpoint that conflicts with the selected preset are rejected rather than silently combined with unverified sampling settings.
- Prompt generation requires a literal card Art description. A stored art brief is used only while its recorded source description still matches the card.
- The Studio zoom ceiling is 2.5. Standard and Full-Art previews use the renderer's 750×1050 art coordinate space for focus, zoom and flip, so live framing matches saved card framing.
- Both generation paths use `save_art_with_provenance`: previous images are copied to `art/history/`, and each candidate gets a structured JSONL record. A failed image replacement rolls back its new provenance entry and leaves the previous active image in place.
- Studio validates a candidate card through both render styles before persisting it, preserves unedited ability entries, and batch art updates merge into the current fixture data rather than replacing a stale launch-time copy.
- `design/cards/export_previews.py` exports local PNG review sheets from existing standard/full-art SVG pairs. It skips incomplete pairs, reports when no pair is available, and reports optional `resvg_py`/Pillow dependencies without regenerating checked-in SVGs.

## Historical visual observations (2026-11-30)
The original source-art review compared Pebble Buddy, Aster and Atlas Assembly with fresh standard/full-art renders. Those visuals were local candidate artifacts, not approved card art or a GPU/ComfyUI performance check.

| Card | Observation | Direction if regenerating |
| --- | --- | --- |
| Pebble Buddy | Bold cartoon face and cheerful silhouette; the Standard crop loses some lower body | Keep the face readable and stage essential features higher |
| Aster | Gold/navy armor and bright Core motif read clearly; stern expression, weapon and large flame compete with the Core | Emphasize protective warmth and the Core; reduce competing spectacle |
| Atlas Assembly | Low contrast; multiple faces/bodies read as a group | Show one unified protector with one body and clear component joins |

These are visual observations, not owner approval/rejection of a character or a diagnosis of the image model. The art prompt guidance is in [CARD_ART_AI_INSTRUCTIONS.md](CARD_ART_AI_INSTRUCTIONS.md).

## Addressed review gaps
- **Effective-profile parity:** Studio and CLI now share the resolver and fail closed on incompatible checkpoint overrides.
- **Zoom and Standard framing parity:** Studio supports the renderer's 2.5 zoom ceiling and applies the same focus/zoom/flip geometry as rendered output.
- **Candidate preservation and provenance:** accepted art is backed up before replacement; generation settings and output hash are recorded; unsuccessful replacement does not leave a false provenance record.
- **Card data safety:** invalid render candidates are rejected before fixture writes, and changing the visible first ability no longer discards later hidden abilities.
- **Concurrent fixture edits:** the CLI reloads current fixture data and merges only the generated card's art metadata.

## Remaining validation
- No live GPU/ComfyUI generation run or timed batch has been verified. Before a missing-art batch, run a controlled single-card pilot and inspect its saved Standard and Full-Art framing, seed/settings provenance and recovery behavior.
- Generated PNG candidates, history and provenance remain local under ignored `design/cards/art/`; they are not approved deck assets.
- Confirm art selection and approval with the owner before treating generated candidates as final illustrations.
