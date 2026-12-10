# Starter-Rule Coverage Audit & Implementation Slices

Status: planning specification for [Issue #88](https://github.com/sdellin12/Game/issues/88) / [Issue #89](https://github.com/sdellin12/Game/issues/89), audited on `main` (`4126fc9`) against [coverage.py](../src/crucible_core/coverage.py) (`v16`, `full_match_enabled: False`) and [SAVE_FORMAT.md](SAVE_FORMAT.md) (`schema v8 / compatibility 1`).

> Draft rules in [RULES_DRAFT.md](RULES_DRAFT.md), product intent in [REQUIREMENTS.md](REQUIREMENTS.md), and Combat Lab studies do **not** establish rules-engine completion. Unsupported fields, instructions, and keywords must continue to fail closed (`UnsupportedMatchRule` / `UnsupportedTurnRule`) until each bounded slice lands with exact tests and save-migration coverage. No rule mechanics or save-schema changes are implemented by this document.

---

## 1. Classification of All 11 `coverage.py` Exclusions

| # | Exact Exclusion Key (`MATCH_COVERAGE['excluded']`) | Current Status | Source Seam | First-Release / Deferred Decision |
| --- | --- | --- | --- | --- |
| 1 | `unreviewed-build-save-migrations-and-network-reconnect` | **Partial / Missing:** Local manual `v1`–`v8` save migration works; household server autosave, reconnect snapshots, and runtime-independent shuffle do not. | [persistence.py](../src/crucible_play/persistence.py), [migrate.py](../src/crucible_play/migrate.py), [commands.py](../src/crucible_core/commands.py), [lobby.py](../src/crucible_core/lobby.py) | **First-release required** (Issue #88 Tracks 3–4; unreviewed build coercion remains permanently rejected). |
| 2 | `network-session-authentication` | **Missing:** `crucible_core` trusts caller-supplied `session_actor`; no pairing, adult PIN, or transport auth exists. | [commands.py](../src/crucible_core/commands.py), [views.py](../src/crucible_core/views.py) | **First-release required** (Issue #88 Tracks 3–4, external to pure `crucible_core`). |
| 3 | `zone-moves-deck-and-hand-transfers` | **Missing:** `MillCards` (deck to discard), `ReturnToDeck` (with pinned shuffle), and forced opponent hand discard are unimplemented. | [match.py](../src/crucible_core/match.py), [commands.py](../src/crucible_core/commands.py), [views.py](../src/crucible_core/views.py) | **First-release required** (**Slice S3** — Purple milling/disruption & Departure shuffle; cross-player card-steal/hand-swap deferred unless authored). |
| 4 | `multiple-targets-modes-x-discounts` | **Missing:** Card definitions allow only single `$target` and fixed integer `cost`. | [cards.py](../src/crucible_core/cards.py), [leaders.py](../src/crucible_core/leaders.py), [match.py](../src/crucible_core/match.py), [commands.py](../src/crucible_core/commands.py) | **First-release required (bounded subset)** (**Slice S7** — Teal modal choice, up to 2 typed targets, variable `X`, bounded cost discounts preserving un-discountable leader `+2` resummon tax; arbitrary formulas deferred). |
| 5 | `authored-health-sacrifice-costs-and-replacements` | **Missing:** Only ordinary resource/token payments and refill life costs exist. | [cards.py](../src/crucible_core/cards.py), [resources.py](../src/crucible_core/resources.py), [match.py](../src/crucible_core/match.py), [commands.py](../src/crucible_core/commands.py) | **Split:** Authored health & creature-sacrifice costs **First-release required** (**Slice S6** — Black identity); general replacement-effect hooks **Deferred (post-v1)**. |
| 6 | `custom-leader-cost-formulas` | **Missing:** Default cumulative `+2` summon tax per battlefield removal is implemented. | [leaders.py](../src/crucible_core/leaders.py), [match.py](../src/crucible_core/match.py) | **Deferred (post-v1)** ([RULES_DRAFT.md](RULES_DRAFT.md): exact custom formulas not selected; default `+2` covers starter leaders). |
| 7 | `transform-combine-and-continuous-stat-modifiers` | **Missing:** Structural `attached_to` detachment exists, but Upgrade cards, continuous ATK/maxHP layers, Transformation, and Combination/Separation do not. | [cards.py](../src/crucible_core/cards.py), [combat.py](../src/crucible_core/combat.py), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py) | **First-release required** (split into **Slice S5** Upgrades & stat modifiers, **Slice S9a** Transformation, **Slice S9b** Combination/Separation). |
| 8 | `continuous-stat-modifier-durations-and-custom-expiry-replacements` | **Missing:** Timed `Shield` expiry exists; timed ATK/maxHP modifier expiry and custom expiry replacements do not. | [durations.py](../src/crucible_core/durations.py), [match.py](../src/crucible_core/match.py) | **Split:** Timed ATK/maxHP stat-modifier expiry (`turn_end`, `next_start` with boost-loss HP cap) **First-release required** (**Slice S5**); custom expiry replacements **Deferred (post-v1)**. |
| 9 | `nested-timed-grants-in-registered-expiration-payloads` | **Missing:** Explicitly rejected in `_validate_durations`. | [match.py](../src/crucible_core/match.py) | **Deferred (post-v1)** (no starter requirement; keeps duration expiration acyclic). |
| 10 | `authored-any-watch-targeted-trigger-rewards-and-damage-attack-triggers` | **Partial:** Internal `TriggerSpec` supports `defeat`/`departure`/`turn_start`/`turn_end`/`card_drawn`/`card_discarded` and `watch='any'`; authored card triggers are restricted to `permanent`, `card_drawn`/`card_discarded`, `watch='self'`, and `$controller` rewards; `attack_declared` and `damage_dealt` are unimplemented. | [cards.py](../src/crucible_core/cards.py), [combat.py](../src/crucible_core/combat.py), [match.py](../src/crucible_core/match.py) | **First-release required (bounded subset)** (**Slice S4** — authored creature/permanent triggers for `enter_battlefield`, `defeat`, `departure`, `turn_start`, `turn_end`, `attack_declared`, post-prevention `damage_dealt > 0`, `watch='any'`, with explicit loop/per-turn bounds). |
| 11 | `repeated-recharge-debt-and-penalty-bypass` | **Missing:** `turns.py` raises `UnsupportedTurnRule` for multiple off-turn refills before Recharge or mandatory draw/refill during Recharge. | [turns.py](../src/crucible_core/turns.py), [match.py](../src/crucible_core/match.py) | **Split:** Deterministic handling of repeated off-turn refill & mandatory draw during Recharge **First-release required** (**Slice S10**, pending Gate H3 sign-off); penalty-bypass card effects **Deferred (post-v1)**. |

---

## 2. Starter-Rules Traceability Matrix (`RULES_DRAFT.md` & `REQUIREMENTS.md` vs Code & Tests)

| Domain | Rule / Requirement Area | Status | Code & Test Evidence | Gap / Owner Track |
| --- | --- | --- | --- | --- |
| **Setup & Lobby** | 40-card singleton + leader, 5-card opening, private selective redraw, count/order reveal, frozen hashes | **Partial** | [lobby.py](../src/crucible_core/lobby.py), [practice.py](../src/crucible_content/practice.py), [test_lobby_harness.py](../tests/test_lobby_harness.py) | **Gap G6:** `practice.py` restricts colors to `Generic`/`Gold`/`Green`/`Silver`; no immutable mechanical-identity variant check across name/art edits yet (**Slice S10** / Track 5b). |
| **Turns & Refill** | `Start -> Draw -> Main -> Combat -> Main -> End`, 2p skip first draw, Start boundary maintenance, paid refill, Recharge, End discard to 7 | **Partial** | [turns.py](../src/crucible_core/turns.py), [match.py](../src/crucible_core/match.py), [durations.py](../src/crucible_core/durations.py), [test_turns.py](../tests/test_turns.py), [test_durations.py](../tests/test_durations.py) | Excluded #11 (`repeated-recharge-debt-and-penalty-bypass`) & within-Start priority ordering for authored Start triggers (**Slices S4, S10**). |
| **Priority & Chain** | Newest-first `Chain`, fixed circular pass/reset, revision checks, `NegateEffect`, whole-effect survival | **Partial** | [priority.py](../src/crucible_core/priority.py), [match.py](../src/crucible_core/match.py), [test_priority.py](../tests/test_priority.py), [test_match.py](../tests/test_match.py) | **Gap G7:** Chosen autopass preferences & optional pause when holding no legal reaction without leaking hand legality (**Tracks 3–4** under #88). |
| **Resources & Payments** | Pool 2..10 + permanent bonuses + ongoing capacity, exact payment, consumed Stored Resource Tokens | **Partial** | [resources.py](../src/crucible_core/resources.py), [match.py](../src/crucible_core/match.py), [test_resources.py](../tests/test_resources.py) | **Gap G2:** Authored `CreateResourceToken` / `CreateCreatureToken` missing (**Slice S2**). Multi-cost/X/discounts (**Slice S7**), health/sacrifice costs (**Slice S6**). |
| **Direct Creature & Player Effects** | Player damage/heal, draw, `DiscardThenDraw`, destroy/bounce/exile, discard & exile recovery, `GrantShield` | **Partial** | [match.py](../src/crucible_core/match.py), [test_match.py](../tests/test_match.py), [test_exile.py](../tests/test_exile.py), [test_recovery.py](../tests/test_recovery.py), [test_effect_discard.py](../tests/test_effect_discard.py), [test_zone_moves.py](../tests/test_zone_moves.py) | **Gap G1:** Direct `DamageCreature` & `HealCreature` missing (**Slice S1**). Deck/hand moves missing (**Slice S3**). |
| **Triggers & Activated Abilities** | Optional `Use/Skip`, private order confirmation, `card_drawn`/`card_discarded` permanent triggers, `ActionSpec` | **Partial** | [match.py](../src/crucible_core/match.py), [test_optional_triggers.py](../tests/test_optional_triggers.py), [test_authored_triggers.py](../tests/test_authored_triggers.py), [test_draw_discard_triggers.py](../tests/test_draw_discard_triggers.py), [test_trigger_rewards.py](../tests/test_trigger_rewards.py) | **Gap G3:** Card-authored battlefield activated abilities (`CardDefinition.activated_abilities`) missing; exclusion #10 expanded authored triggers missing (**Slice S4**). |
| **Combat** | Simultaneous damage, `ceil(1.5x)` Exhausted-blocker modifier before Shields, `Breakthrough`, `Challenge`, private blocker locks, damage orders | **Partial** | [combat.py](../src/crucible_core/combat.py), [combat_flow.py](../src/crucible_core/combat_flow.py), [test_combat.py](../tests/test_combat.py), [test_combat_flow.py](../tests/test_combat_flow.py) | **Gap G4:** `'haste'` summon-eligibility keyword missing (**Slice S4**). Per-source combat attribution uses `DamageEvent.source_ids` seam (**Slice S4**); multi-fight/source ordering for `Challenge` with triggers needs fixture verification. |
| **Upgrades, Stats, Transform & Combine** | Structural `attached_to` detach on leave | **Missing** | [cards.py](../src/crucible_core/cards.py), [match.py](../src/crucible_core/match.py) | Excluded #7 & #8 + **Gap G4** (`<=2` validated creature traits) (**Slices S4, S5, S9a, S9b**). Optional copy-token creation (`CreateCopyToken`) & `ChangeControl` noted as post-v1 unless a starter card requires them (`owner != controller` elimination cleanup already exists). |
| **Gold Tactical Assistance** | Explicit offer, optional recipient accept/decline, bounded reward only on real accepted benefit | **Missing** | *(None in `crucible_core`)* | **Gap G5:** Engine offer/accept/decline transaction + projection choice + anti-empty-loop validation (**Slice S8**). |
| **Leaders & Elimination** | Outside-deck Reserve/Battlefield, `+2` cumulative tax, Recovery, reserve/battle/both-location abilities, permanent Elimination + cleanup | **Implemented** (for starter `+2` rules) | [leaders.py](../src/crucible_core/leaders.py), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py), [test_leaders.py](../tests/test_leaders.py), [test_multiplayer_trigger_stress.py](../tests/test_multiplayer_trigger_stress.py) | Cross-owner combined-component elimination cleanup deferred to **Slice S9b**; custom leader formulas deferred (#6). |
| **Views, Commands, Saves & AI** | Allowlisted projections, session-bound `route_command`, v1–v8 save conversion & atomic replacement, view-only opponent & Hint | **Partial** | [views.py](../src/crucible_core/views.py), [commands.py](../src/crucible_core/commands.py), [persistence.py](../src/crucible_play/persistence.py), [migrate.py](../src/crucible_play/migrate.py), [opponent.py](../src/crucible_play/opponent.py), [hint.py](../src/crucible_play/hint.py), [test_commands_cards_views.py](../tests/test_commands_cards_views.py), [test_save_migration.py](../tests/test_save_migration.py) | Runtime-independent shuffle, household autosave/reconnect, session auth, and autopass neutrality live in **Tracks 3–4** under #88. |

### Starter-Rule Gaps Not Explicitly Named in `coverage.py['excluded']`
1. **G1 — Direct creature damage & creature healing** (`DamageCreature`, `HealCreature`) -> **Slice S1**.
2. **G2 — Authored Stored Resource Token & Creature Token creation** (`CreateResourceToken`, `CreateCreatureToken`) -> **Slice S2**.
3. **G3 — Card-authored battlefield activated abilities** (`CardDefinition.activated_abilities` compiled into `ActionSpec` on entry) -> **Slice S4**.
4. **G4 — Validated creature gameplay traits (`<=2` labels) & temporary Haste (`'haste'`)** -> **Slice S4**.
5. **G5 — Gold tactical assistance offer / accept / decline transaction** -> **Slice S8**.
6. **G6 — 10-color + Generic starter validation & immutable mechanical-identity singleton check** -> **Slice S10** / Track 5b.
7. **G7 — Autopass & timing-leak-neutral pause when holding no legal reaction** -> Issue #88 **Tracks 3–4**.

*(Note: `coverage.py` exclusions #1 `unreviewed-build-save-migrations-and-network-reconnect` and #2 `network-session-authentication` belong to Issue #88 **Tracks 3–4**, not Track 5a rules slices.)*

---

## 3. Ordered Bounded Implementation Slices (Candidate Issue Queue)

**Slices S1, S2, and S3 are unblocked and independently reviewable now** (each can be picked up immediately after this audit merges, before Gate H1/H2/H3 hardware or owner sign-offs). Every schema bump below follows [SAVE_FORMAT.md](SAVE_FORMAT.md): archive a native pre-slice fixture under `tests/fixtures/` with its exact hash and next-command result, reject premature fields/records in older schemas, preserve existing packs/saves unchanged, and bump `persistence.VERSION` only when the dataclass/instruction record set changes (keeping `COMPATIBILITY_VERSION = 1` whenever prior instruction semantics stay unchanged).

### Slice S1 — Direct Creature Damage & Creature Healing *(Ready to open first; independent)*
- **Goal:** Support `DamageCreature` (post-prevention creature damage through `Shield`s with lethal `Defeat` cleanup, zero damage when fully prevented) and `HealCreature` (capped at `max_health`, no overheal).
- **Source seam:** [match.py](../src/crucible_core/match.py) (new step dataclasses, `_steps_valid`, `_validate_card_definition`, `_bound_card_steps`, `_run`), [combat.py](../src/crucible_core/combat.py) (shared shield-consumption helper so effect damage and combat damage cannot drift).
- **Test fixture:** Dedicated test module (e.g., `tests/test_creature_effects.py`) + archived v8 pre-S1 save fixture under `tests/fixtures/`.
- **Save-schema consequence:** Bump `v8 -> v9` (`COMPATIBILITY_VERSION = 1`), register `DamageCreature` and `HealCreature` in [persistence.py](../src/crucible_play/persistence.py), add pass-through `v1`–`v8` validation/conversion in [migrate.py](../src/crucible_play/migrate.py) rejecting premature S1 records in `<=v8`.
- **Prerequisites:** None.

### Slice S2 — Authored Token Creation (Stored Resource Tokens & Creature Tokens) *(Ready to open first; independent)*
- **Goal:** Enable `CreateResourceToken` (quantity/value) and `CreateCreatureToken` (attack, health, optional keywords/traits; default summon wait) so Silver, Green, White, and Gold token designs work through cards and leaders.
- **Source seam:** [match.py](../src/crucible_core/match.py) (step dataclasses, deterministic `MatchObject` token ID generation, entry/stabilization), [views.py](../src/crucible_core/views.py) (public token identity rendering).
- **Test fixture:** Dedicated token-creation test module testing payment consumption, departure cleanup (`token` never enters discard/exile/refill), and controller-only ownership + archived pre-S2 save fixture.
- **Save-schema consequence:** Bump save schema (next sequential `VERSION`, `COMPATIBILITY_VERSION = 1`); register new instruction dataclasses; preserve all older saves while rejecting premature token-creation steps in older schemas.
- **Prerequisites:** None (sequence `VERSION` with S1/S3 at claim time).

### Slice S3 — Deck & Hand Zone Moves (`zone-moves-deck-and-hand-transfers`) *(Ready to open first; independent)*
- **Goal:** Implement `MillCards` (top N from deck to discard without triggering hand-discard observers), `ForceHandDiscard` (opponent discards chosen/random-seeded card with hand-discard triggers), and `ReturnToDeck` (battlefield/discard/hand card returned and shuffled with pinned deterministic RNG).
- **Source seam:** [match.py](../src/crucible_core/match.py), [commands.py](../src/crucible_core/commands.py) (pinned RNG shuffle counter reuse), [views.py](../src/crucible_core/views.py) (private forced-discard prompt).
- **Test fixture:** Expand [test_zone_moves.py](../tests/test_zone_moves.py) & [test_commands_cards_views.py](../tests/test_commands_cards_views.py) + archived pre-S3 fixture; verify empty-deck mill does not trigger paid refill (`RULES_DRAFT.md`: only failed *required draws* eliminate/trigger refill).
- **Save-schema consequence:** Bump save schema + `COMPATIBILITY_VERSION = 1`; register new instructions and any pending opponent-discard cursor fields; reject premature records in prior schemas.
- **Prerequisites:** None (coordinate final `VERSION` numbering sequentially if S1/S2 merge first).

### Slice S4 — Card-Authored Activated Abilities, Traits, `'haste'`, & Expanded Triggers (Exclusion #10 Bounded)
- **Goal:** Add `ActivatedAbility` on `CardDefinition` (battlefield activation on permanents/creatures with exhaust/per-turn limits), `traits: tuple[str, ...]` (`<=2` validated labels), `'haste'` temporary/printed eligibility-only keyword, and authored triggers for `enter_battlefield`, `defeat`, `departure`, `turn_start`, `turn_end`, `attack_declared`, `damage_dealt` (`>0` post-prevention via `DamageEvent.source_ids`), and `watch='any'` with explicit per-turn/loop caps and within-`Start` priority ordering.
- **Source seam:** [cards.py](../src/crucible_core/cards.py), [combat.py](../src/crucible_core/combat.py), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py).
- **Test fixture:** Expand [test_authored_triggers.py](../tests/test_authored_triggers.py) + new activated/combat-trigger tests verifying prevented `0` damage does not trigger `damage_dealt`, temporary haste grants eligibility without readying/extra attacks, and loop bounds fail closed.
- **Save-schema consequence:** New `CardDefinition`/`ActivatedAbility` fields require explicit migration defaulting `traits=()`, `activated_abilities=()`, and canonical pack-hash backward compatibility (omitting empty defaults just like v4/v5 in [SAVE_FORMAT.md](SAVE_FORMAT.md)).
- **Prerequisites:** Recommended after **S1** (shares creature damage-event seam cleanly).

### Slice S5 — Upgrades & Timed/Continuous Stat Modifiers (Exclusions #7 partial & #8 bounded)
- **Goal:** Support `kind='upgrade'` attachments onto controlled/valid creatures plus continuous/timed ATK & maxHP modifiers (`turn_end`, `next_start`, upgrade attachment lifetime), implementing exact boost-loss preservation (cap `health` to new `max_health` without subtracting wounds; expiry alone never defeats).
- **Source seam:** [cards.py](../src/crucible_core/cards.py), [combat.py](../src/crucible_core/combat.py), [durations.py](../src/crucible_core/durations.py), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py).
- **Test fixture:** New upgrade/stat-modifier tests checking wound preservation on expiry, duplicate same-source non-stacking rule (`RULES_DRAFT.md`), attachment discard on creature departure/owner cleanup, and paused save/resume mid-duration.
- **Save-schema consequence:** Register `ModifyStats` / upgrade attachment schema fields and `TimedEffect` stat payload with explicit migration defaulting empty modifier lists.
- **Prerequisites:** **S1**, **S4**.

### Slice S6 — Authored Health & Sacrifice Costs (Exclusion #5 bounded)
- **Goal:** Allow cards/abilities to require creature sacrifice (immediate as cost, counts as `Defeat`, non-refundable if negated) or life payment (explicit rule: requires strictly positive remaining life unless explicit self-lethal permitted, distinct from damage/prevention).
- **Source seam:** [cards.py](../src/crucible_core/cards.py), [leaders.py](../src/crucible_core/leaders.py), [commands.py](../src/crucible_core/commands.py), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py).
- **Test fixture:** New cost-payment tests verifying sacrifice triggers defeat observers immediately before responses and negation leaves sacrifice/life paid.
- **Save-schema consequence:** Register explicit additional-cost fields on `CardDefinition`/`LeaderAbility` with backward-compatible empty defaults and archived pre-S6 fixture.
- **Prerequisites:** **S1**, **S4**.

### Slice S7 — Modes, Multiple Targets (<=2), Variable `X`, & Bounded Discounts (Exclusion #4)
- **Goal:** Support Teal modal spells/abilities, up to 2 individually validated targets (`target_specs`), chosen non-negative `X` locked at confirmation (uncapped `X=0` unless minimum), and bounded ordinary resource discounts/increases (never discounting leader `+2` cumulative removal tax).
- **Source seam:** [cards.py](../src/crucible_core/cards.py), [commands.py](../src/crucible_core/commands.py), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py).
- **Test fixture:** Expand [test_commands_cards_views.py](../tests/test_commands_cards_views.py) verifying partial valid targets preserve independent steps (`RULES_DRAFT.md`), locked `X` passes into steps without refund, and leader `+2` tax remains undiscounable.
- **Save-schema consequence:** Extend command args and locked `PendingCard`/`EffectSpec` parameters; migrate prior saves with default single-target/no-mode fields.
- **Prerequisites:** **S1**, **S3**, **S6** (stabilizes step and cost models first).

