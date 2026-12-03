# Seat-Targeting Study — 216 Full Matches

Run date: 2026-12-03  
Code revision: `3a60e27` (merged PRs #36 and #37)

## Question

After changing practice-opponent target ordering to prefer the lowest-health
player and break equal-health ties clockwise from the acting seat, do control
and package games still show a multiplayer seat-order skew?

## Method

The study crossed 2, 3, and 4 players with the `control` and `package` decks
and `baseline` and `budgeted` policies. Each of the 12 configurations used six
seed rotations; every player seat started once per rotation. Each game used a
4,000-command ceiling. Matches ran with eight workers, and every exported
configuration report was replay-verified with `verify --workers 8`.

Each seed rotation contributes one game per seat. Thus the configurations
contain 12 games for 2 players, 18 for 3 players, and 24 for 4 players, for
216 matches total. The six rotations are the independent seed blocks; rotated
games within a block are correlated and must not be treated as independent
trials.

## Results

All **216/216** requested matches completed, with **0 incomplete games** and
**0 rules draws**. All **216/216** exported records passed deterministic replay.

| Players | Deck | Policy | Matches | Wins by seat | Mean turns |
|---:|---|---|---:|---|---:|
| 2 | control | baseline | 12 | P1 8, P2 4 | 57.67 |
| 2 | control | budgeted | 12 | P1 8, P2 4 | 55.58 |
| 2 | package | baseline | 12 | P1 6, P2 6 | 47.08 |
| 2 | package | budgeted | 12 | P1 9, P2 3 | 49.00 |
| 3 | control | baseline | 18 | P1 9, P2 3, P3 6 | 76.67 |
| 3 | control | budgeted | 18 | P1 9, P2 3, P3 6 | 76.67 |
| 3 | package | baseline | 18 | P1 9, P2 3, P3 6 | 64.44 |
| 3 | package | budgeted | 18 | P1 8, P2 4, P3 6 | 63.72 |
| 4 | control | baseline | 24 | P1 12, P2 8, P3 0, P4 4 | 84.67 |
| 4 | control | budgeted | 24 | P1 12, P2 8, P3 0, P4 4 | 84.67 |
| 4 | package | baseline | 24 | P1 14, P2 6, P3 0, P4 4 | 77.96 |
| 4 | package | budgeted | 24 | P1 10, P2 10, P3 0, P4 4 | 77.21 |

## Interpretation

The earlier control study before the targeting change recorded P3 winning 18/18
three-player games and P3/P4 winning all 24 four-player games (P3 4, P4 20).
After the change, three-player control wins spread across all seats (P1 9, P2 3,
P3 6). Four-player control wins shifted to P1/P2/P4 (12/8/4), with P3 winning
none. Across all four four-player configurations in this study, P1 won 48/96,
P2 32/96, P3 0/96, and P4 16/96.

The targeting change reduced the previous late-seat concentration but did not
remove seat-order bias. The concentration at P1 and absence of P3 wins warrant
further investigation of policy targeting and turn-order effects.

This is a deterministic bot study with six seed blocks, not a human playtest or
proof of balance. The sample is useful for identifying a seat-skew signal, but
is too small to establish precise win-rate estimates or generalize across
different decks, policies, and seeds.

## Reproduction

The local exports and checkpoints from this run are in the ignored directory
`lab-runs/seat-targeting-216-post-merge-3a60e27/`. For each player count, deck,
and policy above, run the following with a unique checkpoint and output path:

```powershell
py -3 run_lab.py matches --players 4 --deck control --policy baseline --seeds 6 --workers 8 --command-limit 4000 --checkpoint lab-runs/p4-control-baseline.sqlite --output lab-runs/p4-control-baseline
py -3 run_lab.py verify lab-runs/p4-control-baseline --workers 8
```

The values shown produce the `4 / control / baseline` row; substitute each
table combination and use distinct paths for every configuration. The study
summary was saved as `study_summary.json` alongside the local exports.
