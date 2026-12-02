import os
import tkinter as tk
import unittest
from tkinter import ttk

from crucible_play.desktop import PlayWindow
from crucible_play.session import HarnessSession


def descendants(widget):
    return [item for child in widget.winfo_children() for item in [child, *descendants(child)]]


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Tk requires a display')
class MatchGuideTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.session = HarnessSession(seed=b'match-guide-test-seed-123456')
        self.app = PlayWindow(self.root, self.session)

    def tearDown(self):
        self.root.destroy()

    def button(self, label):
        return next(
            widget for widget in descendants(self.root)
            if isinstance(widget, ttk.Button) and widget.cget('text') == label
        )

    def control(self, label):
        return next(
            widget for widget in descendants(self.root)
            if isinstance(widget, (ttk.Button, ttk.Checkbutton)) and widget.cget('text') == label
        )

    def start_match(self, player_ids=('P1', 'P2')):
        for actor in player_ids:
            view = self.session.view(actor)
            self.session.choose_deck(actor, 'core-gold', expected_revision=view['revision'])
            view = self.session.view(actor)
            self.session.ready(actor, True, expected_revision=view['revision'])
        view = self.session.view()
        self.session.start(player_ids[0], expected_revision=view['revision'])
        for actor in player_ids:
            view = self.session.view(actor)
            self.session.redraw(actor, (), expected_revision=view['revision'])
        for _ in range(8):
            view = self.session.view()
            if view['turn']['phase'] in ('MainBefore', 'MainAfter'):
                return
            actor = view['priority']['holder']
            self.session.send(actor, {'kind': 'pass', 'args': {}, 'expected_revision': view['revision']})

    def open_match(self, player_ids=('P1', 'P2')):
        for actor in player_ids:
            view = self.session.view(actor)
            self.session.choose_deck(actor, 'core-gold', expected_revision=view['revision'])
            view = self.session.view(actor)
            self.session.ready(actor, True, expected_revision=view['revision'])
        view = self.session.view()
        self.session.start(player_ids[0], expected_revision=view['revision'])

    def test_setup_guide_is_visible_and_navigation_does_not_change_match(self):
        toggle = next(
            widget for widget in descendants(self.root)
            if isinstance(widget, ttk.Checkbutton) and widget.cget('text') == 'Match guide'
        )
        toggle.invoke()

        guide = next(
            widget for widget in descendants(self.root)
            if isinstance(widget, ttk.LabelFrame) and widget.cget('text') == 'Match guide'
        )
        self.assertTrue(guide.winfo_manager())
        content = next(
            self.root.getvar(widget.cget('textvariable'))
            for widget in descendants(guide)
            if isinstance(widget, ttk.Label) and widget.cget('textvariable')
        )
        self.assertIn('1 / Setup', content)

        before = self.session.view()
        self.button('Go to this step').invoke()
        self.assertEqual(self.session.view(), before)

    def test_opening_guide_routes_to_the_real_private_choice_without_locking_it(self):
        self.open_match()
        self.app.render()
        self.app.seat('P1')
        self.app.unlock()
        self.assertIn('2 / Opening hand', self.app.guide_text.get())
        lock = self.button('Lock opening choice')
        before = self.session.view('P1')
        self.root.geometry('950x700')
        self.root.deiconify()
        self.root.update()
        table = next(widget for widget in descendants(self.app.body) if isinstance(widget, tk.Canvas))
        self.assertGreater(table.winfo_width(), self.app.body.winfo_width() * 0.9)
        self.root.focus_force()
        self.button('Go to this step').invoke()
        self.root.update()
        self.assertIs(self.root.focus_get(), lock)
        self.assertEqual(self.session.view('P1'), before)

    def test_guide_routes_for_effects_waiting_cleanup_pause_and_results(self):
        from copy import deepcopy

        self.start_match()
        actor = self.session.view()['turn']['active_player']
        self.app.seat(actor)
        self.app.unlock()
        base = self.session.view(actor)
        scenarios = (
            ('Resolve effects', {'chain': [{'effect_id': 1, 'controller': actor, 'steps': [], 'resolving': False}]}),
            ('Waiting for another seat', {'priority': {'holder': 'other-seat', 'status': 'priority', 'passes': []}}),
            ('5 / End and cleanup', {
                'turn': {**base['turn'], 'phase': 'End'},
                'priority': {'holder': actor, 'status': 'priority', 'passes': []},
            }),
            ('Paused game', {'paused': True}),
            ('Match complete', {'result': {'kind': 'winner', 'winner': actor}}),
        )
        for expected_title, changes in scenarios:
            with self.subTest(expected_title=expected_title):
                view = deepcopy(base)
                view.update(changes)
                self.app.update_guide(view)
                self.assertIn(expected_title, self.app.guide_text.get())

    def test_main_guide_step_focuses_the_hand_section_without_playing(self):
        self.start_match()
        self.app.render()
        active = self.session.view()['turn']['active_player']
        self.app.seat(active)
        self.app.unlock()
        toggle = next(
            widget for widget in descendants(self.root)
            if isinstance(widget, ttk.Checkbutton) and widget.cget('text') == 'Match guide'
        )
        toggle.invoke()
        self.assertIn('3 / Main phase', self.app.guide_text.get())

        hand = next(
            widget for widget in descendants(self.root)
            if isinstance(widget, ttk.LabelFrame) and widget.cget('text') == 'Your hand and actions'
        )
        self.root.deiconify()
        self.root.update_idletasks()
        before = self.session.view(active)
        self.button('Go to this step').invoke()
        self.root.update_idletasks()
        focused = self.root.focus_get()
        while focused is not None and focused is not hand:
            focused = focused.master
        self.assertIs(focused, hand)
        self.assertEqual(self.session.view(active), before)

    def test_combat_guide_navigates_to_public_attacks_without_acting(self):
        self.start_match()
        actor = self.session.view()['turn']['active_player']
        self.app.seat(actor)
        self.app.unlock()
        view = self.session.view(actor)
        view['turn']['phase'] = 'Combat'
        view['turn']['active_player'] = actor
        view['priority'] = {'holder': actor, 'status': 'priority', 'passes': []}
        view['battlefield'] = [{
            'instance_id': 'attacker', 'definition_key': 'unit-01', 'kind': 'creature',
            'cost': 1, 'controller': actor, 'owner': actor,
            'creature': {'attack': 2, 'health': 3, 'max_health': 3,
                         'exhausted': False, 'attack_eligible': True,
                         'attack_used': True, 'keywords': [], 'shields': []},
        }]
        view['combat'] = {
            'stage': 'attack_responses',
            'attacks': (('attacker', 'P2' if actor == 'P1' else 'P1', None),),
            'blockers': (),
        }
        before = self.session.view(actor)
        self.app.render_match(view)
        self.app.update_guide(view)
        self.assertIn('4 / Combat responses', self.app.guide_text.get())
        self.app.follow_guide()
        self.assertEqual(self.app._match_focus, (actor, 'combat'))
        self.assertEqual(self.session.view(actor), before)

    def test_four_player_setup_controls_collapse_at_minimum_window(self):
        self.root.destroy()
        self.root = tk.Tk()
        self.root.withdraw()
        self.session = HarnessSession(('One', 'Two', 'Three', 'Four'), seed=b'match-guide-test-seed-123456')
        self.app = PlayWindow(self.root, self.session)
        players = ('P1', 'P2', 'P3', 'P4')
        self.start_match(players)
        self.app.render()
        self.root.geometry('950x700')
        self.root.deiconify()
        self.root.update()

        setup_toggle = self.control('Session setup')
        self.assertTrue(setup_toggle.winfo_manager())
        self.assertTrue(self.button('Save game...').winfo_manager())
        self.assertTrue(self.button('Hide private hand / public view').winfo_manager())
        before = self.session.view()
        table = next(widget for widget in descendants(self.app.body) if isinstance(widget, tk.Canvas))
        collapsed_height = table.winfo_height()
        setup_toggle.invoke()
        self.root.update_idletasks()
        expanded_height = table.winfo_height()
        self.assertGreater(collapsed_height, expanded_height)
        self.assertEqual(self.session.view(), before)
        self.assertLessEqual(self.root.winfo_width(), 950)
        self.assertGreater(table.winfo_width(), self.app.body.winfo_width() * 0.9)

    def test_guide_handoff_does_not_show_previous_seat_hand(self):
        self.start_match()
        self.app.render()
        active = self.session.view()['turn']['active_player']
        other = next(player for player in self.session.view()['players'] if player['player_id'] != active)
        self.app.seat(active)
        self.app.unlock()
        private_cards = {
            'Card …' + card['instance_id'][-6:]
            for card in self.session.view(active)['you']['hand']
        }
        self.assertTrue(private_cards)

        self.app.hide()
        self.app.seat(other['player_id'])
        self.assertIn('Seat handoff', self.app.guide_text.get())
        visible_text = ' '.join(
            widget.cget('text') for widget in descendants(self.root)
            if isinstance(widget, ttk.Label) and widget.cget('text')
        )
        self.assertFalse(any(private_id in visible_text for private_id in private_cards))
        current_list_items = {
            value
            for widget in descendants(self.root)
            if isinstance(widget, tk.Listbox)
            for value in widget.get(0, 'end')
        }
        self.assertFalse(private_cards.intersection(current_list_items))
        self.assertIn('turn', self.session.view())


if __name__ == '__main__':
    unittest.main()
