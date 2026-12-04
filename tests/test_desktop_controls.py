import contextlib
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch
from crucible_lab.desktop import LabWindow

class DesktopControlTests(unittest.TestCase):
    def wait(self, root, window):
        deadline = time.monotonic() + 30
        while window.process is not None and time.monotonic() < deadline:
            root.update()
            time.sleep(.02)
        self.assertIsNone(window.process)

    def test_pause_cancel_resume_and_report_open(self):
        for request, status in [('pause', 'Paused'), ('cancel', 'Cancelled')]:
            with self.subTest(request=request), tempfile.TemporaryDirectory() as directory:
                root = tk.Tk(); root.withdraw()
                window = LabWindow(root)
                try:
                    window.checkpoint.set(str(Path(directory) / 'jobs.sqlite'))
                    window.experiment.set('groups'); window.budget.set('1'); window.limit.set('2')
                    window.start(); window.stop(request)
                    self.wait(root, window)
                    self.assertIn(status, window.status.get())
                    self.assertEqual(str(window.pause['state']), 'disabled')
                    self.assertTrue(window.report.is_file())
                    with patch('crucible_lab.desktop.webbrowser.open') as opened:
                        window.open_report()
                        opened.assert_called_once_with(window.report.as_uri())
                    window.start()
                    self.wait(root, window)
                    self.assertIn('2/18 completed', window.status.get())
                    self.assertEqual(str(window.start_button['state']), 'normal')
                finally:
                    root.destroy()

    def test_close_waits_for_saved_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            window.checkpoint.set(str(Path(directory) / 'jobs.sqlite'))
            window.limit.set('10')
            window.start(); window.close()
            self.wait(root, window)
            self.assertTrue(window.closing)
            self.assertTrue(window.report.is_file())

    def test_bad_checkpoint_reports_error_and_restores_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                path = Path(directory) / 'bad.sqlite'
                path.write_text('not a database')
                window.checkpoint.set(str(path))
                window.start(); self.wait(root, window)
                self.assertIn('exit 2', window.status.get())
                self.assertEqual(str(window.start_button['state']), 'normal')
                self.assertIsNone(window.report)
            finally:
                root.destroy()

    def test_desktop_passes_selected_group_condition(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                window.checkpoint.set(str(Path(directory) / 'jobs.sqlite'))
                window.experiment.set('groups'); window.budget.set('1')
                window.condition.set('wounded'); window.limit.set('2')
                window.start(); self.wait(root, window)
                self.assertTrue(window.report.is_file())
                record = json.loads((window.report.parent / 'results.jsonl').read_text().splitlines()[0])
                self.assertTrue(all(c['health'] == 1 for c in record['input']['state']['creatures']))
                self.assertIn('all creatures at 1 HP', record['input']['name'])
            finally:
                root.destroy()

    def test_desktop_mixed_subset_selection_reaches_worker(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                window.checkpoint.set(str(Path(directory) / 'jobs.sqlite'))
                window.experiment.set('groups'); window.budget.set('1')
                window.condition.set('mixed'); window.attack_mode.set('subsets'); window.limit.set('2')
                window.start(); self.wait(root, window)
                self.assertTrue(window.report.is_file())
                records = [json.loads(line) for line in (window.report.parent / 'results.jsonl').read_text().splitlines()]
                self.assertEqual(records[0]['input']['attacks'], [])
                self.assertTrue(records[1]['input']['attacks'])
                self.assertIn('mixed board variant', records[0]['input']['name'])
            finally:
                root.destroy()

    def test_desktop_combat_workers_and_full_match_tab_run_and_resume(self):
        from crucible_sim.match_batch import verify_match_export
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                # 1. Combat tab with workers=2
                window.checkpoint.set(str(Path(directory) / 'combat.sqlite'))
                window.experiment.set('groups'); window.budget.set('1')
                window.limit.set('2'); window.workers.set('2')
                window.start(); self.wait(root, window)
                self.assertTrue(window.report.is_file())
                self.assertIn('2/18 completed', window.status.get())

                # 2. Switch to Full-match batch tab, run 1 of 2 jobs, then resume to 2/2
                window.select_mode('matches')
                self.assertEqual(window.active_mode(), 'matches')
                window.checkpoint.set(str(Path(directory) / 'matches.sqlite'))
                window.match_players.set('2'); window.match_deck.set('package')
                window.match_policy.set('baseline'); window.match_seeds.set('1')
                window.match_limit.set('1'); window.match_command_limit.set('4000')
                window.match_workers.set('2')
                window.start(); self.wait(root, window)
                self.assertTrue(window.report.is_file())
                self.assertIn('1/2 saved', window.status.get())
                self.assertEqual(verify_match_export(window.report.parent), 1)

                window.start(); self.wait(root, window)
                self.assertIn('2/2 saved', window.status.get())
                self.assertEqual(verify_match_export(window.report.parent), 2)
                self.assertEqual(str(window.notebook.tab(0, 'state')), 'normal')
                self.assertEqual(str(window.notebook.tab(1, 'state')), 'normal')
            finally:
                root.destroy()

    def test_desktop_multi_config_study_runs_and_opens_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                window.select_mode('study')
                self.assertEqual(window.active_mode(), 'study')
                self.assertEqual(window.start_button['text'], 'Run study')
                window.study_output.set(str(Path(directory) / 'study-output'))
                window.study_players.set('2')
                window.study_decks.set('control')
                window.study_policies.set('baseline')
                window.study_seeds.set('1')
                window.study_command_limit.set('40')
                window.study_workers.set('1')
                window.study_verify.set(True)
                window.start()
                self.assertEqual(str(window.pause['state']), 'normal')
                self.assertEqual(str(window.cancel['state']), 'normal')
                self.wait(root, window)
                self.assertEqual(window.start_button['text'], 'Run study')
                self.assertTrue((Path(directory) / 'study-output' / 'study_summary.json').is_file())
                self.assertTrue((Path(directory) / 'study-output' / 'report.html').is_file())
                self.assertEqual(window.report, Path(directory) / 'study-output' / 'report.html')
                self.assertIn('2/2 matches saved', window.status.get())
                with patch('crucible_lab.desktop.webbrowser.open') as opened:
                    window.open_report()
                    opened.assert_called_once_with(window.report.as_uri())
                window.verify_report(Path(directory) / 'study-output')
                self.wait(root, window)
                self.assertIn('Verified 2 deterministic study match records.', window.status.get())
            finally:
                root.destroy()

    def test_desktop_study_pause_and_resume_to_completion(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                out = Path(directory) / 'paused-study'
                window.select_mode('study')
                window.study_output.set(str(out))
                window.study_players.set('2')
                window.study_decks.set('control,package')
                window.study_policies.set('baseline')
                window.study_seeds.set('1')
                window.study_command_limit.set('40')
                window.study_workers.set('1')
                window.study_verify.set(True)

                # Reject Resume on a nonexistent study folder before spawning any child process
                window.study_resume.set(True)
                with patch('crucible_lab.desktop.messagebox.showerror') as error:
                    window.start()
                    error.assert_called_once()
                    self.assertIsNone(window.process)
                self.assertFalse(out.exists())

                # Start fresh study and immediately request Pause cooperatively
                window.study_resume.set(False)
                window.start()
                self.assertIsNotNone(window.control)
                window.stop('pause')
                self.wait(root, window)
                paused_summary = json.loads((out / 'study_summary.json').read_text(encoding='utf-8'))
                self.assertEqual(paused_summary['run_status'], 'paused')
                self.assertIn('Study paused:', window.status.get())

                # Resume the paused study folder cleanly to completion
                window.study_resume.set(True)
                window.start()
                self.wait(root, window)
                done_summary = json.loads((out / 'study_summary.json').read_text(encoding='utf-8'))
                self.assertEqual(done_summary['run_status'], 'completed')
                self.assertEqual(done_summary['totals']['saved_matches'], 4)
                self.assertEqual(done_summary['totals']['verified_matches'], 4)
                self.assertIn('Study completed: 4/4 matches saved', window.status.get())
            finally:
                root.destroy()

    def test_desktop_verify_report_valid_and_tampered(self):
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk(); root.withdraw()
            window = LabWindow(root)
            try:
                # Export a quick combat report and verify it via verify_report
                window.checkpoint.set(str(Path(directory) / 'combat.sqlite'))
                window.experiment.set('groups'); window.budget.set('1'); window.limit.set('2')
                window.start(); self.wait(root, window)
                combat_report = window.report
                window.verify_report(combat_report.parent)
                self.wait(root, window)
                self.assertIn('Verified 2 deterministic combat records.', window.status.get())
                self.assertEqual(window.report, combat_report)
                self.assertEqual(str(window.verify_button['state']), 'normal')

                # Export a short full-match report, verify it with workers=2, then tamper and reject
                window.select_mode('matches')
                window.checkpoint.set(str(Path(directory) / 'matches.sqlite'))
                window.match_players.set('2'); window.match_deck.set('control')
                window.match_policy.set('baseline'); window.match_seeds.set('1')
                window.match_limit.set('2'); window.match_command_limit.set('40')
                window.match_workers.set('2')
                window.start(); self.wait(root, window)
                match_dir = window.report.parent
                window.verify_report(match_dir)
                self.wait(root, window)
                self.assertIn('Verified 2 deterministic match records.', window.status.get())

                jsonl = match_dir / 'results.jsonl'
                jsonl.write_text(jsonl.read_text(encoding='utf-8').replace('"commands":40', '"commands":40.0', 1), encoding='utf-8')
                window.verify_report(match_dir)
                self.wait(root, window)
                self.assertIn('Verification failed (exit 2)', window.status.get())
                self.assertEqual(str(window.start_button['state']), 'normal')
                self.assertEqual(str(window.verify_button['state']), 'normal')
                self.assertEqual(str(window.notebook.tab(0, 'state')), 'normal')
                self.assertEqual(str(window.notebook.tab(1, 'state')), 'normal')
            finally:
                root.destroy()
