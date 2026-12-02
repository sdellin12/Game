# The Crucible - Resume Here
Updated: 2026-12-02

## Current checkpoint
- Main checkpoint: `c806ca8`; PRs #13, #17, #19, and #21 are merged. PR #24 is open for cross-agent review.
- Match UI: phase-specific guide, no-action navigation, focus handling, and minimum-window review are complete; see `MATCH_UI_FLOW.md`.
- Combat Lab: deterministic combat runner, bounded workers, resumable full-match runner, report verification, and replay inspector are implemented.
- Card Studio: tooling, profile validation, framing controls, candidate backups, and JSONL provenance are versioned; visual pilot generation remains unverified.
- Card templates: standard/full-art v1 complete; sources and fixtures are in `design/cards/`.
- Launch the local harness: `python run_play.py` from the Game repository directory.
- Verification on starting `c806ca8`: **500 tests passed**; docs audit **0 errors** (75 docs, 104 Python sources).
- Issue #23 branch: **505 tests passed**; docs audit **0 errors** (75 docs, 105 Python sources).
- `coverage.py v14`; default pack v9 / opt-in package v1; save schema v6 / compatibility 1.
- Full-match tooling exists; representative production balance coverage has not yet been established.

## Next implementation
- Complete review and merge of PR #24, exposing combat workers and full-match batches in the CLI and Desktop Lab.
- Then run a small reproducible balance batch through Desktop Lab and review its verified report before scaling experiments.
- For card art, validate one controlled live ComfyUI generation and framing review before attempting a missing-art batch; see `CARD_STUDIO_REVIEW.md`.
- Budgeted policy fixes both known losses; fresh case wins 6/18 vs baseline 4/18, with one regression; live bots stay baseline.
- Owner deferred household playtesting until the app takes shape; `FAMILY_PLAYTEST.md` is a future checklist.

## Read only the relevant entry
Start here, then read one spec/source directly relevant to the current task.
- AI continuation/source map: `AI_HANDOFF.md`; full document roles: `DOCUMENTATION_INDEX.md`.
- Product decisions: `REQUIREMENTS.md`.
- Gameplay rules: `RULES_DRAFT.md` (canonical; avoid duplicate baseline summaries).
- Timing implementation: `FULL_MATCH_TIMING_SPEC.md`.
- Harness usage: `PLAY_HARNESS.md`; persistence policy/evidence: `SAVE_FORMAT.md`.
- Card design/handoff: `CARD_DESIGN.md`.
- Proposed discard package: `DISCARD_DRAW_PACKAGE.md`; data: `design/packages/discard_draw.json`.
- Lab operation: `COMBAT_LAB_QUICKSTART.md`.
Expand reads only when a concrete dependency requires it.
Do not read `ANSWERS.md`, `DISCOVERY.md` or `design/cards/output/*` unless asked.
`CHANGELOG.md` preserves older checkpoints; do not read it by default.

## Working constraints
Keep this file under 50 lines; replace stale status and archive older history.
Edit generators/fixtures, then regenerate artifacts; do not edit generated output.
Default to one agent; scope architecture/timing audits separately when needed.
Batch at most 2-3 questions when blocked; keep changes and summaries focused.
Save compatibility and rollback: `SAVE_FORMAT.md`; preserve original v1-v5 saves/builds.

## Verification and handoff
Tests: set `PYTHONPATH=src`, then `py -3 -m unittest discover -s tests`.
Design bundle: `py -3 design/cards/make_handoff.py`.
Bundle location: `dist/CardTemplate-Handoff-v1.zip` (local ignored artifact).
Offer concise multiple-choice next steps at completion.
