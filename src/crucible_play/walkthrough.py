"""Contextual Match guidance and focus helpers for the desktop client."""
import tkinter as tk
from tkinter import ttk


def guidance(view, actor=None, pending=None):
    """Return a public guide title, instruction, and optional Match section."""
    if pending:
        return (
            'Seat handoff',
            f'Pass to {pending}. Acknowledge the seat before any private choices appear.',
            None,
        )
    if view.get('paused'):
        return 'Paused game', 'Resume the saved game when ready. Hands still require seat acknowledgement.', None
    if view.get('result'):
        return 'Match complete', 'Read the result and public history. Open Session setup, then use New lobby for another match.', 'history'
    if view.get('phase') == 'lobby':
        return (
            '1 / Setup',
            'Choose your seat, apply a deck and reserve identity, then Ready. '
            'The host deals after every seat is ready.',
            None,
        )
    if view.get('phase') == 'opening':
        return '2 / Opening hand', 'Acknowledge your seat. Mark replacements or leave all unmarked to keep them. Lock once; wait for all Players.', 'hand'

    own = view.get('you')
    if not own:
        return 'Public table', 'Choose a Player seat and acknowledge the handoff to see that Player’s hand. Public history stays available.', 'history'
    if own.get('choice'):
        kind = own['choice']['kind']
        if kind == 'blockers' and own['choice'].get('locked'):
            return 'Blockers locked', 'Your choice is locked. Hide your hand before passing to another defender; assignments reveal when all defenders finish.', 'choice'
        details = {
            'refill': 'Review the life cost and turn penalty. Paying finishes the draw; declining causes Elimination.',
            'effect_discard': 'Mark the required hand cards, then confirm to finish the current effect.',
            'end_discard': 'Mark the exact required number of cards, then confirm cleanup.',
            'blockers': 'Assign your blockers privately and lock the whole choice. Unassigned Creatures do not block.',
            'combat_order': 'Move named recipients into damage order, top first, then confirm.',
            'trigger_order': 'Arrange triggers; the bottom effect resolves first. Confirm even an empty group.',
            'optional_trigger': 'Read the effect, then explicitly Use or Skip it.',
        }
        return 'Required choice', details.get(kind, 'Finish the highlighted choice before play continues.'), 'choice'
    if view.get('chain'):
        return 'Resolve effects', 'Review pending effects. Respond when you hold priority, or Pass to let play continue.', 'effects'

    turn = view['turn']
    priority = view.get('priority')
    combat = view.get('combat')
    if (
        turn['phase'] == 'Combat'
        and combat is None
        and priority
        and priority['status'] == 'closed'
        and turn['active_player'] == actor
    ):
        return '4 / Combat', 'Use the attack controls under Your hand and actions to choose targets for eligible Creatures. Confirm the complete attack, including no attacks.', 'hand'
    if priority and priority['holder'] != actor:
        return 'Waiting for another seat', 'Follow the priority message. Computer seats act automatically; acknowledge a human seat before choices.', 'battlefield'
    if turn['phase'] == 'Combat' and combat and combat['stage'] in ('attack_responses', 'final_responses'):
        detail = 'This is the final response window before combat damage.' if combat['stage'] == 'final_responses' else 'Attacks are declared. Respond when you hold priority, or Pass to continue to blocking.'
        return '4 / Combat responses', detail + ' Inspect public attacks and any revealed blockers.', 'combat'
    if turn['phase'] in ('MainBefore', 'MainAfter') and turn['active_player'] == actor:
        return '3 / Main phase', 'Inspect a hand card or Leader action. Review exact payment and target, then confirm or cancel. Pass or End turn when ready.', 'hand'
    if turn['phase'] == 'End':
        return '5 / End and cleanup', 'Resolve any End choices. Pass when prompted; the next turn begins through the normal engine flow.', 'effects'
    return 'Follow priority', 'Read the turn and priority messages. Pass to continue or choose an available response; the guide never makes a move.', 'battlefield'


def focus_first(container):
    """Focus the first enabled control, or make the section a Tab landmark."""
    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)

    focusable = (ttk.Button, ttk.Checkbutton, ttk.Radiobutton, ttk.Combobox, ttk.Spinbox, tk.Listbox)
    for widget in descendants(container):
        if isinstance(widget, focusable) and str(widget.cget('state')) != 'disabled':
            widget.focus_set()
            return widget

    container.configure(takefocus=True)
    container.focus_set()
    return container
