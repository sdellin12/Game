"""Single-match deterministic driver connecting policies to crucible_core."""

from dataclasses import dataclass

from crucible_core import (
    DeckSpec, MatchConfig, MatchError, build_match_replay, create_match,
    legal_decisions, observe, state_hash, submit,
)

from .policies import get_policy


@dataclass(frozen=True)
class MatchRunResult:
    outcome_status: str  # "win" or "draw"
    winner_seat: int | None
    reason: str  # "elimination", "failed-draw", "concede", "simultaneous-elimination", "turn-limit"
    turn_number: int
    command_count: int
    starting_seat: int
    final_healths: tuple[int, int]
    final_state_hash: str
    deck_assumptions: tuple[str, ...]
    replay: dict


def run_match(
    decks: tuple[DeckSpec, DeckSpec],
    policy_names: tuple[str, str],
    seed: int,
    turn_limit: int = 60,
    config: MatchConfig = MatchConfig(),
) -> MatchRunResult:
    """Run one deterministic 2-player match using authorized observations only."""
    if type(turn_limit) is not int or turn_limit < 1:
        raise MatchError("turn_limit must be an integer >= 1")
    if type(policy_names) is not tuple or len(policy_names) != 2:
        raise MatchError("policy_names must be a 2-tuple")

    policies = (get_policy(policy_names[0]), get_policy(policy_names[1]))
    policy_rngs = [
        (seed ^ 0xA1B2C3D4E5F60718) & 0xFFFFFFFFFFFFFFFF,
        (seed ^ 0x1807F6E5D4C3B2A1) & 0xFFFFFFFFFFFFFFFF,
    ]

    state = create_match(decks, seed=seed, config=config)
    commands = []

    while state.phase != "TERMINAL" and state.turn_number <= turn_limit:
        seat = state.acting_seat
        if seat is None:
            raise MatchError("non-terminal match state has no acting_seat")
        obs = observe(state, seat)
        spec = legal_decisions(state, seat)
        cmd, next_rng = policies[seat](obs, spec, policy_rngs[seat])
        policy_rngs[seat] = next_rng
        next_state = submit(state, cmd).state
        if next_state.turn_number > turn_limit:
            break
        state = next_state
        commands.append(cmd)

    if state.outcome is not None:
        outcome_status = state.outcome.status
        winner_seat = state.outcome.winner_seat
        reason = state.outcome.reason
    else:
        outcome_status = "draw"
        winner_seat = None
        reason = "turn-limit"

    replay = build_match_replay(decks, seed, commands, state, config=config)
    return MatchRunResult(
        outcome_status=outcome_status,
        winner_seat=winner_seat,
        reason=reason,
        turn_number=state.turn_number,
        command_count=len(commands),
        starting_seat=state.starting_seat,
        final_healths=(state.players[0].health, state.players[1].health),
        final_state_hash=state_hash(state),
        deck_assumptions=state.deck_assumptions,
        replay=replay,
    )
