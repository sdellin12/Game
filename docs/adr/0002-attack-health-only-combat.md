# Attack/Health-only combat with persistent wounds and exhausted-blocker penalty

**Creatures** have only Attack, current Health, and maximum Health—wounds persist across turns, blocking does not exhaust, and an **Exhausted** blocker takes `ceil(1.5 × raw)` damage before **Shield** prevention. No universal defense stat or unrestricted full-bypass rule exists; damage prevention comes from explicit **Shields**, and overflow comes only from **Breakthrough**.

## Considered Options

- **Universal defense stat / armor:** Rejected because subtracting defense on every exchange added arithmetic overhead for household play and flattened small-creature pacing.
- **Unrestricted full-bypass / tapped blockers forbidden:** Rejected in favor of allowing **Exhausted** **Creatures** to still block at a steep damage penalty, preserving defensive counterplay while rewarding pressure.

## Consequences

- Damage pipelines must apply the `ceil(1.5 × raw)` **Exhausted**-blocker modifier strictly before **Shield** prevention (and never apply it to attackers or **Challenge** targets).
- **Breakthrough** lethal-allocation math must account for both **Shields** and the **Exhausted** multiplier, while never converting multiplier bonus into extra **Player** damage.
