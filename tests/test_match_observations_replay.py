import copy
import json
import unittest
from dataclasses import replace

from crucible_core import (
    AttackDeclaration, BattlefieldCreature, CardDef, Concede, Creature,
    DeclareAttacks, DeclareBlocks, DeckSpec, DiscardCards, MatchError,
    OrderBlockers, PassPhase, SubmitRedraw, SummonCard, build_match_replay,
    create_match, legal_decisions, observe, observe_public, state_hash, submit,
    verify_match_replay,
)


def singleton_deck(prefix: str) -> DeckSpec:
    cards = tuple(
        CardDef(
            f"{prefix}-c{i:02d}",
            cost=(i % 3) + 1,
            attack=(i % 3) + 1,
            max_health=(i % 3) + 2,
            keywords=("challenge",) if i % 7 == 0 else (("breakthrough",) if i % 5 == 0 else ()),
        )
        for i in range(40)
    )
    return DeckSpec(prefix, cards, allow_repeats=False)


class MatchObservationAndReplayTests(unittest.TestCase):
    def test_observe_hides_opponent_hand_deck_and_redraw_starting_seat(self):
        s = create_match((singleton_deck("p0"), singleton_deck("p1")), seed=101)
        obs0 = observe(s, 0)
        pub = observe_public(s)

        # Starting seat hidden during REDRAW
        self.assertIsNone(obs0.starting_seat)
        self.assertIsNone(pub.starting_seat)
        self.assertEqual(len(obs0.own_hand), 5)
        self.assertEqual(obs0.players[1].hand_count, 5)
        self.assertEqual(obs0.players[1].deck_count, 35)

        # Mutate seat 1's hidden hand order & deck order -> seat 0's observation must stay identical.
        p1 = s.players[1]
        mutated = replace(
            s,
            players=(
                s.players[0],
                replace(p1, hand=tuple(reversed(p1.hand)), deck=tuple(reversed(p1.deck))),
            ),
        )
        self.assertEqual(observe(s, 0), observe(mutated, 0))
        self.assertEqual(observe_public(s), observe_public(mutated))

        # Mutate seat 0's hand order too -> public observation still unchanged!
        p0 = s.players[0]
        mutated_both = replace(
            mutated,
            players=(
                replace(p0, hand=tuple(reversed(p0.hand)), deck=tuple(reversed(p0.deck))),
                mutated.players[1],
            ),
        )
        self.assertEqual(observe_public(s), observe_public(mutated_both))

        # After REDRAW finishes, starting_seat is revealed.
        s = submit(s, SubmitRedraw(0, ())).state
        s = submit(s, SubmitRedraw(1, ())).state
        self.assertEqual(observe(s, 0).starting_seat, s.starting_seat)
        self.assertEqual(observe_public(s).starting_seat, s.starting_seat)

    def test_observe_does_not_leak_unrevealed_deck_composition_via_catalog(self):
        own_deck = singleton_deck("own")
        secret_deck = singleton_deck("secret")
        s = create_match((own_deck, secret_deck), seed=12)

        obs0_ids = {cid for cid, _ in observe(s, 0).card_catalog}
        pub_ids = {cid for cid, _ in observe_public(s).card_catalog}
        self.assertEqual(pub_ids, set())
        self.assertTrue(obs0_ids.issubset({c.card_id for c in s.players[0].hand}))
        self.assertFalse(any(cid.startswith("secret-") for cid in obs0_ids))
        self.assertFalse(any(cid.startswith("secret-") for cid in pub_ids))

    def test_interrupted_combat_replay_detects_tampered_pending_combat(self):
        c0 = CardDef("zero", cost=0, attack=2, max_health=3)
        decks = (
            DeckSpec("d0", (c0,) * 40, allow_repeats=True),
            DeckSpec("d1", (c0,) * 40, allow_repeats=True),
        )
        state = create_match(decks, seed=7)
        cmds = []

        def apply(cmd):
            nonlocal state
            cmds.append(cmd)
            state = submit(state, cmd).state

        apply(SubmitRedraw(0, ()))
        apply(SubmitRedraw(1, ()))
        starter = state.starting_seat
        other = 1 - starter

        # Starter summons 2 zero-cost creatures on turn 1, passes; other summons 1 on turn 2, passes.
        apply(SummonCard(starter, 0))
        apply(SummonCard(starter, 0))
        apply(PassPhase(starter))
        apply(SummonCard(other, 0))
        apply(PassPhase(other))

        # Turn 3: starter enters COMBAT_ATTACK with 2 eligible creatures and declares only the first.
        apply(PassPhase(starter))
        atk_opts = legal_decisions(state, starter).eligible_attackers
        self.assertEqual(len(atk_opts), 2)
        apply(DeclareAttacks(starter, (AttackDeclaration(atk_opts[0].attacker_id),)))
        self.assertEqual(state.phase, "COMBAT_BLOCK")

        replay = build_match_replay(decks, 7, cmds, state)
        verify_match_replay(replay)

        # Tamper final DeclareAttacks to attack with the other starter creature instead.
        tampered = copy.deepcopy(replay)
        tampered["commands"][-1]["declarations"][0]["attacker_id"] = atk_opts[1].attacker_id
        with self.assertRaises(MatchError):
            verify_match_replay(tampered)

    def test_legal_decisions_across_all_phases(self):
        c1 = CardDef("c1", cost=1, attack=2, max_health=2)
        c3 = CardDef("c3", cost=3, attack=4, max_health=4)
        d0 = DeckSpec("d0", (c1,) * 20 + (c3,) * 20, allow_repeats=True)
        d1 = DeckSpec("d1", (c1,) * 40, allow_repeats=True)
        s = create_match((d0, d1), seed=7)

        # REDRAW: seat 0 acts, seat 1 cannot act
        d_s0 = legal_decisions(s, 0)
        d_s1 = legal_decisions(s, 1)
        self.assertTrue(d_s0.can_act)
        self.assertEqual(d_s0.redraw_hand_indices, (0, 1, 2, 3, 4))
        self.assertFalse(d_s1.can_act)
        self.assertTrue(d_s1.can_concede)

        s = submit(s, SubmitRedraw(0, (0,))).state
        s = submit(s, SubmitRedraw(1, ())).state

        # MAIN1: only cards costing <= resources_available are summonable
        active = s.active_seat
        spec = legal_decisions(s, active)
        self.assertTrue(spec.can_act)
        self.assertTrue(spec.can_pass)
        catalog = dict(s.card_catalog)
        for idx in spec.summonable_hand_indices:
            self.assertLessEqual(catalog[s.players[active].hand[idx].card_id].cost, s.players[active].resources_available)
        if spec.summonable_hand_indices:
            s = submit(s, SummonCard(active, spec.summonable_hand_indices[0])).state

        # COMBAT_ATTACK -> COMBAT_BLOCK -> COMBAT_ORDER_BLOCKERS
        opp = 1 - active
        a_id, b1_id, b2_id = "b90-a", "b91-b1", "b92-b2"
        s = replace(
            s,
            battlefield=(
                BattlefieldCreature(Creature(a_id, s.players[active].player_id, 5, 5, 5), "c3", active),
                BattlefieldCreature(Creature(b1_id, s.players[opp].player_id, 1, 2, 2), "c1", opp),
                BattlefieldCreature(Creature(b2_id, s.players[opp].player_id, 1, 2, 2), "c1", opp),
            ),
        )
        s = submit(s, PassPhase(active)).state
        atk_spec = legal_decisions(s, active)
        self.assertEqual(atk_spec.phase, "COMBAT_ATTACK")
        self.assertEqual(len(atk_spec.eligible_attackers), 1)
        self.assertEqual(atk_spec.eligible_attackers[0].attacker_id, a_id)

        s = submit(s, DeclareAttacks(active, (AttackDeclaration(a_id),))).state
        blk_spec = legal_decisions(s, opp)
        self.assertEqual(blk_spec.phase, "COMBAT_BLOCK")
        self.assertEqual({b.blocker_id for b in blk_spec.block_options}, {b1_id, b2_id})

        s = submit(s, DeclareBlocks(opp, ((b1_id, a_id), (b2_id, a_id)))).state
        ord_spec = legal_decisions(s, active)
        self.assertEqual(ord_spec.phase, "COMBAT_ORDER_BLOCKERS")
        self.assertEqual(ord_spec.blocker_order_groups, ((a_id, (b1_id, b2_id)),))

        s = submit(s, OrderBlockers(active, ((a_id, (b2_id, b1_id)),))).state
        self.assertEqual(s.phase, "MAIN2")

        # TERMINAL: neither seat can act or concede
        s = submit(s, Concede(opp)).state
        self.assertFalse(legal_decisions(s, 0).can_act)
        self.assertFalse(legal_decisions(s, 0).can_concede)
        self.assertFalse(legal_decisions(s, 1).can_act)

    def test_match_replay_round_trip_and_tamper_detection(self):
        c1 = CardDef("c1", cost=1, attack=5, max_health=2, keywords=("breakthrough",))
        decks = (
            DeckSpec("aggro-0", (c1,) * 40, allow_repeats=True),
            DeckSpec("aggro-1", (c1,) * 40, allow_repeats=True),
        )
        seed = 2026
        state = create_match(decks, seed=seed)
        commands = []

        def apply(cmd):
            nonlocal state
            commands.append(cmd)
            state = submit(state, cmd).state

        apply(SubmitRedraw(0, (0, 1)))
        apply(SubmitRedraw(1, ()))

        # Drive a real match to completion using only legal_decisions!
        for _ in range(200):
            if state.phase == "TERMINAL":
                break
            seat = state.acting_seat
            spec = legal_decisions(state, seat)
            if state.phase in ("MAIN1", "MAIN2"):
                if spec.summonable_hand_indices:
                    apply(SummonCard(seat, spec.summonable_hand_indices[0]))
                else:
                    apply(PassPhase(seat))
            elif state.phase == "COMBAT_ATTACK":
                decls = tuple(AttackDeclaration(a.attacker_id) for a in spec.eligible_attackers)
                apply(DeclareAttacks(seat, decls))
            elif state.phase == "COMBAT_BLOCK":
                apply(DeclareBlocks(seat, ()))
            elif state.phase == "END_DISCARD":
                apply(DiscardCards(seat, spec.discard_hand_indices[: spec.discard_required_count]))

        self.assertEqual(state.phase, "TERMINAL")
        self.assertEqual(state.outcome.status, "win")

        replay = build_match_replay(decks, seed, commands, state)
        wire = json.loads(json.dumps(replay))
        verified = verify_match_replay(wire)
        self.assertEqual(state_hash(verified), state_hash(state))

        # Tamper checks: every critical field must fail closed.
        for mutate in (
            lambda r: r.update({"seed": r["seed"] + 1}),
            lambda r: r["outcome"].update({"winner_seat": 1 - r["outcome"]["winner_seat"]}),
            lambda r: r.update({"final_state_hash": "0" * 64}),
            lambda r: r.update({"content_hash": "0" * 64}),
            lambda r: r.update({"turn_number": r["turn_number"] + 1}),
            lambda r: r.update({"schema_version": 999}),
            lambda r: r["commands"].pop(),
        ):
            bad = copy.deepcopy(wire)
            mutate(bad)
            with self.assertRaises(MatchError):
                verify_match_replay(bad)


if __name__ == "__main__":
    unittest.main()
