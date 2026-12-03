# Diagnosis: `package-6` Four-Player `P4` under `budgeted`

Date: 2026-12-03  
Current `main` revision: `4238f0e` (post-PR #37, #46, #51, #52)  
Historical baseline revision: `4e1e7e6` (`PACKAGE_BUDGET.md`, pre-PR #37)

## Summary

The historical `package-6 / 4p / P4` regression (`baseline` win vs. `budgeted`
loss documented in [PACKAGE_BUDGET.md](PACKAGE_BUDGET.md)) **no longer
reproduces on current `main` (`4238f0e`)**: both `baseline` and `budgeted` now
win for `P4` (`39` vs. `45` global turns). Historical worktree probes confirm
that the loss reproduced on `4e1e7e6`, disappeared after PR #37 (`ba74dad`)
and PR #46 (`f2a9ecb`) updated multiplayer seat targeting, and was caused by
`sequencing=True` rather than `followup_budget` or `discard_values`.

**Recommendation:** Do **not** patch `budgeted` for this single historical seed,
and keep live bots on `baseline`. On `4238f0e`, the 18-case `package-5` /
`package-6` package comparison is tied **7/18 vs. 7/18**. Any future `budgeted`
work should start from a larger-sample `run_lab.py study` comparison rather than
single-seed tuning.

## Reproduction Command and Observed Result (`4238f0e`)

```bash
mkdir -p lab-runs && PYTHONPATH=src python3 -m crucible_play.package_eval --ablation --players 4 --seeds package-6 --seat P4 --deck package --policies baseline budgeted --trace-output lab-runs/package-6-p4-budgeted-traces.json > lab-runs/package-6-p4-budgeted-ablation.json
```

| Revision | Policy | Winner | Global turns | Commands | `P4` eliminated | `beacon-03` entries / delivered | `beacon-01` delivered | Focus resources paid |
|---|---|---|---:|---:|---:|---|---:|---:|
| `4238f0e` (`main`, post-PR #46) | `baseline` | **P4** | 39 | 1,259 | — | 0 / 0 | 5 | 14 |
| `4238f0e` (`main`, post-PR #46) | `budgeted` | **P4** | 45 | 1,395 | — | 1 / 0 | 9 | 19 |
| `ba74dad` (post-PR #37, pre-PR #46) | `baseline` | **P4** | 87 | 2,433 | — | 0 / 0 | 31 | — |
| `ba74dad` (post-PR #37, pre-PR #46) | `budgeted` | **P4** | 84 | 2,459 | — | 1 / 1 | 24 | — |
| `4e1e7e6` (pre-PR #37) | `baseline` | **P4** | 39 | 1,259 | — | 0 / 0 | 5 | 14 |
| `4e1e7e6` (pre-PR #37) | `budgeted` | **P3** | 69 | 1,921 | turn 69 | 1 / 0 | 20 | 23 |

## First Same-View Divergent Decision

On both `4238f0e` and `4e1e7e6`, the first same-view divergence between
`baseline` and `budgeted` occurs at **command `386`, global turn `11`, phase
`MainBefore`** (trace index `95`, `kind: effect_discard`; public state:
`health=30`, `available=0`, `deck_count=32`, `creatures=3`):

- **`baseline`** discards `beacon-03` (highest-cost card, cost `5`).
- **`budgeted`** discards `spell-09` (cost `3` discard-recovery action) and
  keeps `beacon-03` (`_keep_value = 25` because `creatures >= 2` and no
  `beacon-03` is on board, vs. `_keep_value = 8` for `spell-09`).

## Hypotheses and Single-Variable Probe Results

Four ranked, falsifiable hypotheses (H1–H4) were posted on Issue #53 before
running probes:

### H1 — Targeting changes eliminated the historical loss (**Confirmed; isolated to PR #37**)
Re-running the exact command on clean detached worktrees of `4e1e7e6` (pre-PR
#37) and `ba74dad` (intermediate post-PR #37 / pre-PR #46) isolates the
transition:
- On `4e1e7e6` (pre-PR #37), the documented `P4` loss reproduces (`baseline` P4
  win in `39` turns vs. `budgeted` `P3` win / `P4` elimination at turn `69`).
- On `ba74dad` (post-PR #37, pre-PR #46), **PR #37 alone already eliminates the
  `P4` loss**: both `baseline` (`87` turns) and `budgeted` (`84` turns) win for
  `P4` (first divergence shifts to command `821`, turn `23`, `MainBefore`).
- On `4238f0e` (post-PR #46 / `main`), both policies continue to win for `P4`
  (`39` vs. `45` turns).

### H2 — `discard_values` keeping `beacon-03` caused the loss (**Falsified**)
Disabling only `discard_values` (`revised-no-discard` in the committed evaluator
and `choose_package_move(..., discard_values=False, preserve_creatures=True,
followup_budget=True)` in the inline probe below) causes `P4` to **lose at turn
`70` (`P3` win)** on **both** `4e1e7e6` and `4238f0e`. Keeping `beacon-03` via
`discard_values=True` was not the cause of the loss; on `4238f0e`, disabling
`discard_values` actually introduces a loss.

### H3 — `sequencing` / `followup_budget` caused the historical loss (**Confirmed for `sequencing`; falsified for `followup_budget`**)

**Committed CLI `--ablation` reproduction** (runs `baseline`, `budgeted`,
`revised`, `revised-no-discard`, `revised-no-setup`, `revised-no-guard` directly
via `src/crucible_play/package_eval.py`):

```bash
PYTHONPATH=src python3 -m crucible_play.package_eval --ablation --players 4 --seeds package-6 --seat P4 --deck package --policies baseline budgeted revised revised-no-discard revised-no-setup revised-no-guard
```

**Single-variable `budgeted` probe** (since `POLICIES` in `package_eval.py`
exposes `revised-no-*` with `followup_budget=False` rather than `budgeted-no-*`,
the single-variable `followup_budget=True` toggles below were verified in-process
without modifying repository code):

```bash
PYTHONPATH=src python3 -c "from functools import partial; import crucible_play.package_opponent as po; from crucible_play.package_eval import evaluate_game; [print(n, (setattr(po, 'choose_budgeted_move', partial(po.choose_package_move, **kw)) or evaluate_game(4, 'package-6', 'P4', 'package', 'budgeted'))['result']) for n, kw in (('discard=F', dict(discard_values=False, preserve_creatures=True, followup_budget=True)), ('seq=F', dict(sequencing=False, preserve_creatures=True, followup_budget=True)), ('guard=F', dict(draw_guard=False, preserve_creatures=True, followup_budget=True)))]"
```

| Variant (config) | Source | `4238f0e` winner (turns) | `4e1e7e6` winner (turns) | `beacon-03` entries | Notes |
|---|---|---|---:|---:|---|
| `baseline` (`choose_move`) | CLI `--ablation` | P4 (39) | P4 (39) | 0 | Control policy |
| `budgeted` (`choose_budgeted_move`) | CLI `--ablation` | P4 (45) | P3 (69, P4 elim 69) | 1 | Full candidate |
| `revised` (`followup_budget=False`) | CLI `--ablation` | P4 (45) | P3 (69, P4 elim 69) | 1 | Identical commands to `budgeted` on both revisions |
| `revised-no-guard` / inline `guard=F` | CLI / inline probe | P4 (45) | P3 (69, P4 elim 69) | 1 | Identical to `budgeted` on both revisions |
| `revised-no-discard` / inline `discard=F` | CLI / inline probe | P3 (70, P4 elim 70) | P3 (70, P4 elim 70) | 0 | Matches baseline turn-11 discard, then loses |
| `revised-no-setup` / inline `seq=F` | CLI / inline probe | P4 (45) | **P4 (49)** | 1 | **Restores P4 win on `4e1e7e6`** |

Isolating `baseline` vs. `revised-no-discard` (identical to inline `discard=F`,
where turn-11 `effect_discard` matches `baseline`) exposes the exact
`sequencing=True` divergence at **command `923`, global turn `26`, phase
`MainBefore`** (trace index `235`, `kind: play_card`; public state:
`health=30`, `available=5`, `deck_count=26`, `creatures=7`):

- **`baseline`** plays `spell-09` (cost `3` discard recovery).
- **`revised-no-discard` / `discard=F`** overrides `spell-09` to play
  `proposal-deep-archive` (cost `5` draw-3, score `50` in
  `choose_package_move` because `len(hand) <= 4`), spending all `5` available
  resources and flipping the `39`-turn `P4` win into a `70`-turn `P4` loss on
  both `4e1e7e6` and `4238f0e`.

### H4 — Current `package-5` / `package-6` fresh-set landscape shifted on `4238f0e` (**Confirmed**)
Running all 18 `package`-deck cases (`package-5` and `package-6` × 2/3/4p × all
seats) on `4238f0e`:

| Seed | `baseline` wins | `budgeted` wins | Win/loss flips on `4238f0e` |
|---|---:|---:|---|
| `package-5` | 4/9 | 4/9 | `2p/P1`: LOSS → WIN (`63t` → `39t`); `4p/P2`: WIN → LOSS (`79t` → `82t`) |
| `package-6` | 3/9 | 3/9 | `3p/P1`: LOSS → WIN (`69t` → `45t`); `3p/P3`: WIN → LOSS (`58t` → `64t`) |
| **Combined** | **7/18** | **7/18** | **+2 gained, −2 lost** (net `0`; `package-6/4p/P4` is a win for both) |

## Limits

- This diagnosis inspects one deterministic seed (`package-6 / 4p / P4`) plus
  the 18-case `package-5` / `package-6` fresh set on local practice bots.
- Single-seed ablation results do not prove that `sequencing=True` or
  `discard_values=True` is broadly harmful or beneficial across larger seed
  populations, and do not establish card balance or human playtest outcomes.

## Recommendation

1. **No code-fix issue for `package-6 / 4p / P4`:** The reported loss no longer
   reproduces on `4238f0e`, and tuning `choose_package_move` for a vanished
   single-seed regression risks overfitting.
2. **Keep live bots on `baseline`:** On `4238f0e`, `budgeted` ties `baseline`
   at `7/18` on `package-5` / `package-6` rather than showing a clear margin.
3. **If `budgeted` promotion is revisited later:** Run a larger multi-seed
   `run_lab.py study --verify` comparison on `package` decks first to establish
   whether `budgeted` has a reproducible net advantage over `baseline` before
   tuning `sequencing` or `discard_values`.
