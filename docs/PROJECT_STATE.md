# The Crucible - Resume Here
Updated: 2026-12-03

## Current checkpoint
- Main checkpoint: `0528c5d`; PRs #33, #36, #37, #40, #42, #45 and #46 are merged.
- Combat Lab: deterministic combat batches, positive `--workers`, resumable real-engine full-match batches, report verification, replay inspector, and Desktop Combat/Full-match tabs.
- `--workers` is available on `batch`, `matches`, and `verify`, and in both Desktop tabs. The Desktop **Verify exported report...** button accepts combat and full-match report folders.
- PR #46 verification: **523 tests passed**. Post-merge 216-match study: **216/216 completed and replay-verified** (`0` incomplete, `0` draws).
- Match UI guide/focus flow: see `MATCH_UI_FLOW.md`.
- Card Studio: versioned tooling, fail-closed profiles, candidate backups, provenance and framing controls; live visual pilot remains unverified (`CARD_STUDIO_REVIEW.md`).
- Card templates: standard and full-art v1 complete; sources/fixtures are in `design/cards/`.
- Launch local game harness: `python run_play.py` from repository root.
- `coverage.py v14`; default pack v9 / opt-in package v1; save schema v6 / compatibility 1.
- PR #46 targeting: lethal focus first, then unblocked combat damage (lowest-health / clockwise ties) and public threat (`health + 2 * board_attack`) for non-lethal player damage; 2p unchanged.
- Post-PR #46 study (`studies/SEAT_TARGETING_216_POST_PR46_2026-12-03.md`): P3 4p shutout (`0/96`) resolved (`P1 17, P2 14, P3 31, P4 34`); 3p `package` split `6/6/6`.

## Next implementation
- Treat the six-seed 216-match bot study as diagnostic only; evaluate larger seed samples before any further targeting or balance tuning.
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
