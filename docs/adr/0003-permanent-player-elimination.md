# Permanent player elimination (no revival)

A **Player** who reaches 0 or less health, fails a required draw, or concedes is permanently removed from the match via **Elimination**, with no final revival window or mid-match return. All battlefield objects they own or control are cleared via **Departure** (not **Defeat**), their pending **Chain** actions are removed, and surviving players continue until one remains (or all are eliminated simultaneously in a draw).

## Considered Options

- **Player revival / final revival window:** Explored in early discovery to reduce multiplayer downtime, then superseded because revival loops complicated terminal checkpoints, leader recovery, and match length.

## Consequences

- Match-engine cleanup must treat **Elimination** clearance as **Departure** rather than **Defeat** or sacrifice, while preserving genuine lethal creature **Defeats** from the same event.
- Eliminated seats skip all future turns, refills, and triggers; temporary "until next start" effects referencing an eliminated seat require a bounded expiry convention in the full-match spec.
