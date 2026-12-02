import unittest
from dataclasses import replace

from crucible_content import load_deck_from_dict, load_profiles, load_starter_decks
from crucible_core import (
    MatchError, create_match, legal_decisions, observe, submit,
    verify_match_replay,
)
from crucible_sim.match_driver import run_match
from crucible_sim.policies import POLICIES, get_policy


class DeckAndPolicyTests(unittest.TestCase):
    def test_starter_decks_load_and_validate_fail_closed(self):
        profiles = load_profiles()
        self.assertEqual(len(profiles), 9)

        decks = load_starter_decks()
        self.assertEqual(set(decks.keys()), {"aggro-curve", "balanced-curve", "defense-curve"})
        for deck in decks.values():
            self.assertEqual(len(deck.cards), 40)
            self.assertTrue(deck.allow_repeats)

        # allow_repeats without explicit assumption flag must reject
        with self.assertRaises(MatchError):
            load_deck_from_dict({
                "deck_id": "missing-flag",
                "allow_repeats": True,
                "entries": [{"profile_id": "c1-aggro", "count": 40}],
            }, profiles=profiles)

        # Singleton deck rejects duplicates
        with self.assertRaises(MatchError):
            load_deck_from_dict({
                "deck_id": "bad-singleton",
                "allow_repeats": False,
                "entries": [{"profile_id": "c1-aggro", "count": 40}],
            }, profiles=profiles)

        # Valid 40-card singleton deck passes
        singleton = load_deck_from_dict({
            "deck_id": "valid-singleton",
            "allow_repeats": False,
            "cards": [
                {"card_id": f"s-{i:02d}", "cost": (i % 3) + 1, "attack": 2, "max_health": 2}
                for i in range(40)
            ],
        })
        self.assertEqual(len(singleton.cards), 40)
        self.assertFalse(singleton.allow_repeats)

        # Unknown profile rejects
        with self.assertRaises(MatchError):
            load_deck_from_dict({
                "deck_id": "bad-profile",
                "allow_repeats": True,
                "assumption": "test-deck-repeats",
                "entries": [{"profile_id": "nonexistent", "count": 40}],
            }, profiles=profiles)

    def test_all_policies_run_deterministically_and_verify_replays(self):
        decks = load_starter_decks()
        pair = (decks["aggro-curve"], decks["defense-curve"])

        for p0, p1 in (
            ("random-legal", "random-legal"),
            ("greedy-tempo", "defensive-value"),
            ("defensive-value", "greedy-tempo"),
        ):
            r1 = run_match(pair, (p0, p1), seed=1234, turn_limit=60)
            r2 = run_match(pair, (p0, p1), seed=1234, turn_limit=60)
            self.assertEqual(r1.outcome_status, r2.outcome_status)
            self.assertEqual(r1.winner_seat, r2.winner_seat)
            self.assertEqual(r1.reason, r2.reason)
            self.assertEqual(r1.final_state_hash, r2.final_state_hash)
            self.assertEqual(r1.replay["commands"], r2.replay["commands"])
            self.assertEqual(r1.deck_assumptions, ("test-deck-repeats",))
            verify_match_replay(r1.replay)

        with self.assertRaises(ValueError):
            get_policy("not-a-policy")

    def test_turn_limit_records_draw_turn_limit_and_verifies_replay(self):
        decks = load_starter_decks()
        res = run_match(
            (decks["defense-curve"], decks["defense-curve"]),
            ("defensive-value", "defensive-value"),
            seed=99,
            turn_limit=2,
        )
        self.assertEqual(res.outcome_status, "draw")
        self.assertIsNone(res.winner_seat)
        self.assertEqual(res.reason, "turn-limit")
        verify_match_replay(res.replay)

    def test_policies_invariant_to_opponent_hidden_hand_and_deck_order(self):
        decks = load_starter_decks()
        s = create_match((decks["aggro-curve"], decks["balanced-curve"]), seed=55)

        # Check every policy at REDRAW and MAIN1 with mutated opponent hidden zones.
        for name, policy_fn in POLICIES.items():
            seat = s.acting_seat
            opp = 1 - seat
            opp_p = s.players[opp]
            mutated = replace(
                s,
                players=(
                    replace(opp_p, hand=tuple(reversed(opp_p.hand)), deck=tuple(reversed(opp_p.deck)))
                    if opp == 0 else s.players[0],
                    replace(opp_p, hand=tuple(reversed(opp_p.hand)), deck=tuple(reversed(opp_p.deck)))
                    if opp == 1 else s.players[1],
                ),
            )
            cmd_orig, rng_orig = policy_fn(observe(s, seat), legal_decisions(s, seat), 777)
            cmd_mut, rng_mut = policy_fn(observe(mutated, seat), legal_decisions(mutated, seat), 777)
            self.assertEqual(cmd_orig, cmd_mut, f"policy {name} leaked hidden info")
            self.assertEqual(rng_orig, rng_mut)

        # Advance past redraw and check MAIN1 as well
        s_main = submit(s, POLICIES["greedy-tempo"](observe(s, 0), legal_decisions(s, 0), 1)[0]).state
        s_main = submit(s_main, POLICIES["greedy-tempo"](observe(s_main, 1), legal_decisions(s_main, 1), 1)[0]).state
        seat = s_main.acting_seat
        opp = 1 - seat
        opp_p = s_main.players[opp]
        mutated_main = replace(
            s_main,
            players=(
                replace(opp_p, hand=tuple(reversed(opp_p.hand)), deck=tuple(reversed(opp_p.deck)))
                if opp == 0 else s_main.players[0],
                replace(opp_p, hand=tuple(reversed(opp_p.hand)), deck=tuple(reversed(opp_p.deck)))
                if opp == 1 else s_main.players[1],
            ),
        )
        for name, policy_fn in POLICIES.items():
            cmd_orig, _ = policy_fn(observe(s_main, seat), legal_decisions(s_main, seat), 888)
            cmd_mut, _ = policy_fn(observe(mutated_main, seat), legal_decisions(mutated_main, seat), 888)
            self.assertEqual(cmd_orig, cmd_mut, f"policy {name} leaked hidden info in MAIN1")


if __name__ == "__main__":
    unittest.main()
