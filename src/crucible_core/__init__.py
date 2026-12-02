"""Pure deterministic rules, without UI, I/O, global randomness or match bots."""

from .combat import (
    Attack, CombatError, CombatResult, CombatState, Creature, DamageEvent,
    Player, Shield, resolve_combat,
)
from .match import (
    AttackDeclaration, BattlefieldCreature, CardDef, CardInstance, Concede,
    DeclareAttacks, DeclareBlocks, DeckSpec, DiscardCards,
    MATCH_COVERAGE_MANIFEST, MatchCommand, MatchConfig, MatchError,
    MatchEvent, MatchOutcome, MatchState, OrderBlockers, PassPhase,
    PendingCombat, PlayerMatchState, SubmitRedraw, SummonCard,
    TransitionResult, card_def_from_dict, create_match, submit,
    validate_card_def,
)

from .match_replay import (
    REPLAY_SCHEMA_VERSION, build_match_replay, deserialize_command,
    rules_and_content_hash, serialize_command, state_hash, verify_match_replay,
)
from .observations import (
    AttackerOption, BlockerOption, LegalDecisionSpec, PlayerObservation,
    PublicObservation, PublicPlayerView, legal_decisions, observe,
    observe_public,
)

__all__ = [
    "Attack", "AttackDeclaration", "AttackerOption", "BattlefieldCreature",
    "BlockerOption", "CardDef", "CardInstance", "CombatError", "CombatResult",
    "CombatState", "Concede", "Creature", "DamageEvent", "DeclareAttacks",
    "DeclareBlocks", "DeckSpec", "DiscardCards", "LegalDecisionSpec",
    "MATCH_COVERAGE_MANIFEST", "MatchCommand", "MatchConfig", "MatchError",
    "MatchEvent", "MatchOutcome", "MatchState", "OrderBlockers", "PassPhase",
    "PendingCombat", "Player", "PlayerMatchState", "PlayerObservation",
    "PublicObservation", "PublicPlayerView", "REPLAY_SCHEMA_VERSION", "Shield",
    "SubmitRedraw", "SummonCard", "TransitionResult", "build_match_replay",
    "card_def_from_dict", "create_match", "deserialize_command",
    "legal_decisions", "observe", "observe_public", "resolve_combat",
    "rules_and_content_hash", "serialize_command", "state_hash", "submit",
    "validate_card_def", "verify_match_replay",
]
