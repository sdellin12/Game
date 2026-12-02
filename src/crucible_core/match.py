"""Pure deterministic 2-player partial-match engine, without UI, I/O, or global RNG.

Implements Stage B3.1: 2-player ability-free duel with opening partial redraw,
Start/Draw/Main1/Combat/Main2/End phases, natural Resources (2 -> 10), Creature
summoning, combat resolution delegated to crucible_core.combat.resolve_combat,
End-phase discard to 7, and permanent Elimination with Departure cleanup.
"""

from dataclasses import dataclass, replace

from .combat import (
    Attack, CombatError, CombatResult, CombatState, Creature, Player,
    natural, resolve_combat,
)

SUPPORTED_KEYWORDS = ("breakthrough", "challenge")
SUPPORTED_CARD_FIELDS = frozenset({"card_id", "cost", "attack", "max_health", "keywords"})

MATCH_COVERAGE_MANIFEST = {
    "coverage_level": "partial-match",
    "rules_version": "b3.1-duel-v1",
    "implemented": (
        "two_player_duel",
        "forty_card_decks",
        "opening_five_partial_redraw",
        "random_starting_seat",
        "first_player_duel_draw_skip",
        "natural_resources_2_to_10_refill",
        "creature_summoning_with_attack_wait",
        "combat_delegated_to_combat_core",
        "breakthrough_and_challenge_keywords",
        "exhausted_blocker_penalty",
        "persistent_wounds",
        "attacker_selected_blocker_order",
        "end_phase_discard_to_7",
        "permanent_elimination_departure_cleanup",
        "simultaneous_lethal_draw",
        "failed_draw_elimination",
        "concede_elimination",
    ),
    "excluded": (
        "leaders_reserve_recovery",
        "reactions_and_chain",
        "stored_resource_tokens",
        "permanent_resource_bonuses_above_10",
        "upgrades_and_card_granted_shields",
        "transformation_and_combination",
        "multiplayer_three_plus_seats",
        "triggered_and_activated_abilities",
    ),
}


class MatchError(ValueError):
    """Rejected match config, state, or command; immutable input stays unchanged."""


