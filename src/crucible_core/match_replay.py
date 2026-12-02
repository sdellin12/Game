"""Deterministic match Replay serialization, hashing, and tamper-evident verification."""

import hashlib
import json

from .match import (
    AttackDeclaration, CardDef, Concede, DeclareAttacks, DeclareBlocks,
    DeckSpec, DiscardCards, MATCH_COVERAGE_MANIFEST, MatchCommand, MatchConfig,
    MatchError, MatchOutcome, MatchState, OrderBlockers, PassPhase,
    SubmitRedraw, SummonCard, card_def_from_dict, create_match, submit,
)

REPLAY_SCHEMA_VERSION = 1


def _canonical_json(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_json(obj: object) -> str:
    return hashlib.sha256(_canonical_json(obj).encode("utf-8")).hexdigest()


def _serialize_card_def(card: CardDef) -> dict:
    return {
        "card_id": card.card_id,
        "cost": card.cost,
        "attack": card.attack,
        "max_health": card.max_health,
        "keywords": list(card.keywords),
    }


def _serialize_deck(deck: DeckSpec) -> dict:
    return {
        "deck_id": deck.deck_id,
        "allow_repeats": deck.allow_repeats,
        "cards": [_serialize_card_def(c) for c in deck.cards],
    }


def _deserialize_deck(data: dict) -> DeckSpec:
    if not isinstance(data, dict):
        raise MatchError("deck entry must be a dict")
    allowed = {"deck_id", "allow_repeats", "cards"}
    if set(data.keys()) != allowed:
        raise MatchError(f"invalid deck keys: {sorted(data.keys())}")
    if not isinstance(data["cards"], list):
        raise MatchError("deck cards must be a list")
    return DeckSpec(
        deck_id=data["deck_id"],
        cards=tuple(card_def_from_dict(c) for c in data["cards"]),
        allow_repeats=data["allow_repeats"],
    )


def _serialize_config(config: MatchConfig) -> dict:
    return {
        "player_ids": list(config.player_ids),
        "starting_health": config.starting_health,
        "deck_size": config.deck_size,
        "opening_hand_size": config.opening_hand_size,
        "max_hand_size": config.max_hand_size,
        "starting_resources": config.starting_resources,
        "max_natural_resources": config.max_natural_resources,
    }


def _deserialize_config(data: dict) -> MatchConfig:
    if not isinstance(data, dict):
        raise MatchError("config must be a dict")
    expected = {
        "player_ids", "starting_health", "deck_size", "opening_hand_size",
        "max_hand_size", "starting_resources", "max_natural_resources",
    }
    if set(data.keys()) != expected:
        raise MatchError(f"invalid config keys: {sorted(data.keys())}")
    if not isinstance(data["player_ids"], list) or len(data["player_ids"]) != 2:
        raise MatchError("player_ids must be a 2-element list")
    return MatchConfig(
        player_ids=(data["player_ids"][0], data["player_ids"][1]),
        starting_health=data["starting_health"],
        deck_size=data["deck_size"],
        opening_hand_size=data["opening_hand_size"],
        max_hand_size=data["max_hand_size"],
        starting_resources=data["starting_resources"],
        max_natural_resources=data["max_natural_resources"],
    )


def serialize_command(command: MatchCommand) -> dict:
    if isinstance(command, SubmitRedraw):
        return {"type": "SubmitRedraw", "seat": command.seat, "hand_indices": list(command.hand_indices)}
    if isinstance(command, SummonCard):
        return {"type": "SummonCard", "seat": command.seat, "hand_index": command.hand_index}
    if isinstance(command, PassPhase):
        return {"type": "PassPhase", "seat": command.seat}
    if isinstance(command, DeclareAttacks):
        return {
            "type": "DeclareAttacks",
            "seat": command.seat,
            "declarations": [
                {"attacker_id": d.attacker_id, "challenge_target": d.challenge_target}
                for d in command.declarations
            ],
        }
    if isinstance(command, DeclareBlocks):
        return {
            "type": "DeclareBlocks",
            "seat": command.seat,
            "blocks": [list(pair) for pair in command.blocks],
            "challenge_orders": [[tid, list(order)] for tid, order in command.challenge_orders],
        }
    if isinstance(command, OrderBlockers):
        return {
            "type": "OrderBlockers",
            "seat": command.seat,
            "orders": [[aid, list(order)] for aid, order in command.orders],
        }
    if isinstance(command, DiscardCards):
        return {"type": "DiscardCards", "seat": command.seat, "hand_indices": list(command.hand_indices)}
    if isinstance(command, Concede):
        return {"type": "Concede", "seat": command.seat}
    raise MatchError(f"unsupported command type: {type(command).__name__}")


def deserialize_command(data: dict) -> MatchCommand:
    if not isinstance(data, dict) or "type" not in data:
        raise MatchError("command must be a dict with 'type'")
    kind = data["type"]
    if kind == "SubmitRedraw":
        if set(data.keys()) != {"type", "seat", "hand_indices"} or not isinstance(data["hand_indices"], list):
            raise MatchError("invalid SubmitRedraw payload")
        return SubmitRedraw(data["seat"], tuple(data["hand_indices"]))
    if kind == "SummonCard":
        if set(data.keys()) != {"type", "seat", "hand_index"}:
            raise MatchError("invalid SummonCard payload")
        return SummonCard(data["seat"], data["hand_index"])
    if kind == "PassPhase":
        if set(data.keys()) != {"type", "seat"}:
            raise MatchError("invalid PassPhase payload")
        return PassPhase(data["seat"])
    if kind == "DeclareAttacks":
        if set(data.keys()) != {"type", "seat", "declarations"} or not isinstance(data["declarations"], list):
            raise MatchError("invalid DeclareAttacks payload")
        decls = []
        for item in data["declarations"]:
            if not isinstance(item, dict) or set(item.keys()) != {"attacker_id", "challenge_target"}:
                raise MatchError("invalid AttackDeclaration payload")
            decls.append(AttackDeclaration(item["attacker_id"], item["challenge_target"]))
        return DeclareAttacks(data["seat"], tuple(decls))
    if kind == "DeclareBlocks":
        if set(data.keys()) != {"type", "seat", "blocks", "challenge_orders"}:
            raise MatchError("invalid DeclareBlocks payload")
        if not isinstance(data["blocks"], list) or not isinstance(data["challenge_orders"], list):
            raise MatchError("blocks and challenge_orders must be lists")
        blocks = tuple(tuple(pair) for pair in data["blocks"])
        orders = tuple((tid, tuple(order)) for tid, order in data["challenge_orders"])
        return DeclareBlocks(data["seat"], blocks, orders)
    if kind == "OrderBlockers":
        if set(data.keys()) != {"type", "seat", "orders"} or not isinstance(data["orders"], list):
            raise MatchError("invalid OrderBlockers payload")
        orders = tuple((aid, tuple(order)) for aid, order in data["orders"])
        return OrderBlockers(data["seat"], orders)
    if kind == "DiscardCards":
        if set(data.keys()) != {"type", "seat", "hand_indices"} or not isinstance(data["hand_indices"], list):
            raise MatchError("invalid DiscardCards payload")
        return DiscardCards(data["seat"], tuple(data["hand_indices"]))
    if kind == "Concede":
        if set(data.keys()) != {"type", "seat"}:
            raise MatchError("invalid Concede payload")
        return Concede(data["seat"])
    raise MatchError(f"unknown command type: {kind!r}")


def state_hash(state: MatchState) -> str:
    """Compute a deterministic SHA-256 digest of the complete MatchState."""
    payload = {
        "config": _serialize_config(state.config),
        "phase": state.phase,
        "starting_seat": state.starting_seat,
        "active_seat": state.active_seat,
        "acting_seat": state.acting_seat,
        "turn_number": state.turn_number,
        "rng_state": state.rng_state,
        "next_creature_seq": state.next_creature_seq,
        "deck_assumptions": list(state.deck_assumptions),
        "outcome": None if state.outcome is None else {
            "status": state.outcome.status,
            "winner_seat": state.outcome.winner_seat,
            "reason": state.outcome.reason,
        },
        "pending_combat": None if state.pending_combat is None else {
            "declarations": [
                {"attacker_id": d.attacker_id, "challenge_target": d.challenge_target}
                for d in state.pending_combat.declarations
            ],
            "blocks": [list(pair) for pair in state.pending_combat.blocks],
            "challenge_orders": [
                [tid, list(order)] for tid, order in state.pending_combat.challenge_orders
            ],
        },
        "players": [
            {
                "seat": p.seat,
                "player_id": p.player_id,
                "health": p.health,
                "resources_capacity": p.resources_capacity,
                "resources_available": p.resources_available,
                "deck": [[c.instance_id, c.card_id, c.owner_seat] for c in p.deck],
                "hand": [[c.instance_id, c.card_id, c.owner_seat] for c in p.hand],
                "discard": [[c.instance_id, c.card_id, c.owner_seat] for c in p.discard],
                "eliminated": p.eliminated,
                "redraw_done": p.redraw_done,
                "turns_taken": p.turns_taken,
            }
            for p in state.players
        ],
        "battlefield": [
            {
                "instance_id": bc.creature.instance_id,
                "card_id": bc.card_id,
                "owner_seat": bc.owner_seat,
                "controller": bc.creature.controller,
                "attack": bc.creature.attack,
                "health": bc.creature.health,
                "max_health": bc.creature.max_health,
                "exhausted": bc.creature.exhausted,
                "attack_eligible": bc.creature.attack_eligible,
                "attack_used": bc.creature.attack_used,
                "keywords": list(bc.creature.keywords),
                "shields": [
                    [s.shield_id, s.amount, s.expiry_rank] for s in bc.creature.shields
                ],
            }
            for bc in state.battlefield
        ],
    }
    return _sha256_json(payload)


def _manifest_json() -> dict:
    return {
        "coverage_level": MATCH_COVERAGE_MANIFEST["coverage_level"],
        "rules_version": MATCH_COVERAGE_MANIFEST["rules_version"],
        "implemented": list(MATCH_COVERAGE_MANIFEST["implemented"]),
        "excluded": list(MATCH_COVERAGE_MANIFEST["excluded"]),
    }


def rules_and_content_hash(
    decks: tuple[DeckSpec, DeckSpec],
    config: MatchConfig = MatchConfig(),
) -> str:
    return _sha256_json({
        "manifest": _manifest_json(),
        "config": _serialize_config(config),
        "decks": [_serialize_deck(decks[0]), _serialize_deck(decks[1])],
    })


def build_match_replay(
    decks: tuple[DeckSpec, DeckSpec],
    seed: int,
    commands: tuple[MatchCommand, ...] | list[MatchCommand],
    final_state: MatchState,
    config: MatchConfig = MatchConfig(),
) -> dict:
    """Create a JSON-serializable, tamper-evident match Replay record."""
    return {
        "schema_version": REPLAY_SCHEMA_VERSION,
        "coverage_manifest": _manifest_json(),
        "config": _serialize_config(config),
        "decks": [_serialize_deck(decks[0]), _serialize_deck(decks[1])],
        "seed": seed,
        "content_hash": rules_and_content_hash(decks, config),
        "commands": [serialize_command(cmd) for cmd in commands],
        "turn_number": final_state.turn_number,
        "outcome": None if final_state.outcome is None else {
            "status": final_state.outcome.status,
            "winner_seat": final_state.outcome.winner_seat,
            "reason": final_state.outcome.reason,
        },
        "final_state_hash": state_hash(final_state),
    }


def verify_match_replay(record: dict) -> MatchState:
    """Re-execute a recorded match Replay from scratch and reject any mismatch."""
    if not isinstance(record, dict):
        raise MatchError("replay record must be a dict")
    if record.get("schema_version") != REPLAY_SCHEMA_VERSION:
        raise MatchError(f"unsupported replay schema_version: {record.get('schema_version')!r}")
    if record.get("coverage_manifest") != _manifest_json():
        raise MatchError("replay coverage_manifest mismatch")
    config = _deserialize_config(record.get("config"))
    raw_decks = record.get("decks")
    if not isinstance(raw_decks, list) or len(raw_decks) != 2:
        raise MatchError("replay must contain exactly 2 decks")
    decks = (_deserialize_deck(raw_decks[0]), _deserialize_deck(raw_decks[1]))
    expected_content_hash = rules_and_content_hash(decks, config)
    if record.get("content_hash") != expected_content_hash:
        raise MatchError("replay content_hash mismatch")

    seed = record.get("seed")
    raw_commands = record.get("commands")
    if not isinstance(raw_commands, list):
        raise MatchError("replay commands must be a list")

    state = create_match(decks, seed=seed, config=config)
    for raw_cmd in raw_commands:
        cmd = deserialize_command(raw_cmd)
        state = submit(state, cmd).state

    if state.turn_number != record.get("turn_number"):
        raise MatchError("replay turn_number mismatch")
    expected_outcome = None if state.outcome is None else {
        "status": state.outcome.status,
        "winner_seat": state.outcome.winner_seat,
        "reason": state.outcome.reason,
    }
    if expected_outcome != record.get("outcome"):
        raise MatchError("replay outcome mismatch")
    if state_hash(state) != record.get("final_state_hash"):
        raise MatchError("replay final_state_hash mismatch")
    return state
