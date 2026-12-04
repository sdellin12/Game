"""On-demand private hint helper for the local play harness.

Operates strictly on the acknowledged viewer's permitted projection (`player_view`).
Never reads hidden opponent hands, deck order, or private engine state, and never
mutates game state or selects controls automatically.
"""
from .opponent import choose_move

DISCLAIMER = 'Optional suggestion (no best-move promise). Select and confirm any move yourself.'


def _card_name(view, instance_id):
    own = view.get('you') or {}
    for card in own.get('hand', ()):
        if card.get('instance_id') == instance_id:
            return card.get('name') or card.get('definition_key') or instance_id
    for obj in view.get('battlefield', ()):
        if obj.get('instance_id') == instance_id:
            return obj.get('name') or obj.get('definition_key') or instance_id
    for player in view.get('players', ()):
        for card in player.get('discard', ()):
            if card.get('instance_id') == instance_id:
                return card.get('name') or card.get('definition_key') or instance_id
    for leader in view.get('leaders', ()):
        if leader.get('instance_id') == instance_id:
            return leader.get('name') or leader.get('definition_key') or instance_id
    return instance_id


def _target_name(view, target):
    if target is None:
        return None
    if isinstance(target, int):
        for effect in view.get('chain', ()):
            if effect.get('effect_id') == target:
                return f"{effect.get('label', effect.get('effect_key', 'effect'))} (#{target})"
        return f'Chain effect #{target}'
    for player in view.get('players', ()):
        if player.get('player_id') == target:
            return target
    return _card_name(view, target)


def _payment_text(payment):
    if not isinstance(payment, dict):
        return ''
    ordinary = payment.get('ordinary', 0)
    tokens = payment.get('token_ids') or ()
    parts = []
    if ordinary:
        parts.append(f'{ordinary} Resources')
    if tokens:
        label = 'Stored Resource Token' if len(tokens) == 1 else 'Stored Resource Tokens'
        parts.append(f'{len(tokens)} {label}')
    return ' + '.join(parts) if parts else '0 Resources'


