"""Hidden-information-safe observations and parameterized legal decision specs.

Policies and UI clients MUST read only observe(state, seat) / observe_public(state)
and legal_decisions(state, seat), never raw MatchState internals.
"""

from dataclasses import dataclass

from .match import (
    BattlefieldCreature, CardDef, CardInstance, MatchError, MatchOutcome,
    MatchState, PendingCombat,
)


@dataclass(frozen=True)
class PublicPlayerView:
    seat: int
    player_id: str
    health: int
    resources_capacity: int
    resources_available: int
    deck_count: int
    hand_count: int
    discard: tuple[CardInstance, ...]
    eliminated: bool
    redraw_done: bool
    turns_taken: int


@dataclass(frozen=True)
class PlayerObservation:
    viewer_seat: int
    own_hand: tuple[CardInstance, ...]
    players: tuple[PublicPlayerView, PublicPlayerView]
    battlefield: tuple[BattlefieldCreature, ...]
    card_catalog: tuple[tuple[str, CardDef], ...]
    phase: str
    starting_seat: int | None  # Hidden during REDRAW per RULES_DRAFT.md
    active_seat: int | None
    acting_seat: int | None
    turn_number: int
    pending_combat: PendingCombat | None
    outcome: MatchOutcome | None
    deck_assumptions: tuple[str, ...]


@dataclass(frozen=True)
class PublicObservation:
    players: tuple[PublicPlayerView, PublicPlayerView]
    battlefield: tuple[BattlefieldCreature, ...]
    card_catalog: tuple[tuple[str, CardDef], ...]
    phase: str
    starting_seat: int | None
    active_seat: int | None
    acting_seat: int | None
    turn_number: int
    pending_combat: PendingCombat | None
    outcome: MatchOutcome | None
    deck_assumptions: tuple[str, ...]


@dataclass(frozen=True)
class AttackerOption:
    attacker_id: str
    can_ordinary: bool
    challenge_targets: tuple[str, ...]


@dataclass(frozen=True)
class BlockerOption:
    blocker_id: str
    legal_attacker_ids: tuple[str, ...]


@dataclass(frozen=True)
class LegalDecisionSpec:
    seat: int
    phase: str
    can_act: bool
    can_concede: bool
    can_pass: bool = False
    redraw_hand_indices: tuple[int, ...] = ()
    summonable_hand_indices: tuple[int, ...] = ()
    eligible_attackers: tuple[AttackerOption, ...] = ()
    block_options: tuple[BlockerOption, ...] = ()
    challenge_order_groups: tuple[tuple[str, tuple[str, ...]], ...] = ()
    blocker_order_groups: tuple[tuple[str, tuple[str, ...]], ...] = ()
    discard_required_count: int = 0
    discard_hand_indices: tuple[int, ...] = ()


def _public_player_view(state: MatchState, seat: int) -> PublicPlayerView:
    p = state.players[seat]
    return PublicPlayerView(
        seat=p.seat,
        player_id=p.player_id,
        health=p.health,
        resources_capacity=p.resources_capacity,
        resources_available=p.resources_available,
        deck_count=len(p.deck),
        hand_count=len(p.hand),
        discard=p.discard,
        eliminated=p.eliminated,
        redraw_done=p.redraw_done,
        turns_taken=p.turns_taken,
    )


def _visible_catalog(state: MatchState, seat: int | None) -> tuple[tuple[str, CardDef], ...]:
    visible_ids: set[str] = set()
    for bc in state.battlefield:
        visible_ids.add(bc.card_id)
    for p in state.players:
        for c in p.discard:
            visible_ids.add(c.card_id)
    if seat is not None:
        for c in state.players[seat].hand:
            visible_ids.add(c.card_id)
    return tuple((cid, cdef) for cid, cdef in state.card_catalog if cid in visible_ids)


def observe(state: MatchState, seat: int) -> PlayerObservation:
    """Return authorized observation for one seat without leaking hidden zones."""
    if not isinstance(state, MatchState):
        raise MatchError("state must be a MatchState")
    if seat not in (0, 1):
        raise MatchError(f"invalid seat: {seat!r}")
    reveal_order = state.phase != "REDRAW"
    return PlayerObservation(
        viewer_seat=seat,
        own_hand=state.players[seat].hand,
        players=(_public_player_view(state, 0), _public_player_view(state, 1)),
        battlefield=state.battlefield,
        card_catalog=_visible_catalog(state, seat),
        phase=state.phase,
        starting_seat=state.starting_seat if reveal_order else None,
        active_seat=state.active_seat if reveal_order else None,
        acting_seat=state.acting_seat,
        turn_number=state.turn_number,
        pending_combat=state.pending_combat,
        outcome=state.outcome,
        deck_assumptions=state.deck_assumptions,
    )