### Slice S8 — Gold Tactical Assistance Flow
- **Goal:** Implement explicit assistance offers (e.g., defending/shielding/healing another living player), recipient accept/decline choice before effect locks/resolves, and bounded real-benefit Gold reward triggers (no empty-offer or mutual-loop farming).
- **Source seam:** [match.py](../src/crucible_core/match.py), [commands.py](../src/crucible_core/commands.py), [views.py](../src/crucible_core/views.py).
- **Test fixture:** New multiplayer (3p/4p) assistance test suite verifying duel safety (Gold still works solo), decline handling, and zero reward when no actual benefit occurs.
- **Save-schema consequence:** Register assistance pending-offer state in `MatchState` + `views.py` private prompt with `None` default migration.
- **Prerequisites:** **S1**, **S5** (or **S7** if modal).

### Slice S9a & S9b — Transformation (S9a) & Combination / Separation (S9b) (Exclusion #7)
- **Goal:** Implement **S9a Transformation** (`TransformCreature` voluntary Main-empty-chain & triggered named forms preserving readiness, compatible upgrades, and `ceil(new_max * current / old_max)` with explicit loop bounds) and **S9b Combination / Separation** (outside-40 `CombinedFormDefinition`, component requirements, inherited limits, destroy/bounce/exile/separate rules).
- **Source seam:** [cards.py](../src/crucible_core/cards.py), [combat.py](../src/crucible_core/combat.py), [lobby.py](../src/crucible_core/lobby.py) (sideboard/linked forms & Combined Forms outside 40-card deck), [match.py](../src/crucible_core/match.py), [views.py](../src/crucible_core/views.py).
- **Test fixture:** Dedicated transform/combine test modules + archived pre-S9 fixtures. *(Pre-coding spec requirement: pin deterministic upgrade-removal vs proportional-HP separation order and cross-owner combined-component elimination cleanup per [RULES_DRAFT.md](RULES_DRAFT.md).)*
- **Save-schema consequence:** Register linked-form / Combined Form definitions and component tracking with empty-tuple defaults on prior schemas.
- **Prerequisites:** **S4** (traits), **S5** (upgrades/stat modifiers).

