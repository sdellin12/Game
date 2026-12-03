# 24-Seed Package Policy Comparison: Baseline vs. Budgeted

Date: 2026-12-03  
Source revision: `ec7dbc4480f93b78f1f8e53fc02f7fd8c74274f1` (main after PR #54)  
Runtime: Windows, Python 3.14.3

## Method

The study ran the package deck with both policies at 2, 3, and 4 players. Each policy/player-count configuration used 24 seed rotations (`match-0` through `match-23`), rotating the designated experimental seat through every seat. The command limit was 4,000 and eight workers were used.

```powershell
py -3 run_lab.py study --players 2,3,4 --decks package --policies baseline,budgeted --seeds 24 --workers 8 --command-limit 4000 --verify --output lab-runs/budgeted-baseline-24-seed-2026-12-03
```

The run requested 432 matches across six configurations. All **432/432** completed and passed deterministic replay verification. There were **0 incomplete matches, 0 rules draws, and 0 failed jobs**.

## Results

“Experimental-seat wins” counts games won by the seat using the policy under evaluation. “Wins by seat” counts all winners at each table position. Mean turns and paid refills are per configuration.

| Players | Policy | Matches | Experimental-seat wins | Win rate | Wins by seat | Mean turns | Paid refills |
|---:|---|---:|---:|---:|---|---:|---:|
| 2 | baseline | 48 | 38 | 79.2% | P1 22, P2 26 | 44.79 | 4 |
| 2 | budgeted | 48 | 39 | 81.3% | P1 27, P2 21 | 44.81 | 4 |
| 3 | baseline | 72 | 34 | 47.2% | P1 15, P2 32, P3 25 | 63.04 | 11 |
| 3 | budgeted | 72 | 34 | 47.2% | P1 16, P2 32, P3 24 | 63.75 | 12 |
| 4 | baseline | 96 | 35 | 36.5% | P1 27, P2 26, P3 12, P4 31 | 76.12 | 24 |
| 4 | budgeted | 96 | 34 | 35.4% | P1 30, P2 25, P3 15, P4 26 | 75.60 | 22 |
| **All** | **baseline** | **216** | **107** | **49.5%** | — | — | **39** |
| **All** | **budgeted** | **216** | **107** | **49.5%** | — | — | **38** |

The experimental seat’s result is a tie overall. Budgeted is ahead by one win in 2-player games, tied in 3-player games, and behind by one win in 4-player games. Mean game length is similar. This sample does not show a consistent advantage for budgeted.

## Limits and recommendation

The 24 seeds are independent seed blocks; the seat rotations within each block are correlated and should not be treated as independent samples. These are deterministic local practice-bot results, not evidence of human balance or final card strength. The comparison is diagnostic and does not justify tuning the policy from individual outcomes.

Keep live bots on `baseline`. Run a larger multi-seed comparison before reconsidering budgeted. Raw per-configuration reports and SQLite checkpoints remain in the ignored `lab-runs/budgeted-baseline-24-seed-2026-12-03/` directory and were not committed.
