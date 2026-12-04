# Private save format and rollback policy
Schema v8 / gameplay compatibility 1, implemented 2026-12-04.
Local harness only; catalog and combat-lab formats are unchanged.

## V8 recovery from exile
`RecoverExiledCard(target)` returns a registered ordinary card from the public exile
zone to its owner's hand. The target must belong to the acting player, be in exile
when the card or effect is committed, and still be there when this instruction
resolves. If it moved earlier in the same chain, this instruction skips it and
continues independent instructions. An eliminated owner cannot recover cards.
Recovery emits the public `card_recovered` event. Negating the effect leaves the
card in exile. V1-v7 conversions add no new record; a `RecoverExiledCard` record in
those schemas is rejected. Conversion preserves old payloads and publishes a
separate v8 save. Compatibility remains 1 because existing instruction semantics
and stored fields are unchanged.

## V7 both-location leader ability plan (recorded before model changes)
Add `LeaderAbility.both_locations=False` so leaders can declare reserve or battlefield
abilities usable in both zones (excluding `exhaust_source=True` combinations). V1-v6
conversions add `both_locations=False` to each `LeaderAbility` while preserving v6
`Resolution` discard cursors, v5 optional decisions, frozen pack hashes, and original
files. Plain Load requires v8; premature `both_locations` fields in v1-v6 saves are
rejected. Compatibility remains 1: existing single-location leader semantics are unchanged.

## V6 discard-continuation plan (recorded before model changes)
Add Resolution.discard_request=None and discard_done=False, and an allowlisted
DiscardThenDraw(target,count) instruction. At a private choice the cursor stays on
that instruction; after actual discard, discard_done survives partial refill until
the draw advances the cursor. Do not rewrite the registered instruction list.
V1-v5 conversions add only these defaults alongside the existing earlier defaults.
V5 optional decisions must be preserved, never reset to mandatory defaults.
Archive native-v5 partial optional and partial-refill fixtures with exact hashes and
next-command results before editing. Reject premature new fields/records in old
schemas. When v6 shipped, Plain Load required v6; conversion published a separate
file and preserved original bytes/frozen packs. Current Plain Load requires v8.
Compatibility remains 1: no old instruction semantics change. Retain original
builds/saves for rollback; new discard pauses cannot be
downgraded by deleting fields. No household/catalog/database migration is involved.

## Storage and validation
A save contains frozen lobby/match/content, computer roles, hidden zones, seeds,
shuffle counters, priority, partial draws/refill, combat locks/orders, leaders,
clocks, registered/captured triggers and committed optional decisions. Human viewer
and tentative UI selections are omitted. Files are private plaintext snapshots,
not encrypted or authenticated replays. Saves/backups are ignored by Git. No autosave
or automatic conversion occurs.

Envelope: format/schema/compatibility versions, Python runtime, source fingerprint,
frozen content hash, payload and canonical SHA256 checksum. Checksums detect
corruption, not intentional editing. Source/rules hashes are provenance; Python
implementation and major.minor must match for deterministic stdlib shuffles.
Compatibility 1 preserves existing instruction/state/shuffle interpretation.
Frozen packs never silently receive the latest cards or optional wording.

Explicit allowlisted JSON dataclass/tuple/byte records only: no pickle, callbacks or
file-selected imports. Reject duplicate keys, wrong types, nonfinite values,
oversized/deep files, unknown records/versions, invalid ownership/conservation,
inconsistent bindings and impossible decision states before installing a candidate.

## Legacy conversion to v8 and historical defaults
The migration/rollback plan and v4 mandatory-source fixtures were recorded before
model changes. V5 adds optional=False to TriggeredAbility and TriggerSpec; captured
TriggerCandidate gains optional=False and decision=None. No MatchState fields change.

