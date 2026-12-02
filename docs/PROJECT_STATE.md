# The Crucible - Resume Here
Updated: 2026-12-02

## Current checkpoint
- Main checkpoint: `dd9d0e4`; PRs #24, #26, #27, #30 and #31 are merged.
- Combat Lab: deterministic combat batches, positive `--workers`, resumable real-engine full-match batches, report verification, replay inspector, and Desktop Combat/Full-match tabs.
- Full-match CLI: `run_lab.py matches`; `--workers` is available on both `batch` and `matches`, and in both Desktop tabs.
- Verification on `7929c0d`: **511 tests passed**; docs audit **0 errors** (75 documents, 105 Python sources). PR #30 targeted suite: **23 passed**; PR #31 docs suite: **2 passed**; updated-main full suite not rerun.
- Match UI guide/focus flow: see `MATCH_UI_FLOW.md`.
- Card Studio: versioned tooling, fail-closed profiles, candidate backups, provenance and framing controls; live visual pilot remains unverified (`CARD_STUDIO_REVIEW.md`).
- Card templates: standard and full-art v1 complete; sources/fixtures are in `design/cards/`.
- Launch local game harness: `python run_play.py` from repository root.
- `coverage.py v14`; default pack v9 / opt-in package v1; save schema v6 / compatibility 1.
- Full-match tools exist; representative production balance coverage remains to be established.

## Next implementation
- Run a small reproducible full-match batch through Desktop Lab and verify its exported report before scaling balance experiments.
- For card art, validate one controlled live ComfyUI generation and framing review before any missing-art batch.
- Budgeted policy fixes both known losses; fresh case wins 6/18 vs baseline 4/18 with one regression; live bots stay baseline.
- Household playtesting is deferred until the app takes shape; see `FAMILY_PLAYTEST.md`.

## Read only the relevant entry
- AI continuation/source map: `AI_HANDOFF.md`; document roles: `DOCUMENTATION_INDEX.md`.
- Product decisions: `REQUIREMENTS.md`; gameplay rules: `RULES_DRAFT.md` (canonical).
- Timing implementation: `FULL_MATCH_TIMING_SPEC.md`.
- Harness: `PLAY_HARNESS.md`; persistence: `SAVE_FORMAT.md`.
- Card design: `CARD_DESIGN.md`; discard package: `DISCARD_DRAW_PACKAGE.md`.
- Lab usage: `COMBAT_LAB_QUICKSTART.md`.
- Do not read `ANSWERS.md`, `DISCOVERY.md` or `design/cards/output/*` unless asked.
- `CHANGELOG.md` preserves older checkpoints; do not read it by default.

## Working constraints
- Keep this file under 50 lines; replace stale status and archive older history.
- Edit generators/fixtures, then regenerate artifacts; do not edit generated output.
- Default to one agent; scope architecture/timing audits separately when needed.
- Batch at most 2-3 questions when blocked; keep changes and summaries focused.
- Preserve save compatibility and rollback; see `SAVE_FORMAT.md` (v1-v5 saves/builds).

## Verification and handoff
- Tests: set `PYTHONPATH=src`, then `py -3 -m unittest discover -s tests`.
- Design bundle: `py -3 design/cards/make_handoff.py`.
- Bundle: `dist/CardTemplate-Handoff-v1.zip` (local ignored artifact).
- Offer concise multiple-choice next steps at completion.
