# The Crucible - Resume Here
Updated: 2026-12-02

## Current checkpoint
- Main checkpoint: PR #2 merged; PR #17 for issue #14 is open for review.
- Latest checkpoint: contextual Match guide, no-action navigation/focus and 950×700 visual review complete.
- Combat lab: desktop, portable build, checkpoint runner and replay inspector.
- Card templates: standard/full-art v1 complete; design/cards contains sources.
- Art guidance: CARD_ART_AI_INSTRUCTIONS.md; source/visual findings: CARD_STUDIO_REVIEW.md.
- Launch the local harness: python run_play.py from the Game repository directory.
- Validation: 5 card-template + 2 doc tests pass; 68 docs/links pass; 98 Python sources parse; last full app suite 475.
- Local practice is playable; production full-match coverage remains gated.

## Next implementation
Art next: consistent model/profile selection and generation provenance; CARD_STUDIO_REVIEW.md.
Budgeted policy fixes both known losses; fresh case wins 6/18 vs baseline 4/18, with one regression; live bots stay baseline.
Owner deferred human testing: REQUIREMENTS.md; FAMILY_PLAYTEST.md is a future checklist.
Recommended next: complete review on PR #17; MATCH_UI_FLOW.md records the verified UI scope and remaining device/accessibility work.
Versioned implementation coverage: coverage.py v14; default pack v9 / opt-in package v1; save schema v6 / compatibility 1.

## Read only the relevant entry
Start here, then read one spec/source directly relevant to the current task.
- AI continuation/source map: AI_HANDOFF.md; full document roles: DOCUMENTATION_INDEX.md.
- Product decisions: REQUIREMENTS.md.
- Gameplay rules: RULES_DRAFT.md (canonical; avoid duplicate baseline summaries).
- Timing implementation: FULL_MATCH_TIMING_SPEC.md.
- Harness usage: PLAY_HARNESS.md; persistence policy/evidence: SAVE_FORMAT.md.
- Card design/handoff: CARD_DESIGN.md.
- Proposed discard package: DISCARD_DRAW_PACKAGE.md; data: design/packages/discard_draw.json.
- Lab operation: COMBAT_LAB_QUICKSTART.md.
Expand reads only when a concrete dependency requires it.
Do not read ANSWERS.md, DISCOVERY.md or design/cards/output/* unless asked.
CHANGELOG.md preserves older checkpoints; do not read it by default.

## Working constraints
Keep this file under 50 lines; replace stale status and archive older history.
Edit generators/fixtures, then regenerate artifacts; do not edit generated output.
Default to one agent; scope architecture/timing audits separately when needed.
Batch at most 2-3 questions when blocked; keep changes and summaries focused.
Save compatibility and rollback: SAVE_FORMAT.md; preserve original v1-v5 saves/builds.

## Verification and handoff
Tests: set PYTHONPATH=src, then python -m unittest discover -s tests -q.
Design bundle: python design/cards/make_handoff.py.
Bundle location: dist/CardTemplate-Handoff-v1.zip (local ignored artifact).
Offer concise multiple-choice next steps at completion.
