import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from crucible_sim.cli import export, run_scenario
from crucible_sim.groups import group_scenarios
from crucible_sim.match_batch import build_match_jobs, export_match_report, run_match_batch
from crucible_sim.study import run_match_study
from crucible_core import CombatError
from crucible_lab.replay import (
    ReplayWindow,
    is_match_record,
    load_replays,
    replay_label,
    replay_search_text,
    replay_text,
)

class ReplayTests(unittest.TestCase):
    def test_verified_study_load_annotates_config_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'study'
            run_match_study(
                output, players=(2,), decks=('control',), policies=('baseline',),
                seeds=1, command_limit=40, verify=True,
            )
            child_results = output / 'p2-control-baseline' / 'results.jsonl'
            original = child_results.read_bytes()
            records = load_replays(output, workers=1)
            self.assertEqual(len(records), 2)
            self.assertTrue(all(record['study_config_slug'] == 'p2-control-baseline' for record in records))
            self.assertIn('p2-control-baseline', replay_label(records[0]))
            self.assertIn('p2-control-baseline', replay_search_text(records[0]))
            self.assertIn('p2-control-baseline', replay_text(records[0]))
            self.assertEqual(child_results.read_bytes(), original)

            record = json.loads(original.decode('utf-8').splitlines()[0])
            record['result_hash'] = 'tampered'
            child_results.write_text(json.dumps(record) + '\n' + '\n'.join(original.decode('utf-8').splitlines()[1:]) + '\n', encoding='utf-8')
            with self.assertRaises(CombatError):
                load_replays(output, workers=1)

    def test_verified_load_and_tampered_result_rejected(self):
        records = [run_scenario(s) for s in list(group_scenarios(1))[:2]]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'report'
            export(records, output, 'test')
            self.assertEqual(load_replays(output), records)
            record = records[0]
            self.assertFalse(is_match_record(record))
            text = replay_text(record)
            for marker in ['BEFORE', 'AFTER', 'DAMAGE EVENTS', record['job_id']]:
                self.assertIn(marker, text)
            records[0]['result_hash'] = 'tampered'
            (output / 'results.jsonl').write_text('\n'.join(json.dumps(r) for r in records))
            with self.assertRaises(CombatError):
                load_replays(output)

    def test_missing_or_invalid_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            empty_dir = Path(directory) / 'empty'
            empty_dir.mkdir()
            with self.assertRaises(CombatError):
                load_replays(empty_dir)
            (empty_dir / 'manifest.json').write_text('{not-json', encoding='utf-8')
            with self.assertRaises(CombatError):
                load_replays(empty_dir)

    def test_full_match_verified_load_formatting_and_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ckpt = root / 'matches.sqlite'
            output = root / 'match-report'
            jobs = build_match_jobs(players=2, seeds=['match-0'], deck='control', policy='baseline', command_limit=50)
            records = run_match_batch(ckpt, jobs, limit=len(jobs), workers=1)
            export_match_report(records, output, 'matches 2p control (baseline)')

            loaded = load_replays(output, workers=1)
            self.assertEqual(loaded, records)
            first = loaded[0]
            self.assertTrue(is_match_record(first))
            label = replay_label(first)
            self.assertIn('2p control (baseline)', label)
            self.assertIn('match-0', label)
            search = replay_search_text(first)
            self.assertIn(first['job_id'], search)
            self.assertIn('incomplete', search)

            text = replay_text(first)
            for marker in [
                'CONFIGURATION',
                'OUTCOME',
                'PACKAGE & RESOURCE METRICS',
                'PROVENANCE',
                first['job_id'],
                first['result_hash'],
                'no private hands or deck order',
            ]:
                self.assertIn(marker, text)

            # Completed-win formatting check (synthetic public record)
            completed_sample = json.loads(json.dumps(first))
            completed_sample['result']['status'] = 'completed'
            completed_sample['result']['result'] = {'kind': 'win', 'winner': 'P1'}
            completed_sample['result']['eliminated_at_global_turn'] = 42
            self.assertIn('-> win P1', replay_label(completed_sample))
            self.assertIn('turn 42', replay_text(completed_sample))

            # Tampered full-match export must be rejected fail-closed
            tampered = json.loads(json.dumps(loaded))
            tampered[0]['result_hash'] = 'tampered'
            (output / 'results.jsonl').write_text('\n'.join(json.dumps(r) for r in tampered) + '\n', encoding='utf-8')
            with self.assertRaises(CombatError):
                load_replays(output, workers=1)

    def test_full_match_top_level_none_result_supported(self):
        base_job = {
            'players': 3,
            'seed': 'match-incomplete',
            'seat': 'P2',
            'deck': 'package',
            'policy': 'budgeted',
            'command_limit': 4000,
        }
        none_record = {
            'job_id': 'job-none-result',
            'job': base_job,
            'result': None,
            'result_hash': 'hash-none',
        }
        missing_record = {
            'job_id': 'job-missing-result',
            'job': base_job,
        }
        for record in (none_record, missing_record):
            self.assertTrue(is_match_record(record))
            label = replay_label(record)
            self.assertEqual(label, '3p package (budgeted) | match-incomplete P2 -> incomplete')
            search = replay_search_text(record)
            self.assertIn(record['job_id'], search)
            self.assertIn('incomplete', search)
            text = replay_text(record)
            self.assertIn('Status: incomplete | Result: incomplete', text)
            self.assertIn(record['job_id'], text)
        root = tk.Tk(); root.withdraw()
        try:
            window = ReplayWindow(root, [none_record, missing_record])
            root.update()
            self.assertEqual(window.visible, [0, 1])
            self.assertIn('Status: incomplete | Result: incomplete', window.detail.get('1.0', 'end'))
            window.query.set('job-missing-result')
            self.assertEqual(window.visible, [1])
            self.assertIn('Result hash: n/a', window.detail.get('1.0', 'end'))
        finally:
            root.destroy()

    def test_filter_selection_and_empty_results(self):
        records = [run_scenario(s) for s in list(group_scenarios(1))[:2]]
        root = tk.Tk(); root.withdraw()
        try:
            window = ReplayWindow(root, records)
            root.update()
            self.assertIn('BEFORE', window.detail.get('1.0', 'end'))
            window.query.set(records[1]['job_id'])
            self.assertEqual(window.visible, [1])
            self.assertIn(records[1]['job_id'], window.detail.get('1.0', 'end'))
            window.query.set('no such encounter')
            self.assertEqual(window.visible, [])
            self.assertEqual(window.detail.get('1.0', 'end').strip(), '')
            empty = ReplayWindow(root, [])
            self.assertEqual(empty.visible, [])
        finally:
            root.destroy()

    def test_desktop_verifies_before_opening_and_reports_tamper(self):
        import time
        from unittest.mock import patch
        from crucible_lab.desktop import LabWindow
        records = [run_scenario(next(group_scenarios(1)))]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'report'
            export(records, output, 'test')
            root = tk.Tk(); root.withdraw(); desktop = LabWindow(root)
            try:
                for tamper in (False, True):
                    if tamper:
                        records[0]['result_hash'] = 'bad'
                        (output / 'results.jsonl').write_text(json.dumps(records[0]) + '\n')
                    with patch('crucible_lab.desktop.filedialog.askdirectory', return_value=str(output)), patch('crucible_lab.desktop.messagebox.showerror') as error:
                        desktop.inspect_replays()
                        deadline = time.monotonic() + 10
                        while str(desktop.inspect_button['state']) == 'disabled' and time.monotonic() < deadline:
                            root.update(); time.sleep(.02)
                        self.assertEqual(str(desktop.inspect_button['state']), 'normal')
                        if tamper:
                            error.assert_called_once()
                            self.assertIn('failed', desktop.status.get())
                        else:
                            error.assert_not_called()
                            self.assertIn('1 verified', desktop.status.get())
            finally:
                root.destroy()
