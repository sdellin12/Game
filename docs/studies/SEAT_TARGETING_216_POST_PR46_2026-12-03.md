# Seat-Targeting Study — 216 Full Matches (Post-PR #46)

Run date: 2026-12-03  
Code revision: `0528c5d` (merged PR #45 and PR #46 / Issue #43)

## Question

After PR #46 updated practice-opponent targeting to prefer lethal focus first,
then maximize unblocked combat damage (tie-breaking on lowest health and
clockwise seat distance) and target highest public threat (`health + 2 *
board_attack`) for non-lethal player damage, does the four-player P3 shutout
resolve without introducing stalls or changing two-player behavior?

## Method

This study repeats the 12-configuration matrix from
[the prior `3a60e27` study](SEAT_TARGETING_216_2026-12-03.md): 2, 3, and 4
players crossed with `control` and `package` decks and `baseline` and
`budgeted` policies, six seed rotations per configuration, and a 4,000-command
ceiling. Matches ran via `run_lab.py matches --workers 2`, and every exported
configuration report passed `run_lab.py verify --workers 2`.

Each seed rotation runs one match per seat (12 matches for 2p, 18 for 3p, 24
for 4p; 216 total). The six rotations are the independent seed blocks; rotated
matches within a block are correlated. In `control / baseline` mirrors, rotating
the experimental seat changes neither deck nor policy, so those 12/18/24 rows
repeat the same six seeded games across seats and represent six distinct seed
outcomes rather than independent trials. (In `control / budgeted`, the
experimental seat uses `choose_budgeted_move` while other seats use
`choose_move`, so seat rotation changes which seat runs the budgeted policy.)

## Results

All **216/216** requested matches completed, with **0 incomplete games** and
**0 rules draws**. All **216/216** exported records passed deterministic replay.

| Players | Deck | Policy | Matches | Wins by seat | Mean turns |
|---:|---|---|---:|---|---:|
| 2 | control | baseline | 12 | P1 8, P2 4 | 57.67 |
| 2 | control | budgeted | 12 | P1 8, P2 4 | 55.58 |
| 2 | package | baseline | 12 | P1 6, P2 6 | 47.08 |
| 2 | package | budgeted | 12 | P1 9, P2 3 | 49.00 |
| 3 | control | baseline | 18 | P1 9, P2 6, P3 3 | 76.67 |
| 3 | control | budgeted | 18 | P1 9, P2 6, P3 3 | 76.67 |
| 3 | package | baseline | 18 | P1 6, P2 6, P3 6 | 61.00 |
| 3 | package | budgeted | 18 | P1 6, P2 6, P3 6 | 59.44 |
| 4 | control | baseline | 24 | P1 4, P2 4, P3 8, P4 8 | 84.83 |
| 4 | control | budgeted | 24 | P1 4, P2 4, P3 8, P4 8 | 84.83 |
| 4 | package | baseline | 24 | P1 4, P2 4, P3 7, P4 9 | 77.62 |
| 4 | package | budgeted | 24 | P1 5, P2 2, P3 8, P4 9 | 75.62 |

## Before vs. After (`3a60e27` → `0528c5d`)

| Seat count | `3a60e27` aggregate wins | `0528c5d` aggregate wins | Notes |
|---:|---|---|---|
| 2p (48) | `P1 31, P2 17` | `P1 31, P2 17` | Identical per row; 2p behavior unchanged. |
| 3p (72) | `P1 35, P2 13, P3 24` | `P1 30, P2 24, P3 18` | Both `package` rows split evenly (`6/6/6`). |
| 4p (96) | `P1 48, P2 32, P3 0, P4 16` | `P1 17, P2 14, P3 31, P4 34` | P3 shutout (`0/96`) resolved; every seat wins in every 4p config. |

## Interpretation & Limits

- **P3 dogpile shutout resolved without stalling:** Every seat now records wins
  in every 3p and 4p configuration, with 0 incomplete games and nearly unchanged
  turn lengths (4p `control` mean 84.83 vs. 84.67; 4p `package` mean 75.62–77.62
  vs. 77.21–77.96).
- **Residual late-seat lean:** Across the four 4p configurations on these six
  seed blocks, later seats (`P3/P4`: 65/96) won more often than early seats
  (`P1/P2`: 31/96). On six seed blocks, this is a diagnostic signal rather than
  a precise win-rate estimate.
- **Diagnostic bot study only:** Deterministic local bot runs on six seed blocks
  do not prove card balance or replace human playtesting.

## Reproduction

Local exports and checkpoints from this run are stored in the git-ignored
directory `lab-runs/seat-targeting-216-post-merge-0528c5d/` with an aggregate
`study_summary.json`. For each `(players, deck, policy)` row above, run:

```powershell
py -3 run_lab.py matches --players 4 --deck control --policy baseline --seeds 6 --workers 2 --command-limit 4000 --checkpoint lab-runs/p4-control-baseline.sqlite --output lab-runs/p4-control-baseline
py -3 run_lab.py verify lab-runs/p4-control-baseline --workers 2
```
