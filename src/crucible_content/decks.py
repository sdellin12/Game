"""Versioned deck loader supporting singleton packs and flagged test-deck-repeats."""

import json
from pathlib import Path

from crucible_core import CardDef, DeckSpec, MatchError, card_def_from_dict

_CONTENT_DIR = Path(__file__).resolve().parent
PROFILES_PATH = _CONTENT_DIR / "profiles.json"
STARTER_DECKS_PATH = _CONTENT_DIR / "test_decks.json"

_ALLOWED_PROFILE_FIELDS = frozenset({"id", "cost", "role", "attack", "health", "keywords"})
_ALLOWED_DECK_FIELDS = frozenset({"deck_id", "allow_repeats", "assumption", "entries", "cards"})


def load_profiles(path: Path | None = None) -> dict[str, CardDef]:
    """Load approved ability-free combat Profiles as CardDefs (fail-closed)."""
    target = PROFILES_PATH if path is None else Path(path)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise MatchError("unsupported profiles schema_version")
    profiles_list = raw.get("profiles")
    if not isinstance(profiles_list, list) or not profiles_list:
        raise MatchError("profiles list required")
    result: dict[str, CardDef] = {}
    for item in profiles_list:
        if not isinstance(item, dict):
            raise MatchError("profile entry must be a dict")
        unknown = set(item.keys()) - _ALLOWED_PROFILE_FIELDS
        if unknown:
            raise MatchError(f"unsupported profile fields: {sorted(unknown)}")
        card = card_def_from_dict({
            "card_id": item.get("id"),
            "cost": item.get("cost"),
            "attack": item.get("attack"),
            "max_health": item.get("health"),
            "keywords": item.get("keywords", []),
        })
        if card.card_id in result:
            raise MatchError(f"duplicate profile id: {card.card_id!r}")
        result[card.card_id] = card
    return result


def load_deck_from_dict(
    data: dict,
    profiles: dict[str, CardDef] | None = None,
    deck_size: int = 40,
) -> DeckSpec:
    """Parse and validate one DeckSpec from JSON dict (fail-closed)."""
    if not isinstance(data, dict):
        raise MatchError("deck entry must be a dict")
    unknown = set(data.keys()) - _ALLOWED_DECK_FIELDS
    if unknown:
        raise MatchError(f"unsupported deck fields: {sorted(unknown)}")
    deck_id = data.get("deck_id")
    if not isinstance(deck_id, str) or not deck_id:
        raise MatchError("deck_id must be a nonempty string")
    allow_repeats = data.get("allow_repeats", False)
    if type(allow_repeats) is not bool:
        raise MatchError("allow_repeats must be a bool")
    if allow_repeats and data.get("assumption") != "test-deck-repeats":
        raise MatchError("allow_repeats decks must explicitly declare assumption='test-deck-repeats'")

    has_entries = "entries" in data
    has_cards = "cards" in data
    if has_entries == has_cards:
        raise MatchError("deck must provide exactly one of 'entries' or 'cards'")

    cards: list[CardDef] = []
    if has_entries:
        profile_map = load_profiles() if profiles is None else profiles
        entries = data["entries"]
        if not isinstance(entries, list):
            raise MatchError("deck entries must be a list")
        for entry in entries:
            if not isinstance(entry, dict) or set(entry.keys()) != {"profile_id", "count"}:
                raise MatchError("each deck entry must have exactly profile_id and count")
            pid = entry["profile_id"]
            count = entry["count"]
            if pid not in profile_map:
                raise MatchError(f"unknown profile_id: {pid!r}")
            if type(count) is not int or count < 1:
                raise MatchError(f"invalid card count for {pid!r}: {count!r}")
            cards.extend([profile_map[pid]] * count)
    else:
        raw_cards = data["cards"]
        if not isinstance(raw_cards, list):
            raise MatchError("deck cards must be a list")
        for item in raw_cards:
            cards.append(card_def_from_dict(item))

    if len(cards) != deck_size:
        raise MatchError(f"deck {deck_id!r} has {len(cards)} cards; expected {deck_size}")
    if not allow_repeats and len({c.card_id for c in cards}) != len(cards):
        raise MatchError(f"singleton deck {deck_id!r} contains duplicate card_ids")
    return DeckSpec(deck_id=deck_id, cards=tuple(cards), allow_repeats=allow_repeats)


def load_starter_decks(
    path: Path | None = None,
    profiles_path: Path | None = None,
) -> dict[str, DeckSpec]:
    """Load all starter test-deck-repeats DeckSpecs from test_decks.json."""
    target = STARTER_DECKS_PATH if path is None else Path(path)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") != 1:
        raise MatchError("unsupported test_decks schema_version")
    raw_decks = raw.get("decks")
    if not isinstance(raw_decks, list) or not raw_decks:
        raise MatchError("decks list required")
    profiles = load_profiles(profiles_path)
    result: dict[str, DeckSpec] = {}
    for item in raw_decks:
        deck = load_deck_from_dict(item, profiles=profiles)
        if deck.deck_id in result:
            raise MatchError(f"duplicate deck_id: {deck.deck_id!r}")
        result[deck.deck_id] = deck
    return result
