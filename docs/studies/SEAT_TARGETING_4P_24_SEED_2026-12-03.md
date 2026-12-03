# Four-Player Seat-Targeting Study — 24 Seeds / 384 Matches

Run date: 2026-12-03  
Code revision: `e396207` (PR #51 merged)

## Question

Does the late-seat lean in the six-seed post-PR #46 study persist with 24 seed
blocks, or was it small-sample noise?

## Method

The study crossed `control` and `package` decks with `baseline` and `budgeted`
policies for four-player games, using 24 seed rotations and a 4,000-command
limit. It ran through `run_lab.py study --workers 8 --verify` on the real
`crucible_core` engine. The complete command was:

```powershell
py -3 run_lab.py study --players 4 --decks control,package --policies baseline,budgeted --seeds 24 --workers 8 --command-limit 4000 --verify --output lab-runs/seat-targeting-4p-24-seed-e396207
```

Each seed rotation contains one match per experimental seat, producing 96
match records per configuration. The 24 seeds are the independent seed blocks;
the four seat-rotated matches within a block are correlated. In
`control / baseline`, the exports repeat the same seeded game across the four
seat labels, so that row contains 24 distinct seed outcomes rather than 96
independent games. In `control / budgeted`, the experimental seat uses
`choose_budgeted_move` while the other seats use `choose_move`; package rows
rotate which seat receives the package deck. Counts below describe exported
match records and should not be read as independent-trial estimates.

## Results

All **384/384** requested matches completed, with **0 incomplete games** and
**0 rules draws**. All **384/384** exported records passed deterministic replay.

| Deck | Policy | Seed blocks | Requested | Completed | Incomplete | Draws | Verified | Wins by seat | P1/P2 | P3/P4 | Mean turns |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| control | baseline | 24 | 96 | 96 | 0 | 0 | 96 | P1 32, P2 24, P3 16, P4 24 | 56 | 40 | 79.29 |
| control | budgeted | 24 | 96 | 96 | 0 | 0 | 96 | P1 32, P2 24, P3 16, P4 24 | 56 | 40 | 79.29 |
| package | baseline | 24 | 96 | 96 | 0 | 0 | 96 | P1 27, P2 26, P3 12, P4 31 | 53 | 43 | 76.12 |
| package | budgeted | 24 | 96 | 96 | 0 | 0 | 96 | P1 30, P2 25, P3 15, P4 26 | 55 | 41 | 75.60 |
| **All configurations** | — | **24** | **384** | **384** | **0** | **0** | **384** | **P1 121, P2 99, P3 59, P4 105** | **220** | **164** | — |

Across all exported records, P1/P2 won **220/384 (57.3%)** and P3/P4 won
**164/384 (42.7%)**. Early seats won more often in each of the four
configurations.

## Comparison with the Six-Seed Study

The [prior post-PR #46 six-seed study](SEAT_TARGETING_216_POST_PR46_2026-12-03.md)
recorded P1 17, P2 14, P3 31, and P4 34 across its
96 match records: P1/P2 won **31/96 (32.3%)**, while P3/P4 won **65/96
(67.7%)**. The 24-seed study reverses that direction. The two samples are
descriptive and their seat rotations are correlated; this comparison is not a
significance test.

## Interpretation and Limits

- The earlier late-seat lean did **not** persist in this 24-seed sample. Do not
  make another targeting change to address that specific late-seat result based
  on the six-seed study.
- All four configurations instead show a modest early-seat advantage. If
  additional evidence warrants follow-up, investigate first-player and turn
  order effects broadly rather than targeting later seats specifically.
- This remains a deterministic bot study, not proof of card balance or human
  multiplayer balance. The repeated `control / baseline` rotations and other
  within-seed correlations limit treating the 384 records as independent
  trials.

The ignored exports, checkpoints, and machine-readable aggregate summary are
stored in `lab-runs/seat-targeting-4p-24-seed-e396207/`.
