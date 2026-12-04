"""Verified public-combat and full-match replay browser."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from crucible_core import CombatError
from crucible_sim.cli import verify
from crucible_sim.match_batch import verify_match_export


def is_match_record(record):
    return isinstance(record, dict) and 'job' in record and 'input' not in record


def load_replays(directory, *, workers=1):
    directory = Path(directory)
    study_summary = directory / 'study_summary.json'
    if study_summary.is_file() and not (directory / 'manifest.json').is_file():
        from crucible_sim.study import verify_study_export
        verify_study_export(directory, workers=workers)
        try:
            summary = json.loads(study_summary.read_text(encoding='utf-8'))
            records = []
            for row in summary['rows']:
                slug = row['slug']
                child_results = directory / slug / 'results.jsonl'
                for line in child_results.read_text(encoding='utf-8').splitlines():
                    if line.strip():
                        record = json.loads(line)
                        record['study_config_slug'] = slug
                        records.append(record)
            return records
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CombatError(f'invalid verified study replay data: {exc}') from exc
    manifest_path = directory / 'manifest.json'
    if not manifest_path.is_file():
        raise CombatError('manifest.json not found in selected report folder')
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise CombatError(f'invalid manifest.json: {exc}') from exc
    if manifest.get('kind') == 'matches':
        verify_match_export(directory, workers=workers)
    else:
        verify(directory, workers=workers)
    return [
        json.loads(line)
        for line in (directory / 'results.jsonl').read_text(encoding='utf-8').splitlines()
        if line.strip()
    ]


def _match_outcome_label(result):
    if not isinstance(result, dict):
        return 'incomplete'
    outcome = result.get('result')
    if not isinstance(outcome, dict):
        return 'incomplete' if outcome is None else str(outcome)
    if outcome.get('kind') == 'draw':
        return 'draw'
    winner = outcome.get('winner')
    return f'win {winner}' if winner else str(outcome.get('kind', 'completed'))


def replay_label(record):
    if is_match_record(record):
        job = record['job']
        outcome = _match_outcome_label(record.get('result'))
        label = f"{job['players']}p {job['deck']} ({job['policy']}) | {job['seed']} {job['seat']} -> {outcome}"
        if record.get('study_config_slug'):
            label = f"{record['study_config_slug']} | {label}"
        return label
    return record['input'].get('name', record['job_id'])


def replay_search_text(record):
    if is_match_record(record):
        job = record['job']
        res = record.get('result') if isinstance(record.get('result'), dict) else {}
        status = res.get('status', 'incomplete' if not res else '')
        parts = [
            replay_label(record),
            str(record.get('job_id', '')),
            str(job.get('seed', '')),
            str(job.get('seat', '')),
            str(job.get('deck', '')),
            str(job.get('policy', '')),
            str(status),
            str(res.get('starting_seat', '')),
        ]
        return ' '.join(parts)
    return record['input'].get('name', '') + record['job_id']


def _match_replay_text(record):
    job = record['job']
    raw_res = record.get('result')
    res = raw_res if isinstance(raw_res, dict) else {}
    outcome = _match_outcome_label(raw_res)
    status = res.get('status', 'incomplete' if not res else 'unknown')
    elim = res.get('eliminated_at_global_turn')
    elim_str = f"turn {elim}" if elim is not None else 'not eliminated'
    lines = [
        replay_label(record),
        f"Job: {record['job_id']}",
        'Verified full-match summary — public stats only (no private hands or deck order).',
        '',
        'CONFIGURATION',
        f"Players: {job['players']} | Seed: {job['seed']} | Experimental seat: {job['seat']}",
        f"Deck: {job['deck']} | Policy: {job['policy']} | Command limit: {job['command_limit']}",
        '',
        'OUTCOME',
        f"Status: {status} | Result: {outcome}",
        f"Starting seat: {res.get('starting_seat', 'unknown')} | Global turns: {res.get('global_turns', 0)} | Commands: {res.get('commands', 0)}",
        f"Experimental seat elimination: {elim_str} | Experimental own starts: {res.get('experimental_own_starts', 0)}",
        '',
        'PACKAGE & RESOURCE METRICS',
        f"Entries: {json.dumps(res.get('entries', {}), sort_keys=True)}",
        f"Queued: {json.dumps(res.get('queued', {}), sort_keys=True)}",
        f"Delivered: {json.dumps(res.get('delivered', {}), sort_keys=True)}",
        (
            f"End discards: {res.get('end_discards', 0)} | "
            f"Outlet discards: {res.get('outlet_discards', 0)} | "
            f"Paid refills: {res.get('paid_refills', 0)} | "
            f"Recharge turns: {res.get('recharge_turns', 0)} | "
            f"Focus resources paid: {res.get('focus_resources_paid', 0)}"
        ),
        '',
        'PROVENANCE',
        f"Result hash: {record.get('result_hash', 'n/a')}",
        f"Content hash: {res.get('content_hash', 'n/a')}",
        f"Deck hash: {res.get('deck_hash', 'n/a')}",
    ]
    return '\n'.join(lines)


def replay_text(record):
    if is_match_record(record):
        return _match_replay_text(record)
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


class ReplayWindow:
    def __init__(self, parent, records):
        self.records = records
        self.is_match = bool(records) and is_match_record(records[0])
        self.window = tk.Toplevel(parent)
        self.window.title(
            'The Crucible — Verified full-match records'
            if self.is_match else 'The Crucible — Verified combat replays'
        )
        self.window.geometry('1100x650')
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill='both', expand=True)
        header = (
            f'{len(records)} verified full-match records. Select a match to inspect public outcomes and metrics.'
            if self.is_match else
            f'{len(records)} verified encounters. Select a scenario; damage events resolve simultaneously.'
        )
        ttk.Label(frame, text=header).pack(anchor='w')
        self.query = tk.StringVar()
        filter_label = (
            'Filter by configuration, seed, seat, deck, policy, winner, or job ID'
            if self.is_match else 'Filter by scenario name or job ID'
        )
        ttk.Label(frame, text=filter_label).pack(anchor='w', pady=(8, 0))
        ttk.Entry(frame, textvariable=self.query).pack(fill='x')
        panes = ttk.Panedwindow(frame, orient='horizontal')
        panes.pack(fill='both', expand=True, pady=8)
        left = ttk.Frame(panes); right = ttk.Frame(panes)
        panes.add(left, weight=1); panes.add(right, weight=2)
        self.list = tk.Listbox(left, exportselection=False, width=42)
        scroll = ttk.Scrollbar(left, orient='vertical', command=self.list.yview)
        self.list.configure(yscrollcommand=scroll.set)
        horizontal = ttk.Scrollbar(left, orient='horizontal', command=self.list.xview)
        self.list.configure(xscrollcommand=horizontal.set)
        scroll.pack(side='right', fill='y'); horizontal.pack(side='bottom', fill='x')
        self.list.pack(fill='both', expand=True)
        self.detail = tk.Text(right, wrap='word', state='disabled')
        detail_scroll = ttk.Scrollbar(right, orient='vertical', command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        detail_scroll.pack(side='right', fill='y'); self.detail.pack(fill='both', expand=True)
        self.list.bind('<<ListboxSelect>>', self.select)
        self.query.trace_add('write', self.filter)
        self.filter()

    def filter(self, *_):
        query = self.query.get().casefold()
        self.visible = [i for i, r in enumerate(self.records)
                        if query in replay_search_text(r).casefold()]
        self.list.delete(0, 'end')
        for i in self.visible:
            self.list.insert('end', replay_label(self.records[i]))
        self.detail.configure(state='normal'); self.detail.delete('1.0', 'end'); self.detail.configure(state='disabled')
        if self.visible:
            self.list.selection_set(0)
            self.select()

    def select(self, *_):
        selected = self.list.curselection()
        if selected:
            text = replay_text(self.records[self.visible[selected[0]]])
            self.detail.configure(state='normal')
            self.detail.delete('1.0', 'end'); self.detail.insert('1.0', text)
            self.detail.configure(state='disabled')