### Slice S10 — Repeated Recharge Edge Semantics, 10-Color Pack Contract, & `full_match_enabled` Gate (Exclusion #11 partial)
- **Goal:** Formalize repeated off-turn Recharge stacking and mandatory draw during Recharge (after Gate H3 sign-off), enforce immutable mechanical-identity singleton validation across all **10 colors + Generic** in [lobby.py](../src/crucible_core/lobby.py), and verify whether all first-release checks pass before enabling `full_match_enabled`.
- **Source seam:** [turns.py](../src/crucible_core/turns.py), [lobby.py](../src/crucible_core/lobby.py), [match.py](../src/crucible_core/match.py), [coverage.py](../src/crucible_core/coverage.py).
- **Test fixture:** Expand [test_turns.py](../tests/test_turns.py) & [test_lobby_harness.py](../tests/test_lobby_harness.py), plus full regression suite and save-migration chain from `v1` through final pre-release schema.
- **Save-schema consequence:** Finalize `COMPATIBILITY_VERSION` / schema audit across `v1`–`vN` saved envelopes; **note:** only **after** Tracks 3–4 (household server auth/autosave/reconnect) and S1–S10 complete can `coverage.py` evaluate setting `full_match_enabled = True`.
- **Prerequisites:** **S1–S9b** + Gate H3 sign-off.

