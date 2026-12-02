"""Deterministic, hidden-information-safe starter bot policies for Stage B3.

Every policy consumes ONLY PlayerObservation and LegalDecisionSpec (plus its own
explicit integer RNG state) and never touches raw MatchState internals.
"""

from crucible_core import (
    AttackDeclaration, DeclareAttacks, DeclareBlocks, DiscardCards,
    LegalDecisionSpec, MatchCommand, OrderBlockers, PassPhase,
    PlayerObservation, SubmitRedraw, SummonCard,
)


def _next_u64(rng_state: int) -> tuple[int, int]:
    z = (rng_state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    next_state = z
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    z = (z ^ (z >> 31)) & 0xFFFFFFFFFFFFFFFF
    return next_state, z


def _shuffle_list(items: list, rng_state: int) -> tuple[list, int]:
    arr = list(items)
    state = rng_state
    for i in range(len(arr) - 1, 0, -1):
        state, val = _next_u64(state)
        j = val % (i + 1)
        arr[i], arr[j] = arr[j], arr[i]
    return arr, state


def _effective_damage_to_blocker(raw: int, exhausted: bool) -> int:
    return (3 * raw + 1) // 2 if exhausted else raw


def _damage_prevented_by_block(attacker, blocker) -> int:
    """Player damage prevented when blocker is assigned to attacker (accounting for Breakthrough)."""
    if "breakthrough" not in attacker.keywords:
        return attacker.attack
    needed = blocker.health + sum(s.amount for s in blocker.shields)
    lethal_raw = (2 * (needed - 1)) // 3 + 1 if blocker.exhausted else needed
    return min(attacker.attack, lethal_raw)


def _bf_map(obs: PlayerObservation):
    return {bc.creature.instance_id: bc.creature for bc in obs.battlefield}


def random_legal_policy(
    obs: PlayerObservation,
    spec: LegalDecisionSpec,
    rng_state: int,
) -> tuple[MatchCommand, int]:
    """Uniform seeded baseline selecting among legal actions."""
    seat = spec.seat
    state = rng_state

    if spec.phase == "REDRAW":
        chosen = []
        for idx in spec.redraw_hand_indices:
            state, val = _next_u64(state)
            if val & 1:
                chosen.append(idx)
        return SubmitRedraw(seat, tuple(chosen)), state

    if spec.phase in ("MAIN1", "MAIN2"):
        choices: list[MatchCommand] = [PassPhase(seat)] + [
            SummonCard(seat, idx) for idx in spec.summonable_hand_indices
        ]
        state, val = _next_u64(state)
        return choices[val % len(choices)], state

    if spec.phase == "COMBAT_ATTACK":
        decls = []
        for opt in spec.eligible_attackers:
            # 0 = skip, 1 = ordinary, 2.. = challenge target
            num_choices = 2 + len(opt.challenge_targets)
            state, val = _next_u64(state)
            pick = val % num_choices
            if pick == 1:
                decls.append(AttackDeclaration(opt.attacker_id))
            elif pick >= 2:
                decls.append(AttackDeclaration(opt.attacker_id, opt.challenge_targets[pick - 2]))
        return DeclareAttacks(seat, tuple(decls)), state

    if spec.phase == "COMBAT_BLOCK":
        blocks = []
        for opt in spec.block_options:
            num_choices = 1 + len(opt.legal_attacker_ids)
            state, val = _next_u64(state)
            pick = val % num_choices
            if pick >= 1:
                blocks.append((opt.blocker_id, opt.legal_attacker_ids[pick - 1]))
        ch_orders = []
        for tid, challengers in spec.challenge_order_groups:
            shuffled, state = _shuffle_list(list(challengers), state)
            ch_orders.append((tid, tuple(shuffled)))
        return DeclareBlocks(seat, tuple(blocks), tuple(ch_orders)), state

    if spec.phase == "COMBAT_ORDER_BLOCKERS":
        orders = []
        for aid, blks in spec.blocker_order_groups:
            shuffled, state = _shuffle_list(list(blks), state)
            orders.append((aid, tuple(shuffled)))
        return OrderBlockers(seat, tuple(orders)), state

    if spec.phase == "END_DISCARD":
        shuffled, state = _shuffle_list(list(spec.discard_hand_indices), state)
        picked = tuple(sorted(shuffled[: spec.discard_required_count]))
        return DiscardCards(seat, picked), state

    raise ValueError(f"random-legal cannot act in phase {spec.phase!r}")


def greedy_tempo_policy(
    obs: PlayerObservation,
    spec: LegalDecisionSpec,
    rng_state: int,
) -> tuple[MatchCommand, int]:
    """Plays maximum resources on curve, attacks aggressively, blocks for lethal/trades."""
    seat = spec.seat
    catalog = dict(obs.card_catalog)
    by_id = _bf_map(obs)

    if spec.phase == "REDRAW":
        # Keep cost <= 2 cards; redraw cost >= 3 cards to smooth early curve.
        redraw = tuple(
            idx for idx in spec.redraw_hand_indices
            if catalog[obs.own_hand[idx].card_id].cost >= 3
        )
        return SubmitRedraw(seat, redraw), rng_state

    if spec.phase in ("MAIN1", "MAIN2"):
        if spec.summonable_hand_indices:
            best_idx = max(
                spec.summonable_hand_indices,
                key=lambda i: (
                    catalog[obs.own_hand[i].card_id].cost,
                    catalog[obs.own_hand[i].card_id].attack,
                    catalog[obs.own_hand[i].card_id].max_health,
                    -i,
                ),
            )
            return SummonCard(seat, best_idx), rng_state
        return PassPhase(seat), rng_state

    if spec.phase == "COMBAT_ATTACK":
        decls = []
        for opt in spec.eligible_attackers:
            atk_c = by_id[opt.attacker_id]
            best_ch = None
            for tid in opt.challenge_targets:
                t_c = by_id[tid]
                if atk_c.attack >= t_c.health and t_c.attack < atk_c.health:
                    best_ch = tid
                    break
            if best_ch is not None:
                decls.append(AttackDeclaration(opt.attacker_id, best_ch))
            else:
                decls.append(AttackDeclaration(opt.attacker_id))
        return DeclareAttacks(seat, tuple(decls)), rng_state

    if spec.phase == "COMBAT_BLOCK":
        my_hp = obs.players[seat].health
        incoming = {}
        for opt in spec.block_options:
            for aid in opt.legal_attacker_ids:
                incoming[aid] = by_id[aid].attack
        total_incoming = sum(incoming.values())
        unblocked_damage = total_incoming
        blocks = []
        used_attackers: set[str] = set()
        # Sort blockers by highest attack to win trades first.
        sorted_opts = sorted(
            spec.block_options,
            key=lambda o: (by_id[o.blocker_id].attack, by_id[o.blocker_id].health, o.blocker_id),
            reverse=True,
        )
        for opt in sorted_opts:
            b = by_id[opt.blocker_id]
            candidates = sorted(
                opt.legal_attacker_ids,
                key=lambda aid: (by_id[aid].attack, -by_id[aid].health, aid),
                reverse=True,
            )
            chosen_aid = None
            # Prefer a favorable or equal trade.
            for aid in candidates:
                if aid in used_attackers:
                    continue
                a = by_id[aid]
                dmg_taken = _effective_damage_to_blocker(a.attack, b.exhausted)
                if b.attack >= a.health and (dmg_taken < b.health or a.attack >= b.attack):
                    chosen_aid = aid
                    break
            # Otherwise block the unblocked attacker that prevents the most player damage if facing lethal.
            if chosen_aid is None and unblocked_damage >= my_hp:
                lethal_candidates = [
                    aid for aid in candidates
                    if aid not in used_attackers and _damage_prevented_by_block(by_id[aid], b) > 0
                ]
                if lethal_candidates:
                    chosen_aid = max(
                        lethal_candidates,
                        key=lambda aid: (_damage_prevented_by_block(by_id[aid], b), by_id[aid].attack, aid),
                    )
            if chosen_aid is not None:
                blocks.append((opt.blocker_id, chosen_aid))
                used_attackers.add(chosen_aid)
                unblocked_damage -= _damage_prevented_by_block(by_id[chosen_aid], b)

        ch_orders = tuple(
            (tid, tuple(sorted(chs, key=lambda cid: (by_id[cid].health, -by_id[cid].attack, cid))))
            for tid, chs in spec.challenge_order_groups
        )
        return DeclareBlocks(seat, tuple(blocks), ch_orders), rng_state

    if spec.phase == "COMBAT_ORDER_BLOCKERS":
        orders = tuple(
            (
                aid,
                tuple(sorted(
                    blks,
                    key=lambda bid: (
                        by_id[bid].health if not by_id[bid].exhausted else (2 * (by_id[bid].health - 1)) // 3 + 1,
                        -by_id[bid].attack,
                        bid,
                    ),
                )),
            )
            for aid, blks in spec.blocker_order_groups
        )
        return OrderBlockers(seat, orders), rng_state

    if spec.phase == "END_DISCARD":
        ordered = sorted(
            spec.discard_hand_indices,
            key=lambda i: (
                catalog[obs.own_hand[i].card_id].cost,
                -catalog[obs.own_hand[i].card_id].attack,
                i,
            ),
            reverse=True,
        )
        return DiscardCards(seat, tuple(sorted(ordered[: spec.discard_required_count]))), rng_state

    raise ValueError(f"greedy-tempo cannot act in phase {spec.phase!r}")


def defensive_value_policy(
    obs: PlayerObservation,
    spec: LegalDecisionSpec,
    rng_state: int,
) -> tuple[MatchCommand, int]:
    """Prioritizes high-health board control, favorable trades, and avoiding exhausted-block penalties."""
    seat = spec.seat
    opp_seat = 1 - seat
    catalog = dict(obs.card_catalog)
    by_id = _bf_map(obs)

    if spec.phase == "REDRAW":
        # Redraw fragile 1-HP cards unless already on a sturdy hand.
        redraw = tuple(
            idx for idx in spec.redraw_hand_indices
            if catalog[obs.own_hand[idx].card_id].max_health <= 1
        )
        return SubmitRedraw(seat, redraw), rng_state

    if spec.phase in ("MAIN1", "MAIN2"):
        if spec.summonable_hand_indices:
            best_idx = max(
                spec.summonable_hand_indices,
                key=lambda i: (
                    catalog[obs.own_hand[i].card_id].max_health,
                    catalog[obs.own_hand[i].card_id].cost,
                    catalog[obs.own_hand[i].card_id].attack,
                    -i,
                ),
            )
            return SummonCard(seat, best_idx), rng_state
        return PassPhase(seat), rng_state

    if spec.phase == "COMBAT_ATTACK":
        opp_pid = obs.players[opp_seat].player_id
        opp_creatures = [bc.creature for bc in obs.battlefield if bc.creature.controller == opp_pid]
        opp_hp = obs.players[opp_seat].health
        total_ready_atk = sum(by_id[o.attacker_id].attack for o in spec.eligible_attackers)
        decls = []
        for opt in spec.eligible_attackers:
            a = by_id[opt.attacker_id]
            if a.attack == 0:
                continue
            # Always swing if all-out attack threatens lethal on empty/weak board.
            if not opp_creatures or total_ready_atk >= opp_hp:
                decls.append(AttackDeclaration(opt.attacker_id))
                continue
            # Check for a clean Challenge kill where we survive.
            clean_ch = next(
                (tid for tid in opt.challenge_targets if a.attack >= by_id[tid].health and by_id[tid].attack < a.health),
                None,
            )
            if clean_ch is not None:
                decls.append(AttackDeclaration(opt.attacker_id, clean_ch))
                continue
            # Attack only if no enemy blocker kills us cleanly without dying itself.
            bad_block = any(
                b.attack >= a.health and _effective_damage_to_blocker(a.attack, b.exhausted) < b.health
                for b in opp_creatures
            )
            if not bad_block:
                decls.append(AttackDeclaration(opt.attacker_id))
        return DeclareAttacks(seat, tuple(decls)), rng_state

    if spec.phase == "COMBAT_BLOCK":
        my_hp = obs.players[seat].health
        incoming = {}
        for opt in spec.block_options:
            for aid in opt.legal_attacker_ids:
                incoming[aid] = by_id[aid].attack
        unblocked_damage = sum(incoming.values())
        blocks = []
        used_attackers: set[str] = set()
        # Prefer ready (non-exhausted) blockers first to avoid the ceil(1.5x) penalty.
        sorted_opts = sorted(
            spec.block_options,
            key=lambda o: (not by_id[o.blocker_id].exhausted, by_id[o.blocker_id].health, by_id[o.blocker_id].attack, o.blocker_id),
            reverse=True,
        )
        for opt in sorted_opts:
            b = by_id[opt.blocker_id]
            candidates = sorted(
                opt.legal_attacker_ids,
                key=lambda aid: (by_id[aid].attack, -by_id[aid].health, aid),
                reverse=True,
            )
            chosen_aid = None
            for aid in candidates:
                if aid in used_attackers:
                    continue
                a = by_id[aid]
                if a.attack == 0:
                    continue
                dmg_taken = _effective_damage_to_blocker(a.attack, b.exhausted)
                # Avoid exhausted blocking unless surviving cleanly or preventing lethal.
                if b.exhausted and dmg_taken >= b.health and unblocked_damage < my_hp:
                    continue
                if dmg_taken < b.health or b.attack >= a.health or unblocked_damage >= my_hp:
                    chosen_aid = aid
                    break
            if chosen_aid is not None:
                blocks.append((opt.blocker_id, chosen_aid))
                used_attackers.add(chosen_aid)
                unblocked_damage -= _damage_prevented_by_block(by_id[chosen_aid], b)

        ch_orders = tuple(
            (tid, tuple(sorted(chs, key=lambda cid: (-by_id[cid].attack, by_id[cid].health, cid))))
            for tid, chs in spec.challenge_order_groups
        )
        return DeclareBlocks(seat, tuple(blocks), ch_orders), rng_state

    if spec.phase == "COMBAT_ORDER_BLOCKERS":
        orders = tuple(
            (
                aid,
                tuple(sorted(blks, key=lambda bid: (-by_id[bid].attack, by_id[bid].health, bid))),
            )
            for aid, blks in spec.blocker_order_groups
        )
        return OrderBlockers(seat, orders), rng_state

    if spec.phase == "END_DISCARD":
        ordered = sorted(
            spec.discard_hand_indices,
            key=lambda i: (
                catalog[obs.own_hand[i].card_id].max_health,
                catalog[obs.own_hand[i].card_id].cost,
                i,
            ),
        )
        return DiscardCards(seat, tuple(sorted(ordered[: spec.discard_required_count]))), rng_state

    raise ValueError(f"defensive-value cannot act in phase {spec.phase!r}")


POLICIES = {
    "random-legal": random_legal_policy,
    "greedy-tempo": greedy_tempo_policy,
    "defensive-value": defensive_value_policy,
}


def get_policy(name: str):
    if name not in POLICIES:
        raise ValueError(f"unknown policy: {name!r}; supported: {sorted(POLICIES)}")
    return POLICIES[name]
