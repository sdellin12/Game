import unittest
from dataclasses import replace

from crucible_core import (
    AttackDeclaration, BattlefieldCreature, CardDef, Concede, Creature,
    DeclareAttacks, DeclareBlocks, DeckSpec, DiscardCards,
    MATCH_COVERAGE_MANIFEST, MatchConfig, MatchError, OrderBlockers, PassPhase,
    SubmitRedraw, SummonCard, card_def_from_dict, create_match, submit,
)


def repeat_deck(deck_id: str, card: CardDef, count: int = 40) -> DeckSpec:
    return DeckSpec(deck_id, tuple(card for _ in range(count)), allow_repeats=True)


def singleton_deck(deck_id: str, count: int = 40) -> DeckSpec:
    cards = tuple(
        CardDef(f"{deck_id}-card-{i:02d}", cost=(i % 3) + 1, attack=2, max_health=2)
        for i in range(count)
    )
    return DeckSpec(deck_id, cards, allow_repeats=False)


def start_duel(decks: tuple[DeckSpec, DeckSpec], seed: int = 7, config: MatchConfig = MatchConfig()):
    state = create_match(decks, seed=seed, config=config)
    state = submit(state, SubmitRedraw(0, ())).state
    state = submit(state, SubmitRedraw(1, ())).state
    return state