---

## 4. Explicitly Deferred (Post-v1) Mechanics

Do **not** implement or enable these while closing starter coverage unless explicitly re-scoped by the owner:
- `custom-leader-cost-formulas` (`coverage.py` exclusion #6; default `+2` covers starter leaders).
- `nested-timed-grants-in-registered-expiration-payloads` (`coverage.py` exclusion #9).
- General replacement-effect hooks (`coverage.py` exclusion #5 remainder) and custom duration-expiry replacement hooks (`coverage.py` exclusion #8 remainder).
- Explicit Recharge penalty-bypass cards (`coverage.py` exclusion #11 remainder).
- Two-color / 60-card decks, timers/countdowns, effect-copy cards, `Pierce`, player overheal, detailed bargain enforcement, maturity levels, remote/visitor play, and TV deck editing ([REQUIREMENTS.md](REQUIREMENTS.md), [RULES_DRAFT.md](RULES_DRAFT.md)).
- Cross-player card control-steal (`ChangeControl`) and creature-copy tokens (`CreateCopyToken`), unless later identified as required by a specific starter deck.

---

## 5. Open Numeric Balance Candidates & Owner Decisions (Separate from Engine Coverage)

| Candidate / Question | Current Fixture / Baseline | Open Decision Before Final Balance / Release |
| --- | --- | --- |
| **Paid deck-refill life cost** | `RefillPolicy(20, 1)` test fixture ([DECK_REFILL_DESIGN.md](DECK_REFILL_DESIGN.md)) | Compare `15` / `20` / `25` with Recharge turn-loss via Track 5b multi-config `run_lab.py study` / `compare-studies`; confirm evaluation criteria (Gate H3). |
| **Repeated off-turn Recharge & draw-during-Recharge** | Raises `UnsupportedTurnRule` in [turns.py](../src/crucible_core/turns.py) | Confirm rule choice (stack vs cap at 1 Recharge; allow vs fail draw-during-Recharge) before **Slice S10** (Gate H3). |
| **Working keyword names & vulnerabilities** | `'challenge'`, `'breakthrough'`; no vulnerabilities | Confirm final family-friendly names and whether explicit optional card vulnerabilities ship in v1 (Gate H3). |
| **Ability-free stat profiles & starter ratio** | 9 low-cost profiles (`(1,2,1)`..`(3,2,5)`), `24` creatures / `10` actions+reactions / `6` permanents in [practice.py](../src/crucible_content/practice.py) | Unadopted provisional numbers ([REQUIREMENTS.md](REQUIREMENTS.md)); price abilities across tiers `1–10+` and all 10 colors in Track 5b. |
| **Match numeric baselines** | `30` HP, `5` opening, `7` hand cap, `2..10` natural resources, `+2` leader tax | Playtest candidates subject to empirical Track 5b studies and Track 10 family sessions. |
| **Discard-then-draw opt-in package** | [DISCARD_DRAW_PACKAGE.md](DISCARD_DRAW_PACKAGE.md) / `design/packages/discard_draw.json` | Diagnostic opt-in content only; baseline vs candidate bot policies remain experimental and must not silently replace live opponent behavior. |