def observe_public(state: MatchState) -> PublicObservation:
    """Return spectator/replay observation with no private hand or deck identities."""
    if not isinstance(state, MatchState):
        raise MatchError("state must be a MatchState")
    reveal_order = state.phase != "REDRAW"
    return PublicObservation(
        players=(_public_player_view(state, 0), _public_player_view(state, 1)),
        battlefield=state.battlefield,
        card_catalog=_visible_catalog(state, None),
        phase=state.phase,
        starting_seat=state.starting_seat if reveal_order else None,
        active_seat=state.active_seat if reveal_order else None,
        acting_seat=state.acting_seat,
        turn_number=state.turn_number,
        pending_combat=state.pending_combat,
        outcome=state.outcome,
        deck_assumptions=state.deck_assumptions,
    )


def legal_decisions(state: MatchState, seat: int) -> LegalDecisionSpec:
    """Return parameterized legal decisions for seat in the current phase."""
    if not isinstance(state, MatchState):
        raise MatchError("state must be a MatchState")
    if seat not in (0, 1):
        raise MatchError(f"invalid seat: {seat!r}")

    is_terminal = state.phase == "TERMINAL" or state.outcome is not None
    can_concede = not is_terminal and not state.players[seat].eliminated
    can_act = not is_terminal and state.acting_seat == seat
    if not can_act:
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=False,
            can_concede=can_concede,
        )

    p = state.players[seat]
    catalog = dict(state.card_catalog)

    if state.phase == "REDRAW":
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=True,
            can_concede=can_concede,
            redraw_hand_indices=tuple(range(len(p.hand))),
        )

    if state.phase in ("MAIN1", "MAIN2"):
        summonable = tuple(
            idx for idx, inst in enumerate(p.hand)
            if catalog[inst.card_id].cost <= p.resources_available
        )
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=True,
            can_concede=can_concede,
            can_pass=True,
            summonable_hand_indices=summonable,
        )

    if state.phase == "COMBAT_ATTACK":
        opp_pid = state.players[1 - seat].player_id
        enemy_ids = tuple(
            bc.creature.instance_id for bc in state.battlefield
            if bc.creature.controller == opp_pid
        )
        options = []
        for bc in state.battlefield:
            c = bc.creature
            if c.controller == p.player_id and not c.exhausted and c.attack_eligible and not c.attack_used:
                targets = enemy_ids if "challenge" in c.keywords else ()
                options.append(AttackerOption(c.instance_id, True, targets))
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=True,
            can_concede=can_concede,
            eligible_attackers=tuple(options),
        )

    if state.phase == "COMBAT_BLOCK":
        assert state.pending_combat is not None
        ordinary = tuple(
            d.attacker_id for d in state.pending_combat.declarations
            if d.challenge_target is None
        )
        challenge_groups: dict[str, list[str]] = {}
        for d in state.pending_combat.declarations:
            if d.challenge_target is not None:
                challenge_groups.setdefault(d.challenge_target, []).append(d.attacker_id)
        block_opts = []
        if ordinary:
            for bc in state.battlefield:
                cid = bc.creature.instance_id
                if bc.creature.controller == p.player_id and cid not in challenge_groups:
                    block_opts.append(BlockerOption(cid, ordinary))
        order_groups = tuple(
            (tid, tuple(challengers))
            for tid, challengers in challenge_groups.items()
            if len(challengers) >= 2
        )
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=True,
            can_concede=can_concede,
            block_options=tuple(block_opts),
            challenge_order_groups=order_groups,
        )

    if state.phase == "COMBAT_ORDER_BLOCKERS":
        assert state.pending_combat is not None
        by_attacker: dict[str, list[str]] = {}
        for blocker_id, attacker_id in state.pending_combat.blocks:
            by_attacker.setdefault(attacker_id, []).append(blocker_id)
        groups = tuple(
            (aid, tuple(blks))
            for aid, blks in by_attacker.items()
            if len(blks) >= 2
        )
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=True,
            can_concede=can_concede,
            blocker_order_groups=groups,
        )

    if state.phase == "END_DISCARD":
        excess = max(0, len(p.hand) - state.config.max_hand_size)
        return LegalDecisionSpec(
            seat=seat,
            phase=state.phase,
            can_act=True,
            can_concede=can_concede,
            discard_required_count=excess,
            discard_hand_indices=tuple(range(len(p.hand))),
        )

    raise MatchError(f"unhandled phase in legal_decisions: {state.phase!r}")
