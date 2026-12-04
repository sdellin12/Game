import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from crucible_lab.desktop import batch_command, match_batch_command, study_command, verify_command
from crucible_sim.cli import verify
from crucible_sim.match_batch import verify_match_export

class DesktopTests(unittest.TestCase):
    def test_study_command_builds_validated_multi_config_invocation(self):
        command = study_command(
            'study output', players='2,3', decks='control,package',
            policies='baseline,budgeted', seeds='4', command_limit='250',
            workers='3', verify=True, control_file='control.txt', resume=True,
        )
        self.assertEqual(command[1:3], ['-u', '-m'])
        self.assertEqual(command[3:5], ['crucible_sim.cli', 'study'])
        for option, value in [
            ('--players', '2,3'), ('--decks', 'control,package'),
            ('--policies', 'baseline,budgeted'), ('--seeds', '4'),
            ('--command-limit', '250'), ('--workers', '3'),
            ('--output', 'study output'), ('--control-file', 'control.txt'),
        ]:
            self.assertEqual(command[command.index(option) + 1], value)
        self.assertIn('--resume', command)
        self.assertIn('--verify', command)

    def test_study_command_rejects_invalid_values(self):
        valid = dict(output='out', players='2', decks='control', policies='baseline', seeds=1)
        for field, value in [
            ('output', ''), ('players', ''), ('players', '2,2'), ('players', '5'),
            ('decks', 'unknown'), ('policies', 'bogus'), ('seeds', 0),
            ('command_limit', 0), ('workers', 0), ('verify', 'yes'),
            ('resume', 'yes'), ('control_file', '   '),
        ]:
            kwargs = dict(valid)
            kwargs[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                study_command(**kwargs)

    def test_child_command_exports_from_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix='crucible desktop ') as directory:
            root = Path(directory)
            command = batch_command(root / 'jobs.sqlite', root / 'report', root / 'control.txt', 'groups', 1, 2, workers=2)
            self.assertIn('--workers', command)
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(verify(root / 'report'), 2)
            vcmd = verify_command(root / 'report', workers=2)
            vres = subprocess.run(vcmd, capture_output=True, text=True)
            self.assertEqual(vres.returncode, 0, vres.stderr)
            self.assertIn('Verified 2 deterministic combat records.', vres.stdout)

    def test_match_child_command_exports_from_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix='crucible matches ') as directory:
            root = Path(directory)
            command = match_batch_command(
                root / 'matches.sqlite', root / 'report', root / 'control.txt',
                players=2, deck='package', policy='baseline', seeds=1, limit=2, command_limit=4000, workers=2,
            )
            self.assertIn('--workers', command)
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(verify_match_export(root / 'report'), 2)
            vcmd = verify_command(root / 'report', workers=2)
            vres = subprocess.run(vcmd, capture_output=True, text=True)
            self.assertEqual(vres.returncode, 0, vres.stderr)
            self.assertIn('Verified 2 deterministic match records.', vres.stdout)

    def test_invalid_configuration_rejected(self):
        for experiment, budget, limit in [('matches', 1, 1), ('groups', 4, 1), ('matrix', 1, 0)]:
            with self.assertRaises(ValueError):
                batch_command('a', 'b', 'c', experiment, budget, limit)
        for bad_workers in (0, -2, True, 'abc'):
            with self.assertRaises(ValueError):
                batch_command('a', 'b', 'c', 'groups', 1, 2, workers=bad_workers)
        for kwargs in [
            dict(players=5, deck='package', policy='baseline', seeds=1, limit=1),
            dict(players=True, deck='package', policy='baseline', seeds=1, limit=1),
            dict(players=2, deck='unknown', policy='baseline', seeds=1, limit=1),
            dict(players=2, deck='package', policy='not-a-policy', seeds=1, limit=1),
            dict(players=2, deck='package', policy='baseline', seeds=0, limit=1),
            dict(players=2, deck='package', policy='baseline', seeds=1, limit=0),
            dict(players=2, deck='package', policy='baseline', seeds=1, limit=1, command_limit=0),
            dict(players=2, deck='package', policy='baseline', seeds=1, limit=1, workers=0),
            dict(players=2, deck='package', policy='baseline', seeds=1, limit=1, workers=-1),
            dict(players=2, deck='package', policy='baseline', seeds=1, limit=1, workers=True),
            dict(players=2, deck='package', policy='baseline', seeds=1, limit=1, workers='abc'),
        ]:
            with self.assertRaises(ValueError):
                match_batch_command('a', 'b', 'c', **kwargs)
        for bad_dir in (None, '', '   '):
            with self.assertRaises(ValueError):
                verify_command(bad_dir)
        for bad_workers in (0, -1, True, 'abc'):
            with self.assertRaises(ValueError):
                verify_command('some_dir', workers=bad_workers)
