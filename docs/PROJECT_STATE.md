# The Crucible - Resume Here
Updated: 2026-12-04

## Current checkpoint
- Main checkpoint: `98c9bd8`; PRs #81 and #82 merged. Codex is implementing Issue #80 on `codex/issue-80-exiled-card-recovery-v8-migration`.
- Combat Lab: deterministic combat batches, positive `--workers`, resumable full-match batches, multi-config study and report verification, replay inspector, and Desktop Combat/Full-match/Study tabs.
- `--workers` is available on `batch`, `matches`, `verify`, and `study`, and in all three Desktop tabs. The Desktop **Verify exported report...** button accepts combat, full-match, and study folders.
- Issue #80 checkpoint: full suite **562 tests passed**; `scripts/audit_docs.py`: **0 errors**. V7 native fixture is archived before the v8 model change.
- Match UI guide/focus flow: see `MATCH_UI_FLOW.md`.
- Card Studio: versioned tooling, fail-closed profiles, candidate backups, provenance and framing controls; live visual pilot remains unverified (`CARD_STUDIO_REVIEW.md`).
- Card templates: standard and full-art v1 complete; sources/fixtures are in `design/cards/`.
- Launch local game harness: `python run_play.py` from repository root.
- `coverage.py v16`; default pack v9 / opt-in package v1; save schema v8 / compatibility 1.
- PR #46 targeting: lethal focus first, then unblocked combat damage (lowest-health / clockwise ties) and public threat (`health + 2 * board_attack`) for non-lethal player damage; 2p unchanged.
- Post-PR #46 six-seed study resolved the 4p P3 shutout; the 24-seed follow-up (`studies/SEAT_TARGETING_4P_24_SEED_2026-12-03.md`) reverses the late-seat lean (P1/P2 220/384 records, P3/P4 164/384). Results remain diagnostic because seat rotations are correlated.

## Next implementation
- Do not change targeting for the prior late-seat lean based on six seeds; the 24-seed study shows a modest early-seat advantage across all configurations. Seek more evidence before turn-order tuning.
- For card art, validate one controlled live ComfyUI generation and framing review before any missing-art batch.
- Package policy study on `ec7dbc4`: baseline and budgeted tied at 107/216 experimental-seat wins across 24 seed rotations; live bots stay baseline. See `studies/BUDGETED_VS_BASELINE_24_SEED_2026-12-03.md`.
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
