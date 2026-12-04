import copy
from dataclasses import replace
import os
import tkinter as tk
import unittest

from crucible_content.practice import discard_draw_pack
from crucible_core.match import (
    Creature,
    DrawPlayer,
    MatchObject,
    MatchPlayer,
    RefillPolicy,
    new_match,
)
from crucible_core.views import project_match
from crucible_play.hint import DISCLAIMER, format_hint_text, suggest_hint
from crucible_play.session import HarnessSession
from test_persistence import cmd, passes, prepared, ready, state


class HintLogicTests(unittest.TestCase):
    def test_suggest_hint_returns_none_when_unavailable(self):
        s = prepared()
        actor = s.view()['priority']['holder']
        view = s.view(actor)

        # Public / unacknowledged view
        self.assertIsNone(suggest_hint(s.view(None)))
        # Lobby / opening phase
        lobby_session = HarnessSession(seed=b'hint-lobby-test-seed-1234')
        self.assertIsNone(suggest_hint(lobby_session.view('P1')))
        # Paused
        paused_view = {**view, 'paused': True}
        self.assertIsNone(suggest_hint(paused_view))
        # Finished
        finished_view = {**view, 'result': {'kind': 'win', 'winner': actor}}
        self.assertIsNone(suggest_hint(finished_view))
        # Waiting on another seat
        other = next(p['player_id'] for p in view['players'] if p['player_id'] != actor)
        self.assertIsNone(suggest_hint(s.view(other)))
        self.assertIn('unavailable', format_hint_text(None).casefold())

    def test_suggest_hint_main_phase_and_response_window_do_not_mutate_view(self):
        s = prepared()
        m = s._lobby.match
        actor = m.turn.active_player
        # Advance to MainBefore with resources so a real play or pass hint is produced
        state(
            s,
            turn=replace(m.turn, phase='MainBefore'),
            players=tuple(
                replace(p, resources=replace(p.resources, available=6))
                if p.cards.player_id == actor else p
                for p in m.players
            ),
        )
        view = s.view(actor)
        snapshot = copy.deepcopy(view)
        hint = suggest_hint(view)
        self.assertEqual(view, snapshot)
        self.assertIsNotNone(hint)
        self.assertEqual(hint['disclaimer'], DISCLAIMER)
        self.assertTrue(hint['summary'])
        self.assertTrue(hint['reason'])
        formatted = format_hint_text(hint)
        self.assertIn('no best-move promise', formatted)
        self.assertIn('Why:', formatted)

        # Response window on chain (play an action/creature, then inspect opponent's hint)
        playable = next(
            (c for c in view['you']['hand'] if c['cost'] <= 6 and not c.get('target_kind')),
            None,
        )
        self.assertIsNotNone(playable)
        cmd(s, actor, 'play_card', card_id=playable['instance_id'], payment={'ordinary': playable['cost'], 'token_ids': []})
        responder = s.view()['priority']['holder']
        resp_view = s.view(responder)
        resp_hint = suggest_hint(resp_view)
        self.assertIsNotNone(resp_hint)
        self.assertIn('Chain', resp_hint['summary'] + ' ' + resp_hint['reason'])

    def test_suggest_hint_combat_attack_and_block(self):
        players = (
            MatchPlayer(DrawPlayer('A', 30, ('a1', 'a2'), ())),
            MatchPlayer(DrawPlayer('B', 30, ('b1', 'b2'), ())),
        )
        objects = (
            MatchObject('atk1', 'A', 'A', 'creature', Creature('atk1', 'A', 4, 4, 4, attack_eligible=True)),
            MatchObject('blk1', 'B', 'B', 'creature', Creature('blk1', 'B', 3, 5, 5, attack_eligible=True)),
        )
        m = new_match(players, objects, (), RefillPolicy(20, 1), active_player='A', phase='Combat')
        # Close pre-combat priority so A declares attacks
        from crucible_core.commands import route_command
        for seat in ('A', 'B'):
            m = route_command(m, seat, {'kind': 'pass', 'expected_revision': m.revision, 'args': {}})
        atk_hint = suggest_hint(project_match(m, 'A'))
        self.assertIsNotNone(atk_hint)
        self.assertEqual(atk_hint['kind'], 'declare_attacks')
        self.assertIn('Exhausted', atk_hint['reason'])

        # Declare attack and advance to blocker lock
        m = route_command(
            m,
            'A',
            {'kind': 'declare_attacks', 'expected_revision': m.revision, 'args': {'attacks': [{'attacker_id': 'atk1', 'target_player': 'B'}]}},
        )
        for seat in ('A', 'B'):
            m = route_command(m, seat, {'kind': 'pass', 'expected_revision': m.revision, 'args': {}})
        blk_hint = suggest_hint(project_match(m, 'B'))
        self.assertIsNotNone(blk_hint)
        self.assertEqual(blk_hint['kind'], 'lock_blockers')

    def test_suggest_hint_required_effect_discard_and_refill(self):
        pack = discard_draw_pack()
        s = ready(HarnessSession(pack=pack, seed=b'hint-discard-refill-seed-1234'))
        s.start('P1', expected_revision=s.view()['revision'])
        for p in s.view()['players']:
            s.redraw(p['player_id'], (), expected_revision=s.view()['revision'])
        m = s._lobby.match
        actor = m.turn.active_player
        card = next(c for c in m.card_instances if c.owner == actor and c.definition_key == 'proposal-scrapyard-insight')
        p = next(p for p in m.players if p.cards.player_id == actor)
        all_cards = p.cards.deck + p.cards.hand
        fodder = next(i for i in all_cards if i != card.instance_id)
        remaining = tuple(i for i in all_cards if i not in (card.instance_id, fodder))
        state(
            s,
            turn=replace(m.turn, phase='MainBefore'),
            players=tuple(
                replace(
                    pl,
                    cards=replace(pl.cards, hand=(card.instance_id, fodder), deck=remaining[:1], discard=remaining[1:]),
                    resources=replace(pl.resources, available=2),
                )
                if pl.cards.player_id == actor else pl
                for pl in m.players
            ),
        )
        cmd(s, actor, 'play_card', card_id=card.instance_id, payment={'ordinary': 2, 'token_ids': []})
        passes(s)

        discard_hint = suggest_hint(s.view(actor))
        self.assertIsNotNone(discard_hint)
        self.assertEqual(discard_hint['kind'], 'effect_discard')
        self.assertIn('Discard', discard_hint['summary'])

        # Execute the discard so the draw pauses on required refill
        req_id = s.view(actor)['you']['choice']['request_id']
        cmd(s, actor, 'effect_discard', card_id=fodder, request_id=req_id)
        refill_hint = suggest_hint(s.view(actor))
        self.assertIsNotNone(refill_hint)
        self.assertEqual(refill_hint['kind'], 'refill')
        self.assertIn('Elimination', refill_hint['reason'])


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Tk display required')
class HintDesktopTests(unittest.TestCase):
    def test_hint_button_is_read_only_and_clears_on_hide_seat_change_and_refresh(self):
        from crucible_play.desktop import PlayWindow

        s = prepared()
        actor = s.view()['priority']['holder']
        other = next(p['player_id'] for p in s.view()['players'] if p['player_id'] != actor)

        root = tk.Tk()
        root.withdraw()
        try:
            app = PlayWindow(root, s)
            app.seat(actor)
            app.unlock()
            root.update()

            before_lobby = s._lobby
            before_rev = s.view(actor)['revision']
            self.assertEqual(app.hint_var.get(), '')
            self.assertEqual(str(app._hint_button['state']), 'normal')

            # Clicking Hint displays a suggestion without mutating state or opening dialogs
            app._hint_button.invoke()
            root.update()
            self.assertIn('Hint (optional — no best-move promise):', app.hint_var.get())
            self.assertIn('Why:', app.hint_var.get())
            self.assertEqual(s._lobby, before_lobby)
            self.assertEqual(s.view(actor)['revision'], before_rev)
            self.assertFalse(any(isinstance(w, tk.Toplevel) for w in root.winfo_children()))

            # Hide immediately clears private hint text
            app.hide()
            root.update()
            self.assertEqual(app.hint_var.get(), '')

            # Re-unlock, request hint, then seat switch immediately clears hint
            app.seat(actor)
            app.unlock()
            app._hint_button.invoke()
            self.assertTrue(app.hint_var.get())
            app.seat(other)
            root.update()
            self.assertEqual(app.hint_var.get(), '')

            # Refresh clears hint, and paused match disables Hint button
            app.unlock()
            s.paused = True
            app.render()
            root.update()
            self.assertEqual(app.hint_var.get(), '')
            self.assertEqual(str(app._hint_button['state']), 'disabled')
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
