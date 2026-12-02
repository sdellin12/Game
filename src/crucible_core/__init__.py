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

__all__ = [
    "Attack", "AttackDeclaration", "BattlefieldCreature", "CardDef",
    "CardInstance", "CombatError", "CombatResult", "CombatState", "Concede",
    "Creature", "DamageEvent", "DeclareAttacks", "DeclareBlocks", "DeckSpec",
    "DiscardCards", "MATCH_COVERAGE_MANIFEST", "MatchCommand", "MatchConfig",
    "MatchError", "MatchEvent", "MatchOutcome", "MatchState", "OrderBlockers",
    "PassPhase", "PendingCombat", "Player", "PlayerMatchState", "Shield",
    "SubmitRedraw", "SummonCard", "TransitionResult", "card_def_from_dict",
    "create_match", "resolve_combat", "submit", "validate_card_def",
]
