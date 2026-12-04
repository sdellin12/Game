# The Crucible

An original household card battler with imaginative themed decks, private mobile hands, a shared TV battlefield, and a local deterministic balance lab built on the same rules engine.

## Language

### Core entities

**Player**:
A participant in a match who starts at 30 health, pilots a 40-card singleton deck plus one **Leader**, and is subject to **Elimination**.
_Avoid_: User, seat (except for turn-order position)

**Leader**:
A player's single designated champion held outside the 40-card deck, alternating between the **Reserve** and the battlefield with a cumulative +2 resummon cost per battlefield removal.
_Avoid_: Commander, hero, avatar

**Reserve**:
The public off-battlefield zone where a **Leader** starts, returns whenever removed from play, and waits through **Recovery** before it can be summoned again.
_Avoid_: Command zone, bench

**Discard**:
The public zone where a **Player**'s spent, discarded, or defeated non-token cards go.
_Avoid_: Graveyard, trash, scrap

**Exile**:
A separate public zone for ordinary cards removed by an effect; cards retain their owners and do not enter the **Discard** unless another effect moves them.
_Avoid_: Graveyard, void

**Recovery**:
The lockout period lasting until a **Player**'s next Start phase after their **Leader** is removed from the battlefield, during which its reserve abilities and resummoning are disabled.
_Avoid_: Cooldown, stun

**Creature**:
A battlefield permanent with Attack, current Health, and maximum Health, where wounds persist across turns and no universal defense stat exists.
_Avoid_: Minion, unit, monster

**Upgrade**:
An attached card that persists on a **Creature** and goes to its owner's discard if the creature leaves play or disassembles.
_Avoid_: Aura, equipment, enchantment, buff

**Reaction**:
A card class played using normal **Resources** during response windows (including on the controller's own turn), resolving newest-first on the **Chain**.
_Avoid_: Instant, trap, interrupt

### Resources & turns

**Resources**:
The per-turn payment pool that starts at 2, grows its natural base by 1 each own turn up to 10 (with separate card-granted permanent bonuses beyond 10), and refills at Start.
_Avoid_: Mana, energy, gold

**Stored Resource Token**:
A public, controller-owned token consumed directly toward any legal payment (including **Reactions**) without increasing resource capacity.
_Avoid_: Treasure, floating mana

**Chain**:
The newest-first sequence of pending spells, abilities, and **Reactions** that reopens for responses after each resolution.
_Avoid_: Stack, queue

### Combat & protection

**Exhausted**:
The spent state of a **Creature** (such as after attacking or activating an exhaust-cost ability) that still allows blocking at the cost of taking `ceil(1.5 × raw)` damage before **Shield** prevention.
_Avoid_: Tapped, fatigued, tired

**Shield**:
A numeric damage-prevention pool on a **Creature** that consumes incoming post-modifier damage (earliest expiry first) and persists unused until its stated expiry.
_Avoid_: Armor, defense, ward, barrier

**Breakthrough**:
A combat keyword allowing an attacker's excess raw Attack beyond lethal allocations to all blockers (accounting for **Shields** and **Exhausted** modifiers) to damage the defending **Player**.
_Avoid_: Trample, overwhelm, pierce

**Challenge**:
A combat keyword allowing an attacker to fight a specific enemy **Creature** directly with no blockers, no **Breakthrough** overflow, and no **Exhausted**-blocker penalty.
_Avoid_: Fight, duel, provoke

**Defeat**:
The destruction of a **Creature** through lethal damage, sacrifice, or destroy effects, triggering defeat abilities (distinct from **Departure**).
_Avoid_: Death, kill

**Departure**:
A **Creature** or permanent leaving the battlefield without **Defeat**—such as exile, bounce, shuffle, or **Elimination** cleanup.
_Avoid_: Banish, removal (too broad)

**Elimination**:
Permanent removal of a **Player** from the match upon reaching 0 or less health, failing a required draw, or conceding, with no revival.
_Avoid_: Knock-out, revival-eligible loss

### Transformation & assembly

**Transformation**:
An in-play form change of a **Creature** that preserves readiness, compatible **Upgrades**, and whole-number health percentage (rounded up) without triggering entry or **Departure**.
_Avoid_: Morph, evolve

**Combination**:
The assembly of controlled component **Creatures** into a single **Combined Form** outside the 40-card deck, preserving exhaustion, usage limits, and proportional health without triggering entry or **Defeat**.
_Avoid_: Fusion, merge, meld

**Combined Form**:
A distinct card outside the 40-card deck entered via **Combination** with its own printed Attack, maximum Health, and traits rather than an automatic stat sum.
_Avoid_: Fusion creature, composite

### Balance lab

**Profile**:
A versioned candidate stat block (cost, role, Attack, Health) used to test combat math without claiming finalized card balance.
_Avoid_: Balanced card, final card

**Encounter**:
A single deterministic combat scenario evaluated by the headless combat core and verifiable via **Replay**.
_Avoid_: Match, game (reserved for full-match play)

**Checkpoint**:
An atomic SQLite record of completed **Encounter** jobs and attempt history enabling pause, cancel, and resume without recomputing finished work.
_Avoid_: Save file, cache

**Replay**:
A deterministic re-execution of a recorded **Encounter** used to verify that exported results match the current rules engine.
_Avoid_: Log, transcript