def _describe_move(view, kind, args):
    own = view['you']
    actor = own['player_id']
    turn = view['turn']

    if kind == 'play_card':
        card = next((c for c in own.get('hand', ()) if c.get('instance_id') == args.get('card_id')), None)
        name = _card_name(view, args.get('card_id', ''))
        target = _target_name(view, args.get('target'))
        pay = _payment_text(args.get('payment'))
        target_clause = f' targeting {target}' if target else ''
        summary = f'Play {name}{target_clause} ({pay}).'
        card_kind = card.get('kind') if isinstance(card, dict) else None
        if card_kind == 'reaction':
            reason = 'Plays a Reaction during the response window to answer the Chain or combat.'
        elif card_kind == 'creature':
            reason = 'Adds a Creature to your battlefield while spending available Resources.'
        elif card_kind == 'permanent':
            reason = 'Develops ongoing board value or Resource capacity during your Main phase.'
        else:
            reason = 'Uses available Resources for an immediate effect during your Main phase.'
        return summary, reason

    if kind == 'summon_leader':
        leader = next((l for l in view.get('leaders', ()) if l.get('owner') == actor), None)
        name = leader['name'] if leader else 'your Leader'
        pay = _payment_text(args.get('payment'))
        return (
            f'Summon Leader {name} from Reserve ({pay}).',
            'Brings your Leader onto the battlefield from Reserve while you can pay its summon cost.',
        )

    if kind == 'leader_ability':
        leader = next((l for l in view.get('leaders', ()) if l.get('owner') == actor), None)
        name = leader['name'] if leader else 'your Leader'
        key = args.get('key', 'ability')
        target = _target_name(view, args.get('target'))
        pay = _payment_text(args.get('payment'))
        target_clause = f' targeting {target}' if target else ''
        return (
            f"Activate {name}'s Leader ability '{key}'{target_clause} ({pay}).",
            'Uses an available Leader ability with your current Resources.',
        )

    if kind == 'declare_attacks':
        attacks = args.get('attacks') or ()
        if not attacks:
            return (
                'Stay back (declare no attacks).',
                'Keeping Creatures ready avoids leaving them Exhausted against counterattacks.',
            )
        pieces = []
        for attack in attacks:
            attacker = _card_name(view, attack['attacker_id'])
            if attack.get('challenge_target'):
                pieces.append(f"{attacker} (Challenge {_card_name(view, attack['challenge_target'])})")
            else:
                pieces.append(f"{attacker} -> {attack['target_player']}")
        return (
            f"Attack with {', '.join(pieces)}.",
            'Applies combat pressure with eligible Creatures; attacking Creatures become Exhausted.',
        )

    if kind == 'lock_blockers':
        assignments = args.get('assignments') or ()
        if not assignments:
            return (
                'Lock no blockers.',
                'Preserves your Creatures instead of taking unfavorable blocks.',
            )
        pieces = []
        for entry in assignments:
            attacker = _card_name(view, entry['attacker_id'])
            blockers = ', '.join(_card_name(view, b) for b in entry.get('blockers', ()))
            pieces.append(f'{blockers} blocking {attacker}')
        return (
            f"Block with {'; '.join(pieces)}.",
            'Intercepts incoming combat damage (Exhausted blockers take extra damage before Shield prevention).',
        )

    if kind == 'effect_discard':
        name = _card_name(view, args.get('card_id', ''))
        return (
            f'Discard {name} for the required effect choice.',
            'Completes the required Discard so the resolving effect can continue.',
        )

    if kind == 'end_discard':
        names = [_card_name(view, cid) for cid in (args.get('cards') or ())]
        return (
            f"Discard {', '.join(names)} for end-of-turn hand size.",
            'Meets the End-phase hand limit while keeping higher-value cards.',
        )

    if kind == 'refill':
        if args.get('pay'):
            return (
                'Pay to refill your deck from Discard.',
                'Refilling from Discard avoids Elimination from a failed required draw.',
            )
        return (
            'Decline deck refill (causes Elimination).',
            'Refill is unaffordable or declined; failing a required draw causes Elimination.',
        )

    if kind == 'trigger_choice':
        if args.get('use'):
            return (
                'Use the optional triggered ability.',
                'Taking a beneficial triggered ability adds value on the Chain.',
            )
        return (
            'Skip the optional triggered ability.',
            'Skipping avoids an unfavorable or self-damaging triggered effect.',
        )

    if kind == 'trigger_order':
        return (
            'Confirm the suggested triggered-ability order.',
            'Places simultaneous triggered abilities onto the Chain in a legal order.',
        )

    if kind == 'combat_order':
        return (
            'Confirm the suggested combat damage order.',
            'Sets the damage assignment order for multi-blocked combat.',
        )

    if view.get('chain'):
        return (
            'Pass priority to let the top Chain effect resolve.',
            'No immediate Reaction is recommended for the current Chain.',
        )
    if turn.get('recharge') or turn.get('end_requested'):
        return (
            'Pass to continue through the phase.',
            'Your turn is in Recharge or ending, so no Main actions are available.',
        )
    return (
        'Pass priority to advance the phase.',
        'No higher-priority play is recommended with your current Resources and hand.',
    )


def suggest_hint(player_view: dict) -> dict | None:
    """Return one read-only permitted-view hint dict, or None when unavailable."""
    if not isinstance(player_view, dict):
        return None
    if player_view.get('phase') in ('lobby', 'opening'):
        return None
    if not player_view.get('you'):
        return None
    if player_view.get('paused') or player_view.get('result'):
        return None
    move = choose_move(player_view)
    if move is None:
        return None
    kind, args = move
    summary, reason = _describe_move(player_view, kind, args)
    return {
        'kind': kind,
        'args': args,
        'summary': summary,
        'reason': reason,
        'disclaimer': DISCLAIMER,
    }


def format_hint_text(hint: dict | None) -> str:
    if hint is None:
        return 'Hint unavailable right now (paused, finished, or waiting on another seat).'
    return f"Hint (optional — no best-move promise): {hint['summary']}\nWhy: {hint['reason']}"
