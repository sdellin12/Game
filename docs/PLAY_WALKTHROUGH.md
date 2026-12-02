# Local Practice Match Walkthrough

Quick walkthrough of the default local practice game (`python run_play.py`). For UI contract details see [MATCH_UI_FLOW.md](MATCH_UI_FLOW.md); for CLI flags and pack options see [PLAY_HARNESS.md](PLAY_HARNESS.md).

## 1. Launch

From the `Game` repository root (Python 3.11+, no third-party dependencies):

```powershell
py -3 run_play.py
```

- Default mode opens a 2-player lobby with `P1` human and `P2` computer.
- Use `--hotseat --players 2` (or `3`/`4`) for all-human hotseat play.
- Use `--discard-package` to try the opt-in discard/draw package.
- Use `--debug-ui` to fall back to the older text/tab developer screen.

## 2. Lobby & Opening Redraw

1. Select a seat button (`P1`, `P2`, …), choose a deck / reserve identity, and click **Ready**.
2. Once every seat is ready, the host clicks **Start match / deal opening hands**.
3. Acknowledge your private seat to view your 5-card opening hand, check any cards you want to replace, and click **Confirm redraw**. Switching seats or clicking **Hide private hand / public view** (`Alt+H`) clears tentative marks and hides private cards.

## 3. Main Phase, Payment Review & Combat

1. Use the fixed header to see the active player, current phase, priority holder, and next required action.
2. Jump between sections with `Alt+1` (battlefield), `Alt+2` (acknowledged private hand), `Alt+3` (required choice), `Alt+4` (pending effects), and `Alt+5` (history). Each jump scrolls the table and moves keyboard focus into that section without submitting any action.
3. Click **Inspect / play** on a hand card to open the private payment/target review. Adjust ordinary resources or controlled tokens as needed, pick any required target explicitly, and click **Confirm play and payment** (or press `Escape` to cancel without changing game state).
4. During Combat, choose attackers or blockers on their card tiles and confirm the full batch. Blocker assignments remain private until all defenders confirm.

## 4. Required Choices, Saves & Small Windows

- Required discards, deck refills, and damage/trigger orders appear in the bordered **Your required choice** section (`Alt+3`). Use `Alt+Up` / `Alt+Down` to reorder rows in an order list; the `NEXT` marker shows which item resolves first.
- Click **Save game...** / **Load game...** at any time to save or restore a private snapshot (previous snapshots are kept as backups; see [SAVE_FORMAT.md](SAVE_FORMAT.md)).
- The window supports sizes down to `820×620` with dynamic notice wrapping and a scrollable match table.
