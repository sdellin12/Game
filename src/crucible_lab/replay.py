"""Verified public-combat and partial-match replay browser."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from crucible_core import create_match, deserialize_command, observe_public, submit
from crucible_core.match_replay import _deserialize_config, _deserialize_deck
from crucible_sim.cli import verify
from crucible_sim.match_batch import verify_match_export


def load_replays(directory):
    directory = Path(directory)
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('kind') == 'matches':
        verify_match_export(directory)
    else:
        verify(directory)
    return [
        json.loads(line)
        for line in (directory / 'results.jsonl').read_text(encoding='utf-8').splitlines()
        if line.strip()
    ]


def is_match_record(record: dict) -> bool:
    return record.get('status') == 'completed_match'


def match_replay_steps(record: dict) -> list[dict]:
    """Re-execute a verified match Replay into public step snapshots."""
    rep = record['replay']
    config = _deserialize_config(rep['config'])
    decks = (_deserialize_deck(rep['decks'][0]), _deserialize_deck(rep['decks'][1]))
    state = create_match(decks, seed=rep['seed'], config=config)

    def snap(step_idx: int, cmd_label: str) -> dict:
        pub = observe_public(state)
        return {
            'step': step_idx,
            'command': cmd_label,
            'turn_number': pub.turn_number,
            'phase': pub.phase,
            'starting_seat': pub.starting_seat,
            'active_seat': pub.active_seat,
            'acting_seat': pub.acting_seat,
            'players': [
                {
                    'seat': p.seat,
                    'player_id': p.player_id,
                    'health': p.health,
                    'resources': f"{p.resources_available}/{p.resources_capacity}",
                    'hand_count': p.hand_count,
                    'deck_count': p.deck_count,
                    'discard_count': len(p.discard),
                    'eliminated': p.eliminated,
                }
                for p in pub.players
            ],
            'battlefield': [
                f"{bc.creature.instance_id} ({bc.creature.controller}, {bc.card_id}): "
                f"{bc.creature.attack}/{bc.creature.health} (max {bc.creature.max_health}) "
                f"exhausted={bc.creature.exhausted} eligible={bc.creature.attack_eligible}"
                for bc in pub.battlefield
            ],
            'outcome': None if pub.outcome is None else f"{pub.outcome.status} (winner={pub.outcome.winner_seat}, reason={pub.outcome.reason})",
        }

    steps = [snap(0, 'INITIAL')]
    for idx, raw_cmd in enumerate(rep['commands'], start=1):
        cmd = deserialize_command(raw_cmd)
        state = submit(state, cmd).state
        steps.append(snap(idx, f"{raw_cmd['type']}(seat={raw_cmd.get('seat')})"))
    return steps


def match_replay_text(record: dict, step_index: int | None = None, steps: list[dict] | None = None) -> str:
    all_steps = match_replay_steps(record) if steps is None else steps
    idx = len(all_steps) - 1 if step_index is None else max(0, min(step_index, len(all_steps) - 1))
    s = all_steps[idx]
    j = record['job']
    lines = [
        f"Match seed={j['seed']} rotation={j['rotation']} | Job: {record['job_id']}",
        f"Seat 0: {j['seat0_deck']} ({j['seat0_policy']})  vs  Seat 1: {j['seat1_deck']} ({j['seat1_policy']})",
        f"Outcome: {record['outcome_status']} ({record['reason']}) | Winner side: {record['winner_side'] or 'draw'} | Turns: {record['turn_number']}",
        f"Assumptions: {', '.join(record.get('deck_assumptions', [])) or 'singleton'} (partial-match public replay)",
        '',
        f"STEP {s['step']}/{len(all_steps) - 1}: {s['command']}",
        f"Turn {s['turn_number']} | Phase: {s['phase']} | Active seat: {s['active_seat']} | Acting seat: {s['acting_seat']}",
        '',
        'PLAYERS (public view — private hands & decks hidden)',
    ]
    for p in s['players']:
        lines.append(
            f"  Seat {p['seat']} ({p['player_id']}): {p['health']} HP | Res {p['resources']} | "
            f"Hand {p['hand_count']} | Deck {p['deck_count']} | Discard {p['discard_count']} | "
            f"Eliminated={p['eliminated']}"
        )
    lines.append('')
    lines.append('BATTLEFIELD')
    if s['battlefield']:
        lines.extend(f"  {c}" for c in s['battlefield'])
    else:
        lines.append('  (empty)')
    if s['outcome']:
        lines.extend(['', f"TERMINAL: {s['outcome']}"])
    return '\n'.join(lines)


def replay_text(record):
    if is_match_record(record):
        return match_replay_text(record)
    lines = [record['input'].get('name', 'Combat'), f"Job: {record['job_id']}",
             'Public combat snapshot — response windows already closed.', '', 'BEFORE']
    def board(state):
        return ([f"Player {p['player_id']}: {p['health']} HP" for p in state['players']] +
                [f"{c['instance_id']} ({c['controller']}): {c['attack']} ATK, {c['health']}/{c['max_health']} HP; "
                 f"exhausted={c.get('exhausted', False)}; shields={c.get('shields', [])}"
                 for c in state['creatures']])
    lines.extend(board(record['input']['state']))
    lines.extend(['', 'DECLARATIONS', json.dumps(record['input']['attacks'], indent=2), '', 'DAMAGE EVENTS (simultaneous)'])
    for event in record['result']['events']:
        lines.append(f"{', '.join(event['source_ids'])} -> {event['target_id']}: "
                     f"raw {event['raw']}, modified {event['modified']}, "
                     f"prevented {event['prevented']}, health damage {event['health_damage']}")
    lines.extend(['', 'AFTER', *board(record['result']['state']),
                  'Defeated: ' + ', '.join(record['result']['defeated_creatures']),
                  'Misses: ' + ', '.join(record['result']['misses']),
                  'Lethal players (diagnostic only): ' + ', '.join(record['result']['lethal_players'])])
    return '\n'.join(lines)


def _record_label(record: dict) -> str:
    if is_match_record(record):
        j = record['job']
        return (
            f"s{j['seed']}r{j['rotation']}: {j['seat0_deck']}({j['seat0_policy']}) vs "
            f"{j['seat1_deck']}({j['seat1_policy']}) -> {record['winner_side'] or 'draw'} ({record['reason']}, {record['turn_number']}t)"
        )
    return record['input'].get('name', record['job_id'])


def _record_search_key(record: dict) -> str:
    if is_match_record(record):
        return _record_label(record) + ' ' + record['job_id']
    return record['input'].get('name', '') + record['job_id']


class ReplayWindow:
    def __init__(self, parent, records):
        self.records = records
        self.match_mode = bool(records) and is_match_record(records[0])
        self._current_steps: list[dict] = []
        self._current_step_idx = 0
        self._current_record: dict | None = None
        self.window = tk.Toplevel(parent)
        self.window.title('The Crucible — Verified match replays' if self.match_mode else 'The Crucible — Verified combat replays')
        self.window.geometry('1100x650')
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill='both', expand=True)
        header = (
            f'{len(records)} verified partial-match replays. Select a match and step through public turns/phases.'
            if self.match_mode
            else f'{len(records)} verified encounters. Select a scenario; damage events resolve simultaneously.'
        )
        ttk.Label(frame, text=header).pack(anchor='w')
        self.query = tk.StringVar()
        ttk.Label(frame, text='Filter by matchup, outcome, seed, scenario, or job ID').pack(anchor='w', pady=(8, 0))
        ttk.Entry(frame, textvariable=self.query).pack(fill='x')
        panes = ttk.Panedwindow(frame, orient='horizontal')
        panes.pack(fill='both', expand=True, pady=8)
        left = ttk.Frame(panes); right = ttk.Frame(panes)
        panes.add(left, weight=1); panes.add(right, weight=2)
        self.list = tk.Listbox(left, exportselection=False, width=44)
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.list.yview)
        self.list.configure(yscrollcommand=scroll.set)
        horizontal = ttk.Scrollbar(left, orient='horizontal', command=self.list.xview)
        self.list.configure(xscrollcommand=horizontal.set)
        scroll.pack(side='right', fill='y'); horizontal.pack(side='bottom', fill='x')
        self.list.pack(fill='both', expand=True)

        if self.match_mode:
            nav = ttk.Frame(right)
            nav.pack(fill='x', pady=(0, 6))
            self.prev_btn = ttk.Button(nav, text='← Prev step', command=lambda: self.step_by(-1))
            self.prev_btn.pack(side='left')
            self.next_btn = ttk.Button(nav, text='Next step →', command=lambda: self.step_by(1))
            self.next_btn.pack(side='left', padx=6)
            self.step_label = tk.StringVar(value='Step 0/0')
            ttk.Label(nav, textvariable=self.step_label).pack(side='left', padx=8)

        self.detail = tk.Text(right, wrap='word', state='disabled')
        detail_scroll = ttk.Scrollbar(right, orient='vertical', command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        detail_scroll.pack(side='right', fill='y'); self.detail.pack(fill='both', expand=True)
        self.list.bind('<<ListboxSelect>>', self.select)
        self.query.trace_add('write', self.filter)
        self.filter()

    def filter(self, *_):
        query = self.query.get().casefold()
        self.visible = [i for i, r in enumerate(self.records) if query in _record_search_key(r).casefold()]
        self.list.delete(0, 'end')
        for i in self.visible:
            self.list.insert('end', _record_label(self.records[i]))
        self.detail.configure(state='normal'); self.detail.delete('1.0', 'end'); self.detail.configure(state='disabled')
        if self.visible:
            self.list.selection_set(0)
            self.select()

    def step_by(self, delta: int):
        if not self._current_steps or self._current_record is None:
            return
        self._current_step_idx = max(0, min(self._current_step_idx + delta, len(self._current_steps) - 1))
        self._render_current_match_step()

    def _render_current_match_step(self):
        text = match_replay_text(self._current_record, self._current_step_idx, self._current_steps)
        if self.match_mode:
            self.step_label.set(f'Step {self._current_step_idx}/{len(self._current_steps) - 1}')
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end'); self.detail.insert('1.0', text)
        self.detail.configure(state='disabled')

    def select(self, *_):
        selected = self.list.curselection()
        if selected:
            rec = self.records[self.visible[selected[0]]]
            if is_match_record(rec):
                self._current_record = rec
                self._current_steps = match_replay_steps(rec)
                self._current_step_idx = len(self._current_steps) - 1
                self._render_current_match_step()
            else:
                text = replay_text(rec)
                self.detail.configure(state='normal')
                self.detail.delete('1.0', 'end'); self.detail.insert('1.0', text)
                self.detail.configure(state='disabled')