def _next_u64(rng_state: int) -> tuple[int, int]:
    """Pure SplitMix64 step returning (next_rng_state, random_u64)."""
    z = (rng_state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    next_state = z
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    z = (z ^ (z >> 31)) & 0xFFFFFFFFFFFFFFFF
    return next_state, z


def _shuffle(items: tuple, rng_state: int) -> tuple[tuple, int]:
    """Deterministic Fisher-Yates shuffle using pure SplitMix64 state."""
    arr = list(items)
    state = rng_state
    for i in range(len(arr) - 1, 0, -1):
        state, val = _next_u64(state)
        j = val % (i + 1)
        arr[i], arr[j] = arr[j], arr[i]
    return tuple(arr), state


def _validate_natural(value: int, label: str, minimum: int = 0) -> None:
    try:
        natural(value, label, minimum)
    except CombatError as exc:
        raise MatchError(str(exc)) from exc


@dataclass(frozen=True)
class CardDef:
    card_id: str
    cost: int
    attack: int
    max_health: int
    keywords: tuple[str, ...] = ()


def validate_card_def(card: CardDef) -> None:
    if not isinstance(card, CardDef):
        raise MatchError("card definition must be a CardDef")
    if not isinstance(card.card_id, str) or not card.card_id:
        raise MatchError("card_id must be a nonempty string")
    _validate_natural(card.cost, "card cost", 0)
    _validate_natural(card.attack, "card attack", 0)
    _validate_natural(card.max_health, "card max_health", 1)
    if type(card.keywords) is not tuple:
        raise MatchError("card keywords must be a tuple")
    if len(set(card.keywords)) != len(card.keywords):
        raise MatchError("duplicate card keyword")
    for kw in card.keywords:
        if kw not in SUPPORTED_KEYWORDS:
            raise MatchError(f"unsupported keyword: {kw!r}")


def card_def_from_dict(data: dict) -> CardDef:
    """Fail-closed parser for raw dict card definitions."""
    if not isinstance(data, dict):
        raise MatchError("card data must be a dict")
    unknown = set(data.keys()) - SUPPORTED_CARD_FIELDS
    if unknown:
        raise MatchError(f"unsupported card fields: {sorted(unknown)}")
    for req in ("card_id", "cost", "attack", "max_health"):
        if req not in data:
            raise MatchError(f"missing required card field: {req}")
    raw_kw = data.get("keywords", ())
    if isinstance(raw_kw, list):
        raw_kw = tuple(raw_kw)
    elif not isinstance(raw_kw, tuple):
        raise MatchError("keywords must be a list or tuple")
    card = CardDef(
        card_id=data["card_id"],
        cost=data["cost"],
        attack=data["attack"],
        max_health=data["max_health"],
        keywords=raw_kw,
    )
    validate_card_def(card)
    return card


@dataclass(frozen=True)
class DeckSpec:
    deck_id: str
    cards: tuple[CardDef, ...]
    allow_repeats: bool = False


@dataclass(frozen=True)
class MatchConfig:
    player_ids: tuple[str, str] = ("P0", "P1")
    starting_health: int = 30
    deck_size: int = 40
    opening_hand_size: int = 5
    max_hand_size: int = 7
    starting_resources: int = 2
    max_natural_resources: int = 10


@dataclass(frozen=True)
class CardInstance:
    instance_id: str
    card_id: str
    owner_seat: int


@dataclass(frozen=True)
class BattlefieldCreature:
    creature: Creature
    card_id: str
    owner_seat: int


@dataclass(frozen=True)
class PlayerMatchState:
    seat: int
    player_id: str
    health: int
    resources_capacity: int
    resources_available: int
    deck: tuple[CardInstance, ...]
    hand: tuple[CardInstance, ...]
    discard: tuple[CardInstance, ...]
    eliminated: bool = False
    redraw_done: bool = False
    turns_taken: int = 0


@dataclass(frozen=True)
class AttackDeclaration:
    attacker_id: str
    challenge_target: str | None = None


@dataclass(frozen=True)
class PendingCombat:
    declarations: tuple[AttackDeclaration, ...]
    blocks: tuple[tuple[str, str], ...] = ()
    challenge_orders: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class MatchOutcome:
    status: str  # "win" or "draw"
    winner_seat: int | None
    reason: str  # "elimination", "failed-draw", "concede", "simultaneous-elimination"


@dataclass(frozen=True)
class MatchEvent:
    kind: str
    seat: int | None = None
    detail: tuple[tuple[str, object], ...] = ()


@dataclass(frozen=True)
class MatchState:
    config: MatchConfig
    card_catalog: tuple[tuple[str, CardDef], ...]
    players: tuple[PlayerMatchState, PlayerMatchState]
    battlefield: tuple[BattlefieldCreature, ...]
    phase: str  # REDRAW, MAIN1, COMBAT_ATTACK, COMBAT_BLOCK, COMBAT_ORDER_BLOCKERS, MAIN2, END_DISCARD, TERMINAL
    starting_seat: int
    active_seat: int
    acting_seat: int | None
    turn_number: int
    rng_state: int
    next_creature_seq: int
    pending_combat: PendingCombat | None = None
    outcome: MatchOutcome | None = None
    deck_assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class TransitionResult:
    state: MatchState
    events: tuple[MatchEvent, ...]
    combat_result: CombatResult | None = None


# Commands

@dataclass(frozen=True)
class SubmitRedraw:
    seat: int
    hand_indices: tuple[int, ...] = ()


@dataclass(frozen=True)
class SummonCard:
    seat: int
    hand_index: int


@dataclass(frozen=True)
class PassPhase:
    seat: int


@dataclass(frozen=True)
class DeclareAttacks:
    seat: int
    declarations: tuple[AttackDeclaration, ...] = ()


@dataclass(frozen=True)
class DeclareBlocks:
    seat: int
    blocks: tuple[tuple[str, str], ...] = ()  # (blocker_id, attacker_id)
    challenge_orders: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class OrderBlockers:
    seat: int
    orders: tuple[tuple[str, tuple[str, ...]], ...]  # (attacker_id, ordered_blocker_ids)


@dataclass(frozen=True)
class DiscardCards:
    seat: int
    hand_indices: tuple[int, ...]


@dataclass(frozen=True)
class Concede:
    seat: int


MatchCommand = (
    SubmitRedraw
    | SummonCard
    | PassPhase
    | DeclareAttacks
    | DeclareBlocks
    | OrderBlockers
    | DiscardCards
    | Concede
)


def _validate_config(config: MatchConfig) -> None:
    if not isinstance(config, MatchConfig):
        raise MatchError("config must be a MatchConfig")
    if type(config.player_ids) is not tuple or len(config.player_ids) != 2:
        raise MatchError("partial-match requires exactly 2 player_ids")
    if any(not isinstance(pid, str) or not pid for pid in config.player_ids):
        raise MatchError("player_ids must be nonempty strings")
    if len(set(config.player_ids)) != 2:
        raise MatchError("player_ids must be distinct")
    _validate_natural(config.starting_health, "starting_health", 1)
    _validate_natural(config.deck_size, "deck_size", 5)
    _validate_natural(config.opening_hand_size, "opening_hand_size", 1)
    if config.opening_hand_size > config.deck_size:
        raise MatchError("opening_hand_size cannot exceed deck_size")
    _validate_natural(config.max_hand_size, "max_hand_size", 1)
    _validate_natural(config.starting_resources, "starting_resources", 0)
    _validate_natural(config.max_natural_resources, "max_natural_resources", config.starting_resources)


def _validate_deck(deck: DeckSpec, deck_size: int) -> None:
    if not isinstance(deck, DeckSpec):
        raise MatchError("deck must be a DeckSpec")
    if not isinstance(deck.deck_id, str) or not deck.deck_id:
        raise MatchError("deck_id must be a nonempty string")
    if type(deck.cards) is not tuple or len(deck.cards) != deck_size:
        raise MatchError(f"deck {deck.deck_id!r} must contain exactly {deck_size} cards")
    if type(deck.allow_repeats) is not bool:
        raise MatchError("allow_repeats must be a bool")
    seen_ids: set[str] = set()
    for card in deck.cards:
        validate_card_def(card)
        if not deck.allow_repeats and card.card_id in seen_ids:
            raise MatchError(f"duplicate card_id {card.card_id!r} in singleton deck {deck.deck_id!r}")
        seen_ids.add(card.card_id)


def create_match(
    decks: tuple[DeckSpec, DeckSpec],
    seed: int,
    config: MatchConfig = MatchConfig(),
) -> MatchState:
    """Create an immutable initial 2-player duel state ready for opening partial redraw."""
    _validate_config(config)
    if type(seed) is not int or seed < 0:
        raise MatchError("seed must be a non-negative integer")
    if type(decks) is not tuple or len(decks) != 2:
        raise MatchError("create_match requires exactly 2 DeckSpecs")
    for deck in decks:
        _validate_deck(deck, config.deck_size)

    catalog_map: dict[str, CardDef] = {}
    for deck in decks:
        for card in deck.cards:
            existing = catalog_map.get(card.card_id)
            if existing is not None and existing != card:
                raise MatchError(f"conflicting definitions for card_id {card.card_id!r}")
            catalog_map[card.card_id] = card

    rng_state = seed & 0xFFFFFFFFFFFFFFFF
    rng_state, seat_roll = _next_u64(rng_state)
    starting_seat = seat_roll % 2

    players_list: list[PlayerMatchState] = []
    for seat, deck in enumerate(decks):
        raw_instances = tuple(
            CardInstance(f"p{seat}-c{idx:02d}", card.card_id, seat)
            for idx, card in enumerate(deck.cards)
        )
        shuffled, rng_state = _shuffle(raw_instances, rng_state)
        hand = shuffled[: config.opening_hand_size]
        remaining_deck = shuffled[config.opening_hand_size :]
        players_list.append(
            PlayerMatchState(
                seat=seat,
                player_id=config.player_ids[seat],
                health=config.starting_health,
                resources_capacity=0,
                resources_available=0,
                deck=remaining_deck,
                hand=hand,
                discard=(),
            )
        )

    assumptions = ("test-deck-repeats",) if any(d.allow_repeats for d in decks) else ()
    return MatchState(
        config=config,
        card_catalog=tuple(sorted(catalog_map.items())),
        players=(players_list[0], players_list[1]),
        battlefield=(),
        phase="REDRAW",
        starting_seat=starting_seat,
        active_seat=starting_seat,
        acting_seat=0,
        turn_number=0,
        rng_state=rng_state,
        next_creature_seq=1,
        pending_combat=None,
        outcome=None,
        deck_assumptions=assumptions,
    )


def _catalog_dict(state: MatchState) -> dict[str, CardDef]:
    return dict(state.card_catalog)


def _other_seat(seat: int) -> int:
    return 1 - seat


def _replace_player(
    players: tuple[PlayerMatchState, PlayerMatchState],
    seat: int,
    updated: PlayerMatchState,
) -> tuple[PlayerMatchState, PlayerMatchState]:
    if seat == 0:
        return (updated, players[1])
    return (players[0], updated)


def _eligible_attackers(state: MatchState, seat: int) -> tuple[BattlefieldCreature, ...]:
    pid = state.players[seat].player_id
    return tuple(
        bc for bc in state.battlefield
        if bc.creature.controller == pid
        and not bc.creature.exhausted
        and bc.creature.attack_eligible
        and not bc.creature.attack_used
    )


def _eliminate_players(
    state: MatchState,
    eliminated_seats: set[int],
    reason: str,
    events: list[MatchEvent],
) -> MatchState:
    """Apply permanent Elimination and Departure cleanup (ADR-0003)."""
    players = list(state.players)
    for seat in sorted(eliminated_seats):
        if not players[seat].eliminated:
            players[seat] = replace(players[seat], eliminated=True)
            events.append(MatchEvent("player_eliminated", seat, (("reason", reason),)))

    eliminated_pids = {players[s].player_id for s in range(2) if players[s].eliminated}
    kept_bf: list[BattlefieldCreature] = []
    for bc in state.battlefield:
        if bc.owner_seat in eliminated_seats or bc.creature.controller in eliminated_pids:
            owner = players[bc.owner_seat]
            returned = CardInstance(bc.creature.instance_id, bc.card_id, bc.owner_seat)
            players[bc.owner_seat] = replace(owner, discard=owner.discard + (returned,))
            events.append(MatchEvent(
                "departure_cleanup",
                bc.owner_seat,
                (("instance_id", bc.creature.instance_id),),
            ))
        else:
            kept_bf.append(bc)

    survivors = [p.seat for p in players if not p.eliminated]
    if not survivors:
        outcome = MatchOutcome("draw", None, "simultaneous-elimination")
    elif len(survivors) == 1:
        outcome = MatchOutcome("win", survivors[0], reason)
    else:
        outcome = None

    return replace(
        state,
        players=(players[0], players[1]),
        battlefield=tuple(kept_bf),
        phase="TERMINAL" if outcome is not None else state.phase,
        acting_seat=None if outcome is not None else state.acting_seat,
        pending_combat=None if outcome is not None else state.pending_combat,
        outcome=outcome,
    )


def _begin_turn(state: MatchState, seat: int, events: list[MatchEvent]) -> MatchState:
    """Execute Start -> Draw -> MAIN1 (or TERMINAL on failed draw)."""
    turn_number = state.turn_number + 1
    p = state.players[seat]
    turns_taken = p.turns_taken + 1
    if turns_taken == 1:
        capacity = state.config.starting_resources
    else:
        capacity = min(state.config.max_natural_resources, p.resources_capacity + 1)

    pid = p.player_id
    battlefield = tuple(
        replace(
            bc,
            creature=replace(
                bc.creature,
                exhausted=False,
                attack_eligible=True,
                attack_used=False,
            ),
        )
        if bc.creature.controller == pid else bc
        for bc in state.battlefield
    )

    p = replace(
        p,
        resources_capacity=capacity,
        resources_available=capacity,
        turns_taken=turns_taken,
    )
    events.append(MatchEvent(
        "turn_started",
        seat,
        (("turn_number", turn_number), ("resources", capacity)),
    ))

    # Draw phase: first starter skips first draw in 2-player duel.
    if turn_number == 1:
        events.append(MatchEvent("draw_skipped", seat, (("reason", "first-player-duel"),)))
    else:
        if not p.deck:
            updated = replace(
                state,
                players=_replace_player(state.players, seat, p),
                battlefield=battlefield,
                active_seat=seat,
                turn_number=turn_number,
            )
            return _eliminate_players(updated, {seat}, "failed-draw", events)
        drawn = p.deck[0]
        p = replace(p, deck=p.deck[1:], hand=p.hand + (drawn,))
        events.append(MatchEvent("card_drawn", seat, (("instance_id", drawn.instance_id),)))

    return replace(
        state,
        players=_replace_player(state.players, seat, p),
        battlefield=battlefield,
        phase="MAIN1",
        active_seat=seat,
        acting_seat=seat,
        turn_number=turn_number,
        pending_combat=None,
    )


def _enter_end_phase(state: MatchState, events: list[MatchEvent]) -> MatchState:
    seat = state.active_seat
    p = state.players[seat]
    if len(p.hand) > state.config.max_hand_size:
        return replace(state, phase="END_DISCARD", acting_seat=seat, pending_combat=None)
    events.append(MatchEvent("turn_ended", seat, (("turn_number", state.turn_number),)))
    return _begin_turn(state, _other_seat(seat), events)


def _resolve_pending_combat(
    state: MatchState,
    ordered_attacks: tuple[Attack, ...],
    challenge_orders: tuple[tuple[str, tuple[str, ...]], ...],
    events: list[MatchEvent],
) -> tuple[MatchState, CombatResult]:
    combat_state = CombatState(
        players=tuple(Player(p.player_id, p.health) for p in state.players),
        creatures=tuple(bc.creature for bc in state.battlefield),
    )
    try:
        result = resolve_combat(combat_state, ordered_attacks, challenge_orders)
    except CombatError as exc:
        raise MatchError(str(exc)) from exc

    bf_meta = {bc.creature.instance_id: (bc.card_id, bc.owner_seat) for bc in state.battlefield}
    players = list(state.players)
    for seat in range(2):
        players[seat] = replace(players[seat], health=result.state.players[seat].health)

    for defeated_id in result.defeated_creatures:
        card_id, owner_seat = bf_meta[defeated_id]
        owner = players[owner_seat]
        players[owner_seat] = replace(
            owner,
            discard=owner.discard + (CardInstance(defeated_id, card_id, owner_seat),),
        )
        events.append(MatchEvent(
            "creature_defeated",
            owner_seat,
            (("instance_id", defeated_id), ("card_id", card_id)),
        ))

    survivors = tuple(
        BattlefieldCreature(c, bf_meta[c.instance_id][0], bf_meta[c.instance_id][1])
        for c in result.state.creatures
    )
    events.append(MatchEvent(
        "combat_resolved",
        state.active_seat,
        (
            ("defeated_count", len(result.defeated_creatures)),
            ("lethal_players", result.lethal_players),
        ),
    ))

    updated = replace(
        state,
        players=(players[0], players[1]),
        battlefield=survivors,
        pending_combat=None,
    )

    lethal_seats = {s for s in range(2) if updated.players[s].health <= 0}
    if lethal_seats:
        updated = _eliminate_players(updated, lethal_seats, "elimination", events)
        return updated, result

    updated = replace(updated, phase="MAIN2", acting_seat=updated.active_seat)
    return updated, result


def _needs_defender_step(state: MatchState, declarations: tuple[AttackDeclaration, ...]) -> bool:
    defender_seat = _other_seat(state.active_seat)
    defender_pid = state.players[defender_seat].player_id
    challenged_counts: dict[str, int] = {}
    has_ordinary = False
    for d in declarations:
        if d.challenge_target is not None:
            challenged_counts[d.challenge_target] = challenged_counts.get(d.challenge_target, 0) + 1
        else:
            has_ordinary = True
    if any(count >= 2 for count in challenged_counts.values()):
        return True
    if not has_ordinary:
        return False
    # Defender needs a step only if they control at least one non-challenged creature.
    for bc in state.battlefield:
        if bc.creature.controller == defender_pid and bc.creature.instance_id not in challenged_counts:
            return True
    return False


def _build_attacks_from_pending(
    state: MatchState,
    pending: PendingCombat,
    blocker_orders: dict[str, tuple[str, ...]] | None = None,
) -> tuple[Attack, ...]:
    defender_pid = state.players[_other_seat(state.active_seat)].player_id
    by_attacker: dict[str, list[str]] = {}
    for blocker_id, attacker_id in pending.blocks:
        by_attacker.setdefault(attacker_id, []).append(blocker_id)
    attacks: list[Attack] = []
    for decl in pending.declarations:
        if decl.challenge_target is not None:
            attacks.append(Attack(
                attacker_id=decl.attacker_id,
                target_player=defender_pid,
                challenge_target=decl.challenge_target,
            ))
        else:
            assigned = tuple(by_attacker.get(decl.attacker_id, ()))
            if blocker_orders is not None and decl.attacker_id in blocker_orders:
                assigned = blocker_orders[decl.attacker_id]
            attacks.append(Attack(
                attacker_id=decl.attacker_id,
                target_player=defender_pid,
                blockers=assigned,
            ))
    return tuple(attacks)


def submit(state: MatchState, command: MatchCommand) -> TransitionResult:
    """Validate and apply one atomic command, returning the next immutable state."""
    if not isinstance(state, MatchState):
        raise MatchError("state must be a MatchState")
    if state.phase == "TERMINAL" or state.outcome is not None:
        raise MatchError("match has already terminated")

    events: list[MatchEvent] = []

    if isinstance(command, Concede):
        if command.seat not in (0, 1):
            raise MatchError("invalid seat")
        if state.players[command.seat].eliminated:
            raise MatchError("player is already eliminated")
        next_state = _eliminate_players(state, {command.seat}, "concede", events)
        return TransitionResult(next_state, tuple(events))

    if not hasattr(command, "seat") or command.seat != state.acting_seat:
        raise MatchError(f"seat {getattr(command, 'seat', None)!r} cannot act; expected seat {state.acting_seat}")

    if state.phase == "REDRAW":
        if not isinstance(command, SubmitRedraw):
            raise MatchError("expected SubmitRedraw during REDRAW phase")
        if type(command.hand_indices) is not tuple:
            raise MatchError("hand_indices must be a tuple")
        seat = command.seat
        p = state.players[seat]
        if p.redraw_done:
            raise MatchError("player already completed redraw")
        indices = command.hand_indices
        if len(set(indices)) != len(indices):
            raise MatchError("duplicate redraw hand index")
        for idx in indices:
            if type(idx) is not int or idx < 0 or idx >= len(p.hand):
                raise MatchError(f"invalid redraw hand index: {idx!r}")
        idx_set = set(indices)
        kept = tuple(c for i, c in enumerate(p.hand) if i not in idx_set)
        rejected = tuple(p.hand[i] for i in sorted(indices))
        draw_count = len(rejected)
        if draw_count > len(p.deck):
            raise MatchError("insufficient cards in deck for redraw")
        replacements = p.deck[:draw_count]
        remaining_deck = p.deck[draw_count:]
        rng_state = state.rng_state
        if rejected:
            new_deck, rng_state = _shuffle(remaining_deck + rejected, rng_state)
        else:
            new_deck = remaining_deck
        updated_p = replace(p, hand=kept + replacements, deck=new_deck, redraw_done=True)
        events.append(MatchEvent("redraw_submitted", seat, (("count", draw_count),)))
        next_state = replace(
            state,
            players=_replace_player(state.players, seat, updated_p),
            rng_state=rng_state,
        )
        if seat == 0:
            next_state = replace(next_state, acting_seat=1)
        else:
            next_state = _begin_turn(next_state, next_state.starting_seat, events)
        return TransitionResult(next_state, tuple(events))

    if state.phase in ("MAIN1", "MAIN2"):
        if isinstance(command, SummonCard):
            seat = command.seat
            p = state.players[seat]
            if type(command.hand_index) is not int or command.hand_index < 0 or command.hand_index >= len(p.hand):
                raise MatchError(f"invalid hand_index: {command.hand_index!r}")
            card_inst = p.hand[command.hand_index]
            card_def = _catalog_dict(state)[card_inst.card_id]
            if card_def.cost > p.resources_available:
                raise MatchError("insufficient resources to summon card")
            new_hand = p.hand[: command.hand_index] + p.hand[command.hand_index + 1 :]
            updated_p = replace(
                p,
                hand=new_hand,
                resources_available=p.resources_available - card_def.cost,
            )
            creature_id = f"b{state.next_creature_seq}-{card_inst.instance_id}"
            new_bc = BattlefieldCreature(
                creature=Creature(
                    instance_id=creature_id,
                    controller=p.player_id,
                    attack=card_def.attack,
                    health=card_def.max_health,
                    max_health=card_def.max_health,
                    exhausted=False,
                    attack_eligible=False,
                    attack_used=False,
                    keywords=card_def.keywords,
                ),
                card_id=card_inst.card_id,
                owner_seat=card_inst.owner_seat,
            )
            events.append(MatchEvent(
                "creature_summoned",
                seat,
                (("instance_id", creature_id), ("card_id", card_inst.card_id), ("cost", card_def.cost)),
            ))
            next_state = replace(
                state,
                players=_replace_player(state.players, seat, updated_p),
                battlefield=state.battlefield + (new_bc,),
                next_creature_seq=state.next_creature_seq + 1,
            )
            return TransitionResult(next_state, tuple(events))

        if isinstance(command, PassPhase):
            if state.phase == "MAIN1":
                if _eligible_attackers(state, state.active_seat):
                    return TransitionResult(
                        replace(state, phase="COMBAT_ATTACK", acting_seat=state.active_seat),
                        tuple(events),
                    )
                next_state = _enter_end_phase(state, events)
                return TransitionResult(next_state, tuple(events))
            next_state = _enter_end_phase(state, events)
            return TransitionResult(next_state, tuple(events))

        raise MatchError(f"unsupported command {type(command).__name__} in {state.phase}")

    if state.phase == "COMBAT_ATTACK":
        if not isinstance(command, DeclareAttacks):
            raise MatchError("expected DeclareAttacks during COMBAT_ATTACK")
        if type(command.declarations) is not tuple:
            raise MatchError("declarations must be a tuple")
        if not command.declarations:
            events.append(MatchEvent("combat_skipped", state.active_seat))
            next_state = _enter_end_phase(state, events)
            return TransitionResult(next_state, tuple(events))

        active_pid = state.players[state.active_seat].player_id
        defender_pid = state.players[_other_seat(state.active_seat)].player_id
        by_id = {bc.creature.instance_id: bc.creature for bc in state.battlefield}
        seen_attackers: set[str] = set()
        for decl in command.declarations:
            if not isinstance(decl, AttackDeclaration):
                raise MatchError("each declaration must be an AttackDeclaration")
            if decl.attacker_id in seen_attackers or decl.attacker_id not in by_id:
                raise MatchError(f"missing or duplicate attacker: {decl.attacker_id!r}")
            c = by_id[decl.attacker_id]
            if c.controller != active_pid:
                raise MatchError("attacker does not belong to active player")
            if c.exhausted or not c.attack_eligible or c.attack_used:
                raise MatchError("attacker is not eligible to attack")
            if decl.challenge_target is not None:
                if "challenge" not in c.keywords:
                    raise MatchError("creature lacks challenge keyword")
                if decl.challenge_target not in by_id:
                    raise MatchError(f"challenge target not on battlefield: {decl.challenge_target!r}")
                if by_id[decl.challenge_target].controller != defender_pid:
                    raise MatchError("challenge target must belong to defending player")
            seen_attackers.add(decl.attacker_id)

        pending = PendingCombat(declarations=command.declarations)
        events.append(MatchEvent(
            "attacks_declared",
            state.active_seat,
            (("count", len(command.declarations)),),
        ))
        if _needs_defender_step(state, command.declarations):
            next_state = replace(
                state,
                phase="COMBAT_BLOCK",
                acting_seat=_other_seat(state.active_seat),
                pending_combat=pending,
            )
            return TransitionResult(next_state, tuple(events))

        attacks = _build_attacks_from_pending(state, pending)
        next_state, combat_res = _resolve_pending_combat(state, attacks, (), events)
        return TransitionResult(next_state, tuple(events), combat_res)

    if state.phase == "COMBAT_BLOCK":
        if not isinstance(command, DeclareBlocks):
            raise MatchError("expected DeclareBlocks during COMBAT_BLOCK")
        if state.pending_combat is None:
            raise MatchError("missing pending combat state")
        if type(command.blocks) is not tuple or type(command.challenge_orders) is not tuple:
            raise MatchError("blocks and challenge_orders must be tuples")

        defender_pid = state.players[_other_seat(state.active_seat)].player_id
        by_id = {bc.creature.instance_id: bc.creature for bc in state.battlefield}
        ordinary_attackers = {
            d.attacker_id for d in state.pending_combat.declarations if d.challenge_target is None
        }
        challenge_groups: dict[str, list[str]] = {}
        for d in state.pending_combat.declarations:
            if d.challenge_target is not None:
                challenge_groups.setdefault(d.challenge_target, []).append(d.attacker_id)

        seen_blockers: set[str] = set()
        blockers_per_attacker: dict[str, list[str]] = {}
        for pair in command.blocks:
            if type(pair) is not tuple or len(pair) != 2:
                raise MatchError("each block must be a (blocker_id, attacker_id) tuple")
            blocker_id, attacker_id = pair
            if blocker_id not in by_id or blocker_id in seen_blockers:
                raise MatchError(f"missing or duplicate blocker: {blocker_id!r}")
            if by_id[blocker_id].controller != defender_pid:
                raise MatchError("blocker must belong to defending player")
            if blocker_id in challenge_groups:
                raise MatchError("challenged creature cannot also block")
            if attacker_id not in ordinary_attackers:
                raise MatchError(f"cannot block non-ordinary or missing attacker: {attacker_id!r}")
            seen_blockers.add(blocker_id)
            blockers_per_attacker.setdefault(attacker_id, []).append(blocker_id)

        seen_targets: set[str] = set()
        for item in command.challenge_orders:
            if type(item) is not tuple or len(item) != 2:
                raise MatchError("each challenge_order must be (target_id, ordered_challengers)")
            target_id, order = item
            if target_id in seen_targets or target_id not in challenge_groups or type(order) is not tuple:
                raise MatchError(f"invalid challenge order target: {target_id!r}")
            if len(order) != len(challenge_groups[target_id]) or set(order) != set(challenge_groups[target_id]):
                raise MatchError("challenge order must include every challenger exactly once")
            seen_targets.add(target_id)

        pending = PendingCombat(
            declarations=state.pending_combat.declarations,
            blocks=command.blocks,
            challenge_orders=command.challenge_orders,
        )
        events.append(MatchEvent(
            "blocks_declared",
            command.seat,
            (("count", len(command.blocks)),),
        ))

        multi_blocked = [aid for aid, blks in blockers_per_attacker.items() if len(blks) >= 2]
        if multi_blocked:
            next_state = replace(
                state,
                phase="COMBAT_ORDER_BLOCKERS",
                acting_seat=state.active_seat,
                pending_combat=pending,
            )
            return TransitionResult(next_state, tuple(events))

        attacks = _build_attacks_from_pending(state, pending)
        next_state, combat_res = _resolve_pending_combat(state, attacks, pending.challenge_orders, events)
        return TransitionResult(next_state, tuple(events), combat_res)

    if state.phase == "COMBAT_ORDER_BLOCKERS":
        if not isinstance(command, OrderBlockers):
            raise MatchError("expected OrderBlockers during COMBAT_ORDER_BLOCKERS")
        if state.pending_combat is None:
            raise MatchError("missing pending combat state")
        if type(command.orders) is not tuple:
            raise MatchError("orders must be a tuple")

        blockers_per_attacker: dict[str, list[str]] = {}
        for blocker_id, attacker_id in state.pending_combat.blocks:
            blockers_per_attacker.setdefault(attacker_id, []).append(blocker_id)
        required = {aid: set(blks) for aid, blks in blockers_per_attacker.items() if len(blks) >= 2}

        order_map: dict[str, tuple[str, ...]] = {}
        for item in command.orders:
            if type(item) is not tuple or len(item) != 2:
                raise MatchError("each blocker order must be (attacker_id, ordered_blockers)")
            aid, ordered = item
            if aid in order_map or aid not in required or type(ordered) is not tuple:
                raise MatchError(f"invalid attacker for blocker order: {aid!r}")
            if len(ordered) != len(required[aid]) or set(ordered) != required[aid]:
                raise MatchError("blocker order must contain every assigned blocker once")
            order_map[aid] = ordered
        if set(order_map.keys()) != set(required.keys()):
            raise MatchError("must provide blocker order for every multi-blocked attacker")

        attacks = _build_attacks_from_pending(state, state.pending_combat, order_map)
        next_state, combat_res = _resolve_pending_combat(
            state, attacks, state.pending_combat.challenge_orders, events,
        )
        return TransitionResult(next_state, tuple(events), combat_res)

    if state.phase == "END_DISCARD":
        if not isinstance(command, DiscardCards):
            raise MatchError("expected DiscardCards during END_DISCARD")
        if type(command.hand_indices) is not tuple:
            raise MatchError("hand_indices must be a tuple")
        seat = command.seat
        p = state.players[seat]
        excess = len(p.hand) - state.config.max_hand_size
        if len(command.hand_indices) != excess or len(set(command.hand_indices)) != excess:
            raise MatchError(f"must discard exactly {excess} distinct cards")
        for idx in command.hand_indices:
            if type(idx) is not int or idx < 0 or idx >= len(p.hand):
                raise MatchError(f"invalid discard index: {idx!r}")
        idx_set = set(command.hand_indices)
        kept = tuple(c for i, c in enumerate(p.hand) if i not in idx_set)
        discarded = tuple(p.hand[i] for i in sorted(command.hand_indices))
        updated_p = replace(p, hand=kept, discard=p.discard + discarded)
        events.append(MatchEvent("cards_discarded", seat, (("count", len(discarded)),)))
        events.append(MatchEvent("turn_ended", seat, (("turn_number", state.turn_number),)))
        next_state = replace(state, players=_replace_player(state.players, seat, updated_p))
        next_state = _begin_turn(next_state, _other_seat(seat), events)
        return TransitionResult(next_state, tuple(events))

    raise MatchError(f"unhandled phase: {state.phase!r}")