Explicit conversion from the Game repository directory:
```powershell
$env:PYTHONPATH='src'
python -m crucible_play.migrate "old.crucible.json" "converted.crucible.json"
```
Plain Load requires v8. The converter accepts known published v1 builds (9b0f7f5,
CPython 3.14, recorded workspace/LF/CRLF hashes), and compatible v2-v7 envelopes.
Unknown v1 builds retain their original runtime. Verify the original checksum,
provenance, content identity and legacy record/field permissions.

Apply only the relevant defaults:
- V1/v2 MatchState gains empty exile; later schemas retain their existing zone.
- V1-v3 CardDefinition gains empty triggered_abilities; preserve v4/v5 authored lists.
- V1-v4 TriggeredAbility/TriggerSpec records gain optional=False; preserve v5 values.
- V1-v4 TriggerCandidate records gain optional=False and decision=None; preserve v5 decisions.
- V1-v5 Resolution gains discard_request=None and discard_done=False.
- V1-v7 reject `RecoverExiledCard`; V7-to-v8 adds no fields and preserves its
  exile zone, content fingerprint and pending command state.
- Preserve every other field, including names, effects, seeds, event/request IDs,
  revisions, locks, cursors, captured candidates and ordering confirmations.

Canonical pack hashing omits empty trigger lists and optional=False defaults,
retaining v1-v4 content hashes; nonempty/optional abilities participate in hashing.
Reject premature optional/decision fields or records that could not exist in the
claimed input schema. Validate all converted models, frozen definitions and state
before publishing a separate file. Never overwrite input or an occupied/concurrently
created destination. Retain original bytes/builds; never edit fingerprints or strip
new fields to force downgrade. New v5 choices do not retrofit old mandatory cards.

## Optional-decision invariants
After atomic completion, the active-player/turn-order controller chooses each pending
optional candidate privately. Partial Use/Skip decisions persist and are irreversible.
No ordering or response interleaves. After decisions finish, only accepted/mandatory
effects appear in the owner's ordering list. Every original multi-trigger controller
group must confirm that list, even empty/singleton lists, so the ordering step does
not disclose Use/Skip outcomes. Retain skipped metadata privately until all groups
confirm, then queue accepted effects and clear the candidates.
Public views expose the waiting seat, not private decisions or future choices.
Only the currently eligible controller gets Use/Skip payloads. Ending/cleanup
continues through the existing safe boundaries; skipping adds no new response window.
Registry collisions reject before payment/restoring pending cards; live printed
abilities must match their registered sources. Retain effects after departure so
captured effects remain valid, and reuse definitions on re-entry.

## Writes, restore and evidence
Historical fixed-controller reward extension: reuse existing HealPlayer and GrantCapacity
records without adding fields or changing schema v5 / compatibility 1. Preserve the
archived native-v5 partial-decision fixture and its exact next-command result.
Hash newly authored healing/capacity steps with an instruction discriminator;
retain the existing encoding for resource-only authored rewards and all old packs.
That v5 extension required no conversion; the current v6 conversion is described above.
Old builds may reject new reward content. Roll back code
with its original saves/build, never rewrite a new-content save to force downgrade.

Validate/encode, write a same-folder temp, flush/fsync, then atomically replace.
Regular replacement retains exact previous valid bytes under a unique backup name.
Reject corrupt/non-save destinations and symlink targets. Conversion publishes
without replacement (Windows rename; POSIX exclusive hard link). On failure clean
only the operation's own temp. No startup migration runs.
Load validates a separate candidate before replacement; restore paused, hands hidden,
computers stopped. Resume enables commands; private seat acknowledgement remains.
File pickers suspend computers. Partial decisions never restore the old UI viewer.

Existing v1-v7 fixtures retain their content hashes and exact next-command results
with only defaults added. V4 fixtures include live mandatory authored sources,
partial refill/candidates and discard ordering. New tests cover partial private
choices, Use/Skip, stale/wrong-actor requests, End behavior, negation/elimination,
premature legacy fields, UI buttons and paused save/resume.