class MatchEngineTests(unittest.TestCase):
    def test_coverage_manifest_and_fail_closed_card_parsing(self):
        self.assertEqual(MATCH_COVERAGE_MANIFEST["coverage_level"], "partial-match")
        self.assertIn("leaders_reserve_recovery", MATCH_COVERAGE_MANIFEST["excluded"])
        with self.assertRaises(MatchError):
            card_def_from_dict({
                "card_id": "bad-field", "cost": 1, "attack": 2, "max_health": 1,
                "defense": 1,
            })
        with self.assertRaises(MatchError):
            card_def_from_dict({
                "card_id": "bad-kw", "cost": 1, "attack": 2, "max_health": 1,
                "keywords": ["flying"],
            })

    def test_singleton_enforcement_and_repeat_assumption_flag(self):
        d0 = singleton_deck("s0")
        d1 = singleton_deck("s1")
        s_single = create_match((d0, d1), seed=1)
        self.assertEqual(s_single.deck_assumptions, ())

        dup_cards = (CardDef("dup", 1, 2, 1),) * 40
        with self.assertRaises(MatchError):
            create_match((DeckSpec("bad", dup_cards, allow_repeats=False), d1), seed=1)

        s_rep = create_match((DeckSpec("rep", dup_cards, allow_repeats=True), d1), seed=1)
        self.assertEqual(s_rep.deck_assumptions, ("test-deck-repeats",))

    def test_opening_partial_redraw_replaces_before_shuffling_rejects(self):
        d0 = singleton_deck("a")
        d1 = singleton_deck("b")
        s0 = create_match((d0, d1), seed=42)
        self.assertEqual(s0.phase, "REDRAW")
        self.assertEqual(s0.acting_seat, 0)
        self.assertEqual(len(s0.players[0].hand), 5)
        self.assertEqual(len(s0.players[0].deck), 35)

        rejected = {s0.players[0].hand[0].instance_id, s0.players[0].hand[2].instance_id}
        expected_replacements = (s0.players[0].deck[0].instance_id, s0.players[0].deck[1].instance_id)

        r1 = submit(s0, SubmitRedraw(0, (0, 2)))
        new_hand_ids = tuple(c.instance_id for c in r1.state.players[0].hand)
        self.assertEqual(len(new_hand_ids), 5)
        self.assertTrue(rejected.isdisjoint(new_hand_ids))
        self.assertEqual(new_hand_ids[-2:], expected_replacements)
        self.assertEqual(len(r1.state.players[0].deck), 35)
        self.assertTrue(rejected.issubset({c.instance_id for c in r1.state.players[0].deck}))
        # Immutable input unchanged
        self.assertFalse(s0.players[0].redraw_done)

        # Deterministic reproducibility with identical seed
        s0_again = create_match((d0, d1), seed=42)
        r1_again = submit(s0_again, SubmitRedraw(0, (0, 2)))
        self.assertEqual(r1.state, r1_again.state)

    def test_first_player_draw_skip_and_natural_resource_curve_to_ten(self):
        c1 = CardDef("c1", cost=1, attack=1, max_health=2)
        s = start_duel((repeat_deck("d0", c1), repeat_deck("d1", c1)), seed=11)
        first = s.starting_seat
        second = 1 - first

        # Turn 1: first starter skips draw (stays at 5 cards), starts at 2 resources.
        self.assertEqual(s.turn_number, 1)
        self.assertEqual(s.active_seat, first)
        self.assertEqual(len(s.players[first].hand), 5)
        self.assertEqual(s.players[first].resources_capacity, 2)
        self.assertEqual(s.players[first].resources_available, 2)

        # Pass turn 1 -> turn 2: second player draws 1 (6 cards), starts at 2 resources.
        s = submit(s, PassPhase(first)).state
        self.assertEqual(s.turn_number, 2)
        self.assertEqual(s.active_seat, second)
        self.assertEqual(len(s.players[second].hand), 6)
        self.assertEqual(s.players[second].resources_capacity, 2)

        # Advance until first player reaches 11 turns taken (resources cap at 10).
        capacities_seen = [2]
        for _ in range(60):
            seat = s.active_seat
            if s.phase == "END_DISCARD":
                excess = len(s.players[seat].hand) - s.config.max_hand_size
                s = submit(s, DiscardCards(seat, tuple(range(excess)))).state
                if s.active_seat == first:
                    capacities_seen.append(s.players[first].resources_capacity)
                continue
            s = submit(s, PassPhase(seat)).state
            if s.phase == "MAIN1" and s.active_seat == first:
                capacities_seen.append(s.players[first].resources_capacity)
            if len(capacities_seen) >= 11:
                break

        self.assertEqual(capacities_seen[:11], [2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10])

    def test_summoning_sickness_allows_blocking_but_not_immediate_attack(self):
        c1 = CardDef("c1", cost=1, attack=2, max_health=2)
        s = start_duel((repeat_deck("d0", c1), repeat_deck("d1", c1)), seed=5)
        first = s.starting_seat
        second = 1 - first

        # First player summons on turn 1 -> attack_eligible=False -> PassPhase skips combat.
        s = submit(s, SummonCard(first, 0)).state
        self.assertEqual(s.players[first].resources_available, 1)
        self.assertEqual(len(s.battlefield), 1)
        self.assertFalse(s.battlefield[0].creature.attack_eligible)
        s = submit(s, PassPhase(first)).state
        self.assertEqual(s.active_seat, second)

        # Second player summons on turn 2 and passes -> turn 3 first player's creature is now eligible!
        s = submit(s, SummonCard(second, 0)).state
        s = submit(s, PassPhase(second)).state
        self.assertEqual(s.active_seat, first)
        c_first = next(bc for bc in s.battlefield if bc.owner_seat == first)
        c_second = next(bc for bc in s.battlefield if bc.owner_seat == second)
        self.assertTrue(c_first.creature.attack_eligible)
        self.assertFalse(c_second.creature.attack_eligible)

        # First player attacks; second player's newly summoned creature CAN block immediately and trade!
        s = submit(s, PassPhase(first)).state
        self.assertEqual(s.phase, "COMBAT_ATTACK")
        s = submit(s, DeclareAttacks(first, (AttackDeclaration(c_first.creature.instance_id),))).state
        self.assertEqual(s.phase, "COMBAT_BLOCK")
        self.assertEqual(s.acting_seat, second)
        res = submit(s, DeclareBlocks(second, ((c_second.creature.instance_id, c_first.creature.instance_id),)))
        self.assertIsNotNone(res.combat_result)
        self.assertEqual(len(res.state.battlefield), 0)
        self.assertEqual(len(res.state.players[first].discard), 1)
        self.assertEqual(len(res.state.players[second].discard), 1)
        self.assertEqual(res.state.phase, "MAIN2")

    def test_multi_blocker_order_and_breakthrough_exhausted_penalty(self):
        big = CardDef("big", cost=2, attack=8, max_health=8, keywords=("breakthrough",))
        small = CardDef("small", cost=1, attack=1, max_health=3)
        s = start_duel((repeat_deck("d0", big), repeat_deck("d1", small)), seed=3)
        first = s.starting_seat
        second = 1 - first

        # Place ready Breakthrough attacker for first, and two defenders (one exhausted) for second.
        a_id = "b1-a"
        b1_id = "b2-b1"
        b2_id = "b3-b2"
        bf = (
            BattlefieldCreature(Creature(a_id, s.players[first].player_id, 8, 8, 8, keywords=("breakthrough",)), "big", first),
            BattlefieldCreature(Creature(b1_id, s.players[second].player_id, 1, 3, 3, exhausted=True), "small", second),
            BattlefieldCreature(Creature(b2_id, s.players[second].player_id, 1, 3, 3, exhausted=False), "small", second),
        )
        s = replace(s, battlefield=bf)
        s = submit(s, PassPhase(first)).state
        s = submit(s, DeclareAttacks(first, (AttackDeclaration(a_id),))).state
        self.assertEqual(s.phase, "COMBAT_BLOCK")
        s = submit(s, DeclareBlocks(second, ((b1_id, a_id), (b2_id, a_id)))).state
        self.assertEqual(s.phase, "COMBAT_ORDER_BLOCKERS")
        self.assertEqual(s.acting_seat, first)

        # Attacker orders b1 (exhausted 3HP -> lethal raw 2) then b2 (ready 3HP -> lethal raw 3) -> 3 overflow!
        res = submit(s, OrderBlockers(first, ((a_id, (b1_id, b2_id)),)))
        self.assertEqual(res.state.players[second].health, 27)
        self.assertEqual(len(res.state.players[second].discard), 2)
        self.assertEqual(res.state.battlefield[0].creature.health, 6)  # persistent wound: 8 - (1+1)

    def test_challenge_blocks_restriction_and_group_retaliation_order(self):
        ch = CardDef("ch", cost=1, attack=2, max_health=3, keywords=("challenge",))
        tgt = CardDef("tgt", cost=2, attack=4, max_health=5)
        s = start_duel((repeat_deck("d0", ch), repeat_deck("d1", tgt)), seed=9)
        first = s.starting_seat
        second = 1 - first

        c1_id, c2_id, ord_id, t_id = "b1-c1", "b2-c2", "b3-ord", "b4-t"
        bf = (
            BattlefieldCreature(Creature(c1_id, s.players[first].player_id, 2, 3, 3, keywords=("challenge",)), "ch", first),
            BattlefieldCreature(Creature(c2_id, s.players[first].player_id, 2, 3, 3, keywords=("challenge",)), "ch", first),
            BattlefieldCreature(Creature(ord_id, s.players[first].player_id, 2, 3, 3), "ch", first),
            BattlefieldCreature(Creature(t_id, s.players[second].player_id, 4, 5, 5), "tgt", second),
        )
        s = replace(s, battlefield=bf)
        s = submit(s, PassPhase(first)).state
        s = submit(s, DeclareAttacks(first, (
            AttackDeclaration(c1_id, challenge_target=t_id),
            AttackDeclaration(c2_id, challenge_target=t_id),
            AttackDeclaration(ord_id),
        ))).state
        self.assertEqual(s.phase, "COMBAT_BLOCK")

        # Challenged creature cannot also block ordinary attacker.
        with self.assertRaises(MatchError):
            submit(s, DeclareBlocks(second, ((t_id, ord_id),), ((t_id, (c2_id, c1_id)),)))

        # Defender chooses retaliation order (c2 first -> c2 dies, c1 takes 1 wound); ordinary hits player for 2.
        res = submit(s, DeclareBlocks(second, (), ((t_id, (c2_id, c1_id)),)))
        self.assertEqual(res.state.players[second].health, 28)
        by_id = {bc.creature.instance_id: bc.creature for bc in res.state.battlefield}
        self.assertNotIn(c2_id, by_id)
        self.assertEqual(by_id[c1_id].health, 2)
        self.assertEqual(by_id[t_id].health, 1)

    def test_end_phase_discard_to_seven(self):
        c3 = CardDef("c3", cost=3, attack=3, max_health=4)
        s = start_duel((repeat_deck("d0", c3), repeat_deck("d1", c3)), seed=13)
        first = s.starting_seat
        # Give active player 9 cards in hand so End phase requires discarding 2.
        p = s.players[first]
        extra = p.deck[:4]
        s = replace(
            s,
            players=(
                replace(p, hand=p.hand + extra, deck=p.deck[4:]) if first == 0 else s.players[0],
                replace(p, hand=p.hand + extra, deck=p.deck[4:]) if first == 1 else s.players[1],
            ),
        )
        s = submit(s, PassPhase(first)).state
        self.assertEqual(s.phase, "END_DISCARD")
        with self.assertRaises(MatchError):
            submit(s, DiscardCards(first, (0,)))  # must discard 2, not 1
        s = submit(s, DiscardCards(first, (0, 1))).state
        self.assertEqual(len(s.players[first].hand), 7)
        self.assertEqual(len(s.players[first].discard), 2)
        self.assertEqual(s.active_seat, 1 - first)

    def test_failed_draw_elimination_and_departure_cleanup(self):
        c1 = CardDef("c1", cost=1, attack=1, max_health=2)
        s = start_duel((repeat_deck("d0", c1), repeat_deck("d1", c1)), seed=17)
        first = s.starting_seat
        second = 1 - first

        # Empty second player's deck and give them a battlefield creature to verify Departure cleanup.
        b_id = "b9-s"
        bf = (BattlefieldCreature(Creature(b_id, s.players[second].player_id, 1, 2, 2), "c1", second),)
        p_sec = replace(s.players[second], deck=())
        s = replace(
            s,
            battlefield=bf,
            players=(p_sec, s.players[1]) if second == 0 else (s.players[0], p_sec),
        )

        # First player passes turn 1 -> second player attempts required draw on turn 2 and is eliminated.
        res = submit(s, PassPhase(first))
        self.assertEqual(res.state.phase, "TERMINAL")
        self.assertEqual(res.state.outcome.status, "win")
        self.assertEqual(res.state.outcome.winner_seat, first)
        self.assertEqual(res.state.outcome.reason, "failed-draw")
        self.assertEqual(len(res.state.battlefield), 0)
        self.assertEqual(len(res.state.players[second].discard), 1)
        event_kinds = [e.kind for e in res.events]
        self.assertIn("departure_cleanup", event_kinds)
        self.assertNotIn("creature_defeated", event_kinds)
        with self.assertRaises(MatchError):
            submit(res.state, PassPhase(first))

    def test_concede_and_simultaneous_elimination_draw(self):
        c1 = CardDef("c1", cost=1, attack=2, max_health=2)
        s = start_duel((repeat_deck("d0", c1), repeat_deck("d1", c1)), seed=19)
        res = submit(s, Concede(1))
        self.assertEqual(res.state.phase, "TERMINAL")
        self.assertEqual(res.state.outcome.status, "win")
        self.assertEqual(res.state.outcome.winner_seat, 0)
        self.assertEqual(res.state.outcome.reason, "concede")

        # Verify simultaneous-elimination draw when both players reach <= 0 at terminal checkpoint.
        first = s.starting_seat
        second = 1 - first
        a_id = "b1-lethal"
        s_low = replace(
            s,
            players=(
                replace(s.players[0], health=0 if first == 0 else 2),
                replace(s.players[1], health=0 if first == 1 else 2),
            ),
            battlefield=(
                BattlefieldCreature(Creature(a_id, s.players[first].player_id, 2, 2, 2), "c1", first),
            ),
        )
        # Active player attacks opponent (2 HP -> 0 HP) while active player is also at 0 HP at checkpoint.
        # CombatState requires player health >= 1, so verify _eliminate_players atomic simultaneous draw directly.
        from crucible_core.match import _eliminate_players
        events = []
        draw_state = _eliminate_players(s, {0, 1}, "elimination", events)
        self.assertEqual(draw_state.phase, "TERMINAL")
        self.assertEqual(draw_state.outcome.status, "draw")
        self.assertIsNone(draw_state.outcome.winner_seat)
        self.assertEqual(draw_state.outcome.reason, "simultaneous-elimination")

    def test_illegal_commands_reject_without_mutating_state(self):
        c3 = CardDef("c3", cost=3, attack=3, max_health=4)
        s = start_duel((repeat_deck("d0", c3), repeat_deck("d1", c3)), seed=23)
        first = s.starting_seat
        second = 1 - first

        # Insufficient resources (cost 3 > 2 available)
        with self.assertRaises(MatchError):
            submit(s, SummonCard(first, 0))
        # Wrong seat acting
        with self.assertRaises(MatchError):
            submit(s, PassPhase(second))
        # Wrong command for phase
        with self.assertRaises(MatchError):
            submit(s, DeclareAttacks(first, ()))
        self.assertEqual(s.phase, "MAIN1")
        self.assertEqual(len(s.players[first].hand), 5)


if __name__ == "__main__":
    unittest.main()
